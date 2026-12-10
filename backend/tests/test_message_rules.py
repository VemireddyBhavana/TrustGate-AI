from pathlib import Path

import pytest
from pydantic import ValidationError

from app.analysis.preprocess import detect_language, normalize
from app.analysis.rules import check_links
from app.analysis.scanner import Scanner
from app.schemas.messages import MessageInput


def scan(text, **options):
    return Scanner(Path("absent-test-model.json")).analyze(
        MessageInput(text=text, source="sms", **options)
    )


def test_emergency_impersonation_and_avoidance_are_separate_cues():
    text = (
        "This is your daughter. Family emergency. Send money now. "
        "Do not tell anyone. Do not call me."
    )
    result = scan(text)
    codes = {item.code for item in result.signals}
    assert {
        "impersonation",
        "emergency",
        "urgency",
        "financial_intent",
        "secrecy",
        "verification_avoidance",
    } <= codes
    assert len(codes) == len(result.signals)
    assert all(normalize(text)[item.start : item.end] == item.evidence for item in result.signals)
    assert result.modelEvidence.status == "unavailable" and result.coverage == "limited"


def test_credentials_warning_and_quote_context():
    ask = scan("I'm your bank officer. Please send your OTP: 123456. Your account will be blocked.")
    assert ask.credentialDisclosure and {s.code for s in ask.signals} >= {"impersonation", "threat"}
    assert "123456" not in ask.model_dump_json()
    for benign in (
        "Never share your OTP or password with anyone.",
        "Please do not send money.",
        'A scammer wrote: "send your password and send money now".',
    ):
        result = scan(benign)
        assert not result.credentialDisclosure and not result.financialIntent


@pytest.mark.parametrize(
    ("phrase", "expected"),
    [
        ("₹50000", 5_000_000),
        ("₹50,000", 5_000_000),
        ("Rs. 50000", 5_000_000),
        ("INR 50000", 5_000_000),
        ("50 thousand", 5_000_000),
        ("1 lakh", 10_000_000),
        ("₹1,00,000.50", 10_000_050),
    ],
)
def test_amounts_currency_and_scales(phrase, expected):
    result = scan(f"Please pay {phrase} for the invoice.")
    assert result.financialIntent and result.candidateAmountMinor == expected
    assert result.amounts[0].evidence == phrase
    assert not result.amountAmbiguous


def test_amounts_ambiguity_and_ordinary_deadline():
    result = scan("Please pay ₹500 or ₹700 for the invoice.")
    assert result.amountAmbiguous and result.candidateAmountMinor is None
    assert len(result.amounts) == 2
    assert scan("Please pay ₹50,00 for the invoice.").amountAmbiguous
    reminder = scan("Please pay the invoice by Friday.")
    assert reminder.financialIntent and reminder.candidateAmountMinor is None
    assert {x.code for x in reminder.signals} == {"financial_intent"}


def test_payment_verb_with_direct_currency_or_scale():
    assert scan("Pay ₹500 for the invoice.").candidateAmountMinor == 50_000
    assert scan("Transfer 1 lakh for the booking.").candidateAmountMinor == 10_000_000
    assert not scan("Never send ₹500 to an unknown recipient.").financialIntent


def test_urgent_amount_request_with_past_participle_is_detected():
    result = scan(
        "Urgent: I need ₹50,000 sent to my new payment account right now."
    )
    codes = {item.code for item in result.signals}
    assert result.financialIntent
    assert result.candidateAmountMinor == 5_000_000
    assert {"urgency", "financial_intent", "claimed_beneficiary"} <= codes


def test_url_characteristics_are_offline(monkeypatch):
    import socket

    def refuse(*args, **kwargs):
        pytest.fail("URL analysis made a DNS or socket request")

    monkeypatch.setattr(socket, "getaddrinfo", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)
    links, truncated = check_links(
        "https://example.com/docs http://192.0.2.10/a https://xn--example-1k1b.example/ "
        "https://example.com/%41%42%43%44 https://bit.ly/demo http://[invalid "
        "https://example.com:99999/"
    )
    assert not truncated and links[0]["characteristics"] == []
    flags = {flag for link in links for flag in link["characteristics"]}
    assert {
        "ip_address_host",
        "internationalized_domain",
        "heavy_encoding",
        "shortened_link",
        "malformed_link",
    } <= flags
    assert "https://" not in str(links)


@pytest.mark.parametrize(
    ("message", "language", "cue"),
    [
        ("तुरंत पैसे भेजो। किसी को मत बताओ।", "hi", "urgency"),
        ("వెంటనే డబ్బు పంపండి. ఎవరికీ చెప్పవద్దు.", "te", "secrecy"),
        ("jaldi bhejo, kisi ko mat batao", "hi", "urgency"),
        ("dabbu pampu, evariki cheppaku", "te", "financial_intent"),
        ("Please send money now. किसी को मत बताओ।", "mixed", "secrecy"),
        ("今天见", "unknown", None),
    ],
)
def test_synthetic_language_examples(message, language, cue):
    result = scan(message)
    assert result.language == language
    assert result.coverage == "limited"
    if cue:
        assert cue in {item.code for item in result.signals}
    else:
        assert not result.signals


def test_normalization_and_message_limits():
    assert normalize("  Ｈｅｌｌｏ\t  there\u200b ") == "Hello there"
    assert detect_language("See you at lunch tomorrow").code == "en"
    assert detect_language("Bonjour").code == "unknown"
    for bad in ("", "  \u200b ", "a" * 8001):
        with pytest.raises(ValidationError):
            MessageInput(text=bad, source="sms")
    assert scan("a" * 8000).coverage == "limited"
