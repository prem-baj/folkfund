from datetime import datetime

from fastapi import APIRouter
from pydantic import BaseModel, field_validator

from app.core.dependencies import DB, CurrentUserID
from app.core.exceptions import ForbiddenError
from app.schemas.enums import RequestStatus
from app.services.loan_service import LoanService
from app.services.overpayment_service import OverpaymentService

router = APIRouter(prefix="/loans", tags=["Overpayments"])


# ── Request ───────────────────────────────────────────────────────────────────

class CreateOverpaymentRequest(BaseModel):
    amount: int  # grosze
    note: str | None = None

    @field_validator("amount")
    @classmethod
    def validate_amount(cls, v: int) -> int:
        if v <= 0:
            raise ValueError("Kwota nadpłaty musi być większa od 0")
        return v


# ── Response ──────────────────────────────────────────────────────────────────

class OverpaymentResponse(BaseModel):
    id: str
    loan_id: str
    requested_by_id: str
    amount: int
    note: str | None
    status: RequestStatus
    created_at: str
    resolved_at: str | None


class OverpaymentListResponse(BaseModel):
    loan_id: str
    overpayments: list[OverpaymentResponse]
    total: int
    total_confirmed: int  # grosze — sum of confirmed overpayments


@router.post(
    "/{loan_id}/overpayments",
    status_code=201,
    summary="Pożyczkobiorca zgłasza nadpłatę",
    response_model=OverpaymentResponse,
)
async def create_overpayment(
    loan_id: str,
    body: CreateOverpaymentRequest,
    user_id: CurrentUserID,
    db: DB,
) -> dict:
    """
    Borrower reports paying more than the scheduled installment.
    Lender must confirm or decline.
    """
    loan_svc = LoanService(db)
    loan = await loan_svc.get_by_id(loan_id)

    svc = OverpaymentService(db)
    op = await svc.create(loan, user_id, body.amount, body.note)
    return svc.to_dict(op)


@router.get("/{loan_id}/overpayments", summary="Lista nadpłat dla umowy", response_model=OverpaymentListResponse)
async def list_overpayments(
    loan_id: str,
    user_id: CurrentUserID,
    db: DB,
) -> dict:
    loan_svc = LoanService(db)
    loan = await loan_svc.get_by_id(loan_id)
    loan_svc.get_role(loan, user_id)

    svc = OverpaymentService(db)
    overpayments = await svc.get_for_loan(loan_id)
    return {
        "loan_id": loan_id,
        "overpayments": [svc.to_dict(op) for op in overpayments],
        "total": len(overpayments),
        "total_confirmed": sum(op.amount for op in overpayments if op.status == "confirmed"),
    }


@router.post(
    "/{loan_id}/overpayments/{overpayment_id}/confirm",
    summary="Pożyczkodawca potwierdza nadpłatę",
    response_model=OverpaymentResponse,
)
async def confirm_overpayment(
    loan_id: str,
    overpayment_id: str,
    user_id: CurrentUserID,
    db: DB,
) -> dict:
    svc = OverpaymentService(db)
    op = await svc.get_by_id(overpayment_id)
    if str(op.loan_id) != loan_id:
        raise ForbiddenError("Nadpłata nie należy do tej umowy")
    op = await svc.confirm(op, user_id)
    return svc.to_dict(op)


@router.post(
    "/{loan_id}/overpayments/{overpayment_id}/decline",
    summary="Pożyczkodawca odrzuca nadpłatę",
    response_model=OverpaymentResponse,
)
async def decline_overpayment(
    loan_id: str,
    overpayment_id: str,
    user_id: CurrentUserID,
    db: DB,
) -> dict:
    svc = OverpaymentService(db)
    op = await svc.get_by_id(overpayment_id)
    if str(op.loan_id) != loan_id:
        raise ForbiddenError("Nadpłata nie należy do tej umowy")
    op = await svc.decline(op, user_id)
    return svc.to_dict(op)
