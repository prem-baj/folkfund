"""
SMS service — sends messages via SMSAPI.pl.
Falls back to console logging in development mode.
"""

import logging

import httpx

from app.core.config import settings

logger = logging.getLogger(__name__)


class SMSService:
    BASE_URL = "https://api.smsapi.pl"

    async def send(self, phone_number: str, message: str) -> bool:
        """Send SMS. Returns True on success."""
        if settings.is_development and settings.SMSAPI_TOKEN in ("placeholder", ""):
            # Dev mode: write to file AND log to terminal
            with open("/tmp/folkfund_sms.log", "a") as f:
                f.write(f"{phone_number} | {message}\n")
                f.flush()
            logger.info("📱 SMS → %s | %s", phone_number, message)
            return True

        headers = {
            "Authorization": f"Bearer {settings.SMSAPI_TOKEN}",
            "Content-Type": "application/x-www-form-urlencoded",
        }
        data = {
            "to": phone_number,
            "message": message,
            "from": settings.SMSAPI_SENDER_NAME,
            "encoding": "utf-8",
        }

        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.post(
                f"{self.BASE_URL}/sms.do",
                headers=headers,
                data=data,
            )
            return response.status_code == 200

    async def send_otp(self, phone_number: str, code: str) -> bool:
        message = f"Folkfund: Twój kod weryfikacyjny to {code}. Ważny przez 5 minut. Nie udostępniaj go nikomu."
        return await self.send(phone_number, message)

    async def send_signing_code(self, phone_number: str, code: str) -> bool:
        message = f"Folkfund: Kod podpisu umowy to {code}. Ważny przez 10 minut. Nie udostępniaj go nikomu."
        return await self.send(phone_number, message)

    async def send_overdue_alert(self, phone_number: str, amount_pln: str, due_date: str) -> bool:
        message = f"Folkfund: Rata {amount_pln} PLN z dnia {due_date} nie została potwierdzona. Prosimy o kontakt z drugą stroną."
        return await self.send(phone_number, message)

    async def send_payment_reminder(self, phone_number: str, amount_pln: str, due_date: str, days_left: int) -> bool:
        if days_left <= 3:
            message = f"Folkfund: Pilne przypomnienie — rata {amount_pln} PLN płatna za {days_left} dni ({due_date})."
        else:
            message = f"Folkfund: Przypomnienie — rata {amount_pln} PLN płatna {due_date} (za {days_left} dni)."
        return await self.send(phone_number, message)
