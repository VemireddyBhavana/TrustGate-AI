from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints, model_validator

from app.schemas.accounts import StrictInput
from app.schemas.audio import AudioAnalysisResult
from app.schemas.financial import AmountMinor, Identifier, Method, Purpose

Status = Literal[
    "detected",
    "not_detected",
    "missing",
    "unavailable",
    "not_evaluated",
    "inconclusive",
    "insufficient_history",
    "stale",
    "model_label",
]
Modality = Literal["message", "audio", "financial", "beneficiary", "video"]
Category = Literal[
    "pressure",
    "identity",
    "isolation",
    "payment",
    "credential",
    "link",
    "recipient",
    "amount",
    "activity",
    "coverage",
    "quality",
    "model",
]
Concern = Literal[
    "insufficient_evidence",
    "lower_observed_concern",
    "elevated_concern",
    "high_concern",
    "restricted",
]
Disposition = Literal["paused", "restricted", "ready_for_review"]
Code = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{0,63}$")]


class RiskInput(StrictInput):
    incidentId: Identifier | None = None
    financialAssessmentId: Identifier | None = None
    supportingIncidentIds: list[Identifier] = Field(default_factory=list, max_length=3)

    @model_validator(mode="after")
    def validate_selection(self):
        if (self.incidentId is None) == (self.financialAssessmentId is None):
            raise ValueError("Select an incident or financial assessment as the subject.")
        support = self.supportingIncidentIds
        if len(support) != len(set(support)) or self.incidentId in support:
            raise ValueError("Select each supporting incident once.")
        return self


class RiskExplanationInput(StrictInput):
    consent: bool = Field(strict=True)
    language: Literal["en", "hi", "te"] = "en"


class Provenance(BaseModel):
    incidentId: Identifier
    analysisId: Identifier
    version: int = Field(ge=1)
    producerVersion: str = Field(min_length=1, max_length=100)
    observedAt: datetime


class Observation(BaseModel):
    id: str = Field(min_length=24, max_length=24)
    modality: Modality
    code: Code
    category: Category
    status: Status
    severity: Literal["info", "caution", "high", "restriction"]
    description: str = Field(max_length=180)
    provenance: Provenance | None = None
    modelLabel: Literal["ham", "spam"] | None = None


class VideoEvidenceInput(StrictInput):
    """Internal Phase 7 adapter input assembled from a verified saved result."""

    audio: AudioAnalysisResult | None = None
    trackStatus: Literal["available", "missing", "inconclusive", "unavailable"]
    visionStatus: Literal["available", "inconclusive", "unavailable", "not_evaluated"]
    facesObserved: int | None = Field(default=None, ge=0, le=1000)
    lowQuality: bool | None = None
    syntheticStatus: Literal[
        "detected", "not_detected", "inconclusive", "unavailable", "not_evaluated"
    ] = "unavailable"
    syntheticModelRevision: str | None = Field(default=None, max_length=100)

    @model_validator(mode="after")
    def validate_observed_outputs(self):
        if self.audio is not None and self.trackStatus != "available":
            raise ValueError("A processed audio track requires available track evidence.")
        if self.facesObserved is not None and self.visionStatus != "available":
            raise ValueError("A sampled face count requires available vision evidence.")
        if self.syntheticStatus in {"detected", "not_detected"} and not self.syntheticModelRevision:
            raise ValueError("An evaluated synthetic result requires an approved model revision.")
        return self


class RiskPayment(BaseModel):
    assessmentId: Identifier
    assessmentVersion: int = Field(ge=1)
    beneficiaryId: Identifier
    beneficiaryVersion: int = Field(ge=1)
    destinationVersion: int = Field(ge=1)
    amountMinor: AmountMinor
    currency: Literal["INR"]
    method: Method
    purpose: Purpose
    validUntil: datetime


class RiskDecision(BaseModel):
    concern: Concern
    coverage: Literal["usable", "limited"]
    disposition: Disposition | None = None
    independentVerification: Literal["recommended", "required"]
    appliedRules: list[Code]
    missingEvidence: list[Code]
    contradictions: list[Code]
    recommendations: list[str]
