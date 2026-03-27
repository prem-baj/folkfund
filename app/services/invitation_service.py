"""
Invitation service — generates invite tokens, handles lender onboarding.
"""

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.exceptions import ForbiddenError, InvitationNotFoundError, ValidationError
from app.core.security import generate_invitation_token
from app.models.loan import Loan, LoanInvitation
from app.schemas.loan import InviteLenderRequest


def _invite_base() -> str:
    return settings.INVITE_BASE_URL


class InvitationService:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def create_invitation(
        self, loan: Loan, borrower_id: str, data: InviteLenderRequest
    ) -> LoanInvitation:
        """Create invitation token and update loan status → awaiting_lender."""
        if str(loan.borrower_id) != borrower_id:
            raise ForbiddenError("Tylko pożyczkobiorca może wysłać zaproszenie")

        if loan.status not in {"incomplete", "awaiting_lender"}:
            raise ValidationError(
                f"Nie można wysłać zaproszenia w statusie '{loan.status}'",
                field="status",
            )

        if data.channel in ("email", "in_app_search") and not data.lender_contact:
            raise ValidationError(
                f"Dla kanału '{data.channel}' wymagany jest lender_contact",
                field="lender_contact",
            )

        token = generate_invitation_token()
        expires_at = datetime.now(UTC) + timedelta(days=settings.LOAN_DRAFT_EXPIRE_DAYS)

        invitation = LoanInvitation(
            loan_id=loan.id,
            token=token,
            channel=data.channel,
            lender_contact=data.lender_contact,
            expires_at=expires_at,
        )
        self.db.add(invitation)

        # Transition loan status
        loan.status = "awaiting_lender"
        loan.expires_at = expires_at

        await self.db.flush()
        return invitation

    async def get_by_token(self, token: str) -> LoanInvitation:
        from sqlalchemy.orm import selectinload
        result = await self.db.execute(
            select(LoanInvitation)
            .where(LoanInvitation.token == token)
            .options(
                selectinload(LoanInvitation.loan).selectinload(Loan.borrower),
            )
        )
        inv = result.scalar_one_or_none()
        if not inv:
            raise InvitationNotFoundError()
        return inv

    async def mark_opened(self, invitation: LoanInvitation) -> None:
        if not invitation.opened_at:
            invitation.opened_at = datetime.now(UTC)
            await self.db.flush()

    async def attach_lender(self, loan: Loan, lender_id: str) -> None:
        """Attach lender to loan and transition to awaiting_lender (lender joined)."""
        if loan.lender_id is not None:
            raise ValidationError("Umowa ma już przypisanego pożyczkodawcę")

        loan.lender_id = uuid.UUID(lender_id)
        # Keep status as awaiting_lender; lender now needs to accept/decline/counter
        await self.db.flush()

    def build_invite_response(self, invitation: LoanInvitation) -> dict:
        base = _invite_base()
        token = invitation.token
        deep_link = f"{base}/invite/{token}"
        # scheme_link: custom URL scheme — works without Universal Links (dev Personal Teams)
        # Mobile app uses this to generate the QR code locally
        scheme_link = f"folkfund://invite/{token}"
        # qr_code_url: PNG from backend — useful for web / email templates
        qr_code_url = f"{base}/invite/{token}/qr.png"
        return {
            "invitation_id": str(invitation.id),
            "token": token,
            "channel": invitation.channel,
            "status": "pending",
            "deep_link": deep_link,
            "scheme_link": scheme_link,
            "qr_code_url": qr_code_url,
            "expires_at": invitation.expires_at,
        }

    def build_preview_response(self, invitation: LoanInvitation) -> dict:
        loan = invitation.loan
        return {
            "invitation_id": str(invitation.id),
            "loan_preview": {
                "loan_amount": loan.loan_amount,
                "annual_interest_rate": loan.annual_interest_rate,
                "duration_months": loan.duration_months,
                "monthly_installment": loan.monthly_installment,
                "total_interest": loan.total_interest,
                "lender_effective_annual_return": self._approx_lender_return(loan),
            },
            "borrower_name": loan.borrower.full_name,
            "pcc3_required": loan.pcc3_required,
            "expires_at": invitation.expires_at,
            "is_expired": invitation.is_expired,
        }

    @staticmethod
    def _approx_lender_return(loan: Loan) -> int:
        """Approximate lender annual return in bps."""
        years = loan.duration_months / 12
        if loan.loan_amount > 0 and years > 0:
            return round(loan.total_interest / loan.loan_amount / years * 10000)
        return 0
