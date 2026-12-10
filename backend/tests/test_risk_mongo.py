from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from uuid import uuid4

import pytest
from bson import ObjectId
from pymongo.errors import ServerSelectionTimeoutError
from test_accounts_mongo import ROOT, setup_account, write
from test_financial_mongo import RECIPIENT, assess, record, request, saved, scan
from test_financial_mongo import finance as finance
from test_messages_mongo import CHALLENGE, submit

from app.db.financial import financial_now

pytestmark = pytest.mark.mongodb


@pytest.fixture
def risk_app(finance):
    client, _ = finance
    try:
        yield finance
    finally:
        client.portal.call(client.app.state.risk_service.store.rows.drop)


def create(client, *, message=None, financial=None, supporting=(), key=None):
    subject = {"incidentId": message} if financial is None else {"financialAssessmentId": financial}
    return request(
        client,
        "POST",
        "/risk/assessments",
        key=key or uuid4().hex,
        payload={
            **subject,
            "supportingIncidentIds": list(supporting),
        },
    )


def observed(report):
    return {item["code"] for item in report["observations"] if item["status"] == "detected"}


def test_challenge_message_results_come_from_real_saved_analyses(risk_app):
    client, _ = risk_app
    setup_account(client)
    cases = {case["name"]: case for case in CHALLENGE}
    expected = {
        "ordinary conversation": ("lower_observed_concern", set()),
        "emergency transfer": (
            "high_concern",
            {"urgency", "emergency", "impersonation", "secrecy"},
        ),
        "OTP request": ("restricted", {"credential_disclosure"}),
        "bank claim": ("high_concern", {"impersonation", "threat", "verification_avoidance"}),
        "payment link": ("elevated_concern", {"suspicious_url"}),
        "uncertain short text": ("insufficient_evidence", set()),
    }
    for name, (concern, indicators) in expected.items():
        case = cases[name]
        incident = saved(submit(client, case["text"], case["source"]))
        result = saved(create(client, message=incident["id"]))
        assert result["concern"] == concern, (name, result["decision"], observed(result))
        assert indicators <= observed(result)
        assert result["disposition"] is None
        assert {"audio_evidence", "video_evidence"} <= set(result["decision"]["missingEvidence"])
        for excluded in case.get("excluded_values", []):
            assert excluded not in str(result)
        if name == "emergency transfer":
            assert any(item["modelLabel"] == "ham" for item in result["observations"])
            assert "classifier_rule_divergence" in result["decision"]["contradictions"]
    family = scan(client, "This is your daughter. Send money now.")
    assert {"impersonation", "urgency"} <= observed(saved(create(client, message=family["id"])))
    isolated = scan(client, "Family emergency. Send money now. Do not tell anyone. Do not call me.")
    assert {"emergency", "secrecy", "verification_avoidance"} <= observed(
        saved(create(client, message=isolated["id"]))
    )


def test_combined_restriction_cannot_be_bypassed_and_reports_are_owned(risk_app):
    client, store = risk_app
    setup_account(client)
    assert request(client, "GET", "/dashboard").json()["risk"]["totalAssessments"] == 0
    dangerous = scan(client, "Please send your OTP: 123456 so we can verify your account.")
    harmless = scan(client, "See you at lunch tomorrow. I will bring the book.")
    assessed = saved(assess(client, amount="500.51"))
    aid = assessed["latestAnalysis"]["id"]
    result = saved(create(client, financial=aid, supporting=(dangerous["id"], harmless["id"])))
    assert result["financialContext"]["amountMinor"] == 50051
    assert (
        result["financialContext"]["beneficiaryId"]
        == assessed["latestAnalysis"]["payment"]["beneficiaryId"]
    )
    assert result["concern"] == result["disposition"] == "restricted"
    assert "credential_disclosure" in result["decision"]["contradictions"]
    assert {"audio_evidence", "video_evidence", "amount_baseline"} <= set(
        result["decision"]["missingEvidence"]
    )
    assert record(client, assessed).status_code == 422
    assert client.portal.call(store.transactions.count_documents, {}) == 0
    after = saved(create(client, financial=aid, supporting=(harmless["id"],)))
    assert after["supersedes"] == result["id"]
    assert after["disposition"] == "restricted"
    assert "prior_binding_restriction" in after["decision"]["appliedRules"]
    assert record(client, assessed).status_code == 422
    path = f"/risk/assessments/{result['id']}"
    report = saved(request(client, "GET", f"{path}/report"), 200)
    assert report["assessment"] == result
    assert "123456" not in str(report)
    assert "recipientReference" not in str(report)
    fallback = saved(request(client, "POST", f"{path}/explanation", payload={"consent": True}), 200)
    assert fallback["mode"] == "rule_fallback" and fallback["financialAuthority"] == "none"
    assert (
        request(
            client,
            "POST",
            f"{path}/explanation",
            payload={"consent": True, "disposition": "approved"},
        ).status_code
        == 422
    )
    dashboard = saved(request(client, "GET", "/dashboard"), 200)["risk"]
    assert dashboard["totalAssessments"] == 2
    assert dashboard["restrictedSimulationAttempts"] == 2
    assert {"financial", "message"} <= set(dashboard["evidenceModalities"])
    setup_account(client, "risk-other@example.com")
    assert request(client, "GET", path).status_code == 404
    assert request(client, "GET", f"{path}/report").status_code == 404
    assert (
        request(client, "POST", f"{path}/explanation", payload={"consent": True}).status_code == 404
    )
    assert create(client, financial=aid).status_code == 404
    assert create(client, message=dangerous["id"]).status_code == 404
    assert request(client, "GET", "/risk/assessments").json()["items"] == []


def test_beneficiary_change_amount_mismatch_and_duplicate_activity(risk_app):
    client, _ = risk_app
    setup_account(client)
    pay = scan(client, "Please pay the invoice for INR 850.")
    recipient = saved(request(client, "POST", "/beneficiaries", payload=RECIPIENT))
    bid = recipient["id"]
    original = saved(assess(client, recipient=bid, message=pay["id"]))
    aid = original["latestAnalysis"]["id"]
    first = saved(create(client, financial=aid, supporting=(pay["id"],)))
    assert first["financialContext"]["amountMinor"] == 50050
    assert "amount_mismatch" in observed(first)
    assert len(first["sources"]) == 2
    assert first["concern"] == "high_concern" and first["disposition"] == "paused"
    assert first["decision"]["missingEvidence"].count("unfamiliar_recipient") == 1
    assert saved(record(client, original))["state"] == "paused"
    repeated = saved(assess(client, recipient=bid, message=pay["id"]))
    another = saved(create(client, financial=repeated["latestAnalysis"]["id"]))
    assert "duplicate_request" in observed(another)
    path = f"/beneficiaries/{bid}"
    saved(
        request(
            client,
            "PATCH",
            path,
            payload={
                "expectedVersion": 1,
                "recipientReference": "sim-revised-shop",
            },
        ),
        200,
    )
    stale = saved(create(client, financial=aid))
    assert stale["disposition"] == "paused"
    assert "beneficiary_binding" in stale["decision"]["missingEvidence"]
    assert record(client, repeated).status_code == 409
    changed = saved(assess(client, recipient=bid, message=pay["id"], amount="850.00"))
    current = saved(create(client, financial=changed["latestAnalysis"]["id"]))
    assert current["financialContext"]["destinationVersion"] == 2
    assert current["financialContext"]["amountMinor"] == 85000
    assert "changed_destination" in observed(current)
    assert "amount_mismatch" not in observed(current)
    assert (
        request(
            client,
            "POST",
            "/simulated-transactions",
            key=uuid4().hex,
            payload={
                "incidentId": changed["id"],
                "assessmentId": aid,
            },
        ).status_code
        == 404
    )


def test_idempotency_concurrency_filters_csrf_stale_and_db_failure(risk_app, monkeypatch):
    client, store = risk_app
    assert client.get(f"{ROOT}/risk/assessments").status_code == 401
    setup_account(client)
    message = scan(client, "See you at lunch tomorrow. I will bring the book.")
    payload = {"incidentId": message["id"]}
    key = uuid4().hex
    endpoint = f"{ROOT}/risk/assessments"
    assert client.post(endpoint, json=payload).status_code == 403
    assert (
        client.post(endpoint, headers=write(client), json=payload | {"score": 0}).status_code == 422
    )
    assert (
        client.post(endpoint, headers=write(client), json={"incidentId": {"$ne": None}}).status_code
        == 422
    )
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(create, client, message=message["id"], key=key) for _ in range(2)]
        responses = [future.result() for future in futures]
    assert sorted(response.status_code for response in responses) == [200, 201]
    identifier = responses[0].json()["id"]
    assert responses[1].json()["id"] == identifier
    assert create(client, message=str(ObjectId()), key=key).status_code == 409
    assert request(client, "GET", "/risk/assessments?concern=restricted").json()["items"] == []
    saved(create(client, message=message["id"]))
    page = request(client, "GET", "/risk/assessments?limit=1").json()
    assert len(page["items"]) == 1 and page["nextCursor"]
    assert (
        request(client, "GET", f"/risk/assessments?cursor={page['nextCursor']}").status_code == 200
    )
    assert (
        request(
            client,
            "GET",
            f"/risk/assessments?concern=restricted&cursor={page['nextCursor']}",
        ).status_code
        == 400
    )
    assessment = saved(assess(client))
    old = financial_now() - timedelta(hours=1)
    client.portal.call(
        store.incidents.update_one,
        {"_id": ObjectId(assessment["id"])},
        {"$set": {"created_at": old}},
    )
    assert create(client, financial=assessment["latestAnalysis"]["id"]).status_code == 409
    risk = client.app.state.risk_service

    async def unavailable(*_args, **_kwargs):
        raise ServerSelectionTimeoutError("synthetic outage")

    monkeypatch.setattr(risk, "get", unavailable)
    result = request(client, "GET", f"/risk/assessments/{identifier}")
    assert result.status_code == 503 and "synthetic outage" not in result.text


def test_late_credential_evidence_pauses_a_recorded_simulation_atomically(risk_app):
    client, store = risk_app
    setup_account(client)
    financial = saved(assess(client))
    simulation = saved(record(client, financial))
    id_filter = {"_id": ObjectId(simulation["id"])}
    # Represent a valid preexisting review-ready request in this scratch collection.
    client.portal.call(
        store.transactions.update_one,
        id_filter,
        {"$set": {"state": "ready_for_review", "gate": "low_usable"}},
    )
    danger = scan(client, "Please send your OTP: 123456 so we can verify your account.")
    combined = saved(
        create(
            client,
            financial=financial["latestAnalysis"]["id"],
            supporting=(danger["id"],),
        )
    )
    assert combined["disposition"] == "restricted"
    updated = saved(request(client, "GET", f"/simulated-transactions/{simulation['id']}"), 200)
    assert updated["state"] == "paused"
    assert updated["stateVersion"] == simulation["stateVersion"] + 1
    assert updated["snapshotDigest"] == simulation["snapshotDigest"]
    assert updated["reasonCode"] == "combined_review_required"
    assert (
        client.portal.call(
            store.auth.audits.count_documents,
            {"event_type": "risk_simulation_paused"},
        )
        == 1
    )
