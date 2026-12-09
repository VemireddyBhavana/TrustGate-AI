from typing import Literal

from pydantic import Field, field_validator

from app.analysis.preprocess import MAX_MESSAGE_CHARS, normalize
from app.schemas.accounts import StrictInput

MessageSource = Literal["sms", "whatsapp", "email"]


class MessageInput(StrictInput):
    source: MessageSource
    text: str = Field(min_length=1, max_length=MAX_MESSAGE_CHARS, repr=False)
    languageHint: Literal["auto", "en", "hi", "te"] = "auto"

    @field_validator("text")
    @classmethod
    def meaningful_text(cls, text):
        normalized = normalize(text)
        if not normalized or len(normalized) > MAX_MESSAGE_CHARS:
            raise ValueError("Enter a message within the character limit after normalization.")
        return normalized


class Indicator(StrictInput):
    code: str
    category: str
    title: str
    reason: str
    severity: Literal["info", "caution", "high"]
    source: Literal["rules", "offline_url"]
    language: str
    evidence: str = Field(max_length=160)
    start: int | None = None
    end: int | None = None
    ruleVersion: str


class ModelResult(StrictInput):
    status: Literal["available", "unavailable", "inconclusive", "not_evaluated"]
    version: str | None = None
    label: Literal["spam", "ham"] | None = None
    score: float | None = Field(default=None, ge=0, le=1)
    interpretation: str


class Amount(StrictInput):
    currency: Literal["INR"]
    amountMinor: int = Field(gt=0, le=10**14)
    evidence: str = Field(max_length=60)


class LinkEvidence(StrictInput):
    index: int = Field(ge=1, le=24)
    characteristics: list[str] = Field(max_length=10)


class Check(StrictInput):
    code: str
    status: Literal["detected", "clear", "missing", "unavailable", "inconclusive", "not_evaluated"]
    reason: str


class Recommendation(StrictInput):
    code: str
    text: str


class TextResult(StrictInput):
    score: None = None
    band: None = None
    coverage: Literal["usable", "limited"]
    language: Literal["en", "hi", "te", "mixed", "unknown"]
    detectedLanguages: list[Literal["en", "hi", "te"]]
    modelEvidence: ModelResult
    rulesetVersion: str
    signals: list[Indicator] = Field(max_length=16)
    checks: list[Check] = Field(max_length=8)
    financialIntent: bool
    credentialDisclosure: bool
    amounts: list[Amount] = Field(max_length=10)
    candidateAmountMinor: int | None
    amountAmbiguous: bool
    links: list[LinkEvidence] = Field(max_length=24)
    limitations: list[str] = Field(max_length=8)
    recommendations: list[Recommendation] = Field(max_length=8)
