"""
PDF service — generates loan agreement PDF using WeasyPrint + Jinja2 HTML template.

Storage: ./storage/agreements/{loan_id}.pdf (7-year GDPR retention)
"""

import os
import re
from datetime import UTC, datetime
from pathlib import Path

from jinja2 import Environment, FileSystemLoader
from weasyprint import HTML

from app.core.config import settings
from app.models.loan import Loan
from app.services.calculator_service import LoanCalculatorService
from app.services.user_service import UserService


TEMPLATE_DIR = Path(__file__).parent.parent / "templates"
STORAGE_DIR = Path(settings.PDF_STORAGE_PATH)

_jinja = Environment(loader=FileSystemLoader(str(TEMPLATE_DIR)), autoescape=True)


class PDFService:
    def get_pdf_path(self, loan_id: str) -> Path:
        return STORAGE_DIR / f"{loan_id}.pdf"

    def pdf_exists(self, loan_id: str) -> bool:
        return self.get_pdf_path(loan_id).exists()

    async def generate(self, loan: Loan, db) -> Path:
        """
        Generate loan agreement PDF and save to disk.
        Returns the file path.
        """
        STORAGE_DIR.mkdir(parents=True, exist_ok=True)
        path = self.get_pdf_path(str(loan.id))

        context = await self._build_context(loan, db)
        html_content = _jinja.get_template("loan_agreement.html").render(**context)

        # Run WeasyPrint in thread pool to avoid blocking the event loop
        import asyncio
        loop = asyncio.get_event_loop()
        await loop.run_in_executor(
            None,
            lambda: HTML(string=html_content, base_url=str(TEMPLATE_DIR)).write_pdf(str(path))
        )
        return path

    async def _build_context(self, loan: Loan, db) -> dict:
        """Build Jinja2 template context from loan data."""
        from datetime import date

        user_svc = UserService(db)
        borrower = loan.borrower
        lender = loan.lender

        # Decrypt PESELs for the document
        borrower_pesel = user_svc.get_decrypted_pesel(borrower) if borrower and borrower.pesel_encrypted else None
        lender_pesel = user_svc.get_decrypted_pesel(lender) if lender and lender.pesel_encrypted else None

        def fmt_address(user) -> str | None:
            parts = [user.address_street, user.address_city, user.address_postal_code]
            parts = [p for p in parts if p]
            return ", ".join(parts) if parts else None

        # Calculate amortization table
        calc = LoanCalculatorService()
        first_date = loan.first_payment_date.date() if loan.first_payment_date else date.today()
        result = calc.calculate(
            loan_amount=loan.loan_amount,
            annual_interest_rate_bps=loan.annual_interest_rate,
            duration_months=loan.duration_months,
            first_payment_date=first_date,
        )

        schedule_rows = []
        for row in result.amortization_table:
            schedule_rows.append({
                "month": row.month,
                "payment_date": row.payment_date[:10],  # YYYY-MM-DD
                "installment_pln": f"{row.installment / 100:,.2f}".replace(",", " "),
                "principal_pln": f"{row.principal / 100:,.2f}".replace(",", " "),
                "interest_pln": f"{row.interest / 100:,.2f}".replace(",", " "),
                "balance_pln": f"{row.balance_after / 100:,.2f}".replace(",", " "),
            })

        last_date = result.amortization_table[-1].payment_date[:10] if result.amortization_table else "—"

        def fmt_pln(grosze: int) -> str:
            return f"{grosze / 100:,.2f}".replace(",", " ")

        now = datetime.now(UTC)
        monthly_rate = loan.annual_interest_rate / 100 / 12

        return {
            "loan_id": str(loan.id)[:8].upper(),
            "contract_date": (loan.activated_at or now).strftime("%d.%m.%Y"),
            "generated_at": now.strftime("%d.%m.%Y %H:%M"),

            # Borrower
            "borrower_name": borrower.full_name or "(brak imienia)",
            "borrower_phone": borrower.phone_number,
            "borrower_pesel": borrower_pesel,
            "borrower_address": fmt_address(borrower) if borrower else None,
            "borrower_signed_at": loan.signed_by_borrower_at.strftime("%d.%m.%Y %H:%M") if loan.signed_by_borrower_at else "—",

            # Lender
            "lender_name": lender.full_name or "(brak imienia)" if lender else "—",
            "lender_phone": lender.phone_number if lender else "—",
            "lender_pesel": lender_pesel,
            "lender_address": fmt_address(lender) if lender else None,
            "lender_signed_at": loan.signed_by_lender_at.strftime("%d.%m.%Y %H:%M") if loan.signed_by_lender_at else "—",

            # Amounts
            "loan_amount_pln": fmt_pln(loan.loan_amount),
            "monthly_installment_pln": fmt_pln(loan.monthly_installment),
            "total_repayment_pln": fmt_pln(loan.total_repayment),
            "total_interest_pln": fmt_pln(loan.total_interest),
            "annual_rate_pct": f"{loan.annual_interest_rate / 100:.2f}",
            "monthly_rate_pct": f"{monthly_rate:.4f}",
            "duration_months": loan.duration_months,
            "first_payment_date": first_date.strftime("%d.%m.%Y"),
            "last_payment_date": last_date,
            "loan_amount_words": _amount_to_words(loan.loan_amount),

            # Flags
            "pcc3_required": loan.pcc3_required,

            # Schedule
            "schedule": schedule_rows,
        }


def _amount_to_words(grosze: int) -> str:
    """Convert grosze to Polish zloty word representation (simplified)."""
    zloty = grosze // 100
    # Simple mapping for common amounts — full Polish inflection would require a library
    ones = ["", "jeden", "dwa", "trzy", "cztery", "pięć", "sześć", "siedem", "osiem", "dziewięć"]
    teens = ["dziesięć", "jedenaście", "dwanaście", "trzynaście", "czternaście", "piętnaście",
             "szesnaście", "siedemnaście", "osiemnaście", "dziewiętnaście"]
    tens = ["", "", "dwadzieścia", "trzydzieści", "czterdzieści", "pięćdziesiąt",
            "sześćdziesiąt", "siedemdziesiąt", "osiemdziesiąt", "dziewięćdziesiąt"]
    hundreds = ["", "sto", "dwieście", "trzysta", "czterysta", "pięćset",
                "sześćset", "siedemset", "osiemset", "dziewięćset"]
    thousands = ["", "tysiąc", "tysiące", "tysięcy"]

    if zloty == 0:
        return "zero"

    parts = []
    th = zloty // 1000
    rem = zloty % 1000

    if th > 0:
        if th == 1:
            parts.append("jeden tysiąc")
        elif 2 <= th <= 4:
            parts.append(f"{ones[th]} tysiące")
        elif th < 10:
            parts.append(f"{ones[th]} tysięcy")
        else:
            parts.append(f"{th} tysięcy")

    if rem > 0:
        h = rem // 100
        t = (rem % 100) // 10
        o = rem % 10
        if h:
            parts.append(hundreds[h])
        if t == 1:
            parts.append(teens[o])
        else:
            if t:
                parts.append(tens[t])
            if o:
                parts.append(ones[o])

    return " ".join(parts)
