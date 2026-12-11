import os
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from secrets import token_urlsafe
from uuid import uuid4

import pytest
from bson import ObjectId
from fastapi.testclient import TestClient
from mongo_support import assert_mongo_test_target
from pymongo.errors import OperationFailure
from test_accounts_mongo import PASS, ROOT, CapturingEmail, setup_account, write
from test_messages_mongo import CHALLENGE, submit

from app.analysis.financial import canonical_digest, snapshot_digest
from app.analysis.scanner import Scanner
from app.core.config import Settings
from app.db.auth import VALIDATORS
from app.db.financial import FINANCIAL_VALIDATORS, financial_now
from app.db.messages import MESSAGE_VALIDATORS
from app.main import create_app

pytestmark = pytest.mark.mongodb
RECIPIENT = {
    "displayName": "Example Shop",
    "recipientReference": "sim-example-shop",
    "method": "simulated_transfer",
}


@pytest.fixture
def finance():
    if os.environ.get("TRUSTGATE_RUN_MONGODB_INTEGRATION") != "1":
        pytest.skip("Local MongoDB integration requires explicit opt-in.")
    config = Settings(
        app_env="test",
        enable_live_email=False,
        enable_gemini=False,
        auth_enabled=True,
        auth_jwt_secret=token_urlsafe(48),
        auth_digest_secret=token_urlsafe(48),
        finance_write_limit=60,
    )
    assert_mongo_test_target(config)
    prefix = f"_phase5_{uuid4().hex}_"
    app = create_app(config, auth_collection_prefix=prefix)
    with TestClient(app, base_url="https://testserver") as client:
        store = app.state.financial_service.store
        try:
            yield client, store
        finally:

            async def cleanup():
                for name in (
                    *FINANCIAL_VALIDATORS,
                    *MESSAGE_VALIDATORS,
                    "video_uploads",
                    "video_jobs",
                    "video_worker_jobs",
                    "video_queue_state",
                    *VALIDATORS,
                    "contacts",
                    "verification_requests",
                    "resend_webhook_events",
                ):
                    await store.auth.database.drop_collection(f"{prefix}{name}")

            client.portal.call(cleanup)


def request(client, method, path, *, payload=None, key=None):
    headers = write(client) if method != "GET" else {}
    if key is not None:
        headers["Idempotency-Key"] = key
    return client.request(method, ROOT + path, headers=headers, json=payload)


def assess(client, *, recipient=None, message=None, amount="500.50"):
    data = {"currency": "INR", "amount": amount, "purpose": "invoice"}
    data |= {"newRecipient": RECIPIENT} if recipient is None else {"beneficiaryId": recipient}
    if message:
        data |= {"sourceIncidentId": message, "confirmIncidentDetails": True}
    return request(client, "POST", "/financial/assessments", payload=data)


def scan(client, text):
    response = submit(client, text)
    assert response.status_code == 201, response.text
    return response.json()


def saved(response, status=201):
    assert response.status_code == status, response.text
    return response.json()


def findings(data):
    return {item["code"]: item for item in data["findings"]}


def record(client, assessment, key=None):
    return request(
        client,
        "POST",
        "/simulated-transactions",
        key=key or uuid4().hex,
        payload={
            "incidentId": assessment["id"],
            "assessmentId": assessment["latestAnalysis"]["id"],
        },
    )


def test_recipient_lifecycle_is_owner_scoped_and_versioned(finance):
    client, _ = finance
    assert client.get(f"{ROOT}/beneficiaries").status_code == 401
    setup_account(client)
    assert saved(request(client, "GET", "/beneficiaries"), 200) == {"items": [], "nextCursor": None}
    assert client.post(f"{ROOT}/beneficiaries", json=RECIPIENT).status_code == 403
    recipient = saved(request(client, "POST", "/beneficiaries", payload=RECIPIENT))
    assert recipient["completedCount"] == 0 and recipient["historyStatus"] == "unfamiliar"
    assert RECIPIENT["recipientReference"] not in str(recipient)
    assert (
        request(
            client,
            "POST",
            "/beneficiaries",
            payload=RECIPIENT
            | {
                "recipientReference": "SIM-EXAMPLE-SHOP",
            },
        ).status_code
        == 409
    )
    path = f"/beneficiaries/{recipient['id']}"
    assessment = saved(assess(client, recipient=recipient["id"]))
    update = {"expectedVersion": 1, "recipientReference": "sim-revised-shop"}
    modified = saved(request(client, "PATCH", path, payload=update), 200)
    assert modified["version"] == modified["destinationVersion"] == 2
    assert request(client, "PATCH", path, payload=update).status_code == 409
    assert record(client, assessment).status_code == 409
    changed = saved(assess(client, recipient=recipient["id"]))["latestAnalysis"]
    assert findings(changed)["changed_destination"]["status"] == "detected"
    archived = saved(request(client, "DELETE", f"{path}?expectedVersion=2"), 200)
    assert archived["status"] == "archived"
    assert assess(client, recipient=recipient["id"]).status_code == 404
    setup_account(client, "other@example.com")
    assert request(client, "GET", path).status_code == 404
    assert request(client, "PATCH", path, payload=update).status_code == 404
    assert request(client, "GET", f"/financial/assessments/{changed['id']}").status_code == 404
    assert saved(request(client, "GET", "/beneficiaries"), 200)["items"] == []


def test_suspicious_assessment_email_alert_requires_verified_opt_in(finance):
    client, store = finance
    setup_account(client, "alerts@example.com")
    service = client.app.state.financial_service
    email = CapturingEmail()
    service.auth.email = email
    user = client.portal.call(store.auth.users.find_one, {"email_normalized": "alerts@example.com"})
    client.portal.call(
        store.auth.users.update_one,
        {"_id": user["_id"]},
        {"$set": {"email_verified": True}},
    )

    assessment = saved(assess(client))
    assert assessment["latestAnalysis"]["provisionalStatus"] == "paused"
    assert email.financial_alerts == []

    preference = client.patch(
        f"{ROOT}/users/me",
        headers=write(client),
        json={"securityAlertsEnabled": True},
    )
    assert preference.status_code == 200
    assert preference.json()["securityAlertsEnabled"] is True
    recipient_id = assessment["latestAnalysis"]["payment"]["beneficiaryId"]
    alerted = saved(assess(client, recipient=recipient_id))
    assert alerted["latestAnalysis"]["provisionalStatus"] == "paused"
    assert len(email.financial_alerts) == 1
    assert email.financial_alerts[0][0:2] == ("alerts@example.com", "Synthetic Owner")
    assert email.financial_alerts[0][2] == alerted["latestAnalysis"]["id"]
    assert RECIPIENT["recipientReference"] not in repr(email.financial_alerts)


def test_concurrent_recipient_creation_and_safe_financial_input(finance, caplog):
    client, store = finance
    setup_account(client)
    recipients = "/beneficiaries"
    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = list(
            pool.map(
                lambda _: request(client, "POST", recipients, payload=RECIPIENT).status_code,
                range(2),
            )
        )
    assert sorted(statuses) == [201, 409]
    assert client.portal.call(store.beneficiaries.count_documents, {}) == 1
    marker = "<demo-marker>fictional-only</demo-marker>"
    for untrusted in (
        {"displayName": marker},
        {"recipientReference": {"$ne": None}},
        {"ownerId": str(ObjectId())},
        {"verified": True},
    ):
        invalid = request(client, "POST", recipients, payload=RECIPIENT | untrusted)
        assert invalid.status_code == 422
        assert marker not in invalid.text
    assert marker not in caplog.text and RECIPIENT["recipientReference"] not in caplog.text
    assert (
        request(client, "POST", recipients, payload={"displayName": "a" * 9000}).status_code == 413
    )
    service = client.app.state.financial_service
    service.settings.finance_read_limit = 1
    assert request(client, "GET", recipients).headers["Cache-Control"] == "no-store"
    limited = request(client, "GET", recipients)
    assert limited.status_code == 429 and int(limited.headers["Retry-After"]) > 0


def test_missing_analysis_and_unavailable_model_fail_safely(finance, tmp_path):
    client, store = finance
    setup_account(client)
    client.app.state.message_service.scanner = Scanner(tmp_path / "absent.json")
    incident = scan(client, "Please send your OTP to verify the payment.")
    assessment = saved(assess(client, message=incident["id"]))
    assert assessment["latestAnalysis"]["messageModel"]["status"] == "unavailable"
    assert assessment["latestAnalysis"]["messageModel"]["label"] is None
    assert record(client, assessment).json()["error"]["code"] == "credential_disclosure"
    client.portal.call(
        store.results.delete_one, {"_id": ObjectId(incident["latestAnalysis"]["id"])}
    )
    recipient = assessment["latestAnalysis"]["payment"]["beneficiaryId"]
    assert assess(client, recipient=recipient, message=incident["id"]).status_code == 404
    assert assess(client, recipient=recipient, message=str(ObjectId())).status_code == 404


def test_actual_scanner_challenge_and_credential_gate(finance):
    client, store = finance
    setup_account(client)
    recipient = saved(request(client, "POST", "/beneficiaries", payload=RECIPIENT))
    rows = {row["name"]: row["text"] for row in CHALLENGE}
    rows["substitution"] = "Please pay INR 500.50 to my new bank account. Verify the invoice."
    cases = [
        ("emergency transfer", "paused", {"emergency", "urgency", "secrecy"}, "detected"),
        ("bank claim", "paused", {"impersonation", "threat", "verification_avoidance"}, None),
        ("substitution", "paused", {"claimed_beneficiary"}, "not_detected"),
        ("ordinary payment reminder", "paused", set(), None),
        ("OTP request", "restricted", set(), None),
        ("credential safety warning", "paused", set(), None),
        ("Hindi cue", "paused", {"urgency", "secrecy"}, None),
        ("Telugu cue", "paused", {"urgency", "secrecy"}, None),
        ("mixed language", "paused", {"secrecy"}, None),
        ("additional competing amounts", "paused", {"verification_avoidance"}, None),
    ]
    for name, state, expected, mismatch in cases:
        message = scan(client, rows[name])
        assessment = saved(assess(client, recipient=recipient["id"], message=message["id"]))
        latest = assessment["latestAnalysis"]
        assert latest["provisionalStatus"] == state
        assert set(findings(latest)["message_context"]["evidence"]["codes"]) == expected or (
            name in {"emergency transfer", "Hindi cue", "Telugu cue", "mixed language"}
            and expected <= set(findings(latest)["message_context"]["evidence"]["codes"])
        )
        assert (
            latest["messageModel"]["label"] == message["latestAnalysis"]["modelEvidence"]["label"]
        )
        if name in {"emergency transfer", "bank claim"}:
            assert latest["messageModel"]["label"] == "ham"
        if mismatch:
            assert findings(latest)["amount_mismatch"]["status"] == mismatch
        if state == "restricted":
            denied = record(client, assessment)
            assert denied.status_code == 422
            assert denied.json()["error"]["code"] == "credential_disclosure"
    assert client.portal.call(store.transactions.count_documents, {}) == 0
    assert (
        client.portal.call(
            store.auth.audits.count_documents, {"event_type": "payment_request_restricted"}
        )
        >= 1
    )
    original = scan(client, "Please pay INR 500.50 for the invoice.")
    setup_account(client, "separate@example.com")
    assert assess(client, message=original["id"]).status_code == 404


def test_duplicate_replay_cancel_pagination_and_snapshot_integrity(finance):
    client, store = finance
    setup_account(client)
    first = saved(assess(client))
    rid = first["latestAnalysis"]["payment"]["beneficiaryId"]
    assert findings(first["latestAnalysis"])["message_context"]["status"] == "not_evaluated"
    key = uuid4().hex
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: record(client, first, key), range(2)))
    assert sorted(result.status_code for result in results) == [200, 201]
    first_record = results[0].json()
    assert first_record["amountMinor"] == 50050 and first_record["state"] == "paused"
    assert {result.json()["id"] for result in results} == {first_record["id"]}
    assert record(client, first).status_code == 409
    second = saved(assess(client, recipient=rid))
    assert findings(second["latestAnalysis"])["duplicate_request"]["evidence"]["matchCount"] == 1
    assert record(client, second, key).json()["error"]["code"] == "idempotency_conflict"
    second_record = saved(record(client, second))
    saved(record(client, saved(assess(client, recipient=rid, amount="502.50"))))
    velocity = saved(assess(client, recipient=rid, amount="505.50"))["latestAnalysis"]
    assert findings(velocity)["request_velocity"]["evidence"]["requestCount"] == 3
    assert findings(velocity)["near_duplicate_request"]["status"] == "detected"
    page = saved(request(client, "GET", "/simulated-transactions?limit=1"), 200)
    cursor = page["nextCursor"]
    assert cursor
    more = saved(request(client, "GET", f"/simulated-transactions?limit=1&cursor={cursor}"), 200)
    assert page["items"][0]["id"] != more["items"][0]["id"]
    assert (
        request(client, "GET", f"/simulated-transactions?state=paused&cursor={cursor}").status_code
        == 400
    )
    review = f"/simulated-transactions/{second_record['id']}/review"
    payload = {"decision": "cancel", "expectedVersion": 1}
    assert request(client, "POST", review, payload=payload).status_code == 403
    saved(request(client, "POST", "/auth/reauthenticate", payload={"password": PASS}), 200)
    assert (
        request(client, "POST", review, payload=payload | {"decision": "complete"}).status_code
        == 409
    )
    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = list(
            pool.map(
                lambda _: request(client, "POST", review, payload=payload).status_code, range(2)
            )
        )
    assert sorted(statuses) == [200, 409]
    detail = f"/simulated-transactions/{second_record['id']}"
    cancelled = saved(request(client, "GET", detail), 200)
    assert cancelled["state"] == "cancelled"
    assert cancelled["snapshotDigest"] == second_record["snapshotDigest"]
    filtered = saved(
        request(client, "GET", f"/simulated-transactions?state=cancelled&beneficiaryId={rid}"), 200
    )
    assert [item["id"] for item in filtered["items"]] == [cancelled["id"]]
    assert (
        saved(request(client, "GET", "/simulated-transactions?toDate=2000-01-01"), 200)["items"]
        == []
    )
    oid = ObjectId(second_record["id"])
    client.portal.call(
        store.transactions.update_one, {"_id": oid}, {"$set": {"snapshot.amountMinor": 1}}
    )
    assert request(client, "GET", detail).json()["error"]["code"] == "snapshot_integrity"
    setup_account(client, "second@example.com")
    assert request(client, "GET", detail).status_code == 404
    assert request(client, "GET", f"/simulated-transactions?cursor={cursor}").status_code == 400
    assert saved(request(client, "GET", "/simulated-transactions"), 200)["items"] == []


def test_live_completed_baseline_and_atomic_rollback(finance, monkeypatch):
    client, store = finance
    setup_account(client)
    first = saved(assess(client))
    recipient = first["latestAnalysis"]["payment"]["beneficiaryId"]
    pending = saved(record(client, first))
    template = client.portal.call(store.transactions.find_one, {"_id": ObjectId(pending["id"])})
    at = financial_now() - timedelta(days=10)
    amounts = [40_000, 50_000, 50_000, 50_001, 60_000, 100_000_000]
    assert store.transactions.name.startswith("_phase5_")
    for amount in amounts:
        tid, iid, aid = ObjectId(), ObjectId(), ObjectId()
        snapshot = template["snapshot"] | {
            "transactionId": str(tid),
            "incidentId": str(iid),
            "assessmentId": str(aid),
            "amountMinor": amount,
        }
        client.portal.call(
            store.transactions.insert_one,
            template
            | {
                "_id": tid,
                "incident_id": iid,
                "assessment_id": aid,
                "amount_minor": amount,
                "created_at": at,
                "updated_at": at,
                "decided_at": at,
                "is_demo_seed": True,
                "state": "completed",
                "snapshot": snapshot,
                "snapshot_digest": snapshot_digest(snapshot),
                "request_key_digest": canonical_digest([str(tid)]),
            },
        )
    message = scan(client, "Please pay INR 511.50 for your regular monthly account invoice.")
    recurring = saved(assess(client, recipient=recipient, message=message["id"], amount="511.50"))
    result = recurring["latestAnalysis"]
    assert result["history"]["medianInr"] == "500.005"
    assert result["history"]["recipientCompletedCount"] == 6
    assert result["provisionalStatus"] == "paused"  # This beneficiary is newly added.
    client.portal.call(
        store.beneficiaries.update_one, {"_id": ObjectId(recipient)}, {"$set": {"created_at": at}}
    )
    recurring = saved(assess(client, recipient=recipient, message=message["id"], amount="511.50"))
    assert recurring["latestAnalysis"]["provisionalStatus"] == "ready_for_review"
    anomaly = saved(assess(client, recipient=recipient, message=message["id"], amount="7000.50"))
    assert findings(anomaly["latestAnalysis"])["unusual_amount"]["status"] == "detected"
    assert findings(anomaly["latestAnalysis"])["amount_mismatch"]["status"] == "detected"
    ready = saved(record(client, recurring))
    assert ready["state"] == "ready_for_review"
    saved(
        request(
            client,
            "PATCH",
            f"/beneficiaries/{recipient}",
            payload={
                "expectedVersion": 1,
                "recipientReference": "sim-altered-shop",
            },
        ),
        200,
    )
    invalidated = saved(request(client, "GET", f"/simulated-transactions/{ready['id']}"), 200)
    assert (
        invalidated["state"] == "paused"
        and invalidated["snapshotDigest"] == ready["snapshotDigest"]
    )
    changed = saved(assess(client, recipient=recipient))["latestAnalysis"]
    assert (
        changed["history"]["completedCount"] == 6
        and changed["history"]["recipientCompletedCount"] == 0
    )

    retryable = saved(assess(client, recipient=recipient))
    audit = store.auth.audit

    async def failing_audit(event, *args, **kwargs):
        if event == "simulation_created":
            raise OperationFailure("synthetic audit failure")
        return await audit(event, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(store.auth, "audit", failing_audit)
        assert record(client, retryable).status_code == 503
        assert (
            client.portal.call(
                store.transactions.count_documents,
                {
                    "incident_id": ObjectId(retryable["id"]),
                },
            )
            == 0
        )
    saved(record(client, retryable))


def test_dashboard_reads_persisted_owner_records(finance):
    client, _ = finance
    setup_account(client, "dashboard-owner@example.com")

    empty = saved(request(client, "GET", "/dashboard"), 200)
    assert empty["summary"]["totalAnalyses"] == 0
    assert empty["recentIncidents"] == []

    incident = scan(client, "Please send the money urgently and keep this request secret.")
    populated = saved(request(client, "GET", "/dashboard"), 200)
    assert populated["summary"]["totalAnalyses"] == 1
    assert populated["summary"]["messages"] == 1
    assert populated["recentIncidents"][0]["id"] == incident["id"]
    assert any(item["event"] == "message_analyzed" for item in populated["activity"])

    setup_account(client, "dashboard-other@example.com")
    other_owner = saved(request(client, "GET", "/dashboard"), 200)
    assert other_owner["summary"]["totalAnalyses"] == 0
    assert other_owner["recentIncidents"] == []
