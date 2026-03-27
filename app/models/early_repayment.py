"""
EarlyRepayment model — borrower wants to pay off remaining balance in one go.

Status flow:  pending → confirmed | declined
When confirmed: all remaining payments marked as confirmed, loan → completed.
Only one active (pending/confirmed) early repayment per loan at a time.
"""

import uuid
from datetime import UTC, datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


class EarlyRepayment(Base):
    __tablename__ = "early_repayments"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    loan_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("loans.id", ondelete="CASCADE"), nullable=False, index=True
    )
    requested_by_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    resolved_by_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True
    )

    remaining_balance: Mapped[int] = mapped_column(Integer, nullable=False)  # grosze — at time of request
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending", index=True)
    # pending | confirmed | declined

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC)
    )
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # Relationships
    loan: Mapped["Loan"] = relationship("Loan")  # type: ignore[name-defined]
    requested_by: Mapped["User"] = relationship("User", foreign_keys=[requested_by_id])  # type: ignore[name-defined]
