# Database design

## risk_assessments

Immutable Phase 8 records contain an owner and subject, optional financial-assessment ID and payment-binding digest, idempotency digest and intent fingerprint, correlation identifier, optional prior assessment reference, timestamps, schema, policy and normalization versions, concern and disposition. The result contains bounded normalized observations, source incident/result/version references, the minimized financial context, rule codes, coverage, and recommendations. The linked beneficiary context is a recorded version and ID without its destination reference.

Indexes enforce unique owner and idempotency digest, owner history order, subject history, owner/payment disposition lookup and TTL deletion by `purge_at`. Reads enforce retention even before TTL cleanup. `expires_at` caps action eligibility at the earliest evidence or financial deadline. A financial record remains available for history under the retention of its financial subject, preserving credential restrictions during the original payment window. Assessment and required audit events commit atomically in the existing owner-fenced transaction. Audit events link to the subject and the record's correlation identifier. [Risk engine design](PHASE_8_RISK_ENGINE_DESIGN.md)

The current product dashboard derives its values from existing `incidents`, `analysis_results`, `beneficiaries`, `simulated_transactions` and `audit_logs`. Incident-to-result joins match the owner and incident reference and exclude expired records. Reports reuse stored results and create no report collection.

Phase 3 creates `users`, `sessions`, `audit_logs`, and `auth_rate_limits`. Account verification and recovery add `auth_tokens`. Phase 4 adds message `incidents` and `analysis_results`. Phase 5 extends those records with financial incidents and adds `beneficiaries` and `simulated_transactions`. Use BSON `ObjectId` for identifiers and BSON `Date` in UTC. Monetary values use integer paise, bounded by API policy. `?` denotes an optional field. The later-phase examples below illustrate proposed records.

## Phase 4 message records

MongoDB validators require owner, identifiers, schema version, timestamps and bounded summary fields. A message incident includes `kind=message`, `status=completed`, `source`, `analysis_id`, `preview`, `indicator_count`, and `is_demo_seed=false`. The linked analysis includes `result_version`, `ruleset_version`, and the structured `TextResult` serialized from a validated Pydantic model. The two collections contain no raw submitted message. Preview comes from a bounded cue or an explicit content-omitted label. URL results only store numbered characteristics and check status.

The analyzer inserts incident, result and audit event in a transaction after checking the current owner and session. Aborted writes leave no completed history. Incident history indexes `(owner_id, created_at DESC, _id DESC)`. Results index unique `(incident_id, result_version)` and `(owner_id, incident_id, result_version DESC)`. Both have 90-day `purge_at` TTL indexes. Owner reads check `purge_at` directly and detail retrieval requires both live records. TTL cleanup is asynchronous. The Phase 4 local launcher adds `incident` to the known audit validator under the workspace administrator credentials. Later shared incident kinds will require explicit schema migrations.

## Conventions and access

- The API validates allowlisted fields with Pydantic and complementary MongoDB JSON Schema. Write BSON with fixed types, known enums, bounded sizes, and `schema_version:int`. The data layer checks ownership and referenced records, since MongoDB does not enforce cross-collection references. Reject unsolicited sorting, update operators, and filters from clients.
- Public IDs are serialized as opaque strings. All domain collections use `owner_id`, derived from the session or the matched capability. The repository predicates include owner on all user-facing operations. Token digests serve a narrowly scoped public lookup. Components handling audit, analysis and delivery use scoped privileges. Technical identifiers can still be private and stay out of public output.
- Classify data as **restricted** (credentials, session material, keys, contact channels), **private** (personal profiles, incidents, payment details, audit identifiers), or **operational** (schema and job/status metadata). Encrypt restricted contact destinations with authenticated encryption and store a key ID and a keyed normalized-address lookup digest. Keys stay outside the DB. Only the auth and profile services can access the account email. Use TLS in transit and encryption at rest. Never store raw user passwords, OTP or banking credential values, source messages, or full transcripts. Keep media in private staging only.
- Times such as `expires_at` are checked against server UTC in the transition itself. TTL indexes use `purge_at` and may delete later, so TTL does not control eligibility. Use short database transactions on a replica set for authorization fences, state changes and audit. Idempotency keys are stored as digests with request fingerprints and associated with the resource. [MongoDB TTL behavior](https://www.mongodb.com/docs/manual/core/index-ttl/) · [MongoDB transactions](https://www.mongodb.com/docs/manual/core/transactions/)

## users

Account and private profile. The owner can view and change allowed profile fields or request deletion. The auth service accesses password hashes. Separate session documents support per-session TTL expiration and owner-scoped revocation.

| Field | Type and validation |
| --- | --- |
| `_id`, `email_normalized`, `password_hash` | ObjectId, bounded canonical email string, Argon2id encoded string. Preserve local-part semantics under the documented demo normalization policy. |
| `display_name`, `locale`, `status` | Display name up to 80 characters, locale `en`, `hi`, `te`, and status `active` or `deleting`. |
| `auth_version`, `guard_version`, `created_at`, `updated_at`, `delete_requested_at?`, `schema_version` | Nonnegative counters, UTC dates, and schema version. Version checks and a conditional guard write fence critical owner changes against session revocation/deletion. |
| `email_verified`, `last_login_at?`, `security_alerts_enabled?` | Email ownership starts false and becomes true only after a valid token is consumed. Last successful login is recorded in UTC. The security-alert preference is a boolean opt-in; delivery also requires a verified address and a configured provider. Account status also supports `disabled`. |

Unique `email_normalized`, plus `(status, delete_requested_at)` for future purge jobs. Retain private profile and restricted auth material. Logout revokes the session, and TTL removes its record at expiration.

## sessions and auth_rate_limits

`sessions` has a unique `_id` (the session identifier), `owner_id` referencing `users`, `auth_version`, `schema_version`, `created_at`, `last_activity_at`, `expires_at`, optional `last_reauth_at` and `revoked_at`, `generation`, `refresh_digest`, `csrf_digest`, and `spent_digests`. A session keeps at most 2,048 consumed refresh digests within the fixed seven-day lifetime. Login caps each account at five live sessions. The compound `(owner_id, revoked_at, expires_at)` index serves owner session queries, and a TTL index on `expires_at` assists cleanup. Authorization enforces expiry and revocation before TTL runs.

`auth_rate_limits` has a unique keyed `_id` derived from a fixed time bucket, `count`, and an `expires_at` TTL index. The API increments the count atomically across workers. The records omit raw IP addresses and emails. Limits default to a 60-second window with five registration attempts per IP, five login attempts per account, five recent-password attempts per owner, ten refreshes per session, and an IP ceiling of twenty on login, reauthentication and refresh. A new window can admit another burst, and shared IPs can reach their ceiling together.

`auth_tokens` stores `_id`, `owner_id`, `auth_version`, `purpose`, a unique keyed `token_digest`, `status` (`pending`, `consumed`, or `revoked`), and UTC `created_at`, `expires_at`, and `purge_at`. Purposes include local email verification/reset, Firebase reset completion, and the internal `firebase_legacy_recovery` grant. Raw capabilities never enter MongoDB. Firebase reset completion revokes active TrustGate sessions. For an older local profile, the completion transaction creates a 15-minute, single-use migration grant; a later verified Firebase identity must consume it in the same transaction that maps the UID and preserves the existing user record. A matching email alone never grants access. Expiry is enforced by request predicates, not delayed TTL cleanup. Index by digest uniquely, by owner/purpose/status/creation time for lifecycle queries, and by `purge_at` for eventual cleanup.

## Phase 3 audit and schema enforcement

The initializer creates strict JSON Schema validators and indexes for authentication, verification, and analysis collections. It refuses unknown existing validators. The local MongoDB launcher upgrades only recognized prior user, audit, and incident validators before application startup. audit_logs uses a unique event_key, owner and target indexes, and a 180-day purge_at TTL. Its Phase 9 schema permits contact actors and contact or verification targets without storing request bodies, addresses, capabilities, or credentials.

## contacts (Phase 9 local demo implementation)

Owner-scoped contact consent history. Demo mode accepts only assigned fictional destinations; the separately gated email mode accepts a consented address. Display names and destinations are authenticated-encrypted before persistence; API responses reveal only a masked destination. Neither demo transport nor control of an email inbox establishes real-world identity.

| Field | Type and validation |
| --- | --- |
| _id, owner_id, display_name_cipher, destination_cipher, destination_digest | ObjectId references, AES-GCM ciphertext, and a purpose-keyed lookup digest. Plain display names and destinations are not stored. |
| channel, transport_mode, status, version, consent_version | channel is email; transport mode is demo or email; status is pending, active, revoked, or declined; versions are non-negative integers. |
| created_at, updated_at, verified_at?, eligible_after?, revoked_at?, purge_at, schema_version | UTC lifecycle dates and validator version. Consent is recorded only after a one-time explicit response. Eligibility begins after a 24-hour cooling period. |

Partial unique (owner_id, destination_digest) while pending or active. Index (owner_id,status,created_at) and TTL on purge_at. ContactVault derives a separate AES-GCM subkey with HKDF-SHA256 from auth_digest_secret and binds ciphertext to owner, contact and field. This separates cryptographic purposes but shares one local root secret; it is not KMS-backed key separation or rotation. Current contact records expire no later than 90 days from creation.

## incidents

Owner's analysis case with analysis kind, state, and eligibility cutoff. Optional media job fields support staging, claims and cleanup. The optional source is an earlier owner-owned scan, used for copied structured signals.

| Field | Type and validation |
| --- | --- |
| `_id`, `owner_id`, `kind`, `status` | IDs, `message`, `financial`, `audio`, or `video`. Saved incidents are completed records. Video remains in separate owner and worker job records until the owner finalizes the ready result. |
| `source_incident_id?`, `eligibility_cutoff_at`, `created_at`, `updated_at`, `purge_at`, `schema_version` | UTC dates and optional source reference. Cutoff is earliest associated incident time. |
| `job?`, `failure_code?`, `is_demo_seed` | Optional job with generated blob reference, consent timestamp, byte count, claim/lease, bounded attempts and cleanup deadline. An allowlisted failure code is optional and the boolean seed indicator is required. |

Index `(owner_id, created_at desc, _id desc)` and `(owner_id, kind, status, created_at desc)`. The separate `video_worker_jobs` collection has a `(status, created_at)` queue index and a `purge_at` TTL index. Scheduled cascade cleanup uses the incident `purge_at` index. Keep structured incident details for 90 days. Stage raw media under generated names and remove it after a terminal worker outcome; the independent cleanup gate remains open if the worker is stopped.

## analysis_results

Versioned machine or rule observations and explanation metadata for an incident. The owner receives the sanitized result. The API owns aggregates and may accept typed worker observations only.

| Field | Type and validation |
| --- | --- |
| `_id`, `owner_id`, `incident_id`, `result_version`, `ruleset_version` | Owner and incident references, positive integer sequence, and bounded version string. |
| `score`, `band`, `coverage`, `checks`, `signals` | Score `int\|null` from 0–100. Band `low`, `medium`, `high` or null. Coverage `usable` or `limited`. Use bounded arrays of allowlisted `{code,status,reason_code}` and `{code,source,weight,reason_code}`. Check statuses `detected`, `clear`, `missing`, `unavailable` or `inconclusive`. |
| `language`, `created_at`, `schema_version`, `extraction?`, `payment?`, `models?` | Code `en`, `te`, `hi`, `mixed`, or `unknown`, plus creation date and schema version. Extraction holds an optional candidate INR amount in minor units and an ambiguity flag, without a source excerpt. Payment subrecord holds user-reviewed beneficiary ID and alias, `INR`, and amount in minor units. Model records hold pinned artifact IDs, typed availability and optional indicators, separately from `rules-v1`. |

Unique `(incident_id, result_version)`. Index `(owner_id, incident_id, result_version desc)` and `(owner_id, band, created_at)` for history/statistics. Private, tied to parent case's 90-day expiry. Save signal reasons and financial details required for the demo without storing input excerpts or sensitive content.

## beneficiaries

An assessment selects an active owner beneficiary or creates one in the same transaction. Familiarity comes from eligible completed simulations for the same beneficiary and destination revision.

| Field | Type and validation |
| --- | --- |
| `_id`, `owner_id`, `display_name`, `reference`, `method` | IDs, normalized fictional name, canonical `sim-` reference and simulated method enum. The reference is masked on reads. |
| `created_at`, `updated_at`, `destination_changed_at?`, `schema_version` | Dates and validator version. |
| `status`, `version`, `destination_version` | Active or archived, positive row version, and independent destination revision. |

Unique `(owner_id, method, reference)` and ordered `(owner_id, created_at DESC, _id DESC)`. An archived destination retains its identity and uniqueness. Phase 5 retains the beneficiary row for historical references. Beneficiary updates or archival preserve snapshots and pause affected reviewable requests in the same transaction.

## simulated_transactions

Phase 9 permits the owner to cancel a paused request or complete a simulated request after fresh review. A contact response alone never changes transaction state; completion is only a simulator state.

| Field | Type and validation |
| --- | --- |
| `_id`, `owner_id`, `incident_id`, `assessment_id`, `assessment_version`, `beneficiary_id` | References and positive integer version. Transaction comes from a financial incident and its immutable analysis. |
| `destination_version`, `currency`, `amount_minor`, `snapshot`, `snapshot_version`, `snapshot_digest` | Destination revision, `INR`, paise `1`–`100000000`, version 2 snapshot and SHA-256 digest. Amount, destination and all snapshot fields are immutable. |
| `state`, `gate`, `state_version`, `last_reason_code`, `review_findings` | State, `low_usable` or `verification_required`, integer version, machine reason, and bounded server-derived findings. |
| `created_at`, `updated_at`, `assessment_valid_until`, `decided_at?`, `purge_at`, `request_key_digest`, `request_fingerprint`, `is_demo_seed`, `schema_version` | UTC dates, scoped creation key and request fingerprint digests, seed flag, and schema version. |

Unique `(owner_id, incident_id)` and `(owner_id, request_key_digest)`. Ordered indexes cover `(owner_id, created_at DESC, _id DESC)`, `(owner_id, state, decided_at, amount_minor)` and `(owner_id, beneficiary_id, destination_version, created_at DESC)`. The `purge_at` TTL follows the 90-day financial incident retention. Owner reads enforce expiry before asynchronous TTL cleanup. Assessments and audited state changes commit together. The local administrator migrates only recognized older incident and audit validators. Message routes still select message incidents.

## verification_requests

Contact enrollment proof or bound incident review request. Capabilities are purpose-bound and single use. MongoDB stores only the capability digest; the raw link is held in the isolated process-memory demo outbox and is lost on restart.

| Field | Type and validation |
| --- | --- |
| _id, owner_id, contact_id, contact_version, purpose, attempt | ObjectId references, positive/non-negative integer versions, and enrollment or incident purpose. |
| incident_id?, transaction_id?, transaction_version?, assessment_id?, assessment_version?, risk_assessment_id? | Owner-scoped evidence and simulator bindings for incident purpose. |
| risk_policy_version?, risk_normalization_version?, financial_binding_digest?, snapshot_digest? | Versions and fixed SHA-256 digests binding normalized risk, financial evidence and exact simulation snapshot. |
| status, delivery, token_digest?, token_key_id?, expires_at, consumed_at? | Pending, confirmed, denied, expired or revoked. Delivery tracks the synthetic queue/send state. Raw capability is never persisted. Expiry is checked on reads and writes. |
| created_at, updated_at, purge_at, request_key_digest?, request_fingerprint?, reason_code?, schema_version | UTC lifecycle dates, idempotency digests, bounded reason and schema version. |

Partial unique token_digest where present, one pending request per transaction, one pending enrollment per contact, and unique (owner_id,request_key_digest) when present. Owner, transaction, contact and purge indexes support scoped history and expiry. TTL purge_at is 90 days from request creation. The volatile inbox is cleared at restart; startup revokes pending outbox capabilities whose delivery state cannot be recovered.

## audit_logs

Append-only security and workflow events during their retention period. Central writing service and retention operations have separate privileges. Incident and verification detail views expose minimized owner-scoped events; verification timelines merge only matching verification, related contact/correlation, and linked simulator events. Operator views use redacted event data.

| Field | Type and validation |
| --- | --- |
| `_id`, `owner_id?`, `actor_type`, `actor_ref?` | IDs, enum `owner`, `contact`, `service`, `anonymous` and optional safe internal ID. Unauthenticated failures can omit owner. |
| `event_type`, `target_type`, `target_id?`, `outcome`, `reason_code?`, `correlation_id`, `event_key` | Allowlisted event and target enums, bounded reason/outcome, opaque correlation and unique internal event key. |
| `from_state?`, `to_state?`, `created_at`, `purge_at`, `schema_version` | Optional valid state labels and UTC dates. No arbitrary event body. |

Unique `event_key` for replay-safe audit writes. Index `(owner_id, created_at desc)`, `(target_type, target_id, created_at)` and TTL `purge_at`. Private event metadata. Keep 180 days. Record minimal audit event within critical state transaction. Erase owner-linked records during account deletion. Avoid audit content or references that expose private message or token data.

## Deletion and retention jobs

Mark owner deletion and invalidate sessions and outstanding capabilities immediately. Target physical removal from active stores within seven days, including dependent entities, supporting output and identifiable audit events. Prevent new writes after the user becomes `deleting`. Run restart-safe jobs that delete dependent data before parent removal, and keep a deletion ledger outside restored customer datasets or equivalent restore process for reapplying deletions before reopening service. Choose environments with documented backup expiry of at most 30 days or record the gap before public use. Coordinated cleanup handles modeled relationships. Terminal audit entries can outlive individual cases during normal retention. Keep 90-day incident retention and 180-day audit as proposed demo defaults pending privacy review.

## Synthetic example documents

The following abridged conceptual fixture illustrates relationships only. It is intentionally not insertable and omits fields required by strict validators. Placeholder strings are not usable credentials, keys, digests, or capabilities.

```json
{
  "users": {"_id": {"$oid": "000000000000000000000001"}, "email_normalized": "owner@example.com", "password_hash": "ARGON2ID_ENCODED_PLACEHOLDER", "display_name": "Demo Owner", "locale": "en", "status": "active", "auth_version": 1, "email_verified": false},
  "contacts": {"_id": {"$oid": "000000000000000000000002"}, "owner_id": {"$oid": "000000000000000000000001"}, "display_name": "Demo Contact", "channel": "demo", "destination_hint": "d***@example.invalid", "destination_encrypted": "CIPHERTEXT_PLACEHOLDER", "destination_key_id": "DEMO_KEY_ID", "destination_digest": "LOOKUP_DIGEST_PLACEHOLDER", "status": "active", "activated_at": {"$date": "2026-12-08T09:00:00Z"}, "consented_at": {"$date": "2026-12-08T09:00:00Z"}, "contact_version": 1},
  "incidents": {"_id": {"$oid": "000000000000000000000003"}, "owner_id": {"$oid": "000000000000000000000001"}, "kind": "financial", "status": "completed", "eligibility_cutoff_at": {"$date": "2026-12-09T10:00:00Z"}, "created_at": {"$date": "2026-12-09T10:00:00Z"}, "is_demo_seed": true},
  "analysis_results": {"_id": {"$oid": "000000000000000000000004"}, "owner_id": {"$oid": "000000000000000000000001"}, "incident_id": {"$oid": "000000000000000000000003"}, "result_version": 1, "ruleset_version": "rules-v1", "score": 75, "band": "high", "coverage": "limited", "language": "en", "payment": {"beneficiary_id": {"$oid": "000000000000000000000006"}, "beneficiary_alias": "Demo Recipient", "currency": "INR", "amount_minor": {"$numberLong": "5000000"}}, "signals": [{"code": "transfer", "source": "financial", "weight": 20, "reason_code": "transfer_intent"}, {"code": "urgency", "source": "text", "weight": 15, "reason_code": "urgency"}, {"code": "secrecy", "source": "text", "weight": 20, "reason_code": "secrecy"}, {"code": "unfamiliar_beneficiary", "source": "financial", "weight": 20, "reason_code": "no_completed_history"}]},
  "verification_requests": {"_id": {"$oid": "000000000000000000000005"}, "owner_id": {"$oid": "000000000000000000000001"}, "contact_id": {"$oid": "000000000000000000000002"}, "incident_id": {"$oid": "000000000000000000000003"}, "transaction_id": {"$oid": "000000000000000000000007"}, "contact_version": 1, "purpose": "incident", "snapshot_digest": "bc28d915c8738f68aa7adbd53d84caae09d9f8ea574c5d78782a24514b32743e", "status": "pending", "delivery": {"status": "queued"}, "expires_at": {"$date": "2026-12-09T10:17:00Z"}},
  "beneficiaries": {"_id": {"$oid": "000000000000000000000006"}, "owner_id": {"$oid": "000000000000000000000001"}, "display_alias": "Demo Recipient", "normalized_alias": "demo recipient"},
  "simulated_transactions": {"_id": {"$oid": "000000000000000000000007"}, "owner_id": {"$oid": "000000000000000000000001"}, "incident_id": {"$oid": "000000000000000000000003"}, "assessment_id": {"$oid": "000000000000000000000004"}, "assessment_version": 1, "beneficiary_id": {"$oid": "000000000000000000000006"}, "beneficiary_alias": "Demo Recipient", "currency": "INR", "amount_minor": {"$numberLong": "5000000"}, "snapshot_version": 1, "snapshot_digest": "bc28d915c8738f68aa7adbd53d84caae09d9f8ea574c5d78782a24514b32743e", "state": "paused", "gate": "verification_required", "state_version": 1, "verification_id": {"$oid": "000000000000000000000005"}, "last_reason_code": "verification_pending", "assessment_valid_until": {"$date": "2026-12-09T10:30:00Z"}, "is_demo_seed": true},
  "audit_logs": {"_id": {"$oid": "000000000000000000000008"}, "owner_id": {"$oid": "000000000000000000000001"}, "actor_type": "owner", "event_type": "verification_requested", "target_type": "simulated_transaction", "target_id": {"$oid": "000000000000000000000007"}, "outcome": "success", "correlation_id": "DEMO-CORRELATION-1", "event_key": "DEMO-EVENT-1", "to_state": "paused", "created_at": {"$date": "2026-12-09T10:02:00Z"}}
}
```

## Phase 10 video persistence extension

The Phase 10 integration adds `kind=video` to validated incidents and uses the existing analysis-result reference. `video_uploads` stores owner ID, a digest of the idempotency key, request fingerprint, processing/completed state, optional incident ID, expiry, and 90-day purge time. `video_jobs` is the owner-scoped status view; `video_worker_jobs` contains only worker inputs and sanitized worker results. Worker status supports `queued`, `running`, `ready`, `failed`, `cancelled`, and `completed`. `video_queue_state` stores the global queued count; reserve/enqueue, claim/decrement, queued cancellation, and stale queued expiry use MongoDB transactions. The queue limit is ten waiting jobs.

The worker role can access only `video_worker_jobs` and `video_queue_state`; it cannot read owner video jobs or incidents. Incident, result, audit event, and reservation completion use the existing transaction path. Video uploads are staged under generated names and are not retained as incident media. The independent cleanup service expires queued jobs and expired worker leases, reconciles the counter, and removes age-bounded abandoned or terminal files by generated path patterns while preserving active jobs and unrelated paths. A scheduled Kubernetes cleanup CronJob is supplied as a template; its actual scheduler/storage behavior is unverified. Keep the OS-isolation gate and disabled default in force.
