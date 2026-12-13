import html
from asyncio import timeout
from dataclasses import dataclass
from typing import Literal
from urllib.parse import quote

import httpx
import resend
from resend.exceptions import NoContentError, ResendError

from app.core.config import Settings
from app.core.logging import logger

DeliveryStatus = Literal["accepted", "unavailable", "failed"]


@dataclass(frozen=True)
class DeliveryReceipt:
    status: DeliveryStatus
    provider_message_id: str | None = None


class ResendEmailService:
    def __init__(self, settings: Settings):
        self.settings = settings

    @property
    def configured(self) -> bool:
        return bool(
            self.settings.enable_live_email
            and self.settings.resend_api_key
            and self.settings.resend_from_address
        )

    def _link(self, path: str, token: str) -> str:
        return f"{self.settings.public_app_url}{path}#token={quote(token, safe='-_')}"

    async def send_verification(
        self, email: str, display_name: str, token: str, key: str, correlation: str
    ) -> DeliveryStatus:
        link = self._link("/verify-email", token)
        name = html.escape(display_name)
        safe_link = html.escape(link, quote=True)
        return await self._send(
            email,
            "Verify your TrustGate AI email",
            f"Hello {display_name},\n\nVerify your email: {link}\n\nThis link expires in 24 hours.",
            f"<p>Hello {name},</p><p>Verify ownership of this email address to secure "
            "your account.</p>"
            f'<p><a href="{safe_link}">Verify email</a></p><p>This link expires in 24 hours. '
            "If you did not create this account, ignore this message.</p>",
            key,
            correlation,
        )

    async def send_welcome(
        self, email: str, display_name: str, key: str, correlation: str
    ) -> DeliveryStatus:
        name = html.escape(display_name)
        return await self._send(
            email,
            "Welcome to TrustGate AI",
            f"Hello {display_name},\n\nYour email is verified. TrustGate AI helps you review "
            "suspicious requests. Payments in this project are simulated.",
            f"<p>Hello {name},</p><p>Your email is verified. TrustGate AI helps you review "
            "suspicious requests before acting. Payments in this project are simulated.</p>",
            key,
            correlation,
        )

    async def send_password_reset(
        self, email: str, display_name: str, token: str, key: str, correlation: str
    ) -> DeliveryStatus:
        link = self._link("/reset-password", token)
        name = html.escape(display_name)
        safe_link = html.escape(link, quote=True)
        return await self._send(
            email,
            "Reset your TrustGate AI password",
            f"Hello {display_name},\n\nReset your password: {link}\n\n"
            "This link expires in 30 minutes. "
            "If you did not request a reset, ignore this message.",
            f"<p>Hello {name},</p><p>A password reset was requested for your account.</p>"
            f'<p><a href="{safe_link}">Reset password</a></p><p>This link expires in 30 minutes. '
            "If you did not request a reset, ignore this message.</p>",
            key,
            correlation,
        )

    async def send_security_notice(
        self, email: str, display_name: str, event: str, key: str, correlation: str
    ) -> DeliveryStatus:
        name = html.escape(display_name)
        if event == "password_reset":
            subject = "Your TrustGate AI password was reset"
            action = "A password reset was completed."
        else:
            subject = "Your TrustGate AI password was changed"
            action = "Your account password was changed."
        return await self._send(
            email,
            subject,
            f"Hello {display_name},\n\n{action} If this was not you, secure your email account "
            "and contact the TrustGate AI project maintainer.",
            f"<p>Hello {name},</p><p>{html.escape(action)} If this was not you, secure your email "
            "account and contact the TrustGate AI project maintainer.</p>",
            key,
            correlation,
        )

    async def send_financial_alert(
        self,
        email: str,
        display_name: str,
        assessment_id: str,
        key: str,
        correlation: str,
    ) -> DeliveryStatus:
        link = (
            f"{self.settings.public_app_url}/financial/assessments/"
            f"{quote(assessment_id, safe='')}"
        )
        name = html.escape(display_name)
        safe_link = html.escape(link, quote=True)
        return await self._send(
            email,
            "A TrustGate AI security review is available",
            f"Hello {display_name},\n\n"
            "A saved financial security assessment has findings to review. "
            f"No real transfer was made. Review it in your account: {link}",
            f"<p>Hello {name},</p><p>A saved financial security assessment has findings to review. "
            "No real transfer was made.</p>"
            f'<p><a href="{safe_link}">Review assessment</a></p>',
            key,
            correlation,
        )

    async def send_contact_invitation(
        self,
        recipient: str,
        display_name: str,
        link: str,
        expires_at: str,
        key: str,
        correlation: str,
    ) -> DeliveryReceipt:
        name = html.escape(display_name)
        safe_link = html.escape(link, quote=True)
        return await self._send_receipt(
            recipient,
            "TrustGate AI contact consent invitation",
            f"Hello {display_name},\n\n"
            "You were invited to explicitly consent to act as a trusted contact. "
            "This demo checks one simulated request and never authorizes a real transfer. "
            f"Review the invitation: {link}\n\nIt expires at {expires_at}.",
            f"<p>Hello {name},</p><p>You were invited to explicitly consent to act as a trusted "
            "contact. This demo checks one simulated request and never authorizes a real "
            "transfer.</p>"
            f'<p><a href="{safe_link}">Review invitation</a></p>'
            f"<p>The invitation expires at {html.escape(expires_at)}. If you did not expect this, "
            "ignore it; no contact status changes unless you consent.</p>",
            key,
            correlation,
        )

    async def send_contact_request(
        self,
        recipient: str,
        display_name: str,
        link: str,
        expires_at: str,
        key: str,
        correlation: str,
    ) -> DeliveryReceipt:
        name = html.escape(display_name)
        safe_link = html.escape(link, quote=True)
        return await self._send_receipt(
            recipient,
            "TrustGate AI simulated request review",
            f"Hello {display_name},\n\nA request is waiting for your independent review. "
            "It relates only to a simulated payment; no real transfer will be made. "
            f"Review the request: {link}\n\nIt expires at {expires_at}.",
            f"<p>Hello {name},</p><p>A request is waiting for your independent review. It relates "
            "only to a simulated payment; no real transfer will be made.</p>"
            f'<p><a href="{safe_link}">Review request</a></p>'
            f"<p>This link expires at {html.escape(expires_at)}. "
            "Confirming or denying only records "
            "your advisory response.</p>",
            key,
            correlation,
        )

    async def send_contact_notice(
        self,
        recipient: str,
        display_name: str,
        event: Literal[
            "consent_accepted",
            "consent_declined",
            "request_confirmed",
            "request_denied",
            "contact_revoked",
            "request_cancelled",
            "contact_changed",
        ],
        key: str,
        correlation: str,
    ) -> DeliveryReceipt:
        actions = {
            "consent_accepted": (
                "Your consent was recorded. The 24-hour cooling period has started."
            ),
            "consent_declined": "You declined the invitation. No contact status was activated.",
            "request_confirmed": (
                "Your advisory response was recorded. The owner must still review the simulation."
            ),
            "request_denied": (
                "Your denial was recorded. The simulated request remains restricted."
            ),
            "contact_revoked": (
                "Your trusted-contact enrollment was revoked; pending links are invalid."
            ),
            "request_cancelled": "The simulated request was cancelled; its review link is invalid.",
            "contact_changed": (
                "The trusted-contact enrollment was changed; pending links are invalid."
            ),
        }
        name = html.escape(display_name)
        action = actions[event]
        return await self._send_receipt(
            recipient,
            "TrustGate AI contact update",
            f"Hello {display_name},\n\n{action} No real payment was made.",
            f"<p>Hello {name},</p><p>{html.escape(action)} No real payment was made.</p>",
            key,
            correlation,
        )

    async def send_account_notice(
        self,
        recipient: str,
        contact_name: str,
        event: Literal[
            "consent_accepted",
            "consent_declined",
            "request_confirmed",
            "request_denied",
            "contact_revoked",
            "request_cancelled",
            "contact_changed",
        ],
        key: str,
        correlation: str,
    ) -> DeliveryReceipt:
        name = html.escape(contact_name)
        actions = {
            "consent_accepted": (
                f"{name} accepted the invitation. The 24-hour cooling period has started."
            ),
            "consent_declined": f"{name} declined the invitation. The contact was not activated.",
            "request_confirmed": (
                f"{name} confirmed a simulated request. "
                "It remains paused until your separate review."
            ),
            "request_denied": f"{name} denied a simulated request. It remains restricted.",
            "contact_revoked": f"The trusted-contact enrollment for {name} was revoked.",
            "request_cancelled": (
                f"The simulated request reviewed by {name} was cancelled; its link is invalid."
            ),
            "contact_changed": (
                f"The trusted-contact enrollment for {name} changed; "
                "pending links were invalidated."
            ),
        }
        action = actions[event]
        return await self._send_receipt(
            recipient,
            "TrustGate AI security update",
            f"{action} No real payment was made.",
            f"<p>{action}</p><p>No real payment was made.</p>",
            key,
            correlation,
        )

    async def _send_receipt(
        self,
        recipient: str,
        subject: str,
        text: str,
        body: str,
        key: str,
        correlation: str,
    ) -> DeliveryReceipt:
        if not self.configured:
            return DeliveryReceipt("unavailable")
        api_key = self.settings.resend_api_key
        sender = self.settings.resend_from_address
        if api_key is None or sender is None:
            return DeliveryReceipt("unavailable")
        resend.api_key = api_key.get_secret_value()
        try:
            async with timeout(10):
                result = await resend.Emails.send_async(
                    {
                        "from": f"{self.settings.resend_from_name} <{sender}>",
                        "to": [recipient],
                        "subject": subject,
                        "text": text,
                        "html": body,
                    },
                    {"idempotency_key": key},
                )
        except (NoContentError, ResendError, httpx.HTTPError, TimeoutError):
            logger.warning("email_provider_request_failed", extra={"correlation_id": correlation})
            return DeliveryReceipt("failed")
        email_id = result.get("id") if isinstance(result, dict) else getattr(result, "id", None)
        if not email_id:
            logger.warning("email_provider_response_invalid", extra={"correlation_id": correlation})
            return DeliveryReceipt("failed")
        logger.info("email_provider_accepted", extra={"correlation_id": correlation})
        return DeliveryReceipt("accepted", str(email_id))

    async def _send(
        self,
        recipient: str,
        subject: str,
        text: str,
        body: str,
        key: str,
        correlation: str,
    ) -> DeliveryStatus:
        if not self.configured:
            logger.info("email_provider_unavailable", extra={"correlation_id": correlation})
        return (
            await self._send_receipt(recipient, subject, text, body, key, correlation)
        ).status
