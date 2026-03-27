"""
Dashboard routes:
  GET /v1/dashboard          — combined borrower + lender view
  GET /v1/dashboard/borrower — borrower-only view
  GET /v1/dashboard/lender   — lender-only view
"""

from fastapi import APIRouter

from app.core.dependencies import CurrentUserID, DB
from app.schemas.dashboard import (
    BorrowerDashboardResponse,
    CombinedDashboardResponse,
    LenderDashboardResponse,
)
from app.services.dashboard_service import DashboardService

router = APIRouter(prefix="/dashboard", tags=["Dashboard"])


@router.get(
    "",
    response_model=CombinedDashboardResponse,
    summary="Połączony dashboard (pożyczkobiorca + pożyczkodawca)",
)
async def get_combined_dashboard(
    user_id: CurrentUserID,
    db: DB,
) -> CombinedDashboardResponse:
    """Returns both borrower and lender views for the authenticated user."""
    svc = DashboardService(db)
    return await svc.get_combined_dashboard(user_id)


@router.get(
    "/borrower",
    response_model=BorrowerDashboardResponse,
    summary="Dashboard pożyczkobiorcy",
)
async def get_borrower_dashboard(
    user_id: CurrentUserID,
    db: DB,
) -> BorrowerDashboardResponse:
    """All loans where the user is the borrower, with payment progress."""
    svc = DashboardService(db)
    return await svc.get_borrower_dashboard(user_id)


@router.get(
    "/lender",
    response_model=LenderDashboardResponse,
    summary="Dashboard pożyczkodawcy",
)
async def get_lender_dashboard(
    user_id: CurrentUserID,
    db: DB,
) -> LenderDashboardResponse:
    """All loans where the user is the lender, with payments awaiting confirmation."""
    svc = DashboardService(db)
    return await svc.get_lender_dashboard(user_id)
