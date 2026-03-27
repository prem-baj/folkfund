from functools import lru_cache
from typing import Literal

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # ── App ──────────────────────────────────────────────────────────────────
    APP_ENV: Literal["development", "staging", "production"] = "development"
    APP_NAME: str = "Folkfund API"
    APP_VERSION: str = "1.0.0"
    DEBUG: bool = True

    # ── JWT ──────────────────────────────────────────────────────────────────
    SECRET_KEY: str = "dev-secret-change-in-production"
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 15
    REFRESH_TOKEN_EXPIRE_DAYS: int = 30

    # ── Database ─────────────────────────────────────────────────────────────
    DATABASE_URL: str = "postgresql+asyncpg://familybond:familybond@localhost:5432/familybond"
    DATABASE_URL_SYNC: str = "postgresql://familybond:familybond@localhost:5432/familybond"
    DB_POOL_SIZE: int = 10
    DB_MAX_OVERFLOW: int = 20

    # ── Redis ─────────────────────────────────────────────────────────────────
    REDIS_URL: str = "redis://localhost:6379/0"

    # ── Celery ───────────────────────────────────────────────────────────────
    CELERY_BROKER_URL: str = "redis://localhost:6379/0"
    CELERY_RESULT_BACKEND: str = "redis://localhost:6379/1"

    # ── Social Auth ──────────────────────────────────────────────────────────
    GOOGLE_CLIENT_ID: str = "placeholder"
    APPLE_BUNDLE_ID: str = "placeholder"

    # ── Stripe ───────────────────────────────────────────────────────────────
    STRIPE_SECRET_KEY: str = "sk_test_placeholder"
    STRIPE_WEBHOOK_SECRET: str = "whsec_placeholder"
    STRIPE_PUBLISHABLE_KEY: str = "pk_test_placeholder"

    # ── SMSAPI ───────────────────────────────────────────────────────────────
    SMSAPI_TOKEN: str = ""
    SMSAPI_SENDER_NAME: str = "Folkfund"
    SMSAPI_BASE_URL: str = "https://api.smsapi.pl"

    # ── SendGrid ─────────────────────────────────────────────────────────────
    SENDGRID_API_KEY: str = ""
    SENDGRID_FROM_EMAIL: str = "noreply@folkfund.pl"
    SENDGRID_FROM_NAME: str = "Folkfund"

    # ── Firebase (FCM) ────────────────────────────────────────────────────────
    FIREBASE_SERVICE_ACCOUNT_JSON: str = "./firebase-service-account.json"

    # ── Storage (PDF) ─────────────────────────────────────────────────────────
    PDF_STORAGE_PATH: str = "./storage/agreements"

    # ── NBP API ───────────────────────────────────────────────────────────────
    NBP_API_URL: str = "https://api.nbp.pl/api"
    NBP_RATE_CACHE_TTL_SECONDS: int = 86400  # 24h

    # ── OTP / Signing codes ───────────────────────────────────────────────────
    OTP_TTL_SECONDS: int = 300       # 5 minutes
    SIGNING_CODE_TTL_SECONDS: int = 600  # 10 minutes
    MAX_OTP_ATTEMPTS: int = 5
    MAX_SIGNING_ATTEMPTS: int = 3

    # ── Invite / Deep links ──────────────────────────────────────────────────
    # Base URL used in QR codes and deep links.
    # In production this is the main domain (folkfund.pl) which has Universal
    # Links / App Links configured so iOS/Android opens the app directly.
    # The backend also serves /invite/{token} as a smart-redirect fallback.
    INVITE_BASE_URL: str = "https://folkfund.pl"
    # iOS bundle ID and Android package name for Universal Links / App Links
    IOS_BUNDLE_ID: str = "app.folkfund.pl"
    IOS_TEAM_ID: str = "XXXXXXXXXX"       # set in .env for production
    ANDROID_PACKAGE: str = "app.folkfund.pl"

    # ── Admin panel ───────────────────────────────────────────────────────────
    ADMIN_USERNAME: str = "admin"
    ADMIN_PASSWORD: str = "changeme"
    ADMIN_SECRET_KEY: str = "admin-secret-change-in-production"

    # ── Business rules ────────────────────────────────────────────────────────
    MIN_LOAN_AMOUNT: int = 100_000     # 1,000 PLN in grosze
    MAX_LOAN_AMOUNT: int = 50_000_000  # 500,000 PLN in grosze
    MIN_FEE: int = 900                 # 9 PLN
    MAX_FEE: int = 9_900               # 99 PLN
    FEE_RATE: float = 0.003            # 0.3%
    MAX_NEGOTIATION_ROUNDS: int = 3
    LOAN_DRAFT_EXPIRE_DAYS: int = 30
    PCC3_THRESHOLD: int = 963_700      # 9,637 PLN in grosze
    LENDER_CONFIRMATION_HOURS: int = 48

    @field_validator("APP_ENV")
    @classmethod
    def validate_env(cls, v: str) -> str:
        allowed = {"development", "staging", "production"}
        if v not in allowed:
            raise ValueError(f"APP_ENV must be one of: {allowed}")
        return v

    @property
    def is_production(self) -> bool:
        return self.APP_ENV == "production"

    @property
    def is_development(self) -> bool:
        return self.APP_ENV == "development"


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
