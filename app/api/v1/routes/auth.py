from fastapi import APIRouter, Depends, Request, Response

from app.core.dependencies import DB, CurrentUserID, Redis
from app.core.exceptions import ConflictError, UnauthorizedError, ValidationError
from app.core.rate_limit import make_rate_limiter
from app.core.security import hash_password, verify_password
from app.schemas.auth import (
    AddPhoneRequest,
    AuthTokenResponse,
    LoginRequest,
    RefreshTokenRequest,
    RefreshTokenResponse,
    RegisterRequest,
    RegisterResponse,
    ResendOTPRequest,
    SocialLoginRequest,
    VerifyAddedPhoneRequest,
    VerifyPhoneRequest,
)
from app.services.audit_service import AuditService
from app.services.auth_service import AuthService
from app.services.otp_service import OTPService
from app.services.sms_service import SMSService
from app.services.social_auth_service import SocialAuthService
from app.services.user_service import UserService

router = APIRouter(prefix="/auth", tags=["Auth"])


def _user_response(user_data: dict) -> dict:
    return {
        "id": user_data["id"],
        "email": user_data["email"],
        "phone_number": user_data["phone_number"],
        "full_name": user_data["full_name"],
        "account_type": user_data["account_type"],
        "is_profile_complete": user_data["is_profile_complete"],
        "is_phone_verified": user_data["is_phone_verified"],
    }


# ── Email + password registration / login ─────────────────────────────────────

@router.post(
    "/register",
    response_model=RegisterResponse,
    status_code=201,
    summary="Zarejestruj konto (email + hasło + numer telefonu)",
    dependencies=[Depends(make_rate_limiter(5, 60))],
)
async def register(body: RegisterRequest, db: DB, redis: Redis, request: Request) -> RegisterResponse:
    """Creates a new account and sends an SMS OTP to verify the phone number."""
    user_service = UserService(db)

    if await user_service.get_by_email(body.email):
        raise ConflictError("Konto z tym adresem email już istnieje")
    if await user_service.get_by_phone(body.phone_number):
        raise ConflictError("Konto z tym numerem telefonu już istnieje")

    pw_hash = hash_password(body.password)
    await user_service.create_user(body.email, pw_hash, body.phone_number)

    audit = AuditService(db)
    await audit.log(
        "register",
        request=request,
        extra={"email": body.email, "phone": body.phone_number},
    )
    await db.commit()

    otp_service = OTPService(redis)
    sms_service = SMSService()
    code = await otp_service.generate_and_store(body.phone_number)
    await sms_service.send_otp(body.phone_number, code)

    return RegisterResponse(
        message="Kod weryfikacyjny wysłany na " + body.phone_number,
        expires_in_seconds=300,
    )


@router.post(
    "/verify-phone",
    response_model=AuthTokenResponse,
    summary="Zweryfikuj numer telefonu i aktywuj konto",
    dependencies=[Depends(make_rate_limiter(5, 60))],
)
async def verify_phone(body: VerifyPhoneRequest, db: DB, redis: Redis, request: Request) -> AuthTokenResponse:
    """Verifies the OTP sent during registration. Activates the account and returns JWT tokens."""
    otp_service = OTPService(redis)
    await otp_service.verify(body.phone_number, body.otp_code)

    user_service = UserService(db)
    user = await user_service.get_by_phone(body.phone_number)
    if not user:
        raise UnauthorizedError("Konto nie istnieje")

    await user_service.mark_phone_verified(str(user.id))

    audit = AuditService(db)
    await audit.log("phone_verified", user_id=str(user.id), request=request)
    await db.commit()

    auth_service = AuthService(redis)
    tokens = auth_service.issue_tokens(str(user.id))
    return AuthTokenResponse(
        access_token=tokens["access_token"],
        refresh_token=tokens["refresh_token"],
        token_type="bearer",
        expires_in=tokens["expires_in"],
        user=_user_response(user_service.to_response_dict(user)),
    )


@router.post(
    "/login",
    response_model=AuthTokenResponse,
    summary="Zaloguj się (email + hasło)",
    dependencies=[Depends(make_rate_limiter(10, 60))],
)
async def login(body: LoginRequest, db: DB, redis: Redis, request: Request) -> AuthTokenResponse:
    """Authenticates with email and password. Requires phone to be verified."""
    user_service = UserService(db)
    user = await user_service.get_by_email(body.email)
    audit = AuditService(db)

    if not user or not user.password_hash or not verify_password(body.password, user.password_hash):
        await audit.log("login_failed", request=request, extra={"email": body.email})
        await db.commit()
        raise UnauthorizedError("Nieprawidłowy email lub hasło")

    if not user.is_phone_verified:
        raise UnauthorizedError("Numer telefonu nie został zweryfikowany")

    await audit.log("login_success", user_id=str(user.id), request=request)
    await db.commit()

    auth_service = AuthService(redis)
    tokens = auth_service.issue_tokens(str(user.id))
    return AuthTokenResponse(
        access_token=tokens["access_token"],
        refresh_token=tokens["refresh_token"],
        token_type="bearer",
        expires_in=tokens["expires_in"],
        user=_user_response(user_service.to_response_dict(user)),
    )


# ── Social login ──────────────────────────────────────────────────────────────

@router.post(
    "/google",
    response_model=AuthTokenResponse,
    summary="Zaloguj przez Google",
    dependencies=[Depends(make_rate_limiter(20, 60))],
)
async def login_google(body: SocialLoginRequest, db: DB, redis: Redis, request: Request) -> AuthTokenResponse:
    """
    Verify a Google ID token. Creates account on first login.
    If phone not yet verified, is_phone_verified=false is returned —
    mobile app should prompt for phone + OTP via /auth/phone/* endpoints.
    """
    social_svc = SocialAuthService()
    try:
        info = social_svc.verify_google_token(body.id_token)
    except ValueError as exc:
        raise UnauthorizedError(str(exc))

    user_svc = UserService(db)
    user, created = await user_svc.get_or_create_social_user(
        provider="google",
        provider_id=info.provider_id,
        email=info.email,
        full_name=info.full_name,
    )

    audit = AuditService(db)
    await audit.log(
        "social_login",
        user_id=str(user.id),
        request=request,
        extra={"provider": "google", "created": created},
    )
    await db.commit()

    auth_service = AuthService(redis)
    tokens = auth_service.issue_tokens(str(user.id))
    return AuthTokenResponse(
        access_token=tokens["access_token"],
        refresh_token=tokens["refresh_token"],
        token_type="bearer",
        expires_in=tokens["expires_in"],
        user=_user_response(user_svc.to_response_dict(user)),
    )


@router.post(
    "/apple",
    response_model=AuthTokenResponse,
    summary="Zaloguj przez Apple",
    dependencies=[Depends(make_rate_limiter(20, 60))],
)
async def login_apple(body: SocialLoginRequest, db: DB, redis: Redis, request: Request) -> AuthTokenResponse:
    """
    Verify an Apple ID token. Creates account on first login.
    Same phone verification flow as Google.
    """
    social_svc = SocialAuthService()
    try:
        info = await social_svc.verify_apple_token(body.id_token)
    except ValueError as exc:
        raise UnauthorizedError(str(exc))

    user_svc = UserService(db)
    user, created = await user_svc.get_or_create_social_user(
        provider="apple",
        provider_id=info.provider_id,
        email=info.email,
        full_name=info.full_name,
    )

    audit = AuditService(db)
    await audit.log(
        "social_login",
        user_id=str(user.id),
        request=request,
        extra={"provider": "apple", "created": created},
    )
    await db.commit()

    auth_service = AuthService(redis)
    tokens = auth_service.issue_tokens(str(user.id))
    return AuthTokenResponse(
        access_token=tokens["access_token"],
        refresh_token=tokens["refresh_token"],
        token_type="bearer",
        expires_in=tokens["expires_in"],
        user=_user_response(user_svc.to_response_dict(user)),
    )


# ── Resend OTP (public — no auth required) ────────────────────────────────────

@router.post(
    "/resend-otp",
    response_model=RegisterResponse,
    summary="Wyślij OTP ponownie (niezalogowany)",
    dependencies=[Depends(make_rate_limiter(3, 60))],
)
async def resend_otp(body: ResendOTPRequest, db: DB, redis: Redis) -> RegisterResponse:
    """
    Public endpoint. Resends OTP to phone number during registration flow.
    Use when the code expired or was never received.
    60-second cooldown and 5-minute TTL enforced by OTPService.
    """
    user_svc = UserService(db)
    user = await user_svc.get_by_phone(body.phone_number)

    # Return same response regardless of whether number exists (prevent enumeration)
    if not user or user.is_phone_verified:
        return RegisterResponse(
            message="Jeśli numer jest zarejestrowany i niezweryfikowany, kod zostanie wysłany.",
            expires_in_seconds=300,
        )

    otp_svc = OTPService(redis)
    sms_svc = SMSService()
    code = await otp_svc.generate_and_store(body.phone_number)
    await sms_svc.send_otp(body.phone_number, code)

    return RegisterResponse(
        message="Kod weryfikacyjny wysłany na " + body.phone_number,
        expires_in_seconds=300,
    )


# ── Phone attachment for social login users ────────────────────────────────────

@router.post(
    "/phone/request-otp",
    response_model=RegisterResponse,
    summary="Wyślij OTP na numer (dla kont społecznościowych)",
    dependencies=[Depends(make_rate_limiter(3, 60))],
)
async def request_phone_otp(
    body: AddPhoneRequest,
    user_id: CurrentUserID,
    db: DB,
    redis: Redis,
) -> RegisterResponse:
    """
    Authenticated. For social login users who haven't verified a phone yet.
    Sends OTP to the given phone number. Follow up with /auth/phone/verify.
    """
    user_svc = UserService(db)
    user = await user_svc.get_by_id(user_id)

    if user.is_phone_verified:
        raise ValidationError("Numer telefonu jest już zweryfikowany", field="phone_number")

    existing = await user_svc.get_by_phone(body.phone_number)
    if existing and str(existing.id) != user_id:
        raise ConflictError("Ten numer telefonu jest już zajęty")

    otp_svc = OTPService(redis)
    sms_svc = SMSService()
    code = await otp_svc.generate_and_store(body.phone_number)
    await sms_svc.send_otp(body.phone_number, code)

    return RegisterResponse(
        message="Kod weryfikacyjny wysłany na " + body.phone_number,
        expires_in_seconds=300,
    )


@router.post(
    "/phone/verify",
    response_model=AuthTokenResponse,
    summary="Zweryfikuj i dołącz numer telefonu (dla kont społecznościowych)",
    dependencies=[Depends(make_rate_limiter(5, 60))],
)
async def verify_added_phone(
    body: VerifyAddedPhoneRequest,
    user_id: CurrentUserID,
    db: DB,
    redis: Redis,
    request: Request,
) -> AuthTokenResponse:
    """
    Authenticated. Verifies OTP and attaches phone to the social account.
    After this call is_phone_verified=true and user can use signing.
    """
    user_svc = UserService(db)
    user = await user_svc.get_by_id(user_id)

    if user.is_phone_verified:
        raise ValidationError("Numer telefonu jest już zweryfikowany", field="phone_number")

    otp_svc = OTPService(redis)
    await otp_svc.verify(body.phone_number, body.otp_code)

    await user_svc.attach_phone(user_id, body.phone_number)

    audit = AuditService(db)
    await audit.log("phone_verified", user_id=user_id, request=request)
    await db.commit()

    auth_service = AuthService(redis)
    tokens = auth_service.issue_tokens(user_id)
    return AuthTokenResponse(
        access_token=tokens["access_token"],
        refresh_token=tokens["refresh_token"],
        token_type="bearer",
        expires_in=tokens["expires_in"],
        user=_user_response(user_svc.to_response_dict(user)),
    )


# ── Token management ──────────────────────────────────────────────────────────

@router.post("/refresh", response_model=RefreshTokenResponse, summary="Odśwież access token")
async def refresh_token(body: RefreshTokenRequest, redis: Redis) -> RefreshTokenResponse:
    """Issues a new access token using a valid refresh token."""
    auth_service = AuthService(redis)
    result = await auth_service.refresh(body.refresh_token)
    return RefreshTokenResponse(**result)


@router.post("/logout", status_code=204, summary="Wyloguj (unieważnij refresh token)")
async def logout(body: RefreshTokenRequest, redis: Redis) -> Response:
    """Blacklists the refresh token. Access token expires naturally (15 min TTL)."""
    auth_service = AuthService(redis)
    await auth_service.logout(body.refresh_token)
    return Response(status_code=204)
