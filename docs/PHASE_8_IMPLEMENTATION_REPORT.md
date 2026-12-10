# Phase 8 implementation and verification

**Date** 2026-12-10, Asia/Calcutta

**Local branch** `feature/phase-8-risk-engine`

**Starting commit** `79e65d3878602fb181533beebd8f7300c413ff7c`

## Repository baseline and checkpoint

The published Phase 1–6 product tip is `79e65d3`. The main branch already includes that tip through the PR merge. The six previously reviewed documentation files were staged and their staged blobs matched the reviewed files. The automatic approval reviewer rejected the local commit because it could not verify approval from the attached instructions. The local Phase 8 branch uses the verified product tip while the documentation checkpoint remains staged separately. Phase 8 edits are unstaged.

The final history review found earlier private record references, a transcript excerpt and a personal download path in reachable commits. Current documents redact those details. A pattern and exact configured-value scan found no live provider or database/auth credentials. Publication is held pending the owner's decision. Preserve the redaction, review repository and artifact access, and coordinate any authorized history remediation with collaborators so old copies and references can be addressed without unplanned branch changes. Keep private values out of tickets and reports. There was no history rewrite.

## Implemented behavior

- Message findings use the saved model label and deterministic wording and offline-link codes. Audio uses local transcription findings and measured quality indicators. Financial and beneficiary evidence uses exact INR paise, current recipient versions and stored simulator history. The adapter for future Phase 7 results has typed audio-track, vision, sampled face, quality and experimental model fields. The active API reports video unavailable.
- `phase8-evidence-1` normalizes provenance and explicit evidence states. `phase8-categorical-1` assigns the advisory category and separate simulator disposition without percentages. Rules deduplicate repeated observations and correlated categories and preserve conflicting evidence. Missing or unevaluated evidence supplies no negative observation.
- The simulator checks the strongest retained disposition for the exact owner-bound assessment and rechecks the amount, beneficiary, destination, source versions and time window. The owner-fenced transaction protects retries and concurrent writes. Credential restrictions deny request creation. A later policy restriction transitions an already reviewable matching simulated request to paused with audit and an unchanged immutable payment snapshot.
- MongoDB `risk_assessments` persists an immutable snapshot, provenance, reason codes, model gaps and recommendations. Owner/key uniqueness covers replay. History, subject, payment-disposition and TTL indexes support owner reads and retention. Events share the request correlation. A new account sees actual zero counts.
- The existing consented Gemini service receives minimized findings and no raw messages, transcripts, beneficiary details, amounts or IDs. The deterministic policy has no dependency on it. Declined consent uses local guidance. The provider-disabled request returned local fallback. Provider mocks tested redaction and rejected an attempted authority override. This phase made no live Gemini request, so live output for combined assessments remains unverified.
- The React workspace has saved-evidence selection, a bound-financial-context review, a live pending state, expandable results, labeled advice, history, and report feedback. Reduced-motion preferences remain in effect. The dashboard reads stored totals, recent assessments, review counts and restricted simulation attempts. JSON reports use the authorized API; the printable route uses the saved assessment. [Risk policy](RISK_POLICY_REFERENCE.md) · [Design and schemas](PHASE_8_RISK_ENGINE_DESIGN.md) · [API contracts](API_DESIGN.md#phase-8-combined-risk-endpoints) · [Collection and indexes](DATABASE_DESIGN.md#risk_assessments)

## Challenge cases

These are controlled synthetic examples from the live MongoDB API tests, the actual browser run and isolated policy/provider tests. They are functional observations, with no real-world fraud accuracy claim.

| Case | Expected policy | Observed result | Outcome |
| --- | --- | --- | --- |
| 1. Ordinary conversation | Few observed warnings under evaluated wording coverage | Lower observed concern, with no detected warning | Pass |
| 2. Emergency payment | Pressure and associated payment or identity warnings escalate | High concern with emergency, urgency and payment wording | Pass |
| 3. Claimed family identity | Show identity and urgent wording independently | Impersonation and urgency were stored as detected indicators | Pass |
| 4. Emergency, secrecy and verification avoidance | Preserve both pressure and isolation | Emergency, secrecy and verification avoidance were detected | Pass |
| 5. OTP disclosure | Credential policy takes precedence | Restricted with credential rule and omitted private value | Pass |
| 6. Fake bank representative | Warning groups preserve identity and pressure | High concern, with threat, impersonation and verification avoidance | Pass |
| 7. Suspicious URL | Offline characteristics support elevated concern | Elevated concern and suspicious URL code. Raw URL absent from the risk report | Pass |
| 8. Unfamiliar beneficiary | No destination familiarity established | Insufficient familiarity explicitly recorded. The simulation stayed paused | Pass |
| 9. Changed beneficiary | New destination version warrants review | Destination change detected and new version included in the bound result | Pass |
| 10. Amount mismatch | Compare exact stored paise with wording | Amount mismatch detected between wording and 50,050 paise | Pass |
| 11. Insufficient history | Expose an evidence gap | Amount-baseline and unfamiliar-recipient gaps were recorded | Pass |
| 12. Repeated request | Deduplicate related activity and show repeated request | Existing same-destination request produced a duplicate finding | Pass |
| 13. Suspicious audio | Reuse speech over actual submitted WAV | Faster Whisper returned available. The saved wording recorded urgency, emergency, impersonation, secrecy and financial intent | Pass |
| 14. Message plus financial | Combine warning groups and preserve review | High concern for a real saved payment-wording amount mismatch plus recipient risk. Simulator stayed paused | Pass |
| 15. Message, audio and financial | Preserve the strongest actual restriction | Restricted at 50,051 paise with all three sources. Simulator POST returned `422` | Pass |
| 16. Ham with social engineering | The classifier cannot cancel warning evidence | A ham result coincided with strong wording findings. The Chrome case still restricted creation | Pass |
| 17. Missing audio and video | Treat gaps explicitly | Audio marked missing when unselected. Video unavailable. Text and financial evaluation remained usable | Pass |
| 18. Synthetic voice unavailable | Report the missing detector | WAV transcription completed and synthetic-voice status was unavailable | Pass |
| 19. Contradictory evidence | Keep positive and negative evidence visible | Positive credential evidence and a separate checked negative were recorded. Financial restriction won | Pass |
| 20. Repeated or correlated evidence | Preserve provenance without increasing a group twice | The financial-linked message was loaded once even when selected again. Duplicate pressure kept one policy category | Pass |
| 21. Beneficiary changes after assessment | Require updated context | Changed destination produced a stale binding observation. Existing submission returned `409` | Pass |
| 22. Amount changes after assessment | Bind creation to the exact financial snapshot | A fresh assessment used 85,000 paise. Combining the old assessment ID with the new incident was rejected | Pass |
| 23. Cross-account ID | Deny foreign requests and reports | Foreign evidence, assessment, report, and explanation reads/writes returned `404` | Pass |
| 24. Gemini unavailable | Explain using local deterministic guidance | Consented browser request with the provider disabled returned `rule_fallback` and `financialAuthority:"none"` | Pass |
| 25. Override through provider or client | Reject authority or score overrides | Invalid API payloads returned `422`. Mocked provider output containing an authority field failed validation and returned local fallback | Pass |

## Actual browser verification and artifacts

Chrome, Vite, FastAPI and the authenticated TLS MongoDB replica set exercised registration, sign-in, an empty dashboard, actual message classification, local WAV inference, beneficiary creation, a financial assessment, evidence selection, combined risk creation and review, and local explanations with and without provider consent. The limited financial assessment recorded a paused simulation from the risk workspace. The subsequent combined credential restriction denied creation and removed the recording action from its risk result. The dashboard showed two saved assessments and one restricted attempt.

The assessment persisted in MongoDB and remained unchanged after a browser reload and isolated FastAPI restart. Another account saw zero combined assessments and got `404` for the first account's result. Chrome captured the JSON download and matched it to the saved result, then generated a 275,603-byte A4 PDF from the printable route. Keyboard activation focused the next step's heading. The 375px viewport had no horizontal overflow and reduced-motion preference was active. The synthetic account fixtures were removed in scoped transactions. Sanitized audits and rate-limit buckets follow regular retention.

The ignored `.local/phase8-browser` directory contains `risk-evidence-selection.png`, `risk-findings-desktop.png`, `risk-findings-mobile.png`, `risk-dashboard-mobile.png`, `combined-report.pdf`, and `results.json`. These artifacts use the actual browser and synthetic inputs.

## Checks and remaining limits

Backend regression passed 113 tests. Live TLS MongoDB integration passed 37 tests, including five new risk cases. Frontend regression passed 53 tests across ten files. The suites recorded no failed or skipped tests. Pytest deselected only the other suite's marker group in each run. MongoDB checks included account boundaries, real saved evidence, concurrent replay, pause of an existing record, hidden credentials and safe `503` handling in an isolated database-error test.

Ruff, ESLint and the production Vite build passed. All 27 Mermaid diagrams parsed and 107 local Markdown links resolved. Git whitespace checks covered the six staged checkpoint documents and the current Phase 8 changes. npm reported zero vulnerabilities, and the OSV-backed audit of all three Python requirements files found no known vulnerabilities. The browser initially exposed an ambiguous accessible name on the evidence selectors, which was corrected with explicit labels and verified on rerun.

Phase 7's runtime video and experimental model controls remain separately owned. Synthetic voice remains unavailable. The translated provider-response quality and live combined Gemini flow were not verified. Resend/password-recovery status and other Phase 1–6 limitations are unchanged. Phase 9 contact enrollment, notification and confirmation remain future work. [Phase 1–6 checkpoint](PHASE_1_TO_6_FINAL_REPORT.md) · [Phase 7 integration](PHASE_7_INTEGRATION_CONTRACT.md) · [Phase 9 contract](PHASE_9_INTEGRATION_CONTRACT.md)

## Professional report checkpoint

The four report types use one owner-protected React preview and A4 layout. The redesign reviewed all five pages of the previous combined PDF in PDFium and found edge-to-edge text, a wrapped beneficiary identifier, repeated model versions, and recommended actions pushed onto a sparse last page. The new first page presents outcome, financial status, independent verification and next actions. Detailed codes, versions and complete references appear in the appendix. The central engine, permission rules and JSON contracts retain their original behavior. [Report design guide](REPORT_DESIGN_GUIDE.md)

Chrome generated actual PDF and JSON files for ordinary, suspicious, Hindi and Telugu message scans, an audio analysis, a financial assessment, a high-concern combined assessment and a restricted combined assessment. The eight JSON exports matched the saved API projections, and a workspace MongoDB read checked the underlying producer results or combined observations and decisions. The public test context received `401`, foreign authenticated reads returned `404` for each report type, and mismatched or unsupported report routes exposed no report. The simulator still denied the credential-linked request with `422`. The browser checked the report layout at 375 CSS pixels. All fixtures were synthetic and scoped test records were removed.

Rendered and visually reviewed all 19 pages of the eight final PDFs with PDFium. The PDFs measured approximately 595 × 842 pt, with 17 mm side margins, white pages, page numbers and repeated headers on continuing tables. Checked long reference strings, the long fictional beneficiary name, ₹500.51, Devanagari and Telugu glyphs, long findings, and the multiple-page restricted report for clipping or overlapping. The restricted document uses four pages, compared with five in the previous implementation. The desktop and mobile screenshots use the actual preview.

The final checkpoint passed 113 backend tests, 37 live MongoDB tests and 58 frontend tests with zero failures or skips. Ruff, ESLint, the production Vite build, all 27 Mermaid diagrams and Git whitespace checks passed. The updated npm lockfile audit reported zero vulnerabilities. The backend dependency set was unchanged by the redesign. A scan of all 16 exported PDF and JSON files found no configured credential matches or token-pattern candidates. The local website, API health and database readiness returned `200`. The three services were left running with external providers disabled in the test API process.

Artifacts are under the ignored `.local/report-redesign` directory. Each of `message-ordinary`, `message-suspicious`, `message-hindi`, `message-telugu`, `audio`, `financial`, `combined-high` and `combined-restricted` has a `.pdf` and a `.json`. The directory also contains `report-preview-desktop.png`, `report-preview-mobile.png` and machine-readable verification results. The PDF action uses the browser's print dialog. The report copy is English; the Hindi and Telugu cases check font rendering of saved language coverage labels. The report uses saved local policy explanations without requesting Gemini.

For manual inspection, sign in and open [Security reports](http://127.0.0.1:5173/reports) or [Central risk assessment](http://127.0.0.1:5173/risk). Use an owned record with these preview routes.

| Report | Local preview route |
| --- | --- |
| Message | `http://127.0.0.1:5173/reports/message/<incident-id>` |
| Audio | `http://127.0.0.1:5173/reports/audio/<incident-id>` |
| Financial | `http://127.0.0.1:5173/reports/financial/<financial-assessment-id>` |
| Combined | `http://127.0.0.1:5173/risk/<risk-assessment-id>/report` |

Report changes comprise `frontend/package.json`, `frontend/package-lock.json`, `frontend/src/App.jsx`, `frontend/src/components/ReportDownloadButton.jsx`, `frontend/src/components/SecurityReport.jsx`, `frontend/src/pages/ReportPage.jsx`, `frontend/src/pages/RiskDetailPage.jsx`, `frontend/src/product.css`, `frontend/src/report.css`, `frontend/src/services/reportPresentation.js`, `frontend/src/ReportPage.test.jsx`, and the report sections of the Phase 8 implementation report, progress and user guide. `docs/REPORT_DESIGN_GUIDE.md` documents report reuse for future media.

The six previously staged Phase 1–6 files remain isolated in the index. Any Phase 8 checkpoint should include the reviewed implementation and report changes after the earlier documentation checkpoint is resolved separately. Suggested report-specific subject if split into a follow-up commit is `feat: redesign TrustGate AI security reports`. No commit, push, or history rewrite was performed.

## Local startup and manual routes

Run from `D:\TrustGate AI` in PowerShell. Start the database once through the workspace launcher.

```powershell
.\scripts\dev.ps1 DatabaseStart
```

Start the API in a separate PowerShell window. Installed FFmpeg/FFprobe and the pinned speech artifact are required for real WAV inference.

```powershell
$env:ENABLE_AUDIO_ANALYSIS = 'true'
$env:ENABLE_LIVE_EMAIL = 'false'
$env:ENABLE_GEMINI = 'false'
.\scripts\dev.ps1 Backend
```

Start Vite in another window.

```powershell
.\scripts\dev.ps1 Frontend
```

- Dashboard `http://127.0.0.1:5173/dashboard`
- Central workspace `http://127.0.0.1:5173/risk`
- Saved assessment `http://127.0.0.1:5173/risk/<assessment-id>`
- Printable report `http://127.0.0.1:5173/risk/<assessment-id>/report`
- API liveness and readiness `http://127.0.0.1:8000/api/v1/health` and `http://127.0.0.1:8000/api/v1/ready`

## Phase 8 file inventory

| Area | Created | Updated |
| --- | --- | --- |
| Backend | `backend/app/analysis/risk.py`, `backend/app/api/routes/risk.py`, `backend/app/db/risk.py`, `backend/app/schemas/risk.py`, `backend/app/services/risk.py` | `backend/app/main.py`, `backend/app/db/dashboard.py`, `backend/app/security/body_limit.py`, `backend/app/services/financial.py`, `backend/app/services/gemini.py` |
| Frontend | `frontend/src/pages/RiskWorkspace.jsx`, `frontend/src/pages/RiskDetailPage.jsx`, `frontend/src/services/risk.js` | `frontend/src/App.jsx`, `frontend/src/components/WorkspaceLayout.jsx`, `frontend/src/pages/DashboardPage.jsx`, `frontend/src/product.css`, `frontend/src/services/reports.js` |
| Tests | `backend/tests/test_risk_policy.py`, `backend/tests/test_risk_mongo.py`, `frontend/src/RiskWorkspace.test.jsx` | `backend/tests/test_ai_email_security.py`, `frontend/src/DashboardPage.test.jsx` |
| Documentation | `docs/PHASE_8_IMPLEMENTATION_REPORT.md`, `docs/CENTRAL_RISK_ENGINE_GUIDE.md`, `docs/RISK_POLICY_REFERENCE.md`, `docs/PHASE_9_INTEGRATION_CONTRACT.md` | `docs/PROGRESS.md`, `docs/PHASE_8_RISK_ENGINE_DESIGN.md`, `docs/ARCHITECTURE.md`, `docs/API_DESIGN.md`, `docs/DATABASE_DESIGN.md`, `docs/THREAT_MODEL.md`, `docs/SECURITY_REQUIREMENTS.md`, `docs/TEST_PLAN.md`, `docs/USER_GUIDE.md` |

Proposed Phase 8 commit after review and separation of the held documentation checkpoint: `feat: add central fraud risk assessments`. Phase 8 has no commit, push or merge.
