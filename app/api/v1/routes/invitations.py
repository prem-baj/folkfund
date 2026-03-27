from fastapi import APIRouter

from app.core.dependencies import DB, CurrentUserID, Redis
from app.core.exceptions import InvitationNotFoundError, ValidationError
from app.schemas.loan import (
    InvitationPreviewResponse,
    JoinInvitationRequest,
    JoinInvitationResponse,
)
from app.services.auth_service import AuthService
from app.services.invitation_service import InvitationService
from app.services.otp_service import OTPService
from app.services.push_notifications import notify_lender_joined
from app.services.user_service import UserService

router = APIRouter(prefix="/invitations", tags=["Invitations"])


@router.get(
    "/{token}",
    response_model=InvitationPreviewResponse,
    summary="Podgląd zaproszenia (publiczny)",
)
async def get_invitation_preview(token: str, db: DB) -> InvitationPreviewResponse:
    """
    Public endpoint — no auth required.
    Returns loan preview for the lender to review before accepting.
    """
    inv_svc = InvitationService(db)
    invitation = await inv_svc.get_by_token(token)
    await inv_svc.mark_opened(invitation)
    preview = inv_svc.build_preview_response(invitation)
    return InvitationPreviewResponse(**preview)


@router.post(
    "/{token}/join",
    response_model=JoinInvitationResponse,
    summary="Lender dołącza przez zaproszenie (OTP)",
)
async def join_invitation(
    token: str,
    body: JoinInvitationRequest,
    db: DB,
    redis: Redis,
) -> JoinInvitationResponse:
    """
    Lender verifies OTP and is attached to the loan.
    Creates a lightweight account if the phone number is new.
    Returns JWT tokens like a normal login.
    """
    # 1. Load invitation
    inv_svc = InvitationService(db)
    invitation = await inv_svc.get_by_token(token)

    if invitation.is_expired:
        raise InvitationNotFoundError()

    loan = invitation.loan

    # 2. Verify OTP
    otp_svc = OTPService(redis)
    await otp_svc.verify(body.phone_number, body.otp_code)

    # 3. Get or create lender (lightweight account)
    user_svc = UserService(db)
    user, _ = await user_svc.get_or_create(body.phone_number, account_type="lightweight")

    # 4. Attach lender to loan (idempotent if same user)
    is_new_lender = loan.lender_id is None
    if is_new_lender:
        await inv_svc.attach_lender(loan, str(user.id))
    elif str(loan.lender_id) != str(user.id):
        raise ValidationError("Zaproszenie zostało już wykorzystane przez innego użytkownika")

    # 5. Notify borrower
    if is_new_lender:
        await notify_lender_joined(
            borrower_id=str(loan.borrower_id),
            lender_name=user.full_name or user.phone_number or "Nowy użytkownik",
            loan_id=str(loan.id),
        )

    # 6. Issue JWT tokens
    auth_svc = AuthService(redis)
    tokens = auth_svc.issue_tokens(str(user.id))

    return JoinInvitationResponse(
        access_token=tokens["access_token"],
        refresh_token=tokens["refresh_token"],
        token_type="bearer",
        expires_in=tokens["expires_in"],
        user={
            "id": str(user.id),
            "phone_number": user.phone_number,
            "account_type": user.account_type,
            "is_profile_complete": user.is_profile_complete,
        },
        loan_id=str(loan.id),
        redirect_to="loan_proposal",
    )


@router.post(
    "/{token}/join-authenticated",
    summary="Lender z kontem dołącza przez zaproszenie (JWT)",
)
async def join_invitation_authenticated(
    token: str,
    user_id: CurrentUserID,
    db: DB,
) -> dict:
    """
    For lenders who already have an email+password account.
    Attaches the authenticated user as the lender on the loan.
    """
    inv_svc = InvitationService(db)
    invitation = await inv_svc.get_by_token(token)

    if invitation.is_expired:
        raise InvitationNotFoundError()

    loan = invitation.loan

    is_new_lender = loan.lender_id is None
    if is_new_lender:
        await inv_svc.attach_lender(loan, user_id)
    elif str(loan.lender_id) != user_id:
        raise ValidationError("Zaproszenie zostało już wykorzystane przez innego użytkownika")

    # Notify borrower
    if is_new_lender:
        user_svc = UserService(db)
        lender = await user_svc.get_by_id(user_id)
        await notify_lender_joined(
            borrower_id=str(loan.borrower_id),
            lender_name=lender.full_name or lender.phone_number or "Nowy użytkownik",
            loan_id=str(loan.id),
        )

    return {
        "loan_id": str(loan.id),
        "redirect_to": "loan_proposal",
        "message": "Dołączono do umowy jako pożyczkodawca.",
    }
