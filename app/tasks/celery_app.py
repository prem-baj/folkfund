from celery import Celery
from celery.schedules import crontab

from app.core.config import settings

celery_app = Celery(
    "folkfund",
    broker=settings.CELERY_BROKER_URL,
    backend=settings.CELERY_RESULT_BACKEND,
    include=[
        "app.tasks.notifications",
        "app.tasks.loans",
        "app.tasks.payments",
    ],
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="Europe/Warsaw",
    enable_utc=True,
    task_track_started=True,
    task_acks_late=True,
    worker_prefetch_multiplier=1,
)

# ── Celery Beat periodic tasks ────────────────────────────────────────────────
celery_app.conf.beat_schedule = {
    # Every day at 8:00 AM Warsaw time — check upcoming payments (7 and 3 days)
    "send-payment-reminders-daily": {
        "task": "app.tasks.notifications.send_payment_reminders",
        "schedule": crontab(hour=8, minute=0),
    },
    # Every day at 9:00 AM — mark overdue payments + notify borrowers
    "process-overdue-payments-daily": {
        "task": "app.tasks.payments.process_overdue_payments",
        "schedule": crontab(hour=9, minute=0),
    },
    "send-overdue-notifications-daily": {
        "task": "app.tasks.notifications.send_overdue_notifications",
        "schedule": crontab(hour=9, minute=5),
    },
    # Every hour — expire stale loan drafts (30 days)
    "expire-stale-loans-hourly": {
        "task": "app.tasks.loans.expire_stale_loans",
        "schedule": crontab(minute=0),
    },
    # Every 6h — auto-confirm payments not confirmed after 48h
    "auto-confirm-pending-payments": {
        "task": "app.tasks.payments.auto_confirm_pending_payments",
        "schedule": crontab(minute=0, hour="*/6"),
    },
}
