from datetime import UTC, datetime, timedelta

import pytest
from pydantic import ValidationError

from app.analysis.financial import SNAPSHOT_FIELDS, evaluate_payment, inr_median, snapshot_digest
from app.analysis.rules import rule_findings
from app.core.config import Settings
from app.schemas.financial import AssessmentInput, parse_paise

NOW = datetime(2026, 1, 10, tzinfo=UTC)
RECIPIENT = {"created_at": NOW - timedelta(days=10), "destination_version": 1}
HISTORY = {
    "recipientCompletedCount": 6,
    "recipientMedianTwiceMinor": 1_000_001,
    "completedCount": 6,
    "medianTwiceMinor": 1_000_001,
    "recentRequestCount": 0,
    "recipientRecentRequestCount": 0,
    "exactDuplicateCount": 0,
    "nearDuplicateCount": 0,
    "nearToleranceMinor": 1000,
}
SOURCE = {
    "signals": [],
    "modelEvidence": {"status": "available", "label": "ham"},
    "credentialDisclosure": False,
    "financialIntent": True,
    "language": "en",
    "candidateAmountMinor": 1_000_001,
    "amountAmbiguous": False,
    "amounts": [],
}


@pytest.mark.parametrize(
    ("amount", "expected"),
    [
        ("500", 50000),
        ("500.50", 50050),
        ("50000", 5000000),
        ("50,000.25", 5000025),
        ("10,00,000.00", 100000000),
        ("0.01", 1),
        ("1,000,000", 100000000),
    ],
)
def test_exact_inr(amount, expected):
    assert parse_paise(amount) == expected


@pytest.mark.parametrize(
    "invalid",
    [
        "0",
        "-4",
        "+5",
        "0.001",
        "1,00",
        "1,0,000",
        "NaN",
        "Infinity",
        "1e4",
        "1000000.01",
        "0xff",
        " 5",
        500.5,
        True,
        "१२.५०",
    ],
)
def test_invalid_inr(invalid):
    with pytest.raises(ValueError):
        parse_paise(invalid)


def test_clients_cannot_supply_financial_policy():
    valid = {"beneficiaryId": "a" * 24, "currency": "INR", "purpose": "invoice", "amountMinor": 1}
    assert AssessmentInput.model_validate(valid).amountMinor == 1
    for change in (
        {"amountMinor": 1.0},
        {"amountMinor": True},
        {"currency": "USD"},
        {"amount": "0.01"},
        {"ownerId": "b" * 24},
        {"gate": "low_usable"},
        {"sourceIncidentId": "b" * 24},
        {"state": "completed"},
    ):
        with pytest.raises(ValidationError):
            AssessmentInput.model_validate(valid | change)


def test_half_paise_baseline_and_precise_threshold():
    config = Settings()
    assert inr_median(1_000_001) == "5000.005"
    for amount, expected in [(1_000_000, "not_detected"), (1_000_001, "detected")]:
        result = evaluate_payment(RECIPIENT, amount, HISTORY, SOURCE, NOW, config)
        finding = next(item for item in result["findings"] if item["code"] == "unusual_amount")
        assert finding["status"] == expected
        assert finding["evidence"]["medianInr"] == "5000.005"


def test_equal_amount_history_accepts_an_ordinary_request():
    baseline = HISTORY | {"medianTwiceMinor": 100_000, "recipientMedianTwiceMinor": 100_000}
    result = evaluate_payment(
        RECIPIENT, 50_000, baseline, SOURCE | {"candidateAmountMinor": 50_000}, NOW, Settings()
    )
    assert result["provisionalStatus"] == "ready_for_review"
    assert result["history"]["medianInr"] == "500.00"


def test_missing_source_cold_start_and_credential_restriction():
    config = Settings()
    history = HISTORY | {
        "completedCount": 0,
        "medianTwiceMinor": None,
        "recipientCompletedCount": 0,
        "recipientMedianTwiceMinor": None,
    }
    result = evaluate_payment(RECIPIENT, 5000, history, None, NOW, config)
    status = {item["code"]: item["status"] for item in result["findings"]}
    assert result["provisionalStatus"] == "paused"
    assert status["credential_disclosure"] == "not_evaluated"
    assert status["amount_baseline"] == "insufficient_history"
    source = SOURCE | {"signals": [{"code": "credential_request"}]}
    restricted = evaluate_payment(RECIPIENT, 5000, history, source, NOW, config)
    assert restricted["messageModel"]["label"] == "ham"
    assert restricted["credentialRestricted"]
    assert restricted["provisionalStatus"] == "restricted"


@pytest.mark.parametrize(
    "message", ["नया बैंक खाता", "కొత్త బ్యాంకు ఖాతా", "send to naya bank account", "kotha upi id"]
)
def test_localized_destination_replacement(message):
    findings, _ = rule_findings(message)
    assert "claimed_beneficiary" in {item["code"] for item in findings}


def test_snapshot_digest_order_and_mutation():
    snapshot = dict.fromkeys(SNAPSHOT_FIELDS, None) | {"amountMinor": 1, "beneficiaryName": "सुरभि"}
    assert snapshot_digest(snapshot) == snapshot_digest(dict(reversed(list(snapshot.items()))))
    assert snapshot_digest(snapshot) != snapshot_digest(snapshot | {"amountMinor": 2})
    with pytest.raises(ValueError):
        snapshot_digest(snapshot | {"other": "unexpected"})
