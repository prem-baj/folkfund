"""
Signing service — manages the two-step SMS-code signing of loan agreements.

Flow:
  1. User requests a signing code → 6-digit code sent via SMS, hashed in Redis (TTL 10 min).
  2. User submits the code → verified, party marked as signed on the Loan model.
  3. When both borrower and lender have signed → loan status transitions to 'active'.

Redis keys:
  signing:{loan_id}:{user_id}  → hashed code (TTL 10 min)
"""

import uuid
from datetime import UTC, datetime

import redis.asyncio as aioredis
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ForbiddenError, InvalidOTPError, ValidationError
from app.core.security import generate_signing_code, hash_code, verify_code
from app.models.loan import Loan
from app.services.loan_service import LoanService
from app.services.sms_service import SMSService

SIGNING_CODE_TTL = 600  # 10 minutes


class SigningService:
    def __init__(self, db: AsyncSession, redis: aioredis.Redis):
        self.db = db
        self.redis = redis

    async def request_code(self, loan: Loan, user_id: str) -> dict:
        """Generate and send signing code for the given party."""
        role = self._get_role_or_raise(loan, user_id)
        self._assert_ready_to_sign(loan)
        self._assert_not_already_signed(loan, role)
        self._assert_correct_turn(loan, role)

        code = generate_signing_code()
        hashed = hash_code(code)
        key = self._redis_key(str(loan.id), user_id)
        await self.redis.set(key, hashed, ex=SIGNING_CODE_TTL)

        # Load user phone for SMS
        from sqlalchemy import select
        from app.models.user import User
        result = await self.db.execute(select(User).where(User.id == uuid.UUID(user_id)))
        user = result.scalar_one_or_none()
        if user:
            sms = SMSService()
            await sms.send_signing_code(user.phone_number, code)

        return {
            "message": "Kod podpisania został wysłany",
            "expires_in_seconds": SIGNING_CODE_TTL,
            "role": role,
        }

    async def confirm_signing(self, loan: Loan, user_id: str, code: str) -> dict:
        """Verify code and mark party as signed. Activates loan when both signed."""
        role = self._get_role_or_raise(loan, user_id)
        self._assert_ready_to_sign(loan)
        self._assert_not_already_signed(loan, role)
        self._assert_correct_turn(loan, role)

        key = self._redis_key(str(loan.id), user_id)
        hashed = await self.redis.get(key)
        hashed_str = hashed.decode() if isinstance(hashed, bytes) else hashed
        if not hashed_str or not verify_code(code, hashed_str):
            raise InvalidOTPError()

        # Clear the used code
        await self.redis.delete(key)

        now = datetime.now(UTC)
        if role == "borrower":
            loan.signed_by_borrower_at = now
        else:
            loan.signed_by_lender_at = now

        # Activate if both parties signed
        if loan.signed_by_borrower_at and loan.signed_by_lender_at:
            loan.status = "active"
            loan.activated_at = now

        await self.db.flush()

        return {
            "loan_id": str(loan.id),
            "signed_by": role,
            "status": loan.status,
            "signed_by_borrower_at": loan.signed_by_borrower_at.isoformat() if loan.signed_by_borrower_at else None,
            "signed_by_lender_at": loan.signed_by_lender_at.isoformat() if loan.signed_by_lender_at else None,
            "activated_at": loan.activated_at.isoformat() if loan.activated_at else None,
            "message": "Umowa aktywna!" if loan.status == "active" else "Podpisanie zarejestrowane. Czekamy na drugą stronę.",
        }

    # ── Helpers ───────────────────────────────────────────────────────────────

    def _redis_key(self, loan_id: str, user_id: str) -> str:
        return f"signing:{loan_id}:{user_id}"

    def _get_role_or_raise(self, loan: Loan, user_id: str) -> str:
        svc = LoanService(self.db)
        return svc.get_role(loan, user_id)

    def _assert_ready_to_sign(self, loan: Loan) -> None:
        if loan.status != "ready_to_sign":
            raise ValidationError(
                f"Umowa musi być w statusie 'ready_to_sign'. Aktualny: '{loan.status}'",
                field="status",
            )

    def _assert_not_already_signed(self, loan: Loan, role: str) -> None:
        if role == "borrower" and loan.signed_by_borrower_at:
            raise ValidationError("Pożyczkobiorca już podpisał umowę", field="role")
        if role == "lender" and loan.signed_by_lender_at:
            raise ValidationError("Pożyczkodawca już podpisał umowę", field="role")

    def _assert_correct_turn(self, loan: Loan, role: str) -> None:
        """Borrower must sign first, then lender."""
        if role == "lender" and not loan.signed_by_borrower_at:
            raise ValidationError(
                "Pożyczkobiorca musi podpisać umowę jako pierwszy",
                field="signing_order",
            )
