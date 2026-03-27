"""
SQLAdmin views — one class per model.

All views are read-only by default (no create/delete).
Edit is allowed only on safe fields (e.g. blocking a user).
"""

from sqladmin import ModelView

from app.models.audit import AuditLog
from app.models.early_repayment import EarlyRepayment
from app.models.loan import Loan, LoanInvitation
from app.models.notification import Notification
from app.models.overpayment import Overpayment
from app.models.payment import Payment
from app.models.user import User


def _pln(grosze: int | None) -> str:
    if grosze is None:
        return "—"
    return f"{grosze / 100:,.2f} PLN"


def _bps(bps: int | None) -> str:
    if bps is None:
        return "—"
    return f"{bps / 100:.2f}%"


# ── Users ─────────────────────────────────────────────────────────────────────

class UserAdmin(ModelView, model=User):
    name = "Użytkownik"
    name_plural = "Użytkownicy"
    icon = "fa-solid fa-users"

    # Columns shown in list view
    column_list = [
        User.id,
        User.full_name,
        User.email,
        User.phone_number,
        User.account_type,
        User.is_phone_verified,
        User.is_anonymized,
        User.created_at,
    ]
    column_searchable_list = [User.email, User.phone_number, User.full_name]
    column_sortable_list = [User.created_at, User.full_name, User.email]

    # Never expose PESEL or password hash in admin
    column_details_exclude_list = [User.pesel_encrypted, User.password_hash]
    form_excluded_columns = [User.pesel_encrypted, User.password_hash]

    # Permissions
    can_create = False
    can_delete = False
    can_edit = False

    # Labels
    column_labels = {
        "full_name": "Imię i nazwisko",
        "email": "Email",
        "phone_number": "Telefon",
        "account_type": "Typ konta",
        "is_phone_verified": "Tel. zweryfikowany",
        "is_anonymized": "Anonimizowany (GDPR)",
        "created_at": "Rejestracja",
    }


# ── Loans ─────────────────────────────────────────────────────────────────────

class LoanAdmin(ModelView, model=Loan):
    name = "Pożyczka"
    name_plural = "Pożyczki"
    icon = "fa-solid fa-handshake"

    column_list = [
        Loan.id,
        Loan.status,
        Loan.loan_amount,
        Loan.annual_interest_rate,
        Loan.duration_months,
        Loan.relationship_type,
        Loan.pcc3_required,
        Loan.created_at,
        Loan.activated_at,
    ]
    column_searchable_list = [Loan.status, Loan.relationship_type]
    column_sortable_list = [Loan.created_at, Loan.loan_amount, Loan.status]

    column_formatters = {
        "loan_amount": lambda m, a: _pln(m.loan_amount),
        "annual_interest_rate": lambda m, a: _bps(m.annual_interest_rate),
    }
    column_formatters_detail = {
        "loan_amount": lambda m, a: _pln(m.loan_amount),
        "annual_interest_rate": lambda m, a: _bps(m.annual_interest_rate),
        "monthly_installment": lambda m, a: _pln(m.monthly_installment),
        "total_repayment": lambda m, a: _pln(m.total_repayment),
        "total_interest": lambda m, a: _pln(m.total_interest),
        "fee_amount": lambda m, a: _pln(m.fee_amount),
    }

    can_create = False
    can_delete = False
    can_edit = False

    column_labels = {
        "loan_amount": "Kwota",
        "annual_interest_rate": "Oprocentowanie",
        "duration_months": "Okres (mies.)",
        "relationship_type": "Typ relacji",
        "pcc3_required": "PCC-3 wymagany",
        "created_at": "Utworzono",
        "activated_at": "Aktywowano",
    }


# ── Payments ──────────────────────────────────────────────────────────────────

class PaymentAdmin(ModelView, model=Payment):
    name = "Płatność"
    name_plural = "Płatności"
    icon = "fa-solid fa-money-bill-transfer"

    column_list = [
        Payment.loan_id,
        Payment.installment_number,
        Payment.due_date,
        Payment.amount,
        Payment.status,
        Payment.paid_reported_at,
        Payment.confirmed_at,
        Payment.overdue_at,
    ]
    column_sortable_list = [Payment.due_date, Payment.status, Payment.amount]

    column_formatters = {
        "amount": lambda m, a: _pln(m.amount),
    }
    column_formatters_detail = {
        "amount": lambda m, a: _pln(m.amount),
        "principal": lambda m, a: _pln(m.principal),
        "interest": lambda m, a: _pln(m.interest),
        "balance_after": lambda m, a: _pln(m.balance_after),
    }

    can_create = False
    can_delete = False
    can_edit = False

    column_labels = {
        "loan_id": "ID Pożyczki",
        "installment_number": "Nr raty",
        "due_date": "Termin",
        "amount": "Kwota",
        "status": "Status",
        "paid_reported_at": "Zgłoszono",
        "confirmed_at": "Potwierdzone",
        "overdue_at": "Zaległe od",
    }


# ── Overpayments ──────────────────────────────────────────────────────────────

class OverpaymentAdmin(ModelView, model=Overpayment):
    name = "Nadpłata"
    name_plural = "Nadpłaty"
    icon = "fa-solid fa-circle-plus"

    column_list = [
        Overpayment.loan_id,
        Overpayment.amount,
        Overpayment.status,
        Overpayment.note,
        Overpayment.created_at,
        Overpayment.resolved_at,
    ]
    column_sortable_list = [Overpayment.created_at, Overpayment.status]

    column_formatters = {
        "amount": lambda m, a: _pln(m.amount),
    }

    can_create = False
    can_delete = False
    can_edit = False


# ── Early Repayments ──────────────────────────────────────────────────────────

class EarlyRepaymentAdmin(ModelView, model=EarlyRepayment):
    name = "Wcześniejsza spłata"
    name_plural = "Wcześniejsze spłaty"
    icon = "fa-solid fa-forward-fast"

    column_list = [
        EarlyRepayment.loan_id,
        EarlyRepayment.remaining_balance,
        EarlyRepayment.status,
        EarlyRepayment.note,
        EarlyRepayment.created_at,
        EarlyRepayment.resolved_at,
    ]
    column_sortable_list = [EarlyRepayment.created_at, EarlyRepayment.status]

    column_formatters = {
        "remaining_balance": lambda m, a: _pln(m.remaining_balance),
    }

    can_create = False
    can_delete = False
    can_edit = False


# ── Notifications ─────────────────────────────────────────────────────────────

class NotificationAdmin(ModelView, model=Notification):
    name = "Powiadomienie"
    name_plural = "Powiadomienia"
    icon = "fa-solid fa-bell"

    column_list = [
        Notification.user_id,
        Notification.type,
        Notification.title,
        Notification.is_read,
        Notification.created_at,
    ]
    column_searchable_list = [Notification.type, Notification.title]
    column_sortable_list = [Notification.created_at, Notification.type]

    can_create = False
    can_delete = False
    can_edit = False

    column_labels = {
        "user_id": "Użytkownik",
        "type": "Typ",
        "title": "Tytuł",
        "is_read": "Przeczytane",
        "created_at": "Wysłano",
    }


# ── Audit Logs ────────────────────────────────────────────────────────────────

class AuditLogAdmin(ModelView, model=AuditLog):
    name = "Log audytu"
    name_plural = "Logi audytu"
    icon = "fa-solid fa-shield-halved"

    column_list = [
        AuditLog.created_at,
        AuditLog.action,
        AuditLog.user_id,
        AuditLog.ip_address,
        AuditLog.user_agent,
        AuditLog.extra,
    ]
    column_searchable_list = [AuditLog.action, AuditLog.ip_address]
    column_sortable_list = [AuditLog.created_at, AuditLog.action]

    can_create = False
    can_delete = False
    can_edit = False

    column_labels = {
        "created_at": "Kiedy",
        "action": "Akcja",
        "user_id": "Użytkownik",
        "ip_address": "IP",
        "user_agent": "User-Agent",
        "extra": "Szczegóły",
    }


# ── Loan Invitations ──────────────────────────────────────────────────────────

class LoanInvitationAdmin(ModelView, model=LoanInvitation):
    name = "Zaproszenie"
    name_plural = "Zaproszenia"
    icon = "fa-solid fa-envelope"

    column_list = [
        LoanInvitation.loan_id,
        LoanInvitation.channel,
        LoanInvitation.lender_contact,
        LoanInvitation.created_at,
        LoanInvitation.expires_at,
        LoanInvitation.opened_at,
    ]
    column_sortable_list = [LoanInvitation.created_at]

    can_create = False
    can_delete = False
    can_edit = False
