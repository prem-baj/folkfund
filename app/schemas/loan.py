from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.core.config import settings
from app.schemas.enums import (
    InviteChannel,
    LoanStatus,
    RelationshipType,
    Role,
)

# Integer Literal for duration — StrEnum doesn't apply to ints
DurationMonths = Literal[6, 12, 24, 36, 48, 60]

EXEMPT_FROM_PCC3 = {"parent_child", "sibling"}


def _check_pcc3(loan_amount: int, relationship_type: str) -> bool:
    return loan_amount > settings.PCC3_THRESHOLD and relationship_type not in EXEMPT_FROM_PCC3


# ── Requests ──────────────────────────────────────────────────────────────────

class CreateLoanRequest(BaseModel):
    loan_amount: int = Field(..., description="Kwota pożyczki w groszach (np. 500000 = 5000 PLN)")
    annual_interest_rate: int = Field(..., ge=0, le=2400, description="Oprocentowanie w punktach bazowych (np. 600 = 6%)")
    duration_months: DurationMonths = Field(..., description="Okres spłaty w miesiącach")
    relationship_type: RelationshipType = Field(..., description="Typ relacji między stronami")
    first_payment_date: date | None = Field(None, description="Data pierwszej raty (domyślnie miesiąc od dziś)")

    @field_validator("loan_amount")
    @classmethod
    def validate_amount(cls, v: int) -> int:
        if v < settings.MIN_LOAN_AMOUNT or v > settings.MAX_LOAN_AMOUNT:
            raise ValueError(f"Kwota musi być między {settings.MIN_LOAN_AMOUNT//100} a {settings.MAX_LOAN_AMOUNT//100} PLN")
        return v


class InviteLenderRequest(BaseModel):
    channel: InviteChannel = Field(..., description="Kanał zaproszenia")
    lender_contact: str | None = Field(None, description="Email lub telefon pożyczkodawcy (wymagane dla email/whatsapp)")


class ProposeChangesRequest(BaseModel):
    loan_amount: int
    annual_interest_rate: int
    duration_months: int
    comment: str | None = None

    @field_validator("loan_amount")
    @classmethod
    def validate_amount(cls, v: int) -> int:
        if v < settings.MIN_LOAN_AMOUNT or v > settings.MAX_LOAN_AMOUNT:
            raise ValueError("Kwota poza dozwolonym zakresem")
        return v

    @field_validator("annual_interest_rate")
    @classmethod
    def validate_rate(cls, v: int) -> int:
        if v < 0 or v > 2400:
            raise ValueError("Oprocentowanie poza zakresem")
        return v

    @field_validator("duration_months")
    @classmethod
    def validate_duration(cls, v: int) -> int:
        if v not in {6, 12, 24, 36, 48, 60}:
            raise ValueError("Nieprawidłowy okres")
        return v


class DeclineRequest(BaseModel):
    reason: str | None = None


class JoinInvitationRequest(BaseModel):
    phone_number: str
    otp_code: str


# ── Response sub-objects ──────────────────────────────────────────────────────

class UserBriefInLoan(BaseModel):
    id: str
    full_name: str | None
    phone_number: str


class NegotiationRoundResponse(BaseModel):
    round: int
    proposed_by: Role
    loan_amount: int
    annual_interest_rate: int
    duration_months: int
    comment: str | None
    proposed_at: datetime


# ── Loan responses ─────────────────────────────────────────────────────────────

class LoanBriefResponse(BaseModel):
    id: str
    status: LoanStatus
    my_role: Role
    counterparty: UserBriefInLoan | None
    loan_amount: int
    annual_interest_rate: int
    duration_months: int
    next_payment: dict | None
    repayment_progress_percent: int
    created_at: datetime


class LoanDetailResponse(BaseModel):
    id: str
    status: LoanStatus
    my_role: Role
    borrower: UserBriefInLoan
    lender: UserBriefInLoan | None
    loan_amount: int
    annual_interest_rate: int
    duration_months: DurationMonths
    monthly_installment: int
    total_repayment: int
    total_interest: int
    relationship_type: RelationshipType
    pcc3_required: bool
    pcc3_warning: str | None
    fee_amount: int
    first_payment_date: datetime | None
    current_round: int
    signed_by_borrower_at: datetime | None
    signed_by_lender_at: datetime | None
    activated_at: datetime | None
    created_at: datetime
    expires_at: datetime | None


class LoanListResponse(BaseModel):
    data: list[LoanBriefResponse]
    pagination: dict


class InviteResponse(BaseModel):
    invitation_id: str
    token: str
    channel: InviteChannel
    status: Literal["pending", "opened", "used", "expired"]
    deep_link: str | None = None
    scheme_link: str | None = None
    qr_code_url: str | None = None
    expires_at: datetime


class InvitationPreviewResponse(BaseModel):
    invitation_id: str
    loan_preview: dict
    borrower_name: str | None
    pcc3_required: bool
    expires_at: datetime
    is_expired: bool


class ProposeChangesResponse(BaseModel):
    loan_id: str
    status: LoanStatus
    current_round: int
    rounds_remaining: int
    proposal: dict


class NegotiationHistoryResponse(BaseModel):
    loan_id: str
    rounds: list[NegotiationRoundResponse]


class JoinInvitationResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int
    user: dict
    loan_id: str
    redirect_to: str = "loan_proposal"
