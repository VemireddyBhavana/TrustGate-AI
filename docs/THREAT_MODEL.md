# Threat model

## Phase 8 evidence aggregation

Cross-account evidence substitution or lookup uses guessed incident, payment, report or cursor IDs. Every source join and read carries the authenticated owner's predicate. The API provides a common unavailable response for missing and foreign IDs. Cursors bind owner and concern filter.

Tampered or repeated requests may try to add findings, override the concern, inflate repeated wording, reuse a request key with different sources, or apply an earlier decision to another beneficiary or amount. The API accepts bounded IDs only, reserves an owner-scoped request key, deduplicates related warning categories and evaluates policy from immutable stored context. Rechecking binding and source versions during simulator writes and sharing the owner fence protect against concurrent changes.

The external explanation channel receives allowlisted finding codes, severity/source labels and bounded coverage. Model output is schema-validated and rendered as text. It has no route into the evaluator or simulator. Logs and report projections omit raw message, transcript, uploaded media and provider secrets.

The assistant treats user text, stored evidence and provider output as untrusted. The browser sends the question to the first-party API, which maps known topics to a finite set before an external request. Reports render saved text as React text and fetch details through an owner-authenticated read endpoint. Printable exports omit evidence excerpts and transcripts to reduce inadvertent disclosure.

## Phase 5 financial threats

An impersonator can ask an owner to substitute a destination, change the amount, or repeat a payment. Owner-scoped records, exact paise, explicit confirmation, current destination versions, short validity and scoped replay keys reduce accidental reuse and substitution. A persisted ham prediction carries no authorization. Partial wording, unavailable history, and unstructured recipient claims limit what the app can infer. An attacker with write access to both the snapshot and its hash could replace both, so database privileges, state predicates, access controls and minimal audit records remain security boundaries. The simulator always needs the owner to confirm real-world requests independently.

## Phase 4 residual risks

The message scanner protects history with owner predicates, signed cursors and safe `404` responses. Matched evidence is bounded and rendered as React text. Online URL access, arbitrary model executables, and full raw message storage are outside the implemented scanner. CPU slots, body caps, owner limits, checksummed JSON and database validation protect the processing path. A workstation user able to modify both the model and checksum remains a trusted-host risk. Other residual risks include adversarial wording, script ambiguity, limited rule dictionaries, and false negatives from applying a historical spam model to unfamiliar messages.

## Phase 3 authentication mitigation status

The local prototype exercises account-takeover controls through salted Argon2id, a dummy comparison for missing accounts, short signed access credentials, revocable sessions, session-bound CSRF, and persisted attempt limits. Registration duplicate responses can disclose whether a demo identifier is taken. Public registration would require revisiting that policy and adding identity proof. A stolen currently valid session is still usable until expiry or detection, and tokens from a verified replay revoke only the affected session. Workstation or signing-key compromise remains an operator recovery concern.

Owner-scoped profile and session checks, authorization denial auditing, and reauthentication were verified. The application recognizes email identifiers without claiming ownership. MongoDB audit access and retention provide operational traceability. A database administrator with sufficient privileges can alter ordinary audit rows. Production key rotation, centralized audit protection, and physical account purge remain future work.

Scope includes the browser, API, analysis pipeline, MongoDB, contact channel, and simulated decision state. Some surfaces apply only if optional media or live notifications are enabled. The examples describe what can go wrong and the defenses to verify in a controlled environment.

## Assets, actors, and boundaries

| Protected asset | Why it matters |
| --- | --- |
| Password hashes, session state, signing and encryption keys | Compromise can allow impersonation or expose private information. |
| Contact channels, consent, and request capabilities | A verification must come from the channel enrolled independently before a suspicious event. |
| Incident, analysis, and media data | Records can contain patterns about a user's finances and personal relationships. |
| Simulated payment snapshot and decision | Amount, recipient, and verification state must stay consistent for the demonstration to be credible. |
| Audit trail and timestamps | A trustworthy history lets users and operators understand decisions and disputes. |
| Service and processing capacity | Users need safe feedback even when a dependency or optional model fails. |

Potential actors include a scammer trying to influence a payer, an external attacker targeting the account or service, a signed-in user probing another account's data, a malicious uploader, an abusive or mistaken contact, and a compromised operator or delivery provider. Accidents, misconfiguration, and model limitations also create exposure.

| Boundary | Entry points and attack surface |
| --- | --- |
| B1 · Browser/Internet to API | Login, registration, owner records, browser cookies, capability endpoints, dashboard filters, multipart uploads. |
| B2 · API to private database | Query construction, schema validation, indexes, secrets, state transitions and audit storage. |
| B3 · Staging/API to worker | File headers and data, decoder and model boundaries, job claim, resource limits, cleanup and result intake. |
| B4 · API to transport to contact | Enrolled destination, mail/inbox access, opaque links, provider outcomes, consent and delivery. |
| B5 · Data and models to analysis/policy | Pasted text, URL parsing, language coverage, transcript, model output and signal aggregation. |

See the boundary map in [ARCHITECTURE.md](ARCHITECTURE.md).

## Assessment method

STRIDE groups threats into **S**poofing (pretending to be someone), **T**ampering (altering information), **R**epudiation (disputing an action without a record), **I**nformation disclosure (private data escapes), **D**enial of service (service becomes unavailable), and **E**levation of privilege (gaining rights you should lack). [Microsoft STRIDE overview](https://learn.microsoft.com/en-us/azure/security/develop/threat-modeling-tool-threats)

Impact 1 is a limited demo disruption, 2 is a role-scoped loss of privacy, confidence or service, and 3 is a cross-account exposure, corruption of a protected decision, or sustained outage. Likelihood 1 is unlikely with unusual access, 2 is plausible with opportunity, and 3 is routinely exposed. Scores are qualitative planning judgments, with impact × likelihood giving the following ranking. Residual labels below are estimates after all named controls work.

| Impact ↓ / Likelihood → | 1 Unlikely | 2 Plausible | 3 Exposed |
| --- | --- | --- | --- |
| 1 Limited | 1 Low | 2 Low | 3 Medium |
| 2 Material | 2 Low | 4 Medium | 6 High |
| 3 Severe | 3 Medium | 6 High | 9 High |

## Threat register

| ID · STRIDE · boundary | What could happen | Impact × likelihood | Mitigation | Residual and coverage |
| --- | --- | --- | --- | --- |
| TH-01 · S/E · B1 | Account takeover. Someone with a guessed or stolen sign-in secret acts as the owner. | 3×3 High | Argon2id, rate limits, revocable sessions, exact-Origin and CSRF controls, scoped cookies, reauthentication for sensitive actions. | Medium. A compromised device or mailbox can still expose access. T-01, T-03, T-06. |
| TH-02 · I/E · B1/B2 | Unauthorized incident access. A user tries to view another user's case using its identifier. | 3×3 High | Owner-scoped repository predicates including related records, minimal responses, uniform unavailable errors. | Low. A new endpoint could omit a check. T-02. |
| TH-03 · S · B4 | Trusted-contact impersonation. A message's sender claims to be the intended contact. | 3×2 High | Independent channel ownership proof and consent, prior enrollment and cooling, no reliance on appearance. | Medium. An attacker with mailbox control could respond. T-06, T-07, T-15. |
| TH-04 · S/T · B1/B4 | Fraudulent verification requests. Someone causes a contact to receive a request the owner did not intend. | 3×2 High | Active session, recent reauth, exact-origin/CSRF checks, server-validated contact and paused payment, bounded notifications. | Medium. An owner may be pressured to start a genuine request. T-03, T-06, T-07. |
| TH-05 · I/S · B4 | Verification link theft. A forwarded or exposed link lets another person attempt a response. | 3×2 High | One-time short-lived secret, no-referrer page, clean URL fragment, minimal preview, no logging, bound context and separate review. | Medium. A stolen future-use link can still be used before expiry. T-07, T-08, T-11. |
| TH-06 · T · B1/B4 | Verification token reuse. A previously used link is submitted again to repeat or reverse the outcome. | 3×3 High | Atomic, expiring, one-use state transition, constant-shape errors, digest clearing. | Low. Critical dependence on transaction and expiry checks. T-08, T-09. |
| TH-07 · S/T/E · B1/B4 | Unauthorized contact replacement. An attacker tries to replace a trusted address immediately before approval. | 3×2 High | Owner proof and reauth, immutable destination, new proof and cooling, original-incident cutoff, serialized revocation guards. | Medium. Long-lived account plus channel compromise remains possible. T-06, T-09. |
| TH-08 · T · B1/B2 | Payment details change after verification. A contact sees one amount or recipient while another is reviewed. | 3×2 High | Immutable snapshot and digest binding, conditional final review, fresh assessment and verification for edits, consistent audit. | Low. Canonicalization defects are possible. T-08–10. |
| TH-09 · T/R · B2/B4 | Concurrent requests. A confirmation and denial or revocation arrive together and create conflicting records. | 3×3 High | Conditional version updates, unique pending indexes, shared contact/owner write fences, transactional audit and idempotency. | Medium. Timing and data-layer faults can cause safe conflicts or delays. T-09, T-17. |
| TH-10 · T/D/E · B3 | Malicious media. A misleading or malformed file exhausts the decoder or reaches outside its job. | 3×3 High | Container and codec allowlists, byte/time/dimension limits, generated paths, isolated patched worker, no shell or egress. | Medium if enabled. Decoder defects remain possible. T-13, T-17. |
| TH-11 · T · B5 | Model evasion. Unfamiliar wording, noise or encoding can hide a cue from the analyzer. | 2×3 High | Unicode normalization, curated variation fixtures, uncertainty and fallback, conservative rules, independent verification. | Medium. Open-world inputs vary. T-04, T-12, T-14, T-15. |
| TH-12 · T · B5 | False-negative fraud detection. A real scam is scored as low detected risk. | 3×3 High | Coverage state, safety guidance, manual review, sampled error analysis by language, credential guard, explicit false-negative measurements. | High. Some convincing scams lack detectable signals. T-05, T-12, T-14, T-15. |
| TH-13 · I · B1–B5 | Sensitive information leakage. Error reports, logs, backups or outputs reveal a secret or private content. | 3×3 High | Data minimization, safe response fields, redaction, retention and encryption, artifact cleanup, access-scoped logs. | Medium. A misconfigured runtime or backup can still expose information. T-04, T-11, T-13, T-17. |
| TH-14 · D · B1/B3 | Denial of service. Requests or media processing exhaust memory, CPU or connections for everyone. | 3×3 High | Bounded bodies, per-user/source rate limits, worker deadlines and concurrency, queue limits and overload fallback. | Medium. Sustained abuse can disrupt a small demo. T-03, T-13, T-17. |
| TH-15 · T/I/E · B1/B2 | Database injection. Input treated as a database command changes the meaning of a query. | 3×2 High | Fixed typed request schemas, allowlisted filters and updates, complementary DB validation and scoped account permissions. | Low. New query code needs the same controls. T-02, T-03. |
| TH-16 · D/E · B1/B4 | API abuse. Automated callers flood login, notification or read routes and consume capacity or harass contacts. | 2×3 High | Rate limits by actor, destination and source, bounded reads, recent reauth and explicit owner actions. | Medium. Shared networks and distributed abuse complicate throttling. T-03, T-07, T-17. |
| TH-17 · T/E/I · B5 | Prompt injection. Instructions embedded in untrusted content try to make an AI ignore its job and perform a different action. | 3×2 High | MVP rules have no instruction-following agent. Enforce model schemas and isolate tools, secrets, authorization and provider routes. | Low in the MVP. Reassess if generative components are introduced. T-04, T-14. |
| TH-18 · S/T/I/D · B4 | Compromised notification service. A provider delays a request, copies a link or reports a false delivery outcome. | 3×2 High | Separate minimal provider privileges, no approval API for provider, short capability TTL, revoke ambiguous deliveries, manual review. | Medium for live delivery. Provider can still observe delivery data. T-07, T-08, T-17. |
| TH-19 · T/E · B1/B5 | Script or forged browser action. Untrusted text renders as executable content or the browser is tricked into a write. | 3×2 High | Text rendering, CSP, typed output, same-origin cookie/CSRF controls, restrictive CORS. | Low. A new unsafe rendering path could reintroduce exposure. T-03, T-04. |
| TH-20 · I/E · B3/B5 | Unsafe outbound requests or storage paths. An input causes a service to reach private network resources or unrelated files. | 3×2 High | Inert URLs, controlled staging identifiers, configured egress, no decoder network and no arbitrary paths. | Low with isolation. Reassess if remote inputs are introduced. T-04, T-13, T-17. |
| TH-21 · R/T · B2 | Unreliable audit. A decision is contested because the corresponding record was lost or altered. | 3×2 High | Transactional event writes, unique event keys, limited write/delete roles, retention discipline and safe access. | Medium. Privileged storage compromise and defined retention limit evidence. T-09, T-11, T-17. |

## Release and reassessment

Review unresolved high residual risks at the Phase 11 gate. False negatives are an explicit product limitation even after test gates pass. A demonstrated control bypass blocks release until fixed, or the optional feature remains disabled. Revisit the threat model after any change to payment policy, delivery partner, browser trust boundary, identity mechanism, stored data, or model access. Test defenses with synthetic or consented fixtures in authorized environments under [TEST_PLAN.md](TEST_PLAN.md).

## Phase 10 video residual risk

Untrusted media is parsed by FFmpeg/FFprobe inside a cancellable child process. Fixed arguments, `shell=False`, a `file`-only protocol allowlist, bounded media dimensions/duration/frames, upload limits, process-tree timeout termination, and the worker-only MongoDB role reduce reachable capability. A separate cleanup entry point expires queued jobs and stale leases and removes only generated, age-bounded paths that are not active. MongoDB transaction tests cover concurrent queue reservations, cancellation, expiry, and cleanup safety.

The Windows development host has no container runtime or OS sandbox configured. The worker shares the developer's OS identity and has no local hard CPU, memory, or disk quota. Kubernetes manifests specify non-root UID, read-only root, dropped capabilities, seccomp, resource bounds, private shared media storage, DNS/Mongo-only egress, and an independent cleanup CronJob; the cluster, NetworkPolicy enforcement, PVC, and image digest were not available for validation. A NetworkPolicy has no effect unless the cluster network plugin enforces it. The local lock is not distributed coordination, and the production deployment is deliberately single replica. Keep video disabled until deployment controls are applied and adversarial resource/failure cases are verified. Synthetic H.264 fixtures demonstrate integration behavior only, not decoder resilience or real-world detection accuracy.
