# Phase 8 risk engine design

Proposed for owner review. Phase 8 implementation is pending. This design uses the current message, audio, financial and beneficiary records and the proposed Phase 7 video result. Text and financial assessment work with all media flags off. [Architecture](ARCHITECTURE.md) · [API](API_DESIGN.md) · [Database](DATABASE_DESIGN.md)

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

An application service authenticates the account, loads retained evidence, validates links, and invokes a pure evaluator. The evaluator takes normalized facts, a ruleset/versioned threshold configuration and an explicit evaluation time. It produces reason codes, coverage, a warning band if supported, and a distinct simulator disposition. The same inputs, ordering rules and policy version reproduce the same result. MongoDB persistence and audit sit in the application layer. Every source read uses an owner predicate, including nested result joins.

## Evidence and coverage

An observation has `modality`, `checkCode`, `status`, `reasonCode`, `sourceIncidentId`, `sourceAnalysisId`, `sourceResultVersion`, and producer identity such as a ruleset or model artifact revision. Retain the observation time, relevant source expiry, bounded structured values and a canonical group key for deduplication. Keep trace references to observations that support, repeat, or disagree with one another. Only versioned adapters populate these fields from persisted typed results.

| Source | Normalization |
| --- | --- |
| Message classifier | Preserve actual English SMS label, model status and version. A ham label is present with `model_label` and gives zero reduction in warning or policy severity. Keep the producer's uncalibrated score in its model context. |
| Social engineering | Map observed credential requests, payment wording, pressure, impersonation, secrecy, verification avoidance and offline link signals to controlled codes. Preserve language and which checks ran. |
| Financial assessment and beneficiary | Lift deterministic rule findings for amount anomalies, ambiguity, changes to destination, familiarity, duplicates and velocity. Use the exact owner-scoped stored snapshot, integer paise, and eligible history for its destination version. Preserve `insufficient_history`. |
| Audio transcription and security | Distinguish recognized speech, no usable speech, unavailable transcription, language limitations, and completed wording checks. Map transcript-derived wording through the same adapter as text. Keep measured acoustic quality separate from wording and synthetic-voice status. |
| Video after Phase 7 | Read the typed video result. Map its extracted audio and wording once, with shared provenance, and record sampled visual findings and independent visual coverage. Preserve `no_audio`, failed decoding and unsupported vision separately. |
| Validated synthetic media | Keep artifact revision, method, coverage and evaluation eligibility. Display a supported experimental indicator with its limits. Allow advisory escalation only after independent model validation and policy approval. It has no financial authorization authority. |

Use distinct statuses for `detected`, `not_detected`, `model_label`, `missing`, `unavailable`, `not_evaluated`, `inconclusive`, `insufficient_history`, `stale`, and `not_applicable`. A negative finding requires explicit evidence that the supported check ran. An empty legacy finding list cannot establish negative coverage. A missing optional modality contributes no risk discount and does not prevent a text/finance result. A required gap yields limited coverage and may keep the payment paused. Map unknown schema versions or unrecognized check codes to unsupported coverage and prevent any policy downgrade.

Deduplicate the same observation by canonical category and provenance. A credential finding lifted from both a transcript and its linked financial assessment, or a video transcript and the video's attached audio finding, counts once and retains both references. Distinct modalities corroborate only when their sources are independent. Correlated flags such as urgency and an emergency phrase stay in one pressure group for banding. Conflicts remain visible and the policy uses the strongest supported restriction. Truncate any display list independently of mandatory guard evaluation.

## Decision policy

Apply the rules in order with stable reason codes and deterministic tie-breaking. Use a reviewed, versioned rule table for independent signal groups, severity and thresholds. Initial shadow evaluation can use ordinal caution levels. Leave the existing combined `score` null until an approved, validated deterministic scale is needed. Any future points are policy points with a documented mapping and held-out validation. Never present them as the probability of fraud.

| Precedence | Condition and result |
| --- | --- |
| 1. Credential restriction | Any detected credential disclosure request in eligible trusted evidence yields `restricted` regardless of language coverage, classifier outcome, or optional media. Preserve existing Phase 5 guards and their audit behavior. |
| 2. Bound evidence required | Missing, stale, invalid, or conflicting required payment context, changed binding, or a previously paused or denied verification keeps the simulator paused or restricted according to existing policy. Errors in mandatory policy evaluation fail closed. Optional decoder/model failures affect evidence coverage. |
| 3. Warnings | Use observed policy rule groups, such as an observed unusual amount with a changed destination, to select a review band and a reason. Publish ordered matched rule codes. Use `unassessed` when coverage cannot support banding. A low band signals that few configured warnings were observed within evaluated coverage. |
| 4. Review eligibility | A fresh eligible assessment may return `ready_for_review` only if existing simulator policy permits it. A risk assessment cannot confirm a contact, authorize a transfer or complete a simulated payment. The approved Phase 9 process must independently verify and bind review to the immutable payment snapshot. |

Before enforcing the new evaluation in simulator writes, compare it with Phase 5 on the same owned snapshots and investigate any weaker result. In the first integration, preserve the more restrictive existing disposition. Use a versioned binding that includes exact assessment and source versions, destination version, amount, currency, expiry and policy digest. Recheck binding and owner/session state within the write transaction and use atomic expected-version predicates on competing state changes. A late analyzer result produces a new evaluation, with re-review if relevant, and never changes an existing assessment silently.

## Proposed API and storage

| Contract under `/api/v1` | Behavior |
| --- | --- |
| `POST /risk/assessments` | Owner write with exact Origin/CSRF and `Idempotency-Key`. Use either `{incidentId}` for advisory incident context or `{financialAssessmentId}` for simulator review. Load accepted sources from the server's saved links and exclude arbitrary client findings, weights, model output and payment details. Return `201 RiskAssessment`, or `200` for an identical replay. |
| `GET /risk/assessments/{id}` | Owner-scoped retained snapshot, `Cache-Control: no-store`. Return `404` for unknown, foreign or expired IDs. Expose typed coverage, bounded evidence references, reasons, `band`, advisory or simulator `disposition`, `policyVersion`, `normalizationVersion`, `evaluatedAt` and `expiresAt`. |
| Existing incident and dashboard reads | Add an optional compact risk summary with explicit unassessed state. Use latest eligible risk result per incident with owner-scoped aggregation. Preserve current producer reports and counts. The incident context flow carries no simulator disposition. |

Use `409` for conflicting idempotency reuse or stale payment context, `422` for invalid input shape, `429` for rate limit, and `503` when required persistence or evaluation is unavailable. Check repeat keys before new work. Use a request fingerprint over allowed normalized request intent and bind the result separately to the authoritative source versions and payment snapshot. Retry transient MongoDB transaction failures through the driver and use the owner/key uniqueness constraint to resolve ambiguous commits. Reject attempts to inject evidence through the API schema.

Proposed additive collection `risk_assessments` has `_id`, `owner_id`, `subject_kind`, `subject_id`, `idempotency_key_digest`, `request_fingerprint`, `schema_version`, `policy_version`, `policy_digest`, `normalization_version`, `evaluated_at`, `expires_at`, `purge_at`, `source_refs`, `binding_digest`, normalized observations, required gaps, ordered matched rule codes, band and disposition. Use a unique index on owner and idempotency digest, an owner/subject/evaluation time index, and a TTL index on `purge_at`. Enforce expiry on reads because TTL removal is asynchronous. Match retention to source policy and keep financial action eligibility within the original assessment and safety cutoff. Commit the immutable assessment and minimal audit outcome together. Old incident records remain readable and only stored evidence that their adapter can establish is normalized.

## Explanation and verification

- Render predefined local reason text from matched rules, evidence provenance and gaps. Show which checks ran and why a restriction applied. Reports label classifier output, deterministic findings, measurement quality and experimental media output. Use independent verification wording for users seeing few indicators.
- Gemini may restate approved codes and limitations with explicit consent, a server-selected topic, bounded data and schema validation. Keep raw message text, transcripts, media, account identifiers, beneficiary details and payment amounts outside the provider request. The evaluator and the simulator never consume the generated text. Provider unavailability leaves the local explanation working.
- Unit-test positive findings versus explicit negative findings versus every missing state, unsupported languages, stale references, duplicate and conflicting evidence, deterministic ordering, approved threshold boundaries, credential precedence and media-disabled evaluation.
- Integration-test owner isolation on every read and related source, exact Origin and CSRF, server-side binding, destination changes, expiry, version conflicts, idempotency and shared transaction/audit behavior under retries and concurrency. Test MongoDB unavailability, late evidence, and the preserved Phase 5 restriction and pause paths.
- Exercise API and dashboard/report rendering with seeded synthetic test fixtures through the actual app. Confirm real stored evidence controls output, no provider path influences disposition, and absent models leave optional gaps. Before adopting experimental contributions, review held-out results by language, artifact and modality, and record false positives, false negatives, coverage and abstentions with consented or licensed inputs.

After approval, implement the text and financial adapters and run shadow comparisons first. Wire read-only risk summaries, then adopt only the reviewed simulator rules. Add audio and video evidence adapters after their contracts are verified. Review any future numeric policy scale, experimental thresholds and simulator enforcement separately. [Phase 7 handoff](PHASE_7_INTEGRATION_CONTRACT.md)
