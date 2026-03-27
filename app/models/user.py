import uuid
from datetime import UTC, datetime

from sqlalchemy import Boolean, DateTime, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    phone_number: Mapped[str | None] = mapped_column(String(20), unique=True, nullable=True, index=True)
    full_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    email: Mapped[str | None] = mapped_column(String(255), nullable=True, unique=True, index=True)
    password_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)

    # Social auth providers
    google_id: Mapped[str | None] = mapped_column(String(255), unique=True, nullable=True, index=True)
    apple_id: Mapped[str | None] = mapped_column(String(255), unique=True, nullable=True, index=True)

    # Stored AES-encrypted (only decrypted in service layer)
    pesel_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Address stored as individual columns for query flexibility
    address_street: Mapped[str | None] = mapped_column(String(255), nullable=True)
    address_city: Mapped[str | None] = mapped_column(String(100), nullable=True)
    address_postal_code: Mapped[str | None] = mapped_column(String(10), nullable=True)
    address_country: Mapped[str] = mapped_column(String(2), nullable=False, default="PL")

    # Account type: 'full' (borrower, full registration) or 'lightweight' (lender via invite)
    account_type: Mapped[str] = mapped_column(String(20), nullable=False, default="full")

    is_phone_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    # Soft-delete / GDPR anonymization flag
    is_anonymized: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    # FCM refresh token hash (for logout invalidation) - stored as text, blacklisted in Redis
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC)
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC),
    )

    # ── Computed helpers (not DB columns) ─────────────────────────────────────
    @property
    def is_profile_complete(self) -> bool:
        """Profile is complete when all required signing fields are filled."""
        return bool(
            self.full_name
            and self.pesel_encrypted
            and self.address_street
            and self.address_city
            and self.address_postal_code
        )

    def __repr__(self) -> str:
        return f"<User id={self.id} phone={self.phone_number} type={self.account_type}>"
