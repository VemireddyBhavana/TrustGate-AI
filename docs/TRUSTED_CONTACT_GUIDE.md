# Trusted contact guide

TrustGate AI uses trusted contacts only to review one saved simulated request. A contact response never authorizes a real payment or completes the simulator by itself.

## Local demo mode

The local implementation supports only the isolated synthetic inbox:

- It accepts four fixed @demo.invalid destinations.
- Demo messages are kept in process memory and disappear when the API restarts.
- A synthetic inbox is not a private mailbox and does not prove a person's identity.
- Do not enter a real person's email address. External trusted-contact email is unavailable.
- Keep TRUSTED_CONTACT_MODE=demo for the local simulation. The backend also supports disabled mode.

## Enroll and review

1. Sign in and open Trusted contacts at http://localhost:5173/contacts.
2. Reauthenticate, choose a fictional label, select one assigned synthetic destination, and request consent.
3. Open the isolated demo inbox at http://localhost:5173/demo-inbox, choose that destination, and use the one-time invitation. Acceptance starts a 24-hour cooling period.
4. After an eligible contact and current central risk assessment exist, open Independent verification and choose the paused simulation. Recent authentication is required.
5. The demo contact checks the exact request and explicitly confirms or denies it. A preview does not record a decision.
6. The owner reauthenticates and makes a separate final decision. Confirmation alone never changes payment state.

Contact invitations expire after 30 minutes. Incident requests expire within 15 minutes and no later than their assessment deadline. Capabilities are single-use. Changing or revoking a contact invalidates pending links.

## Read the statuses

Demo delivery means a synthetic message was placed in the local demo inbox. It does not mean an email was sent. External notification delivery is unavailable. Dashboard counts and history come from the current account's saved records; missing records or services appear as unavailable or empty.

For account verification and password recovery, Firebase sends its own account emails. Those emails are not used for trusted-contact invitations. See FIREBASE_AUTH_SETUP.md and EMAIL_DELIVERY_GUIDE.md.

## Local service ports

The current project uses MongoDB on port 27028, FastAPI on 8000, and Vite on 5173. See DEVELOPMENT_SETUP.md for the existing startup workflow and the Phase 9 isolated-worktree note.