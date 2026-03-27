"""
Loan calculator service.

All monetary values are in grosze (integer), e.g.:
  5_000_000 = 50,000.00 PLN

All rates are in basis points (integer), e.g.:
  600 = 6.00%

Schedule type: annuity (równe raty kapitałowo-odsetkowe).
"""

from dataclasses import dataclass
from datetime import date
from dateutil.relativedelta import relativedelta


@dataclass
class InstallmentRow:
    month: int
    payment_date: str
    installment: int       # total payment (grosze)
    principal: int         # principal portion (grosze)
    interest: int          # interest portion (grosze)
    balance_after: int     # remaining balance after payment (grosze)


@dataclass
class CalculationResult:
    loan_amount: int
    annual_interest_rate: int         # bps
    duration_months: int
    monthly_installment: int          # grosze (rounded)
    total_repayment: int              # grosze
    total_interest: int               # grosze
    lender_effective_annual_return: int  # bps (approximation)
    fee: dict
    bank_comparison: dict
    amortization_table: list[InstallmentRow]


class LoanCalculatorService:
    # Assumed bank rate for comparison: current avg Polish bank loan ~10%
    BANK_RATE_BPS = 1000
    # Assumed savings account rate for lender comparison: ~4%
    SAVINGS_RATE_BPS = 400

    def calculate(
        self,
        loan_amount: int,
        annual_interest_rate_bps: int,
        duration_months: int,
        first_payment_date: date | None = None,
    ) -> CalculationResult:
        """
        Full annuity calculation.
        Returns CalculationResult with amortization table.
        """
        if first_payment_date is None:
            # Default: first payment 1 month from today
            from datetime import date as date_cls
            today = date_cls.today()
            first_payment_date = (today + relativedelta(months=1)).replace(day=1)

        monthly_rate = annual_interest_rate_bps / 100 / 100 / 12  # decimal monthly rate

        # Annuity formula: PMT = P * r * (1+r)^n / ((1+r)^n - 1)
        if monthly_rate == 0:
            # 0% interest — equal principal payments
            monthly_installment_exact = loan_amount / duration_months
        else:
            factor = (1 + monthly_rate) ** duration_months
            monthly_installment_exact = loan_amount * monthly_rate * factor / (factor - 1)

        monthly_installment = round(monthly_installment_exact)

        # Build amortization table
        table: list[InstallmentRow] = []
        balance = loan_amount

        for i in range(1, duration_months + 1):
            payment_date = first_payment_date + relativedelta(months=i - 1)
            interest = round(balance * monthly_rate)
            principal = monthly_installment - interest

            # Last installment: adjust for rounding drift
            if i == duration_months:
                principal = balance
                monthly_installment_this = principal + interest
            else:
                monthly_installment_this = monthly_installment

            balance_after = balance - principal
            if balance_after < 0:
                balance_after = 0

            table.append(InstallmentRow(
                month=i,
                payment_date=payment_date.isoformat(),
                installment=monthly_installment_this,
                principal=principal,
                interest=interest,
                balance_after=balance_after,
            ))
            balance = balance_after

        total_repayment = sum(row.installment for row in table)
        total_interest = total_repayment - loan_amount

        # Lender effective annual return ≈ interest / loan_amount / years * 10000 bps
        years = duration_months / 12
        if loan_amount > 0 and years > 0:
            lender_return_bps = round(total_interest / loan_amount / years * 10000)
        else:
            lender_return_bps = 0

        # Fee calculation
        fee = self._calculate_fee(loan_amount)

        # Bank comparison
        bank_comparison = self._bank_comparison(
            loan_amount, duration_months, total_repayment
        )

        return CalculationResult(
            loan_amount=loan_amount,
            annual_interest_rate=annual_interest_rate_bps,
            duration_months=duration_months,
            monthly_installment=monthly_installment,
            total_repayment=total_repayment,
            total_interest=total_interest,
            lender_effective_annual_return=lender_return_bps,
            fee=fee,
            bank_comparison=bank_comparison,
            amortization_table=table,
        )

    def _calculate_fee(self, loan_amount: int) -> dict:
        """Fee = max(MIN_FEE, min(MAX_FEE, loan_amount * 0.3%))"""
        from app.core.config import settings
        raw = round(loan_amount * settings.FEE_RATE)
        fee = max(settings.MIN_FEE, min(settings.MAX_FEE, raw))
        return {
            "amount": fee,
            "calculation": f"{loan_amount} × 0.3% = {raw} (min: {settings.MIN_FEE}, max: {settings.MAX_FEE})",
        }

    def _bank_comparison(
        self,
        loan_amount: int,
        duration_months: int,
        familybond_total: int,
    ) -> dict:
        """Compare FamilyBond rate vs estimated bank loan rate."""
        bank_monthly_rate = self.BANK_RATE_BPS / 100 / 100 / 12

        if bank_monthly_rate == 0:
            bank_monthly = round(loan_amount / duration_months)
        else:
            factor = (1 + bank_monthly_rate) ** duration_months
            bank_monthly = round(loan_amount * bank_monthly_rate * factor / (factor - 1))

        bank_total = bank_monthly * duration_months
        borrower_savings = bank_total - familybond_total

        # Lender extra vs savings account
        savings_monthly_rate = self.SAVINGS_RATE_BPS / 100 / 100 / 12
        savings_total = 0
        balance = loan_amount
        for _ in range(duration_months):
            savings_total += round(balance * savings_monthly_rate)
            balance -= round(loan_amount / duration_months)

        familybond_interest = familybond_total - loan_amount
        lender_extra = familybond_interest - savings_total

        return {
            "bank_rate": self.BANK_RATE_BPS,
            "bank_monthly_installment": bank_monthly,
            "bank_total_repayment": bank_total,
            "borrower_savings": max(0, borrower_savings),
            "lender_extra_vs_savings_account": max(0, lender_extra),
        }
