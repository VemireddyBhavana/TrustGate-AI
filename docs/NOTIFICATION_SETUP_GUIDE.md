# Notification setup guide

## Current behavior

Firebase Authentication sends account verification and password-reset emails. It does not send TrustGate-specific welcome, password-change, security-alert, financial, trusted-contact, or independent-review notices.

The custom external mail integration and its provider dependencies have been removed. These notice types report unavailable; the application must not mark them as accepted, delivered, or received. Do not add a second mail provider to account flows.

TrustGate contact and independent-review notifications remain in the isolated, synthetic demo inbox. The workflow is available only in local development and tests, accepts fixed @demo.invalid destinations, and never contacts real people. Set TRUSTED_CONTACT_MODE=demo or disabled.

## Security boundary

An in-app status or Firebase account email does not prove a trusted contact's identity or consent. The contact must make a separate response tied to the exact saved simulation snapshot. A confirmation cannot complete a payment; the account owner must reauthenticate and make a separate simulator decision. Payments remain simulated.

No webhook, public delivery endpoint, external sender, mail tracking, SMS, or WhatsApp fallback is configured. Account email delivery and inbox receipt are distinct: only the Firebase response indicates provider acceptance, and only the mailbox owner can confirm receipt. See EMAIL_DELIVERY_GUIDE.md and FIREBASE_AUTH_SETUP.md.