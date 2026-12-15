# Firebase Authentication setup

TrustGate AI uses Firebase Authentication for email/password accounts, email ownership verification, password recovery, and Google sign-in. MongoDB continues to store TrustGate profiles and application records. The backend verifies Firebase ID tokens, maps the Firebase UID to one MongoDB profile, and issues the app's Secure, HttpOnly __Host- session cookies. Firebase tokens are not stored in MongoDB or returned as application session credentials.

The backend keeps exact localhost Origin checks, CSRF validation, rate limits, secure cookies, session expiry, audit events, and owner scoping. There is no local-password fallback when Firebase is configured but unavailable.

## Firebase Console

1. Enable Email/Password and Google under Authentication → Sign-in method.
2. In Authentication → Settings → Authorized domains, ensure localhost is listed. The browser app uses http://localhost:5173.
3. In Project settings → Your apps, select TrustGate AI Web. Copy the Project ID, Web API key, and Web App ID privately into the ignored backend/.env file. Do not paste any of them into chat or commit them.
4. Keep Firebase's default hosted email action pages. Do not set a custom action URL or install a custom email handler. Firebase's built-in page completes verification and password reset and then offers the configured continue URL.
5. Google sign-in uses Firebase's official Web SDK popup. The Firebase authDomain is derived from the project ID. No service-account key or paid Firebase upgrade is required for these client and Identity Toolkit operations.

## Local configuration

Keep the MongoDB, auth signing keys, database settings, rate limits, and TRUSTGATE_AUTH_DIR configuration already present. Set these values privately in backend/.env:

The runtime loads `D:\TrustGate-AI\backend\.env`. A sibling file named `D:\TrustGate-AI\backend.env` is not read by the application.

    AUTH_ENABLED=true
    AUTH_PROVIDER=firebase
    FIREBASE_PROJECT_ID=your-firebase-project-id
    FIREBASE_WEB_API_KEY=your-firebase-web-api-key
    FIREBASE_WEB_APP_ID=your-firebase-web-app-id
    PUBLIC_APP_URL=http://localhost:5173
    AUTH_BROWSER_ORIGINS=["http://localhost:5173"]
    CORS_ALLOWED_ORIGINS=["http://localhost:5173"]
    TRUSTED_CONTACT_MODE=demo

FIREBASE_WEB_API_KEY is a public Firebase web-app setting; Firebase security comes from provider token validation and the application controls, not from hiding this key. The backend only returns the Firebase Web SDK configuration from GET /api/v1/auth/firebase-config. That response must not include MongoDB credentials, auth signing keys, or service-account data. Email provider secrets and Resend settings are not used; remove obsolete Resend lines from private configuration.

The checked-in backend/.env.example lists configuration names but contains no project values. backend/.env must remain ignored and untracked by Git.

## Start and verify local services

Use the existing PowerShell workflow and preserve the restricted auth directory:

    $env:TRUSTGATE_AUTH_DIR = 'D:\TrustGate-AI\.local\auth-current'
    powershell -NoProfile -ExecutionPolicy RemoteSigned -File .\scripts\dev.ps1 Backend

Run the frontend with scripts/dev.ps1 Frontend. Vite proxies /api to loopback FastAPI on port 8000. The app URL is http://localhost:5173; do not mix it with 127.0.0.1 in the browser, PUBLIC_APP_URL, CORS, or auth Origin settings.

Run `DatabaseStart` before the backend when applying database setup changes. It uses the existing local administrator credential to migrate only recognized MongoDB validators, including the existing local user validator and the password-reset receipt purpose. The application account remains `readWrite`; the migration does not drop or rewrite user documents, and the runtime account does not receive `collMod` privileges.

Verify GET /api/v1/health, GET /api/v1/ready, and GET /api/v1/auth/csrf directly on port 8000 and through the Vite /api proxy. Readiness must report the live MongoDB connection. An unauthenticated GET /api/v1/users/me should return HTTP 401.

## Account flows and migration

- Registration creates a Firebase email/password identity, requests Firebase's hosted verification message, and creates a MongoDB profile keyed by Firebase UID. The app does not claim inbox delivery from the API's generic response.
- The verification email's Firebase-hosted action page verifies the address. The user then returns to the continue URL and signs in; the backend synchronizes the verified claim into MongoDB.
- Resend verification asks for the account password, checks it through Firebase, and asks Firebase to send another verification link. The response stays generic.
- Password recovery calls Firebase's password-reset operation. Its default hosted page changes the password, then returns to http://localhost:5173/login with a one-time local session-revocation receipt in the URL fragment, so it is not sent in the request to Vite. The app strips the receipt from the visible URL and asks the backend to revoke all TrustGate sessions in a MongoDB transaction. Firebase's action code is validated and consumed by Firebase; TrustGate does not receive or store that code.
- Google sign-in verifies the signed Firebase ID token's signature, issuer, audience, expiration, identity, and verified email. A unique Firebase UID maps each account to one MongoDB profile. Google identity alone never links an existing profile just because its email matches.
- Linking or migrating an existing local account requires a fresh verified Google identity and the current TrustGate password. Legacy email/password sign-in migrates only after Firebase validates the password and the legacy Argon2 hash validates the same password. Migration removes the local password hash and revokes older TrustGate sessions.
- Sensitive operations require recent authentication. Password-based Firebase accounts confirm their password through Firebase; Google-only accounts confirm through a fresh Google popup.

If someone closes the Firebase password-reset page before following its continue link, TrustGate cannot receive the local revocation receipt. In that case, existing application sessions remain bounded by the configured seven-day maximum session lifetime and are rejected when they expire. Following the continue link revokes them immediately. No Firebase Admin service-account key is configured, so the backend does not claim provider-side session revocation checks on every protected request.

## Email scope and limits

Firebase sends account verification and password-reset emails using Firebase's hosted action pages and the project templates. Provider acceptance is not proof of mailbox arrival; only the mailbox owner can confirm receipt. The owner has reported that template customization is currently unavailable, so the default Firebase templates are used.

Firebase does not provide TrustGate-specific welcome, password-changed, security-alert, financial, trusted-contact, or independent-review notifications. The custom external email adapter has been removed and reports unavailable. In-app saved findings and the isolated synthetic trusted-contact inbox remain available. No contact invitation is emailed, and the demo workflow does not contact real people.

Deleting a TrustGate profile does not delete its Firebase identity or release its email for registration. Provider-side account deletion is a separate lifecycle item.

## Current evidence

Configuration is accepted only when Firebase project ID, Web API key, and Web App ID are all present. Automated tests use fake Firebase responses and do not prove a real Firebase request or email delivery. Current runtime, HTTP status, test, and manual browser evidence is recorded in FIREBASE_AUTHENTICATION_REPORT.md and AUTHENTICATION_VERIFICATION_REPORT.md. Follow MANUAL_END_TO_END_TEST_REPORT.md for the remaining Chrome and inbox steps.
