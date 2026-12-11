import base64
import binascii
import hashlib
import hmac
import re
import time

_MESSAGE_ID = re.compile(r"^[A-Za-z0-9_-]{1,200}$")
_TIMESTAMP = re.compile(r"^[0-9]{1,12}$")


def verify_resend_signature(
    *,
    raw_body: bytes,
    message_id: str | None,
    timestamp: str | None,
    signature: str | None,
    secret: str,
    now: int | None = None,
    tolerance_seconds: int = 300,
) -> bool:
    """Verify a Resend/Svix signature over the untouched request bytes."""
    if (
        not message_id
        or not _MESSAGE_ID.fullmatch(message_id)
        or not timestamp
        or not _TIMESTAMP.fullmatch(timestamp)
        or not signature
        or len(signature) > 2048
        or not secret.startswith("whsec_")
    ):
        return False
    timestamp_value = int(timestamp)
    if abs((int(time.time()) if now is None else now) - timestamp_value) > tolerance_seconds:
        return False
    try:
        key = base64.b64decode(secret.removeprefix("whsec_"), validate=True)
        body_text = raw_body.decode("utf-8")
    except (ValueError, UnicodeDecodeError, binascii.Error):
        return False
    signed = f"{message_id}.{timestamp}.{body_text}".encode()
    expected = base64.b64encode(hmac.new(key, signed, hashlib.sha256).digest()).decode("ascii")
    for candidate in signature.split():
        version, separator, value = candidate.partition(",")
        if separator and version == "v1" and hmac.compare_digest(value, expected):
            return True
    return False
