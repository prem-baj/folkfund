from fastapi import APIRouter, Query

from app.core.dependencies import DB, CurrentUserID, Redis
from app.core.exceptions import ForbiddenError, InterestRateTooHighError
from app.services.payment_service import PaymentService
from app.schemas.loan import (
    CreateLoanRequest,
    DeclineRequest,
    InviteLenderRequest,
    InviteResponse,
    LoanDetailResponse,
    LoanListResponse,
    NegotiationHistoryResponse,
    NegotiationRoundResponse,
    ProposeChangesRequest,
    ProposeChangesResponse,
    UserBriefInLoan,
)
from app.services.invitation_service import InvitationService
from app.services.loan_service import LoanService
from app.services.nbp_service import NBPService
from app.services.push_notifications import notify_loan_invitation, notify_negotiation_update, notify_signing_ready
from app.services.user_service import UserService

router = APIRouter(prefix="/loans", tags=["Loans"])


@router.post("", response_model=LoanDetailResponse, status_code=201, summary="Utwórz szkic umowy")
async def create_loan(
    body: CreateLoanRequest,
    user_id: CurrentUserID,
    db: DB,
    redis: Redis,
) -> LoanDetailResponse:
    """Borrower creates a loan draft. Validates interest rate vs NBP max."""
    nbp = NBPService(redis)
    nbp_data = await nbp.get_reference_rate()
    if body.annual_interest_rate > nbp_data["max_loan_rate"]:
        raise InterestRateTooHighError(
            body.annual_interest_rate, nbp_data["max_loan_rate"], nbp_data["reference_rate"]
        )

    svc = LoanService(db)
    loan = await svc.create(user_id, body)
    # Reload with relations
    loan = await svc.get_by_id(str(loan.id))
    return _to_detail_response(svc, loan, user_id)


@router.get("", response_model=LoanListResponse, summary="Lista moich umów")
async def list_loans(
    user_id: CurrentUserID,
    db: DB,
    status: str | None = Query(None),
    role: str | None = Query(None),
    page: int = Query(1, ge=1),
    per_page: int = Query(20, ge=1, le=100),
) -> LoanListResponse:
    svc = LoanService(db)
    loans, total = await svc.get_user_loans(user_id, status=status, role=role, page=page, per_page=per_page)
    data = [svc.to_brief_dict(loan, user_id) for loan in loans]
    return LoanListResponse(
        data=data,
        pagination={
            "page": page,
            "per_page": per_page,
            "total": total,
            "total_pages": -(-total // per_page),  # ceiling division
        },
    )


@router.get("/{loan_id}", response_model=LoanDetailResponse, summary="Szczegóły umowy")
async def get_loan(
    loan_id: str,
    user_id: CurrentUserID,
    db: DB,
) -> LoanDetailResponse:
    svc = LoanService(db)
    loan = await svc.get_by_id(loan_id)
    svc.get_role(loan, user_id)  # raises ForbiddenError if not a party
    return _to_detail_response(svc, loan, user_id)


@router.post("/{loan_id}/invite", response_model=InviteResponse, summary="Wyślij zaproszenie do lender'a")
async def invite_lender(
    loan_id: str,
    body: InviteLenderRequest,
    user_id: CurrentUserID,
    db: DB,
    redis: Redis,
) -> InviteResponse:
    svc = LoanService(db)
    loan = await svc.get_by_id(loan_id)

    inv_svc = InvitationService(db)
    invitation = await inv_svc.create_invitation(loan, user_id, body)
    result = inv_svc.build_invite_response(invitation)

    # Notify lender via FCM if they already have the app (non-QR channels only)
    if body.channel != "qr_code" and body.lender_contact:
        user_svc = UserService(db)
        lender = (
            await user_svc.get_by_email(body.lender_contact)
            if body.channel == "email"
            else await user_svc.get_by_phone(body.lender_contact)
        )
        if lender:
            has_app = bool(await redis.smembers(f"fcm:{lender.id}"))
            if has_app:
                borrower = await user_svc.get_by_id(user_id)
                await notify_loan_invitation(
                    lender_id=str(lender.id),
                    loan_id=loan_id,
                    borrower_name=borrower.full_name or borrower.phone_number or "Pożyczkobiorca",
                )

    return InviteResponse(**result)


@router.post("/{loan_id}/accept", summary="Lender akceptuje warunki umowy")
async def accept_loan(
    loan_id: str,
    user_id: CurrentUserID,
    db: DB,
) -> dict:
    svc = LoanService(db)
    loan = await svc.get_by_id(loan_id)
    await svc.accept(loan, user_id)

    if loan.status == "ready_to_sign" and loan.lender_id:
        await notify_signing_ready(
            borrower_id=str(loan.borrower_id),
            lender_id=str(loan.lender_id),
            loan_id=loan_id,
        )

    return {
        "loan_id": loan_id,
        "status": loan.status,
        "message": "Warunki zaakceptowane. Przejdź do podpisania umowy.",
    }


@router.post("/{loan_id}/decline", summary="Lender odrzuca umowę")
async def decline_loan(
    loan_id: str,
    body: DeclineRequest,
    user_id: CurrentUserID,
    db: DB,
) -> dict:
    svc = LoanService(db)
    loan = await svc.get_by_id(loan_id)
    await svc.decline(loan, user_id, body.reason)
    return {
        "loan_id": loan_id,
        "status": loan.status,
        "message": "Umowa odrzucona. Żadna opłata nie zostanie pobrana.",
    }


@router.post("/{loan_id}/propose-changes", response_model=ProposeChangesResponse, summary="Złóż kontrpropozycję")
async def propose_changes(
    loan_id: str,
    body: ProposeChangesRequest,
    user_id: CurrentUserID,
    db: DB,
    redis: Redis,
) -> ProposeChangesResponse:
    # Validate rate against NBP
    nbp = NBPService(redis)
    nbp_data = await nbp.get_reference_rate()
    if body.annual_interest_rate > nbp_data["max_loan_rate"]:
        raise InterestRateTooHighError(
            body.annual_interest_rate, nbp_data["max_loan_rate"], nbp_data["reference_rate"]
        )

    svc = LoanService(db)
    loan = await svc.get_by_id(loan_id)
    loan = await svc.propose_changes(loan, user_id, body)

    # Notify the other party
    other_party_id = (
        str(loan.lender_id)
        if str(loan.borrower_id) == user_id
        else str(loan.borrower_id)
    )
    if other_party_id:
        await notify_negotiation_update(recipient_id=other_party_id, loan_id=loan_id)

    from app.services.calculator_service import LoanCalculatorService
    calc = LoanCalculatorService()
    result = calc.calculate(body.loan_amount, body.annual_interest_rate, body.duration_months)

    return ProposeChangesResponse(
        loan_id=loan_id,
        status=loan.status,
        current_round=loan.current_round,
        rounds_remaining=max(0, 3 - loan.current_round),
        proposal={
            "loan_amount": body.loan_amount,
            "annual_interest_rate": body.annual_interest_rate,
            "duration_months": body.duration_months,
            "monthly_installment": result.monthly_installment,
            "total_interest": result.total_interest,
            "comment": body.comment,
            "proposed_by": "lender",
            "proposed_at": loan.updated_at.isoformat(),
        },
    )


@router.get("/{loan_id}/negotiation-history", response_model=NegotiationHistoryResponse, summary="Historia negocjacji")
async def negotiation_history(
    loan_id: str,
    user_id: CurrentUserID,
    db: DB,
) -> NegotiationHistoryResponse:
    svc = LoanService(db)
    loan = await svc.get_by_id(loan_id)
    svc.get_role(loan, user_id)

    rounds = []
    for neg in loan.negotiations:
        role = "borrower" if str(neg.proposed_by_id) == str(loan.borrower_id) else "lender"
        rounds.append(NegotiationRoundResponse(
            round=neg.round_number,
            proposed_by=role,
            loan_amount=neg.loan_amount,
            annual_interest_rate=neg.annual_interest_rate,
            duration_months=neg.duration_months,
            comment=neg.comment,
            proposed_at=neg.created_at,
        ))

    return NegotiationHistoryResponse(loan_id=loan_id, rounds=rounds)


@router.get("/{loan_id}/history", summary="Oś czasu zdarzeń umowy")
async def loan_history(
    loan_id: str,
    user_id: CurrentUserID,
    db: DB,
) -> dict:
    """
    Returns a chronological activity timeline for a loan.
    Synthesized from loan lifecycle events, negotiations, signing and payments.
    No new table — reads existing data.
    """
    svc = LoanService(db)
    loan = await svc.get_by_id(loan_id)
    svc.get_role(loan, user_id)

    events: list[dict] = []

    def add(ts, event_type: str, title: str, detail: str | None = None):
        if ts:
            events.append({
                "timestamp": ts.isoformat() if hasattr(ts, "isoformat") else ts,
                "type": event_type,
                "title": title,
                "detail": detail,
            })

    # Loan lifecycle
    add(loan.created_at, "loan_created", "Umowa utworzona", f"Kwota: {loan.loan_amount / 100:.2f} PLN")
    add(loan.activated_at, "loan_activated", "Umowa aktywowana — spłata rozpoczęta")
    if loan.status in ("completed",):
        add(loan.updated_at, "loan_completed", "Pożyczka spłacona w całości 🎉")
    if loan.status == "cancelled":
        add(loan.updated_at, "loan_cancelled", "Umowa anulowana")

    # Signing events
    add(loan.signed_by_borrower_at, "signed_borrower", "Pożyczkobiorca podpisał umowę")
    add(loan.signed_by_lender_at, "signed_lender", "Pożyczkodawca podpisał umowę")

    # Negotiation rounds
    for neg in loan.negotiations:
        role = "pożyczkobiorca" if str(neg.proposed_by_id) == str(loan.borrower_id) else "pożyczkodawca"
        add(
            neg.created_at,
            "negotiation",
            f"Runda {neg.round_number} — kontrpropozycja ({role})",
            f"{neg.loan_amount / 100:.2f} PLN / {neg.annual_interest_rate / 100:.2f}% / {neg.duration_months} mies.",
        )

    # Payment events
    pay_svc = PaymentService(db)
    payments = await pay_svc.get_schedule(loan_id)
    for p in payments:
        if p.paid_reported_at:
            add(p.paid_reported_at, "payment_reported",
                f"Rata {p.installment_number} zgłoszona jako zapłacona",
                f"{p.amount / 100:.2f} PLN")
        if p.confirmed_at:
            add(p.confirmed_at, "payment_confirmed",
                f"Rata {p.installment_number} potwierdzona przez pożyczkodawcę",
                f"{p.amount / 100:.2f} PLN")
        if p.overdue_at:
            add(p.overdue_at, "payment_overdue",
                f"Rata {p.installment_number} stała się zaległa",
                f"Termin: {p.due_date.date().isoformat()}")

    # Sort chronologically
    events.sort(key=lambda e: e["timestamp"])

    return {"loan_id": loan_id, "events": events, "total": len(events)}


# ── Helper ────────────────────────────────────────────────────────────────────

def _to_detail_response(svc: LoanService, loan, user_id: str) -> LoanDetailResponse:
    d = svc.to_detail_dict(loan, user_id)
    return LoanDetailResponse(
        id=d["id"],
        status=d["status"],
        my_role=d["my_role"],
        borrower=UserBriefInLoan(**d["borrower"]),
        lender=UserBriefInLoan(**d["lender"]) if d["lender"] else None,
        loan_amount=d["loan_amount"],
        annual_interest_rate=d["annual_interest_rate"],
        duration_months=d["duration_months"],
        monthly_installment=d["monthly_installment"],
        total_repayment=d["total_repayment"],
        total_interest=d["total_interest"],
        relationship_type=d["relationship_type"],
        pcc3_required=d["pcc3_required"],
        pcc3_warning=d["pcc3_warning"],
        fee_amount=d["fee_amount"],
        first_payment_date=d["first_payment_date"],
        current_round=d["current_round"],
        signed_by_borrower_at=d["signed_by_borrower_at"],
        signed_by_lender_at=d["signed_by_lender_at"],
        activated_at=d["activated_at"],
        created_at=d["created_at"],
        expires_at=d["expires_at"],
    )
