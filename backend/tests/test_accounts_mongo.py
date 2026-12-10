import os
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from secrets import token_urlsafe
from urllib.parse import urlsplit
from uuid import uuid4

import pytest
from bson import ObjectId
from fastapi.testclient import TestClient
from pymongo.errors import WriteError

from app.core.config import Settings
from app.db.auth import VALIDATORS
from app.main import create_app
from app.security.tokens import ACCESS_COOKIE, CSRF_COOKIE, PREAUTH_COOKIE, REFRESH_COOKIE, now_utc

pytestmark = pytest.mark.mongodb
ROOT = "/api/v1"
ORIGIN = "http://127.0.0.1:5173"
PASS = "synthetic test passphrase 2026"


@pytest.fixture
def live(monkeypatch):
    if os.environ.get("TRUSTGATE_RUN_MONGODB_INTEGRATION") != "1":
        pytest.skip("Local MongoDB integration requires explicit opt-in.")
    config = Settings(
        app_env="test",
        enable_live_email=False,
        enable_gemini=False,
        auth_enabled=True,
        auth_jwt_secret=token_urlsafe(48),
        auth_digest_secret=token_urlsafe(48),
        auth_login_limit=5,
        auth_browser_origins=[ORIGIN],
        cors_allowed_origins=[ORIGIN],
    )
    assert config.mongodb_uri is not None and config.mongodb_database == "trustgate_ai_dev"
    uri = urlsplit(config.mongodb_uri.get_secret_value())
    assert uri.hostname in {"127.0.0.1", "localhost"} and uri.port == 27028
    prefix = f"_phase3_{uuid4().hex}_"
    app = create_app(config, auth_collection_prefix=prefix)
    with TestClient(app, base_url="https://testserver") as client:
        service = app.state.auth_service
        try:
            yield client, service, monkeypatch
        finally:

            async def cleanup():
                for name in VALIDATORS:
                    await service.store.database.drop_collection(f"{prefix}{name}")

            client.portal.call(cleanup)


def anonymous(client):
    token = client.get(f"{ROOT}/auth/csrf", headers={"Origin": ORIGIN})
    assert token.status_code == 200, token.text
    return {"Origin": ORIGIN, "X-CSRF-Token": token.json()["csrfToken"]}


def write(client):
    return {"Origin": ORIGIN, "X-CSRF-Token": client.cookies.get(CSRF_COOKIE)}


def register(client, email="Demo@example.com"):
    return client.post(
        f"{ROOT}/auth/register",
        headers=anonymous(client),
        json={
            "email": email,
            "password": PASS,
            "displayName": " Synthetic Owner ",
        },
    )


def login(client, email="Demo@example.com", password=PASS):
    return client.post(
        f"{ROOT}/auth/login", headers=anonymous(client), json={"email": email, "password": password}
    )


def setup_account(client, email="Demo@example.com"):
    response = register(client, email)
    assert response.status_code == 201, response.text
    response = login(client, email)
    assert response.status_code == 200, response.text
    return response


class CapturingEmail:
    configured = True

    def __init__(self):
        self.verification_tokens = []
        self.reset_tokens = []
        self.security_events = []
        self.financial_alerts = []

    async def send_verification(self, email, display_name, token, key, correlation):
        self.verification_tokens.append(token)
        return "accepted"

    async def send_welcome(self, email, display_name, key, correlation):
        return "accepted"

    async def send_password_reset(self, email, display_name, token, key, correlation):
        self.reset_tokens.append(token)
        return "accepted"

    async def send_security_notice(self, email, display_name, event, key, correlation):
        self.security_events.append(event)
        return "accepted"

    async def send_financial_alert(self, email, display_name, assessment_id, key, correlation):
        self.financial_alerts.append((email, display_name, assessment_id, key))
        return "accepted"


def test_registration_storage_validation_and_indexes(live):
    client, service, _ = live
    assert register(client, "Demo@EXAMPLE.COM").json() == {
        "status": "registered",
        "verificationEmail": "unavailable",
    }
    assert register(client, "Demo@example.com").status_code == 409
    for overrides in (
        {"email": "invalid"},
        {"password": "short"},
        {"password": "passwordpassword"},
        {"email": "owner@public.invalid"},
        {"role": "admin"},
        {"status": "active"},
    ):
        payload = {
            "email": "Other@example.com",
            "password": PASS,
            "displayName": "Other",
        } | overrides
        response = client.post(f"{ROOT}/auth/register", headers=anonymous(client), json=payload)
        assert response.status_code == 422 and PASS not in response.text

    async def verify():
        user = await service.store.users.find_one({"email_normalized": "Demo@example.com"})
        assert user["password_hash"].startswith("$argon2id$") and PASS not in repr(user)
        assert user["display_name"] == "Synthetic Owner" and not user["email_verified"]
        assert (await service.store.users.index_information())["email_unique"]["unique"]
        assert (await service.store.sessions.index_information())["session_ttl"][
            "expireAfterSeconds"
        ] == 0
        assert (await service.store.limits.index_information())["auth_rate_ttl"][
            "expireAfterSeconds"
        ] == 0
        assert "owner_audit" in await service.store.audits.index_information()
        with pytest.raises(WriteError):
            await service.store.users.insert_one({"email_normalized": "bad@example.com"})

    client.portal.call(verify)


def test_email_verification_password_recovery_and_revocation(live):
    client, service, _ = live
    service.settings.auth_login_limit = 20
    email = CapturingEmail()
    service.email = email
    assert register(client, "verified@example.com").status_code == 201
    blocked = login(client, "verified@example.com")
    assert blocked.status_code == 403
    assert blocked.json()["error"]["code"] == "email_verification_required"

    accepted = client.post(
        f"{ROOT}/auth/email/resend",
        headers=anonymous(client),
        json={"email": "verified@example.com"},
    )
    unknown = client.post(
        f"{ROOT}/auth/email/resend",
        headers=anonymous(client),
        json={"email": "unknown@example.com"},
    )
    assert accepted.json() == unknown.json() == {"status": "accepted"}
    token = email.verification_tokens[-1]
    verified = client.post(
        f"{ROOT}/auth/email/verify", headers=anonymous(client), json={"token": token}
    )
    assert verified.status_code == 200 and verified.json()["welcomeEmail"] == "accepted"
    assert (
        client.post(
            f"{ROOT}/auth/email/verify", headers=anonymous(client), json={"token": token}
        ).status_code
        == 404
    )

    assert login(client, "verified@example.com").status_code == 200
    assert (
        client.post(
            f"{ROOT}/auth/reauthenticate",
            headers=write(client),
            json={"password": PASS},
        ).status_code
        == 200
    )
    changed = "synthetic changed password phrase"
    response = client.post(
        f"{ROOT}/auth/password/change",
        headers=write(client),
        json={"newPassword": changed},
    )
    assert response.status_code == 200 and response.json()["notificationStatus"] == "accepted"
    user = client.portal.call(
        service.store.users.find_one, {"email_normalized": "verified@example.com"}
    )
    assert (
        client.portal.call(
            service.store.sessions.count_documents,
            {"owner_id": user["_id"], "revoked_at": {"$exists": False}},
        )
        == 0
    )
    assert login(client, "verified@example.com", PASS).status_code == 401
    assert login(client, "verified@example.com", changed).status_code == 200

    known = client.post(
        f"{ROOT}/auth/password/forgot",
        headers=anonymous(client),
        json={"email": "verified@example.com"},
    )
    missing = client.post(
        f"{ROOT}/auth/password/forgot",
        headers=anonymous(client),
        json={"email": "unknown@example.com"},
    )
    assert known.json() == missing.json() == {"status": "accepted"}
    reset_token = email.reset_tokens[-1]
    replacement = "synthetic recovered password phrase"
    reset = client.post(
        f"{ROOT}/auth/password/reset",
        headers=anonymous(client),
        json={"token": reset_token, "newPassword": replacement},
    )
    assert reset.status_code == 200 and reset.json()["notificationStatus"] == "accepted"
    assert (
        client.post(
            f"{ROOT}/auth/password/reset",
            headers=anonymous(client),
            json={"token": reset_token, "newPassword": replacement},
        ).status_code
        == 404
    )
    assert login(client, "verified@example.com", changed).status_code == 401
    user = client.portal.call(
        service.store.users.find_one, {"email_normalized": "verified@example.com"}
    )
    assert (
        client.portal.call(
            service.store.sessions.count_documents,
            {"owner_id": user["_id"], "revoked_at": {"$exists": False}},
        )
        == 0
    )
    assert login(client, "verified@example.com", replacement).status_code == 200


def test_ai_explanations_keep_declined_consent_local_and_are_owner_scoped(live):
    client, _service, _ = live
    setup_account(client, "owner@example.com")
    message = client.post(
        f"{ROOT}/analysis/messages",
        headers=write(client),
        json={
            "source": "sms",
            "text": (
                "Emergency: send money now and do not tell anyone. "
                "Contact me at private@example.com."
            ),
        },
    )
    assert message.status_code == 201, message.text
    incident_id = message.json()["id"]
    body = {"incidentId": incident_id, "consent": False}
    denied = client.post(f"{ROOT}/ai/explanations", headers=write(client), json=body)
    assert denied.status_code == 200
    assert denied.json()["mode"] == "local_only"

    local = client.post(
        f"{ROOT}/ai/explanations",
        headers=write(client),
        json={**body, "consent": True},
    )
    assert local.status_code == 200, local.text
    assert local.json()["mode"] == "rule_fallback"
    assert local.json()["financialAuthority"] == "none"
    assert "private@example.com" not in local.text

    assert register(client, "other@example.com").status_code == 201
    assert login(client, "other@example.com").status_code == 200
    cross_owner = client.post(
        f"{ROOT}/ai/explanations",
        headers=write(client),
        json={**body, "consent": True},
    )
    assert cross_owner.status_code == 404


def test_concurrent_registration_and_transactional_rollback(live):
    client, service, monkeypatch = live
    headers = anonymous(client) | {
        "Cookie": f"{PREAUTH_COOKIE}={client.cookies.get(PREAUTH_COOKIE)}"
    }
    payload = {"email": "race@example.com", "password": PASS, "displayName": "Race Fixture"}
    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = list(
            pool.map(
                lambda _: (
                    client.post(f"{ROOT}/auth/register", headers=headers, json=payload).status_code
                ),
                range(2),
            )
        )
    assert sorted(statuses) == [201, 409]
    from pymongo.errors import OperationFailure

    async def fail(*_args, **_kwargs):
        raise OperationFailure("synthetic audit write failure", 121)

    with monkeypatch.context() as m:
        m.setattr(service.store, "audit", fail)
        assert register(client, "rollback@example.com").status_code == 503
    assert (
        client.portal.call(
            service.store.users.count_documents, {"email_normalized": "rollback@example.com"}
        )
        == 0
    )
    assert (
        client.portal.call(
            service.store.users.count_documents, {"email_normalized": "race@example.com"}
        )
        == 1
    )


def test_login_generic_failures_rate_limits_and_audit(live):
    client, service, _ = live
    assert register(client).status_code == 201
    wrong = login(client, password="wrong")
    missing = login(client, "unknown@example.com", "wrong")
    assert wrong.status_code == missing.status_code == 401
    assert wrong.json()["error"]["message"] == missing.json()["error"]["message"]
    owner = client.portal.call(
        service.store.users.find_one, {"email_normalized": "Demo@example.com"}
    )
    client.portal.call(
        service.store.users.update_one, {"_id": owner["_id"]}, {"$set": {"status": "disabled"}}
    )
    blocked = login(client)
    assert blocked.status_code == 401 and blocked.json()["error"]["code"] == "invalid_credentials"
    for _ in range(3):
        assert login(client).status_code == 401
    limited = login(client)
    assert limited.status_code == 429 and int(limited.headers["Retry-After"]) > 0
    assert (
        client.portal.call(service.store.audits.count_documents, {"event_type": "rate_limited"})
        == 1
    )
    logged = client.portal.call(
        service.store.audits.find_one, {"correlation_id": wrong.json()["error"]["correlationId"]}
    )
    assert logged["event_type"] == "login_failed" and PASS not in repr(logged)


def test_cookies_csrf_cors_and_input_limits(live):
    client, _, _ = live
    data = {"email": "Demo@example.com", "password": PASS, "displayName": "Demo"}
    assert (
        client.post(f"{ROOT}/auth/register", json=data, headers={"Origin": ORIGIN}).status_code
        == 403
    )
    assert (
        client.post(
            f"{ROOT}/auth/login",
            json={"email": data["email"], "password": PASS},
            headers={"Origin": ORIGIN},
        ).status_code
        == 403
    )
    assert client.post(f"{ROOT}/auth/login", content=b"x" * 9000).status_code == 413
    assert (
        client.post(
            f"{ROOT}/auth/login", content="email=test", headers={"Content-Type": "text/plain"}
        ).status_code
        == 415
    )
    response = setup_account(client)
    cookies = response.headers.get_list("set-cookie")
    for name in (ACCESS_COOKIE, REFRESH_COOKIE, CSRF_COOKIE):
        cookie = next(line for line in cookies if line.startswith(f"{name}=")).lower()
        assert "path=/" in cookie and "secure" in cookie and "samesite=strict" in cookie
        assert ("httponly" in cookie) is (name != CSRF_COOKIE)
        assert "domain=" not in cookie
    assert client.cookies.get(ACCESS_COOKIE) not in response.text
    assert client.cookies.get(REFRESH_COOKIE) not in response.text
    assert client.post(f"{ROOT}/auth/logout", headers={"Origin": ORIGIN}).status_code == 403
    assert (
        client.patch(
            f"{ROOT}/users/me",
            headers=write(client) | {"X-CSRF-Token": "wrong"},
            json={"displayName": "Changed"},
        ).status_code
        == 403
    )
    assert (
        client.patch(
            f"{ROOT}/users/me",
            headers=write(client) | {"Origin": "https://denied.example"},
            json={"displayName": "Changed"},
        ).status_code
        == 403
    )
    assert (
        client.patch(
            f"{ROOT}/users/me", headers=write(client), json={"displayName": "Changed"}
        ).json()["displayName"]
        == "Changed"
    )
    header = {
        "Access-Control-Request-Method": "POST",
        "Access-Control-Request-Headers": "X-CSRF-Token",
    }
    allowed = client.options(f"{ROOT}/auth/logout", headers=header | {"Origin": ORIGIN})
    blocked = client.options(
        f"{ROOT}/auth/logout", headers=header | {"Origin": "https://denied.example"}
    )
    assert allowed.headers["Access-Control-Allow-Credentials"] == "true"
    assert allowed.headers["Access-Control-Allow-Origin"] == ORIGIN
    assert "Access-Control-Allow-Origin" not in blocked.headers


def test_refresh_rotation_replay_and_session_revocation(live):
    client, service, _ = live
    setup_account(client)
    old = client.cookies.get(REFRESH_COOKIE)
    headers = write(client)
    assert client.post(f"{ROOT}/auth/refresh", headers={"Origin": ORIGIN}).status_code == 403
    response = client.post(f"{ROOT}/auth/refresh", headers=headers)
    assert response.status_code == 200 and client.cookies.get(REFRESH_COOKIE) != old
    current = client.cookies.get(REFRESH_COOKIE)
    access = client.cookies.get(ACCESS_COOKIE)
    csrf = client.cookies.get(CSRF_COOKIE)
    old_headers = headers | {"Cookie": f"{REFRESH_COOKIE}={old}; {CSRF_COOKIE}={csrf}"}
    assert client.post(f"{ROOT}/auth/refresh", headers=old_headers).status_code == 401
    assert (
        client.get(f"{ROOT}/users/me", headers={"Cookie": f"{ACCESS_COOKIE}={access}"}).status_code
        == 401
    )
    assert (
        client.post(
            f"{ROOT}/auth/refresh",
            headers=headers | {"Cookie": f"{REFRESH_COOKIE}={current}; {CSRF_COOKIE}={csrf}"},
        ).status_code
        == 401
    )
    record = client.portal.call(service.store.sessions.find_one, {})
    assert record["generation"] == 1 and "revoked_at" in record and old not in repr(record)
    assert (
        client.portal.call(
            service.store.audits.count_documents, {"event_type": "refresh_replay_detected"}
        )
        == 1
    )


def test_concurrent_refresh_commits_one_rotation(live):
    client, service, _ = live
    setup_account(client)
    current_refresh = client.cookies.get(REFRESH_COOKIE)
    current_csrf = client.cookies.get(CSRF_COOKIE)
    headers = write(client) | {
        "Cookie": f"{REFRESH_COOKIE}={current_refresh}; {CSRF_COOKIE}={current_csrf}"
    }
    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = list(
            pool.map(
                lambda _: client.post(f"{ROOT}/auth/refresh", headers=headers).status_code, range(2)
            )
        )
    assert sorted(statuses) == [200, 401]
    assert (
        client.portal.call(service.store.audits.count_documents, {"event_type": "token_refreshed"})
        == 1
    )
    assert (
        client.portal.call(
            service.store.audits.count_documents, {"event_type": "refresh_replay_detected"}
        )
        == 1
    )


def test_expired_and_invalid_sessions_denied_without_ttl(live):
    client, service, _ = live
    assert client.get(f"{ROOT}/users/me").status_code == 401
    setup_account(client)
    csrf = client.cookies.get(CSRF_COOKIE)
    assert (
        client.post(
            f"{ROOT}/auth/refresh",
            headers=write(client) | {"Cookie": f"{REFRESH_COOKIE}=invalid; {CSRF_COOKIE}={csrf}"},
        ).status_code
        == 401
    )
    assert client.get(f"{ROOT}/users/me").status_code == 200
    client.portal.call(
        service.store.sessions.update_one,
        {},
        {"$set": {"expires_at": now_utc() - timedelta(seconds=1)}},
    )
    assert client.get(f"{ROOT}/users/me").status_code == 401
    assert client.post(f"{ROOT}/auth/refresh", headers=write(client)).status_code == 401
    assert (
        client.portal.call(
            service.store.audits.count_documents, {"event_type": "authorization_failed"}
        )
        == 1
    )


def test_owner_isolation_logout_and_reauthentication(live):
    client, service, _ = live
    response = setup_account(client, "One@example.com")
    account_one = ObjectId(response.json()["profile"]["id"])
    one_access = client.cookies.get(ACCESS_COOKIE)
    assert (
        client.delete(f"{ROOT}/users/me", headers=write(client)).json()["error"]["code"]
        == "reauthentication_required"
    )
    assert (
        client.post(
            f"{ROOT}/auth/reauthenticate", headers=write(client), json={"password": "wrong"}
        ).status_code
        == 401
    )
    assert (
        client.post(
            f"{ROOT}/auth/reauthenticate", headers=write(client), json={"password": PASS}
        ).status_code
        == 200
    )
    valid_one = client.portal.call(service.resolve_access, one_access)
    assert valid_one.owned({"owner_id": ObjectId()})["owner_id"] == account_one
    account_two = ObjectId(setup_account(client, "Two@example.com").json()["profile"]["id"])
    access = client.cookies.get(ACCESS_COOKIE)
    refresh = client.cookies.get(REFRESH_COOKIE)
    csrf = client.cookies.get(CSRF_COOKIE)
    headers = write(client)
    assert client.get(f"{ROOT}/users/me", params={"ownerId": str(account_one)}).json()["id"] == str(
        account_two
    )
    assert (
        client.patch(
            f"{ROOT}/users/me",
            headers=headers,
            json={"ownerId": str(account_one), "displayName": "Other"},
        ).status_code
        == 422
    )
    assert (
        client.patch(f"{ROOT}/users/me", headers=headers, json={"role": "admin"}).status_code == 422
    )
    sid_two = client.portal.call(service.store.sessions.find_one, {"owner_id": account_two})["_id"]
    assert not client.portal.call(service.revoke_owned, valid_one, sid_two, "f" * 32)
    assert client.delete(f"{ROOT}/users/me", headers=headers).status_code == 403
    assert client.post(f"{ROOT}/auth/logout", headers=headers).status_code == 204
    assert client.post(f"{ROOT}/auth/logout", headers={"Origin": ORIGIN}).status_code == 204
    assert (
        client.get(f"{ROOT}/users/me", headers={"Cookie": f"{ACCESS_COOKIE}={access}"}).status_code
        == 401
    )
    assert (
        client.post(
            f"{ROOT}/auth/refresh",
            headers=headers | {"Cookie": f"{REFRESH_COOKIE}={refresh}; {CSRF_COOKIE}={csrf}"},
        ).status_code
        == 401
    )
    for event in (
        "reauthentication_succeeded",
        "reauthentication_failed",
        "logout",
        "session_revoked",
    ):
        assert client.portal.call(service.store.audits.count_documents, {"event_type": event}) == 1


def test_recent_expiration_rate_limit_and_account_deletion(live):
    client, service, _ = live
    response = setup_account(client)
    owner = ObjectId(response.json()["profile"]["id"])
    headers = write(client)
    assert (
        client.post(
            f"{ROOT}/auth/reauthenticate", headers=headers, json={"password": PASS}
        ).status_code
        == 200
    )
    client.portal.call(
        service.store.sessions.update_one,
        {"owner_id": owner},
        {"$set": {"last_reauth_at": now_utc() - timedelta(minutes=6)}},
    )
    assert client.delete(f"{ROOT}/users/me", headers=headers).status_code == 403
    assert (
        client.post(
            f"{ROOT}/auth/reauthenticate", headers=headers, json={"password": PASS}
        ).status_code
        == 200
    )
    for _ in range(3):
        assert (
            client.post(
                f"{ROOT}/auth/reauthenticate", headers=headers, json={"password": "wrong"}
            ).status_code
            == 401
        )
    assert (
        client.post(
            f"{ROOT}/auth/reauthenticate", headers=headers, json={"password": PASS}
        ).status_code
        == 429
    )
    assert client.delete(f"{ROOT}/users/me", headers=headers).status_code == 202
    assert client.get(f"{ROOT}/users/me").status_code == 401
    assert client.portal.call(service.store.users.find_one, {"_id": owner})["status"] == "deleting"


def test_session_cap_disabling_and_reauthentication_are_session_bound(live):
    client, service, _ = live
    service.settings.auth_login_limit = 8
    response = setup_account(client)
    account = ObjectId(response.json()["profile"]["id"])
    first_access = client.cookies.get(ACCESS_COOKIE)
    assert (
        client.post(
            f"{ROOT}/auth/reauthenticate", headers=write(client), json={"password": PASS}
        ).status_code
        == 200
    )
    assert login(client).status_code == 200
    assert client.delete(f"{ROOT}/users/me", headers=write(client)).status_code == 403
    for _ in range(4):
        assert login(client).status_code == 200
    assert (
        client.portal.call(
            service.store.sessions.count_documents,
            {
                "owner_id": account,
                "revoked_at": {"$exists": False},
            },
        )
        == 5
    )
    assert (
        client.get(
            f"{ROOT}/users/me", headers={"Cookie": f"{ACCESS_COOKIE}={first_access}"}
        ).status_code
        == 401
    )
    client.portal.call(
        service.store.users.update_one, {"_id": account}, {"$set": {"status": "disabled"}}
    )
    assert client.get(f"{ROOT}/users/me").status_code == 401
    assert client.post(f"{ROOT}/auth/refresh", headers=write(client)).status_code == 401
