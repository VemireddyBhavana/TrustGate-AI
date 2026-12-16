# TrustGate AI Phase 1–12 audit snapshot

**Snapshot date:** 2026-12-15  
**Inspected branch:** `main`, base commit `901294b`  
**Workspace:** Local changes are uncommitted. The pre-existing untracked audit document was retained. No commit, push, deployment, paid resource, real payment, or deletion of owner data was performed.

> This records the actual status after the requested audit. It does not claim the full 12-phase project or manual end-to-end journey is complete: Firebase account/mailbox actions, authenticated browser evidence, and production video isolation remain open.

## What changed in this audit

- Fixed Firebase password-reset completion for older TrustGate profiles that have not yet been mapped to a Firebase UID. The app now creates a generic one-time completion receipt before requesting Firebase delivery. When Firebase returns with a valid receipt, the server revokes active TrustGate sessions and issues a 15-minute single-use migration grant for an eligible legacy profile. A fresh verified Google identity for the same address must consume that grant in the transaction that maps the UID to the **existing** user profile. A matching email alone is insufficient.
- Improved reset error feedback: invalid, expired, or replayed receipts ask for a new reset email and do not show a futile retry button. Transient service failures retain a retry action.
- Updated Google-link recovery instructions and request handling for the post-reset case. The backend accepts a missing password only when the valid server-side recovery grant exists.
- Set `scripts/dev.ps1` to use `.local/auth-current` by default when no explicit `TRUSTGATE_AUTH_DIR` is set. Existing key and database directories remain untouched.
- Added a public Terms and limitations page, changed the landing headline to “Pause and verify before you act,” and refreshed the README and setup, security, database, API, test, audit, and phase documentation.
- Verified the dashboard is API-driven and owner-scoped. It uses saved MongoDB records and empty states; it has no canned alert totals or sample customer activity. Synthetic fixtures remain in tests, clearly illustrative documentation, and the isolated `@demo.invalid` inbox.

The reference screenshots guide color and layout only. Their unrelated company names, people, locations, alert totals, AML statistics, and voice-cloning scores are not TrustGate AI facts and were not placed in product screens.

## Phase status

| Phase | Status | Evidence and remaining gate |
| --- | --- | --- |
| 1. Requirements, architecture, and threat model | Complete baseline | Design and security documents exist; this audit updates their implementation status and known limits. |
| 2. Environment and database | Complete locally | Node 24.23.0, npm 11.21.3, Python 3.12.13. Live `Check` returned API health 200 and database readiness 200. A fresh clone installed from the checked-in lockfiles. |
| 3. Backend, database, and authentication | Automated checks pass; live account flows open | Secure sessions, Firebase verification, account ownership, UID linking, and legacy recovery are implemented. Successful real login/reset and owner-operated Google linking are unverified. |
| 4. Message analysis | Implemented with measured limits | English SMS model uses a verified artifact when present; deterministic findings stay separate. Selected Hindi/Telugu rules are not accuracy claims. |
| 5. Financial and beneficiary risk | Implemented, simulation-only | INR paise, owner scoping, saved evidence, snapshot binding, and restrictions are covered in the application/tests. No real payment rails. |
| 6. Audio | Optional local analysis; synthetic-voice detection unavailable | Consent and bounded WAV processing exist. No speaker identity or synthetic-voice score is claimed. |
| 7. Video | Integrated but disabled | Separate worker and queue exist. A local process is not an OS security boundary; isolation/resource/effectiveness gates are still open. |
| 8. Central risk engine | Implemented local prototype | Deterministic policy combines saved evidence with explicit gaps; AI explanations have no decision authority. |
| 9. Trusted contact and payment review | Synthetic local demo | `@demo.invalid` inbox and simulated payments only. No real contact delivery or approval is claimed. |
| 10. Frontend and dashboard | Partial | API-driven dashboard and pages exist; public Terms and limitations were added. Live authenticated visual, responsive, keyboard, and report walkthroughs remain manual. |
| 11. Security and deployment | Local audit complete; release/deployment gates open | Test, lint, build, dependency, and targeted history checks below passed. Browser and OS isolation checks remain open. No hosting was provisioned. |
| 12. Documentation and demo | Partial | README, setup, phase audit, and report are updated. Real screenshots, a successful owner-driven demo, and presentation/viva materials remain open. |

## Automated and local verification

| Check | Actual result |
| --- | --- |
| Backend non-Mongo suite | 133 passed, 62 deselected. |
| MongoDB integration suite | 61 passed, 1 optional speech-model skip, 133 deselected. The complete serial run passed, including video integration cases. |
| Frontend suite in working tree | 79 passed across 14 files on the complete rerun. The prior complete run had one timing-sensitive audio-history link failure after 78 passed; the wait window was increased before the complete passing rerun. |
| Ruff and ESLint | Passed. |
| Production build | Passed; 3,318 modules transformed. Existing Vite advisory for chunks over 500 kB remains. |
| npm audit | 0 known vulnerabilities. |
| pip-audit | No known vulnerabilities in runtime and development requirements. |
| Git history/working-tree pattern scan | 583 reachable Git blobs and 226 non-ignored files scanned; no high-confidence credential pattern found. The targeted regex scan is narrower than a dedicated scanner. The real local backend, auth, and Mongo configuration files were verified ignored and untracked. |
| Whitespace check | `git diff --check` passed. Git reports line-ending normalization notices for two edited Markdown files; there are no whitespace errors. |
| Live service probes | Node 24.23.0/npm 11.21.3/Python 3.12.13; `GET /api/v1/health` 200 and `/api/v1/ready` 200. These probes do not prove the current backend process has loaded the uncommitted recovery fix. |

Pytest emitted a non-fatal Windows access-denied warning when attempting to write the existing `.pytest_cache`. Its ACL was not changed. One optional speech-model test was skipped and is not counted as a passing model inference.

## Fresh-clone verification

Cloned remote `main` at `901294b` into ignored `.local/fresh-clone`. The clone used the already verified Node 24.23.0 runtime; `scripts/dev.ps1 Setup` installed Python 3.12.13, 58 locked Python packages, and 401 npm packages from the checked-in files. No MongoDB data or auth credentials were copied into the clone.

The cloned backend unit suite passed 133/133. Its first full frontend run had one slow lazy-dashboard wait failure (76 passed); a complete frontend-suite rerun passed 77/77. The clone is the published `main` snapshot, so it does not contain this workspace's uncommitted recovery, UI, or documentation fixes. `npm ci` warned that the install scripts for `@firebase/util` and `protobufjs` are not approved by npm's allow-scripts policy; installation succeeded and this audit did not approve those scripts.

## Screenshot diagnosis and current reset procedure

The user screenshot showed:

- `/auth/password/reset/complete` returning 404 because older code did not create a TrustGate receipt for an unmapped legacy profile. This is fixed in the current working tree and covered by MongoDB tests.
- `/auth/google` returning 409 `account_linking_required`. This is the intended ownership gate when a verified Google email matches an existing TrustGate profile whose UID is not mapped; it is not a Vite/backend connectivity failure.
- A `content.js` CSP warning from a Chrome extension. It is not emitted by the TrustGate app, and no CSP control was weakened.

The running backend must be restarted to load the current code. A reset email issued before this fix may not have a valid local receipt. After restart, request a **new** reset email and follow the newest Firebase-hosted link back to TrustGate. The app will consume the receipt and revoke sessions; for the legacy Google account, then complete the one-time Google link. If Firebase prompts to link its password provider first, enter the new Firebase password in the browser form. Do not share passwords, reset URLs, OTPs, cookies, or tokens.

The owner reported that an earlier reset email appeared in Spam. No mailbox was accessed in this audit, and no new message was triggered, so provider acceptance and inbox arrival for a new request remain unverified.

## Thirty-step end-to-end acceptance record

“Automated pass” means a local unit/integration test using synthetic fixtures. It does not mean the owner completed the flow in a real browser.

| # | Acceptance action | Status and evidence |
| ---: | --- | --- |
| 1 | Open landing page | **Automated pass**: route/component checks; live route returns 200. Browser rendering not independently inspected. |
| 2 | Register a new account | **Blocked**: needs owner-controlled Firebase account. |
| 3 | Receive and complete verification email | **Blocked**: mailbox and action link not accessed. |
| 4 | Sign in | **Blocked live**: only a real invalid-credential negative probe is recorded. |
| 5 | Open dashboard | **Blocked live**: dashboard reads owner records; no successful real account session was tested. |
| 6 | Log out | **Automated pass**; real browser journey pending. |
| 7 | Sign in with Google | **Blocked live**: owner screenshot shows popup reached the expected 409 ownership gate. |
| 8 | Complete one-time link | **Blocked manual**; synthetic migration tests pass and preserve the existing profile. |
| 9 | Repeat Google sign-in without password | **Automated pass** for synthetic five-cycle tests; real account cycles pending. |
| 10 | Request password reset | **Blocked for the new fix**: restart API and request a fresh link. |
| 11 | Receive real reset email | **Blocked for the new request**: an earlier message was reported in Spam; this audit did not inspect a mailbox. |
| 12 | Open reset link | **Blocked**: previous callback did not have a valid receipt; new link has not been tried. |
| 13 | Set a new password | **Blocked live**: provider action was not independently observed in this audit. |
| 14 | Confirm old sessions are revoked | **Automated pass** for receipt completion; live reset remains pending. |
| 15 | Sign in with the new password | **Blocked live**. |
| 16 | Analyze a suspicious message | **Automated pass** for deterministic/model cases; no owner browser scan was run. |
| 17 | Analyze consented audio | **Automated pass** for bounded synthetic fixtures; no owner recording was used. |
| 18 | Analyze video when safely enabled | **Not applicable**: video remains disabled pending OS isolation. |
| 19 | Create a beneficiary | **Automated pass**; no real owner journey was run. |
| 20 | Assess simulated financial risk | **Automated pass**; simulator-only. |
| 21 | Generate combined risk assessment | **Automated pass**; no live owner browser record was created. |
| 22 | Verify trusted contact | **Automated pass** for synthetic inbox states; real contact delivery is unavailable. |
| 23 | Review simulated payment decision | **Automated pass**; no real payment rail exists. |
| 24 | View incident history | **Automated pass**; live owner data was not read or displayed. |
| 25 | Generate a security report | **Automated pass** for saved synthetic records; browser rendering is pending. |
| 26 | Export the report | **Automated pass** for JSON/print actions; no user report was exported. |
| 27 | Update profile information | **Automated pass**; browser change is pending. |
| 28 | Log out | **Automated pass**; live browser session is pending. |
| 29 | Confirm protected routes reject anonymous requests | **Automated pass** plus live anonymous profile 401; browser navigation is pending. |
| 30 | Verify mobile responsiveness | **Blocked**: browser/device-width inspection was not performed in this audit. |

## Remaining gates

1. Restart the existing backend terminal using `scripts/dev.ps1 Backend`; reuse the already running Vite terminal at `http://localhost:5173`.
2. Request a new Firebase reset email, check Spam and Inbox, complete its hosted page, and return to TrustGate. Confirm the new password and Google link in the browser without sharing credentials.
3. Inspect each authenticated route, report/export, keyboard flow, and mobile layout with the owner's test account. Capture screenshots only from a synthetic or consented account after the browser flow works; do not show real personal data.
4. Keep video disabled until a reviewed worker environment proves process, resource, filesystem, network, and cleanup isolation. Do not publish or provision hosting without deployment approval.
5. Prepare presentation and viva materials after the remaining demo is actually performed.

See [the full product audit](COMPLETE_PRODUCT_AUDIT.md), [progress record](PROGRESS.md), [development setup](DEVELOPMENT_SETUP.md), and [deployment plan](PHASE_11_DEPLOYMENT_PLAN.md) for supporting details.
