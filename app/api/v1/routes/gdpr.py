"""
GDPR endpoints:
  GET  /v1/me/export   — data portability export (all user data as JSON)
  GET  /v1/me/audit-log — security event history
  DELETE /v1/me        — anonymize account (requires no active loans)
"""

import uuid

from fastapi import APIRouter, Request, Response
from sqlalchemy import or_, select

from app.core.dependencies import DB, CurrentUserID, Redis
from app.core.exceptions import ActiveLoansExistError
from app.models.loan import Loan
from app.models.payment import Payment
from app.services.audit_service import AuditService
from app.services.user_service import UserService

router = APIRouter(tags=["GDPR / Account"])


# ── Data export ────────────────────────────────────────────────────────────────

@router.get(
    "/me/export",
    summary="Eksport danych (RODO art. 20 — prawo do przenoszenia danych)",
)
async def export_my_data(
    user_id: CurrentUserID,
    db: DB,
    request: Request,
) -> dict:
    """Returns all personal data held for the authenticated user."""
    user_svc = UserService(db)
    audit_svc = AuditService(db)

    user = await user_svc.get_by_id(user_id)

    # Loans as borrower or lender
    uid = uuid.UUID(user_id)
    loans_result = await db.execute(
        select(Loan).where(or_(Loan.borrower_id == uid, Loan.lender_id == uid))
    )
    loans = loans_result.scalars().all()

    # Payments for those loans
    loan_ids = [l.id for l in loans]
    payments_result = await db.execute(
        select(Payment).where(Payment.loan_id.in_(loan_ids))
    ) if loan_ids else None
    payments = payments_result.scalars().all() if payments_result else []

    # Audit log
    logs = await audit_svc.get_user_logs(user_id)

    await audit_svc.log("gdpr_export", user_id=user_id, request=request)
    await db.commit()

    return {
        "profile": {
            "id": str(user.id),
            "email": user.email,
            "phone_number": user.phone_number,
            "full_name": user.full_name,
            "account_type": user.account_type,
            "is_phone_verified": user.is_phone_verified,
            "address": {
                "street": user.address_street,
                "city": user.address_city,
                "postal_code": user.address_postal_code,
                "country": user.address_country,
            } if user.address_street else None,
            "created_at": user.created_at.isoformat(),
        },
        "loans": [
            {
                "id": str(l.id),
                "role": "borrower" if str(l.borrower_id) == user_id else "lender",
                "status": l.status,
                "loan_amount": l.loan_amount,
                "duration_months": l.duration_months,
                "annual_interest_rate": l.annual_interest_rate,
                "created_at": l.created_at.isoformat(),
            }
            for l in loans
        ],
        "payments": [
            {
                "id": str(p.id),
                "loan_id": str(p.loan_id),
                "installment_number": p.installment_number,
                "amount": p.amount,
                "due_date": p.due_date.isoformat() if p.due_date else None,
                "status": p.status,
            }
            for p in payments
        ],
        "audit_log": [
            {
                "action": e.action,
                "resource_type": e.resource_type,
                "resource_id": e.resource_id,
                "ip_address": e.ip_address,
                "created_at": e.created_at.isoformat(),
            }
            for e in logs
        ],
    }


# ── Audit log ──────────────────────────────────────────────────────────────────

@router.get(
    "/me/audit-log",
    summary="Historia zdarzeń bezpieczeństwa",
)
async def get_audit_log(
    user_id: CurrentUserID,
    db: DB,
) -> list[dict]:
    """Returns the last 100 security events for the authenticated user."""
    audit_svc = AuditService(db)
    logs = await audit_svc.get_user_logs(user_id)
    return [
        {
            "action": e.action,
            "resource_type": e.resource_type,
            "resource_id": e.resource_id,
            "ip_address": e.ip_address,
            "created_at": e.created_at.isoformat(),
            "extra": e.extra,
        }
        for e in logs
    ]


# ── Account deletion ───────────────────────────────────────────────────────────

@router.delete(
    "/me",
    status_code=204,
    summary="Usuń konto (RODO art. 17 — prawo do bycia zapomnianym)",
)
async def delete_my_account(
    user_id: CurrentUserID,
    db: DB,
    redis: Redis,
    request: Request,
) -> Response:
    """
    Anonymizes all PII. Loan records are retained for legal / financial history.
    Blocked if user has active loans.
    """
    uid = uuid.UUID(user_id)

    # Block if active loans exist
    active_result = await db.execute(
        select(Loan).where(
            or_(Loan.borrower_id == uid, Loan.lender_id == uid),
            Loan.status == "active",
        )
    )
    active_loans = active_result.scalars().all()
    if active_loans:
        raise ActiveLoansExistError(len(active_loans))

    audit_svc = AuditService(db)
    await audit_svc.log("account_deleted", user_id=user_id, request=request)

    user_svc = UserService(db)
    await user_svc.anonymize(user_id)
    await db.commit()

    # Immediately block any valid access tokens (TTL = access token lifetime)
    from app.core.config import settings
    await redis.set(
        f"user_blocked:{user_id}",
        "1",
        ex=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
    )

    return Response(status_code=204)
