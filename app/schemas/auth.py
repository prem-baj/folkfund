import re

from pydantic import BaseModel, EmailStr, field_validator


# ── Requests ──────────────────────────────────────────────────────────────────

class RegisterRequest(BaseModel):
    email: EmailStr
    password: str
    phone_number: str

    @field_validator("password")
    @classmethod
    def validate_password(cls, v: str) -> str:
        if len(v) < 8:
            raise ValueError("Hasło musi mieć co najmniej 8 znaków")
        return v

    @field_validator("phone_number")
    @classmethod
    def validate_phone(cls, v: str) -> str:
        v = v.strip()
        if not re.match(r"^\+?[0-9]{9,15}$", v):
            raise ValueError("Nieprawidłowy format numeru telefonu")
        if v.startswith("0"):
            v = "+48" + v[1:]
        elif re.match(r"^48[0-9]{9}$", v):
            v = "+" + v
        elif not v.startswith("+"):
            v = "+" + v
        return v


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class VerifyPhoneRequest(BaseModel):
    phone_number: str
    otp_code: str

    @field_validator("phone_number")
    @classmethod
    def validate_phone(cls, v: str) -> str:
        v = v.strip()
        if not re.match(r"^\+?[0-9]{9,15}$", v):
            raise ValueError("Nieprawidłowy format numeru telefonu")
        if not v.startswith("+"):
            v = "+" + v
        return v

    @field_validator("otp_code")
    @classmethod
    def validate_otp(cls, v: str) -> str:
        v = v.strip()
        if not re.match(r"^\d{6}$", v):
            raise ValueError("Kod OTP musi składać się z 6 cyfr")
        return v


class RefreshTokenRequest(BaseModel):
    refresh_token: str


# ── Responses ─────────────────────────────────────────────────────────────────

class SocialLoginRequest(BaseModel):
    id_token: str  # Provider-issued ID token (or JSON string in dev mode)


class AddPhoneRequest(BaseModel):
    phone_number: str

    @field_validator("phone_number")
    @classmethod
    def validate_phone(cls, v: str) -> str:
        v = v.strip()
        if not re.match(r"^\+?[0-9]{9,15}$", v):
            raise ValueError("Nieprawidłowy format numeru telefonu")
        if not v.startswith("+"):
            v = "+" + v
        return v


class VerifyAddedPhoneRequest(BaseModel):
    phone_number: str
    otp_code: str

    @field_validator("phone_number")
    @classmethod
    def validate_phone(cls, v: str) -> str:
        v = v.strip()
        if not v.startswith("+"):
            v = "+" + v
        return v

    @field_validator("otp_code")
    @classmethod
    def validate_otp(cls, v: str) -> str:
        v = v.strip()
        if not re.match(r"^\d{6}$", v):
            raise ValueError("Kod OTP musi składać się z 6 cyfr")
        return v


class UserBriefResponse(BaseModel):
    id: str
    email: str | None
    phone_number: str | None
    full_name: str | None
    account_type: str
    is_profile_complete: bool
    is_phone_verified: bool

    model_config = {"from_attributes": True}


class AuthTokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserBriefResponse


class RefreshTokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int


class RegisterResponse(BaseModel):
    message: str
    expires_in_seconds: int


class ResendOTPRequest(BaseModel):
    phone_number: str

    @field_validator("phone_number")
    @classmethod
    def validate_phone(cls, v: str) -> str:
        v = v.strip()
        if not re.match(r"^\+?[0-9]{9,15}$", v):
            raise ValueError("Nieprawidłowy format numeru telefonu")
        if not v.startswith("+"):
            v = "+" + v
        return v
