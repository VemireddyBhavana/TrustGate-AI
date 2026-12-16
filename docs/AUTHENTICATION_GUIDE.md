# Authentication guide

TrustGate AI uses Firebase Authentication for email/password and Google identity. MongoDB stores the application profile and feature records. The backend verifies Firebase ID-token signatures and claims, maps the Firebase UID to one MongoDB user, then issues the application's own Secure, HttpOnly session cookies. Browser app sessions are checked against active MongoDB session and user state on protected requests.

## Create an account and verify email

Open http://localhost:5173/register. Use an email you control and a passphrase of at least 15 characters. Firebase sends a verification link that opens its hosted action page. Complete the action there and follow its continue link back to TrustGate AI. Sign in after returning; the backend synchronizes the verified claim into the MongoDB profile.

The /verify-email page explains the hosted flow. It is not a custom token handler. To resend a verification message, open /resend-verification and enter the Firebase account password. TrustGate sends the request to Firebase; the generic response does not prove inbox delivery.

## Sign in with email/password or Google

Use http://localhost:5173/login. Continue with Google opens Firebase's official popup. The server validates the Firebase token and derives the UID and verified email from signed claims; it ignores any identity fields supplied by the browser.

If a matching legacy TrustGate account exists, matching email alone does not link it. The email/password migration checks the same password against Firebase and the existing local password hash. Google linking requires a verified Google Firebase identity plus the existing TrustGate password. Migration removes the local password hash, preserves the MongoDB user and its records, increments the auth version, and revokes previous app sessions.

## Recover or change a password

Use Forgot password. Firebase sends a password-reset link to its hosted action page, where the user chooses the new password. After following the continue link, TrustGate consumes a single-use local receipt and revokes all active TrustGate sessions. For a legacy local profile that is not yet mapped to Firebase, the return receipt also creates a 15-minute, single-use recovery grant. The next verified Firebase login or Google-link action must consume that grant transactionally while mapping the UID to the existing profile; matching email alone is not enough. If the hosted page is closed before following continue, existing application sessions expire within the configured seven-day maximum; no Firebase Admin service credential is configured for per-request provider revocation checks.

A signed-in password account can change its Firebase password after confirming the current password. Google-only accounts do not have an application password to change. Sensitive operations require recent authentication. Firebase handles reset action-code expiration and replay; TrustGate never sees the code.

## Sessions and local development

TrustGate access and refresh cookies are Secure, HttpOnly, SameSite=Strict, and scoped to the host. Browser writes use exact Origin and CSRF checks. Firebase's JavaScript SDK uses in-memory persistence; the app session is the TrustGate cookie session. Sign-out revokes the current TrustGate session.

Use the same localhost origin throughout: http://localhost:5173. Keep TRUSTGATE_AUTH_DIR pointing to the private, stable .local/auth-current directory across backend restarts. Run scripts/dev.ps1 Backend and scripts/dev.ps1 Frontend as documented in DEVELOPMENT_SETUP.md.

## Limits

Firebase account emails are available for verification and password reset. Welcome, password-change, security-alert, financial, trusted-contact, and independent-review emails are unavailable. Saved findings remain available inside the authenticated app, and the synthetic trusted-contact workflow stays in its isolated demo inbox.

See FIREBASE_AUTH_SETUP.md for Firebase Console settings and the current verification report for real provider, browser, and test results.
