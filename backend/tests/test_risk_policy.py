from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from app.analysis.risk import Adapter, decide, video_evidence, wording_evidence
from app.db.risk import payment_binding
from app.schemas.risk import Provenance, RiskInput, RiskPayment, VideoEvidenceInput

REF = "a" * 24
NOW = datetime(2026, 12, 10, tzinfo=UTC)


def test_rule_code_groups_deduplicate_and_keep_source_references():
    message = Adapter(
        "message",
        Provenance(
            incidentId=REF,
            analysisId="1" * 24,
            version=1,
            producerVersion="message-test",
            observedAt=NOW,
        ),
    )
    audio = Adapter(
        "audio",
        Provenance(
            incidentId="b" * 24,
            analysisId="2" * 24,
            version=1,
            producerVersion="audio-test",
            observedAt=NOW,
        ),
    )
    urgent = message.item("urgency", "pressure", "detected", "Urgency")
    observations = [
        urgent,
        audio.item("emergency", "pressure", "detected", "Emergency"),
        audio.item("urgency", "pressure", "detected", "Urgency"),
    ]
    assert len({item.id for item in observations}) == 3
    assert decide(observations) == decide([urgent])
    assert decide(observations) == decide(list(reversed(observations)))
    observations.append(message.item("secrecy", "isolation", "detected", "Secrecy"))
    assert decide(observations).concern == "high_concern"


def test_credential_restriction_wins_over_negative_observation_and_ham():
    items = [
        Adapter("message").item("sms_classifier", "model", "model_label", "SMS", label="ham"),
        Adapter("message").item("credential_disclosure", "credential", "not_detected", "Checked"),
        Adapter("audio").item("credential_disclosure", "credential", "detected", "Detected"),
    ]
    decision = decide(items, financial_status="ready_for_review", binding_current=True)
    assert decision.concern == decision.disposition == "restricted"
    assert decision.independentVerification == "required"
    assert decision.contradictions == ["credential_disclosure"]


@pytest.mark.parametrize("status", ["missing", "unavailable", "not_evaluated", "inconclusive"])
def test_gap_is_never_a_negative_finding(status):
    item = Adapter("audio").item("transcription", "coverage", status, "Audio evidence")
    decision = decide([item])
    assert decision.concern == "insufficient_evidence"
    assert decision.missingEvidence == ["transcription"]
    assert decision.disposition is None


def test_unrecognized_language_does_not_establish_negative_wording_coverage():
    result = {
        "language": "unknown",
        "signals": [],
        "financialIntent": False,
        "credentialDisclosure": False,
        "modelEvidence": {"status": "not_evaluated"},
        "checks": [
            {"code": "credential_disclosure", "status": "clear"},
            {"code": "offline_links", "status": "clear"},
        ],
    }
    observations = wording_evidence(Adapter("message"), result)
    assert decide(observations).concern == "insufficient_evidence"
    assert "credential_disclosure" in decide(observations).missingEvidence


def test_video_adapter_distinguishes_a_missing_track_and_no_faces_in_sample():
    result = VideoEvidenceInput(visionStatus="available", facesObserved=0, trackStatus="missing")
    items = {item.code: item.status for item in video_evidence(Adapter("video"), result)}
    assert items == {
        "video_faces": "not_detected",
        "synthetic_video": "unavailable",
        "video_audio_track": "missing",
    }
    assert decide(video_evidence(Adapter("video"), None)).missingEvidence == ["video_evidence"]
    with pytest.raises(ValidationError):
        VideoEvidenceInput(
            visionStatus="unavailable",
            trackStatus="missing",
            syntheticStatus="detected",
        )


def test_exact_amount_and_beneficiary_versions_change_binding():
    context = RiskPayment(
        assessmentId=REF,
        assessmentVersion=1,
        beneficiaryId="b" * 24,
        beneficiaryVersion=1,
        destinationVersion=1,
        amountMinor=50051,
        currency="INR",
        method="simulated_transfer",
        purpose="invoice",
        validUntil=NOW,
    )
    owner = "c" * 24
    original = payment_binding(owner, context)
    for key, value in (
        ("amountMinor", 50050),
        ("destinationVersion", 2),
        ("beneficiaryVersion", 2),
    ):
        assert original != payment_binding(owner, context.model_copy(update={key: value}))
    assert original != payment_binding("d" * 24, context)


def test_risk_request_rejects_tampering_duplicate_ids_and_unbounded_evidence():
    for payload in (
        {"incidentId": REF, "score": 0},
        {"incidentId": {"$ne": None}},
        {"incidentId": REF, "supportingIncidentIds": [REF]},
        {"incidentId": REF, "supportingIncidentIds": [str(index) * 24 for index in range(4)]},
        {"incidentId": REF, "financialAssessmentId": "b" * 24},
    ):
        with pytest.raises(ValidationError):
            RiskInput.model_validate(payload)
