import asyncio
import json
import logging
from secrets import token_urlsafe
from time import time

import httpx
import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.core.errors import ApiError
from app.db.auth import (
    LEGACY_AUTH_TOKEN_VALIDATOR,
    LEGACY_USER_VALIDATOR,
    OLDER_USER_VALIDATOR,
    PRE_RECOVERY_AUTH_TOKEN_VALIDATOR,
    VALIDATORS,
)
from app.schemas.accounts import TokenInput
from app.services import firebase_auth
from app.services.firebase_auth import FirebaseAuthService


def settings(**overrides):
    return Settings(
        _env_file=None,
        **(
            {
                "app_env": "test",
                "auth_enabled": True,
                "auth_jwt_secret": token_urlsafe(48),
                "auth_digest_secret": token_urlsafe(48),
                "auth_provider": "firebase",
                "firebase_project_id": "trustgate-test",
                "firebase_web_api_key": "test-firebase-web-key",
                "firebase_web_app_id": "1:123456789:web:trustgate-test",
            }
            | overrides
        ),
    )


def test_firebase_provider_requires_project_web_key_and_app_id():
    with pytest.raises(ValidationError):
        settings(firebase_project_id=None)
    with pytest.raises(ValidationError):
        settings(firebase_web_api_key=None)
    with pytest.raises(ValidationError):
        settings(firebase_web_app_id=None)
    assert settings().auth_provider == "firebase"


def test_user_validator_migration_accepts_known_local_schemas_only():
    latest = LEGACY_USER_VALIDATOR["$jsonSchema"]
    assert "firebase_uid" not in latest["properties"]
    assert "auth_provider" not in latest["properties"]
    assert "firebase_providers" not in latest["properties"]
    assert "password_hash" in latest["required"]
    assert latest["properties"]["email_verified"]["enum"] == [False, True]
    assert latest["properties"]["security_alerts_enabled"]["bsonType"] == "bool"

    older = OLDER_USER_VALIDATOR["$jsonSchema"]
    assert older["properties"]["email_verified"]["enum"] == [False]
    assert "security_alerts_enabled" not in older["properties"]

    old_tokens = LEGACY_AUTH_TOKEN_VALIDATOR["$jsonSchema"]
    assert old_tokens["properties"]["purpose"]["enum"] == [
        "email_verification",
        "password_reset",
    ]
    previous_firebase_tokens = PRE_RECOVERY_AUTH_TOKEN_VALIDATOR["$jsonSchema"]
    assert previous_firebase_tokens["properties"]["purpose"]["enum"] == [
        "email_verification",
        "password_reset",
        "password_reset_completion",
    ]
    assert (
        "firebase_legacy_recovery"
        not in previous_firebase_tokens["properties"]["purpose"]["enum"]
    )
    current_tokens = VALIDATORS["auth_tokens"]["$jsonSchema"]["properties"]["purpose"]["enum"]
    assert "firebase_legacy_recovery" in current_tokens


def test_email_action_code_schema_accepts_exactly_one_code():
    assert TokenInput(oobCode="firebase-action-code").oobCode.get_secret_value()
    assert TokenInput(token="a" * 43).token.get_secret_value() == "a" * 43
    with pytest.raises(ValidationError):
        TokenInput()
    with pytest.raises(ValidationError):
        TokenInput(token="a" * 43, oobCode="firebase-action-code")


def test_firebase_email_actions_use_server_api_and_hide_provider_details(caplog):
    caplog.set_level(logging.INFO, logger="trustgate")
    requests = []

    def respond(request):
        requests.append(request)
        if request.url.path.endswith("accounts:sendOobCode"):
            return httpx.Response(200, json={"email": "synthetic@example.com"})
        return httpx.Response(
            400,
            json={"error": {"message": "INVALID_PASSWORD : synthetic@example.com"}},
        )

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            service = FirebaseAuthService(settings(), client)
            await service.send_password_reset("synthetic@example.com", "A" * 43, "corr")
            with pytest.raises(ApiError) as error:
                await service.sign_in("synthetic@example.com", "synthetic-password", "corr")
        return error.value

    error = asyncio.run(run())
    assert error.status == 401 and error.code == "invalid_credentials"
    assert requests[0].url.path.endswith("accounts:sendOobCode")
    assert requests[0].url.params["key"] == "test-firebase-web-key"
    assert json.loads(requests[0].content) == {
        "requestType": "PASSWORD_RESET",
        "email": "synthetic@example.com",
        "continueUrl": "http://localhost:5173/login?passwordReset=1#state=" + "A" * 43,
    }
    assert "synthetic-password" not in caplog.text
    assert "synthetic@example.com" not in caplog.text
    assert "test-firebase-web-key" not in caplog.text
    accepted = next(
        record for record in caplog.records if record.message == "firebase_email_action_accepted"
    )
    assert accepted.correlation_id == "corr"
    assert accepted.request_type == "PASSWORD_RESET"


def test_firebase_transport_failure_is_generic_and_does_not_log_credentials(caplog):
    def fail(_request):
        raise httpx.ConnectError("synthetic network detail")

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(fail)) as client:
            service = FirebaseAuthService(settings(), client)
            with pytest.raises(ApiError) as error:
                await service.sign_in(
                    "synthetic@example.com", "synthetic-password", "corr"
                )
        return error.value

    error = asyncio.run(run())
    assert error.status == 503
    assert error.code == "authentication_provider_unavailable"
    assert "synthetic network detail" not in caplog.text
    assert "synthetic-password" not in caplog.text


def test_firebase_id_tokens_are_checked_for_issuer_and_verified_email(monkeypatch):
    captured = {}

    def verify(token, request, *, audience, clock_skew_in_seconds):
        captured.update(
            token=token,
            request=request,
            audience=audience,
            clock_skew_in_seconds=clock_skew_in_seconds,
        )
        return {
            "iss": "https://securetoken.google.com/trustgate-test",
            "aud": "trustgate-test",
            "sub": "synthetic-uid",
            "email": "synthetic@example.com",
            "email_verified": True,
            "exp": int(time()) + 3600,
            "iat": int(time()),
            "auth_time": int(time()),
        }

    monkeypatch.setattr(firebase_auth, "verify_firebase_token", verify)

    async def run():
        async with httpx.AsyncClient() as client:
            service = FirebaseAuthService(settings(), client)
            return await service.verify_id_token("synthetic-id-token", "corr")

    claims = asyncio.run(run())
    assert claims["sub"] == "synthetic-uid"
    assert captured["audience"] == "trustgate-test"
    assert captured["clock_skew_in_seconds"] == 30
    assert captured["token"] == "synthetic-id-token"

    monkeypatch.setattr(
        firebase_auth,
        "verify_firebase_token",
        lambda *_args, **_kwargs: {
            "iss": "https://attacker.invalid",
            "aud": "trustgate-test",
            "sub": "synthetic-uid",
            "email": "synthetic@example.com",
            "email_verified": True,
            "exp": int(time()) + 3600,
            "iat": int(time()),
            "auth_time": int(time()),
        },
    )

    async def reject():
        async with httpx.AsyncClient() as client:
            service = FirebaseAuthService(settings(), client)
            with pytest.raises(ApiError) as error:
                await service.verify_id_token("synthetic-id-token", "corr")
        return error.value

    error = asyncio.run(reject())
    assert error.status == 401


def test_google_reauthentication_requires_a_fresh_google_provider_token():
    async def run(sign_in_provider, auth_time):
        async with httpx.AsyncClient() as client:
            service = FirebaseAuthService(settings(), client)

            async def claims(*_args, **_kwargs):
                return {
                    "email_verified": True,
                    "auth_time": auth_time,
                    "firebase": {
                        "sign_in_provider": sign_in_provider,
                        "identities": {"google.com": ["synthetic"]},
                    },
                }

            service.verify_id_token = claims
            return await service.verify_google_identity_token(
                "synthetic-id-token", "corr", require_recent=True
            )

    fresh = asyncio.run(run("google.com", int(time())))
    assert fresh["firebase"]["sign_in_provider"] == "google.com"
    linked_password_session = asyncio.run(run("password", int(time())))
    assert linked_password_session["firebase"]["sign_in_provider"] == "password"
    with pytest.raises(ApiError):
        asyncio.run(run("google.com", int(time()) - 301))
