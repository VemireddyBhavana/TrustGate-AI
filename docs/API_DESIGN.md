# Planned REST API

Base path `/api/v1`. All endpoints below are proposed. Use JSON unless marked multipart and HTTPS on the app origin. ISO 8601 UTC timestamps end in `Z`. An `Id` is an opaque ObjectId string, never a substitute for access control. API fields use camel case. Persist validated schemas using the conventions in [DATABASE_DESIGN.md](DATABASE_DESIGN.md).

## Protocol and access

- **Owner** requires a signed access JWT cookie and an active server session. Derive the owner from that session. **Recent** also requires a password reauthentication within five minutes. **Refresh** requires the live refresh cookie and CSRF, even after the access JWT expires. **Public** means no owner credentials. **Capability** is limited to one verification request and action, and uses the JSON body secret. Reject browser writes with a missing or mismatched exact Origin. Authenticated writes and refresh also require a session-bound `X-CSRF-Token`. Use `Cache-Control: no-store` on auth, private, and capability responses.
- Successful bodies contain the indicated schema or `{items, nextCursor}` for paginated lists. Cursor is opaque and scoped to actor, filters and ordering. Use `limit` 1–50, default 20, stable timestamp/ID order. Unknown fields are rejected. JSON text ingress is capped at 32 KiB, collection queries use bounded filters, and credentials are redacted from errors.
- Mutating creates marked **Key** accept required `Idempotency-Key`, an opaque 16–128 ASCII character request key. Scope it to owner and route. An identical retry returns the original resource with its current safe representation. A changed request with the same key returns `409`. Persist the key digest, request fingerprint, resource, and audit in the same database transaction. Contact replacement, enrollment, cancellation, and review have their own preconditions and do not silently repeat. Clients read state after an ambiguous response to one of those actions.
- Common error schema is `{error:{code,message,correlationId}}`. `400` malformed input, `401` invalid/missing session, `403` CSRF or reauthentication required, `404` absent or outside owner scope, `409` state conflict, `413` body limit, `415` unsupported media, `422` field or semantic validation, `429` throttled with `Retry-After`, `503` dependency/queue unavailable. Hide underlying parser and provider details. Public invalid, mismatched, expired and consumed capabilities yield the same `404 verification_unavailable`.

## Shared response and command schemas

`Page<T>` has `items:T[]` and `nextCursor:string|null`. Optional fields below use `?`.

| Type | Fields |
| --- | --- |
| `Profile` | `id`, `email`, `displayName` (1–80 chars), `locale` (`en`, `te`, `hi`), `createdAt`. |
| `SessionView` | `profile:Profile`, `accessExpiresAt`, `sessionExpiresAt`. Send authentication and CSRF cookies through response headers. |
| `Analysis` | `id`, `resultVersion`, `rulesetVersion`, `score:int\|null`, `band:low\|medium\|high\|null`, `coverage:usable\|limited`, `language:en\|te\|hi\|mixed\|unknown`, `signals:[{code,source,weight,reason}]`, `checks:[{code,status,reason}]`, `recommendations:[{code,text}]`, optional `candidateAmountMinor:int\|null`, `amountAmbiguous:bool`, `payment:Payment`, `modelEvidence:[{artifactId,status,indicator?}]`. Material candidate amounts derive from allowed structured values. The API maps stored reason codes to localized safe templates. |
| `Payment` | `currency:"INR"`, `amountMinor:int` (`1`–`100000000`), `beneficiaryId:Id`, `beneficiaryAlias` (1–60 characters, simulated). |
| `Incident` | `id`, `kind:message\|financial\|audio\|video`, `status:queued\|processing\|completed\|failed`, timestamps `createdAt`, `updatedAt`, `isDemoSeed`, `latestAnalysis?:Analysis`, `failureCode?`. Detail can include `transactionId?` and audit timeline `{eventType,reasonCode?,at}`. |
| `Contact` | `id`, `displayName`, `channel:demo\|email`, `destinationHint`, `status:pending\|active\|revoked`, `eligibleAfter?`, `createdAt`, `contactVersion:int`. |
| `Verification` | `id`, `purpose:enrollment\|incident`, `contactId`, `transactionId?`, `status:pending\|confirmed\|denied\|expired\|revoked`, `deliveryStatus`, `expiresAt`, `createdAt`, `reasonCode?`. Expiry is enforced on read and mutation even before cleanup. No token/digest field. |
| `VerificationProof` | `{requestId:Id, token:string}`. Allow bounded base64url input representing a 32-byte random secret. The declared request ID and stored purpose are included in the digest check. |
| `VerificationPreview` | `purpose:enrollment\|incident`, `expiresAt`, `consentVersion?`, `payment?:{currency,amountMinor,beneficiaryAlias}`. Show scope and purpose text without revealing the owner account, source input, or full incident. |
| `Simulation` | `id`, `incidentId`, `assessmentId`, `payment:Payment`, `state`, `stateVersion:int`, `gate`, `reasonCode`, `verificationId?`, `assessmentValidUntil`, `createdAt`, `updatedAt`, `isDemoSeed`, `simulation:true`. Expose a stale `ready_for_review` hold as effective `paused` with reason and same version until state maintenance. |
| `Dashboard` | `from`, `to`, `totalAnalyzed`, `highRisk`, `riskDistribution:{low,medium,high,unassessed}`, `pendingVerifications`, `confirmedVerifications`, `deniedVerifications`, `pausedSimulations`, `includesDemoSeed`, `recommendationCodes:string[]`. All counts are integers. |

## Authentication and users

| Method and path | Access | Request → success | Key errors |
| --- | --- | --- | --- |
| `POST /auth/register` | Public | `{email,password,displayName,locale?}` → `201 {status:"registered"}`. Normalize email, validate password bounds of 15–128 characters plus a 512-byte limit, and use a controlled demo email namespace. | `409 registration_unavailable` safe duplicate response, `422`, `429`. |
| `POST /auth/login` | Public | `{email,password}` → `200 SessionView` and access, refresh, and CSRF cookies. | `401 invalid_credentials`, `429`. |
| `POST /auth/refresh` | Refresh | Empty body → `200 SessionView` and new access/refresh cookies, atomic rotation within the existing fixed expiry window. | `401` for expired/replayed refresh, `403`, `429`. |
| `POST /auth/logout` | Owner or Refresh | Empty body → `204`, revoke current session and clear cookies. May return `204` when already signed out, with exact Origin still checked. | `403`, `503`. |
| `POST /auth/reauthenticate` | Owner | `{password}` → `200 {recentUntil}`. | `401`, `403`, `429`. |
| `GET /users/me` | Owner | No body → `200 Profile`. | `401`. |
| `PATCH /users/me` | Owner | `{displayName?,locale?}` with at least one field → `200 Profile`. | `401`, `403`, `422`. |
| `DELETE /users/me` | Recent | No body → `202 {status:"deleting"}`, revoke access immediately and schedule data purge. | `401`, `403`, `503`. |

The MVP email field is a demo login identifier. Account email changes, password recovery, and public account registration require separate design. Contact channel ownership is proven independently under the enrollment workflow.

## Analysis and beneficiary risk

| Method and path | Access | Request → success | Key errors |
| --- | --- | --- | --- |
| `POST /analysis/messages` | Owner | `{source:"sms"\|"whatsapp"\|"email", text, languageHint?:"auto"\|"en"\|"te"\|"hi"}` → `201 Incident` with analysis. Text limit 8,000 characters and ingress byte cap. | `413`, `422`, `429`. |
| `POST /analysis/audio` | Owner, optional | `multipart(file, consent=true, languageHint?)` → `202 Incident` queued. Audio ≤10 MiB and ≤60 seconds. | `413`, `415`, `422`, `429`, `503 feature_unavailable` or `queue_unavailable`. |
| `POST /analysis/video` | Owner, optional | `multipart(file, consent=true, languageHint?)` → `202 Incident` queued. Video ≤25 MiB, ≤60 seconds and ≤720p. | Same as audio. |
| `POST /financial/assessments` | Owner | `{sourceIncidentId?, amountMinor, currency:"INR", beneficiaryId?, beneficiaryAlias?}` with exactly one beneficiary selector → `201 Incident` with analysis. Optional source must be an owner-scoped, completed message/audio/video scan. Keep its earlier eligibility cutoff. | `404`, `409 source_not_ready`, `422`, `429`. |
| `GET /beneficiaries` | Owner | `limit?,cursor?` → `200 Page<{id,displayAlias,lastUsedAt}>`. | `400`, `401`. |

Poll incident detail for media completion. Classify unsupported languages, ambiguous amounts or unavailable media as explicit evidence gaps. Credential signals may appear in the assessment while the transaction create is prohibited by policy. Keep media endpoints disabled until security and capability gates pass.

## Contacts and verification

| Method and path | Access | Request → success | Key errors |
| --- | --- | --- | --- |
| `GET /contacts` | Owner | `limit?,cursor?` → `200 Page<Contact>`. | `400`, `401`. |
| `POST /contacts` | Recent | `{displayName,channel,destination}` → `202 Contact` pending. Queue 30-minute enrollment proof. Demo accepts only assigned synthetic destinations. | `403`, `409`, `422`, `429`. |
| `POST /contacts/{id}/replacement` | Recent | `{expectedVersion,displayName,channel,destination}` → `202 Contact` for new pending record after atomic revocation of active original. | `404`, `409`, `422`, `429`. |
| `DELETE /contacts/{id}` | Recent | `If-Match` contact version → `204` after revocation. Can revoke pending contacts. | `404`, `409`, `428` if missing version. |
| `POST /simulated-transactions/{id}/verifications` | Recent, Key | `{contactId,expectedVersion}` → `202 Verification`. Requires a fresh, paused transaction, a contact consented and cooled before cutoff, and an eligible request state. Window ≤15 minutes and capped by assessment expiry. | `404`, `409`, `422`, `429`. |
| `GET /verifications` | Owner | `status?,purpose?,limit?,cursor?` → `200 Page<Verification>`. | `400`, `401`. |
| `GET /verifications/{id}` | Owner | No body → `200 Verification`. | `404`. |
| `POST /public/verification/preview` | Capability | `VerificationProof` → `200 VerificationPreview` without changing state. | `404`, `429`. |
| `POST /public/verification/enrollment-response` | Capability | `VerificationProof` plus `{decision:"accept"\|"decline", consentVersion}` → `204`. Acceptance explicitly attests to consent. The contact becomes active and begins its cooling period. | `404`, `422` for invalid consent schema, `429`. |
| `POST /public/verification/incident-response` | Capability | `VerificationProof` plus `{decision:"confirm"\|"deny"}` → `204` after a committed write. | `404` if capability/binding no longer usable, `429`, `503`. |

Public GET of the generic review page serves static UI and makes no state change. Neither the owner nor a notification callback can use owner REST routes to confirm a contact request. On denial or expiry, a paused transaction remains restricted. After `revoked` from a failed/uncertain delivery, an explicit new request with a new key is permitted only if current policy and limits allow it. An owner polling response never reveals full destination or secret.

## Simulation, incident history, and dashboard

| Method and path | Access | Request → success | Key errors |
| --- | --- | --- | --- |
| `POST /simulated-transactions` | Owner, Key | `{incidentId,assessmentId}` → `201 Simulation`. Require fresh financial result and take all payment values from its stored immutable snapshot. | `404`, `409 assessment_stale` or existing simulation, `422 credential_disclosure`, `429`. |
| `GET /simulated-transactions` | Owner | `state?,limit?,cursor?` → `200 Page<Simulation>`. | `400`, `401`. |
| `GET /simulated-transactions/{id}` | Owner | No body → `200 Simulation`. | `404`. |
| `POST /simulated-transactions/{id}/review` | Recent | `{decision:"complete"\|"cancel",expectedVersion}` → `200 Simulation`. Completion requires current eligible state. Cancellation is permitted for a paused or reviewable simulation. | `404`, `409 state_conflict` or `verification_required`, `422`, `429`. |
| `GET /incidents` | Owner | `kind?,status?,limit?,cursor?` → `200 Page<Incident>`. | `400`, `401`. |
| `GET /incidents/{id}` | Owner | No body → `200 Incident` with sanitized detail and bounded timeline. | `404`. |
| `GET /incidents/{id}/report` | Owner, optional | No body → `200 {incident:Incident, methodology, limitations:string[]}`. HTML rendering uses safe text components. | `404`, `503 feature_unavailable`. |
| `GET /dashboard` | Owner | `from?,to?` within a 90-day span, defaults to trailing 30 days → `200 Dashboard`. | `400`, `401`, `429`. |

Dashboard periods are `[from,to)` on record creation, within the trailing 90 days and with current status as of read time. `totalAnalyzed` is the number of incidents in range with a completed analysis. Risk counts use the latest result per such incident, including `unassessed` for a null band. Verification counts exclude enrollment. Paused summaries use effective state. Aggregation uses retained, owner-scoped records and preserves seed labeling.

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
