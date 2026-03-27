from datetime import date
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from app.core.config import settings

DurationMonths = Literal[6, 12, 24, 36, 48, 60]


# ── Requests ──────────────────────────────────────────────────────────────────

class CalculateRequest(BaseModel):
    loan_amount: int = Field(..., description="Kwota pożyczki w groszach (np. 500000 = 5000 PLN)")
    annual_interest_rate: int = Field(..., ge=0, le=2400, description="Oprocentowanie w punktach bazowych (np. 600 = 6%)")
    duration_months: DurationMonths = Field(..., description="Okres spłaty w miesiącach")
    first_payment_date: date | None = Field(None, description="Data pierwszej raty")

    @field_validator("loan_amount")
    @classmethod
    def validate_amount(cls, v: int) -> int:
        if v < settings.MIN_LOAN_AMOUNT:
            raise ValueError(f"Kwota pożyczki musi wynosić co najmniej {settings.MIN_LOAN_AMOUNT // 100} PLN")
        if v > settings.MAX_LOAN_AMOUNT:
            raise ValueError(f"Kwota pożyczki nie może przekraczać {settings.MAX_LOAN_AMOUNT // 100} PLN")
        return v


class FeeRequest(BaseModel):
    loan_amount: int

    @field_validator("loan_amount")
    @classmethod
    def validate_amount(cls, v: int) -> int:
        if v <= 0:
            raise ValueError("Kwota pożyczki musi być większa od 0")
        return v


# ── Response sub-objects ──────────────────────────────────────────────────────

class InstallmentResponse(BaseModel):
    month: int
    payment_date: str
    installment: int
    principal: int
    interest: int
    balance_after: int


class FeeResponse(BaseModel):
    amount: int
    calculation: str


class BankComparisonResponse(BaseModel):
    bank_rate: int
    bank_monthly_installment: int
    bank_total_repayment: int
    borrower_savings: int
    lender_extra_vs_savings_account: int


# ── Responses ─────────────────────────────────────────────────────────────────

class CalculateResponse(BaseModel):
    loan_amount: int
    annual_interest_rate: int
    duration_months: int
    monthly_installment: int
    total_repayment: int
    total_interest: int
    lender_effective_annual_return: int
    fee: FeeResponse
    bank_comparison: BankComparisonResponse
    amortization_table: list[InstallmentResponse]


class NBPRateResponse(BaseModel):
    reference_rate: int
    max_loan_rate: int
    effective_date: str
    source: str
    cached_at: str | None


class FeeCalculationResponse(BaseModel):
    loan_amount: int
    fee_amount: int
    fee_formula: str
    fee_breakdown: dict
