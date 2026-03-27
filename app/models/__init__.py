# Import all models here so Alembic autogenerate picks them up
from app.models.audit import AuditLog  # noqa: F401
from app.models.early_repayment import EarlyRepayment  # noqa: F401
from app.models.loan import Loan, LoanInvitation, LoanNegotiation  # noqa: F401
from app.models.notification import Notification  # noqa: F401
from app.models.overpayment import Overpayment  # noqa: F401
from app.models.payment import Payment  # noqa: F401
from app.models.user import User  # noqa: F401

__all__ = [
    "User", "Loan", "LoanInvitation", "LoanNegotiation", "Payment",
    "AuditLog", "Notification", "Overpayment", "EarlyRepayment",
]
