from typing import Annotated

import redis.asyncio as aioredis
from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.exceptions import UnauthorizedError
from app.core.redis import get_redis
from app.core.security import verify_access_token

bearer_scheme = HTTPBearer(auto_error=False)


async def get_current_user_id(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
    redis: Annotated[aioredis.Redis, Depends(get_redis)],
) -> str:
    """Extract and validate user_id from Bearer JWT token."""
    if not credentials:
        raise UnauthorizedError()
    try:
        user_id = verify_access_token(credentials.credentials)
    except JWTError:
        raise UnauthorizedError("Token jest nieprawidłowy lub wygasł")

    # Block anonymized/deleted accounts immediately (Redis flag set on GDPR deletion)
    if await redis.exists(f"user_blocked:{user_id}"):
        raise UnauthorizedError("Konto zostało usunięte")

    return user_id


# ── Typed dependency shortcuts ─────────────────────────────────────────────────
CurrentUserID = Annotated[str, Depends(get_current_user_id)]
DB = Annotated[AsyncSession, Depends(get_db)]
Redis = Annotated[aioredis.Redis, Depends(get_redis)]
