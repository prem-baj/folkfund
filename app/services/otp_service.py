"""
OTP service — generates, stores (Redis), and verifies 6-digit codes.

Redis key patterns:
  otp:{phone}          → hashed code (TTL = OTP_TTL_SECONDS)
  otp:attempts:{phone} → attempt counter (TTL = OTP_TTL_SECONDS)
  otp:cooldown:{phone} → rate-limit lock (TTL = 60s)
"""

import redis.asyncio as aioredis

from app.core.config import settings
from app.core.exceptions import InvalidOTPError, RateLimitError
from app.core.security import generate_otp_code, hash_code, verify_code


class OTPService:
    def __init__(self, redis: aioredis.Redis):
        self.redis = redis
        self.ttl = settings.OTP_TTL_SECONDS
        self.max_attempts = settings.MAX_OTP_ATTEMPTS

    def _key_code(self, phone: str) -> str:
        return f"otp:{phone}"

    def _key_attempts(self, phone: str) -> str:
        return f"otp:attempts:{phone}"

    def _key_cooldown(self, phone: str) -> str:
        return f"otp:cooldown:{phone}"

    async def generate_and_store(self, phone_number: str) -> str:
        """
        Generate a 6-digit OTP, store its hash in Redis.
        Enforces 60-second cooldown between sends.
        Returns the plain code (to be sent via SMS).
        """
        cooldown_key = self._key_cooldown(phone_number)
        if await self.redis.exists(cooldown_key):
            ttl_remaining = await self.redis.ttl(cooldown_key)
            raise RateLimitError(retry_after_seconds=int(ttl_remaining))

        code = generate_otp_code()
        hashed = hash_code(code)

        pipe = self.redis.pipeline()
        pipe.set(self._key_code(phone_number), hashed, ex=self.ttl)
        pipe.set(self._key_attempts(phone_number), 0, ex=self.ttl)
        pipe.set(cooldown_key, "1", ex=60)  # 60-second cooldown
        await pipe.execute()

        return code

    async def verify(self, phone_number: str, code: str) -> bool:
        """
        Verify OTP. Raises InvalidOTPError on bad code.
        Deletes the OTP on success (single-use).
        """
        stored_hash = await self.redis.get(self._key_code(phone_number))
        if not stored_hash:
            raise InvalidOTPError()  # expired or never sent

        # Increment attempt counter
        attempts = await self.redis.incr(self._key_attempts(phone_number))
        if attempts > self.max_attempts:
            # Invalidate OTP after too many attempts
            await self.redis.delete(self._key_code(phone_number))
            raise InvalidOTPError(attempts_remaining=0)

        if not verify_code(code, stored_hash):
            remaining = self.max_attempts - int(attempts)
            raise InvalidOTPError(attempts_remaining=remaining)

        # Success — delete OTP (single use)
        pipe = self.redis.pipeline()
        pipe.delete(self._key_code(phone_number))
        pipe.delete(self._key_attempts(phone_number))
        await pipe.execute()

        return True
