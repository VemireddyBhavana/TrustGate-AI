# TrustGate AI product audit and phase checklist

**Audit date:** 2026-12-15  
**Repository:** `D:\TrustGate-AI`  
**Base commit inspected:** `901294b` on `main`  
**Workspace state:** The pre-existing, untracked audit document was retained. Work is uncommitted on `main`; no branch, commit, push, deployment, paid service, or database cleanup outside the named test collections was performed.

## Product boundary and real-data policy

TrustGate AI is an educational financial cybersecurity prototype. It reviews content a user submits and demonstrates a simulated pause-and-review workflow. It does not connect to banking/payment rails, stop real transfers, monitor private WhatsApp or phone activity, prove a speaker's identity, or guarantee detection.

Normal dashboard metrics are returned by the authenticated `/api/v1/dashboard` endpoint and aggregated from the signed-in owner's saved MongoDB records. The frontend renders the returned counts, recent records, verification state, and empty states; the dashboard does not have hardcoded alert counts or sample risk scores. A new account should show zero counts and empty states. The supplied reference images include unrelated company names, people, alert totals, and model scores; those figures and claims are not TrustGate AI evidence and are not used in product views. Their dark navy, emerald, and high-contrast layout are visual direction only.

Synthetic fixtures remain limited to automated tests, documentation examples marked as examples, and the visibly isolated `@demo.invalid` contact inbox. The landing page contains a clearly labelled illustrative scenario. There are no preloaded fake customers, incidents, audio results, payment records, or dashboard statistics.

## Screenshot finding: password recovery and Google linking

The supplied Chrome screenshot showed two independent API responses:

- `POST /api/v1/auth/password/reset/complete` returned `404`. Firebase had returned the browser to TrustGate, but the TrustGate one-time receipt was unavailable to the legacy local profile. Earlier code issued reset receipts only for profiles already mapped to Firebase, even though Firebase could accept and send the reset email for the same address. The UI then told the user to retry an invalid/expired/used receipt and exposed a retry action that could not succeed.
- `POST /api/v1/auth/google` returned `409 account_linking_required`. The verified Google email matched an existing TrustGate profile, but its Firebase UID had not been mapped. This is the intended protection against merging accounts by email alone; it is not an API connectivity failure. The screenshot's `content.js` CSP warning came from a browser extension and is separate from the app.

The code now creates a generic, digest-backed completion receipt for any matching active TrustGate profile before requesting Firebase's reset email. After Firebase confirms the reset and returns the receipt, the transaction revokes TrustGate sessions. For an unmapped legacy profile, it creates a 15-minute, single-use recovery grant. A fresh, verified Google identity for that same email must consume the grant in the transaction that maps the UID to the existing profile. The profile and its saved records remain intact. Missing, wrong, expired, and replayed capabilities are denied. The reset UI now asks for a new email when the receipt is unavailable and shows a retry only for a retryable service failure.

This change is covered by the local Firebase adapter and MongoDB tests. It is **not yet live-browser verified**. The running API must be restarted to load the change. Because a reset email sent before this change may not have a completion receipt, request a fresh reset email after the restart and use the newest link. The user's report that the email appeared in Spam is mailbox evidence from the user; this audit did not access the mailbox and does not claim inbox delivery verification.

## Phase-by-phase status

| Phase | Status | Evidence and remaining work |
| --- | --- | --- |
| 1. Requirements, design, threat model | Complete baseline; audit refreshed | Design, API, database, security, model, and test documents exist. This audit records the current implementation boundary and gaps. |
| 2. Environment and database | Complete for the local setup | Node 24.23.0, npm 11.21.3, Python 3.12.13. `dev.ps1 Check` returned health `200` and readiness `200`. `dev.ps1` now defaults backend auth keys to the stable ignored `.local/auth-current`, while preserving an explicit override. Existing MongoDB data was preserved. |
| 3. Authentication and backend | Automated coverage complete; live provider steps open | Firebase identity validation, secure TrustGate sessions, CSRF/Origin checks, owner scope, Google UID mapping, and legacy recovery are implemented. Backend tests pass. Successful owner-controlled login, mailbox actions, and repeated Chrome Google login remain manual. |
| 4. Message analysis | Implemented with explicit limits | Integrity-checked English SMS inference is available only when the model artifact exists. Rule findings and model output remain separately identified. Selected Hindi/Telugu phrase rules are not measured classifier performance. |
| 5. Financial and beneficiary risk | Implemented in simulator | INR is stored as integer paise; ownership, changed destinations, assessment snapshots, restrictions, and simulated records are server-controlled. No payment rail is configured. |
| 6. Audio | Local optional analysis; deepfake detection unavailable | Bounded WAV and consent-aware recording/transcription paths exist. Speech and acoustic observations do not identify a person. Synthetic-voice detection is unavailable. |
| 7. Video | Integrated but gated off | A separate worker and queue exist, but a local process is not a verified OS sandbox. Resource and egress isolation gates remain open; video must stay disabled until they pass. No deepfake score is claimed. |
| 8. Central risk engine | Implemented prototype | Saved evidence is combined with deterministic, versioned policy and snapshot binding. Gemini cannot override the decision policy. |
| 9. Trusted contact and payment review | Synthetic local demo only | Contact approval uses an isolated `@demo.invalid` inbox and does not send to a real contact. Owner reauthentication and a separate final simulator action remain required. No external contact delivery is configured. |
| 10. Website and dashboard | Partial | The public and authenticated application pages exist. Dashboard data is owner-scoped and live; visual polish is consistent with the navy/emerald identity. New public Terms and limitations content was added. Full authenticated browser, mobile, keyboard, contrast, and report-flow inspection remains open because a real test identity and browser interaction are required. |
| 11. Security and deployment | Local test evidence; deployment blocked by explicit approval gates | Local tests, lint, and build are being run for this audit. The video worker isolation gate, full live browser checks, production secrets/origins, and hosting choice remain open. No hosting was provisioned. A history secret scan and dependency audits are recorded only after they actually run. |
| 12. Documentation and demo | Partial | README, setup, authentication, and audit notes are being aligned to current behavior. A complete authenticated screenshot set, clean-clone setup, final demo run, and presentation/viva packet remain open. Do not label the project submission-complete or production-ready yet. |

## Reference-image design guidance

Retain the project's existing navy and emerald identity, readable high-contrast cards, clear forms, and responsive navigation. Do not copy unrelated product names, people, geographies, dates, AML metrics, watchlists, claims of 24/7 monitoring, or invented deepfake confidence percentages from the reference images. The product should show only records from its live owner-scoped API, measured model evidence with its stated limits, or an explicit unavailable/empty state.

## Local audit checks

| Check | Result |
| --- | --- |
| `scripts/dev.ps1 Check` | PASS: Node `v24.23.0`, npm `11.21.3`, Python `3.12.13`; API health `200`, database readiness `200`. |
| Backend non-Mongo suite | PASS: 133 passed, 62 deselected. One non-fatal warning: pytest could not write an existing `.pytest_cache` path because Windows denied access. |
| MongoDB suite | PASS: 61 passed, 1 optional speech-model skip, 133 deselected. The complete serial run passed; the video tests did not fail in that run. The same non-fatal pytest cache warning appeared. |
| Frontend suite (working tree) | PASS on the complete rerun: 79 tests in 14 files. The first full run failed the audio-history link wait after 78 passes; the test wait window was increased and the full rerun passed. |
| Ruff and ESLint | PASS. |
| Production frontend build | PASS: 3,318 modules transformed. Vite reports an advisory for chunks above 500 kB; it does not fail the build. |
| npm audit | PASS: 0 known vulnerabilities. |
| pip-audit | PASS: no known vulnerabilities in `requirements.txt` and `requirements-dev.txt`. The tool ran from a project-local uv cache. |
| Targeted Git history and working-tree scan | PASS: 583 reachable Git blobs and 226 non-ignored files scanned; no high-confidence credential pattern found. The custom regex scan is narrower than a dedicated commercial scanner. `backend/.env`, `.local/auth-current/runtime.env`, and `.local/mongo/client.env` exist, are ignored, and are not tracked. |
| Fresh clone install at remote `main` `901294b` | PASS for setup; Python 3.12.13 and 58 backend packages installed, `npm ci` added 401 packages with the two install-script warnings noted below. Fresh-clone backend tests passed 133/133. Its first full frontend run had 1 lazy-dashboard timeout (76 passed); a full-suite rerun passed 77/77. The clone is the published `main` snapshot and does not include this workspace's uncommitted fixes. |
| Live Google, real inbox, reset link, screenshots | Manual; not tested or claimed. |
| Real transaction or payment rail | Not applicable and not configured. |

The pass and skip counts above describe local automated checks using synthetic test fixtures, not live Firebase or browser results. The audio-model skip is optional and is not model validation. Backend pytest emitted a non-fatal warning that Windows denied writes to the existing `.pytest_cache`; its ACL was not changed. Fresh-clone `npm ci` also warned that the install scripts for `@firebase/util` and `protobufjs` are not approved by npm's allow-scripts policy. Installation completed successfully; this audit did not approve or run those scripts.

## Startup and recovery commands

Run each command from a PowerShell terminal at `D:\TrustGate-AI`:

```powershell
Set-Location 'D:\TrustGate-AI'
powershell -NoProfile -ExecutionPolicy RemoteSigned -File .\scripts\dev.ps1 Backend
```

Run the frontend only if no Vite terminal is already serving port `5173`:

```powershell
Set-Location 'D:\TrustGate-AI'
powershell -NoProfile -ExecutionPolicy RemoteSigned -File .\scripts\dev.ps1 Frontend
```

If Vite reports its project lock, open the existing `http://localhost:5173` tab. To restart Vite, press `Ctrl+C` in the existing frontend terminal before starting one new process. Do not bypass the lock. For a backend auth-directory override, use `.local\auth-current`; do not delete the older key directory or the MongoDB data.

## Remaining manual checks

The owner must use a browser account and mailbox they control to complete Firebase registration/verification, successful email sign-in, Google selection and one-time linking, reset email and hosted reset, old-session rejection, post-reset login, repeated Google login/logout, and mobile-page review. Keep passwords, OTPs, reset URLs, cookies, and tokens private. Confirm inbox arrival separately from Firebase accepting a send request. The app's saved data should remain actual user-created records; do not seed real views with fixtures to make screenshots look populated.

For implementation status, see [PROGRESS.md](PROGRESS.md). For browser evidence and expected authorization errors, see [CONSOLE_AND_NETWORK_AUDIT.md](CONSOLE_AND_NETWORK_AUDIT.md) and [MANUAL_END_TO_END_TEST_REPORT.md](MANUAL_END_TO_END_TEST_REPORT.md). For deployment gates, see [PHASE_11_DEPLOYMENT_PLAN.md](PHASE_11_DEPLOYMENT_PLAN.md).
