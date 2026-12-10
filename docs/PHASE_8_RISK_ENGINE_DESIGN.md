# Phase 8 risk engine design

Implemented for the local prototype. The engine uses retained message, audio, financial and beneficiary records. The typed video adapter defines a normalization boundary for Phase 7. The current intake provides no video source and returns an unavailable observation. [Architecture](ARCHITECTURE.md) · [API](API_DESIGN.md) · [Database](DATABASE_DESIGN.md)

## Service boundaries

```mermaid
flowchart LR
    Sources["Owned saved analyses and payment snapshot"] --> Adapters["Versioned evidence adapters"]
    Adapters --> Coverage["Coverage, provenance and deduplication"]
    Coverage --> Policy["Deterministic risk and restriction rules"]
    Policy --> Record["Immutable risk assessment and audit event"]
    Record --> Views["Dashboard, incident detail and reports"]
    Record --> Explain["Local reason text and optional consented Gemini explanation"]
    Record --> Gate["Simulator checks current binding and independent verification"]
```

The request dependencies authenticate the account and protect browser writes. The application service resolves retained owner-scoped evidence and evaluates it inside an active-owner write transaction. The pure evaluator consumes typed observations and existing financial policy context. It produces a concern category, coverage, rule reasons, recommendations, and a separate simulator disposition. The same evidence and financial policy context under the same policy version reproduce the same decision. [Policy reference](RISK_POLICY_REFERENCE.md)

## Evidence and coverage

An observation has a stable `id`, `modality`, `code`, `category`, `status`, `severity`, a controlled `description` and optional `modelLabel`. Its `provenance` carries incident and analysis IDs, result version, observed timestamp, and rule or model revision. Adapters emit these fields from saved results and keep source references when observations agree or differ.

| Source | Normalization |
| --- | --- |
| Message classifier | Preserve actual English SMS label, model status and version. A ham label is present with `model_label` and gives zero reduction in warning or policy severity. Keep the producer's uncalibrated score in its model context. |
| Social engineering | Map observed credential requests, payment wording, pressure, impersonation, secrecy, verification avoidance and offline link signals to controlled codes. Preserve language and which checks ran. |
| Financial assessment and beneficiary | Lift deterministic rule findings for amount anomalies, ambiguity, changes to destination, familiarity, duplicates and velocity. Use the exact owner-scoped stored snapshot, integer paise, and eligible history for its destination version. Preserve `insufficient_history`. |
| Audio transcription and security | Distinguish recognized speech, no usable speech, unavailable transcription, language limitations, and completed wording checks. Map transcript-derived wording through the same adapter as text. Keep measured acoustic quality separate from wording and synthetic-voice status. |
| Video after Phase 7 | A trusted loader can map the versioned Phase 7 result into `VideoEvidenceInput` and call `video_evidence` with the saved provenance. Its track status, validated audio result, vision status, sampled face count, quality flag and experimental model revision map to independent observations. The current risk API accepts message/audio sources and reports video unavailable. |
| Validated synthetic media | Experimental status can be represented with a pinned revision and evaluation eligibility. It remains advisory and has zero policy influence. Phase 7 must validate the artifact and the source read contract before activating the adapter. |

Use distinct statuses for `detected`, `not_detected`, `model_label`, `missing`, `unavailable`, `not_evaluated`, `inconclusive`, `insufficient_history`, and `stale`. A negative finding requires an explicit supported check. An empty legacy finding list establishes no negative coverage. Unknown input language yields inconclusive wording negatives. An unrecognized saved schema version is rejected. A missing optional modality contributes no discount.

Deduplicate the same observation by canonical category and provenance. A credential finding lifted from both a transcript and its linked financial assessment, or a video transcript and the video's attached audio finding, counts once and retains both references. Distinct modalities corroborate only when their sources are independent. Correlated flags such as urgency and an emergency phrase stay in one pressure group for banding. Conflicts remain visible and the policy uses the strongest supported restriction. Truncate any display list independently of mandatory guard evaluation.

## Decision policy

The policy uses ordinal concern categories and stable reason codes from `phase8-categorical-1`. It has no numeric score. The retained Phase 5 decision and any prior restriction for the same financial context constrain the new simulator disposition. [Policy reference](RISK_POLICY_REFERENCE.md)

| Precedence | Condition and result |
| --- | --- |
| 1. Credential restriction | Any detected credential disclosure request in eligible trusted evidence yields `restricted` regardless of language coverage, classifier outcome, or optional media. Preserve existing Phase 5 guards and their audit behavior. |
| 2. Bound evidence required | Missing, stale, invalid, or conflicting required payment context, changed binding, or a previously paused or denied verification keeps the simulator paused or restricted according to existing policy. Errors in mandatory policy evaluation fail closed. Optional decoder/model failures affect evidence coverage. |
| 3. Warnings | Use observed policy groups, such as an unusual amount with a changed destination, to select a concern category and publish ordered rule codes. Use `insufficient_evidence` when supported checks cannot establish coverage. |
| 4. Review eligibility | A fresh eligible assessment may return `ready_for_review` only if existing simulator policy permits it. A risk assessment cannot confirm a contact, authorize a transfer or complete a simulated payment. The approved Phase 9 process must independently verify and bind review to the immutable payment snapshot. |

The simulator enforces the strongest disposition for its exact financial assessment. A SHA-256 binding identifies the owner, financial result version, beneficiary and destination versions, amount, currency, method, purpose and original validity deadline. The simulator rechecks retained source result IDs and versions in the owner-fenced write transaction. New restrictive evidence can pause a previously reviewable simulator request in the same transaction that records the evidence, with an audit event and unchanged payment snapshot.

## API and storage

| Contract under `/api/v1` | Behavior |
| --- | --- |
| `POST /risk/assessments` | Owner write with exact Origin/CSRF and `Idempotency-Key`. The subject is `incidentId` or `financialAssessmentId`, with up to three `supportingIncidentIds`. Mandatory financial links resolve from stored evidence. Return `201`, or `200` on identical replay. |
| `GET /risk/assessments/{id}` | Owner-scoped retained snapshot with `concern`, coverage, provenance, decision reasons, optional simulator disposition, policy/normalization versions, `createdAt` and `expiresAt`. |
| History, report and availability | Owner-filtered history, saved JSON report, financial evidence options and runtime availability. The dashboard aggregates retained records per owner. Advisory incidents carry no simulator disposition. [Full routes](API_DESIGN.md#phase-8-combined-risk-endpoints) |

Use `409` for conflicting idempotency reuse or stale payment context, `422` for invalid input shape, `429` for rate limit, and `503` when required persistence or evaluation is unavailable. Check repeat keys before new work. Use a request fingerprint over allowed normalized request intent and bind the result separately to the authoritative source versions and payment snapshot. Retry transient MongoDB transaction failures through the driver and use the owner/key uniqueness constraint to resolve ambiguous commits. Reject attempts to inject evidence through the API schema.

MongoDB stores immutable `risk_assessments` with normalized observations, protected source references and rules under `result`. It indexes owner/key uniqueness, owner and subject history, payment disposition lookup and `purge_at` TTL deletion. The owner-facing record is retained until its history cutoff. Its earlier `expires_at` gates action eligibility. Required audits and assessment persistence commit together, with a stable correlation identifier. [Collection and indexes](DATABASE_DESIGN.md#risk_assessments)

## Explanation and verification

- Render predefined local reason text from matched rules, evidence provenance and gaps. Show which checks ran and why a restriction applied. Reports label classifier output, deterministic findings, measurement quality and experimental media output. Use independent verification wording for users seeing few indicators.
- Gemini may restate approved codes and limitations with explicit consent, a server-selected topic, bounded data and schema validation. Keep raw message text, transcripts, media, account identifiers, beneficiary details and payment amounts outside the provider request. The evaluator and the simulator never consume the generated text. Provider unavailability leaves the local explanation working.
- Unit-test positive findings versus explicit negative findings versus every missing state, unsupported languages, stale references, duplicate and conflicting evidence, deterministic ordering, approved threshold boundaries, credential precedence and media-disabled evaluation.
- Integration-test owner isolation on every read and related source, exact Origin and CSRF, server-side binding, destination changes, expiry, version conflicts, idempotency and shared transaction/audit behavior under retries and concurrency. Test MongoDB unavailability, late evidence, and the preserved Phase 5 restriction and pause paths.
- Exercise API and dashboard/report rendering with seeded synthetic test fixtures through the actual app. Confirm real stored evidence controls output, no provider path influences disposition, and absent models leave optional gaps. Before adopting experimental contributions, review held-out results by language, artifact and modality, and record false positives, false negatives, coverage and abstentions with consented or licensed inputs.

The Phase 7 developer can add an owned versioned video loader after the media isolation gates pass. Phase 9 can read the same immutable payment and evidence bindings after approval of its independent verification workflow. [Phase 7 handoff](PHASE_7_INTEGRATION_CONTRACT.md) · [Phase 9 contract](PHASE_9_INTEGRATION_CONTRACT.md)
