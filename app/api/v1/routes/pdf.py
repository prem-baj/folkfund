from pathlib import Path

from fastapi import APIRouter
from fastapi.responses import FileResponse

from app.core.dependencies import DB, CurrentUserID
from app.core.exceptions import NotFoundError, ValidationError
from app.services.loan_service import LoanService
from app.services.pdf_service import PDFService

router = APIRouter(prefix="/loans", tags=["PDF"])


@router.post(
    "/{loan_id}/pdf/generate",
    summary="Wygeneruj PDF umowy pożyczki",
    status_code=201,
)
async def generate_pdf(
    loan_id: str,
    user_id: CurrentUserID,
    db: DB,
) -> dict:
    """
    Generates the loan agreement PDF.
    Loan must be 'active' or 'completed'.
    Returns metadata; use GET /pdf to download.
    """
    loan_svc = LoanService(db)
    loan = await loan_svc.get_by_id(loan_id)
    loan_svc.get_role(loan, user_id)

    if loan.status not in {"active", "completed"}:
        raise ValidationError(
            f"PDF dostępny tylko dla aktywnych lub ukończonych umów. Status: '{loan.status}'",
            field="status",
        )

    pdf_svc = PDFService()
    path = await pdf_svc.generate(loan, db)
    size_kb = round(path.stat().st_size / 1024, 1)

    return {
        "loan_id": loan_id,
        "status": "generated",
        "filename": path.name,
        "size_kb": size_kb,
        "message": "PDF umowy wygenerowany pomyślnie.",
    }


@router.get(
    "/{loan_id}/pdf",
    summary="Pobierz PDF umowy",
)
async def download_pdf(
    loan_id: str,
    user_id: CurrentUserID,
    db: DB,
) -> FileResponse:
    """
    Downloads the loan agreement PDF.
    If not generated yet, generates it on the fly.
    """
    loan_svc = LoanService(db)
    loan = await loan_svc.get_by_id(loan_id)
    loan_svc.get_role(loan, user_id)

    if loan.status not in {"active", "completed"}:
        raise ValidationError(
            f"PDF dostępny tylko dla aktywnych lub ukończonych umów. Status: '{loan.status}'",
            field="status",
        )

    pdf_svc = PDFService()
    if not pdf_svc.pdf_exists(loan_id):
        await pdf_svc.generate(loan, db)

    path = pdf_svc.get_pdf_path(loan_id)
    return FileResponse(
        path=str(path),
        media_type="application/pdf",
        filename=f"umowa_folkfund_{loan_id[:8]}.pdf",
    )
