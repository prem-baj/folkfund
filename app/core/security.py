import secrets
from datetime import UTC, datetime, timedelta

from jose import JWTError, jwt
from passlib.context import CryptContext

from app.core.config import settings

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


# ── JWT ───────────────────────────────────────────────────────────────────────

def create_access_token(subject: str) -> str:
    expire = datetime.now(UTC) + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    payload = {"sub": subject, "exp": expire, "type": "access"}
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


def create_refresh_token(subject: str) -> str:
    expire = datetime.now(UTC) + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS)
    payload = {"sub": subject, "exp": expire, "type": "refresh"}
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


def decode_token(token: str) -> dict:
    """Raises JWTError if invalid."""
    return jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])


def verify_access_token(token: str) -> str:
    """Returns user_id (sub). Raises JWTError if invalid."""
    payload = decode_token(token)
    if payload.get("type") != "access":
        raise JWTError("Not an access token")
    return payload["sub"]


def verify_refresh_token(token: str) -> str:
    """Returns user_id (sub). Raises JWTError if invalid."""
    payload = decode_token(token)
    if payload.get("type") != "refresh":
        raise JWTError("Not a refresh token")
    return payload["sub"]


# ── OTP / Signing codes ───────────────────────────────────────────────────────

def generate_otp_code() -> str:
    """6-digit numeric OTP (zero-padded)."""
    return f"{secrets.randbelow(1_000_000):06d}"


def generate_signing_code() -> str:
    """6-digit numeric SMS signing code."""
    return f"{secrets.randbelow(1_000_000):06d}"


def generate_invitation_token() -> str:
    """URL-safe random token for invitation links."""
    return secrets.token_urlsafe(32)


# ── Hashing ───────────────────────────────────────────────────────────────────

def hash_code(code: str) -> str:
    """Hash OTP/signing code for secure storage."""
    return pwd_context.hash(code)


def verify_code(plain: str, hashed: str) -> bool:
    """Verify OTP/signing code against stored hash."""
    return pwd_context.verify(plain, hashed)


def hash_password(password: str) -> str:
    """Hash user password for DB storage."""
    return pwd_context.hash(password)


def verify_password(plain: str, hashed: str) -> bool:
    """Verify user password against stored hash."""
    return pwd_context.verify(plain, hashed)


# ── Field-level AES encryption (for PESEL) ────────────────────────────────────
# Using Fernet (AES-128 CBC + HMAC) from cryptography library

from cryptography.fernet import Fernet  # noqa: E402


def _get_fernet() -> Fernet:
    key = settings.SECRET_KEY.encode()[:32].ljust(32, b"=")
    import base64
    fernet_key = base64.urlsafe_b64encode(key)
    return Fernet(fernet_key)


def encrypt_field(value: str) -> str:
    """Encrypt sensitive field (e.g. PESEL) for DB storage."""
    return _get_fernet().encrypt(value.encode()).decode()


def decrypt_field(encrypted: str) -> str:
    """Decrypt sensitive field from DB."""
    return _get_fernet().decrypt(encrypted.encode()).decode()
