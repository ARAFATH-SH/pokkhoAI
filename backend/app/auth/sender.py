import logging

import httpx
from pydantic import SecretStr


logger = logging.getLogger(__name__)


class ResendPasswordResetSender:
    def __init__(
        self,
        *,
        api_key: SecretStr,
        email_from: str,
        app_origin: str,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.api_key = api_key
        self.email_from = email_from
        self.app_origin = app_origin.rstrip("/")
        self.transport = transport

    def send_reset(self, email: str, token: str) -> None:
        reset_link = f"{self.app_origin}/lawyer/reset-password#token={token}"
        try:
            with httpx.Client(timeout=10, transport=self.transport) as client:
                response = client.post(
                    "https://api.resend.com/emails",
                    headers={
                        "Authorization": f"Bearer {self.api_key.get_secret_value()}"
                    },
                    json={
                        "from": self.email_from,
                        "to": [email],
                        "subject": "Reset your PokkhoAI password",
                        "text": (
                            "Use this link to reset your PokkhoAI password:\n\n"
                            f"{reset_link}\n\n"
                            "If you did not request this, you can ignore this email."
                        ),
                    },
                )
                response.raise_for_status()
        except httpx.HTTPError:
            logger.warning(
                "password_reset.email_failed",
                extra={"event": "password_reset.email_failed"},
            )
            return

        logger.info(
            "password_reset.email_sent",
            extra={"event": "password_reset.email_sent"},
        )
