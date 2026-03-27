"""
Celery tasks — loan lifecycle automation.

expire_stale_loans: hourly — expires incomplete/awaiting_lender loans
    that have passed their expires_at timestamp (set to 30 days from creation).
"""

import asyncio
import logging
from datetime import UTC, datetime

from sqlalchemy import select

from app.core.database import AsyncSessionLocal
from app.models.loan import Loan
from app.tasks.celery_app import celery_app

logger = logging.getLogger(__name__)


async def _expire_stale_loans_async() -> dict:
    now = datetime.now(UTC)
    expired = 0

    async with AsyncSessionLocal() as db:
        result = await db.execute(
            select(Loan).where(
                Loan.status.in_(["incomplete", "awaiting_lender"]),
                Loan.expires_at != None,  # noqa: E711
                Loan.expires_at < now,
            )
        )
        loans = result.scalars().all()

        for loan in loans:
            loan.status = "expired"
            expired += 1
            logger.info("Loan %s expired (was %s, expired_at=%s)", loan.id, loan.status, loan.expires_at)

        await db.commit()

    return {"expired": expired}


@celery_app.task(name="app.tasks.loans.expire_stale_loans")
def expire_stale_loans() -> dict:
    """Hourly task: expire incomplete/awaiting_lender loans past their deadline."""
    logger.info("Running expire_stale_loans")
    result = asyncio.run(_expire_stale_loans_async())
    logger.info("expire_stale_loans done: %s", result)
    return result
