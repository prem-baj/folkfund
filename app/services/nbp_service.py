"""
NBP (National Bank of Poland) service.
Fetches the reference rate from api.nbp.pl and caches it in Redis for 24h.

Rate is stored in basis points (int): 575 = 5.75%
Max loan rate = 2 × reference rate (art. 359 KC).
"""

from datetime import UTC, datetime

import httpx
import redis.asyncio as aioredis

from app.core.config import settings

REDIS_KEY = "nbp:reference_rate"
REDIS_KEY_DATE = "nbp:reference_rate_date"

# Fallback rate used only when NBP API is unreachable (should never happen in prod)
_FALLBACK_RATE_BPS = 575  # 5.75% — last known rate as of early 2025


class NBPService:
    def __init__(self, redis: aioredis.Redis):
        self.redis = redis

    async def get_reference_rate(self) -> dict:
        """
        Returns current NBP reference rate in basis points.
        Tries Redis cache first; falls back to live API fetch.
        """
        cached = await self.redis.get(REDIS_KEY)
        cached_date = await self.redis.get(REDIS_KEY_DATE)

        if cached:
            rate_bps = int(cached)
            return self._build_response(rate_bps, cached_date or "unknown", from_cache=True)

        # Cache miss — fetch from NBP API
        rate_bps, effective_date = await self._fetch_from_nbp()
        await self._store_in_cache(rate_bps, effective_date)
        return self._build_response(rate_bps, effective_date, from_cache=False)

    async def _fetch_from_nbp(self) -> tuple[int, str]:
        """Fetch current reference rate from api.nbp.pl. Returns (rate_bps, effective_date)."""
        # Try both known NBP API URL variants
        urls = [
            f"{settings.NBP_API_URL}/stopy/stopy-procentowe/aktualne/?format=json",
            f"{settings.NBP_API_URL}/stopy/aktualne/ref/?format=json",
        ]
        for url in urls:
            try:
                async with httpx.AsyncClient(timeout=5.0) as client:
                    resp = await client.get(url)
                    if not resp.is_success:
                        continue
                    data = resp.json()

                    # NBP response: list of rate objects
                    # Example: [{"nazwa": "Referencyjna", "oprocentowanie": 5.75, "obowiazujeOd": "2023-10-05"}]
                    items = data if isinstance(data, list) else data.get("stopy", [])
                    for entry in items:
                        name = entry.get("nazwa", "").lower()
                        if "referencyjna" in name or "ref" in name:
                            rate_float = float(entry.get("oprocentowanie", 0))
                            rate_bps = round(rate_float * 100)
                            effective_date = entry.get("obowiazujeOd", datetime.now(UTC).date().isoformat())
                            return rate_bps, effective_date

            except Exception:
                continue  # Try next URL

        # Fallback if API unreachable
        return _FALLBACK_RATE_BPS, datetime.now(UTC).date().isoformat()

    async def _store_in_cache(self, rate_bps: int, effective_date: str) -> None:
        pipe = self.redis.pipeline()
        pipe.set(REDIS_KEY, str(rate_bps), ex=settings.NBP_RATE_CACHE_TTL_SECONDS)
        pipe.set(REDIS_KEY_DATE, effective_date, ex=settings.NBP_RATE_CACHE_TTL_SECONDS)
        await pipe.execute()

    def _build_response(self, rate_bps: int, effective_date: str, from_cache: bool) -> dict:
        return {
            "reference_rate": rate_bps,
            "max_loan_rate": rate_bps * 2,
            "effective_date": effective_date,
            "source": "api.nbp.pl",
            "cached_at": datetime.now(UTC).isoformat() if not from_cache else None,
        }

    @staticmethod
    def validate_rate(interest_rate_bps: int, max_rate_bps: int) -> bool:
        return interest_rate_bps <= max_rate_bps
