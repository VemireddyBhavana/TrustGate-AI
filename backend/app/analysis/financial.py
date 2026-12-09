import hashlib
import json
from datetime import timedelta

RULE_VERSION = "phase5-financial-1"
SNAPSHOT_VERSION = 2
ASSESSMENT_MINUTES = 30
CONTEXT_ALERTS = {
    "urgency",
    "threat",
    "emergency",
    "emotional_pressure",
    "impersonation",
    "secrecy",
    "verification_avoidance",
    "suspicious_url",
    "claimed_beneficiary",
}
SNAPSHOT_FIELDS = (
    "version",
    "ownerId",
    "incidentId",
    "transactionId",
    "assessmentId",
    "assessmentVersion",
    "currency",
    "amountMinor",
    "beneficiaryId",
    "beneficiaryName",
    "recipientReference",
    "destinationVersion",
    "method",
    "purpose",
    "sourceIncidentId",
    "sourceAnalysisId",
    "sourceAnalysisVersion",
)


def canonical_digest(value) -> str:
    # Use the RFC 8785 array subset: bounded integers, Unicode strings and nulls.
    wire = json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(wire.encode("utf-8")).hexdigest()


def snapshot_digest(snapshot) -> str:
    if snapshot.keys() != set(SNAPSHOT_FIELDS):
        raise ValueError("Unexpected payment snapshot fields.")
    return canonical_digest([snapshot[field] for field in SNAPSHOT_FIELDS])


def mask_reference(reference: str) -> str:
    return f"sim-…{reference[-3:]}"


def inr_median(twice_minor: int | None) -> str | None:
    if twice_minor is None:
        return None
    whole, fraction = divmod(twice_minor * 5, 1000)
    return f"{whole}.{fraction:03d}" if fraction % 10 else f"{whole}.{fraction // 10:02d}"


def evaluate_payment(recipient, amount, history, source, now, config, *, newly_entered=False):
    findings = []

    def add(code, category, title, status, reason, severity="info", **evidence):
        findings.append(
            {
                "code": code,
                "category": category,
                "title": title,
                "status": status,
                "reason": reason,
                "severity": severity,
                "evidence": evidence,
                "method": "deterministic_rules",
                "ruleVersion": RULE_VERSION,
            }
        )

    tips = []
    if newly_entered:
        add(
            "new_recipient",
            "beneficiary",
            "Newly entered recipient",
            "detected",
            "This recipient was saved as part of this assessment.",
            "review",
        )
    if now - recipient["created_at"] < timedelta(days=config.finance_recent_recipient_days):
        add(
            "recent_recipient",
            "beneficiary",
            "Recently added recipient",
            "detected",
            "This recipient was added within the recent-recipient window.",
            "review",
            recentDays=config.finance_recent_recipient_days,
        )
    count = history["recipientCompletedCount"]
    add(
        "unfamiliar_recipient",
        "beneficiary",
        "Recipient familiarity",
        "insufficient_history" if not count else "not_detected",
        (
            "There are no eligible completions for this recipient destination."
            if not count
            else "This destination has prior completions. Verify the recipient independently."
        ),
        "review" if not count else "info",
        completedCount=count,
        destinationVersion=recipient["destination_version"],
    )
    if recipient["destination_version"] > 1 and not count:
        add(
            "changed_destination",
            "beneficiary",
            "Recipient destination changed",
            "detected",
            "Earlier destination history does not establish familiarity for this revision.",
            "review",
            destinationVersion=recipient["destination_version"],
        )

    median = history["medianTwiceMinor"]
    number = history["completedCount"]
    if median is None:
        add(
            "amount_baseline",
            "history",
            "Insufficient payment history",
            "insufficient_history",
            "At least five completed simulations are needed for an amount comparison.",
            "review",
            completedCount=number,
            minimumCount=5,
            days=90,
        )
    else:
        elevated = amount >= median and 2 * amount - median >= 1_000_000
        add(
            "unusual_amount",
            "history",
            "Amount compared with prior simulations",
            "detected" if elevated else "not_detected",
            (
                "The confirmed amount is at least twice the median and at least ₹5,000 higher."
                if elevated
                else "The confirmed amount stayed below this rule’s alert threshold."
            ),
            "review" if elevated else "info",
            completedCount=number,
            medianInr=inr_median(median),
            confirmedAmountMinor=amount,
        )

    velocity = history["recentRequestCount"]
    add(
        "request_velocity",
        "activity",
        "Recent request activity",
        "detected" if velocity >= config.finance_velocity_count else "not_detected",
        "This count measures recorded requests during the window, including cancelled requests.",
        "review" if velocity >= config.finance_velocity_count else "info",
        requestCount=velocity,
        recipientRequestCount=history["recipientRecentRequestCount"],
        windowMinutes=config.finance_velocity_minutes,
        threshold=config.finance_velocity_count,
    )
    for key, code, title in (
        ("exactDuplicateCount", "duplicate_request", "Same amount and recipient"),
        ("nearDuplicateCount", "near_duplicate_request", "Similar amount and same recipient"),
    ):
        matches = history[key]
        add(
            code,
            "activity",
            title,
            "detected" if matches else "not_detected",
            "The check counts recent non-cancelled requests for the same destination revision.",
            "review" if matches else "info",
            matchCount=matches,
            windowMinutes=config.finance_duplicate_minutes,
            toleranceMinor=0 if key == "exactDuplicateCount" else history["nearToleranceMinor"],
        )

    credential = False
    alerts = []
    model = {"status": "not_evaluated", "label": None}
    if source is None:
        add(
            "message_context",
            "message",
            "Message context",
            "not_evaluated",
            "Link an owned scan to evaluate message wording.",
            "review",
        )
        add(
            "credential_disclosure",
            "message",
            "Credential-disclosure check",
            "not_evaluated",
            "There is no linked message evidence for this check.",
            "review",
        )
    else:
        codes = {item["code"] for item in source["signals"]}
        model = {key: source["modelEvidence"].get(key) for key in ("status", "label", "version")}
        credential = source["credentialDisclosure"] or "credential_request" in codes
        add(
            "credential_disclosure",
            "security",
            "Credential-disclosure check",
            "detected" if credential else "not_detected",
            "A request for credentials blocks simulator request creation."
            if credential
            else "The supported wording checks found no credential request in the saved scan.",
            "restriction" if credential else "info",
        )
        alerts = sorted(codes & CONTEXT_ALERTS)
        add(
            "message_context",
            "message",
            "Saved message findings",
            "detected" if alerts or source["financialIntent"] else "not_detected",
            "These are the recorded Phase 4 wording indicators for the linked message.",
            "review" if alerts else "info",
            codes=alerts,
            financialIntent=source["financialIntent"],
            language=source["language"],
        )
        if source["language"] != "en":
            add(
                "message_coverage",
                "message",
                "Partial wording coverage",
                "inconclusive",
                "The linked scan ran selected language rules. Review the original wording.",
                "review",
            )
        if source.get("evidenceOrigin") == "audio_transcript":
            add(
                "transcript_source",
                "message",
                "Transcript-derived evidence",
                "inconclusive",
                "Speech recognition can mishear details. Verify the recording independently.",
                "review",
            )
        explicit = source["candidateAmountMinor"]
        if source["amountAmbiguous"]:
            add(
                "ambiguous_amount",
                "message",
                "Multiple or ambiguous message amounts",
                "inconclusive",
                "Confirm the intended amount independently.",
                "review",
                savedAmountsMinor=[a["amountMinor"] for a in source["amounts"]],
            )
        elif explicit is None:
            add(
                "message_amount",
                "message",
                "Message amount",
                "not_evaluated",
                "The linked scan has no single extracted INR amount to compare.",
                "review",
            )
        else:
            different = explicit != amount
            add(
                "amount_mismatch",
                "message",
                "Comparison with message amount",
                "detected" if different else "not_detected",
                (
                    "The confirmed amount differs from the saved message amount."
                    if different
                    else "The confirmed amount matches the saved INR amount."
                ),
                "review" if different else "info",
                extractedAmountMinor=explicit,
                confirmedAmountMinor=amount,
            )
        add(
            "message_recipient",
            "message",
            "Message recipient comparison",
            "not_evaluated",
            "The saved scan has no structured beneficiary identity to compare.",
        )

    if credential:
        tips.append("Keep OTPs, PINs and passwords private. Contact official support if needed.")
    if not count or recipient["destination_version"] > 1 or "claimed_beneficiary" in alerts:
        tips.append("Confirm the intended recipient through a channel you already trust.")
    if {"urgency", "emergency", "emotional_pressure", "secrecy"} & set(alerts):
        tips.append("Take time to call the person on a number you already know.")
    if {"impersonation", "threat", "verification_avoidance", "suspicious_url"} & set(alerts):
        tips.append("Use an official app or independently sourced number to verify the claim.")
    if history["exactDuplicateCount"] or history["nearDuplicateCount"]:
        tips.append("Check your simulator history before recording a separate request.")
    if any(
        item["code"] in {"amount_mismatch", "unusual_amount", "ambiguous_amount"}
        and item["status"] != "not_detected"
        for item in findings
    ):
        tips.append("Confirm the amount against the original invoice or another trusted source.")
    if not tips:
        tips.append("Verify the request independently before acting on it.")
    needs_review = any(
        item["severity"] == "review" and item["status"] != "not_detected" for item in findings
    )
    return {
        "ruleVersion": RULE_VERSION,
        "findings": findings,
        "recommendations": tips,
        "provisionalStatus": "restricted"
        if credential
        else "paused"
        if needs_review
        else "ready_for_review",
        "credentialRestricted": credential,
        "messageModel": model,
        "coverage": "limited"
        if source is None
        or median is None
        or source["language"] != "en"
        or source.get("evidenceOrigin") == "audio_transcript"
        or source["amountAmbiguous"]
        or source["candidateAmountMinor"] is None
        else "usable",
        "history": {
            **history,
            "medianInr": inr_median(median),
            "recipientMedianInr": inr_median(history["recipientMedianTwiceMinor"]),
        },
        "beneficiaryHistoryStatus": "prior_completed"
        if count
        else "newly_entered"
        if newly_entered
        else "unfamiliar",
    }
