# FamilyBond — API Contracts v1.0

> **Dla Mobile Developera (Flutter)**
> Base URL: `https://api.familybond.pl/v1`
> Autentykacja: `Authorization: Bearer <access_token>` (JWT)
> Content-Type: `application/json`
> Daty: ISO 8601 (`2025-03-15T10:30:00Z`)
> Kwoty: zawsze w groszach (integer) — `10000` = 100.00 PLN

---

## Spis treści

1. [Modele wspólne](#1-modele-wspólne)
2. [Autentykacja](#2-autentykacja)
3. [Użytkownicy](#3-użytkownicy)
4. [Kalkulator](#4-kalkulator)
5. [Umowy pożyczki](#5-umowy-pożyczki)
6. [Zaproszenia](#6-zaproszenia)
7. [Negocjacje](#7-negocjacje)
8. [Podpisywanie](#8-podpisywanie)
9. [Płatności i harmonogram](#9-płatności-i-harmonogram)
10. [Generowanie PDF](#10-generowanie-pdf)
11. [Notyfikacje / FCM Token](#11-notyfikacje--fcm-token)
12. [Płatności Stripe](#12-płatności-stripe)
13. [Dashboardy](#13-dashboardy)
14. [GDPR](#14-gdpr)
15. [Kody błędów](#15-kody-błędów)

---

## 1. Modele wspólne

### Enum: `LoanStatus`
```
incomplete | awaiting_lender | in_negotiation | ready_to_sign | active | completed | expired | cancelled
```

### Enum: `RelationshipType`
```
parent_child | sibling | friend | other
```

### Enum: `PaymentStatus`
```
pending | confirmed | overdue | disputed
```

### Enum: `AccountType`
```
full | lightweight
```

### Obiekt: `ErrorResponse`
```json
{
  "error": "VALIDATION_ERROR",
  "message": "Oprocentowanie przekracza maksymalne dozwolone (14.25%)",
  "details": {
    "field": "interest_rate",
    "max_allowed": 1425
  }
}
```

---

## 2. Autentykacja

### `POST /auth/request-otp`
Wysyła SMS z 6-cyfrowym kodem OTP na podany numer. Nie wymaga autoryzacji.

**Request:**
```json
{
  "phone_number": "+48501234567"
}
```

**Response 200:**
```json
{
  "message": "Kod OTP został wysłany",
  "expires_in_seconds": 300
}
```

**Response 429:**
```json
{
  "error": "RATE_LIMIT_EXCEEDED",
  "message": "Zbyt wiele prób. Spróbuj za 60 sekund.",
  "retry_after_seconds": 60
}
```

---

### `POST /auth/verify-otp`
Weryfikuje kod OTP i zwraca tokeny JWT. Tworzy konto jeśli nie istnieje.

**Request:**
```json
{
  "phone_number": "+48501234567",
  "otp_code": "123456"
}
```

**Response 200:**
```json
{
  "access_token": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...",
  "refresh_token": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...",
  "token_type": "bearer",
  "expires_in": 900,
  "user": {
    "id": "usr_01j3k5m7p9q2r4s6t8v0w2x4y6",
    "phone_number": "+48501234567",
    "full_name": null,
    "account_type": "full",
    "is_profile_complete": false
  }
}
```

**Response 400:**
```json
{
  "error": "INVALID_OTP",
  "message": "Nieprawidłowy lub wygasły kod OTP"
}
```

---

### `POST /auth/refresh`
Odświeża access token.

**Request:**
```json
{
  "refresh_token": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9..."
}
```

**Response 200:**
```json
{
  "access_token": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...",
  "token_type": "bearer",
  "expires_in": 900
}
```

---

### `POST /auth/logout`
Unieważnia refresh token. Wymaga autoryzacji.

**Request:** _(brak body)_

**Response 204:** _(brak body)_

---

## 3. Użytkownicy

### `GET /users/me`
Zwraca profil zalogowanego użytkownika.

**Response 200:**
```json
{
  "id": "usr_01j3k5m7p9q2r4s6t8v0w2x4y6",
  "phone_number": "+48501234567",
  "full_name": "Jan Kowalski",
  "email": "jan.kowalski@gmail.com",
  "pesel": "85010112345",
  "address": {
    "street": "ul. Marszałkowska 1/5",
    "city": "Warszawa",
    "postal_code": "00-001",
    "country": "PL"
  },
  "account_type": "full",
  "is_profile_complete": true,
  "is_phone_verified": true,
  "created_at": "2025-03-01T10:00:00Z"
}
```

---

### `PATCH /users/me`
Uzupełnia/edytuje profil. Pola PESEL i adres są wymagane przed podpisaniem umowy.

**Request:**
```json
{
  "full_name": "Jan Kowalski",
  "email": "jan.kowalski@gmail.com",
  "pesel": "85010112345",
  "address": {
    "street": "ul. Marszałkowska 1/5",
    "city": "Warszawa",
    "postal_code": "00-001",
    "country": "PL"
  }
}
```

**Response 200:**
```json
{
  "id": "usr_01j3k5m7p9q2r4s6t8v0w2x4y6",
  "full_name": "Jan Kowalski",
  "email": "jan.kowalski@gmail.com",
  "pesel": "85010112345",
  "address": {
    "street": "ul. Marszałkowska 1/5",
    "city": "Warszawa",
    "postal_code": "00-001",
    "country": "PL"
  },
  "is_profile_complete": true
}
```

---

## 4. Kalkulator

> Endpointy kalkulatora są **publiczne** — nie wymagają tokenu JWT.

### `POST /calculator/calculate`
Oblicza harmonogram spłat i parametry pożyczki.

**Request:**
```json
{
  "loan_amount": 5000000,
  "annual_interest_rate": 600,
  "duration_months": 60
}
```

> `loan_amount` w groszach (5000000 = 50,000 PLN)
> `annual_interest_rate` w punktach bazowych (600 = 6.00%)

**Response 200:**
```json
{
  "loan_amount": 5000000,
  "annual_interest_rate": 600,
  "duration_months": 60,
  "monthly_installment": 96664,
  "total_repayment": 5799840,
  "total_interest": 799840,
  "lender_effective_annual_return": 612,
  "fee": {
    "amount": 15000,
    "calculation": "5000000 × 0.3% = 15000 (min: 900, max: 9900)"
  },
  "bank_comparison": {
    "bank_rate": 1000,
    "bank_monthly_installment": 106235,
    "bank_total_repayment": 6374100,
    "borrower_savings": 574260,
    "lender_extra_vs_savings_account": 299840
  },
  "amortization_table": [
    {
      "month": 1,
      "payment_date": "2025-04-15",
      "installment": 96664,
      "principal": 71664,
      "interest": 25000,
      "balance_after": 4928336
    },
    {
      "month": 2,
      "payment_date": "2025-05-15",
      "installment": 96664,
      "principal": 72022,
      "interest": 24642,
      "balance_after": 4856314
    }
  ]
}
```

**Response 422:**
```json
{
  "error": "INTEREST_RATE_TOO_HIGH",
  "message": "Oprocentowanie 25% przekracza maksymalne dozwolone 14.25% (2× stopa NBP 7.125%)",
  "max_allowed_rate": 1425,
  "current_nbp_rate": 713
}
```

---

### `GET /calculator/nbp-rate`
Aktualna stopa referencyjna NBP (cache 24h).

**Response 200:**
```json
{
  "reference_rate": 713,
  "max_loan_rate": 1425,
  "effective_date": "2025-02-01",
  "source": "api.nbp.pl",
  "cached_at": "2025-03-15T08:00:00Z"
}
```

---

### `POST /calculator/fee`
Oblicza opłatę za umowę.

**Request:**
```json
{
  "loan_amount": 5000000
}
```

**Response 200:**
```json
{
  "loan_amount": 5000000,
  "fee_amount": 15000,
  "fee_formula": "max(900, min(9900, loan_amount × 0.003))",
  "fee_breakdown": {
    "raw_calculation": 15000,
    "minimum": 900,
    "maximum": 9900,
    "applied": 15000
  }
}
```

---

## 5. Umowy pożyczki

### `POST /loans`
Tworzy szkic umowy (borrower). Wymaga autoryzacji.

**Request:**
```json
{
  "loan_amount": 5000000,
  "annual_interest_rate": 600,
  "duration_months": 60,
  "relationship_type": "parent_child",
  "first_payment_date": "2025-05-01"
}
```

**Response 201:**
```json
{
  "id": "loan_01j3k5m7p9q2r4s6t8v0w2x4y6",
  "status": "incomplete",
  "borrower": {
    "id": "usr_01j3k5m7p9q2r4s6t8v0w2x4y6",
    "full_name": "Jan Kowalski",
    "phone_number": "+48501234567"
  },
  "lender": null,
  "loan_amount": 5000000,
  "annual_interest_rate": 600,
  "duration_months": 60,
  "monthly_installment": 96664,
  "total_repayment": 5799840,
  "total_interest": 799840,
  "relationship_type": "parent_child",
  "pcc3_required": false,
  "pcc3_warning": null,
  "fee_amount": 15000,
  "first_payment_date": "2025-05-01",
  "current_round": 0,
  "created_at": "2025-03-15T10:00:00Z",
  "expires_at": "2025-04-14T10:00:00Z"
}
```

---

### `GET /loans`
Lista umów zalogowanego użytkownika (jako borrower lub lender).

**Query params:**
- `status` — filtr po statusie (opcjonalnie)
- `role` — `borrower` | `lender` (opcjonalnie)
- `page` — numer strony (domyślnie 1)
- `per_page` — wyniki na stronę (domyślnie 20, max 100)

**Response 200:**
```json
{
  "data": [
    {
      "id": "loan_01j3k5m7p9q2r4s6t8v0w2x4y6",
      "status": "active",
      "my_role": "borrower",
      "counterparty": {
        "full_name": "Anna Kowalska",
        "phone_number": "+48601234567"
      },
      "loan_amount": 5000000,
      "annual_interest_rate": 600,
      "duration_months": 60,
      "next_payment": {
        "amount": 96664,
        "due_date": "2025-04-15",
        "status": "pending"
      },
      "repayment_progress_percent": 15,
      "created_at": "2025-03-15T10:00:00Z"
    }
  ],
  "pagination": {
    "page": 1,
    "per_page": 20,
    "total": 1,
    "total_pages": 1
  }
}
```

---

### `GET /loans/{loan_id}`
Szczegóły umowy. Dostępna dla obu stron umowy.

**Response 200:**
```json
{
  "id": "loan_01j3k5m7p9q2r4s6t8v0w2x4y6",
  "status": "active",
  "my_role": "borrower",
  "borrower": {
    "id": "usr_01j3k5m7p9q2r4s6t8v0w2x4y6",
    "full_name": "Jan Kowalski",
    "phone_number": "+48501234567",
    "pesel": "85010112345",
    "address": {
      "street": "ul. Marszałkowska 1/5",
      "city": "Warszawa",
      "postal_code": "00-001"
    }
  },
  "lender": {
    "id": "usr_02k4l6n8q0r3s5t7v9w1x3y5z7",
    "full_name": "Anna Kowalska",
    "phone_number": "+48601234567",
    "pesel": "60020256789",
    "address": {
      "street": "ul. Piękna 10",
      "city": "Kraków",
      "postal_code": "31-001"
    }
  },
  "loan_amount": 5000000,
  "annual_interest_rate": 600,
  "duration_months": 60,
  "monthly_installment": 96664,
  "total_repayment": 5799840,
  "total_interest": 799840,
  "relationship_type": "parent_child",
  "pcc3_required": false,
  "pcc3_warning": null,
  "fee_amount": 15000,
  "first_payment_date": "2025-05-01",
  "current_round": 0,
  "signed_by_borrower_at": "2025-03-20T14:00:00Z",
  "signed_by_lender_at": "2025-03-20T14:05:00Z",
  "activated_at": "2025-03-20T14:06:00Z",
  "created_at": "2025-03-15T10:00:00Z",
  "expires_at": null
}
```

---

## 6. Zaproszenia

### `POST /loans/{loan_id}/invite`
Wysyła zaproszenie do pożyczkodawcy. Wymaga autoryzacji (tylko borrower).

**Request:**
```json
{
  "channel": "email",
  "lender_contact": "anna.kowalska@gmail.com"
}
```

> `channel`: `whatsapp` | `email` | `qr_code` | `in_app_search`
> `lender_contact`: email lub numer telefonu (dla `in_app_search`)
> Dla `whatsapp` i `qr_code` — `lender_contact` nie jest wymagany

**Response 200 (email/whatsapp):**
```json
{
  "invitation_id": "inv_01j3k5m7p9q2r4s6t8v0w2x4y6",
  "channel": "email",
  "status": "sent",
  "expires_at": "2025-04-14T10:00:00Z"
}
```

**Response 200 (qr_code):**
```json
{
  "invitation_id": "inv_01j3k5m7p9q2r4s6t8v0w2x4y6",
  "channel": "qr_code",
  "qr_code_url": "https://api.familybond.pl/v1/invitations/abc123/qr.png",
  "deep_link": "https://app.familybond.pl/invite/abc123",
  "expires_at": "2025-04-14T10:00:00Z"
}
```

---

### `GET /invitations/{token}`
Podgląd zaproszenia — **publiczny endpoint** (bez auth). Używany przy głębokiej linku.

**Response 200:**
```json
{
  "invitation_id": "inv_01j3k5m7p9q2r4s6t8v0w2x4y6",
  "loan_preview": {
    "loan_amount": 5000000,
    "annual_interest_rate": 600,
    "duration_months": 60,
    "monthly_installment": 96664,
    "total_interest": 799840,
    "lender_effective_annual_return": 612
  },
  "borrower_name": "Jan Kowalski",
  "pcc3_required": false,
  "expires_at": "2025-04-14T10:00:00Z",
  "is_expired": false
}
```

**Response 404:**
```json
{
  "error": "INVITATION_NOT_FOUND",
  "message": "Zaproszenie nie istnieje lub wygasło"
}
```

---

### `POST /invitations/{token}/join`
Pożyczkodawca akceptuje zaproszenie i tworzy konto (lightweight) lub loguje istniejące.

**Request:**
```json
{
  "phone_number": "+48601234567",
  "otp_code": "654321"
}
```

> Najpierw wywołaj `POST /auth/request-otp`, potem ten endpoint z kodem.

**Response 200:**
```json
{
  "access_token": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...",
  "refresh_token": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...",
  "token_type": "bearer",
  "expires_in": 900,
  "user": {
    "id": "usr_02k4l6n8q0r3s5t7v9w1x3y5z7",
    "phone_number": "+48601234567",
    "account_type": "lightweight",
    "is_profile_complete": false
  },
  "loan_id": "loan_01j3k5m7p9q2r4s6t8v0w2x4y6",
  "redirect_to": "loan_proposal"
}
```

---

## 7. Negocjacje

### `POST /loans/{loan_id}/accept`
Pożyczkodawca akceptuje warunki umowy. Status → `ready_to_sign`.

**Request:** _(brak body)_

**Response 200:**
```json
{
  "loan_id": "loan_01j3k5m7p9q2r4s6t8v0w2x4y6",
  "status": "ready_to_sign",
  "message": "Warunki zaakceptowane. Przejdź do podpisania umowy."
}
```

---

### `POST /loans/{loan_id}/decline`
Pożyczkodawca odrzuca umowę. Status → `cancelled`. Borrower jest powiadamiany.

**Request:**
```json
{
  "reason": "Zbyt wysokie raty"
}
```

**Response 200:**
```json
{
  "loan_id": "loan_01j3k5m7p9q2r4s6t8v0w2x4y6",
  "status": "cancelled",
  "message": "Umowa odrzucona. Żadna opłata nie zostanie pobrana."
}
```

---

### `POST /loans/{loan_id}/propose-changes`
Kontrpropozycja (max 3 rundy). Dostępna dla lender. Status → `in_negotiation`.

**Request:**
```json
{
  "loan_amount": 5000000,
  "annual_interest_rate": 500,
  "duration_months": 48,
  "comment": "Proponuję niższe oprocentowanie i krótszy okres"
}
```

**Response 200:**
```json
{
  "loan_id": "loan_01j3k5m7p9q2r4s6t8v0w2x4y6",
  "status": "in_negotiation",
  "current_round": 1,
  "rounds_remaining": 2,
  "proposal": {
    "loan_amount": 5000000,
    "annual_interest_rate": 500,
    "duration_months": 48,
    "monthly_installment": 115170,
    "total_interest": 528160,
    "comment": "Proponuję niższe oprocentowanie i krótszy okres",
    "proposed_by": "lender",
    "proposed_at": "2025-03-16T15:00:00Z"
  }
}
```

**Response 422:**
```json
{
  "error": "MAX_ROUNDS_REACHED",
  "message": "Osiągnięto maksymalną liczbę rund (3). Możesz tylko zaakceptować lub odrzucić."
}
```

---

### `GET /loans/{loan_id}/negotiation-history`
Historia wszystkich rund negocjacji.

**Response 200:**
```json
{
  "loan_id": "loan_01j3k5m7p9q2r4s6t8v0w2x4y6",
  "rounds": [
    {
      "round": 0,
      "proposed_by": "borrower",
      "loan_amount": 5000000,
      "annual_interest_rate": 600,
      "duration_months": 60,
      "proposed_at": "2025-03-15T10:00:00Z"
    },
    {
      "round": 1,
      "proposed_by": "lender",
      "loan_amount": 5000000,
      "annual_interest_rate": 500,
      "duration_months": 48,
      "comment": "Proponuję niższe oprocentowanie",
      "proposed_at": "2025-03-16T15:00:00Z"
    }
  ]
}
```

---

## 8. Podpisywanie

> Przepływ: Borrower podpisuje pierwszy → Lender podpisuje drugi → PDF + Stripe

### `POST /loans/{loan_id}/signing/request-code`
Wysyła SMS z 6-cyfrowym kodem podpisu na numer zalogowanego użytkownika.
Wymaga: status umowy = `ready_to_sign`, pełny profil (PESEL + adres).

**Request:** _(brak body)_

**Response 200:**
```json
{
  "message": "Kod podpisu wysłany na +48***234567",
  "expires_in_seconds": 600,
  "signing_order": "borrower_first",
  "your_turn": true
}
```

**Response 409:**
```json
{
  "error": "NOT_YOUR_TURN",
  "message": "Pożyczkobiorca musi podpisać jako pierwszy.",
  "waiting_for": "borrower"
}
```

**Response 422:**
```json
{
  "error": "PROFILE_INCOMPLETE",
  "message": "Uzupełnij profil (PESEL, adres) przed podpisaniem",
  "missing_fields": ["pesel", "address"]
}
```

---

### `POST /loans/{loan_id}/signing/submit-code`
Weryfikuje kod podpisu i zapisuje podpis.

**Request:**
```json
{
  "sms_code": "123456"
}
```

**Response 200 (borrower signed — czeka na lender):**
```json
{
  "signed": true,
  "signed_by": "borrower",
  "signed_at": "2025-03-20T14:00:00Z",
  "next_step": "awaiting_lender_signature",
  "message": "Twój podpis został zapisany. Czekamy na podpis pożyczkodawcy."
}
```

**Response 200 (obie strony podpisały — umowa aktywna):**
```json
{
  "signed": true,
  "signed_by": "lender",
  "signed_at": "2025-03-20T14:05:00Z",
  "next_step": "payment_required",
  "loan_status": "ready_to_sign",
  "message": "Obie strony podpisały! Przekierowanie do płatności.",
  "stripe_checkout_url": "https://checkout.stripe.com/pay/cs_live_..."
}
```

**Response 400:**
```json
{
  "error": "INVALID_SMS_CODE",
  "message": "Nieprawidłowy kod. Pozostało: 2 próby."
}
```

**Response 410:**
```json
{
  "error": "SMS_CODE_EXPIRED",
  "message": "Kod wygasł. Wyślij nowy kod."
}
```

---

## 9. Płatności i harmonogram

### `GET /loans/{loan_id}/schedule`
Pełny harmonogram spłat.

**Response 200:**
```json
{
  "loan_id": "loan_01j3k5m7p9q2r4s6t8v0w2x4y6",
  "installments": [
    {
      "id": "inst_01abc",
      "installment_number": 1,
      "due_date": "2025-05-01",
      "principal": 71664,
      "interest": 25000,
      "total_amount": 96664,
      "balance_after": 4928336,
      "status": "confirmed",
      "payment": {
        "marked_paid_at": "2025-04-30T18:00:00Z",
        "confirmed_at": "2025-05-01T09:00:00Z"
      }
    },
    {
      "id": "inst_02bcd",
      "installment_number": 2,
      "due_date": "2025-06-01",
      "principal": 72022,
      "interest": 24642,
      "total_amount": 96664,
      "balance_after": 4856314,
      "status": "pending",
      "payment": null
    }
  ],
  "summary": {
    "total_installments": 60,
    "paid": 1,
    "pending": 59,
    "overdue": 0
  }
}
```

---

### `POST /loans/{loan_id}/schedule/{installment_id}/mark-paid`
Pożyczkobiorca oznacza ratę jako zapłaconą.

**Request:** _(brak body)_

**Response 200:**
```json
{
  "installment_id": "inst_02bcd",
  "status": "pending_confirmation",
  "marked_paid_at": "2025-05-31T20:00:00Z",
  "message": "Oznaczono jako zapłacone. Czekamy na potwierdzenie pożyczkodawcy.",
  "lender_confirmation_deadline": "2025-06-02T20:00:00Z"
}
```

---

### `POST /loans/{loan_id}/schedule/{installment_id}/confirm-receipt`
Pożyczkodawca potwierdza otrzymanie płatności.

**Request:** _(brak body)_

**Response 200:**
```json
{
  "installment_id": "inst_02bcd",
  "status": "confirmed",
  "confirmed_at": "2025-06-01T10:00:00Z",
  "milestone": null
}
```

**Response 200 (z milestone):**
```json
{
  "installment_id": "inst_15xxx",
  "status": "confirmed",
  "confirmed_at": "2025-06-01T10:00:00Z",
  "milestone": {
    "type": "25_percent",
    "message": "Gratulacje! Spłacono 25% pożyczki 🎉",
    "repaid_amount": 1449960,
    "remaining_amount": 3550040
  }
}
```

---

### `GET /loans/{loan_id}/payments`
Historia płatności.

**Response 200:**
```json
{
  "loan_id": "loan_01j3k5m7p9q2r4s6t8v0w2x4y6",
  "payments": [
    {
      "id": "pay_01abc",
      "installment_number": 1,
      "due_date": "2025-05-01",
      "amount": 96664,
      "marked_paid_at": "2025-04-30T18:00:00Z",
      "confirmed_at": "2025-05-01T09:00:00Z",
      "status": "confirmed"
    }
  ],
  "total_paid": 96664,
  "payments_count": 1
}
```

---

## 10. Generowanie PDF

### `GET /loans/{loan_id}/agreement/download`
Pobiera URL do podpisanej umowy PDF. Dostępna dla obu stron po aktywacji.

**Response 200:**
```json
{
  "loan_id": "loan_01j3k5m7p9q2r4s6t8v0w2x4y6",
  "download_url": "https://cdn.familybond.pl/agreements/loan_01j3k5m7p9q2r4s6t8v0w2x4y6.pdf?token=abc123&expires=1741000000",
  "url_expires_at": "2025-03-15T11:00:00Z",
  "generated_at": "2025-03-20T14:06:00Z",
  "file_size_bytes": 245678
}
```

**Response 404:**
```json
{
  "error": "AGREEMENT_NOT_READY",
  "message": "Umowa nie została jeszcze wygenerowana. Status: ready_to_sign"
}
```

---

## 11. Notyfikacje / FCM Token

### `POST /users/me/device-token`
Rejestruje token FCM urządzenia dla push notyfikacji.

**Request:**
```json
{
  "fcm_token": "dIJH3...aBcD",
  "platform": "android"
}
```

> `platform`: `android` | `ios`

**Response 200:**
```json
{
  "message": "Token zarejestrowany",
  "device_id": "dev_01j3k5m7p9q2r4"
}
```

---

### `DELETE /users/me/device-token`
Usuwa token FCM (np. po wylogowaniu).

**Request:**
```json
{
  "fcm_token": "dIJH3...aBcD"
}
```

**Response 204:** _(brak body)_

---

## 12. Płatności Stripe

### `POST /payments/create-checkout-session`
Tworzy sesję Stripe Checkout do pobrania opłaty za umowę.

**Request:**
```json
{
  "loan_id": "loan_01j3k5m7p9q2r4s6t8v0w2x4y6",
  "success_url": "familybond://payment-success",
  "cancel_url": "familybond://payment-cancelled"
}
```

**Response 200:**
```json
{
  "checkout_session_id": "cs_live_a1b2c3d4e5f6g7h8",
  "checkout_url": "https://checkout.stripe.com/pay/cs_live_a1b2c3d4e5f6g7h8",
  "amount": 15000,
  "currency": "pln",
  "expires_at": "2025-03-15T11:00:00Z"
}
```

---

### `GET /payments/status/{loan_id}`
Sprawdza status płatności Stripe dla umowy.

**Response 200:**
```json
{
  "loan_id": "loan_01j3k5m7p9q2r4s6t8v0w2x4y6",
  "payment_status": "succeeded",
  "amount_paid": 15000,
  "currency": "pln",
  "paid_at": "2025-03-20T14:06:00Z",
  "stripe_payment_intent_id": "pi_3OqA2..."
}
```

---

### `POST /payments/webhook` _(tylko serwer → Stripe)_
Webhook Stripe — endpoint tylko dla Stripe, **nie wywołuj z aplikacji mobilnej**.

---

## 13. Dashboardy

### `GET /dashboard/borrower`
Dashboard pożyczkobiorcy — zbiorcze podsumowanie wszystkich pożyczek.

**Response 200:**
```json
{
  "active_loans_count": 1,
  "total_debt_remaining": 4856314,
  "next_payment": {
    "loan_id": "loan_01j3k5m7p9q2r4s6t8v0w2x4y6",
    "amount": 96664,
    "due_date": "2025-06-01",
    "days_until_due": 15,
    "status": "pending"
  },
  "loans": [
    {
      "loan_id": "loan_01j3k5m7p9q2r4s6t8v0w2x4y6",
      "lender_name": "Anna Kowalska",
      "loan_amount": 5000000,
      "balance_remaining": 4856314,
      "repayment_progress_percent": 3,
      "monthly_installment": 96664,
      "next_due_date": "2025-06-01",
      "status": "active",
      "bank_comparison": {
        "familybond_total": 5799840,
        "bank_total": 6374100,
        "total_savings": 574260
      }
    }
  ]
}
```

---

### `GET /dashboard/lender`
Dashboard pożyczkodawcy — zbiorcze podsumowanie wszystkich udzielonych pożyczek.

**Response 200:**
```json
{
  "active_loans_count": 1,
  "total_interest_earned": 49642,
  "total_capital_outstanding": 4856314,
  "next_expected_payment": {
    "loan_id": "loan_01j3k5m7p9q2r4s6t8v0w2x4y6",
    "amount": 96664,
    "due_date": "2025-06-01",
    "days_until_due": 15
  },
  "loans": [
    {
      "loan_id": "loan_01j3k5m7p9q2r4s6t8v0w2x4y6",
      "borrower_name": "Jan Kowalski",
      "loan_amount": 5000000,
      "capital_outstanding": 4856314,
      "capital_recovery_percent": 3,
      "interest_earned_to_date": 49642,
      "total_interest_projected": 799840,
      "next_payment_date": "2025-06-01",
      "status": "active",
      "savings_comparison": {
        "savings_account_return": 20000,
        "familybond_return": 49642,
        "extra_earned": 29642
      }
    }
  ]
}
```

---

### `GET /loans/{loan_id}/summary`
Szczegółowe podsumowanie konkretnej umowy dla obu stron.

**Response 200 (borrower):**
```json
{
  "loan_id": "loan_01j3k5m7p9q2r4s6t8v0w2x4y6",
  "my_role": "borrower",
  "status": "active",
  "loan_amount": 5000000,
  "balance_remaining": 4856314,
  "total_paid": 143686,
  "repayment_progress_percent": 3,
  "installments_paid": 1,
  "installments_total": 60,
  "next_payment": {
    "installment_number": 2,
    "amount": 96664,
    "due_date": "2025-06-01",
    "days_until_due": 15
  },
  "bank_comparison": {
    "familybond_total_cost": 5799840,
    "bank_total_cost": 6374100,
    "total_savings": 574260,
    "savings_to_date": 8628
  }
}
```

---

## 14. GDPR

### `GET /users/me/data-export`
Eksport wszystkich danych użytkownika (GDPR Art. 20).

**Response 200:**
```json
{
  "export_id": "exp_01j3k5m7p9q2r4s6t8v0w2x4y6",
  "status": "processing",
  "message": "Export jest przygotowywany. Otrzymasz email gdy będzie gotowy.",
  "estimated_ready_at": "2025-03-15T10:30:00Z"
}
```

---

### `DELETE /users/me`
Anonimizacja konta (nie usuwa historii finansowej — wymóg prawny 7 lat).

**Request:**
```json
{
  "confirmation": "USUŃ MOJE KONTO"
}
```

**Response 200:**
```json
{
  "message": "Konto zostało zanonimizowane. Dane finansowe przechowywane są przez 7 lat zgodnie z przepisami.",
  "anonymized_at": "2025-03-15T10:00:00Z"
}
```

**Response 409:**
```json
{
  "error": "ACTIVE_LOANS_EXIST",
  "message": "Nie możesz usunąć konta z aktywnymi umowami. Najpierw zakończ lub anuluj wszystkie pożyczki.",
  "active_loans_count": 1
}
```

---

## 15. Kody błędów

| Kod HTTP | Error Code | Opis |
|---|---|---|
| 400 | `INVALID_OTP` | Nieprawidłowy kod OTP |
| 400 | `INVALID_SMS_CODE` | Nieprawidłowy kod podpisu |
| 401 | `UNAUTHORIZED` | Brak / wygasły token JWT |
| 403 | `FORBIDDEN` | Brak dostępu do tego zasobu |
| 404 | `NOT_FOUND` | Zasób nie istnieje |
| 404 | `INVITATION_NOT_FOUND` | Zaproszenie nie istnieje lub wygasło |
| 404 | `AGREEMENT_NOT_READY` | PDF nie został jeszcze wygenerowany |
| 409 | `NOT_YOUR_TURN` | Nieodpowiednia kolejność podpisywania |
| 409 | `ACTIVE_LOANS_EXIST` | Konto ma aktywne pożyczki |
| 409 | `MAX_ROUNDS_REACHED` | Osiągnięto max liczbę rund negocjacji (3) |
| 410 | `SMS_CODE_EXPIRED` | Kod SMS wygasł |
| 422 | `INTEREST_RATE_TOO_HIGH` | Oprocentowanie > 2× stopa NBP |
| 422 | `PROFILE_INCOMPLETE` | Niekompletny profil przed podpisaniem |
| 422 | `VALIDATION_ERROR` | Błąd walidacji danych wejściowych |
| 429 | `RATE_LIMIT_EXCEEDED` | Zbyt wiele żądań |
| 500 | `INTERNAL_ERROR` | Błąd serwera |
| 503 | `SERVICE_UNAVAILABLE` | Serwis niedostępny (np. Stripe, SMSAPI) |

---

## Nagłówki żądania

```http
Authorization: Bearer eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...
Content-Type: application/json
Accept: application/json
X-App-Version: 1.0.0
X-Platform: android
```

## Paginacja (dla list)

```json
{
  "data": [...],
  "pagination": {
    "page": 1,
    "per_page": 20,
    "total": 45,
    "total_pages": 3
  }
}
```

## Webhook payload — Stripe (info dla backendu)

```json
{
  "type": "payment_intent.succeeded",
  "data": {
    "object": {
      "id": "pi_3OqA2...",
      "amount": 15000,
      "currency": "pln",
      "metadata": {
        "loan_id": "loan_01j3k5m7p9q2r4s6t8v0w2x4y6"
      }
    }
  }
}
```

---

*FamilyBond API Contracts v1.0 — Wygenerowano: 2026-03-05*
