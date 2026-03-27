"""
Debug endpoints — only available in development mode.
Used to test FCM push notifications without going through the full loan flow.
"""

from fastapi import APIRouter, HTTPException

from app.core.config import settings
from app.core.dependencies import CurrentUserID, Redis
from app.services.fcm_service import FCMService

router = APIRouter(prefix="/debug", tags=["Debug"])


@router.get(
    "/push/tokens",
    summary="Sprawdź zarejestrowane tokeny FCM (tylko dev)",
)
async def get_push_tokens(
    user_id: CurrentUserID,
    redis: Redis,
) -> dict:
    """Returns FCM tokens registered for the current user, without sending anything."""
    _require_dev()

    fcm = FCMService()
    fcm._load()

    key = f"fcm:{user_id}"
    entries: set[str] = await redis.smembers(key)

    tokens = []
    for entry in entries:
        parts = entry.split(":", 1)
        tokens.append({
            "platform": parts[0] if len(parts) == 2 else "unknown",
            "token_preview": parts[1][:20] + "..." if len(parts) == 2 else entry,
            "raw": entry,
        })

    return {
        "user_id": user_id,
        "firebase_configured": fcm._project_id is not None,
        "firebase_project": fcm._project_id,
        "devices_registered": len(tokens),
        "tokens": tokens,
    }



def _require_dev() -> None:
    if settings.is_production:
        raise HTTPException(status_code=404, detail="Not found")


@router.post(
    "/push/test",
    summary="Wyślij testową notyfikację FCM do siebie (tylko dev)",
)
async def send_test_push(
    user_id: CurrentUserID,
    redis: Redis,
) -> dict:
    """
    Sends a test FCM push to all devices registered for the current user.
    Returns how many devices received it and what tokens are stored in Redis.
    """
    _require_dev()

    key = f"fcm:{user_id}"
    stored_tokens: set[str] = await redis.smembers(key)

    fcm = FCMService()
    sent = await fcm.send_to_user(
        user_id=user_id,
        title="Test notyfikacji 🔔",
        body="FCM działa poprawnie! To jest testowa wiadomość.",
        data={"type": "test", "loan_id": "00000000-0000-0000-0000-000000000000"},
        redis=redis,
    )

    return {
        "user_id": user_id,
        "devices_registered": len(stored_tokens),
        "tokens": list(stored_tokens),
        "notifications_sent": sent,
        "firebase_configured": fcm._project_id is not None,
    }
