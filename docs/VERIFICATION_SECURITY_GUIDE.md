# Verification security guide

## What the workflow proves

An accepted email invitation proves that a one-time link reached someone with access to that email channel. It does not prove legal identity or that the recipient is independent from the account owner. In demo mode, the fixed synthetic inbox proves neither identity nor private mailbox ownership.

## Binding and enforcement

The backend derives the owner from the active session. It stores contact name and destination encrypted with a purpose-derived local key and stores only a digest of each random verification capability. The browser removes the capability fragment before making its read-only preview call; explicit POSTs are required for consent, confirmation, or denial.

An incident capability is bound to the contact and consent versions, paused simulator version and digest, current financial assessment and version, current risk assessment and policy/normalization versions, beneficiary and destination version, source versions, exact INR paise amount, simulation method/purpose, and expiry. The server rechecks those values at preview, response, and owner review. A changed or expired binding cannot satisfy the current request.

MongoDB transactions atomically consume a capability, save its decision, update related contact or simulation state, and write the audit event. Competing responses have one winner. Responses are account-independent, but read access to contacts, requests, and history remains owner-scoped.

The owner timeline and report read persisted, retained audit records scoped to the verification, its related contact/correlation, and the bound simulator. Missing events are shown as missing rather than reconstructed from status. The report includes financial context only if the saved simulator snapshot digest still matches the immutable verification binding.

## Decision boundary

Contact confirmation is advisory evidence only. A denial, credential disclosure, failed/unknown delivery, unavailable contact, stale record, expiry, or cancellation cannot be overridden by the contact. The owner must reauthenticate for a separate review, and that review changes only the simulated payment record. No real financial rail is connected.

Gemini output and any experimental media result do not set this workflow's financial authority. Demo delivery and live email delivery are distinct transport modes; a capability is usable only while its recorded transport matches the current enabled mode.

## Operations and limits

- Use short-lived, purpose- and request-bound, single-use capabilities. Never log or persist raw links.
- The API clears volatile demo messages and revokes pending demo requests after restart. A live email send left in an unknown state after interruption fails closed.
- Resend webhooks use the untouched request body, signature and timestamp validation, event-ID deduplication, and a 64 KiB body cap. Only sanitized event metadata and provider IDs are retained; raw payloads are not.
- Contact change/revocation invalidates pending links. Email mode requires prior recipient permission, disabled open/click tracking, and signed delivery-event configuration. The owner remains responsible for confirming mailbox receipt.
- Contact encryption currently derives its subkey from the local authentication digest secret. This is suitable only for the local prototype; an independent managed key and rotation lifecycle are future deployment requirements.
- The current app accepts only `development` and `test`. No public production deployment, public HTTPS callback, independent recipient delivery, or complete Chrome walkthrough has been verified for this checkpoint.

## Evidence covered by automated tests

The Phase 9 MongoDB suite covers consent, encrypted stored fields, cooling, exact binding, denied and confirmed outcomes, separate owner review, stale/expired links, replay, concurrency, cancellation, replacement, revocation, and cross-account reads. Tests use a dedicated local replica set and synthetic accounts; they do not prove an external email arrived or a real person's identity.
