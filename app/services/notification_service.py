"""
Notification service — creates and manages in-app notifications.

Called by Celery tasks and API endpoints when significant events occur.
"""

import uuid
from datetime import UTC, datetime

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.notification import Notification


class NotificationService:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def create(
        self,
        user_id: str,
        type: str,
        title: str,
        body: str,
        loan_id: str | None = None,
    ) -> Notification:
        """Create a new notification for a user."""
        n = Notification(
            user_id=uuid.UUID(user_id),
            loan_id=uuid.UUID(loan_id) if loan_id else None,
            type=type,
            title=title,
            body=body,
        )
        self.db.add(n)
        await self.db.flush()
        return n

    async def get_for_user(
        self,
        user_id: str,
        unread_only: bool = False,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[Notification], int]:
        """Return paginated notifications for a user (newest first)."""
        uid = uuid.UUID(user_id)
        q = select(Notification).where(Notification.user_id == uid)
        if unread_only:
            q = q.where(Notification.is_read == False)  # noqa: E712
        q = q.order_by(Notification.created_at.desc())

        count_result = await self.db.execute(
            select(Notification).where(
                Notification.user_id == uid,
                *([] if not unread_only else [Notification.is_read == False]),  # noqa: E712
            )
        )
        total = len(count_result.scalars().all())

        result = await self.db.execute(q.limit(limit).offset(offset))
        return list(result.scalars().all()), total

    async def get_unread_count(self, user_id: str) -> int:
        uid = uuid.UUID(user_id)
        result = await self.db.execute(
            select(Notification).where(
                Notification.user_id == uid,
                Notification.is_read == False,  # noqa: E712
            )
        )
        return len(result.scalars().all())

    async def mark_read(self, notification_id: str, user_id: str) -> Notification | None:
        """Mark a single notification as read. Returns None if not found / not owned."""
        uid = uuid.UUID(user_id)
        nid = uuid.UUID(notification_id)
        await self.db.execute(
            update(Notification)
            .where(Notification.id == nid, Notification.user_id == uid)
            .values(is_read=True)
        )
        await self.db.flush()
        result = await self.db.execute(select(Notification).where(Notification.id == nid))
        return result.scalar_one_or_none()

    async def mark_all_read(self, user_id: str) -> int:
        """Mark all notifications as read. Returns count updated."""
        uid = uuid.UUID(user_id)
        result = await self.db.execute(
            select(Notification).where(
                Notification.user_id == uid,
                Notification.is_read == False,  # noqa: E712
            )
        )
        unread = result.scalars().all()
        for n in unread:
            n.is_read = True
        await self.db.flush()
        return len(unread)

    def to_dict(self, n: Notification) -> dict:
        return {
            "id": str(n.id),
            "user_id": str(n.user_id),
            "loan_id": str(n.loan_id) if n.loan_id else None,
            "type": n.type,
            "title": n.title,
            "body": n.body,
            "is_read": n.is_read,
            "created_at": n.created_at.isoformat(),
        }
