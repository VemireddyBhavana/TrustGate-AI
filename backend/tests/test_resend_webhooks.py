import base64
import hashlib
import hmac

from app.security.resend_webhooks import verify_resend_signature
from app.services.verification import USABLE_DELIVERY_STATUSES, VerificationService


def make_signature(body: bytes, *, message_id: str, timestamp: int, secret: str) -> str:
    key = base64.b64decode(secret.removeprefix("whsec_"))
    signed = f"{message_id}.{timestamp}.{body.decode('utf-8')}".encode()
    digest = base64.b64encode(hmac.new(key, signed, hashlib.sha256).digest()).decode("ascii")
    return f"v1,{digest}"


def test_resend_signature_accepts_valid_raw_body_and_current_timestamp():
    body = b'{"type":"email.delivered","data":{"email_id":"mail-1"}}'
    secret = "whsec_dGVzdC1zaWduaW5nLWtleQ=="
    timestamp = 1_800_000_000
    message_id = "msg_0123456789"
    signature = make_signature(body, message_id=message_id, timestamp=timestamp, secret=secret)

    assert verify_resend_signature(
        raw_body=body,
        message_id=message_id,
        timestamp=str(timestamp),
        signature=signature,
        secret=secret,
        now=timestamp,
    )


def test_resend_signature_rejects_modified_body_bad_signature_and_stale_timestamp():
    body = b'{"type":"email.delivered","data":{"email_id":"mail-1"}}'
    secret = "whsec_dGVzdC1zaWduaW5nLWtleQ=="
    timestamp = 1_800_000_000
    message_id = "msg_0123456789"
    signature = make_signature(body, message_id=message_id, timestamp=timestamp, secret=secret)
    args = {
        "message_id": message_id,
        "timestamp": str(timestamp),
        "signature": signature,
        "secret": secret,
        "now": timestamp,
    }

    assert not verify_resend_signature(raw_body=body + b" ", **args)
    assert not verify_resend_signature(raw_body=body, **(args | {"signature": "v1,invalid"}))
    assert not verify_resend_signature(raw_body=body, **(args | {"now": timestamp + 301}))
    assert not verify_resend_signature(raw_body=body, **(args | {"timestamp": "1.8e9"}))


def test_unknown_or_failed_provider_events_never_authorize_a_contact_response():
    assert "unknown" not in USABLE_DELIVERY_STATUSES
    assert "failed" not in USABLE_DELIVERY_STATUSES
    assert "bounced" not in USABLE_DELIVERY_STATUSES
    assert VerificationService._delivery_event_status("email.delivered") == "delivered"
    assert VerificationService._delivery_event_status("email.bounced") == "bounced"
