"""
Loan service — manages loan lifecycle, negotiations, and status transitions.
"""

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import settings
from app.core.exceptions import (
    ForbiddenError,
    MaxRoundsReachedError,
    NotFoundError,
    ValidationError,
)
from app.models.loan import Loan, LoanNegotiation
from app.schemas.loan import CreateLoanRequest, ProposeChangesRequest, _check_pcc3
from app.services.calculator_service import LoanCalculatorService


class LoanService:
    def __init__(self, db: AsyncSession):
        self.db = db

    # ── Queries ───────────────────────────────────────────────────────────────

    async def get_by_id(self, loan_id: str | uuid.UUID, load_relations: bool = True) -> Loan:
        uid = uuid.UUID(str(loan_id))
        stmt = select(Loan).where(Loan.id == uid)
        if load_relations:
            stmt = stmt.options(
                selectinload(Loan.borrower),
                selectinload(Loan.lender),
                selectinload(Loan.invitations),
                selectinload(Loan.negotiations).selectinload(LoanNegotiation.proposed_by),
            )
        result = await self.db.execute(stmt)
        loan = result.scalar_one_or_none()
        if not loan:
            raise NotFoundError("Umowa")
        return loan

    async def get_user_loans(
        self,
        user_id: str,
        status: str | None = None,
        role: str | None = None,
        page: int = 1,
        per_page: int = 20,
    ) -> tuple[list[Loan], int]:
        uid = uuid.UUID(user_id)
        stmt = select(Loan).options(
            selectinload(Loan.borrower),
            selectinload(Loan.lender),
        )

        if role == "borrower":
            stmt = stmt.where(Loan.borrower_id == uid)
        elif role == "lender":
            stmt = stmt.where(Loan.lender_id == uid)
        else:
            stmt = stmt.where(or_(Loan.borrower_id == uid, Loan.lender_id == uid))

        if status:
            stmt = stmt.where(Loan.status == status)

        # Count total
        count_result = await self.db.execute(stmt)
        all_loans = count_result.scalars().all()
        total = len(all_loans)

        # Apply pagination
        offset = (page - 1) * per_page
        stmt = stmt.offset(offset).limit(per_page).order_by(Loan.created_at.desc())
        result = await self.db.execute(stmt)
        loans = result.scalars().all()

        return list(loans), total

    # ── Create ────────────────────────────────────────────────────────────────

    async def create(self, borrower_id: str, data: CreateLoanRequest) -> Loan:
        from datetime import date as date_cls
        from dateutil.relativedelta import relativedelta

        # Calculate loan metrics
        calc = LoanCalculatorService()
        first_payment = data.first_payment_date or (
            date_cls.today() + relativedelta(months=1)
        ).replace(day=1)

        result = calc.calculate(
            loan_amount=data.loan_amount,
            annual_interest_rate_bps=data.annual_interest_rate,
            duration_months=data.duration_months,
            first_payment_date=first_payment,
        )

        pcc3 = _check_pcc3(data.loan_amount, data.relationship_type)
        expires_at = datetime.now(UTC) + timedelta(days=settings.LOAN_DRAFT_EXPIRE_DAYS)

        loan = Loan(
            borrower_id=uuid.UUID(borrower_id),
            loan_amount=data.loan_amount,
            annual_interest_rate=data.annual_interest_rate,
            duration_months=data.duration_months,
            monthly_installment=result.monthly_installment,
            total_repayment=result.total_repayment,
            total_interest=result.total_interest,
            fee_amount=result.fee["amount"],
            relationship_type=data.relationship_type,
            pcc3_required=pcc3,
            first_payment_date=datetime.combine(first_payment, datetime.min.time()).replace(tzinfo=UTC),
            status="incomplete",
            current_round=0,
            expires_at=expires_at,
        )
        self.db.add(loan)
        await self.db.flush()

        # Save initial negotiation round (round 0 = borrower's original offer)
        neg = LoanNegotiation(
            loan_id=loan.id,
            proposed_by_id=uuid.UUID(borrower_id),
            round_number=0,
            loan_amount=data.loan_amount,
            annual_interest_rate=data.annual_interest_rate,
            duration_months=data.duration_months,
            comment="Oferta pierwotna",
        )
        self.db.add(neg)
        await self.db.flush()

        return loan

    # ── Status transitions ────────────────────────────────────────────────────

    async def mark_awaiting_lender(self, loan: Loan) -> Loan:
        loan.status = "awaiting_lender"
        loan.expires_at = datetime.now(UTC) + timedelta(days=settings.LOAN_DRAFT_EXPIRE_DAYS)
        await self.db.flush()
        return loan

    async def accept(self, loan: Loan, user_id: str) -> Loan:
        """Either party accepts current terms → ready_to_sign (must not be the last proposer)."""
        self.get_role(loan, user_id)  # ensures user is a party
        self._assert_status(loan, {"awaiting_lender", "in_negotiation"})
        self._assert_not_last_proposer(loan, user_id)
        loan.status = "ready_to_sign"
        await self.db.flush()
        return loan

    async def decline(self, loan: Loan, user_id: str, reason: str | None = None) -> Loan:
        """Either party declines → cancelled."""
        self.get_role(loan, user_id)  # ensures user is a party
        self._assert_status(loan, {"awaiting_lender", "in_negotiation"})
        loan.status = "cancelled"
        await self.db.flush()
        return loan

    async def propose_changes(
        self, loan: Loan, user_id: str, data: ProposeChangesRequest
    ) -> Loan:
        """Either party proposes counter-terms. Max 3 rounds. Cannot propose twice in a row."""
        self.get_role(loan, user_id)  # ensures user is a party
        self._assert_status(loan, {"awaiting_lender", "in_negotiation"})
        self._assert_not_last_proposer(loan, user_id)

        if loan.current_round >= settings.MAX_NEGOTIATION_ROUNDS:
            raise MaxRoundsReachedError()

        new_round = loan.current_round + 1

        # Recalculate with new terms
        calc = LoanCalculatorService()
        result = calc.calculate(
            loan_amount=data.loan_amount,
            annual_interest_rate_bps=data.annual_interest_rate,
            duration_months=data.duration_months,
        )

        # Update loan terms
        loan.loan_amount = data.loan_amount
        loan.annual_interest_rate = data.annual_interest_rate
        loan.duration_months = data.duration_months
        loan.monthly_installment = result.monthly_installment
        loan.total_repayment = result.total_repayment
        loan.total_interest = result.total_interest
        loan.fee_amount = result.fee["amount"]
        loan.pcc3_required = _check_pcc3(data.loan_amount, loan.relationship_type)
        loan.status = "in_negotiation"
        loan.current_round = new_round

        neg = LoanNegotiation(
            loan_id=loan.id,
            proposed_by_id=uuid.UUID(user_id),
            round_number=new_round,
            loan_amount=data.loan_amount,
            annual_interest_rate=data.annual_interest_rate,
            duration_months=data.duration_months,
            comment=data.comment,
        )
        self.db.add(neg)
        await self.db.flush()
        return loan

    # ── Helpers ───────────────────────────────────────────────────────────────

    def get_role(self, loan: Loan, user_id: str) -> str:
        uid = uuid.UUID(user_id)
        if loan.borrower_id == uid:
            return "borrower"
        if loan.lender_id == uid:
            return "lender"
        raise ForbiddenError("Nie masz dostępu do tej umowy")

    def _last_proposer_id(self, loan: Loan) -> uuid.UUID | None:
        if not loan.negotiations:
            return None
        last = max(loan.negotiations, key=lambda n: n.round_number)
        return last.proposed_by_id

    def _assert_not_last_proposer(self, loan: Loan, user_id: str) -> None:
        last = self._last_proposer_id(loan)
        if last is not None and str(last) == user_id:
            raise ForbiddenError("Czekasz na odpowiedź drugiej strony")

    def _assert_lender(self, loan: Loan, user_id: str) -> None:
        if self.get_role(loan, user_id) != "lender":
            raise ForbiddenError("Tylko pożyczkodawca może wykonać tę operację")

    def _assert_status(self, loan: Loan, allowed: set) -> None:
        if loan.status not in allowed:
            raise ValidationError(
                f"Operacja niedozwolona w statusie '{loan.status}'. Wymagany: {allowed}",
                field="status",
            )

    def pcc3_warning(self, loan: Loan) -> str | None:
        if not loan.pcc3_required:
            return None
        return (
            f"Uwaga: Pożyczka {loan.loan_amount / 100:,.0f} PLN między osobami spoza rodziny "
            "bezpośredniej podlega podatkowi PCC-3 (0.5%). "
            "Zgłoś ją w US w ciągu 14 dni od zawarcia umowy."
        )

    def to_brief_dict(self, loan: Loan, user_id: str) -> dict:
        role = self.get_role(loan, user_id)
        counterparty = loan.lender if role == "borrower" else loan.borrower
        return {
            "id": str(loan.id),
            "status": loan.status,
            "my_role": role,
            "counterparty": {
                "id": str(counterparty.id),
                "full_name": counterparty.full_name,
                "phone_number": counterparty.phone_number,
            } if counterparty else None,
            "loan_amount": loan.loan_amount,
            "annual_interest_rate": loan.annual_interest_rate,
            "duration_months": loan.duration_months,
            "next_payment": None,  # populated by payment service in Phase 6
            "repayment_progress_percent": 0,
            "created_at": loan.created_at,
        }

    def to_detail_dict(self, loan: Loan, user_id: str) -> dict:
        role = self.get_role(loan, user_id)
        return {
            "id": str(loan.id),
            "status": loan.status,
            "my_role": role,
            "borrower": {
                "id": str(loan.borrower.id),
                "full_name": loan.borrower.full_name,
                "phone_number": loan.borrower.phone_number,
            },
            "lender": {
                "id": str(loan.lender.id),
                "full_name": loan.lender.full_name,
                "phone_number": loan.lender.phone_number,
            } if loan.lender else None,
            "loan_amount": loan.loan_amount,
            "annual_interest_rate": loan.annual_interest_rate,
            "duration_months": loan.duration_months,
            "monthly_installment": loan.monthly_installment,
            "total_repayment": loan.total_repayment,
            "total_interest": loan.total_interest,
            "relationship_type": loan.relationship_type,
            "pcc3_required": loan.pcc3_required,
            "pcc3_warning": self.pcc3_warning(loan),
            "fee_amount": loan.fee_amount,
            "first_payment_date": loan.first_payment_date,
            "current_round": loan.current_round,
            "signed_by_borrower_at": loan.signed_by_borrower_at,
            "signed_by_lender_at": loan.signed_by_lender_at,
            "activated_at": loan.activated_at,
            "created_at": loan.created_at,
            "expires_at": loan.expires_at,
        }
