from fastapi import HTTPException, status


class AppError(HTTPException):
    """Base application error with structured error codes."""

    def __init__(self, status_code: int, error_code: str, message: str, details: dict | None = None):
        super().__init__(
            status_code=status_code,
            detail={"error": error_code, "message": message, "details": details or {}},
        )


# ── Auth errors ───────────────────────────────────────────────────────────────

class ConflictError(AppError):
    def __init__(self, message: str = "Zasób już istnieje"):
        super().__init__(status.HTTP_409_CONFLICT, "CONFLICT", message)


class UnauthorizedError(AppError):
    def __init__(self, message: str = "Nie jesteś zalogowany"):
        super().__init__(status.HTTP_401_UNAUTHORIZED, "UNAUTHORIZED", message)


class ForbiddenError(AppError):
    def __init__(self, message: str = "Brak dostępu do tego zasobu"):
        super().__init__(status.HTTP_403_FORBIDDEN, "FORBIDDEN", message)


class InvalidOTPError(AppError):
    def __init__(self, attempts_remaining: int | None = None):
        details = {"attempts_remaining": attempts_remaining} if attempts_remaining is not None else {}
        super().__init__(status.HTTP_400_BAD_REQUEST, "INVALID_OTP", "Nieprawidłowy lub wygasły kod OTP", details)


class InvalidSMSCodeError(AppError):
    def __init__(self, attempts_remaining: int | None = None):
        details = {"attempts_remaining": attempts_remaining} if attempts_remaining is not None else {}
        super().__init__(status.HTTP_400_BAD_REQUEST, "INVALID_SMS_CODE", f"Nieprawidłowy kod. Pozostało: {attempts_remaining} prób.", details)


class SMSCodeExpiredError(AppError):
    def __init__(self):
        super().__init__(status.HTTP_410_GONE, "SMS_CODE_EXPIRED", "Kod wygasł. Wyślij nowy kod.")


class RateLimitError(AppError):
    def __init__(self, retry_after_seconds: int = 60):
        super().__init__(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "RATE_LIMIT_EXCEEDED",
            f"Zbyt wiele prób. Spróbuj za {retry_after_seconds} sekund.",
            {"retry_after_seconds": retry_after_seconds},
        )


# ── Resource errors ───────────────────────────────────────────────────────────

class NotFoundError(AppError):
    def __init__(self, resource: str = "Zasób"):
        super().__init__(status.HTTP_404_NOT_FOUND, "NOT_FOUND", f"{resource} nie istnieje")


class InvitationNotFoundError(AppError):
    def __init__(self):
        super().__init__(status.HTTP_404_NOT_FOUND, "INVITATION_NOT_FOUND", "Zaproszenie nie istnieje lub wygasło")


class AgreementNotReadyError(AppError):
    def __init__(self, loan_status: str):
        super().__init__(
            status.HTTP_404_NOT_FOUND,
            "AGREEMENT_NOT_READY",
            f"Umowa nie została jeszcze wygenerowana. Status: {loan_status}",
        )


# ── Business logic errors ─────────────────────────────────────────────────────

class InterestRateTooHighError(AppError):
    def __init__(self, requested_rate: int, max_allowed: int, nbp_rate: int):
        super().__init__(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            "INTEREST_RATE_TOO_HIGH",
            f"Oprocentowanie {requested_rate / 100:.2f}% przekracza maksymalne dozwolone {max_allowed / 100:.2f}% (2× stopa NBP {nbp_rate / 100:.3f}%)",
            {"max_allowed_rate": max_allowed, "current_nbp_rate": nbp_rate, "requested_rate": requested_rate},
        )


class ProfileIncompleteError(AppError):
    def __init__(self, missing_fields: list[str]):
        super().__init__(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            "PROFILE_INCOMPLETE",
            "Uzupełnij profil przed podpisaniem umowy",
            {"missing_fields": missing_fields},
        )


class NotYourTurnError(AppError):
    def __init__(self, waiting_for: str):
        super().__init__(
            status.HTTP_409_CONFLICT,
            "NOT_YOUR_TURN",
            f"Pożyczkobiorca musi podpisać jako pierwszy.",
            {"waiting_for": waiting_for},
        )


class MaxRoundsReachedError(AppError):
    def __init__(self):
        super().__init__(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            "MAX_ROUNDS_REACHED",
            "Osiągnięto maksymalną liczbę rund (3). Możesz tylko zaakceptować lub odrzucić.",
        )


class ActiveLoansExistError(AppError):
    def __init__(self, count: int):
        super().__init__(
            status.HTTP_409_CONFLICT,
            "ACTIVE_LOANS_EXIST",
            "Nie możesz usunąć konta z aktywnymi umowami.",
            {"active_loans_count": count},
        )


class ValidationError(AppError):
    def __init__(self, message: str, field: str | None = None):
        details = {"field": field} if field else {}
        super().__init__(status.HTTP_422_UNPROCESSABLE_ENTITY, "VALIDATION_ERROR", message, details)
