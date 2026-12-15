# Email delivery guide

## Firebase account email

Firebase Authentication is the only configured external email provider. It sends account verification and password-reset messages through its built-in hosted action pages. TrustGate AI does not host a custom action handler and does not use a separate email API provider.

The application can request an email action from Firebase, but its generic HTTP response does not establish provider acceptance or mailbox arrival. Record these separately:

1. Application request: TrustGate submitted a Firebase Authentication request.
2. Provider response: Firebase accepted or rejected that request.
3. Inbox receipt: the authorized mailbox owner confirms the message arrived.
4. Action completion: the user completes Firebase's hosted verification or reset page.

No inbox delivery should be claimed until the mailbox owner confirms it. An HTTP 200 from TrustGate alone is not mailbox evidence.

## External notification scope

The custom Resend integration, its API dependency, webhook endpoint, webhook verifier, and Resend configuration have been removed. Firebase Authentication does not send TrustGate-specific messages such as welcome, password-change, security alert, financial alert, trusted-contact invitation, or independent-review notification. Their external delivery status is unavailable; the product must not mark an unavailable notification as accepted or delivered.

Saved security findings remain in the authenticated app. Trusted-contact and independent verification actions remain limited to the isolated synthetic demo inbox. No external contact is emailed. Keep TRUSTED_CONTACT_MODE=demo for local development.

## Firebase templates and configuration

Firebase-hosted default verification and password-reset pages are used because the project owner reports that template customization is unavailable. No custom action URL, SMTP provider, sending domain, or paid service is needed for the current integration. Setup and local-origin configuration are in FIREBASE_AUTH_SETUP.md.

The Firebase Web API key and App ID are public client settings. The ignored backend/.env also contains private database and application authentication material; never print or commit the file. Remove obsolete ENABLE_LIVE_EMAIL and RESEND_* entries from private configuration. These values are not recognized by the application.

## Verification status

The current provider request, mailbox, browser, and automated test evidence is recorded in FIREBASE_AUTHENTICATION_REPORT.md. A mocked provider test is not real Firebase acceptance. The inbox owner must manually confirm message receipt and complete the hosted action before those results are marked as passed.