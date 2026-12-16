import os
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from secrets import token_urlsafe
from time import time
from uuid import uuid4

import pytest
from bson import ObjectId
from fastapi.testclient import TestClient
from mongo_support import assert_mongo_test_target, cleanup_mongo_test_collections
from pymongo.errors import WriteError

from app.core.config import Settings
from app.core.errors import ApiError
from app.main import create_app
from app.security.tokens import ACCESS_COOKIE, CSRF_COOKIE, PREAUTH_COOKIE, REFRESH_COOKIE, now_utc

pytestmark = pytest.mark.mongodb
ROOT = "/api/v1"
ORIGIN = "http://localhost:5173"
PASS = "synthetic test passphrase 2026"
GOOGLE_TEST_TOKEN = "synthetic-google-token-" + ("x" * 100)


@pytest.fixture
def live(monkeypatch):
    if os.environ.get("TRUSTGATE_RUN_MONGODB_INTEGRATION") != "1":
        pytest.skip("Local MongoDB integration requires explicit opt-in.")
    config = Settings(
        app_env="test",
        enable_gemini=False,
        auth_enabled=True,
        auth_jwt_secret=token_urlsafe(48),
        auth_digest_secret=token_urlsafe(48),
        auth_login_limit=5,
        auth_browser_origins=[ORIGIN],
        cors_allowed_origins=[ORIGIN],
    )
    assert_mongo_test_target(config)
    prefix = f"_phase3_{uuid4().hex}_"
    app = create_app(config, auth_collection_prefix=prefix)
    with TestClient(app, base_url="https://testserver") as client:
        service = app.state.auth_service
        try:
            yield client, service, monkeypatch
        finally:

            async def cleanup():
                await cleanup_mongo_test_collections(service.store.database, prefix)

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


class SyntheticFirebase:
    def __init__(self):
        self.email = None
        self.password = None
        self.verified = False
        self.reset_used = False
        self.verification_requests = 0
        self.reset_requests = 0
        self.reset_state = None
        self.google_email = None
        self.google_uid = "synthetic-google-firebase-uid"

    async def close(self):
        return None

    async def sign_up(self, email, password, _correlation):
        self.email = email
        self.password = password
        return {
            "claims": {
                "sub": "synthetic-firebase-uid",
                "email": email,
                "email_verified": False,
                "firebase": {
                    "sign_in_provider": "password",
                    "identities": {"email": [email]},
                },
            },
            "idToken": "synthetic-id-token",
        }

    async def sign_in(self, email, password, correlation):
        if email != self.email or password != self.password:
            raise ApiError(
                401,
                "invalid_credentials",
                "Email or password is incorrect.",
                correlation=correlation,
            )
        return {
            "claims": {
                "sub": "synthetic-firebase-uid",
                "email": self.email,
                "email_verified": self.verified,
                "firebase": {
                    "sign_in_provider": "password",
                    "identities": {"email": [self.email]},
                },
            },
            "idToken": "synthetic-id-token",
        }

    async def send_verification(self, _id_token, _correlation):
        self.verification_requests += 1

    async def resend_verification(self, email, password, correlation):
        result = await self.sign_in(email, password, correlation)
        if result["claims"]["email_verified"]:
            return False
        await self.send_verification(result["idToken"], correlation)
        return True

    async def send_password_reset(self, _email, state, _correlation):
        self.reset_requests += 1
        self.reset_state = state

    async def verify_google_identity_token(self, token, correlation, *, require_recent=False):
        if token != GOOGLE_TEST_TOKEN or not self.google_email:
            raise ApiError(
                401, "invalid_credentials", "Invalid test identity.", correlation=correlation
            )
        return {
            "sub": self.google_uid,
            "email": self.google_email,
            "email_verified": True,
            "auth_time": int(time()),
            "firebase": {
                "sign_in_provider": "google.com",
                "identities": {"google.com": [self.google_email]},
            },
        }

    @staticmethod
    def provider_ids(claims):
        firebase = claims.get("firebase", {})
        identities = firebase.get("identities", {})
        providers = set()
        if firebase.get("sign_in_provider") == "password" or "email" in identities:
            providers.add("password")
        if firebase.get("sign_in_provider") == "google.com" or "google.com" in identities:
            providers.add("google.com")
        return sorted(providers)

    async def change_password(self, _id_token, password, _correlation):
        self.password = password
        return {}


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
    assert blocked.status_code == 401
    assert blocked.json()["error"]["code"] == "invalid_credentials"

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

    assert (
        client.post(
            f"{ROOT}/auth/password/forgot",
            headers=anonymous(client),
            json={"email": "verified@example.com"},
        ).json()
        == {"status": "accepted"}
    )
    expired_token = email.reset_tokens[-1]
    expired_digest = service.tokens.digest("password_reset", expired_token)
    expired_record = client.portal.call(
        service.store.tokens.update_one,
        {"token_digest": expired_digest, "purpose": "password_reset", "status": "pending"},
        {"$set": {"expires_at": now_utc() - timedelta(seconds=1)}},
    )
    assert expired_record.modified_count == 1
    expired = client.post(
        f"{ROOT}/auth/password/reset",
        headers=anonymous(client),
        json={"token": expired_token, "newPassword": "synthetic expired password phrase"},
    )
    assert expired.status_code == 404
    assert expired.json()["error"]["code"] == "password_reset_unavailable"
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
    authorization_failures = client.portal.call(
        service.store.audits.count_documents, {"event_type": "authorization_failed"}
    )
    # The fixed-window audit may legitimately add one event if this test crosses a minute boundary.
    assert authorization_failures >= 1


def test_firebase_registration_verification_reset_replay_and_session_revocation(live):
    client, service, _ = live
    service.settings.auth_login_limit = 12
    provider = SyntheticFirebase()
    service.firebase = provider
    email = "firebase-test@example.com"
    new_password = "synthetic replacement passphrase 2026"

    created = register(client, email)
    assert created.status_code == 201
    assert created.json() == {"status": "registered", "verificationEmail": "requested"}
    assert provider.verification_requests == 1

    blocked = login(client, email)
    assert blocked.status_code == 403
    assert blocked.json()["error"]["code"] == "email_unverified"

    verification = client.post(
        f"{ROOT}/auth/email/verify",
        headers=anonymous(client),
        json={"oobCode": "synthetic-verification-code"},
    )
    assert verification.status_code == 410
    provider.verified = True

    authenticated = login(client, email)
    assert authenticated.status_code == 200
    owner_id = ObjectId(authenticated.json()["profile"]["id"])
    old_access = client.cookies.get(ACCESS_COOKIE)
    user = client.portal.call(service.store.users.find_one, {"_id": owner_id})
    assert user["firebase_uid"] == "synthetic-firebase-uid"
    assert "password_hash" not in user

    forgot = client.post(
        f"{ROOT}/auth/password/forgot",
        headers=anonymous(client),
        json={"email": email},
    )
    assert forgot.status_code == 200
    assert provider.reset_requests == 1

    # The real Firebase-hosted action page updates the provider password before
    # redirecting to this one-time local session-revocation receipt.
    provider.password = new_password
    reset = client.post(
        f"{ROOT}/auth/password/reset/complete",
        headers=anonymous(client),
        json={"state": provider.reset_state},
    )
    assert reset.status_code == 200
    assert reset.json() == {
        "status": "password_reset_completed",
        "externalNotification": "unavailable",
    }
    assert client.get(
        f"{ROOT}/users/me", headers={"Cookie": f"{ACCESS_COOKIE}={old_access}"}
    ).status_code == 401

    replay = client.post(
        f"{ROOT}/auth/password/reset/complete",
        headers=anonymous(client),
        json={"state": provider.reset_state},
    )
    assert replay.status_code == 404

    expired_reset = client.post(
        f"{ROOT}/auth/password/forgot",
        headers=anonymous(client),
        json={"email": email},
    )
    assert expired_reset.status_code == 200

    async def expire_reset_state():
        token = await service.store.tokens.find_one(
            {"purpose": "password_reset_completion", "status": "pending"}
        )
        await service.store.tokens.update_one(
            {"_id": token["_id"]},
            {"$set": {"expires_at": now_utc() - timedelta(seconds=1)}},
        )

    client.portal.call(expire_reset_state)
    expired = client.post(
        f"{ROOT}/auth/password/reset/complete",
        headers=anonymous(client),
        json={"state": provider.reset_state},
    )
    assert expired.status_code == 404

    assert login(client, email, PASS).status_code == 401
    assert login(client, email, new_password).status_code == 200

    changed_password = "synthetic changed password 2026"
    reauthenticated = client.post(
        f"{ROOT}/auth/reauthenticate",
        headers=write(client),
        json={"password": new_password},
    )
    assert reauthenticated.status_code == 200
    changed = client.post(
        f"{ROOT}/auth/password/change",
        headers=write(client),
        json={"currentPassword": new_password, "newPassword": changed_password},
    )
    assert changed.status_code == 200
    assert changed.json() == {
        "status": "password_changed",
        "notificationStatus": "unavailable",
    }
    assert login(client, email, new_password).status_code == 401
    assert login(client, email, changed_password).status_code == 200

    user = client.portal.call(service.store.users.find_one, {"_id": owner_id})
    assert user["auth_version"] == 3 and "password_hash" not in user

    async def load_sessions():
        return await service.store.sessions.find({"owner_id": owner_id}).to_list()

    sessions = client.portal.call(load_sessions)
    assert len(sessions) == 3
    assert sum("revoked_at" not in row for row in sessions) == 1
    assert sum("revoked_at" in row for row in sessions) == 2


def test_firebase_legacy_account_migration_requires_password_and_email_verification(live):
    client, service, _ = live
    email = "firebase-migration-test@example.com"
    created = register(client, email)
    assert created.status_code == 201
    provider = SyntheticFirebase()
    service.firebase = provider

    wrong_password = login(client, email, "incorrect synthetic password")
    assert wrong_password.status_code == 401
    assert provider.email is None

    migrated = login(client, email)
    assert migrated.status_code == 403
    assert migrated.json()["error"]["code"] == "email_unverified"
    assert provider.email == email
    assert provider.verification_requests == 1
    owner = client.portal.call(service.store.users.find_one, {"email_normalized": email})
    assert owner["auth_provider"] == "firebase"
    assert owner["firebase_uid"] == "synthetic-firebase-uid"
    assert owner["auth_version"] == 2
    assert "password_hash" not in owner

    verification = client.post(
        f"{ROOT}/auth/email/verify",
        headers=anonymous(client),
        json={"oobCode": "synthetic-verification-code"},
    )
    assert verification.status_code == 410
    provider.verified = True
    assert login(client, email).status_code == 200


def test_firebase_password_reset_recovers_legacy_google_link(live):
    client, service, _ = live
    email = "legacy-reset-google@example.com"
    local = setup_account(client, email)
    owner_id = local.json()["profile"]["id"]
    old_access = client.cookies.get(ACCESS_COOKIE)
    incident = client.post(
        f"{ROOT}/analysis/messages",
        headers=write(client),
        json={"source": "sms", "text": "Pause and independently verify this payment request."},
    )
    assert incident.status_code == 201, incident.text
    incident_id = incident.json()["id"]

    provider = SyntheticFirebase()
    provider.google_email = email
    service.firebase = provider

    missing = client.post(
        f"{ROOT}/auth/password/forgot",
        headers=anonymous(client),
        json={"email": "unregistered-reset@example.com"},
    )
    assert missing.status_code == 200
    assert provider.reset_requests == 0

    forgot = client.post(
        f"{ROOT}/auth/password/forgot",
        headers=anonymous(client),
        json={"email": email},
    )
    assert forgot.status_code == 200, forgot.text
    assert provider.reset_requests == 1
    completion = client.portal.call(
        service.store.tokens.find_one,
        {
            "owner_id": ObjectId(owner_id),
            "purpose": "password_reset_completion",
            "status": "pending",
        },
    )
    assert completion is not None

    completed = client.post(
        f"{ROOT}/auth/password/reset/complete",
        headers=anonymous(client),
        json={"state": provider.reset_state},
    )
    assert completed.status_code == 200, completed.text
    assert client.get(
        f"{ROOT}/users/me", headers={"Cookie": f"{ACCESS_COOKIE}={old_access}"}
    ).status_code == 401

    owner = client.portal.call(service.store.users.find_one, {"_id": ObjectId(owner_id)})
    grant = client.portal.call(
        service.store.tokens.find_one,
        {
            "owner_id": ObjectId(owner_id),
            "auth_version": owner["auth_version"],
            "purpose": "firebase_legacy_recovery",
            "status": "pending",
        },
    )
    assert grant is not None
    assert owner.get("auth_provider", "local") == "local"
    assert "password_hash" in owner

    provider.google_email = "different-google-identity@example.com"
    wrong_identity = client.post(
        f"{ROOT}/auth/google/migrate",
        headers=anonymous(client),
        json={"idToken": GOOGLE_TEST_TOKEN},
    )
    assert wrong_identity.status_code == 401
    assert client.portal.call(
        service.store.tokens.find_one, {"_id": grant["_id"], "status": "pending"}
    ) is not None

    provider.google_email = email
    linked = client.post(
        f"{ROOT}/auth/google/migrate",
        headers=anonymous(client),
        json={"idToken": GOOGLE_TEST_TOKEN},
    )
    assert linked.status_code == 200, linked.text
    assert linked.json()["profile"]["id"] == owner_id
    migrated = client.portal.call(service.store.users.find_one, {"_id": ObjectId(owner_id)})
    assert migrated["auth_provider"] == "firebase"
    assert migrated["firebase_uid"] == provider.google_uid
    assert "password_hash" not in migrated
    assert client.portal.call(
        service.store.tokens.find_one, {"_id": grant["_id"], "status": "consumed"}
    ) is not None
    history = client.get(f"{ROOT}/incidents")
    assert history.status_code == 200, history.text
    assert incident_id in {row["id"] for row in history.json()["items"]}

    replay = client.post(
        f"{ROOT}/auth/password/reset/complete",
        headers=anonymous(client),
        json={"state": provider.reset_state},
    )
    assert replay.status_code == 404


def test_firebase_google_sign_in_creates_one_uid_mapped_profile(live):
    client, service, _ = live
    provider = SyntheticFirebase()
    provider.google_email = "google-owner@example.com"
    service.firebase = provider

    first = client.post(
        f"{ROOT}/auth/google",
        headers=anonymous(client),
        json={"idToken": GOOGLE_TEST_TOKEN},
    )
    assert first.status_code == 200, first.text
    profile_id = first.json()["profile"]["id"]
    assert first.json()["profile"]["email"] == provider.google_email

    for _ in range(5):
        signed_out = client.post(f"{ROOT}/auth/logout", headers=write(client))
        assert signed_out.status_code == 204
        assert client.get(f"{ROOT}/users/me").status_code == 401
        second = client.post(
            f"{ROOT}/auth/google",
            headers=anonymous(client),
            json={"idToken": GOOGLE_TEST_TOKEN},
        )
        assert second.status_code == 200, second.text
        assert second.json()["profile"]["id"] == profile_id
    user = client.portal.call(
        service.store.users.find_one,
        {"firebase_uid": "synthetic-google-firebase-uid"},
    )
    assert user["_id"] == ObjectId(profile_id)
    assert user["firebase_providers"] == ["google.com"]
    count = client.portal.call(
        service.store.users.count_documents, {"email_normalized": provider.google_email}
    )
    assert count == 1


def test_google_link_requires_existing_password_and_revokes_legacy_session(live):
    client, service, _ = live
    local = setup_account(client, "google-migration@example.com")
    owner_id = local.json()["profile"]["id"]
    old_access = client.cookies.get(ACCESS_COOKIE)
    incident = client.post(
        f"{ROOT}/analysis/messages",
        headers=write(client),
        json={"source": "sms", "text": "Pause and independently verify this payment request."},
    )
    assert incident.status_code == 201, incident.text
    incident_id = incident.json()["id"]
    provider = SyntheticFirebase()
    provider.google_email = "google-migration@example.com"
    service.firebase = provider

    missing_password = client.post(
        f"{ROOT}/auth/google/migrate",
        headers=anonymous(client),
        json={"idToken": GOOGLE_TEST_TOKEN},
    )
    assert missing_password.status_code == 401

    wrong = client.post(
        f"{ROOT}/auth/google/migrate",
        headers=anonymous(client),
        json={"idToken": GOOGLE_TEST_TOKEN, "existingPassword": "incorrect"},
    )
    assert wrong.status_code == 401

    linked = client.post(
        f"{ROOT}/auth/google/migrate",
        headers=anonymous(client),
        json={"idToken": GOOGLE_TEST_TOKEN, "existingPassword": PASS},
    )
    assert linked.status_code == 200, linked.text
    assert linked.json()["profile"]["id"] == owner_id
    old_session = client.get(
        f"{ROOT}/users/me", headers={"Cookie": f"{ACCESS_COOKIE}={old_access}"}
    )
    assert old_session.status_code == 401
    user = client.portal.call(service.store.users.find_one, {"_id": ObjectId(owner_id)})
    assert user["firebase_uid"] == "synthetic-google-firebase-uid"
    assert user["firebase_providers"] == ["google.com"]
    assert "password_hash" not in user
    history = client.get(f"{ROOT}/incidents")
    assert history.status_code == 200, history.text
    assert incident_id in {row["id"] for row in history.json()["items"]}

    # The identity-to-profile mapping survives logout and repeated Google sessions.
    for _ in range(5):
        signed_out = client.post(f"{ROOT}/auth/logout", headers=write(client))
        assert signed_out.status_code == 204
        repeated = client.post(
            f"{ROOT}/auth/google",
            headers=anonymous(client),
            json={"idToken": GOOGLE_TEST_TOKEN},
        )
        assert repeated.status_code == 200, repeated.text
        assert repeated.json()["profile"]["id"] == owner_id
        assert client.get(f"{ROOT}/incidents").json()["items"][0]["id"] == incident_id
    count = client.portal.call(
        service.store.users.count_documents, {"email_normalized": provider.google_email}
    )
    assert count == 1


def test_google_identity_conflict_does_not_merge_or_mutate_existing_profile(live):
    client, service, _ = live
    provider = SyntheticFirebase()
    provider.google_email = "google-conflict@example.com"
    service.firebase = provider
    first = client.post(
        f"{ROOT}/auth/google",
        headers=anonymous(client),
        json={"idToken": GOOGLE_TEST_TOKEN},
    )
    assert first.status_code == 200, first.text
    profile_id = first.json()["profile"]["id"]

    provider.google_uid = "different-synthetic-google-uid"
    conflict = client.post(
        f"{ROOT}/auth/google",
        headers=anonymous(client),
        json={"idToken": GOOGLE_TEST_TOKEN},
    )
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "firebase_identity_conflict"
    user = client.portal.call(service.store.users.find_one, {"_id": ObjectId(profile_id)})
    assert user["firebase_uid"] == "synthetic-google-firebase-uid"
    assert client.portal.call(
        service.store.users.count_documents,
        {"email_normalized": provider.google_email},
    ) == 1


def test_google_sensitive_reauthentication_requires_same_owner_identity(live):
    client, service, _ = live
    provider = SyntheticFirebase()
    provider.google_email = "google-reauth@example.com"
    service.firebase = provider
    login_response = client.post(
        f"{ROOT}/auth/google",
        headers=anonymous(client),
        json={"idToken": GOOGLE_TEST_TOKEN},
    )
    assert login_response.status_code == 200

    confirmed = client.post(
        f"{ROOT}/auth/reauthenticate/google",
        headers=write(client),
        json={"idToken": GOOGLE_TEST_TOKEN},
    )
    assert confirmed.status_code == 200, confirmed.text

    provider.google_email = "someone-else@example.com"
    rejected = client.post(
        f"{ROOT}/auth/reauthenticate/google",
        headers=write(client),
        json={"idToken": GOOGLE_TEST_TOKEN},
    )
    assert rejected.status_code == 401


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
