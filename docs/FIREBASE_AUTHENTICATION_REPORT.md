# Firebase authentication integration report

**Date:** 2026-12-14  
**Branch:** feature/final-submission  
**Result:** Firebase runtime is active. Successful sign-in and account/email workflows remain pending the owner's manual test account, Google selection, and inbox actions. No successful browser authentication or inbox receipt is claimed.

## Root cause of the original 502 responses

The earlier FastAPI startup attempt failed before binding port 8000. The captured startup error shows Windows access denied while scripts/local_auth.py tried to set ACLs on the old .local/auth directory. The ACL command returned exit code 5 and the dev.ps1 wrapper exited 1. The reported exit code 3 is not present in the captured logs. MongoDB and Vite were running; the Vite /api proxy target was correctly set to http://127.0.0.1:8000. Requests therefore reached Vite but had no FastAPI upstream and returned 502.

The restricted `.local/auth` directory and keys were preserved. FastAPI now runs with `TRUSTGATE_AUTH_DIR=D:\TrustGate-AI\.local\auth-current`.

The first Firebase process returned 503 on auth endpoints because the stored MongoDB user and auth-token validators predated Firebase and the app's least-privilege `readWrite` role cannot run `collMod`. Added exact legacy validator recognition and applied those two schema updates through the existing `DatabaseStart` administrator workflow. This changed collection validators only; it did not delete or rewrite user records and did not grant the app account additional privileges. A clean restart now initializes the auth store without warnings.

## Private configuration

- The application configuration file is `D:\TrustGate-AI\backend\.env`; it exists, is Git-ignored, and is not tracked. The sibling path `D:\TrustGate-AI\backend.env` is absent and is not loaded.
- Safe runtime settings validation confirms `AUTH_ENABLED=true`, `AUTH_PROVIDER=firebase`, project ID, Web API key, Web App ID, and `PUBLIC_APP_URL=http://localhost:5173`. The Firebase config endpoint returns all four expected SDK fields and matches the loaded settings; no values were printed.
- `AUTH_BROWSER_ORIGINS` and `CORS_ALLOWED_ORIGINS` contain the exact `http://localhost:5173` origin. No wildcard was added.
- `TRUSTGATE_AUTH_DIR` is preserved at `.local/auth-current`. MongoDB uses TLS with the configured CA; authenticated readiness and replica-set checks pass.
- Live email flags and Resend keys are absent. No Firebase email action was requested in this run.
- Firebase Email/Password and Google are reported enabled by the owner. The live email/password endpoint responded to a synthetic invalid-credential request as expected; successful account login and Google popup are still unverified.

## Implemented source changes

- Added the official Firebase JavaScript SDK for email/password and Google popup authentication.
- Added Firebase ID-token signature and claim validation on the backend. Application identity comes from the signed Firebase UID and verified email.
- Added unique Firebase UID mapping in MongoDB, profile synchronization, and proof-based migration/linking for existing local accounts. Matching email alone does not link accounts.
- Kept TrustGate Secure, HttpOnly session cookies, CSRF and exact-Origin checks, rate limits, session expiry/revocation, reauthentication, owner checks, and transaction-backed audits.
- Added Firebase email verification/resend and password recovery. Firebase's default hosted page changes the password; the continue link then consumes a digest-only, single-use local receipt that revokes TrustGate sessions.
- Removed the Resend dependency, webhook, webhook verifier, provider configuration, and active Resend delivery code. Firebase does not send TrustGate-specific notices; trusted-contact and financial notifications remain in-app or in the isolated synthetic demo inbox.
- Added the missing branded SVG and ICO favicon assets. Updated the environment example, guides, frontend, and tests.

## Current service and HTTP checks

| Check | Result |
| --- | --- |
| MongoDB port 27028 | Listening as mongod. |
| FastAPI port 8000 | Listening as python. |
| Vite port 5173 | Listening as node. |
| Direct health and readiness | HTTP 200 and HTTP 200. |
| Vite-proxied health and readiness | HTTP 200 and HTTP 200. |
| Direct and proxied CSRF initialization | HTTP 200; pre-auth cookie has Secure, HttpOnly, SameSite=Strict attributes. Token value was not recorded. |
| Direct and proxied Firebase config | HTTP 200; response shape and values match private runtime settings without outputting the values. |
| Direct and proxied unauthenticated /api/v1/users/me | HTTP 401 authentication_required, as expected for an anonymous protected request. |
| Untrusted Origin on auth write | HTTP 403 `csrf_failed`; the exact localhost Origin is allowed. |
| Firebase sign-in with synthetic invalid credentials | HTTP 401 `invalid_credentials` from the real provider request path; no account was created and no email was sent. |
| /favicon.svg and /favicon.ico | HTTP 200. |
| Vite proxy | Correct loopback target: http://127.0.0.1:8000. |

Homepage, login, registration, forgot-password, and reset-password route shells return HTTP 200 from Vite. Direct and proxied preflight checks return HTTP 200 and 204, respectively, with the exact localhost CORS origin. The pre-auth CSRF cookie value matches its response token and is `Secure`, `HttpOnly`, and `SameSite=Strict`. No 502 or unexpected 404 appeared in the final HTTP probe.

## Provider and browser verification

- A real Firebase sign-in request using a reserved synthetic invalid identity returned the expected generic HTTP 401: **LIVE VERIFIED**, but successful authentication is **NOT TESTED**.
- Registration, Google popup, verification/resend email, and password-reset email: **PENDING MANUAL ACCOUNT ACTIONS**. No Firebase email was sent during this run.
- Inbox arrival: **NOT TESTED**. No mailbox was accessed.
- Password reset through a real hosted Firebase link, old-password rejection, new-password login, replay rejection, and session revocation in a browser: **NOT TESTED**.
- Chrome Console and Network panel: **NOT TESTED**. Automated React tests and HTTP probes do not establish browser authentication.
- Automated Firebase tests use fake provider responses and do not claim live Firebase success.
- No Firebase Admin service-account key was introduced. If the user closes the Firebase reset page before following its continue link, the local revocation receipt cannot run; existing TrustGate sessions remain capped at seven days and expire. Following the continue link revokes them immediately.

## Regression checks

| Suite/check | Actual result |
| --- | --- |
| Backend non-MongoDB suite | 133 passed, 0 failed, 60 deselected. |
| MongoDB integration suite | 60 passed, 0 failed, 1 skipped (optional speech-model fixture), 133 deselected. |
| Frontend suite | 77 passed, 0 failed, 0 skipped across 14 files. |
| Combined final clean runs | 270 passed, 0 failed, 1 skipped. |
| Ruff and ESLint | Passed. |
| Production frontend build | Passed; 3,318 modules transformed. Vite emitted a non-blocking warning for chunks above 500 kB. |
| Dependency audits | `npm audit` found 0 vulnerabilities; `pip-audit` found no known vulnerabilities in the core and development requirements. |
| Git whitespace and secret checks | `git diff --check` passed. A scan of non-ignored working-tree files found no Firebase key literal, private-key block, or non-empty Resend key assignment. |

Browser and live Firebase provider checks remain separate from automated results. The unit and MongoDB tests use synthetic provider responses.

## Required next steps

1. Open `http://localhost:5173` in Chrome. The browser launcher in this environment was blocked by Windows process policy, but HTTP routes are healthy.
2. Use a dedicated test account you control. Complete registration, verification email, email/password sign-in, Google selection, and password recovery yourself. Do not share passwords, links, or tokens.
3. Confirm inbox arrival yourself before it is recorded as delivered. After completing a hosted reset and its continue link, report that it is complete so TrustGate session revocation and replay behavior can be checked without seeing the password.

No commit, push, merge, purchase, or Phase 11/12 work was performed.

## Google popup error diagnosed and corrected - 2026-12-14

The owner-provided Chrome error was `auth/argument-error`. The installed Firebase Auth SDK source confirms that `signInWithPopup` throws this code when the Auth instance has no popup/redirect resolver. The frontend had explicitly initialized Auth with only `inMemoryPersistence`, leaving `_popupRedirectResolver` unset.

The frontend now initializes Firebase Auth with `browserPopupRedirectResolver` and also passes that resolver directly to `signInWithPopup`. Passing it at the call site also handles an Auth instance that was initialized before Vite hot reload. The Google button continues to call `signInWithPopup` directly in the click handler. A frontend unit test asserts the resolver is configured and passed, and the user-facing error preserves safe Firebase error codes.

The unauthenticated `/users/me` console noise was a separate issue: public auth pages issued a protected profile request without an authenticated CSRF cookie. Account restoration now skips that request when no authenticated session cookie exists; protected APIs still return 401 for anonymous callers.


Automated checks after the popup fix: backend non-MongoDB suite 133 passed; the initial MongoDB run had one intermittent video failure that passed on isolated rerun; frontend suite 77 passed. The owner's screenshot showed `/auth/google` returning 409 `account_linking_required` because the verified Google email matched a legacy TrustGate profile with no Firebase UID mapping. That is the intentional pre-link ownership check, not an upstream connectivity failure. The owner had not completed the link at the time; no successful browser sign-in was claimed.

## One-time Google account linking follow-up - 2026-12-14

The verified Google token reaches FastAPI. MongoDB is queried by Firebase UID first; when the UID is not mapped, the normalized email lookup finds the existing legacy profile and returns `409 account_linking_required`. This protects against email-only account merges. The user had not submitted the one-time TrustGate password form, so the earlier screenshot did not demonstrate a repeated-login regression after linking.

Fixed the Firebase `account-exists-with-different-credential` continuation: after the user proves the existing Firebase password and Firebase links Google, the frontend now attempts the guarded legacy Mongo migration if the profile is still unmapped. The migration validates the same verified email and existing TrustGate password, transactionally persists the Firebase UID/provider list on the existing profile, revokes prior sessions/tokens, and retains all owner records. Subsequent Google sign-ins resolve by UID and do not ask for the password again. Existing Firebase UID mismatches return a distinct `firebase_identity_conflict` response and are never merged. The link screen identifies the Google email, states that the operation is one time, keeps records on the current profile, prevents duplicate submission, offers a cancel action and carries the email to Forgot Password.

MongoDB regression coverage now exercises a new Google profile followed by five logout/sign-in cycles, one-time migration followed by five more cycles, stable MongoDB profile IDs, no duplicate email profiles, preserved incident history, old-session revocation, and a conflicting Firebase UID that remains isolated. These provider responses are synthetic; they do not establish live Firebase authentication.

Final requested regression runs: backend non-Mongo suite **133 passed**; MongoDB suite **60 passed, 1 optional speech-model skip**; frontend **77 passed**. A first full frontend run had one audio-history navigation timing failure (76 passed); that test passed alone (7/7), and the complete frontend rerun passed (77/77). The full MongoDB video suite passed in the serial rerun, so the previously intermittent video failure did not reproduce. Ruff, ESLint, production build, and `git diff --check` passed; build retains the non-blocking large-chunk warning. The live FastAPI process was restarted through `scripts/dev.ps1 Backend` with `.local/auth-current` preserved. Direct and Vite-proxied health, readiness, CSRF, and Firebase configuration returned HTTP 200; unauthenticated `/users/me` returned expected HTTP 401; both favicon paths returned HTTP 200. MongoDB/FastAPI/Vite each have one listener on ports 27028/8000/5173.

**Manual verification still required:** the owner must refresh Chrome, select the Google account, enter the existing TrustGate password locally if the one-time link screen appears, and confirm dashboard access. Passwords, mailbox addresses, tokens, and action links must not be shared. Live repeated sign-in, post-restart browser persistence, and different real Google-account isolation remain pending; automated synthetic tests are not browser proof.
