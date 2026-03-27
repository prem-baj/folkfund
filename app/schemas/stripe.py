from pydantic import BaseModel


class CheckoutSessionResponse(BaseModel):
    checkout_url: str
    session_id: str
    loan_id: str
    fee_amount: int      # grosze
    fee_amount_pln: str  # human-readable e.g. "29.70"


class PaymentStatusResponse(BaseModel):
    loan_id: str
    fee_amount: int
    fee_amount_pln: str
    is_paid: bool
    payment_collected_at: str | None
    stripe_payment_intent_id: str | None
