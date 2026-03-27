"""
Early Repayment service.

Flow:
  1. Borrower calls create() — status = pending, remaining_balance captured
  2. Lender calls confirm() — all unpaid payments marked confirmed, loan → completed
     OR lender calls decline() — status = declined, nothing changes
"""

import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.exceptions import ForbiddenError, NotFoundError, ValidationError
from app.models.early_repayment import EarlyRepayment
from app.models.loan import Loan
from app.models.payment import Payment
from app.services.loan_service import LoanService


class EarlyRepaymentService:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def _get_remaining_balance(self, loan_id: str) -> int:
        """Sum of amounts for all non-confirmed payments."""
        uid = uuid.UUID(loan_id)
        result = await self.db.execute(
            select(Payment).where(
                Payment.loan_id == uid,
                Payment.status.not_in(["confirmed"]),
            )
        )
        payments = result.scalars().all()
        return sum(p.amount for p in payments)

    async def create(self, loan: Loan, user_id: str, note: str | None = None) -> EarlyRepayment:
        """Borrower requests to pay off the entire remaining balance."""
        loan_svc = LoanService(self.db)
        role = loan_svc.get_role(loan, user_id)
        if role != "borrower":
            raise ForbiddenError("Tylko pożyczkobiorca może złożyć wniosek o wcześniejszą spłatę")
        if loan.status != "active":
            raise ValidationError(
                "Wcześniejsza spłata możliwa tylko dla aktywnych pożyczek", field="status"
            )

        # Check no pending early repayment already exists
        existing = await self.db.execute(
            select(EarlyRepayment).where(
                EarlyRepayment.loan_id == loan.id,
                EarlyRepayment.status == "pending",
            )
        )
        if existing.scalar_one_or_none():
            raise ValidationError(
                "Wniosek o wcześniejszą spłatę już oczekuje na potwierdzenie", field="status"
            )

        remaining = await self._get_remaining_balance(str(loan.id))
        if remaining == 0:
            raise ValidationError("Wszystkie raty są już spłacone", field="status")

        er = EarlyRepayment(
            loan_id=loan.id,
            requested_by_id=uuid.UUID(user_id),
            remaining_balance=remaining,
            note=note,
            status="pending",
        )
        self.db.add(er)
        await self.db.flush()
        return er

    async def get_by_id(self, early_repayment_id: str) -> EarlyRepayment:
        uid = uuid.UUID(early_repayment_id)
        result = await self.db.execute(
            select(EarlyRepayment)
            .where(EarlyRepayment.id == uid)
            .options(selectinload(EarlyRepayment.loan))
        )
        er = result.scalar_one_or_none()
        if not er:
            raise NotFoundError("Wniosek o wcześniejszą spłatę")
        return er

    async def get_for_loan(self, loan_id: str) -> list[EarlyRepayment]:
        uid = uuid.UUID(loan_id)
        result = await self.db.execute(
            select(EarlyRepayment)
            .where(EarlyRepayment.loan_id == uid)
            .order_by(EarlyRepayment.created_at.desc())
        )
        return list(result.scalars().all())

    async def confirm(self, er: EarlyRepayment, user_id: str) -> EarlyRepayment:
        """
        Lender confirms receipt of full remaining balance.
        All unpaid payments are marked confirmed, loan → completed.
        """
        loan_svc = LoanService(self.db)
        role = loan_svc.get_role(er.loan, user_id)
        if role != "lender":
            raise ForbiddenError("Tylko pożyczkodawca może potwierdzić wcześniejszą spłatę")
        if er.status != "pending":
            raise ValidationError(
                f"Wniosek w statusie '{er.status}' nie może być potwierdzony", field="status"
            )

        # Mark all non-confirmed payments as confirmed
        now = datetime.now(UTC)
        result = await self.db.execute(
            select(Payment).where(
                Payment.loan_id == er.loan_id,
                Payment.status.not_in(["confirmed"]),
            )
        )
        remaining_payments = result.scalars().all()
        for p in remaining_payments:
            p.status = "confirmed"
            p.confirmed_at = now

        # Mark loan as completed
        er.loan.status = "completed"

        er.status = "confirmed"
        er.resolved_by_id = uuid.UUID(user_id)
        er.resolved_at = now
        await self.db.flush()
        return er

    async def decline(self, er: EarlyRepayment, user_id: str) -> EarlyRepayment:
        """Lender declines — normal repayment schedule continues."""
        loan_svc = LoanService(self.db)
        role = loan_svc.get_role(er.loan, user_id)
        if role != "lender":
            raise ForbiddenError("Tylko pożyczkodawca może odrzucić wniosek o wcześniejszą spłatę")
        if er.status != "pending":
            raise ValidationError(
                f"Wniosek w statusie '{er.status}' nie może być odrzucony", field="status"
            )
        er.status = "declined"
        er.resolved_by_id = uuid.UUID(user_id)
        er.resolved_at = datetime.now(UTC)
        await self.db.flush()
        return er

    def to_dict(self, er: EarlyRepayment) -> dict:
        return {
            "id": str(er.id),
            "loan_id": str(er.loan_id),
            "requested_by_id": str(er.requested_by_id),
            "remaining_balance": er.remaining_balance,
            "note": er.note,
            "status": er.status,
            "created_at": er.created_at.isoformat(),
            "resolved_at": er.resolved_at.isoformat() if er.resolved_at else None,
        }
