"""
Shared StrEnum classes for request & response schemas.

Using StrEnum (instead of bare str or Literal) makes Swagger/OpenAPI
render a named enum type with ALL possible values listed prominently
in both request body dropdowns and response schema views.
"""
from enum import Enum


class LoanStatus(str, Enum):
    incomplete = "incomplete"           # borrower filling in details
    awaiting_lender = "awaiting_lender" # invite sent, waiting for lender to join
    in_negotiation = "in_negotiation"   # counter-proposal submitted
    ready_to_sign = "ready_to_sign"     # both parties agreed, waiting for signatures
    active = "active"                   # both signed, repayment in progress
    completed = "completed"             # all installments confirmed / early repayment done
    expired = "expired"                 # draft expired after 30 days
    cancelled = "cancelled"             # one party declined


class RelationshipType(str, Enum):
    parent_child = "parent_child"
    sibling = "sibling"
    friend = "friend"
    other = "other"


class InviteChannel(str, Enum):
    whatsapp = "whatsapp"
    email = "email"
    qr_code = "qr_code"
    in_app_search = "in_app_search"


class Role(str, Enum):
    borrower = "borrower"
    lender = "lender"


class PaymentStatus(str, Enum):
    scheduled = "scheduled"            # future installment
    overdue = "overdue"                # past due date, not yet reported
    paid_reported = "paid_reported"    # borrower reported, awaiting lender confirmation
    confirmed = "confirmed"            # lender confirmed receipt


class AccountType(str, Enum):
    full = "full"               # complete profile (phone + all personal data)
    lightweight = "lightweight" # created via invitation, profile not yet completed


class RequestStatus(str, Enum):
    pending = "pending"     # submitted, awaiting other party action
    confirmed = "confirmed" # approved
    declined = "declined"   # rejected
