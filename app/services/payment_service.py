"""
Payment service — manages the repayment schedule for active loans.

Statuses:
  scheduled   → payment due, not yet reported
  paid_reported → borrower clicked "I paid", waiting for lender to confirm
  confirmed   → lender confirmed receipt (or auto-confirmed after 48h)
  overdue     → due_date passed without paid_reported
"""

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.exceptions import ForbiddenError, NotFoundError, ValidationError
from app.models.loan import Loan
from app.models.payment import Payment
from app.services.calculator_service import LoanCalculatorService
from app.services.loan_service import LoanService


class PaymentService:
    AUTO_CONFIRM_HOURS = 48

    def __init__(self, db: AsyncSession):
        self.db = db

    # ── Schedule generation ───────────────────────────────────────────────────

    async def generate_schedule(self, loan: Loan) -> list[Payment]:
        """
        Generate payment schedule from amortization table.
        Called when loan transitions to 'active'.
        """
        if loan.status != "active":
            raise ValidationError("Harmonogram tworzony tylko dla aktywnych pożyczek")

        # Check if schedule already exists
        existing = await self._get_payments_for_loan(str(loan.id))
        if existing:
            return existing

        calc = LoanCalculatorService()
        from datetime import date
        first_date = loan.first_payment_date.date() if loan.first_payment_date else date.today()
        result = calc.calculate(
            loan_amount=loan.loan_amount,
            annual_interest_rate_bps=loan.annual_interest_rate,
            duration_months=loan.duration_months,
            first_payment_date=first_date,
        )

        payments = []
        for row in result.amortization_table:
            due_dt = datetime.fromisoformat(row.payment_date).replace(tzinfo=UTC)
            p = Payment(
                loan_id=loan.id,
                installment_number=row.month,
                due_date=due_dt,
                amount=row.installment,
                principal=row.principal,
                interest=row.interest,
                balance_after=row.balance_after,
                status="scheduled",
            )
            self.db.add(p)
            payments.append(p)

        await self.db.flush()
        return payments

    # ── Queries ───────────────────────────────────────────────────────────────

    async def get_schedule(self, loan_id: str) -> list[Payment]:
        return await self._get_payments_for_loan(loan_id)

    async def get_payment(self, payment_id: str) -> Payment:
        uid = uuid.UUID(payment_id)
        result = await self.db.execute(
            select(Payment).where(Payment.id == uid).options(selectinload(Payment.loan))
        )
        p = result.scalar_one_or_none()
        if not p:
            raise NotFoundError("Płatność")
        return p

    async def get_next_payment(self, loan_id: str) -> Payment | None:
        uid = uuid.UUID(loan_id)
        result = await self.db.execute(
            select(Payment)
            .where(Payment.loan_id == uid, Payment.status.in_(["scheduled", "overdue"]))
            .order_by(Payment.due_date.asc())
            .limit(1)
        )
        return result.scalar_one_or_none()

    # ── Status transitions ────────────────────────────────────────────────────

    async def report_paid(self, payment: Payment, user_id: str) -> Payment:
        """Borrower reports they paid."""
        loan_svc = LoanService(self.db)
        role = loan_svc.get_role(payment.loan, user_id)
        if role != "borrower":
            raise ForbiddenError("Tylko pożyczkobiorca może zgłosić płatność")
        if payment.status not in {"scheduled", "overdue"}:
            raise ValidationError(
                f"Płatność w statusie '{payment.status}' nie może być zgłoszona",
                field="status",
            )
        payment.status = "paid_reported"
        payment.paid_reported_at = datetime.now(UTC)
        await self.db.flush()
        return payment

    async def confirm_receipt(self, payment: Payment, user_id: str) -> Payment:
        """Lender confirms they received the payment."""
        loan_svc = LoanService(self.db)
        role = loan_svc.get_role(payment.loan, user_id)
        if role != "lender":
            raise ForbiddenError("Tylko pożyczkodawca może potwierdzić otrzymanie płatności")
        if payment.status != "paid_reported":
            raise ValidationError(
                f"Płatność w statusie '{payment.status}' nie może być potwierdzona",
                field="status",
            )
        payment.status = "confirmed"
        payment.confirmed_at = datetime.now(UTC)
        await self._check_loan_completion(payment.loan)
        await self.db.flush()
        return payment

    async def decline_payment(self, payment: Payment, user_id: str) -> Payment:
        """Lender rejects the borrower's payment report — resets to scheduled or overdue."""
        loan_svc = LoanService(self.db)
        role = loan_svc.get_role(payment.loan, user_id)
        if role != "lender":
            raise ForbiddenError("Tylko pożyczkodawca może odrzucić zgłoszenie płatności")
        if payment.status != "paid_reported":
            raise ValidationError(
                f"Płatność w statusie '{payment.status}' nie może być odrzucona",
                field="status",
            )
        # Reset: overdue if past due date, otherwise back to scheduled
        now = datetime.now(UTC)
        payment.status = "overdue" if now > payment.due_date else "scheduled"
        payment.paid_reported_at = None
        await self.db.flush()
        return payment

    async def mark_overdue(self, payment: Payment) -> Payment:
        """Mark payment as overdue (called by Celery task)."""
        if payment.status == "scheduled":
            payment.status = "overdue"
            payment.overdue_at = datetime.now(UTC)
            await self.db.flush()
        return payment

    async def auto_confirm(self, payment: Payment) -> Payment:
        """Auto-confirm if not confirmed 48h after paid_reported (Celery task)."""
        if payment.status == "paid_reported" and payment.paid_reported_at:
            cutoff = payment.paid_reported_at + timedelta(hours=self.AUTO_CONFIRM_HOURS)
            if datetime.now(UTC) >= cutoff:
                payment.status = "confirmed"
                payment.confirmed_at = datetime.now(UTC)
                await self._check_loan_completion(payment.loan)
                await self.db.flush()
        return payment

    # ── Helpers ───────────────────────────────────────────────────────────────

    async def _get_payments_for_loan(self, loan_id: str) -> list[Payment]:
        uid = uuid.UUID(loan_id)
        result = await self.db.execute(
            select(Payment)
            .where(Payment.loan_id == uid)
            .order_by(Payment.installment_number.asc())
        )
        return list(result.scalars().all())

    async def _check_loan_completion(self, loan: Loan) -> None:
        """If all payments confirmed → loan.status = completed."""
        payments = await self._get_payments_for_loan(str(loan.id))
        if payments and all(p.status == "confirmed" for p in payments):
            loan.status = "completed"

    def to_payment_dict(self, payment: Payment) -> dict:
        return {
            "id": str(payment.id),
            "loan_id": str(payment.loan_id),
            "installment_number": payment.installment_number,
            "due_date": payment.due_date.isoformat(),
            "amount": payment.amount,
            "principal": payment.principal,
            "interest": payment.interest,
            "balance_after": payment.balance_after,
            "status": payment.status,
            "paid_reported_at": payment.paid_reported_at.isoformat() if payment.paid_reported_at else None,
            "confirmed_at": payment.confirmed_at.isoformat() if payment.confirmed_at else None,
            "overdue_at": payment.overdue_at.isoformat() if payment.overdue_at else None,
        }

    def summary(self, payments: list[Payment]) -> dict:
        """Return progress summary for dashboard."""
        total = len(payments)
        confirmed = sum(1 for p in payments if p.status == "confirmed")
        return {
            "total_installments": total,
            "confirmed": confirmed,
            "remaining": total - confirmed,
            "progress_percent": round(confirmed / total * 100) if total else 0,
            "total_paid": sum(p.amount for p in payments if p.status == "confirmed"),
            "total_remaining": sum(p.amount for p in payments if p.status != "confirmed"),
        }
