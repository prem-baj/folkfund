"""
FCM Service — sends push notifications via Firebase Cloud Messaging HTTP v1 API.

Tokens are stored in Redis as a Set under key `fcm:{user_id}`,
with entries formatted as `{platform}:{device_token}`.
"""

import asyncio
import json
import logging
import os
from concurrent.futures import ThreadPoolExecutor

import httpx

from app.core.config import settings

logger = logging.getLogger(__name__)

FCM_SCOPES = ["https://www.googleapis.com/auth/firebase.messaging"]
_executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="fcm-auth")


class FCMService:
    def __init__(self) -> None:
        self._credentials = None
        self._project_id: str | None = None
        self._loaded = False

    def _load(self) -> None:
        if self._loaded:
            return
        self._loaded = True

        path = settings.FIREBASE_SERVICE_ACCOUNT_JSON
        if not os.path.isfile(path):
            logger.warning("Firebase credentials not found at '%s' — push notifications disabled", path)
            return

        try:
            from google.oauth2 import service_account

            with open(path) as f:
                data = json.load(f)

            self._project_id = data["project_id"]
            self._credentials = service_account.Credentials.from_service_account_info(
                data, scopes=FCM_SCOPES
            )
            logger.info("FCM initialized for project: %s", self._project_id)
        except Exception as exc:
            logger.error("Failed to load Firebase credentials: %s", exc)

    def _refresh_token_sync(self) -> str | None:
        """Refresh OAuth2 access token (blocking — runs in thread executor)."""
        self._load()
        if self._credentials is None:
            return None
        if not self._credentials.valid:
            from google.auth.transport.requests import Request
            self._credentials.refresh(Request())
        return self._credentials.token

    async def _get_access_token(self) -> str | None:
        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(_executor, self._refresh_token_sync)

    async def send(
        self,
        device_token: str,
        title: str,
        body: str,
        data: dict | None = None,
    ) -> bool:
        """
        Send a push notification to a single device token.
        Returns True on success, False if the token is invalid/expired.
        """
        access_token = await self._get_access_token()
        if not access_token or not self._project_id:
            logger.debug("FCM not configured — push skipped")
            return False

        payload: dict = {
            "message": {
                "token": device_token,
                "notification": {"title": title, "body": body},
            }
        }
        if data:
            # FCM data values must all be strings
            payload["message"]["data"] = {k: str(v) for k, v in data.items()}

        url = f"https://fcm.googleapis.com/v1/projects/{self._project_id}/messages:send"

        try:
            async with httpx.AsyncClient(timeout=10) as client:
                resp = await client.post(
                    url,
                    json=payload,
                    headers={"Authorization": f"Bearer {access_token}"},
                )
        except Exception as exc:
            logger.error("FCM HTTP error: %s", exc)
            return False

        if resp.status_code == 200:
            return True

        # Token is stale / unregistered — remove from Redis
        if resp.status_code in (400, 404):
            error = resp.json().get("error", {})
            if error.get("status") in ("INVALID_ARGUMENT", "NOT_FOUND", "UNREGISTERED"):
                logger.info("FCM token invalid/unregistered: %.30s...", device_token)
                return False

        logger.error("FCM send failed %s: %s", resp.status_code, resp.text[:300])
        return False

    async def send_to_user(
        self,
        user_id: str,
        title: str,
        body: str,
        data: dict | None = None,
        redis=None,
    ) -> int:
        """
        Send a push notification to all registered devices of a user.
        Automatically removes stale tokens from Redis.
        Returns the number of successful sends.
        """
        import redis.asyncio as aioredis

        own_redis = redis is None
        if own_redis:
            redis = aioredis.from_url(settings.REDIS_URL, decode_responses=True)

        key = f"fcm:{user_id}"
        entries: set[str] = await redis.smembers(key)

        sent = 0
        to_remove: list[str] = []

        for entry in entries:
            # entry format: "ios:TOKEN" or "android:TOKEN"
            parts = entry.split(":", 1)
            if len(parts) != 2:
                continue
            _, token = parts

            success = await self.send(token, title, body, data)
            if success:
                sent += 1
            else:
                to_remove.append(entry)

        for entry in to_remove:
            await redis.srem(key, entry)

        if own_redis:
            await redis.aclose()

        logger.info(
            "FCM send_to_user: user=%s sent=%d invalid_removed=%d",
            user_id, sent, len(to_remove),
        )
        return sent
