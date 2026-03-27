from fastapi import APIRouter
from pydantic import BaseModel

from app.core.dependencies import DB, CurrentUserID
from app.core.exceptions import ForbiddenError
from app.schemas.enums import RequestStatus
from app.services.early_repayment_service import EarlyRepaymentService
from app.services.loan_service import LoanService

router = APIRouter(prefix="/loans", tags=["Early Repayment"])


# ── Request ───────────────────────────────────────────────────────────────────

class CreateEarlyRepaymentRequest(BaseModel):
    note: str | None = None


# ── Response ──────────────────────────────────────────────────────────────────

class EarlyRepaymentResponse(BaseModel):
    id: str
    loan_id: str
    requested_by_id: str
    remaining_balance: int   # grosze — balance at time of request
    note: str | None
    status: RequestStatus
    created_at: str
    resolved_at: str | None
    # only present in confirm response:
    loan_completed: bool = False
    message: str | None = None


class EarlyRepaymentListResponse(BaseModel):
    loan_id: str
    early_repayments: list[EarlyRepaymentResponse]


@router.post(
    "/{loan_id}/early-repayment",
    status_code=201,
    summary="Pożyczkobiorca składa wniosek o wcześniejszą spłatę",
    response_model=EarlyRepaymentResponse,
)
async def create_early_repayment(
    loan_id: str,
    body: CreateEarlyRepaymentRequest,
    user_id: CurrentUserID,
    db: DB,
) -> dict:
    """
    Borrower requests to pay off the entire remaining balance at once.
    The remaining_balance is calculated at the time of the request.
    Lender must confirm or decline.
    """
    loan_svc = LoanService(db)
    loan = await loan_svc.get_by_id(loan_id)

    svc = EarlyRepaymentService(db)
    er = await svc.create(loan, user_id, body.note)
    return svc.to_dict(er)


@router.get("/{loan_id}/early-repayment", summary="Historia wniosków o wcześniejszą spłatę", response_model=EarlyRepaymentListResponse)
async def list_early_repayments(
    loan_id: str,
    user_id: CurrentUserID,
    db: DB,
) -> dict:
    loan_svc = LoanService(db)
    loan = await loan_svc.get_by_id(loan_id)
    loan_svc.get_role(loan, user_id)

    svc = EarlyRepaymentService(db)
    items = await svc.get_for_loan(loan_id)
    return {"loan_id": loan_id, "early_repayments": [svc.to_dict(er) for er in items]}


@router.post(
    "/{loan_id}/early-repayment/{er_id}/confirm",
    summary="Pożyczkodawca potwierdza wcześniejszą spłatę",
    response_model=EarlyRepaymentResponse,
)
async def confirm_early_repayment(
    loan_id: str,
    er_id: str,
    user_id: CurrentUserID,
    db: DB,
) -> dict:
    """
    Lender confirms receipt of full remaining balance.
    All remaining payments are marked confirmed and loan status → completed.
    """
    svc = EarlyRepaymentService(db)
    er = await svc.get_by_id(er_id)
    if str(er.loan_id) != loan_id:
        raise ForbiddenError("Wniosek nie należy do tej umowy")
    er = await svc.confirm(er, user_id)
    result = svc.to_dict(er)
    result["loan_completed"] = True
    result["message"] = "Pożyczka spłacona wcześniej. Gratulacje! 🎉"
    return result


@router.post(
    "/{loan_id}/early-repayment/{er_id}/decline",
    summary="Pożyczkodawca odrzuca wniosek o wcześniejszą spłatę",
    response_model=EarlyRepaymentResponse,
)
async def decline_early_repayment(
    loan_id: str,
    er_id: str,
    user_id: CurrentUserID,
    db: DB,
) -> dict:
    """
    Lender declines — normal repayment schedule continues unchanged.
    """
    svc = EarlyRepaymentService(db)
    er = await svc.get_by_id(er_id)
    if str(er.loan_id) != loan_id:
        raise ForbiddenError("Wniosek nie należy do tej umowy")
    er = await svc.decline(er, user_id)
    return svc.to_dict(er)
