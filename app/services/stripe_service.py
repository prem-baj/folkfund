"""
Stripe service — handles Checkout Session creation and webhook verification.

Flow:
  1. Borrower calls POST /loans/{id}/stripe/checkout → gets a hosted payment URL
  2. Borrower pays on Stripe-hosted page
  3. Stripe calls POST /stripe/webhook with checkout.session.completed
  4. We set loan.payment_collected_at → loan is fee-paid
"""

import logging

import stripe

from app.core.config import settings

logger = logging.getLogger(__name__)

# Initialise Stripe with the secret key at import time
stripe.api_key = settings.STRIPE_SECRET_KEY

APP_BASE_URL = "https://app.folkfund.pl"


class StripeService:
    def create_checkout_session(
        self,
        loan_id: str,
        fee_amount: int,           # grosze (= Stripe "cents" for PLN)
        borrower_email: str | None = None,
        success_url: str | None = None,
        cancel_url: str | None = None,
    ) -> stripe.checkout.Session:
        """
        Create a Stripe Checkout Session for the platform fee.
        Returns the Session object — caller uses session.url to redirect.
        """
        params: dict = {
            "payment_method_types": ["card"],
            "line_items": [
                {
                    "price_data": {
                        "currency": "pln",
                        "product_data": {
                            "name": "Opłata serwisowa Folkfund",
                            "description": "Jednorazowa opłata za obsługę umowy pożyczki",
                        },
                        "unit_amount": fee_amount,
                    },
                    "quantity": 1,
                }
            ],
            "mode": "payment",
            "success_url": success_url or f"{APP_BASE_URL}/loans/{loan_id}/payment-success",
            "cancel_url": cancel_url or f"{APP_BASE_URL}/loans/{loan_id}/payment-cancelled",
            "metadata": {"loan_id": loan_id},
        }
        if borrower_email:
            params["customer_email"] = borrower_email

        session = stripe.checkout.Session.create(**params)
        logger.info("Stripe checkout session created: %s for loan %s", session.id, loan_id)
        return session

    def construct_webhook_event(self, payload: bytes, sig_header: str) -> stripe.Event:
        """
        Verify Stripe webhook signature and return the parsed Event.
        Raises stripe.error.SignatureVerificationError on tampered/invalid payload.
        """
        return stripe.Webhook.construct_event(
            payload, sig_header, settings.STRIPE_WEBHOOK_SECRET
        )

    @staticmethod
    def is_dev_mode() -> bool:
        """True when running with placeholder keys (no real Stripe account needed)."""
        return settings.STRIPE_SECRET_KEY in ("sk_test_placeholder", "", "placeholder")
