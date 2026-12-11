# Trusted contact guide

TrustGate AI uses trusted contacts only to review a saved, simulated request. A contact response never authorizes a real payment or completes the simulator by itself.

## Choose the delivery mode

The backend reports the mode on **Trusted contacts**:

- **Demo** uses four fixed `@demo.invalid` labels and an in-memory inbox. It sends no email and proves no person's identity. Demo is permitted only in development and tests.
- **Email** sends an invitation through Resend after the owner confirms that the recipient already agreed to receive it. The service must have the required Resend sender, API key, tracking setting, and signed webhook secret. If any gate is missing, delivery is unavailable; the app does not fall back to demo.
- **Disabled** means contact enrollment and requests cannot start.

Do not enter a real address in demo mode. Do not use one mailbox controlled by both parties to claim independent review.

## Enroll and review

1. Sign in and open **Trusted contacts**.
2. Choose a synthetic demo destination or, when email mode is enabled, enter the consenting recipient's address. Email mode requires a verified owner account address and recent password reauthentication.
3. The recipient opens the one-time invitation and explicitly accepts or declines. An email link establishes control of that inbox only; it does not prove who the person is.
4. Acceptance starts a 24-hour cooling period. The server checks eligibility against the assessment cutoff.
5. For a paused simulated request, use **Independent verification** and choose an eligible contact. The request is tied to the saved financial and risk assessments, amount in INR paise, beneficiary/destination versions, simulation snapshot, and expiry.
6. The contact opens the link, checks the request, and explicitly confirms or denies it. GET/preview does not record a decision.
7. The owner must reauthenticate and separately review the still-paused simulator. Confirmation does not bypass credential restrictions or stale evidence checks.

Contact invitations expire after 30 minutes. Incident requests expire within 15 minutes and no later than their saved assessment deadline. Capabilities are single-use, and changing or revoking a contact invalidates its pending links.

## Read the statuses

`Accepted by Resend` records provider API acceptance. `Sent` records a provider send event. `Delivered` means the recipient's mail server accepted the message, not that it reached an inbox or was read. Mailbox receipt needs recipient confirmation. A contact's explicit response is a separate saved state.

Dashboard counts and history are read from the current account's saved records. If records or provider status are unavailable, the UI must show an unavailable or empty state.

## Local startup

From the isolated Phase 9 worktree, use the checked-out Node 24 runtime and the worktree's own Python environment. The Phase 9 database uses port `27029`, database `trustgate_ai_phase9_dev`, and the worktree-local `.local` directory. See [DEVELOPMENT_SETUP.md](DEVELOPMENT_SETUP.md#phase-9-isolated-worktree).
