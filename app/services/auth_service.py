"""
Auth service — token management and refresh token blacklisting via Redis.

Redis key patterns:
  refresh_blacklist:{token_hash} → "1" (TTL = remaining token lifetime)
"""

import hashlib

import redis.asyncio as aioredis

from app.core.config import settings
from app.core.exceptions import UnauthorizedError
from app.core.security import (
    create_access_token,
    create_refresh_token,
    verify_refresh_token,
)


class AuthService:
    def __init__(self, redis: aioredis.Redis):
        self.redis = redis

    def _blacklist_key(self, token: str) -> str:
        token_hash = hashlib.sha256(token.encode()).hexdigest()
        return f"refresh_blacklist:{token_hash}"

    def issue_tokens(self, user_id: str) -> dict:
        """Issue a new access + refresh token pair."""
        access = create_access_token(user_id)
        refresh = create_refresh_token(user_id)
        return {
            "access_token": access,
            "refresh_token": refresh,
            "token_type": "bearer",
            "expires_in": settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        }

    async def refresh(self, refresh_token: str) -> dict:
        """
        Validate refresh token and issue new access token.
        Raises UnauthorizedError if token is invalid or blacklisted.
        """
        # Check blacklist
        if await self.redis.exists(self._blacklist_key(refresh_token)):
            raise UnauthorizedError("Token został unieważniony")

        try:
            user_id = verify_refresh_token(refresh_token)
        except Exception:
            raise UnauthorizedError("Token jest nieprawidłowy lub wygasł")

        access = create_access_token(user_id)
        return {
            "access_token": access,
            "token_type": "bearer",
            "expires_in": settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        }

    async def logout(self, refresh_token: str) -> None:
        """Blacklist the refresh token in Redis."""
        try:
            verify_refresh_token(refresh_token)
        except Exception:
            return  # already invalid, nothing to do

        key = self._blacklist_key(refresh_token)
        ttl = settings.REFRESH_TOKEN_EXPIRE_DAYS * 86400
        await self.redis.set(key, "1", ex=ttl)
