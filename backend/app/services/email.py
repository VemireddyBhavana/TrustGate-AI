from dataclasses import dataclass
from typing import Literal

DeliveryStatus = Literal["accepted", "unavailable", "failed"]


@dataclass(frozen=True)
class DeliveryReceipt:
    status: DeliveryStatus
    provider_message_id: str | None = None


class UnavailableEmailService:
    """Explicit no-op adapter: Firebase handles account emails only."""

    @property
    def configured(self) -> bool:
        return False

    async def _status(self, *_args: object, **_kwargs: object) -> DeliveryStatus:
        return "unavailable"

    async def _receipt(self, *_args: object, **_kwargs: object) -> DeliveryReceipt:
        return DeliveryReceipt("unavailable")

    send_verification = _status
    send_welcome = _status
    send_password_reset = _status
    send_security_notice = _status
    send_financial_alert = _status
    send_contact_invitation = _receipt
    send_contact_request = _receipt
    send_account_notice = _receipt
    send_contact_notice = _receipt
