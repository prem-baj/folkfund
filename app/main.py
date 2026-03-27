import logging
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError, ResponseValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqladmin import Admin
from starlette.middleware.sessions import SessionMiddleware

from app.admin.auth import AdminAuthBackend
from app.admin.views import (
    AuditLogAdmin,
    EarlyRepaymentAdmin,
    LoanAdmin,
    LoanInvitationAdmin,
    NotificationAdmin,
    OverpaymentAdmin,
    PaymentAdmin,
    UserAdmin,
)
from app.api.routes.invite_web import router as invite_web_router
from app.api.v1.routes import auth, calculator, dashboard, debug, early_repayment, gdpr, health, invitations, loans, notifications, overpayments, payments, pdf, signing, stripe, users
from app.core.config import settings
from app.core.database import engine
from app.core.redis import close_redis
from app.middleware.security import RequestIDMiddleware, SecurityHeadersMiddleware

logger = logging.getLogger(__name__)
# NOTE: do NOT call logging.basicConfig() here — it overrides uvicorn's access logger
# and suppresses request logs. Let uvicorn manage the root logging configuration.
#
# Instead, set INFO level only on the "app" namespace so our own loggers (app.services.*,
# app.api.*, etc.) propagate INFO messages up to uvicorn's root StreamHandler.
# The parent level is checked by the originating logger, not re-checked on propagation,
# so this is safe and won't silence uvicorn's own output.
logging.getLogger("app").setLevel(logging.INFO)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup and shutdown lifecycle."""
    # Startup
    print(f"🚀 Folkfund API starting [{settings.APP_ENV}]")

    yield

    # Shutdown
    await engine.dispose()
    await close_redis()
    print("👋 Folkfund API shutting down")


app = FastAPI(
    title="Folkfund API",
    description="Private loan management platform — backend API",
    version="1.0.0",
    docs_url="/docs" if settings.is_development else None,
    redoc_url="/redoc" if settings.is_development else None,
    openapi_url="/openapi.json" if settings.is_development else None,
    lifespan=lifespan,
)

# ── Middleware (order matters: last added = outermost) ────────────────────────
app.add_middleware(SecurityHeadersMiddleware)
app.add_middleware(RequestIDMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"] if settings.is_development else ["https://app.folkfund.pl"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
# SessionMiddleware required by SQLAdmin for login sessions
app.add_middleware(SessionMiddleware, secret_key=settings.ADMIN_SECRET_KEY)

# ── Admin panel ───────────────────────────────────────────────────────────────
_ADMIN_TEMPLATES = os.path.join(os.path.dirname(__file__), "admin", "templates")

admin = Admin(
    app,
    engine,
    title="Folkfund Admin",
    authentication_backend=AdminAuthBackend(secret_key=settings.ADMIN_SECRET_KEY),
    templates_dir=_ADMIN_TEMPLATES,
)
admin.add_view(UserAdmin)
admin.add_view(LoanAdmin)
admin.add_view(PaymentAdmin)
admin.add_view(OverpaymentAdmin)
admin.add_view(EarlyRepaymentAdmin)
admin.add_view(NotificationAdmin)
admin.add_view(AuditLogAdmin)
admin.add_view(LoanInvitationAdmin)


# ── Global exception handlers ─────────────────────────────────────────────────

@app.exception_handler(HTTPException)
async def http_exception_handler(request: Request, exc: HTTPException) -> JSONResponse:
    """Returns structured error body for all HTTPExceptions (including AppError)."""
    detail = exc.detail
    if isinstance(detail, dict):
        content = detail  # our AppError already has {error, message, details}
    else:
        content = {"error": "HTTP_ERROR", "message": str(detail), "details": {}}
    return JSONResponse(status_code=exc.status_code, content=content)


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    """Logs field-level validation errors (safe — no raw values) and returns 422."""
    errors = exc.errors()
    # Build a compact summary: field → message
    summary = ", ".join(
        f"{' → '.join(str(loc) for loc in e['loc'])}: {e['msg']}"
        for e in errors
    )
    logger.warning("422 %s %s | %s", request.method, request.url.path, summary)
    return JSONResponse(status_code=422, content={"detail": jsonable_encoder(errors)})


@app.exception_handler(ResponseValidationError)
async def response_validation_exception_handler(request: Request, exc: ResponseValidationError) -> JSONResponse:
    """
    FastAPI's built-in ResponseValidationError handler silently swallows these
    (returns 500 but logs nothing). We override it so they appear in the terminal.
    This usually means a response_model field got an unexpected value — e.g. a
    Literal/StrEnum mismatch between what the service returns and the schema.
    """
    logger.error(
        "❌ Response validation failed on %s %s — check that service return values match response_model fields\n%s",
        request.method,
        request.url.path,
        exc,
    )
    return JSONResponse(
        status_code=500,
        content={"error": "INTERNAL_ERROR", "message": "Wewnętrzny błąd serwera", "details": {}},
    )


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    """Catches unexpected exceptions — logs them and returns 500."""
    logger.exception("❌ Unhandled exception on %s %s", request.method, request.url.path)
    return JSONResponse(
        status_code=500,
        content={"error": "INTERNAL_ERROR", "message": "Wewnętrzny błąd serwera", "details": {}},
    )


# ── Routers ───────────────────────────────────────────────────────────────────
app.include_router(health.router)
# Web invite redirects — no /v1 prefix (these are user-facing URLs in QR codes)
app.include_router(invite_web_router)
app.include_router(auth.router, prefix="/v1")
app.include_router(users.router, prefix="/v1")
app.include_router(calculator.router, prefix="/v1")

app.include_router(loans.router, prefix="/v1")
app.include_router(invitations.router, prefix="/v1")
app.include_router(signing.router, prefix="/v1")
app.include_router(payments.router, prefix="/v1")
app.include_router(pdf.router, prefix="/v1")
app.include_router(stripe.router, prefix="/v1")
app.include_router(dashboard.router, prefix="/v1")
app.include_router(gdpr.router, prefix="/v1")
app.include_router(notifications.router, prefix="/v1")
app.include_router(overpayments.router, prefix="/v1")
app.include_router(early_repayment.router, prefix="/v1")
app.include_router(debug.router, prefix="/v1")
