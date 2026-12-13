from dataclasses import dataclass

from app.analysis.financial import canonical_digest
from app.schemas.risk import (
    Category,
    Modality,
    Observation,
    Provenance,
    RiskDecision,
    VideoEvidenceInput,
)

POLICY_VERSION = "phase8-categorical-1"
NORMALIZATION_VERSION = "phase8-evidence-1"

WORDING: dict[str, tuple[Category, str]] = {
    "urgency": ("pressure", "The wording pressures the recipient to act quickly."),
    "threat": ("pressure", "The wording threatens a negative consequence."),
    "emergency": ("pressure", "The wording claims an emergency."),
    "emotional_pressure": ("pressure", "The wording applies emotional pressure."),
    "impersonation": ("identity", "The wording claims a familiar identity or authority."),
    "claimed_beneficiary": ("recipient", "The wording describes a different payment destination."),
    "secrecy": ("isolation", "The wording asks the recipient to keep the request secret."),
    "verification_avoidance": ("isolation", "The wording discourages independent verification."),
    "financial_intent": ("payment", "The wording asks about money or a payment."),
    "credential_disclosure": ("credential", "The check looks for requests to share credentials."),
    "suspicious_url": ("link", "The offline check looks for suspicious URL characteristics."),
}

FINANCIAL: dict[str, tuple[Category, str]] = {
    "new_recipient": ("recipient", "The recipient was entered for this assessment."),
    "recent_recipient": ("recipient", "The recipient was added recently."),
    "unfamiliar_recipient": (
        "recipient",
        "Familiarity uses prior simulations for this destination version.",
    ),
    "changed_destination": ("recipient", "The beneficiary's destination version has changed."),
    "amount_baseline": ("amount", "The amount comparison requires eligible simulator history."),
    "unusual_amount": ("amount", "The check compares this amount with eligible simulator history."),
    "amount_mismatch": ("amount", "The check compares the saved wording with the assessed amount."),
    "ambiguous_amount": ("amount", "The linked evidence contains multiple or unclear amounts."),
    "message_amount": ("amount", "The linked evidence did not supply a single amount to compare."),
    "duplicate_request": (
        "activity",
        "The check looks for repeated requests for the same destination.",
    ),
    "near_duplicate_request": (
        "activity",
        "The check looks for similar requests for the same destination.",
    ),
    "request_velocity": ("activity", "The check measures recent simulator request activity."),
    "message_context": ("coverage", "The financial producer checks the linked wording context."),
    "message_coverage": ("coverage", "The text rules have limited language coverage."),
    "transcript_source": ("coverage", "Speech recognition may mishear wording or payment details."),
    "message_recipient": ("coverage", "The linked wording cannot establish a recipient identity."),
}

CHECK_CODES = {
    "financial_intent": "financial_intent",
    "credential_disclosure": "credential_disclosure",
    "offline_links": "suspicious_url",
}
QUALITY = {
    "silent_or_very_quiet": "The recording is silent or too quiet for reliable interpretation.",
    "mostly_quiet": "Much of the recording is quiet.",
    "clipping": "Parts of the recording may be distorted.",
}
GAPS = {"missing", "unavailable", "not_evaluated", "inconclusive", "insufficient_history", "stale"}
WARNING_GROUPS = {"pressure", "identity", "isolation", "link", "recipient", "amount", "activity"}


@dataclass(frozen=True)
class Adapter:
    modality: Modality
    source: Provenance | None = None

    def item(self, code, category, status, description, *, severity="info", label=None):
        version = self.source.analysisId if self.source else self.modality
        return Observation(
            id=canonical_digest([version, self.modality, code, status])[:24],
            modality=self.modality,
            code=code,
            category=category,
            status=status,
            severity=severity,
            description=description,
            provenance=self.source,
            modelLabel=label,
        )


def wording_evidence(adapter, result):
    observations = {}
    for finding in result["signals"]:
        code = finding["code"]
        if code == "credential_request":
            code = "credential_disclosure"
        if code in WORDING:
            group, description = WORDING[code]
            severity = "restriction" if code == "credential_disclosure" else finding["severity"]
            observations[code] = adapter.item(
                code, group, "detected", description, severity=severity
            )
    for key in ("credentialDisclosure", "financialIntent"):
        code = "credential_disclosure" if key == "credentialDisclosure" else "financial_intent"
        if result[key] and code not in observations:
            group, description = WORDING[code]
            observations[code] = adapter.item(
                code,
                group,
                "detected",
                description,
                severity="restriction" if key == "credentialDisclosure" else "info",
            )
    for check in result["checks"]:
        code = CHECK_CODES.get(check["code"])
        if code and code not in observations:
            group, description = WORDING[code]
            status = "not_detected" if check["status"] == "clear" else check["status"]
            if (
                status == "not_detected"
                and code != "suspicious_url"
                and result["language"] == "unknown"
            ):
                status = "inconclusive"
            observations[code] = adapter.item(code, group, status, description)
    if adapter.modality == "message":
        model = result["modelEvidence"]
        label = model.get("label") if model["status"] == "available" else None
        version = model.get("version")
        producer = adapter
        if version and adapter.source:
            producer = Adapter(
                "message", adapter.source.model_copy(update={"producerVersion": version})
            )
        observations["sms_classifier"] = producer.item(
            "sms_classifier",
            "model",
            "model_label" if label else capability_status(model["status"], ready="inconclusive"),
            "The English SMS classifier provides spam-label context only.",
            label=label,
        )
    return list(observations.values())


def capability_status(status, *, ready):
    if status == "available":
        return ready
    if status in {"inconclusive", "not_evaluated", "unavailable"}:
        return status
    return "inconclusive"


def audio_evidence(adapter, result):
    transcript = result["transcription"]
    producer = adapter
    if adapter.source and transcript.get("modelRevision"):
        producer = Adapter(
            adapter.modality,
            adapter.source.model_copy(update={"producerVersion": transcript["modelRevision"]}),
        )
    observations = [
        producer.item(
            "transcription",
            "coverage",
            capability_status(transcript["status"], ready="detected"),
            "Speech recognition can mishear words, amounts and names.",
        ),
        adapter.item(
            "synthetic_voice",
            "model",
            "unavailable",
            "No validated synthetic-voice detector is configured.",
        ),
    ]
    for finding in result["qualityFindings"]:
        if finding in QUALITY:
            observations.append(adapter.item(finding, "quality", "detected", QUALITY[finding]))
    if result.get("textAnalysis") and transcript["status"] == "available":
        observations.extend(wording_evidence(adapter, result["textAnalysis"]))
    return observations


def financial_evidence(adapter, result):
    observations = []
    for finding in result["findings"]:
        code = finding["code"]
        if code == "credential_disclosure":
            group, description = WORDING[code]
        elif code in FINANCIAL:
            group, description = FINANCIAL[code]
        else:
            continue
        severity = {"review": "caution", "restriction": "restriction"}.get(
            finding["severity"], "info"
        )
        observations.append(
            adapter.item(code, group, finding["status"], description, severity=severity)
        )
    if result["credentialRestricted"] and not any(
        item.code == "credential_disclosure" and item.status == "detected" for item in observations
    ):
        observations.append(
            adapter.item(
                "credential_disclosure",
                "credential",
                "detected",
                WORDING["credential_disclosure"][1],
                severity="restriction",
            )
        )
    return observations


def beneficiary_evidence(adapter, current):
    return adapter.item(
        "beneficiary_binding",
        "recipient",
        "not_detected" if current else "stale",
        "The check compares the active beneficiary and destination versions with the assessment.",
    )


def video_evidence(adapter: Adapter, result: VideoEvidenceInput | None) -> list[Observation]:
    if result is None:
        return [
            adapter.item(
                "video_evidence",
                "coverage",
                "unavailable",
                "Video analysis and experimental synthetic-video checks are unavailable.",
            )
        ]
    if result.visionStatus == "available":
        faces = (
            "inconclusive"
            if result.facesObserved is None
            else "detected"
            if result.facesObserved > 0
            else "not_detected"
        )
    else:
        faces = result.visionStatus
    model = adapter
    if adapter.source and result.syntheticModelRevision:
        model = Adapter(
            "video",
            adapter.source.model_copy(
                update={"producerVersion": result.syntheticModelRevision},
            ),
        )
    items = [
        adapter.item("video_faces", "quality", faces, "Face sampling does not establish identity."),
        model.item(
            "synthetic_video",
            "model",
            result.syntheticStatus,
            "Experimental synthetic-media evidence has no payment authority.",
        ),
    ]
    if result.lowQuality is not None:
        items.append(
            adapter.item(
                "video_quality",
                "quality",
                "detected" if result.lowQuality else "not_detected",
                "The video passed through the configured quality checks.",
            )
        )
    if result.audio is not None:
        items.extend(audio_evidence(adapter, result.audio.model_dump()))
    else:
        items.append(
            adapter.item(
                "video_audio_track",
                "coverage",
                "not_evaluated" if result.trackStatus == "available" else result.trackStatus,
                "No transcript-derived audio findings were available for this video.",
            )
        )
    return items


def decide(
    observations, *, financial_status=None, binding_current=False, existing_disposition=None
):
    positives = [item for item in observations if item.status == "detected"]
    confirmed_checks = {item.code for item in observations if item.status == "not_detected"}
    positive_codes = {item.code for item in positives}
    groups = {item.category for item in positives if item.category in WARNING_GROUPS}
    if any(
        item.code == "unfamiliar_recipient" and item.status == "insufficient_history"
        for item in observations
    ):
        groups.add("recipient")
    gaps = sorted({item.code for item in observations if item.status in GAPS})
    contradictions = sorted(positive_codes & confirmed_checks)
    if groups and any(item.modelLabel == "ham" for item in observations):
        contradictions.append("classifier_rule_divergence")
    rules = []
    credential = "credential_disclosure" in positive_codes or financial_status == "restricted"
    has_core_check = bool(
        positive_codes & WORDING.keys()
        or confirmed_checks & {"financial_intent", "credential_disclosure"}
        or (financial_status and binding_current)
    )
    if credential:
        concern = "restricted"
        rules.append("credential_guard")
    elif {"isolation", "pressure"} <= groups or (
        len(groups) >= 2
        and ("financial_intent" in positive_codes or financial_status or "identity" in groups)
    ):
        concern = "high_concern"
        rules.append("combined_warning_groups")
    elif groups:
        concern = "elevated_concern"
        rules.append("observed_warning_group")
    elif has_core_check:
        concern = "lower_observed_concern"
        rules.append("limited_observed_warnings")
    else:
        concern = "insufficient_evidence"
        rules.append("insufficient_supported_checks")

    disposition = None
    if financial_status:
        if credential:
            disposition = "restricted"
        elif not binding_current:
            disposition = "paused"
            rules.append("binding_reassessment_required")
        elif financial_status == "paused" or concern in {"high_concern", "insufficient_evidence"}:
            disposition = "paused"
            rules.append("simulation_review_required")
        else:
            disposition = "ready_for_review"
            rules.append("manual_review_only")
        if existing_disposition == "restricted" and disposition != "restricted":
            disposition = "restricted"
            rules.append("prior_binding_restriction")
        elif existing_disposition == "paused" and disposition == "ready_for_review":
            disposition = "paused"
            rules.append("prior_binding_restriction")

    recommendations = ["Verify unexpected requests independently using a trusted channel."]
    if credential:
        recommendations.insert(
            0, "Keep OTPs, PINs and passwords private. Do not proceed with this request."
        )
    if "link" in groups:
        recommendations.append("Use a known official website or app to check the link's claim.")
    if groups & {"amount", "recipient", "activity"}:
        recommendations.append(
            "Confirm the exact amount and recipient before recording a simulated request."
        )
    return RiskDecision(
        concern=concern,
        coverage="usable"
        if has_core_check
        and (
            "credential_disclosure" in positive_codes or "credential_disclosure" in confirmed_checks
        )
        else "limited",
        disposition=disposition,
        independentVerification=(
            "required"
            if credential or concern == "high_concern" or disposition in {"paused", "restricted"}
            else "recommended"
        ),
        appliedRules=rules,
        missingEvidence=gaps,
        contradictions=contradictions,
        recommendations=recommendations,
    )
