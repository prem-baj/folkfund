from fastapi import APIRouter, Query

from app.core.dependencies import DB, CurrentUserID
from app.core.exceptions import NotFoundError
from app.services.notification_service import NotificationService

router = APIRouter(prefix="/notifications", tags=["Notifications"])


@router.get("", summary="Lista powiadomień użytkownika")
async def list_notifications(
    user_id: CurrentUserID,
    db: DB,
    unread_only: bool = Query(False),
    page: int = Query(1, ge=1),
    per_page: int = Query(20, ge=1, le=100),
) -> dict:
    """
    Returns paginated notifications for the authenticated user (newest first).
    Use unread_only=true to fetch only unread notifications.
    """
    svc = NotificationService(db)
    offset = (page - 1) * per_page
    notifications, total = await svc.get_for_user(
        user_id, unread_only=unread_only, limit=per_page, offset=offset
    )
    unread_count = await svc.get_unread_count(user_id)

    return {
        "notifications": [svc.to_dict(n) for n in notifications],
        "unread_count": unread_count,
        "pagination": {
            "page": page,
            "per_page": per_page,
            "total": total,
            "total_pages": -(-total // per_page),
        },
    }


@router.patch("/{notification_id}/read", summary="Oznacz powiadomienie jako przeczytane")
async def mark_read(
    notification_id: str,
    user_id: CurrentUserID,
    db: DB,
) -> dict:
    svc = NotificationService(db)
    n = await svc.mark_read(notification_id, user_id)
    if not n:
        raise NotFoundError("Powiadomienie")
    return svc.to_dict(n)


@router.post("/read-all", summary="Oznacz wszystkie jako przeczytane")
async def mark_all_read(
    user_id: CurrentUserID,
    db: DB,
) -> dict:
    svc = NotificationService(db)
    count = await svc.mark_all_read(user_id)
    return {"marked_read": count, "message": f"Oznaczono {count} powiadomień jako przeczytane."}
