from fastapi import APIRouter

from app.core.dependencies import DB, CurrentUserID, Redis
from app.schemas.signing import (
    ConfirmSigningRequest,
    ConfirmSigningResponse,
    RequestSigningCodeResponse,
)
from app.services.loan_service import LoanService
from app.services.push_notifications import notify_loan_activated
from app.services.signing_service import SigningService

router = APIRouter(prefix="/loans", tags=["Signing"])


@router.post(
    "/{loan_id}/sign/request-code",
    response_model=RequestSigningCodeResponse,
    summary="Wyślij kod podpisania (SMS)",
)
async def request_signing_code(
    loan_id: str,
    user_id: CurrentUserID,
    db: DB,
    redis: Redis,
) -> RequestSigningCodeResponse:
    """
    Sends a 6-digit signing code via SMS to the authenticated user.
    Borrower must sign first, then lender.
    """
    loan_svc = LoanService(db)
    loan = await loan_svc.get_by_id(loan_id)

    signing_svc = SigningService(db, redis)
    result = await signing_svc.request_code(loan, user_id)

    return RequestSigningCodeResponse(**result)


@router.post(
    "/{loan_id}/sign/confirm",
    response_model=ConfirmSigningResponse,
    summary="Potwierdź podpisanie kodem SMS",
)
async def confirm_signing(
    loan_id: str,
    body: ConfirmSigningRequest,
    user_id: CurrentUserID,
    db: DB,
    redis: Redis,
) -> ConfirmSigningResponse:
    """
    Verifies the SMS code and marks the party as signed.
    When both parties sign, loan status → 'active'.
    """
    loan_svc = LoanService(db)
    loan = await loan_svc.get_by_id(loan_id)

    signing_svc = SigningService(db, redis)
    result = await signing_svc.confirm_signing(loan, user_id, body.code)

    if result.get("status") == "active" and loan.lender_id:
        await notify_loan_activated(
            borrower_id=str(loan.borrower_id),
            lender_id=str(loan.lender_id),
            loan_id=loan_id,
        )

    return ConfirmSigningResponse(**result)
