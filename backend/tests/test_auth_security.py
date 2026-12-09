import asyncio
from datetime import timedelta
from secrets import token_urlsafe

import jwt
import pytest
from argon2 import PasswordHasher
from bson import ObjectId
from pydantic import ValidationError

from app.core.config import Settings
from app.security.passwords import Passwords
from app.security.tokens import Tokens, now_utc, read_refresh, same_csrf


def settings(**overrides):
    return Settings(
        _env_file=None,
        **(
            {
                "app_env": "test",
                "auth_enabled": True,
                "auth_jwt_secret": token_urlsafe(64),
                "auth_digest_secret": token_urlsafe(64),
            }
            | overrides
        ),
    )


def test_require_valid_independent_auth_keys():
    with pytest.raises(ValidationError):
        settings(auth_jwt_secret=None)
    key = token_urlsafe(48)
    with pytest.raises(ValidationError):
        settings(auth_jwt_secret=key, auth_digest_secret=key)
    with pytest.raises(ValidationError):
        settings(auth_jwt_secret="weak")


def test_argon2id_passwords_and_rehash():
    async def verify():
        password = "synthetic passphrase with multiple words"
        hasher = Passwords()
        first, second = await hasher.hash(password), await hasher.hash(password)
        assert first.startswith("$argon2id$") and first != second
        assert await hasher.verify(first, password) == (True, False)
        assert await hasher.verify(first, "incorrect") == (False, False)
        assert await hasher.verify("incorrect format", password) == (False, False)
        older = PasswordHasher(time_cost=1, memory_cost=8192, parallelism=1).hash(password)
        assert await hasher.verify(older, password) == (True, True)

    asyncio.run(verify())


def test_jwt_with_required_claims():
    signer = Tokens(settings())
    owner, sid, now = ObjectId(), ObjectId(), now_utc()
    encoded, _ = signer.access(
        {"_id": owner, "auth_version": 1}, {"_id": sid, "expires_at": now + timedelta(hours=1)}, now
    )
    claims = signer.decode_access(encoded)
    assert claims["sub"] == str(owner) and claims["sid"] == str(sid)
    assert claims["exp"] - claims["iat"] == 600
    assert not {"email", "password", "name"}.intersection(claims)


@pytest.mark.parametrize(
    "invalid",
    [
        "expired",
        "changed",
        "signature",
        "algorithm",
        "issuer",
        "audience",
        "missing",
        "purpose",
        "type",
    ],
)
def test_access_token_rejects_invalid_variants(invalid):
    signer = Tokens(settings())
    now = now_utc()
    if invalid == "expired":
        now -= timedelta(hours=1)
    good, _ = signer.access(
        {"_id": ObjectId(), "auth_version": 1},
        {"_id": ObjectId(), "expires_at": now + timedelta(hours=1)},
        now,
    )
    if invalid == "changed":
        first, middle, last = good.split(".")
        bad = f"{first}.{middle}.{('A' if last[0] != 'A' else 'B') + last[1:]}"
    elif invalid == "expired":
        bad = good
    else:
        claims = jwt.decode(good, options={"verify_signature": False})
        if invalid == "missing":
            del claims["sid"]
        elif invalid in {"issuer", "audience", "purpose"}:
            claims[{"issuer": "iss", "audience": "aud", "purpose": "purpose"}[invalid]] = "other"
        bad = jwt.encode(
            claims,
            token_urlsafe(64) if invalid == "signature" else signer.signing_key,
            algorithm="HS384" if invalid == "algorithm" else "HS256",
            headers={"typ": "JWT" if invalid == "type" else "at+jwt"},
        )
    assert signer.decode_access(bad) is None


def test_opaque_token_parser_and_csrf_validation():
    signer = Tokens(settings())
    value = signer.preauth()
    assert signer.valid_preauth(value) and same_csrf(value, value)
    assert not signer.valid_preauth(value + "x") and not same_csrf(value, value + "x")
    assert not same_csrf("á", "á")
    identifier = ObjectId()
    opaque = token_urlsafe(32)
    assert read_refresh(f"{identifier}.{opaque}") == (identifier, opaque)
    assert read_refresh(f"invalid.{opaque}") is None
