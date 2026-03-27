from fastapi import APIRouter

from app.core.config import settings
from app.core.dependencies import Redis
from app.core.exceptions import InterestRateTooHighError
from app.schemas.calculator import (
    BankComparisonResponse,
    CalculateRequest,
    CalculateResponse,
    FeeCalculationResponse,
    FeeRequest,
    FeeResponse,
    InstallmentResponse,
    NBPRateResponse,
)
from app.services.calculator_service import LoanCalculatorService
from app.services.nbp_service import NBPService

router = APIRouter(prefix="/calculator", tags=["Calculator"])

# All calculator endpoints are PUBLIC — no auth required


@router.post(
    "/calculate",
    response_model=CalculateResponse,
    summary="Oblicz harmonogram spłat pożyczki",
)
async def calculate(
    body: CalculateRequest,
    redis: Redis,
) -> CalculateResponse:
    """
    Public endpoint. Calculates full annuity schedule.
    Validates interest rate against current NBP max (2× reference rate).
    """
    # 1. Validate interest rate against NBP max
    nbp = NBPService(redis)
    nbp_data = await nbp.get_reference_rate()
    max_rate = nbp_data["max_loan_rate"]

    if body.annual_interest_rate > max_rate:
        raise InterestRateTooHighError(
            requested_rate=body.annual_interest_rate,
            max_allowed=max_rate,
            nbp_rate=nbp_data["reference_rate"],
        )

    # 2. Calculate
    svc = LoanCalculatorService()
    result = svc.calculate(
        loan_amount=body.loan_amount,
        annual_interest_rate_bps=body.annual_interest_rate,
        duration_months=body.duration_months,
        first_payment_date=body.first_payment_date,
    )

    return CalculateResponse(
        loan_amount=result.loan_amount,
        annual_interest_rate=result.annual_interest_rate,
        duration_months=result.duration_months,
        monthly_installment=result.monthly_installment,
        total_repayment=result.total_repayment,
        total_interest=result.total_interest,
        lender_effective_annual_return=result.lender_effective_annual_return,
        fee=FeeResponse(**result.fee),
        bank_comparison=BankComparisonResponse(**result.bank_comparison),
        amortization_table=[
            InstallmentResponse(
                month=row.month,
                payment_date=row.payment_date,
                installment=row.installment,
                principal=row.principal,
                interest=row.interest,
                balance_after=row.balance_after,
            )
            for row in result.amortization_table
        ],
    )


@router.get(
    "/nbp-rate",
    response_model=NBPRateResponse,
    summary="Aktualna stopa referencyjna NBP i max oprocentowanie",
)
async def get_nbp_rate(redis: Redis) -> NBPRateResponse:
    """
    Returns current NBP reference rate and derived max loan rate.
    Cached in Redis for 24h.
    """
    nbp = NBPService(redis)
    data = await nbp.get_reference_rate()
    return NBPRateResponse(**data)


@router.post(
    "/fee",
    response_model=FeeCalculationResponse,
    summary="Oblicz opłatę za umowę",
)
async def calculate_fee(body: FeeRequest) -> FeeCalculationResponse:
    """
    Calculates the agreement fee: max(9 PLN, min(99 PLN, amount × 0.3%)).
    All values in grosze.
    """
    raw = round(body.loan_amount * settings.FEE_RATE)
    fee = max(settings.MIN_FEE, min(settings.MAX_FEE, raw))

    return FeeCalculationResponse(
        loan_amount=body.loan_amount,
        fee_amount=fee,
        fee_formula="max(900, min(9900, loan_amount × 0.003))",
        fee_breakdown={
            "raw_calculation": raw,
            "minimum": settings.MIN_FEE,
            "maximum": settings.MAX_FEE,
            "applied": fee,
        },
    )
