"""
Overpayment service.

Flow:
  1. Borrower calls create() — status = pending
  2. Lender calls confirm() — status = confirmed
     OR lender calls decline() — status = declined
"""

import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.exceptions import ForbiddenError, NotFoundError, ValidationError
from app.models.loan import Loan
from app.models.overpayment import Overpayment
from app.services.loan_service import LoanService


class OverpaymentService:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def create(self, loan: Loan, user_id: str, amount: int, note: str | None = None) -> Overpayment:
        """Borrower submits an overpayment request."""
        loan_svc = LoanService(self.db)
        role = loan_svc.get_role(loan, user_id)
        if role != "borrower":
            raise ForbiddenError("Tylko pożyczkobiorca może zgłosić nadpłatę")
        if loan.status != "active":
            raise ValidationError("Nadpłata możliwa tylko dla aktywnych pożyczek", field="status")
        if amount <= 0:
            raise ValidationError("Kwota nadpłaty musi być większa od 0", field="amount")

        op = Overpayment(
            loan_id=loan.id,
            requested_by_id=uuid.UUID(user_id),
            amount=amount,
            note=note,
            status="pending",
        )
        self.db.add(op)
        await self.db.flush()
        return op

    async def get_by_id(self, overpayment_id: str) -> Overpayment:
        uid = uuid.UUID(overpayment_id)
        result = await self.db.execute(
            select(Overpayment)
            .where(Overpayment.id == uid)
            .options(selectinload(Overpayment.loan))
        )
        op = result.scalar_one_or_none()
        if not op:
            raise NotFoundError("Nadpłata")
        return op

    async def get_for_loan(self, loan_id: str) -> list[Overpayment]:
        uid = uuid.UUID(loan_id)
        result = await self.db.execute(
            select(Overpayment)
            .where(Overpayment.loan_id == uid)
            .order_by(Overpayment.created_at.desc())
        )
        return list(result.scalars().all())

    async def confirm(self, overpayment: Overpayment, user_id: str) -> Overpayment:
        """Lender confirms receiving the extra payment."""
        loan_svc = LoanService(self.db)
        role = loan_svc.get_role(overpayment.loan, user_id)
        if role != "lender":
            raise ForbiddenError("Tylko pożyczkodawca może potwierdzić nadpłatę")
        if overpayment.status != "pending":
            raise ValidationError(
                f"Nadpłata w statusie '{overpayment.status}' nie może być potwierdzona",
                field="status",
            )
        overpayment.status = "confirmed"
        overpayment.resolved_by_id = uuid.UUID(user_id)
        overpayment.resolved_at = datetime.now(UTC)
        await self.db.flush()
        return overpayment

    async def decline(self, overpayment: Overpayment, user_id: str) -> Overpayment:
        """Lender declines (did not receive)."""
        loan_svc = LoanService(self.db)
        role = loan_svc.get_role(overpayment.loan, user_id)
        if role != "lender":
            raise ForbiddenError("Tylko pożyczkodawca może odrzucić nadpłatę")
        if overpayment.status != "pending":
            raise ValidationError(
                f"Nadpłata w statusie '{overpayment.status}' nie może być odrzucona",
                field="status",
            )
        overpayment.status = "declined"
        overpayment.resolved_by_id = uuid.UUID(user_id)
        overpayment.resolved_at = datetime.now(UTC)
        await self.db.flush()
        return overpayment

    def to_dict(self, op: Overpayment) -> dict:
        return {
            "id": str(op.id),
            "loan_id": str(op.loan_id),
            "requested_by_id": str(op.requested_by_id),
            "amount": op.amount,
            "note": op.note,
            "status": op.status,
            "created_at": op.created_at.isoformat(),
            "resolved_at": op.resolved_at.isoformat() if op.resolved_at else None,
        }
