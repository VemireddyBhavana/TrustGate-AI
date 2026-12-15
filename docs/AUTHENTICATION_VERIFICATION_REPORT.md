# Authentication verification report

**Date:** 2026-12-14  
**Branch:** feature/final-submission  
**Status:** Firebase runtime is active. Successful account flows remain pending manual Chrome and mailbox actions. No browser login or inbox receipt is claimed.

## Startup diagnosis

The original 502s came from FastAPI failing before it bound port 8000. The available startup log shows Windows access denied (exit code 5) when scripts/local_auth.py attempted to set ACLs on .local/auth; the dev.ps1 wrapper then exited 1. No exit code 3 appears in the captured logs. MongoDB and Vite were already running, and the Vite proxy target was correct. The existing TRUSTGATE_AUTH_DIR override preserves the restricted key directory at D:\TrustGate-AI\.local\auth-current.

On Firebase activation, authentication routes initially returned 503 because the app's `readWrite` MongoDB role could not run `collMod` on recognized pre-Firebase validators. The existing local `DatabaseStart` administrator workflow now migrates only the known user and auth-token validators. User documents were not deleted or rewritten, and the application role remains `readWrite` without `collMod`. The clean backend restart logged `api_started` without the auth-store warning; `AuthStore.initialize()` and the Firebase UID unique index now succeed.

## Firebase configuration

The app loads `D:\TrustGate-AI\backend\.env`; it is present, ignored, and untracked. The sibling `D:\TrustGate-AI\backend.env` path is absent. Safe runtime validation confirms auth enabled, Firebase provider selected, all three Firebase web settings present, and the localhost public URL. Exact localhost browser and CORS origins are configured. No secret value was printed.

The Resend provider and dependency are removed. One real Firebase email/password sign-in request with a reserved synthetic invalid identity returned `401 invalid_credentials`; no account was created and no email was sent.

## Current HTTP results

| Endpoint | Direct | Vite proxy | Interpretation |
| --- | --- | --- | --- |
| GET /api/v1/health | 200 | 200 | FastAPI liveness. |
| GET /api/v1/ready | 200 | 200 | MongoDB readiness. |
| GET /api/v1/auth/csrf | 200 | 200 | Pre-auth CSRF initialization; Secure, HttpOnly, SameSite=Strict cookie attributes observed. |
| GET /api/v1/auth/firebase-config | 200 | 200 | Returned the expected SDK fields, matching loaded settings; values were not output. |
| GET /api/v1/users/me, no session | 401 authentication_required | 401 authentication_required | Expected protected-route authorization result. |
| POST /api/v1/auth/login with synthetic invalid credentials | — | 401 invalid_credentials | Real Firebase request path; expected rejection. |
| Auth write with untrusted Origin | — | 403 csrf_failed | Origin control remains enforced. |
| CORS preflight for localhost | 200 | 204 | Exact localhost origin allowed. |
| GET /favicon.svg and /favicon.ico | n/a | 200 | TrustGate-branded assets are present. |

MongoDB 27028, FastAPI 8000, and Vite 5173 are listening. Homepage, login, register, forgot-password, and reset-password route shells return 200 on localhost. Vite targets http://127.0.0.1:8000. The pre-auth cookie token matches the response token and has Secure, HttpOnly, SameSite=Strict attributes. No 502 or unexpected 404 appeared in the final probe.

## Automated coverage

Firebase adapter and integration tests use synthetic provider responses. They cover signed-token claim checks, account mapping, proof-based migration, email-verification state, password-reset completion receipts, expiry/replay rejection, password change, and session revocation. They are not real provider or browser evidence.

Latest complete regression results: backend non-MongoDB suite 133 passed / 0 failed (61 MongoDB tests deselected); MongoDB suite 60 passed / 0 failed / 1 optional speech-model skip (133 non-MongoDB tests deselected); frontend 77 passed / 0 failed / 0 skipped. Combined latest clean runs: 270 passed, 0 failed, 1 skipped. Ruff and ESLint passed; production build passed with 3,318 modules and a non-blocking large-chunk advisory. `git diff --check` passed.

The browser launcher was blocked by Windows process policy, so no Chrome Console/Network capture is available. No inbox receipt, Google popup, successful Chrome sign-in, or manual password-reset completion is claimed.

## Session revocation limitation

Following Firebase's reset continue link consumes the one-time local receipt and revokes active TrustGate sessions. If the hosted page is closed before the browser returns to that receipt, the backend has no Firebase Admin credentials to check provider-side revocation on every request. Local TrustGate sessions still expire within the configured seven-day maximum. No service-account key was added.

## Manual actions

Open http://localhost:5173 in Chrome. Use a dedicated Firebase test account you control. Complete Google selection, mailbox verification, and the hosted reset link yourself. Confirm inbox receipt before reporting it. Do not share passwords, action links, tokens, or cookie values. Successful account authentication, old/new-password behavior, and live session revocation remain unverified.

## Google one-time linking regression follow-up - 2026-12-14

The observed `409 account_linking_required` is returned after Google token verification when the signed Firebase UID is not mapped and MongoDB finds an active legacy password profile with the same normalized email. It is the secure ownership gate; the screenshot was taken before that form was submitted. No repeated post-link login failure was demonstrated in Chrome.

The frontend now completes the Firebase provider-link branch by trying the backend's existing-password migration after Firebase links Google but MongoDB still reports an unmapped legacy profile. It distinguishes a conflicting Firebase UID from a migratable legacy password profile, prevents email-only merging, pre-fills the verified Google email, provides a one-time explanation, cancel action, Forgot Password path, and loading/duplicate-submit feedback. The backend transaction stores UID/provider mapping on the existing Mongo document, preserves its record ownership, revokes legacy sessions, and rejects a different UID without modifying the existing profile.

Synthetic MongoDB tests passed for five Google logout/sign-in cycles on a new account, five cycles after legacy linking, retained profile identity, no duplicate profiles, preserved incident history, old-session revocation, and conflicting UID isolation. Invalid/signature/issuer/audience/expiry token rejection remains covered by Firebase adapter tests. Live browser authentication, real account selection, the user's one-time link submission, and post-restart Chrome persistence are **pending**.

After restarting FastAPI, direct and Vite-proxied `/health`, `/ready`, `/auth/csrf`, and `/auth/firebase-config` returned HTTP 200; unauthenticated `/users/me` returned the expected 401; `/favicon.svg` and `/favicon.ico` returned 200. One listener remains on each of ports 27028, 8000, and 5173. The restart used `scripts/dev.ps1 Backend` with `TRUSTGATE_AUTH_DIR=D:\TrustGate-AI\.local\auth-current`.
