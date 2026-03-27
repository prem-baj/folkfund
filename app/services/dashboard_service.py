"""
Dashboard service — aggregates loan and payment data for borrower/lender views.
"""

import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.loan import Loan, LoanNegotiation
from app.models.payment import Payment
from app.schemas.dashboard import (
    AwaitingConfirmation,
    BorrowerDashboardResponse,
    BorrowerLoanCard,
    BorrowerSummary,
    CombinedDashboardResponse,
    LenderDashboardResponse,
    LenderLoanCard,
    LenderSummary,
    NextPaymentBrief,
    PaymentProgress,
    UserBrief,
)

PENDING_STATUSES = {"incomplete", "awaiting_lender", "in_negotiation", "ready_to_sign"}
TERMINAL_STATUSES = {"expired", "cancelled"}


class DashboardService:
    def __init__(self, db: AsyncSession):
        self.db = db

    # ── Public methods ────────────────────────────────────────────────────────

    async def get_borrower_dashboard(self, user_id: str) -> BorrowerDashboardResponse:
        loans = await self._load_loans_for_user(user_id, role="borrower")
        return self._build_borrower_dashboard(loans)

    async def get_lender_dashboard(self, user_id: str) -> LenderDashboardResponse:
        loans = await self._load_loans_for_user(user_id, role="lender")
        return self._build_lender_dashboard(loans)

    async def get_combined_dashboard(self, user_id: str) -> CombinedDashboardResponse:
        borrower = await self.get_borrower_dashboard(user_id)
        lender = await self.get_lender_dashboard(user_id)
        return CombinedDashboardResponse(borrower=borrower, lender=lender)

    # ── Data loading ──────────────────────────────────────────────────────────

    async def _load_loans_for_user(self, user_id: str, role: str) -> list[Loan]:
        uid = uuid.UUID(user_id)
        where_clause = Loan.borrower_id == uid if role == "borrower" else Loan.lender_id == uid
        result = await self.db.execute(
            select(Loan)
            .where(where_clause)
            .options(
                selectinload(Loan.borrower),
                selectinload(Loan.lender),
                selectinload(Loan.payments),
                selectinload(Loan.negotiations).selectinload(LoanNegotiation.proposed_by),
            )
            .order_by(Loan.created_at.desc())
        )
        return list(result.scalars().all())

    # ── Borrower dashboard builder ─────────────────────────────────────────────

    def _build_borrower_dashboard(self, loans: list[Loan]) -> BorrowerDashboardResponse:
        active = [l for l in loans if l.status == "active"]
        pending = [l for l in loans if l.status in PENDING_STATUSES]
        completed = [l for l in loans if l.status == "completed"]
        terminal = [l for l in loans if l.status in TERMINAL_STATUSES]

        # Aggregate stats
        total_borrowed = sum(l.loan_amount for l in active + completed)
        total_paid = sum(
            sum(p.amount for p in l.payments if p.status == "confirmed")
            for l in active + completed
        )
        total_remaining = sum(
            sum(p.amount for p in l.payments if p.status not in {"confirmed"})
            for l in active
        )

        summary = BorrowerSummary(
            total_loans=len(loans),
            active_loans=len(active),
            completed_loans=len(completed),
            pending_loans=len(pending),
            cancelled_expired=len(terminal),
            total_borrowed=total_borrowed,
            total_paid=total_paid,
            total_remaining=total_remaining,
        )

        return BorrowerDashboardResponse(
            summary=summary,
            active_loans=[self._borrower_loan_card(l) for l in active],
            pending_loans=[self._borrower_loan_card(l) for l in pending],
            recent_completed=[self._borrower_loan_card(l) for l in completed[:5]],
        )

    def _borrower_loan_card(self, loan: Loan) -> BorrowerLoanCard:
        lender = None
        if loan.lender:
            lender = UserBrief(
                id=str(loan.lender.id),
                full_name=loan.lender.full_name,
                phone_number=loan.lender.phone_number,
            )

        return BorrowerLoanCard(
            loan_id=str(loan.id),
            status=loan.status,
            loan_amount=loan.loan_amount,
            loan_amount_pln=f"{loan.loan_amount / 100:.2f}",
            monthly_installment=loan.monthly_installment,
            monthly_installment_pln=f"{loan.monthly_installment / 100:.2f}",
            duration_months=loan.duration_months,
            annual_interest_rate=loan.annual_interest_rate,
            lender=lender,
            next_payment=self._next_payment_brief(loan.payments),
            progress=self._payment_progress(loan.payments) if loan.payments else None,
            fee_paid=loan.payment_collected_at is not None,
            activated_at=loan.activated_at.isoformat() if loan.activated_at else None,
            created_at=loan.created_at.isoformat(),
        )

    # ── Lender dashboard builder ───────────────────────────────────────────────

    def _build_lender_dashboard(self, loans: list[Loan]) -> LenderDashboardResponse:
        active = [l for l in loans if l.status == "active"]
        pending = [l for l in loans if l.status in PENDING_STATUSES]
        completed = [l for l in loans if l.status == "completed"]
        terminal = [l for l in loans if l.status in TERMINAL_STATUSES]

        total_lent = sum(l.loan_amount for l in active + completed)
        total_received = sum(
            sum(p.amount for p in l.payments if p.status == "confirmed")
            for l in active + completed
        )
        total_expected = total_lent - total_received

        summary = LenderSummary(
            total_loans=len(loans),
            active_loans=len(active),
            completed_loans=len(completed),
            pending_loans=len(pending),
            cancelled_expired=len(terminal),
            total_lent=total_lent,
            total_received=total_received,
            total_expected=total_expected,
        )

        # Payments waiting for lender confirmation
        awaiting = []
        now = datetime.now(UTC)
        for loan in active:
            for p in loan.payments:
                if p.status == "paid_reported" and p.paid_reported_at:
                    reported_at = p.paid_reported_at.replace(tzinfo=UTC) if p.paid_reported_at.tzinfo is None else p.paid_reported_at
                    hours_since = int((now - reported_at).total_seconds() / 3600)
                    awaiting.append(AwaitingConfirmation(
                        payment_id=str(p.id),
                        loan_id=str(loan.id),
                        borrower=UserBrief(
                            id=str(loan.borrower.id),
                            full_name=loan.borrower.full_name,
                            phone_number=loan.borrower.phone_number,
                        ),
                        installment_number=p.installment_number,
                        amount=p.amount,
                        amount_pln=f"{p.amount / 100:.2f}",
                        paid_reported_at=reported_at.isoformat(),
                        hours_since_report=hours_since,
                    ))

        # Sort by most urgent (oldest reports first)
        awaiting.sort(key=lambda x: x.hours_since_report, reverse=True)

        return LenderDashboardResponse(
            summary=summary,
            active_loans=[self._lender_loan_card(l) for l in active],
            pending_loans=[self._lender_loan_card(l) for l in pending],
            awaiting_confirmation=awaiting,
            recent_completed=[self._lender_loan_card(l) for l in completed[:5]],
        )

    def _lender_loan_card(self, loan: Loan) -> LenderLoanCard:
        return LenderLoanCard(
            loan_id=str(loan.id),
            status=loan.status,
            loan_amount=loan.loan_amount,
            loan_amount_pln=f"{loan.loan_amount / 100:.2f}",
            monthly_installment=loan.monthly_installment,
            monthly_installment_pln=f"{loan.monthly_installment / 100:.2f}",
            duration_months=loan.duration_months,
            annual_interest_rate=loan.annual_interest_rate,
            borrower=UserBrief(
                id=str(loan.borrower.id),
                full_name=loan.borrower.full_name,
                phone_number=loan.borrower.phone_number,
            ),
            next_payment=self._next_payment_brief(loan.payments),
            progress=self._payment_progress(loan.payments) if loan.payments else None,
            activated_at=loan.activated_at.isoformat() if loan.activated_at else None,
            created_at=loan.created_at.isoformat(),
        )

    # ── Helpers ───────────────────────────────────────────────────────────────

    def _next_payment_brief(self, payments: list[Payment]) -> NextPaymentBrief | None:
        upcoming = [p for p in payments if p.status in {"scheduled", "overdue"}]
        if not upcoming:
            return None
        next_p = min(upcoming, key=lambda p: p.due_date)
        due = next_p.due_date.replace(tzinfo=UTC) if next_p.due_date.tzinfo is None else next_p.due_date
        days_until = int((due - datetime.now(UTC)).total_seconds() / 86400)
        return NextPaymentBrief(
            payment_id=str(next_p.id),
            installment_number=next_p.installment_number,
            due_date=due.date().isoformat(),
            amount=next_p.amount,
            amount_pln=f"{next_p.amount / 100:.2f}",
            status=next_p.status,
            days_until_due=days_until,
        )

    def _payment_progress(self, payments: list[Payment]) -> PaymentProgress | None:
        if not payments:
            return None
        total = len(payments)
        confirmed = sum(1 for p in payments if p.status == "confirmed")
        return PaymentProgress(
            total_installments=total,
            confirmed=confirmed,
            remaining=total - confirmed,
            progress_percent=round(confirmed / total * 100) if total else 0,
            total_paid=sum(p.amount for p in payments if p.status == "confirmed"),
            total_remaining=sum(p.amount for p in payments if p.status != "confirmed"),
        )
