"""
Celery tasks — payment reminder & overdue notifications.

send_payment_reminders: daily at 8 AM — SMS + FCM push to borrowers
    for payments due in 7 or 3 days.

send_overdue_notifications: daily at 9 AM — FCM push to borrowers
    for payments that passed their due date without confirmation.
"""

import asyncio
import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.core.database import AsyncSessionLocal
from app.models.loan import Loan
from app.models.payment import Payment
from app.services.fcm_service import FCMService
from app.services.push_notifications import notify_payment_overdue, notify_payment_reminder
from app.services.sms_service import SMSService
from app.tasks.celery_app import celery_app

logger = logging.getLogger(__name__)

_fcm = FCMService()


async def _send_payment_reminders_async() -> dict:
    sms_svc = SMSService()
    sent = 0
    errors = 0
    now = datetime.now(UTC)

    async with AsyncSessionLocal() as db:
        for days_ahead in (7, 3):
            window_start = now + timedelta(days=days_ahead) - timedelta(hours=12)
            window_end = now + timedelta(days=days_ahead) + timedelta(hours=12)

            result = await db.execute(
                select(Payment)
                .join(Payment.loan)
                .where(
                    Payment.status == "scheduled",
                    Payment.due_date >= window_start,
                    Payment.due_date <= window_end,
                    Loan.status == "active",
                )
                .options(selectinload(Payment.loan).selectinload(Loan.borrower))
            )
            payments = result.scalars().all()

            for payment in payments:
                loan = payment.loan
                borrower = loan.borrower
                if not borrower:
                    continue

                amount_pln = f"{payment.amount / 100:.2f}"
                due_date_str = payment.due_date.strftime("%d.%m.%Y")

                try:
                    if borrower.phone_number:
                        await sms_svc.send_payment_reminder(
                            phone_number=borrower.phone_number,
                            amount_pln=amount_pln,
                            due_date=due_date_str,
                            days_left=days_ahead,
                        )

                    await notify_payment_reminder(
                        borrower_id=str(borrower.id),
                        loan_id=str(loan.id),
                        payment_id=str(payment.id),
                        amount_pln=amount_pln,
                        due_date=due_date_str,
                        days_left=days_ahead,
                    )

                    sent += 1
                    logger.info(
                        "Payment reminder sent: loan=%s payment=%s days_left=%d",
                        loan.id, payment.id, days_ahead,
                    )
                except Exception as exc:
                    errors += 1
                    logger.error(
                        "Failed to send payment reminder: loan=%s payment=%s error=%s",
                        loan.id, payment.id, exc,
                    )

    return {"sent": sent, "errors": errors}


async def _send_overdue_notifications_async() -> dict:
    sent = 0
    errors = 0
    now = datetime.now(UTC)

    async with AsyncSessionLocal() as db:
        result = await db.execute(
            select(Payment)
            .join(Payment.loan)
            .where(
                Payment.status.in_(["scheduled", "overdue"]),
                Payment.due_date < now,
                Loan.status == "active",
            )
            .options(selectinload(Payment.loan).selectinload(Loan.borrower))
        )
        payments = result.scalars().all()

        for payment in payments:
            loan = payment.loan
            borrower = loan.borrower
            if not borrower:
                continue

            # Mark as overdue in DB if not already
            if payment.status != "overdue":
                payment.status = "overdue"

            amount_pln = f"{payment.amount / 100:.2f}"

            try:
                await notify_payment_overdue(
                    borrower_id=str(borrower.id),
                    loan_id=str(loan.id),
                    payment_id=str(payment.id),
                    amount_pln=amount_pln,
                )
                sent += 1
                logger.info("Overdue notification sent: loan=%s payment=%s", loan.id, payment.id)
            except Exception as exc:
                errors += 1
                logger.error("Failed overdue notification: loan=%s payment=%s error=%s", loan.id, payment.id, exc)

        await db.commit()

    return {"sent": sent, "errors": errors}


@celery_app.task(name="app.tasks.notifications.send_payment_reminders")
def send_payment_reminders() -> dict:
    """Daily task: remind borrowers of upcoming payment deadlines."""
    logger.info("Running send_payment_reminders")
    result = asyncio.run(_send_payment_reminders_async())
    logger.info("send_payment_reminders done: %s", result)
    return result


@celery_app.task(name="app.tasks.notifications.send_overdue_notifications")
def send_overdue_notifications() -> dict:
    """Daily task: notify borrowers of overdue payments."""
    logger.info("Running send_overdue_notifications")
    result = asyncio.run(_send_overdue_notifications_async())
    logger.info("send_overdue_notifications done: %s", result)
    return result
