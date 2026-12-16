# Planned REST API

## Phase 8 combined risk endpoints

| Method and path under `/api/v1` | Implemented behavior |
| --- | --- |
| `POST /risk/assessments` | Owner write and `Idempotency-Key`. Accepts exactly one of `incidentId` or `financialAssessmentId`, and up to three unique `supportingIncidentIds`. Loads the owner's current retained result for each selected incident and the financial assessment's stored source. Returns `201` or `200` on identical replay. |
| `GET /risk/assessments` | Owner history. Accepts `concern`, `limit`, and an owner/filter-bound `cursor`. |
| `GET /risk/assessments/{id}` | Owner detail with versions, coverage, disposition, actual observations, provenance, financial context, and evidence gaps. |
| `GET /risk/assessments/{id}/report` | Owner-scoped versioned JSON projection of the saved assessment. |
| `POST /risk/assessments/{id}/explanation` | Owner write. Consent and `en`, `hi`, or `te`. Local guidance works without the provider. The response always declares `financialAuthority:"none"`. |
| `GET /risk/sources/financial` | Paginated owner list of recent financial assessments with bound beneficiary display context and exact paise. Existing incident history provides message/audio selectors. |
| `GET /risk/availability` | Owner status for SMS, audio, speech, Gemini and disabled video or experimental video/voice checks. |

Risk responses use `Cache-Control: no-store`. An unknown, expired or foreign record returns `404`. Errors include `409` for replay-intent conflicts or stale linked financial context, `422` for invalid evidence and request shapes, `429` for rate limits, and `503` for database or service unavailability. The financial simulator accepts its existing command shape and consults matching combined restrictions on the backend. [Contract and policy](PHASE_8_RISK_ENGINE_DESIGN.md)

Base path `/api/v1`. Health, readiness, authentication, profile, text analysis and message history are implemented locally. Other endpoints remain planned. Use JSON unless marked multipart and HTTPS for any future hosted app origin. ISO 8601 UTC timestamps end in `Z`. An `Id` is an opaque ObjectId string. API fields use camel case. Persist validated schemas using the conventions in [DATABASE_DESIGN.md](DATABASE_DESIGN.md).

## Phase 4 text endpoints

| Method and path | Access | Response |
| --- | --- | --- |
| `POST /analysis/messages` | Owner session, allowed Origin, and session CSRF | `201 Incident` with `latestAnalysis`. Takes `source`, `text`, optional `languageHint`. Enforces 8,000 Unicode characters and 32 KiB JSON body. |
| `GET /analysis/messages/availability` | Owner | `200` with `status`, `version`, `purpose`, and `ruleVersion`. |
| `GET /incidents` | Owner | `200 {items,nextCursor}` sorted newest first, with evidence-only `preview` and `indicatorCount`. Current filters are `kind=message` and `status=completed`. |
| `GET /incidents/{id}` | Owner | `200` with the saved incident and analysis. |
| `GET /incidents/{id}/analysis` | Owner | `200` with the saved analysis. |

The text result includes `rulesetVersion`, `language`, `detectedLanguages`, `coverage`, `signals`, `checks`, `financialIntent`, `credentialDisclosure`, `amounts`, `candidateAmountMinor`, `amountAmbiguous`, `links`, `limitations`, and `recommendations`. Each rule records its category, explanation, bounded evidence, language pattern and version. Offsets refer to the normalized message where applicable. Link details use numbered evidence with no stored address. `modelEvidence` reports `available`, `unavailable`, `inconclusive`, or `not_evaluated` with version, label, uncalibrated spam score, and interpretation as applicable. The shared combined `score` and `band` fields stay null until Phase 8.

Missing and cross-owner records have the same `404` response. Cursors are signed and scoped to the account. Invalid cursors receive `400`, invalid bodies receive `413`, `415` or `422`, request limits receive `429`, and a busy scanner or failed storage transaction returns `503`. Private responses use `Cache-Control: no-store`. The approved incident API has no owner delete endpoint in Phase 4. Retention applies in MongoDB and in every read query.

## Protocol and access

- **Owner** requires a signed access JWT cookie and an active server session. Derive the owner from that session. **Recent** also requires a password reauthentication within five minutes. **Refresh** requires the live refresh cookie and CSRF, even after the access JWT expires. **Public** means no owner credentials. **Capability** is limited to one verification request and action, and uses the JSON body secret. Reject browser writes with a missing or mismatched exact Origin. Authenticated writes and refresh also require a session-bound `X-CSRF-Token`. Use `Cache-Control: no-store` on auth, private, and capability responses.
- Successful bodies contain the indicated schema or `{items, nextCursor}` for paginated lists. Cursor is opaque and scoped to actor, filters and ordering. Use `limit` 1–50, default 20, stable timestamp/ID order. Unknown fields are rejected. JSON text ingress is capped at 32 KiB, collection queries use bounded filters, and credentials are redacted from errors.
- Mutating creates marked **Key** accept required `Idempotency-Key`, an opaque 16–128 ASCII character request key. Scope it to owner and route. An identical retry returns the original resource with its current safe representation. A changed request with the same key returns `409`. Persist the key digest, request fingerprint, resource, and audit in the same database transaction. Contact replacement, enrollment, cancellation, and review have their own preconditions and do not silently repeat. Clients read state after an ambiguous response to one of those actions.
- Common error schema is `{error:{code,message,correlationId}}`. `400` malformed input, `401` invalid/missing session, `403` CSRF or reauthentication required, `404` absent or outside owner scope, `409` state conflict, `413` body limit, `415` unsupported media, `422` field or semantic validation, `429` throttled with `Retry-After`, `503` dependency/queue unavailable. Hide underlying parser and provider details. Public invalid, mismatched, expired and consumed capabilities yield the same `404 verification_unavailable`.

## Shared response and command schemas

`Page<T>` has `items:T[]` and `nextCursor:string|null`. Optional fields below use `?`.

| Type | Fields |
| --- | --- |
| `Profile` | `id`, `email`, `displayName` (1–80 chars), `locale` (`en`, `te`, `hi`), `emailVerified`, `securityAlertsEnabled`, `createdAt`. |
| `SessionView` | `profile:Profile`, `accessExpiresAt`, `sessionExpiresAt`. Send authentication and CSRF cookies through response headers. |
| `Analysis` | `id`, `resultVersion`, `rulesetVersion`, `score:int\|null`, `band:low\|medium\|high\|null`, `coverage:usable\|limited`, `language:en\|te\|hi\|mixed\|unknown`, `signals:[{code,source,weight,reason}]`, `checks:[{code,status,reason}]`, `recommendations:[{code,text}]`, optional `candidateAmountMinor:int\|null`, `amountAmbiguous:bool`, `payment:Payment`, `modelEvidence:[{artifactId,status,indicator?}]`. Material candidate amounts derive from allowed structured values. The API maps stored reason codes to localized safe templates. |
| `Payment` | `currency:"INR"`, `amountMinor:int` (`1`–`100000000`), `beneficiaryId:Id`, `beneficiaryAlias` (1–60 characters, simulated). |
| `Incident` | `id`, `kind:message\|financial\|audio\|video`, `status:queued\|processing\|completed\|failed`, timestamps `createdAt`, `updatedAt`, `isDemoSeed`, `latestAnalysis?:Analysis`, `failureCode?`. Detail can include `transactionId?` and audit timeline `{eventType,reasonCode?,at}`. |
| `Contact` | `id`, `displayName`, `channel:email` (destination must be an assigned `@demo.invalid` inbox in local mode), `destinationHint`, `status:pending\|active\|revoked`, `eligibleAfter?`, `createdAt`, `contactVersion:int`. |
| `Verification` | `id`, `purpose:enrollment\|incident`, `contactId`, `transactionId?`, `status:pending\|confirmed\|denied\|expired\|revoked`, `deliveryStatus`, `expiresAt`, `createdAt`, `reasonCode?`. Expiry is enforced on read and mutation even before cleanup. No token/digest field. |
| `VerificationProof` | `{requestId:Id, token:string}`. Allow bounded base64url input representing a 32-byte random secret. The declared request ID and stored purpose are included in the digest check. |
| `VerificationPreview` | `purpose:enrollment\|incident`, `expiresAt`, `consentVersion?`, `payment?:{currency,amountMinor,beneficiaryAlias}`. Show scope and purpose text without revealing the owner account, source input, or full incident. |
| `Simulation` | `id`, `incidentId`, `assessmentId`, `payment:Payment`, `state`, `stateVersion:int`, `gate`, `reasonCode`, `verificationId?`, `assessmentValidUntil`, `createdAt`, `updatedAt`, `isDemoSeed`, `simulation:true`. Expose a stale `ready_for_review` hold as effective `paused` with reason and same version until state maintenance. |
| `Dashboard` | `from`, `to`, `totalAnalyzed`, `highRisk`, `riskDistribution:{low,medium,high,unassessed}`, `pendingVerifications`, `confirmedVerifications`, `deniedVerifications`, `pausedSimulations`, `includesDemoSeed`, `recommendationCodes:string[]`. All counts are integers. |

## Authentication and users (implemented)

| Method and path | Access | Request → success | Key errors |
| --- | --- | --- | --- |
| `GET /auth/csrf` | Public | No body → `200 {csrfToken}` with a signed challenge cookie. Anonymous POSTs require the challenge in `X-CSRF-Token`, its cookie, and an allowed exact Origin. | `403`, `503`. |
| `GET /auth/firebase-config` | Public | No body → public Firebase Web SDK configuration only. `Cache-Control: no-store`; never includes backend secrets. | `503` if Firebase is unavailable. |
| `POST /auth/register` | Public | `{email,password,displayName,locale?}` → `201 {status:"registered",verificationEmail:"requested"\|"failed"}`. Firebase creates the identity and sends its hosted verification action; the app does not claim inbox delivery. | `409 account_linking_required` or safe duplicate response, `422`, `429`, `503`. |
| `POST /auth/email/verify` | Public | Firebase mode returns `410 firebase_hosted_action_required`; verification happens on Firebase's hosted action page, and the verified claim syncs to MongoDB at next sign-in. | `403`, `410`, `429`. |
| `POST /auth/email/resend` | Public | `{email,password}` → generic `200 {status:"accepted"}` after Firebase's password check and verification-email request. | `401`, `403`, `422`, `429`, `503`. |
| `POST /auth/password/forgot` | Public | `{email}` → generic `200 {status:"accepted"}`. Firebase sends its hosted reset link with a one-time local session-revocation receipt as the continue URL. | `403`, `422`, `429`, `503`. |
| `POST /auth/password/reset/complete` | Public | `{state}` → `200 {status:"password_reset_completed",externalNotification:"unavailable"}`. Atomically consumes the receipt and revokes all TrustGate sessions after the hosted Firebase action returns. | `404` invalid, expired or replayed receipt, `403`, `429`. |
| `POST /auth/password/reset` | Public | Legacy local-provider route; Firebase mode returns `410` because Firebase owns password reset through its hosted action page. | `403`, `410`, `422`, `429`. |
| `POST /auth/login` | Public | `{email,password}` → `200 SessionView` and access, refresh, and CSRF cookies. | `401 invalid_credentials`, `429`. |
| `POST /auth/google` | Public | `{idToken}` → `200 SessionView`; verifies a fresh, signed, verified Google Firebase identity and creates or resolves its UID-mapped Mongo profile. | `401`, `409 account_linking_required`, `403`, `429`. |
| `POST /auth/google/migrate` | Public | `{idToken,existingPassword?}` → `200 SessionView` after a verified Google identity and either the current TrustGate password or a pending, single-use 15-minute grant created only after Firebase confirms a password reset. | `401`, `403`, `409`, `429`. |
| `POST /auth/refresh` | Refresh | Empty body → `200 SessionView` and new access/refresh cookies, atomic rotation within the existing fixed expiry window. | `401` for expired/replayed refresh, `403`, `429`. |
| `POST /auth/logout` | Owner or Refresh | Empty body → `204`, revoke current session and clear cookies. May return `204` when already signed out, with exact Origin still checked. | `403`, `503`. |
| `POST /auth/reauthenticate` | Owner | `{password}` → `200 {recentUntil}`. | `401`, `403`, `429`. |
| `POST /auth/reauthenticate/google` | Owner | `{idToken}` → `200 {recentUntil}` for a fresh Google Firebase identity matching the current owner. | `401`, `403`, `429`. |
| `POST /auth/password/change` | Recent owner | `{newPassword}` → `200 {status:"password_changed",notificationStatus}`. Revoke active sessions after a successful change. | `401`, `403`, `422`, `429`. |
| `GET /users/me` | Owner | No body → `200 Profile`. | `401`. |
| `PATCH /users/me` | Owner | `{displayName?,locale?,securityAlertsEnabled?}` with at least one field → `200 Profile`. External email alerts are unavailable. | `401`, `403`, `422`. |
| `DELETE /users/me` | Recent | No body → `202 {status:"deleting"}`. Mark the account and revoke its sessions immediately. The deletion timestamp flags the planned purge worker. | `401`, `403`, `503`. |
| `GET /system/integrations` | Owner | No body → email, Gemini and trusted-contact mode/status plus `verification:"not_tested"`. Configuration presence is not a live health or delivery check. | `401`. |

The API normalizes email addresses without contacting their domains. Firebase mode requires a verified email claim for sign-in and does not fall back to local password validation. Account ownership, provider linking, and migration use a verified Firebase identity plus the existing password where applicable; a matching email alone is never sufficient. For a legacy local profile, a successful Firebase reset continuation revokes old TrustGate sessions and creates a 15-minute, single-use grant. A fresh verified Firebase identity may consume that grant while mapping its UID to the existing profile. Recovery and resend responses avoid account enumeration. The hosted password-reset action returns a digest-only, one-time receipt that atomically revokes TrustGate sessions when the user returns. If the user closes Firebase's page before continuing, existing app sessions remain bounded by the seven-day maximum lifetime. Auth write bodies are limited to 8 KiB. A refresh replay revokes the affected session, and a `429` response includes `Retry-After`. Session listing and arbitrary session revocation are outside the owner HTTP contract.

## Analysis and beneficiary risk

| Method and path | Access | Request → success | Key errors |
| --- | --- | --- | --- |
| `POST /analysis/messages` | Owner | `{source:"sms"\|"whatsapp"\|"email", text, languageHint?:"auto"\|"en"\|"te"\|"hi"}` → `201 Incident` with analysis. Text limit 8,000 characters and ingress byte cap. | `413`, `422`, `429`. |
| `GET /analysis/messages/availability` | Owner | No body → local text-model availability and limitation status. | `401`, `503`. |
| `POST /analysis/audio` | Owner, optional | `multipart(file, consent=true, languageHint?)` → `202 Incident` queued. Audio ≤10 MiB and ≤60 seconds. | `413`, `415`, `422`, `429`, `503 feature_unavailable` or `queue_unavailable`. |
| `GET /analysis/audio/availability` | Owner | No body → audio, transcription and synthetic-voice capability states. | `401`, `503`. |

### Phase 5 financial routes

| Method and path | Access | Request and result |
| --- | --- | --- |
| `POST /beneficiaries` | Owner write | `{displayName, recipientReference, method}` → `201 Beneficiary`. |
| `GET /beneficiaries` | Owner | `status?, limit?, cursor?` → `200 Page<Beneficiary>`. Status is `active` or `archived`; omitting it includes both. |
| `GET /beneficiaries/{id}` | Owner | `200 Beneficiary`. |
| `PATCH /beneficiaries/{id}` | Owner write | `{expectedVersion, displayName?, recipientReference?, method?}` → `200 Beneficiary`. |
| `DELETE /beneficiaries/{id}` | Owner write | Query parameter `expectedVersion` → `200 Beneficiary` with archived status. |
| `POST /financial/assessments` | Owner write | Exactly one of `beneficiaryId` or `newRecipient` (the beneficiary create body); exactly one of `amount` (decimal string) or `amountMinor` (integer paise); `currency:"INR"` and `purpose`. Optional `sourceIncidentId` requires `confirmIncidentDetails:true`. Returns `201` with the financial incident and `latestAnalysis`. |
| `GET /financial/assessments/{assessment_id}` | Owner | Use `latestAnalysis.id` from the assessment response. Returns the same incident and analysis shape. |

Beneficiary responses expose a masked reference, simulator method, version, destination version, and a real eligible-completion count. Allowed methods are `simulated_transfer`, `simulated_upi` and `simulated_qr`. Purpose is one of `invoice`, `household`, `education`, `medical`, `refund` or `other`. A linked source must be an owned, retained Phase 4 message and result. Its original eligibility cutoff carries forward. Assessment findings include status, severity, reason, scoped evidence and rule version. Coverage and provisional disposition reflect missing checks. All write inputs reject unknown fields. Private responses use `Cache-Control: no-store`.

Poll job status for audio or video completion, then read the owner-scoped saved incident. Classify unsupported languages, ambiguous amounts or unavailable media as explicit evidence gaps. Credential signals may appear in the assessment while transaction creation is prohibited by policy. Video remains disabled by default until its OS isolation, resource and cleanup gates pass.

## Contacts and verification

| Method and path | Access | Request → success | Key errors |
| --- | --- | --- | --- |
| `GET /contacts` | Owner | `limit?,cursor?` → `200 {items,nextCursor,transportMode}`. Contact records expose a masked destination and the transport used. | `400`, `401`. |
| `POST /contacts` | Recent | `{displayName,channel:"email",destination,invitationAuthorized?}` → `202 {contact,verification,transportMode}`. Backend configuration selects `demo` or `email`. Demo accepts only four assigned @demo.invalid destinations. Email mode requires verified owner email and `invitationAuthorized:true`. | 403, 409, 422, 429, 503. |
| `POST /contacts/{id}/replacement` | Recent | `{expectedVersion,displayName,channel:"email",destination,invitationAuthorized?}` → `202` after atomic revocation of the old contact and pending capabilities, then consent invitation for the replacement. | 404, 409, 422, 429, 503. |
| `DELETE /contacts/{id}` | Recent | `If-Match` contact version → `204` after revocation. Can revoke pending contacts. | `404`, `409`, `428` if missing version. |
| `POST /simulated-transactions/{id}/verifications` | Recent, Key | Required Idempotency-Key plus {contactId,expectedContactVersion,expectedTransactionVersion} -> 202 Verification. Revalidates the current simulation, financial and risk assessments, source versions, beneficiary, destination and expiry. Capability window is at most 15 minutes and is capped by assessment expiry. | 404, 409, 422, 429. |
| `GET /verifications` | Owner | status?,purpose?,transactionId?,limit?,cursor? -> 200 Page<Verification> without capability values. | 400, 401. |
| `GET /verifications/{id}` | Owner | No body → owner-scoped verification detail with saved binding versions/digests, a financial context only when its simulation snapshot still matches, and a time-ordered timeline read from retained `audit_logs` events. No state history is inferred and no capability is returned. | `404`, `409` for an invalid saved snapshot. |
| `GET /public/demo-inbox` | Synthetic demo | `destination:DemoDestination` → `200 {transport:"isolated_demo_inbox",identityAssurance:"synthetic_only",items}`. Enabled only in the configured development/test demo mode. | 404, 429. |
| `POST /public/verification/preview` | Capability | Exact allowed browser Origin and VerificationProof -> 200 VerificationPreview without changing state. | 403, 404, 429. |
| `POST /public/verification/enrollment-response` | Capability | Exact allowed Origin, VerificationProof, and `{decision:accept or decline,consentVersion}` → 204. Acceptance records consent and starts the 24-hour cooling period. | 403, 404, 422, 429. |
| `POST /public/verification/incident-response` | Capability | Exact allowed Origin, VerificationProof, and {decision:confirm or deny} -> 204 after a committed write. The response alone leaves the transaction paused. | 403, 404 for an unusable capability or binding, 429, 503. |
The default is the isolated synthetic inbox, which accepts four fixed @demo.invalid destinations. Anyone who knows one of those labels can inspect its in-memory messages; it is not a private mailbox or identity provider. Demo links disappear at API restart and pending demo requests are revoked. Demo mode cannot send to real addresses. External trusted-contact email is unavailable; Firebase account email is not used for contact invitations.

Contact confirmation is evidence for one exact saved request and does not change transaction state. The owner must reauthenticate and make a separate final decision. Completion updates only the simulator. On denial, expiry, stale evidence, contact revocation, replacement, cancellation, unavailable delivery, or changed request details, the simulation cannot complete. Contact details still use the Phase 9 local subkey derived from the auth digest secret; independent production key management remains future work.

## Simulation, incident history, and dashboard

| Method and path | Access | Request → success | Key errors |
| --- | --- | --- | --- |
| `POST /simulated-transactions` | Owner write, Key | `{incidentId,assessmentId}` → `201 Simulation`. Build the immutable snapshot from the stored fresh assessment. Same key and request returns `200` with `replayed:true`. | `404`, `409 assessment_stale`, `assessment_already_used` or `idempotency_conflict`, `422 credential_disclosure`, `429`. |
| `GET /simulated-transactions` | Owner | `state?,beneficiaryId?,fromDate?,toDate?,limit?,cursor?` → `200 Page<Simulation>`. The UTC date bounds are inclusive start and exclusive end. | `400`, `401`, `404`, `422`. |
| `GET /simulated-transactions/{id}` | Owner | No body → `200 Simulation`. | `404`. |
| `POST /simulated-transactions/{id}/review` | Recent | {decision:cancel or complete,expectedVersion} -> 200 Simulation. Cancellation is terminal. Completion requires a fresh owner review, current bindings, and any required confirmed contact response; it changes only the simulated record. | 403, 404, 409 state_conflict, 422, 429. |
| `GET /incidents` | Owner | `kind?,status?,q?,fromDate?,toDate?,limit?,cursor?` → `200 Page<Incident>`. `q` searches the bounded stored preview. Date bounds use UTC calendar days, inclusive start and exclusive end. | `400`, `401`, `422`, `429`. |
| `GET /incidents/{id}` | Owner | No body → `200 Incident` with sanitized detail and bounded timeline. | `404`. |
| `GET /incidents/{id}/analysis` | Owner | No body → `200 Analysis` for the latest saved result. | `404`. |
| `GET /dashboard` | Owner | No query parameters -> 200 Dashboard with saved activity, payment states, a 14-day UTC timeline and verificationSummary:{activeContacts,pending,confirmed,denied,expired,revoked}. Counts cover incident requests, not enrollment proofs. | 401, 429, 503. |
| `POST /ai/explanations` | Owner write | `{incidentId?,consent,question?,language?}` → general guidance or an explanation of the owner's saved analysis. `language` accepts `en`, `hi` or `te` for a Gemini request. Modes are `local_only`, `gemini`, `rule_fallback`, and `provider_unavailable`. Responses carry `financialAuthority:"none"` and `paymentSimulationOnly:true`. | `401`, `404`, `422`, `429`. |

Dashboard periods are [from,to) on record creation, within the trailing 90 days and with current status as of read time. totalAnalyzed is the number of incidents in range with a completed analysis. Risk counts use the latest result per such incident, including unassessed for a null band. The Phase 9 verification summary excludes enrollment, counts retained owner-scoped incident records, and treats expired pending requests as expired before TTL cleanup. Paused summaries use effective state. Aggregation preserves demo-seed labeling.

Analysis JSON reports are generated in the browser from the actual owner-scoped saved incident response; there is no separate report-generation API or HTML report endpoint. Verification detail uses the same owner-protected read for its persisted event timeline, binding metadata and available simulator context. The verification JSON export is an explicit minimized projection, and the print action uses the browser's native **Save as PDF** flow. A mismatched simulator snapshot is omitted and reported as unavailable; no capability, private destination, raw contact address, or provider payload is exported.

The explanation route requires an explicit per-request consent value and an owner-scoped saved incident ID. It sends minimized structured findings, coverage, limitations and a redacted optional question to Gemini; raw message text, transcripts, audio, payment amounts, recipient details and arbitrary account data are excluded. The response is untrusted advisory output and cannot change financial policy or simulation state. If Gemini is disabled or fails, a separately labeled local rule-based explanation is returned. The current explanation is English; Hindi/Telugu generation has not been evaluated. Provider configuration and exact setup steps are documented in [EMAIL_AI_SETUP.md](EMAIL_AI_SETUP.md).

Phase 5 history uses owner-and-filter-bound cursors, 20 items by default and a maximum of 50. Finance uses a shared database-backed limit of 20 writes and 60 reads per owner per default 60-second window, independent of message and auth limits. Replays of a committed request use the read budget. A Phase 5 request key is 16–128 ASCII letters, digits, underscores or hyphens. A review response can show `paused` immediately when its assessment expires. Payment values, state and gate are server-owned.

## Pilot rate limits and operational behavior

Starting limits, subject to measured adjustment. Rate-limit expensive routes before parsing or queueing where possible. Use edge IP limits and shared application limits for a hosted multi-worker deployment. For a one-process local demo, bounded in-memory limits are sufficient for demonstration and may reset at restart. Trust proxy-provided client identity only from configured ingress. Counters use bounded TTL and safe account/destination digests.

| Operation | Proposed starting limit |
| --- | --- |
| Registration, login, reauthentication | 5 attempts/minute by endpoint and IP/account key where applicable, plus graduated backoff without permanent lockout. |
| Refresh | 10 attempts/minute per session and edge IP safety limit. |
| Message, financial and simulation writes | 20 analysis calls/minute and 10 simulation writes/minute per owner, separate from auth. |
| Media admission | 3 uploads/10 minutes and one active job per owner, with global queue cap of 10 and one active decoder job on pilot host. |
| Contacts and verification starts | 3 starts/10 minutes per owner and normalized destination, plus one pending per transaction and a maximum of 3 delivery attempts per transaction across explicit requests. |
| Capability calls and owner reads | 10 capability calls/minute per request and IP with an independent edge limit, 60 owner reads/minute with conservative endpoint limits. |

## Phase 10 video route as implemented

`GET /api/v1/analysis/video/availability` is owner-authenticated. `POST /api/v1/analysis/video` requires a writable owner, same-origin CSRF, one streamed multipart file, `consent=true`, and `Idempotency-Key`. The default upload limit is 25 MiB; duration is limited to 60 seconds, dimensions to 1920×1080, and sampled frames to 32. New uploads return `202` with `jobId` and a `Location` status URL. `GET /api/v1/analysis/video/jobs/{id}` polls an owner-scoped state (`queued`, `running`, `ready`, `failed`, `cancelled`, or `completed`). `POST /api/v1/analysis/video/jobs/{id}/cancel` cancels only a queued job; a running job returns `409 video_job_not_cancellable`. `POST /api/v1/analysis/video/jobs/{id}/complete` persists a ready result after a separate owner-authenticated request. Exact completed replay returns `200`; conflicting idempotency returns `409`; full queue or unavailable worker returns `503`.

The MongoDB transaction-backed counter caps waiting jobs at ten. Media processing uses a worker-only database identity and a cancellable child process. Video remains disabled by default because Linux deployment isolation, egress enforcement, resource limits, and the independent cleanup schedule have not been verified. See the [Phase 7 integration contract](PHASE_7_INTEGRATION_CONTRACT.md) and [Phase 10 report](PHASE_10_IMPLEMENTATION_REPORT.md).
