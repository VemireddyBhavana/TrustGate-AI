# Notification setup guide

## Current state

The Phase 9 code supports a gated Resend email transport. This checkpoint did not send a trusted-contact message or verify live settings through an authenticated integration-status response. No authorized independent recipient and consent were available; provider methods are covered with mocks only. Do not paste credentials into chat or commit them.

The `Twilio` SDK/adapter is not present. SMS and WhatsApp remain disabled and are not fallbacks for email. Twilio message sending requires an authorized sender; outbound message states and callbacks are separate signals. See the [official Messages API](https://www.twilio.com/docs/messaging/api/message-resource) and [webhook security guidance](https://www.twilio.com/docs/usage/api-security-reference-guide/webhook).

## Resend prerequisites

The owner must configure all of the following outside Git:

1. Add a domain the owner controls to Resend and publish the exact DNS records Resend supplies. Resend requires a verified domain before sending; its dashboard reports SPF/DKIM and domain state. A new paid domain is not required if the owner already has a suitable domain. See [Resend verified domains](https://resend.com/docs/dashboard/domains/introduction).
2. Choose a sender address on that verified domain and configure its API key in the ignored local backend configuration. Keep the key private and do not print it.
3. Disable **open and click tracking** for the selected sender domain before sending. Open pixels and link redirects add third-party observation to a security capability link; the owner must confirm the domain setting. Tracking is configured per sending domain in Resend [domain settings](https://resend.com/changelog/update-click-open-tracking-via-api).
4. Create a Resend webhook for the relevant `email.sent`, `email.delivered`, `email.delivery_delayed`, `email.bounced`, `email.complained`, `email.failed`, and `email.suppressed` events. Store its signing secret only in ignored backend configuration. Resend requires raw-body signature verification; this application validates the Svix headers and rejects stale or duplicate events. See [verify webhook requests](https://resend.com/docs/webhooks/verify-webhooks-requests).
5. Run the app behind a publicly reachable HTTPS endpoint before expecting webhooks. This branch currently allows only `development` and `test`, so it is not a production host. Local loopback URLs cannot receive Resend callbacks and cannot provide a usable public contact link.
6. Set `TRUSTED_CONTACT_MODE=email` only after the above prerequisites are satisfied. Also set `ENABLE_LIVE_EMAIL=true`, `RESEND_API_KEY`, `RESEND_FROM_ADDRESS`, `RESEND_CONTACT_TRACKING_DISABLED=true`, and `RESEND_WEBHOOK_SECRET` in ignored local backend config. Verify mode through the signed-in system status page. Missing configuration yields `disabled`; it never falls back to demo.
7. Obtain the contact's explicit permission before entering the address. The app additionally requires a verified owner email and a per-invitation consent checkbox. Send only to that consenting recipient. Do not send a test message without recipient consent.

The current app reports the Resend API result and authenticated webhook events separately. Provider acceptance is not mail-server delivery. A `delivered` event means the recipient server accepted the message; it does not prove inbox placement. Record mailbox receipt only when the recipient confirms it. Record the one-time contact response separately again. Webhooks do not establish identity.

## Keep delivery gated

`TRUSTED_CONTACT_MODE=demo` is for local synthetic data only. `disabled` is the safest state when live delivery has not been configured. The project does not authorize payment, store raw verification links, or automatically retry an ambiguous Resend send. If a send outcome is unknown after a restart, that capability is unusable and must be replaced by a new owner-initiated request.
