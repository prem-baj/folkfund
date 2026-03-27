"""
Social authentication service — verifies Google and Apple ID tokens.

In dev mode (placeholder client IDs), tokens are treated as raw JSON payloads
so they can be tested without real provider accounts.

Production:
  Google: uses google-auth library (verifies signature + audience)
  Apple:  fetches Apple's JWKS, verifies JWT signature + claims
"""

import json
import logging
from dataclasses import dataclass

import httpx
from jose import JWTError, jwt

from app.core.config import settings

logger = logging.getLogger(__name__)

APPLE_JWKS_URL = "https://appleid.apple.com/auth/keys"
APPLE_ISSUER = "https://appleid.apple.com"


@dataclass
class SocialUserInfo:
    provider_id: str     # Google sub / Apple sub
    email: str | None
    full_name: str | None


class SocialAuthService:

    # ── Google ────────────────────────────────────────────────────────────────

    def verify_google_token(self, id_token: str) -> SocialUserInfo:
        """
        Verify a Google ID token and extract user info.
        Dev mode: treats id_token as JSON string (no signature check).
        """
        if self._is_google_dev_mode():
            return self._parse_dev_token(id_token, "google_id")

        from google.auth.transport import requests as google_requests
        from google.oauth2 import id_token as google_id_token

        try:
            payload = google_id_token.verify_oauth2_token(
                id_token,
                google_requests.Request(),
                settings.GOOGLE_CLIENT_ID,
            )
        except Exception as exc:
            logger.warning("Google token verification failed: %s", exc)
            raise ValueError(f"Invalid Google ID token: {exc}") from exc

        return SocialUserInfo(
            provider_id=payload["sub"],
            email=payload.get("email"),
            full_name=payload.get("name"),
        )

    # ── Apple ─────────────────────────────────────────────────────────────────

    async def verify_apple_token(self, id_token: str) -> SocialUserInfo:
        """
        Verify an Apple ID token and extract user info.
        Dev mode: treats id_token as JSON string (no signature check).
        """
        if self._is_apple_dev_mode():
            return self._parse_dev_token(id_token, "apple_id")

        # Fetch Apple's public keys
        async with httpx.AsyncClient(timeout=10) as client:
            resp = await client.get(APPLE_JWKS_URL)
            resp.raise_for_status()
            jwks = resp.json()

        # Decode header to find the key id
        try:
            header = jwt.get_unverified_header(id_token)
        except JWTError as exc:
            raise ValueError(f"Invalid Apple ID token header: {exc}") from exc

        # Find matching key
        key = next((k for k in jwks["keys"] if k["kid"] == header.get("kid")), None)
        if not key:
            raise ValueError("Apple public key not found for kid")

        try:
            payload = jwt.decode(
                id_token,
                key,
                algorithms=["RS256"],
                audience=settings.APPLE_BUNDLE_ID,
                issuer=APPLE_ISSUER,
            )
        except JWTError as exc:
            logger.warning("Apple token verification failed: %s", exc)
            raise ValueError(f"Invalid Apple ID token: {exc}") from exc

        return SocialUserInfo(
            provider_id=payload["sub"],
            email=payload.get("email"),
            full_name=None,  # Apple only sends name on first login (in client-side data)
        )

    # ── Dev mode helpers ──────────────────────────────────────────────────────

    @staticmethod
    def _is_google_dev_mode() -> bool:
        return settings.GOOGLE_CLIENT_ID in ("placeholder", "", "dev")

    @staticmethod
    def _is_apple_dev_mode() -> bool:
        return settings.APPLE_BUNDLE_ID in ("placeholder", "", "dev")

    @staticmethod
    def _parse_dev_token(token: str, id_field: str) -> SocialUserInfo:
        """
        Dev mode: token is a JSON string like:
          {"sub": "google_user_123", "email": "user@example.com", "name": "Jan Kowalski"}
        """
        try:
            data = json.loads(token)
        except json.JSONDecodeError as exc:
            raise ValueError(
                f"Dev mode: id_token must be a JSON string with 'sub', 'email', 'name'. Got: {token!r}"
            ) from exc
        if "sub" not in data:
            raise ValueError("Dev mode: id_token JSON must contain 'sub' field")
        return SocialUserInfo(
            provider_id=str(data["sub"]),
            email=data.get("email"),
            full_name=data.get("name"),
        )
