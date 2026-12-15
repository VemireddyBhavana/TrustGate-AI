# Manual end-to-end test report

**Date:** 2026-12-14  
**Application URL:** http://localhost:5173  
**Overall status:** Firebase runtime and local services are active. Manual account, Google, mailbox, and hosted reset actions remain pending.

## Checks completed without a browser

| Check | Status | Result |
| --- | --- | --- |
| MongoDB on 27028 | PASS | Listener is present; API readiness returned 200. The MongoDB suite verifies the authenticated TLS/transaction connection. |
| FastAPI on 8000 | PASS | Direct health and readiness returned HTTP 200. |
| Vite on 5173 | PASS | Homepage and proxy responses are available. |
| Vite proxy target | PASS | http://127.0.0.1:8000. |
| Direct/proxied health and readiness | PASS | HTTP 200 for all four requests. |
| Direct/proxied CSRF | PASS | HTTP 200; Secure, HttpOnly, SameSite=Strict pre-auth cookie attributes observed without retaining token values. |
| Firebase config endpoint | PASS | HTTP 200 directly and through Vite; returned SDK fields match runtime settings without exposing their values. |
| Anonymous protected profile | PASS | HTTP 401 authentication_required directly and through Vite. |
| Exact localhost Origin and CORS | PASS | Preflight 200 direct / 204 proxied. Untrusted Origin received 403 `csrf_failed`. |
| Branded favicon | PASS | SVG and ICO both HTTP 200. |
| Real Firebase invalid-credential request | PASS | Synthetic nonexistent identity returned generic HTTP 401 through Vite; no account or email was created. |
| Browser Console and Network | NOT TESTED | Windows process policy blocked launching the browser from this session. |

## Firebase and account flows

| Flow | Status | Evidence |
| --- | --- | --- |
| New email/password registration | PENDING MANUAL | Requires an owner-controlled test email and a password chosen privately by the owner. |
| Email verification request/link | PENDING MANUAL | No Firebase email was sent; owner must register and confirm inbox receipt. |
| Successful email/password sign-in | PENDING MANUAL | Only a real negative credential probe has been made; successful account sign-in was not tested. |
| Invalid password rejection | LIVE NEGATIVE CHECK | Real Firebase request returned generic HTTP 401 for a reserved synthetic identity. |
| Google popup and account selection | NOT TESTED | Owner must select a test Google account in Chrome. |
| MongoDB UID profile mapping | PASS in automated tests only | Unique sparse Firebase UID index exists; synthetic Firebase tests cover account mapping and ownership. No live identity was created. |
| Forgot Password provider acceptance | PENDING MANUAL | No recovery message was requested; owner will trigger it from the page. |
| Inbox receipt | NOT TESTED | No message was sent and no mailbox was accessed. |
| Reset page and password update | NOT TESTED live | Owner must open Firebase's hosted action page and choose a test-account password. |
| Old password rejected/new password accepted | NOT TESTED live | Synthetic regression coverage only. |
| Reset link expiry and replay | PASS in automated tests only | Firebase action-code behavior is mocked; local completion receipts reject expiry and replay. |
| TrustGate session revocation | PASS in automated tests only | Successful reset continuation revokes sessions. If continue is not followed, local sessions expire within seven days. |
| Logout and post-logout protected access | NOT TESTED in Chrome | Automated session tests cover revocation. |
| Mobile layout and browser JavaScript errors | NOT TESTED | Requires manual browser inspection. |

## Automated regression results

Backend non-MongoDB: 133 passed, 0 failed, 60 deselected. MongoDB integration: 59 passed, 0 failed, 1 skipped optional speech-model fixture, 133 deselected. Frontend: 75 passed, 0 failed, 0 skipped across 13 files. Across these runs: 267 passed, 0 failed, 1 skipped. Ruff and ESLint passed. The Vite production build passed after transforming 3,318 modules and reported a non-blocking large-chunk advisory. `npm audit` found 0 vulnerabilities; `pip-audit` found no known vulnerabilities in core and development requirements. `git diff --check` passed.

## Exact owner actions needed

1. Open http://localhost:5173 in Chrome. The launcher was blocked by Windows process policy; all local route probes return HTTP 200.
2. Use a dedicated Firebase test account that you control. Register/sign in and complete verification email actions yourself.
3. Select a Google test account yourself, then verify the dashboard loads and refresh/sign-out behavior.
4. Confirm inbox arrival yourself. Do not paste the message, password, token, action link, or cookie into chat.
5. Trigger Forgot Password, choose the new password on Firebase's hosted page, and follow its continue link. Tell me when complete so I can verify session revocation, old-password rejection, new-password acceptance, and replay behavior without seeing the password.

Do not report browser authentication or inbox delivery as successful until you have completed those steps and confirmed the result. No personal mailbox was accessed and no password was changed by this run.
