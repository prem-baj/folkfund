"""
Stripe routes:
  POST /v1/loans/{loan_id}/stripe/checkout   — create Checkout Session (auth required)
  GET  /v1/loans/{loan_id}/stripe/status     — check fee payment status (auth required)
  POST /v1/stripe/webhook                    — Stripe webhook (no auth, signature verified)
"""

import logging
from datetime import UTC, datetime

import stripe
from fastapi import APIRouter, Header, HTTPException, Request, status

from app.core.dependencies import CurrentUserID, DB
from app.core.exceptions import ForbiddenError, ValidationError
from app.schemas.stripe import CheckoutSessionResponse, PaymentStatusResponse
from app.services.loan_service import LoanService
from app.services.stripe_service import StripeService

logger = logging.getLogger(__name__)

router = APIRouter(tags=["Stripe"])


# ── 1. Create Checkout Session ─────────────────────────────────────────────────

@router.post(
    "/loans/{loan_id}/stripe/checkout",
    response_model=CheckoutSessionResponse,
    summary="Utwórz sesję płatności Stripe (opłata serwisowa)",
)
async def create_checkout_session(
    loan_id: str,
    user_id: CurrentUserID,
    db: DB,
) -> CheckoutSessionResponse:
    """
    Borrower creates a Stripe Checkout Session to pay the platform fee.
    Loan must be in ready_to_sign status (both parties agreed on terms).
    Returns a hosted payment URL — mobile app opens it in a browser/WebView.
    """
    loan_svc = LoanService(db)
    loan = await loan_svc.get_by_id(loan_id)

    # Only borrower pays the fee
    role = loan_svc.get_role(loan, user_id)
    if role != "borrower":
        raise ForbiddenError("Tylko pożyczkobiorca opłaca opłatę serwisową")

    # Fee can be paid for loans that are ready_to_sign or beyond (idempotent)
    if loan.status not in {"ready_to_sign", "active", "completed"}:
        raise ValidationError(
            f"Opłata może być opłacona gdy umowa jest w statusie ready_to_sign "
            f"(aktualny: {loan.status})",
            field="status",
        )

    # Already paid — return status instead of creating a new session
    if loan.payment_collected_at:
        raise ValidationError(
            "Opłata serwisowa została już opłacona",
            field="payment",
        )

    svc = StripeService()

    # Dev mode: simulate payment without hitting Stripe API
    if svc.is_dev_mode():
        logger.info("[STRIPE DEV] Simulated checkout session for loan %s fee=%d", loan_id, loan.fee_amount)
        return CheckoutSessionResponse(
            checkout_url=f"https://checkout.stripe.com/dev-mode-simulation/{loan_id}",
            session_id=f"cs_test_dev_{loan_id}",
            loan_id=loan_id,
            fee_amount=loan.fee_amount,
            fee_amount_pln=f"{loan.fee_amount / 100:.2f}",
        )

    borrower_email = loan.borrower.email if loan.borrower else None
    session = svc.create_checkout_session(
        loan_id=loan_id,
        fee_amount=loan.fee_amount,
        borrower_email=borrower_email,
    )

    return CheckoutSessionResponse(
        checkout_url=session.url,
        session_id=session.id,
        loan_id=loan_id,
        fee_amount=loan.fee_amount,
        fee_amount_pln=f"{loan.fee_amount / 100:.2f}",
    )


# ── 2. Payment Status ──────────────────────────────────────────────────────────

@router.get(
    "/loans/{loan_id}/stripe/status",
    response_model=PaymentStatusResponse,
    summary="Sprawdź status opłaty serwisowej",
)
async def get_payment_status(
    loan_id: str,
    user_id: CurrentUserID,
    db: DB,
) -> PaymentStatusResponse:
    """Returns whether the platform fee has been paid for this loan."""
    loan_svc = LoanService(db)
    loan = await loan_svc.get_by_id(loan_id)
    loan_svc.get_role(loan, user_id)  # asserts user is a party

    return PaymentStatusResponse(
        loan_id=loan_id,
        fee_amount=loan.fee_amount,
        fee_amount_pln=f"{loan.fee_amount / 100:.2f}",
        is_paid=loan.payment_collected_at is not None,
        payment_collected_at=loan.payment_collected_at.isoformat() if loan.payment_collected_at else None,
        stripe_payment_intent_id=loan.stripe_payment_intent_id,
    )


# ── 3. Stripe Webhook ──────────────────────────────────────────────────────────

@router.post(
    "/stripe/webhook",
    status_code=status.HTTP_200_OK,
    summary="Stripe webhook (checkout.session.completed)",
    include_in_schema=False,  # hide from public docs
)
async def stripe_webhook(
    request: Request,
    db: DB,
    stripe_signature: str | None = Header(None, alias="stripe-signature"),
) -> dict:
    """
    Handles Stripe webhook events.
    Must receive raw bytes — do NOT let FastAPI parse the body as JSON.
    Verifies the Stripe-Signature header to prevent spoofing.
    """
    payload = await request.body()

    svc = StripeService()

    # Dev mode: parse JSON directly (no signature to verify)
    if svc.is_dev_mode():
        import json
        try:
            event_data = json.loads(payload)
            event_type = event_data.get("type", "")
            event_obj = event_data.get("data", {}).get("object", {})
        except Exception:
            return {"status": "ignored"}
    else:
        if not stripe_signature:
            raise HTTPException(status_code=400, detail="Missing Stripe-Signature header")
        try:
            event = svc.construct_webhook_event(payload, stripe_signature)
            event_type = event.type
            event_obj = event.data.object
        except stripe.error.SignatureVerificationError:
            logger.warning("Invalid Stripe webhook signature")
            raise HTTPException(status_code=400, detail="Invalid webhook signature")

    logger.info("Stripe webhook received: %s", event_type)

    if event_type == "checkout.session.completed":
        await _handle_checkout_completed(event_obj, db, dev_mode=svc.is_dev_mode())

    return {"status": "ok"}


async def _handle_checkout_completed(session_obj: dict, db, dev_mode: bool = False) -> None:
    """Mark the loan fee as paid when Stripe confirms payment."""
    loan_id = session_obj.get("metadata", {}).get("loan_id") if isinstance(session_obj, dict) else getattr(session_obj, "metadata", {}).get("loan_id")

    if not loan_id:
        logger.error("Stripe webhook: no loan_id in metadata")
        return

    payment_intent_id = (
        session_obj.get("payment_intent")
        if isinstance(session_obj, dict)
        else getattr(session_obj, "payment_intent", None)
    )

    try:
        loan_svc = LoanService(db)
        loan = await loan_svc.get_by_id(loan_id, load_relations=False)

        if loan.payment_collected_at:
            logger.info("Loan %s already marked as paid, skipping", loan_id)
            return

        loan.payment_collected_at = datetime.now(UTC)
        loan.stripe_payment_intent_id = str(payment_intent_id) if payment_intent_id else None
        await db.flush()

        logger.info(
            "Loan %s fee paid via Stripe%s payment_intent=%s",
            loan_id,
            " [DEV]" if dev_mode else "",
            payment_intent_id,
        )
    except Exception as exc:
        logger.error("Failed to process checkout.session.completed for loan %s: %s", loan_id, exc)
        raise
