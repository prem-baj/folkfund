from pydantic import BaseModel

from app.schemas.enums import LoanStatus, PaymentStatus


# ── Shared sub-models ──────────────────────────────────────────────────────────

class UserBrief(BaseModel):
    id: str
    full_name: str | None
    phone_number: str


class NextPaymentBrief(BaseModel):
    payment_id: str
    installment_number: int
    due_date: str
    amount: int          # grosze
    amount_pln: str
    status: PaymentStatus
    days_until_due: int  # negative = overdue


class PaymentProgress(BaseModel):
    total_installments: int
    confirmed: int
    remaining: int
    progress_percent: int
    total_paid: int       # grosze — sum of confirmed payments
    total_remaining: int  # grosze


class AwaitingConfirmation(BaseModel):
    payment_id: str
    loan_id: str
    borrower: UserBrief
    installment_number: int
    amount: int
    amount_pln: str
    paid_reported_at: str
    hours_since_report: int


# ── Borrower active loan card ──────────────────────────────────────────────────

class BorrowerLoanCard(BaseModel):
    loan_id: str
    status: LoanStatus
    loan_amount: int
    loan_amount_pln: str
    monthly_installment: int
    monthly_installment_pln: str
    duration_months: int
    annual_interest_rate: int     # bps
    lender: UserBrief | None
    next_payment: NextPaymentBrief | None
    progress: PaymentProgress | None
    fee_paid: bool
    activated_at: str | None
    created_at: str


# ── Lender active loan card ────────────────────────────────────────────────────

class LenderLoanCard(BaseModel):
    loan_id: str
    status: LoanStatus
    loan_amount: int
    loan_amount_pln: str
    monthly_installment: int
    monthly_installment_pln: str
    duration_months: int
    annual_interest_rate: int
    borrower: UserBrief
    next_payment: NextPaymentBrief | None
    progress: PaymentProgress | None
    activated_at: str | None
    created_at: str


# ── Summary blocks ─────────────────────────────────────────────────────────────

class BorrowerSummary(BaseModel):
    total_loans: int
    active_loans: int
    completed_loans: int
    pending_loans: int      # awaiting_lender + in_negotiation + ready_to_sign
    cancelled_expired: int
    total_borrowed: int     # grosze — sum of loan_amount for active+completed
    total_paid: int         # grosze — sum of confirmed payments
    total_remaining: int    # grosze


class LenderSummary(BaseModel):
    total_loans: int
    active_loans: int
    completed_loans: int
    pending_loans: int
    cancelled_expired: int
    total_lent: int         # grosze — sum of loan_amount for active+completed
    total_received: int     # grosze — sum of confirmed payments
    total_expected: int     # grosze — total_lent - total_received


# ── Top-level dashboard responses ─────────────────────────────────────────────

class BorrowerDashboardResponse(BaseModel):
    summary: BorrowerSummary
    active_loans: list[BorrowerLoanCard]
    pending_loans: list[BorrowerLoanCard]    # all statuses except active/completed/expired/cancelled
    recent_completed: list[BorrowerLoanCard]  # last 5 completed


class LenderDashboardResponse(BaseModel):
    summary: LenderSummary
    active_loans: list[LenderLoanCard]
    pending_loans: list[LenderLoanCard]
    awaiting_confirmation: list[AwaitingConfirmation]  # payments needing lender action
    recent_completed: list[LenderLoanCard]


class CombinedDashboardResponse(BaseModel):
    borrower: BorrowerDashboardResponse
    lender: LenderDashboardResponse
