# Console and network audit

**Date:** 2026-12-14  
**Browser Console/Network:** NOT TESTED. Browser launch was blocked by Windows process policy. HTTP probes and component tests do not count as a browser inspection.

## Actual service probes

| Request | Direct FastAPI | Vite /api proxy | Result |
| --- | --- | --- | --- |
| GET /api/v1/health | 200 | 200 | Liveness is healthy. |
| GET /api/v1/ready | 200 | 200 | MongoDB readiness is available. |
| GET /api/v1/auth/csrf | 200 | 200 | CSRF initialization works. The pre-auth cookie is Secure, HttpOnly, SameSite=Strict; its value was not recorded. |
| GET /api/v1/auth/firebase-config | 200 | 200 | Firebase SDK config shape matches private runtime settings; values were not logged. |
| GET /api/v1/users/me without session | 401 authentication_required | 401 authentication_required | Expected authorization response, not a connectivity failure. |
| POST /api/v1/auth/login with reserved synthetic invalid credentials | — | 401 invalid_credentials | Real Firebase request path returned the expected generic rejection. |
| Auth write with untrusted Origin | — | 403 csrf_failed | Exact Origin enforcement remains active. |
| CORS preflight for http://localhost:5173 | 200 | 204 | Exact local origin is allowed. |
| GET /favicon.svg | — | 200 | Branded SVG served. |
| GET /favicon.ico | — | 200 | Branded ICO served. |

MongoDB listens on port 27028, FastAPI on 8000, and Vite on 5173. Vite's configured upstream is http://127.0.0.1:8000. No target correction was required. The former 502s were caused by FastAPI failing before bind because Windows denied access to the previous .local/auth key directory; the restricted .local/auth-current directory is selected through TRUSTGATE_AUTH_DIR.

## Authentication interpretation

A single 401 from /users/me is expected when a public page checks whether a prior TrustGate session exists. Protected routes continue to reject anonymous requests. Invalid login credentials must also continue returning 401. Neither response should be changed to 200 to silence the browser console.

The prior 404 for /auth/firebase-config and 503 auth responses were resolved. The Firebase config endpoint now returns 200. The initial 503 was caused by the application role lacking `collMod` on known old validators; the existing local admin setup migrated those validators without changing user documents or broadening the app role. The app now initializes with `readWrite` only.

The Firebase JavaScript SDK setup is covered by component tests. A real Firebase email/password request with a reserved synthetic invalid identity returned the expected `401`; no Google popup, mailbox operation, or browser Console capture occurred.

The final direct/proxy HTTP probe returned health 200/200, readiness 200/200, CSRF 200/200, Firebase config 200/200, anonymous profile 401/401, and branded ICO/SVG 200/200. Homepage and account route shells also returned 200. No Chrome Console or Network-panel results are available, so JavaScript exceptions and rendered-page behavior remain unverified.

## Original 502 cause and fix

Captured startup output shows an ACL command returning Windows access denied while scripts/local_auth.py initialized .local/auth; the wrapper exited before Uvicorn bound port 8000. MongoDB and Vite remained available. The proxy target was correct. The existing TRUSTGATE_AUTH_DIR override selects D:\TrustGate-AI\.local\auth-current while preserving the original key directory. Health, readiness, CSRF, anonymous protected access, and favicon requests now respond as listed above.

## Remaining browser checks

Open Chrome at http://localhost:5173 with DevTools Network and Console open. Check registration/login use Firebase and same-origin API requests; complete Google and email action flows manually. A mailbox owner must confirm inbox arrival. The app is live, but no browser result is claimed yet.

## Google popup investigation - 2026-12-14

Owner-provided Chrome screenshots first showed the expected anonymous `/users/me` 401, then only a Chrome extension `content.js` CSP violation after anonymous account restoration was changed to skip the protected request. A later screenshot exposed the application error `auth/argument-error` after Google account selection. The extension CSP message is emitted by the browser extension and is not an application request.

Inspection of the installed Firebase SDK identified the cause: `signInWithPopup` requires a popup resolver, while the application's explicit `initializeAuth` call supplied only in-memory persistence. Added `browserPopupRedirectResolver` during initialization and explicitly to the popup call. A subsequent owner-provided screenshot shows `POST /api/v1/auth/google` returning 409 `account_linking_required`, with the UI asking for the existing TrustGate password. This confirms the popup reached TrustGate's safe account-linking check; account linking and dashboard sign-in are not yet complete. Repeated COOP `window.closed` notices appeared alongside the response but did not prevent the callback. The remaining Chrome extension CSP message is emitted by the extension.

Unauthenticated `/users/me` API responses remain HTTP 401 by design. The frontend now avoids making that request when no authenticated CSRF cookie exists, so the signed-out page no longer emits the expected 401 as a console error. No authentication, CSRF, Origin, rate-limit, TLS, or CSP control was relaxed.

## Google linking follow-up - 2026-12-14

The screenshot's `POST /api/v1/auth/google` HTTP 409 `account_linking_required` followed successful popup selection and Firebase token submission. MongoDB had an existing legacy account for the verified email but no matching Firebase UID. This is the intentional one-time ownership gate, not a 502 or failed upstream. A separate frontend continuation bug for Firebase's `account-exists-with-different-credential` case is fixed: after the user verifies the existing Firebase password and links Google, a legacy Mongo profile now goes through the existing guarded migration path. After migration, sign-in queries the persisted UID and should not show the linking form again; this is covered with synthetic repeated-login tests, pending real Chrome verification.

The prior Chrome screenshot also showed `window.closed` Cross-Origin-Opener-Policy notices from Firebase's popup flow and a `content.js` CSP message from a browser extension. The popup reached FastAPI despite those notices. No browser capture was available after this code change, so whether those notices still appear is **not rechecked**. They were not suppressed by weakening app security headers. Latest direct/proxied HTTP probes show health/readiness/CSRF/Firebase config 200, anonymous protected profile 401, and both favicons 200. Full tests: backend non-Mongo 133 passed; MongoDB 60 passed and one optional skip; frontend 77 passed. Live Google linking and dashboard navigation remain manual checks.

## Password-reset receipt failure and recovery fix - 2026-12-15

The owner's latest screenshot showed repeated `POST /auth/password/reset/complete` requests returning HTTP 404 alongside `/auth/google` returning HTTP 409 `account_linking_required`. The Google response remains the safe one-time ownership gate for a verified Google identity whose email matches an existing unmapped profile. It is expected until linked. The screenshot's `content.js` Content Security Policy warning is emitted by a browser extension and is separate from both application responses.

The reset 404 exposed a backend mismatch: Firebase could accept a reset request for a legacy local profile, but the backend previously created its completion receipt only for profiles already mapped to Firebase. The hosted reset therefore returned without a receipt the API could consume. The backend now creates a generic single-use receipt for an active TrustGate profile before requesting the Firebase email. When the hosted action returns, TrustGate revokes existing sessions transactionally and, for an unmapped legacy profile, grants a 15-minute single-use recovery window. A fresh verified Google identity for the same address must consume that grant atomically while mapping the UID. Email equality alone cannot link the accounts. Invalid/used receipts now ask for a new email link and do not offer a retry that cannot work.

Automated evidence: backend non-Mongo tests **133 passed**; the full serial MongoDB integration suite **61 passed, 1 optional speech-model skip**. The recovery regression confirms a nonexistent TrustGate email does not trigger Firebase, the valid returned receipt revokes the prior session, a different Google identity is denied, the same verified identity links the existing profile, saved incident history remains, and replay is rejected. The API process must be restarted to load the fix. Any reset email sent before the fix may lack a matching receipt; after restart request a fresh email and use the newest link. Real mailbox arrival, hosted reset completion, Google account linking, and Chrome Console/Network remain manual and unverified.
