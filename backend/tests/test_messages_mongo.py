import json
import os
from pathlib import Path
from secrets import token_urlsafe
from uuid import uuid4

import pytest
from bson import ObjectId
from fastapi.testclient import TestClient
from mongo_support import assert_mongo_test_target
from pymongo.errors import OperationFailure, ServerSelectionTimeoutError
from test_accounts_mongo import ROOT, setup_account, write

from app.core.config import Settings
from app.db.auth import VALIDATORS
from app.db.messages import MESSAGE_VALIDATORS
from app.main import create_app

pytestmark = pytest.mark.mongodb
CHALLENGE = json.loads(
    (Path(__file__).parent / "fixtures" / "message_challenge.json").read_text(encoding="utf-8")
)


@pytest.fixture
def message_app():
    if os.environ.get("TRUSTGATE_RUN_MONGODB_INTEGRATION") != "1":
        pytest.skip("Local MongoDB integration requires explicit opt-in.")
    config = Settings(
        app_env="test",
        enable_live_email=False,
        enable_gemini=False,
        auth_enabled=True,
        auth_jwt_secret=token_urlsafe(48),
        auth_digest_secret=token_urlsafe(48),
    )
    assert_mongo_test_target(config)
    prefix = f"_phase4_{uuid4().hex}_"
    app = create_app(config, auth_collection_prefix=prefix)
    with TestClient(app, base_url="https://testserver") as client:
        store = app.state.message_service.store
        try:
            yield client, app.state.message_service
        finally:

            async def cleanup():
                for name in (
                    *MESSAGE_VALIDATORS,
                    "video_uploads",
                    "video_jobs",
                    "video_worker_jobs",
                    *VALIDATORS,
                    "contacts",
                    "verification_requests",
                    "resend_webhook_events",
                ):
                    await store.auth.database.drop_collection(f"{prefix}{name}")

            client.portal.call(cleanup)


def submit(client, text, source="sms"):
    return client.post(
        f"{ROOT}/analysis/messages", headers=write(client), json={"source": source, "text": text}
    )


def test_live_empty_history_csrf_limits_and_invalid_input(message_app):
    client, service = message_app
    payload = {"source": "sms", "text": "Please verify your payment."}
    assert client.get(f"{ROOT}/incidents").status_code == 401
    assert client.post(f"{ROOT}/analysis/messages", json=payload).status_code == 401
    setup_account(client)
    assert client.get(f"{ROOT}/incidents").json() == {"items": [], "nextCursor": None}
    assert client.get(f"{ROOT}/incidents").headers["Cache-Control"] == "no-store"
    assert client.post(f"{ROOT}/analysis/messages", json=payload).status_code == 403
    assert (
        client.post(
            f"{ROOT}/analysis/messages",
            headers=write(client),
            json={**payload, "ownerId": str(ObjectId())},
        ).status_code
        == 422
    )
    assert submit(client, "").status_code == 422
    assert submit(client, "a" * 8001).status_code == 422
    assert submit(client, "a" * 33000).status_code == 413
    service.auth.settings.scam_scan_limit = 1
    assert submit(client, payload["text"]).status_code == 201
    denied = submit(client, payload["text"])
    assert denied.status_code == 429 and int(denied.headers["Retry-After"]) > 0
    assert client.portal.call(service.store.incidents.count_documents, {}) == 1


def test_live_challenge_uses_real_model_results_and_redacted_storage(message_app):
    client, service = message_app
    assert service.scanner.availability()["status"] == "available", (
        "Train the official artifact before live inference tests."
    )
    owner = setup_account(client).json()["profile"]["id"]
    response_ids = set()
    for case in CHALLENGE:
        response = submit(client, case["text"], case["source"])
        assert response.status_code == 201, (case["name"], response.text)
        incident = response.json()
        result = incident["latestAnalysis"]
        response_ids.add(incident["id"])
        codes = {cue["code"] for cue in result["signals"]}
        assert set(case["required"]) <= codes and not set(case.get("forbidden", [])) & codes, case[
            "name"
        ]
        assert result["language"] == case["language"]
        if case["language"] == "en":
            assert (
                result["modelEvidence"]["status"] == "available"
                and 0 <= result["modelEvidence"]["score"] <= 1
            )
        else:
            assert result["modelEvidence"]["status"] == "not_evaluated"
        row = client.portal.call(
            service.store.results.find_one, {"_id": ObjectId(incident["analysisId"])}
        )
        assert row["owner_id"] == ObjectId(owner) and row["result"]["signals"] == result["signals"]
        stored = client.portal.call(
            service.store.incidents.find_one, {"_id": ObjectId(incident["id"])}
        )
        assert stored["analysis_id"] == row["_id"]
        assert all(
            private not in str(row) + str(stored) + response.text
            for private in case.get("excluded_values", [])
        )
        assert "text" not in stored and "text" not in row
        assert client.get(f"{ROOT}/incidents/{incident['id']}/analysis").json() == result
    history = client.get(f"{ROOT}/incidents").json()
    assert {item["id"] for item in history["items"]} == response_ids
    assert client.portal.call(
        service.store.auth.audits.count_documents,
        {"event_type": "message_analyzed", "owner_id": ObjectId(owner)},
    ) == len(CHALLENGE)


def test_live_pagination_isolation_and_indexes(message_app):
    client, service = message_app
    setup_account(client, "One@example.com")
    first, second = [submit(client, text).json() for text in ("See you at lunch", "Please pay ₹50")]
    page = client.get(f"{ROOT}/incidents", params={"limit": 1}).json()
    cursor = page["nextCursor"]
    assert {
        page["items"][0]["id"],
        client.get(f"{ROOT}/incidents", params={"limit": 1, "cursor": cursor}).json()["items"][0][
            "id"
        ],
    } == {first["id"], second["id"]}
    assert client.get(f"{ROOT}/incidents", params={"cursor": cursor + "broken"}).status_code == 400
    setup_account(client, "Two@example.com")
    assert client.get(f"{ROOT}/incidents").json() == {"items": [], "nextCursor": None}
    assert client.get(f"{ROOT}/incidents", params={"cursor": cursor}).status_code == 400
    for path in (f"{first['id']}", f"{first['id']}/analysis", str(ObjectId())):
        assert client.get(f"{ROOT}/incidents/{path}").status_code == 404
    assert "owner_incidents" in client.portal.call(service.store.incidents.index_information)
    indexes = client.portal.call(service.store.results.index_information)
    assert (
        indexes["message_retention"]["expireAfterSeconds"] == 0
        and indexes["incident_result_version"]["unique"]
    )


def test_live_failed_commit_rolls_back_and_database_errors_are_safe(message_app, monkeypatch):
    client, service = message_app
    setup_account(client)

    async def broken_audit(*args, **kwargs):
        raise OperationFailure("private storage details", 121)

    with monkeypatch.context() as patches:
        patches.setattr(service.store.auth, "audit", broken_audit)
        response = submit(client, "Please share your OTP: 123456")
        assert response.status_code == 503 and "private storage details" not in response.text
    assert client.portal.call(service.store.incidents.count_documents, {}) == 0
    assert client.portal.call(service.store.results.count_documents, {}) == 0

    async def unavailable(*args, **kwargs):
        raise ServerSelectionTimeoutError("private host details")

    monkeypatch.setattr(service.store, "list_owned", unavailable)
    response = client.get(f"{ROOT}/incidents")
    assert response.status_code == 503 and "private host details" not in response.text


def test_live_missing_model_saves_only_actual_rules(message_app, monkeypatch):
    client, service = message_app
    setup_account(client)
    monkeypatch.setattr(service.scanner, "model", None)
    assert client.get(f"{ROOT}/analysis/messages/availability").json()["status"] == "unavailable"
    response = submit(client, "Please send your OTP now.")
    assert response.status_code == 201
    data = response.json()
    result = client.get(f"{ROOT}/incidents/{data['id']}/analysis").json()
    assert result["credentialDisclosure"] and result["modelEvidence"]["score"] is None
    assert result["modelEvidence"]["status"] == "unavailable" and result["coverage"] == "limited"
