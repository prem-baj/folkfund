from fastapi import APIRouter

from app.core.dependencies import DB, CurrentUserID
from app.core.exceptions import ForbiddenError
from app.services.loan_service import LoanService
from app.services.payment_service import PaymentService
from app.services.push_notifications import notify_payment_confirmed, notify_payment_marked

router = APIRouter(prefix="/loans", tags=["Payments"])


@router.post(
    "/{loan_id}/payments/generate",
    status_code=201,
    summary="Wygeneruj harmonogram spłat (po aktywacji)",
)
async def generate_payment_schedule(
    loan_id: str,
    user_id: CurrentUserID,
    db: DB,
) -> dict:
    """
    Generates repayment schedule from amortization table.
    Idempotent — safe to call multiple times.
    """
    loan_svc = LoanService(db)
    loan = await loan_svc.get_by_id(loan_id)
    loan_svc.get_role(loan, user_id)  # must be a party

    pay_svc = PaymentService(db)
    payments = await pay_svc.generate_schedule(loan)

    return {
        "loan_id": loan_id,
        "installments_count": len(payments),
        "payments": [pay_svc.to_payment_dict(p) for p in payments],
    }


@router.get(
    "/{loan_id}/payments",
    summary="Pobierz harmonogram spłat",
)
async def get_payment_schedule(
    loan_id: str,
    user_id: CurrentUserID,
    db: DB,
) -> dict:
    loan_svc = LoanService(db)
    loan = await loan_svc.get_by_id(loan_id)
    loan_svc.get_role(loan, user_id)

    pay_svc = PaymentService(db)
    payments = await pay_svc.get_schedule(loan_id)

    return {
        "loan_id": loan_id,
        "summary": pay_svc.summary(payments),
        "payments": [pay_svc.to_payment_dict(p) for p in payments],
    }


@router.post(
    "/{loan_id}/payments/{payment_id}/report-paid",
    summary="Pożyczkobiorca zgłasza wpłatę",
)
async def report_paid(
    loan_id: str,
    payment_id: str,
    user_id: CurrentUserID,
    db: DB,
) -> dict:
    pay_svc = PaymentService(db)
    payment = await pay_svc.get_payment(payment_id)

    # Verify payment belongs to this loan
    if str(payment.loan_id) != loan_id:
        raise ForbiddenError("Płatność nie należy do tej umowy")

    payment = await pay_svc.report_paid(payment, user_id)

    loan_svc = LoanService(db)
    loan = await loan_svc.get_by_id(loan_id)
    if loan.lender_id:
        amount_pln = f"{payment.amount / 100:.2f}"
        await notify_payment_marked(
            lender_id=str(loan.lender_id),
            loan_id=loan_id,
            payment_id=payment_id,
            amount_pln=amount_pln,
        )

    return pay_svc.to_payment_dict(payment)


@router.post(
    "/{loan_id}/payments/{payment_id}/confirm-receipt",
    summary="Pożyczkodawca potwierdza otrzymanie",
)
async def confirm_receipt(
    loan_id: str,
    payment_id: str,
    user_id: CurrentUserID,
    db: DB,
) -> dict:
    pay_svc = PaymentService(db)
    payment = await pay_svc.get_payment(payment_id)

    if str(payment.loan_id) != loan_id:
        raise ForbiddenError("Płatność nie należy do tej umowy")

    payment = await pay_svc.confirm_receipt(payment, user_id)

    loan_svc = LoanService(db)
    loan = await loan_svc.get_by_id(loan_id)
    amount_pln = f"{payment.amount / 100:.2f}"
    await notify_payment_confirmed(
        borrower_id=str(loan.borrower_id),
        loan_id=loan_id,
        payment_id=payment_id,
        amount_pln=amount_pln,
    )

    # Check if loan completed (all payments confirmed)
    result = pay_svc.to_payment_dict(payment)
    if loan.status == "completed":
        result["loan_completed"] = True
        result["loan_completed_message"] = "Gratulacje! Wszystkie raty zostały spłacone."
    return result


@router.post(
    "/{loan_id}/payments/{payment_id}/decline",
    summary="Pożyczkodawca odrzuca zgłoszenie wpłaty",
)
async def decline_payment(
    loan_id: str,
    payment_id: str,
    user_id: CurrentUserID,
    db: DB,
) -> dict:
    """
    Lender disputes the borrower's payment report.
    Resets payment status to 'scheduled' or 'overdue' depending on due date.
    Borrower must re-report after transferring the funds.
    """
    pay_svc = PaymentService(db)
    payment = await pay_svc.get_payment(payment_id)

    if str(payment.loan_id) != loan_id:
        raise ForbiddenError("Płatność nie należy do tej umowy")

    payment = await pay_svc.decline_payment(payment, user_id)
    return pay_svc.to_payment_dict(payment)


@router.get(
    "/{loan_id}/payments/{payment_id}",
    summary="Szczegóły płatności",
)
async def get_payment_detail(
    loan_id: str,
    payment_id: str,
    user_id: CurrentUserID,
    db: DB,
) -> dict:
    loan_svc = LoanService(db)
    loan = await loan_svc.get_by_id(loan_id)
    loan_svc.get_role(loan, user_id)

    pay_svc = PaymentService(db)
    payment = await pay_svc.get_payment(payment_id)

    if str(payment.loan_id) != loan_id:
        raise ForbiddenError("Płatność nie należy do tej umowy")

    return pay_svc.to_payment_dict(payment)
