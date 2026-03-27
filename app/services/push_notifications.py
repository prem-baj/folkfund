"""
Push notification helpers — business-event wrappers around FCMService.

Each function maps one business event to an FCM push with the correct
title, body, type and data payload as specified by the mobile team.

Usage:
    from app.services.push_notifications import notify_lender_joined
    await notify_lender_joined(borrower_id, lender_name, loan_id)
"""

import logging

from app.services.fcm_service import FCMService

logger = logging.getLogger(__name__)

_fcm = FCMService()


async def notify_loan_invitation(lender_id: str, loan_id: str, borrower_name: str) -> None:
    """loan_invitation — sent to lender when borrower sends invitation (whatsapp/email/in_app_search only)."""
    await _fcm.send_to_user(
        user_id=lender_id,
        title="Zaproszenie do pożyczki",
        body=f"{borrower_name} zaprasza Cię do umowy pożyczkowej",
        data={"type": "loan_invitation", "loan_id": loan_id},
    )


async def notify_lender_joined(borrower_id: str, lender_name: str, loan_id: str) -> None:
    """lender_joined — sent to borrower when lender joins via invitation."""
    await _fcm.send_to_user(
        user_id=borrower_id,
        title="Nowy pożyczkodawca",
        body=f"{lender_name or 'Nowy użytkownik'} dołączył do pożyczki",
        data={"type": "lender_joined", "loan_id": loan_id},
    )


async def notify_negotiation_update(recipient_id: str, loan_id: str) -> None:
    """negotiation_update — sent to the other party when a counter-offer is submitted."""
    await _fcm.send_to_user(
        user_id=recipient_id,
        title="Nowa kontrpropozycja",
        body="Druga strona złożyła kontrpropozycję warunków pożyczki",
        data={"type": "negotiation_update", "loan_id": loan_id},
    )


async def notify_signing_ready(borrower_id: str, lender_id: str, loan_id: str) -> None:
    """signing_ready — sent to both parties when loan is ready to sign."""
    for user_id in (borrower_id, lender_id):
        await _fcm.send_to_user(
            user_id=user_id,
            title="Umowa gotowa do podpisania",
            body="Obie strony zaakceptowały warunki. Możesz teraz podpisać umowę.",
            data={"type": "signing_ready", "loan_id": loan_id},
        )


async def notify_loan_activated(borrower_id: str, lender_id: str, loan_id: str) -> None:
    """loan_activated — sent to both parties when loan is fully signed and active."""
    for user_id in (borrower_id, lender_id):
        await _fcm.send_to_user(
            user_id=user_id,
            title="Umowa aktywna",
            body="Pożyczka została podpisana przez obie strony i jest teraz aktywna.",
            data={"type": "loan_activated", "loan_id": loan_id},
        )


async def notify_payment_marked(
    lender_id: str, loan_id: str, payment_id: str, amount_pln: str
) -> None:
    """payment_marked — sent to lender when borrower reports a payment."""
    await _fcm.send_to_user(
        user_id=lender_id,
        title="Zgłoszenie wpłaty",
        body=f"Pożyczkobiorca zgłosił wpłatę raty {amount_pln} PLN",
        data={"type": "payment_marked", "loan_id": loan_id, "payment_id": payment_id},
    )


async def notify_payment_confirmed(
    borrower_id: str, loan_id: str, payment_id: str, amount_pln: str
) -> None:
    """payment_confirmed — sent to borrower when lender confirms receipt."""
    await _fcm.send_to_user(
        user_id=borrower_id,
        title="Wpłata potwierdzona",
        body=f"Pożyczkodawca potwierdził otrzymanie raty {amount_pln} PLN",
        data={"type": "payment_confirmed", "loan_id": loan_id, "payment_id": payment_id},
    )


async def notify_payment_reminder(
    borrower_id: str, loan_id: str, payment_id: str, amount_pln: str, due_date: str, days_left: int
) -> None:
    """payment_reminder — sent to borrower before installment due date."""
    await _fcm.send_to_user(
        user_id=borrower_id,
        title="Przypomnienie o racie",
        body=f"Rata {amount_pln} PLN płatna {due_date} — zostało {days_left} dni.",
        data={
            "type": "payment_reminder",
            "loan_id": loan_id,
            "payment_id": payment_id,
            "days_left": str(days_left),
        },
    )


async def notify_payment_overdue(
    borrower_id: str, loan_id: str, payment_id: str, amount_pln: str
) -> None:
    """payment_overdue — sent to borrower when installment passes its due date unpaid."""
    await _fcm.send_to_user(
        user_id=borrower_id,
        title="Zaległa rata",
        body=f"Rata {amount_pln} PLN jest zaległa. Prosimy o jak najszybszą wpłatę.",
        data={"type": "payment_overdue", "loan_id": loan_id, "payment_id": payment_id},
    )
