"""
User service — CRUD operations on User model.
Handles PESEL encryption/decryption transparently.
"""

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NotFoundError
from app.core.security import decrypt_field, encrypt_field
from app.models.user import User
from app.schemas.user import UpdateUserRequest


class UserService:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def get_by_id(self, user_id: str | uuid.UUID) -> User:
        uid = uuid.UUID(str(user_id))
        result = await self.db.execute(select(User).where(User.id == uid))
        user = result.scalar_one_or_none()
        if not user:
            raise NotFoundError("Użytkownik")
        return user

    async def get_by_phone(self, phone_number: str) -> User | None:
        result = await self.db.execute(
            select(User).where(User.phone_number == phone_number)
        )
        return result.scalar_one_or_none()

    async def get_by_email(self, email: str) -> User | None:
        result = await self.db.execute(
            select(User).where(User.email == email.lower())
        )
        return result.scalar_one_or_none()

    async def create_user(
        self,
        email: str,
        password_hash: str,
        phone_number: str,
    ) -> User:
        """Create a new full account. Phone is not yet verified."""
        user = User(
            email=email.lower(),
            password_hash=password_hash,
            phone_number=phone_number,
            account_type="full",
            is_phone_verified=False,
        )
        self.db.add(user)
        await self.db.flush()
        return user

    async def get_or_create(
        self,
        phone_number: str,
        account_type: str = "lightweight",
    ) -> tuple[User, bool]:
        """
        Used for lightweight accounts created via invitation.
        Returns (user, created).
        """
        user = await self.get_by_phone(phone_number)
        if user:
            return user, False

        user = User(
            phone_number=phone_number,
            account_type=account_type,
            is_phone_verified=True,
        )
        self.db.add(user)
        await self.db.flush()
        return user, True

    async def update_profile(self, user_id: str, data: UpdateUserRequest) -> User:
        user = await self.get_by_id(user_id)

        if data.full_name is not None:
            user.full_name = data.full_name

        if data.email is not None:
            user.email = data.email

        if data.pesel is not None:
            user.pesel_encrypted = encrypt_field(data.pesel)

        if data.address is not None:
            if data.address.street is not None:
                user.address_street = data.address.street
            if data.address.city is not None:
                user.address_city = data.address.city
            if data.address.postal_code is not None:
                user.address_postal_code = data.address.postal_code
            user.address_country = data.address.country

        await self.db.flush()
        return user

    async def get_by_google_id(self, google_id: str) -> User | None:
        result = await self.db.execute(select(User).where(User.google_id == google_id))
        return result.scalar_one_or_none()

    async def get_by_apple_id(self, apple_id: str) -> User | None:
        result = await self.db.execute(select(User).where(User.apple_id == apple_id))
        return result.scalar_one_or_none()

    async def get_or_create_social_user(
        self,
        provider: str,          # "google" | "apple"
        provider_id: str,
        email: str | None,
        full_name: str | None,
    ) -> tuple[User, bool]:
        """
        Find existing user by provider_id (or email as fallback),
        or create a new social account. Returns (user, created).
        """
        # 1. Look up by provider-specific ID
        if provider == "google":
            user = await self.get_by_google_id(provider_id)
        else:
            user = await self.get_by_apple_id(provider_id)

        if user:
            return user, False

        # 2. Email match — link provider to existing account
        if email:
            user = await self.get_by_email(email)
            if user:
                if provider == "google":
                    user.google_id = provider_id
                else:
                    user.apple_id = provider_id
                if full_name and not user.full_name:
                    user.full_name = full_name
                await self.db.flush()
                return user, False

        # 3. Create new lightweight social account (no phone yet)
        kwargs = {"google_id": provider_id} if provider == "google" else {"apple_id": provider_id}
        user = User(
            email=email.lower() if email else None,
            full_name=full_name,
            account_type="full",
            is_phone_verified=False,
            **kwargs,
        )
        self.db.add(user)
        await self.db.flush()
        return user, True

    async def attach_phone(self, user_id: str, phone_number: str) -> None:
        """Set phone number and mark as verified (for social login users)."""
        user = await self.get_by_id(user_id)
        user.phone_number = phone_number
        user.is_phone_verified = True
        await self.db.flush()

    async def anonymize(self, user_id: str) -> User:
        """GDPR: wipe all PII while keeping the account shell for loan history."""
        user = await self.get_by_id(user_id)
        uid_short = str(user.id).replace("-", "")[:16]
        user.email = f"deleted_{uid_short}@deleted.folkfund.pl"
        user.phone_number = None
        user.full_name = "Usunięty użytkownik"
        user.pesel_encrypted = None
        user.address_street = None
        user.address_city = None
        user.address_postal_code = None
        user.password_hash = None
        user.google_id = None
        user.apple_id = None
        user.is_anonymized = True
        await self.db.flush()
        return user

    async def mark_phone_verified(self, user_id: str) -> None:
        user = await self.get_by_id(user_id)
        user.is_phone_verified = True
        await self.db.flush()

    def get_decrypted_pesel(self, user: User) -> str | None:
        """Decrypt PESEL — use only in PDF generation / signing service."""
        if not user.pesel_encrypted:
            return None
        return decrypt_field(user.pesel_encrypted)

    def to_address_dict(self, user: User) -> dict | None:
        """Returns address as dict or None if not set."""
        if not user.address_street:
            return None
        return {
            "street": user.address_street,
            "city": user.address_city,
            "postal_code": user.address_postal_code,
            "country": user.address_country,
        }

    def to_response_dict(self, user: User) -> dict:
        """Build user response dict (never includes PESEL)."""
        return {
            "id": str(user.id),
            "phone_number": user.phone_number,
            "full_name": user.full_name,
            "email": user.email,
            "address": self.to_address_dict(user),
            "account_type": user.account_type,
            "is_profile_complete": user.is_profile_complete,
            "is_phone_verified": user.is_phone_verified,
            "created_at": user.created_at,
        }
