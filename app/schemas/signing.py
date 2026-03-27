from pydantic import BaseModel

from app.schemas.enums import LoanStatus, Role


class ConfirmSigningRequest(BaseModel):
    code: str


class RequestSigningCodeResponse(BaseModel):
    message: str
    expires_in_seconds: int
    role: Role


class ConfirmSigningResponse(BaseModel):
    loan_id: str
    signed_by: Role
    status: LoanStatus
    signed_by_borrower_at: str | None
    signed_by_lender_at: str | None
    activated_at: str | None
    message: str
