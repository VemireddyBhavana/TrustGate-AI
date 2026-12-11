from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from urllib.parse import urlsplit
from uuid import uuid4

import pytest
from bson import ObjectId
from pydantic import SecretStr
from test_accounts_mongo import ORIGIN, PASS, ROOT, setup_account, write
from test_financial_mongo import assess, record, request, saved

from app.analysis.financial import snapshot_digest
from app.db.financial import financial_now
from app.services.verification import VerificationService

pytestmark = pytest.mark.mongodb
pytest_plugins = ["test_financial_mongo"]
DESTINATION = "contact-01@demo.invalid"


def reauthenticate(client):
    return saved(request(client, "POST", "/auth/reauthenticate", payload={"password": PASS}), 200)


def demo_proof(client, *, purpose, destination=DESTINATION):
    inbox = client.get(f"{ROOT}/public/demo-inbox?destination={destination}")
    assert inbox.status_code == 200, inbox.text
    matches = [item for item in inbox.json()["items"] if item["purpose"] == purpose]
    assert matches
    parsed = urlsplit(matches[-1]["link"])
    return {"requestId": parsed.path.rsplit("/", 1)[-1], "token": parsed.fragment}


def public_post(client, path, payload, *, cookies=True):
    headers = {"Origin": ORIGIN}
    if not cookies:
        headers["Cookie"] = ""
    return client.post(f"{ROOT}{path}", headers=headers, json=payload)


def enroll(client, *, accept=True, destination=DESTINATION):
    reauthenticate(client)
    response = request(
        client,
        "POST",
        "/contacts",
        payload={
            "displayName": "Synthetic Contact",
            "channel": "email",
            "destination": destination,
        },
    )
    created = saved(response, 202)
    proof = demo_proof(client, purpose="enrollment", destination=destination)
    preview = public_post(client, "/public/verification/preview", proof, cookies=False)
    assert preview.status_code == 200, preview.text
    assert preview.json()["purpose"] == "enrollment"
    outcome = "accept" if accept else "decline"
    answered = public_post(
        client,
        "/public/verification/enrollment-response",
        proof | {"decision": outcome, "consentVersion": preview.json()["consentVersion"]},
        cookies=False,
    )
    assert answered.status_code == 204, answered.text
    return created["contact"]["id"], created["verification"]["id"], proof


def age_contact(client, finance_store, contact_id):
    user = client.portal.call(finance_store.auth.users.find_one, {})
    collection = client.app.state.verification_service.store.contacts
    eligible = financial_now() - timedelta(days=2)
    changed = client.portal.call(
        collection.update_one,
        {"_id": ObjectId(contact_id), "owner_id": user["_id"]},
        {"$set": {"verified_at": eligible, "eligible_after": eligible}},
    )
    assert changed.modified_count == 1


def paused_payment(client):
    financial = saved(assess(client))
    aid = financial["latestAnalysis"]["id"]
    risk = saved(
        request(
            client,
            "POST",
            "/risk/assessments",
            key=uuid4().hex,
            payload={"financialAssessmentId": aid, "supportingIncidentIds": []},
        )
    )
    assert risk["decision"]["independentVerification"] == "required"
    simulation = saved(record(client, financial))
    assert simulation["state"] == "paused"
    return financial, risk, simulation


def start_request(client, simulation, contact_id):
    reauthenticate(client)
    return request(
        client,
        "POST",
        f"/simulated-transactions/{simulation['id']}/verifications",
        key=uuid4().hex,
        payload={
            "contactId": contact_id,
            "expectedContactVersion": 2,
            "expectedTransactionVersion": simulation["stateVersion"],
        },
    )


def test_enrollment_is_encrypted_explicit_and_demo_only(finance):
    client, store = finance
    setup_account(client, "verification-owner@example.com")
    contact_id, enrollment_id, proof = enroll(client)

    rows = client.app.state.verification_service.store.contacts
    stored = client.portal.call(rows.find_one, {"_id": ObjectId(contact_id)})
    assert DESTINATION not in repr(stored)
    assert "Synthetic Contact" not in repr(stored)
    assert "cipher" in stored["display_name_cipher"] or len(stored["display_name_cipher"]) > 20
    assert stored["status"] == "active" and stored["consent_version"] == 1
    assert stored["eligible_after"] > financial_now()

    owner_view = saved(request(client, "GET", "/contacts"), 200)["items"][0]
    assert owner_view["displayName"] == "Synthetic Contact"
    assert owner_view["transportMode"] == "demo"
    assert DESTINATION not in str(owner_view)
    assert owner_view["destinationHint"].endswith("@demo.invalid")
    history = saved(request(client, "GET", "/verifications"), 200)
    assert history["items"][0]["notifications"]["contact"]["status"] == "demo_only"
    assert "token" not in str(history)

    replay = public_post(
        client,
        "/public/verification/enrollment-response",
        proof | {"decision": "accept", "consentVersion": 1},
        cookies=False,
    )
    assert replay.status_code == 404
    enrollment_detail = saved(
        request(client, "GET", f"/verifications/{enrollment_id}"), 200
    )
    enrollment_events = [event["event"] for event in enrollment_detail["timeline"]]
    assert "contact_consent_recorded" in enrollment_events
    assert "verification_confirmed" in enrollment_events
    assert enrollment_detail["binding"]["transactionId"] is None
    assert "token" not in str(enrollment_detail)
    audit = client.portal.call(
        store.auth.audits.find_one,
        {"target_id": ObjectId(enrollment_id), "event_type": "verification_confirmed"},
    )
    assert audit and audit["actor_type"] == "contact"


def test_confirmed_contact_only_allows_a_separate_current_owner_review(finance):
    client, store = finance
    setup_account(client, "verification-flow@example.com")
    contact_id, _, _ = enroll(client)
    age_contact(client, store, contact_id)
    _, risk, simulation = paused_payment(client)

    started = saved(start_request(client, simulation, contact_id), 202)
    assert started["status"] == "pending" and started["deliveryStatus"] == "demo_available"
    assert started["transport"] == "demo"
    assert started["transactionId"] == simulation["id"]
    assert "token" not in str(started)
    assert risk["policyVersion"]

    proof = demo_proof(client, purpose="incident")
    preview = public_post(client, "/public/verification/preview", proof, cookies=False)
    assert preview.status_code == 200, preview.text
    assert preview.json()["amountMinor"] == simulation["amountMinor"]
    assert preview.json()["beneficiaryName"] == simulation["beneficiaryName"]
    assert preview.json()["riskAssessmentId"] == risk["id"]

    confirmed = public_post(
        client,
        "/public/verification/incident-response",
        proof | {"decision": "confirm"},
        cookies=False,
    )
    assert confirmed.status_code == 204, confirmed.text
    current = saved(request(client, "GET", f"/simulated-transactions/{simulation['id']}"), 200)
    assert current["state"] == "paused"

    session = client.portal.call(
        store.auth.sessions.find_one,
        {"owner_id": ObjectId(client.get(f"{ROOT}/users/me").json()["id"])},
    )
    client.portal.call(
        store.auth.sessions.update_one,
        {"_id": session["_id"]},
        {"$set": {"last_reauth_at": financial_now() - timedelta(minutes=6)}},
    )
    denied = request(
        client,
        "POST",
        f"/simulated-transactions/{simulation['id']}/review",
        payload={"decision": "complete", "expectedVersion": simulation["stateVersion"]},
    )
    assert denied.status_code == 403
    reauthenticate(client)
    completed = saved(
        request(
            client,
            "POST",
            f"/simulated-transactions/{simulation['id']}/review",
            payload={"decision": "complete", "expectedVersion": simulation["stateVersion"]},
        ),
        200,
    )
    assert completed["state"] == "completed" and completed["simulation"] is True
    assert completed["snapshotDigest"] == simulation["snapshotDigest"]
    assert (
        saved(request(client, "GET", f"/simulated-transactions/{simulation['id']}"), 200)["state"]
        == "completed"
    )
    detail = saved(request(client, "GET", f"/verifications/{started['id']}"), 200)
    events = [event["event"] for event in detail["timeline"]]
    assert {
        "simulation_created",
        "verification_started",
        "verification_confirmed",
        "simulation_completed",
        "simulation_review_completed",
    }.issubset(events)
    assert [event["createdAt"] for event in detail["timeline"]] == sorted(
        event["createdAt"] for event in detail["timeline"]
    )
    assert detail["financialContext"]["amountMinor"] == simulation["amountMinor"]
    assert detail["financialContext"]["beneficiaryName"] == simulation["beneficiaryName"]
    assert detail["financialContext"]["snapshotDigest"] == simulation["snapshotDigest"]
    assert detail["binding"]["snapshotDigest"] == simulation["snapshotDigest"]
    assert "token" not in str(detail)
    assert DESTINATION not in str(detail)
    dashboard = saved(request(client, "GET", "/dashboard"), 200)
    assert dashboard["verificationSummary"] == {
        "activeContacts": 1,
        "pending": 0,
        "confirmed": 1,
        "denied": 0,
        "expired": 0,
        "revoked": 0,
    }
    assert dashboard["summary"]["simulatedPayments"] == 1


def test_demo_capability_cannot_be_used_after_switching_to_live_email_mode(finance):
    client, store = finance
    setup_account(client, "verification-mode-switch@example.com")
    contact_id, _, _ = enroll(client)
    age_contact(client, store, contact_id)
    _, _, simulation = paused_payment(client)
    saved(start_request(client, simulation, contact_id), 202)
    proof = demo_proof(client, purpose="incident")

    settings = client.app.state.verification_service.settings
    settings.trusted_contact_mode = "email"
    settings.enable_live_email = True
    settings.resend_api_key = SecretStr("test-resend-key-never-used")
    settings.resend_from_address = "sender@example.test"
    settings.resend_contact_tracking_disabled = True
    settings.resend_webhook_secret = SecretStr("whsec_dGVzdC1zaWduaW5nLWtleQ==")
    assert client.app.state.verification_service.contact_transport_mode == "email"

    preview = public_post(client, "/public/verification/preview", proof, cookies=False)
    assert preview.status_code == 404


def test_resend_unknown_malformed_event_types_are_safe():
    assert VerificationService._delivery_event_status([]) is None


def test_denial_and_contact_cooling_keep_the_simulation_paused(finance):
    client, _ = finance
    setup_account(client, "verification-denial@example.com")
    contact_id, _, _ = enroll(client)
    _, _, simulation = paused_payment(client)
    not_cooled = start_request(client, simulation, contact_id)
    assert not_cooled.status_code == 409
    assert not_cooled.json()["error"]["code"] == "contact_not_eligible"

    # The test moves only the synthetic contact's clock; policy values stay unchanged.
    collection = client.app.state.verification_service.store.contacts
    user = client.portal.call(client.app.state.auth_service.store.users.find_one, {})
    eligible = financial_now() - timedelta(days=2)
    client.portal.call(
        collection.update_one,
        {"_id": ObjectId(contact_id), "owner_id": user["_id"]},
        {"$set": {"verified_at": eligible, "eligible_after": eligible}},
    )
    started = saved(start_request(client, simulation, contact_id), 202)
    proof = demo_proof(client, purpose="incident")
    denied = public_post(
        client,
        "/public/verification/incident-response",
        proof | {"decision": "deny"},
        cookies=False,
    )
    assert denied.status_code == 204
    assert (
        public_post(
            client,
            "/public/verification/incident-response",
            proof | {"decision": "confirm"},
            cookies=False,
        ).status_code
        == 404
    )

    reauthenticate(client)
    blocked = request(
        client,
        "POST",
        f"/simulated-transactions/{simulation['id']}/review",
        payload={"decision": "complete", "expectedVersion": simulation["stateVersion"]},
    )
    assert blocked.status_code == 409
    current = saved(request(client, "GET", f"/simulated-transactions/{simulation['id']}"), 200)
    assert current["state"] == "paused"
    assert started["status"] == "pending"


def test_expiry_cross_account_reads_and_cancel_invalidate_capabilities(finance):
    client, store = finance
    setup_account(client, "verification-expiry@example.com")
    contact_id, _, _ = enroll(client)
    age_contact(client, store, contact_id)
    _, _, simulation = paused_payment(client)
    started = saved(start_request(client, simulation, contact_id), 202)
    proof = demo_proof(client, purpose="incident")
    request_collection = client.app.state.verification_service.store.requests
    expired_at = financial_now() - timedelta(seconds=1)
    client.portal.call(
        request_collection.update_one,
        {"_id": ObjectId(started["id"])},
        {"$set": {"expires_at": expired_at}},
    )
    assert (
        public_post(client, "/public/verification/preview", proof, cookies=False).status_code == 404
    )
    history = saved(request(client, "GET", f"/verifications?transactionId={simulation['id']}"), 200)
    assert history["items"][0]["status"] == "expired"
    assert (
        saved(request(client, "GET", f"/simulated-transactions/{simulation['id']}"), 200)["state"]
        == "paused"
    )

    setup_account(client, "verification-other@example.com")
    assert request(client, "GET", f"/verifications/{started['id']}").status_code == 404
    assert saved(request(client, "GET", "/contacts"), 200)["items"] == []


def test_competing_contact_responses_consume_a_capability_once(finance):
    client, _ = finance
    setup_account(client, "verification-race@example.com")
    contact_id, _, _ = enroll(client)
    # The request is made after the documented cooling period in this isolated test fixture.
    collection = client.app.state.verification_service.store.contacts
    owner = client.portal.call(client.app.state.auth_service.store.users.find_one, {})
    eligible = financial_now() - timedelta(days=2)
    client.portal.call(
        collection.update_one,
        {"_id": ObjectId(contact_id), "owner_id": owner["_id"]},
        {"$set": {"verified_at": eligible, "eligible_after": eligible}},
    )
    _, _, simulation = paused_payment(client)
    saved(start_request(client, simulation, contact_id), 202)
    proof = demo_proof(client, purpose="incident") | {"decision": "confirm"}
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(
            pool.map(
                lambda _: (
                    public_post(
                        client, "/public/verification/incident-response", proof, cookies=False
                    ).status_code
                ),
                range(2),
            )
        )
    assert sorted(responses) == [204, 404]


def test_contact_revocation_invalidates_pending_incident_capability(finance):
    client, store = finance
    setup_account(client, "verification-revoke@example.com")
    first_contact, _, _ = enroll(client, destination=DESTINATION)
    age_contact(client, store, first_contact)
    _, _, first_simulation = paused_payment(client)
    saved(start_request(client, first_simulation, first_contact), 202)
    first_proof = demo_proof(client, purpose="incident", destination=DESTINATION)

    reauthenticate(client)
    revoked = client.delete(
        f"{ROOT}/contacts/{first_contact}",
        headers=write(client) | {"If-Match": '"2"'},
    )
    assert revoked.status_code == 204, revoked.text
    assert (
        public_post(client, "/public/verification/preview", first_proof, cookies=False).status_code
        == 404
    )
    assert (
        saved(request(client, "GET", f"/simulated-transactions/{first_simulation['id']}"), 200)[
            "state"
        ]
        == "paused"
    )


def test_contact_replacement_revokes_old_capability_and_requires_new_consent(finance):
    client, store = finance
    setup_account(client, "verification-replace@example.com")
    old_contact, _, _ = enroll(client, destination=DESTINATION)
    age_contact(client, store, old_contact)
    _, _, simulation = paused_payment(client)
    started = saved(start_request(client, simulation, old_contact), 202)
    proof = demo_proof(client, purpose="incident", destination=DESTINATION)

    reauthenticate(client)
    replaced = saved(
        request(
            client,
            "POST",
            f"/contacts/{old_contact}/replacement",
            payload={
                "displayName": "Replacement Contact",
                "channel": "email",
                "destination": "contact-02@demo.invalid",
                "expectedVersion": 2,
            },
        ),
        202,
    )
    assert replaced["contact"]["status"] == "pending"
    assert replaced["contact"]["id"] != old_contact
    assert (
        public_post(client, "/public/verification/preview", proof, cookies=False).status_code
        == 404
    )
    rows = client.app.state.verification_service.store.requests
    stale = client.portal.call(rows.find_one, {"_id": ObjectId(started["id"])})
    assert stale["status"] == "revoked" and stale["reason_code"] == "contact_changed"
    contacts = saved(request(client, "GET", "/contacts"), 200)["items"]
    assert next(row for row in contacts if row["id"] == old_contact)["status"] == "revoked"
    replacement = next(row for row in contacts if row["id"] == replaced["contact"]["id"])
    assert replacement["status"] == "pending"


def test_owner_cancellation_invalidates_pending_incident_capability(finance):
    client, store = finance
    setup_account(client, "verification-cancel@example.com")
    second_destination = "contact-02@demo.invalid"
    second_contact, _, _ = enroll(client, destination=second_destination)
    age_contact(client, store, second_contact)
    _, _, second_simulation = paused_payment(client)
    saved(start_request(client, second_simulation, second_contact), 202)
    second_proof = demo_proof(client, purpose="incident", destination=second_destination)
    reauthenticate(client)
    cancelled = saved(
        request(
            client,
            "POST",
            f"/simulated-transactions/{second_simulation['id']}/review",
            payload={"decision": "cancel", "expectedVersion": second_simulation["stateVersion"]},
        ),
        200,
    )
    assert cancelled["state"] == "cancelled"
    assert (
        public_post(client, "/public/verification/preview", second_proof, cookies=False).status_code
        == 404
    )


def test_changed_financial_snapshot_invalidates_an_existing_contact_capability(finance):
    client, _ = finance
    setup_account(client, "verification-binding-change@example.com")
    contact_id, _, _ = enroll(client)
    age_contact(client, client.app.state.financial_service.store, contact_id)
    _, _, simulation = paused_payment(client)
    started = saved(start_request(client, simulation, contact_id), 202)
    proof = demo_proof(client, purpose="incident")

    transactions = client.app.state.financial_service.store.transactions
    transaction = client.portal.call(
        transactions.find_one, {"_id": ObjectId(simulation["id"])}
    )
    changed_snapshot = dict(transaction["snapshot"])
    changed_snapshot["amountMinor"] += 100
    client.portal.call(
        transactions.update_one,
        {"_id": transaction["_id"]},
        {
            "$set": {
                "amount_minor": changed_snapshot["amountMinor"],
                "snapshot": changed_snapshot,
                "snapshot_digest": snapshot_digest(changed_snapshot),
            }
        },
    )

    response = public_post(
        client, "/public/verification/preview", proof, cookies=False
    )
    assert response.status_code == 404
    detail = saved(request(client, "GET", f"/verifications/{started['id']}"), 200)
    assert detail["status"] == "pending"
    assert detail["financialContext"] is None
    assert detail["financialContextStatus"] == "changed"
    assert (
        saved(
            request(client, "GET", f"/simulated-transactions/{simulation['id']}"), 200
        )["state"]
        == "paused"
    )
