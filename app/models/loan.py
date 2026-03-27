import uuid
from datetime import UTC, datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


class Loan(Base):
    __tablename__ = "loans"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)

    borrower_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    lender_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True, index=True
    )

    # Loan terms (mutable during negotiation, frozen after signing)
    loan_amount: Mapped[int] = mapped_column(Integer, nullable=False)             # grosze
    annual_interest_rate: Mapped[int] = mapped_column(Integer, nullable=False)    # basis points
    duration_months: Mapped[int] = mapped_column(Integer, nullable=False)

    # Computed at creation, cached
    monthly_installment: Mapped[int] = mapped_column(Integer, nullable=False)     # grosze
    total_repayment: Mapped[int] = mapped_column(Integer, nullable=False)
    total_interest: Mapped[int] = mapped_column(Integer, nullable=False)
    fee_amount: Mapped[int] = mapped_column(Integer, nullable=False)

    # Lifecycle
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="incomplete", index=True)
    # incomplete | awaiting_lender | in_negotiation | ready_to_sign | active | completed | expired | cancelled

    # Relationship type for PCC-3 detection
    relationship_type: Mapped[str] = mapped_column(String(30), nullable=False)
    # parent_child | sibling | friend | other
    pcc3_required: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    first_payment_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # Negotiation tracking
    current_round: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    # Signing timestamps (set by signing service)
    signed_by_borrower_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    signed_by_lender_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    activated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # Stripe payment
    stripe_payment_intent_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    payment_collected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC)
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False,
        default=lambda: datetime.now(UTC), onupdate=lambda: datetime.now(UTC),
    )
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # Relationships
    borrower: Mapped["User"] = relationship("User", foreign_keys=[borrower_id])  # type: ignore[name-defined]
    lender: Mapped["User | None"] = relationship("User", foreign_keys=[lender_id])  # type: ignore[name-defined]
    invitations: Mapped[list["LoanInvitation"]] = relationship("LoanInvitation", back_populates="loan")
    negotiations: Mapped[list["LoanNegotiation"]] = relationship(
        "LoanNegotiation", back_populates="loan", order_by="LoanNegotiation.round_number"
    )
    payments: Mapped[list["Payment"]] = relationship(  # type: ignore[name-defined]
        "Payment", back_populates="loan", order_by="Payment.installment_number"
    )

    def __repr__(self) -> str:
        return f"<Loan id={self.id} status={self.status} amount={self.loan_amount}>"


class LoanInvitation(Base):
    __tablename__ = "loan_invitations"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    loan_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("loans.id", ondelete="CASCADE"), nullable=False, index=True
    )

    token: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    channel: Mapped[str] = mapped_column(String(20), nullable=False)
    # whatsapp | email | qr_code | in_app_search

    lender_contact: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # email or phone number, depending on channel

    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    opened_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC)
    )

    loan: Mapped["Loan"] = relationship("Loan", back_populates="invitations")

    @property
    def is_expired(self) -> bool:
        return datetime.now(UTC) > self.expires_at.replace(tzinfo=UTC) if self.expires_at.tzinfo is None else datetime.now(UTC) > self.expires_at


class LoanNegotiation(Base):
    __tablename__ = "loan_negotiations"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    loan_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("loans.id", ondelete="CASCADE"), nullable=False, index=True
    )
    proposed_by_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )

    round_number: Mapped[int] = mapped_column(Integer, nullable=False)
    loan_amount: Mapped[int] = mapped_column(Integer, nullable=False)
    annual_interest_rate: Mapped[int] = mapped_column(Integer, nullable=False)
    duration_months: Mapped[int] = mapped_column(Integer, nullable=False)
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC)
    )

    loan: Mapped["Loan"] = relationship("Loan", back_populates="negotiations")
    proposed_by: Mapped["User"] = relationship("User")  # type: ignore[name-defined]
