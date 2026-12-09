import hmac
import re
from datetime import UTC, datetime, timedelta
from secrets import token_urlsafe
from uuid import uuid4

import jwt
from bson import ObjectId

from app.core.config import Settings

ACCESS_COOKIE = "__Host-tg-access"
REFRESH_COOKIE = "__Host-tg-refresh"
CSRF_COOKIE = "__Host-tg-csrf"
PREAUTH_COOKIE = "__Host-tg-precsrf"
MAX_ROTATIONS = 2048
PREAUTH_SECONDS = 600
OPAQUE = re.compile(r"^[A-Za-z0-9_-]{43}$")


def now_utc() -> datetime:
    return datetime.now(UTC)


class Tokens:
    def __init__(self, settings: Settings):
        if settings.auth_jwt_secret is None or settings.auth_digest_secret is None:
            raise ValueError("Missing authentication secrets.")
        self.signing_key = settings.auth_jwt_secret.get_secret_value()
        self.digest_key = settings.auth_digest_secret.get_secret_value().encode()
        self.issuer = settings.auth_issuer
        self.audience = settings.auth_audience
        self.access_seconds = settings.auth_access_seconds

    def digest(self, purpose: str, value: str) -> str:
        return hmac.digest(self.digest_key, f"{purpose}:{value}".encode(), "sha256").hex()

    def access(self, user: dict, session: dict, now: datetime) -> tuple[str, datetime]:
        expires = min(
            session["expires_at"],
            now.replace(microsecond=0) + timedelta(seconds=self.access_seconds),
        )
        claims = {
            "sub": str(user["_id"]),
            "sid": str(session["_id"]),
            "ver": user["auth_version"],
            "iat": int(now.timestamp()),
            "exp": int(expires.timestamp()),
            "jti": uuid4().hex,
            "iss": self.issuer,
            "aud": self.audience,
            "purpose": "access",
        }
        return jwt.encode(
            claims, self.signing_key, algorithm="HS256", headers={"typ": "at+jwt"}
        ), expires

    def decode_access(self, value: str | None) -> dict | None:
        if not value or len(value) > 2048:
            return None
        try:
            claims = jwt.decode_complete(
                value,
                self.signing_key,
                algorithms=["HS256"],
                issuer=self.issuer,
                audience=self.audience,
                options={
                    "strict_aud": True,
                    "require": ["sub", "sid", "ver", "iat", "exp", "jti", "iss", "aud", "purpose"],
                },
            )
        except (jwt.InvalidTokenError, ValueError, TypeError):
            return None
        payload = claims["payload"]
        if (
            claims["header"].get("typ") != "at+jwt"
            or payload["purpose"] != "access"
            or not all(
                isinstance(payload[k], str) and ObjectId.is_valid(payload[k])
                for k in ("sub", "sid")
            )
            or type(payload["ver"]) is not int
            or payload["ver"] < 1
            or not isinstance(payload["jti"], str)
            or not re.fullmatch(r"[a-f0-9]{32}", payload["jti"])
            or type(payload["iat"]) is not int
            or type(payload["exp"]) is not int
            or not 0 < payload["exp"] - payload["iat"] <= self.access_seconds
        ):
            return None
        return payload

    def preauth(self) -> str:
        content = f"{int(now_utc().timestamp())}.{token_urlsafe(32)}"
        return f"{content}.{self.digest('precsrf', content)}"

    def valid_preauth(self, value: str | None) -> bool:
        parts = value.split(".") if value and len(value) <= 128 else []
        if (
            len(parts) != 3
            or not OPAQUE.fullmatch(parts[1])
            or not re.fullmatch(r"[a-f0-9]{64}", parts[2])
        ):
            return False
        try:
            age = int(now_utc().timestamp()) - int(parts[0])
        except ValueError:
            return False
        return 0 <= age < PREAUTH_SECONDS and hmac.compare_digest(
            parts[2],
            self.digest("precsrf", ".".join(parts[:2])),
        )


def read_refresh(value: str | None) -> tuple[ObjectId, str] | None:
    if not value or len(value) != 68:
        return None
    sid, _, secret = value.partition(".")
    if not ObjectId.is_valid(sid) or not OPAQUE.fullmatch(secret):
        return None
    return ObjectId(sid), secret


def same_csrf(cookie: str | None, header: str | None) -> bool:
    return bool(
        cookie
        and header
        and len(cookie) <= 128
        and len(header) <= 128
        and cookie.isascii()
        and header.isascii()
        and hmac.compare_digest(cookie, header)
    )
