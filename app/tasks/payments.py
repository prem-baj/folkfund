"""
Celery tasks — payment status automation.

process_overdue_payments: daily at 9 AM — marks scheduled payments as overdue
    when due_date has passed.

auto_confirm_pending_payments: every 6h — auto-confirms paid_reported payments
    that haven't been confirmed by the lender within 48h.
"""

import asyncio
import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.core.database import AsyncSessionLocal
from app.models.loan import Loan
from app.models.payment import Payment
from app.services.sms_service import SMSService
from app.tasks.celery_app import celery_app

logger = logging.getLogger(__name__)

AUTO_CONFIRM_HOURS = 48


async def _process_overdue_async() -> dict:
    now = datetime.now(UTC)
    marked = 0
    sms_svc = SMSService()

    async with AsyncSessionLocal() as db:
        result = await db.execute(
            select(Payment)
            .join(Payment.loan)
            .where(
                Payment.status == "scheduled",
                Payment.due_date < now,
                Loan.status == "active",
            )
            .options(
                selectinload(Payment.loan).selectinload(Loan.borrower),
                selectinload(Payment.loan).selectinload(Loan.lender),
            )
        )
        payments = result.scalars().all()

        for payment in payments:
            payment.status = "overdue"
            payment.overdue_at = now
            marked += 1

            loan = payment.loan
            # Notify both parties
            amount_pln = f"{payment.amount / 100:.2f}"
            due_date_str = payment.due_date.strftime("%d.%m.%Y")
            for user in (loan.borrower, loan.lender):
                if user and user.phone_number:
                    try:
                        await sms_svc.send_overdue_alert(
                            phone_number=user.phone_number,
                            amount_pln=amount_pln,
                            due_date=due_date_str,
                        )
                    except Exception as exc:
                        logger.error(
                            "Failed to send overdue SMS: user=%s payment=%s error=%s",
                            user.id, payment.id, exc,
                        )

        await db.commit()

    return {"marked_overdue": marked}


async def _auto_confirm_async() -> dict:
    now = datetime.now(UTC)
    cutoff = now - timedelta(hours=AUTO_CONFIRM_HOURS)
    confirmed = 0

    async with AsyncSessionLocal() as db:
        result = await db.execute(
            select(Payment)
            .join(Payment.loan)
            .where(
                Payment.status == "paid_reported",
                Payment.paid_reported_at <= cutoff,
                Loan.status == "active",
            )
            .options(
                selectinload(Payment.loan)
            )
        )
        payments = result.scalars().all()

        for payment in payments:
            payment.status = "confirmed"
            payment.confirmed_at = now
            confirmed += 1

            # Check if loan is now fully repaid
            loan = payment.loan
            all_payments_result = await db.execute(
                select(Payment).where(Payment.loan_id == loan.id)
            )
            all_payments = all_payments_result.scalars().all()
            if all_payments and all(p.status == "confirmed" for p in all_payments):
                loan.status = "completed"
                logger.info("Loan %s completed via auto-confirm", loan.id)

        await db.commit()

    return {"auto_confirmed": confirmed}


@celery_app.task(name="app.tasks.payments.process_overdue_payments")
def process_overdue_payments() -> dict:
    """Daily task: mark scheduled payments as overdue when due_date has passed."""
    logger.info("Running process_overdue_payments")
    result = asyncio.run(_process_overdue_async())
    logger.info("process_overdue_payments done: %s", result)
    return result


@celery_app.task(name="app.tasks.payments.auto_confirm_pending_payments")
def auto_confirm_pending_payments() -> dict:
    """Every 6h: auto-confirm paid_reported payments not confirmed within 48h."""
    logger.info("Running auto_confirm_pending_payments")
    result = asyncio.run(_auto_confirm_async())
    logger.info("auto_confirm_pending_payments done: %s", result)
    return result
