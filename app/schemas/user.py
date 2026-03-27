import re
import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, EmailStr, Field, field_validator

from app.schemas.enums import AccountType


# ── Nested schemas ─────────────────────────────────────────────────────────────

class AddressSchema(BaseModel):
    street: str
    city: str
    postal_code: str
    country: str = "PL"

    @field_validator("postal_code")
    @classmethod
    def validate_postal_code(cls, v: str) -> str:
        v = v.strip()
        if not re.match(r"^\d{2}-\d{3}$", v):
            raise ValueError("Nieprawidłowy format kodu pocztowego (XX-XXX)")
        return v


class AddressOptionalSchema(BaseModel):
    street: str | None = None
    city: str | None = None
    postal_code: str | None = None
    country: str = "PL"


# ── Request schemas ────────────────────────────────────────────────────────────

class UpdateUserRequest(BaseModel):
    full_name: str | None = None
    email: str | None = None
    pesel: str | None = None
    address: AddressOptionalSchema | None = None

    @field_validator("full_name")
    @classmethod
    def validate_full_name(cls, v: str | None) -> str | None:
        if v is not None:
            v = v.strip()
            if len(v) < 2:
                raise ValueError("Imię i nazwisko musi mieć co najmniej 2 znaki")
        return v

    @field_validator("pesel")
    @classmethod
    def validate_pesel(cls, v: str | None) -> str | None:
        if v is not None:
            v = v.strip()
            if not re.match(r"^\d{11}$", v):
                raise ValueError("PESEL musi składać się z dokładnie 11 cyfr")
            # Basic PESEL checksum
            weights = [1, 3, 7, 9, 1, 3, 7, 9, 1, 3]
            checksum = sum(int(v[i]) * weights[i] for i in range(10)) % 10
            control = (10 - checksum) % 10
            if control != int(v[10]):
                raise ValueError("Nieprawidłowy numer PESEL (błąd sumy kontrolnej)")
        return v


class RegisterDeviceTokenRequest(BaseModel):
    fcm_token: str = Field(..., description="Firebase Cloud Messaging token urządzenia")
    platform: Literal["android", "ios"] = Field(..., description="Platforma mobilna")


class RemoveDeviceTokenRequest(BaseModel):
    fcm_token: str


# ── Response schemas ───────────────────────────────────────────────────────────

class UserAddressResponse(BaseModel):
    street: str | None
    city: str | None
    postal_code: str | None
    country: str

    model_config = {"from_attributes": True}


class UserResponse(BaseModel):
    id: str
    phone_number: str
    full_name: str | None
    email: str | None
    # pesel is never returned in API responses — write-only
    address: UserAddressResponse | None
    account_type: AccountType
    is_profile_complete: bool
    is_phone_verified: bool
    created_at: datetime

    model_config = {"from_attributes": True}


class UpdateUserResponse(BaseModel):
    id: str
    full_name: str | None
    email: str | None
    address: UserAddressResponse | None
    is_profile_complete: bool

    model_config = {"from_attributes": True}
