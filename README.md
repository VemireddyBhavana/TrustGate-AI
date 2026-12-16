# TrustGate AI

TrustGate AI is an educational cybersecurity prototype that helps people pause and independently verify suspicious financial requests. It analyzes content a user submits, explains available signals, and demonstrates a review workflow using simulated payments.

**It does not connect to banks or UPI, stop real transfers, monitor private messages, identify a speaker, or guarantee scam detection.** Treat every result as limited evidence and verify through a contact channel you already trust.

## What works in the local application

- Account registration, email verification, password recovery, Google sign-in, secure sessions, and owner-scoped records through Firebase Authentication and FastAPI.
- Message analysis using a trained English SMS model when its integrity-checked artifact is installed, plus deterministic wording and offline link checks. Selected Hindi and Telugu phrases have rule coverage; they do not have measured classifier performance.
- Optional, bounded local WAV transcription and analysis. Synthetic-voice detection is unavailable.
- INR beneficiary and financial assessments, central risk reviews, trusted-contact verification in an isolated synthetic demo inbox, saved incident history, and reports. Payment activity remains simulated.
- A dashboard whose counts and charts come from the signed-in owner's saved records. New accounts show zero counts and empty states; there are no preloaded example statistics in the dashboard.

The fixed `@demo.invalid` inbox and test fixtures use synthetic data by design. They are identified as demo/test data and are not presented as real contacts, model outcomes, or customer activity. Landing-page scenarios are illustrative. The supplied reference images are visual inspiration only: their company names, people, alert counts, risk scores, and detection claims are not TrustGate AI data and are not copied into product views.

## Technology and architecture

- Frontend: React, Vite, and the repository's existing responsive navy and emerald styles.
- API: Python 3.12, FastAPI, Pydantic, and PyMongo Async.
- Local database: authenticated, TLS-protected MongoDB replica set `trustgate-dev`, with transaction tests restricted to a dedicated workspace database.
- Authentication: Firebase email/password and Google identity, plus server-managed Secure, HttpOnly `__Host-` session cookies and CSRF checks.
- Analysis: deterministic rules and an optional integrity-checked English SMS model. Optional Gemini explanations require consent and cannot set security policy. Video remains disabled until its OS isolation gate is verified.

HTTP handlers, application services, persistence, analysis, and delivery adapters are kept separate. Authorization and financial restrictions are enforced on the server. See [architecture](docs/ARCHITECTURE.md), [API contracts](docs/API_DESIGN.md), [database design](docs/DATABASE_DESIGN.md), and [security requirements](docs/SECURITY_REQUIREMENTS.md).

## Run locally on Windows

Use Node.js 24 and Python 3.12. `scripts/dev.ps1` uses the project-local Node 24 runtime when installed and creates/uses `backend/.venv`. Run these commands from the repository root in PowerShell:

```powershell
Set-Location 'D:\TrustGate-AI'
powershell -NoProfile -ExecutionPolicy RemoteSigned -File .\scripts\dev.ps1 Setup
powershell -NoProfile -ExecutionPolicy RemoteSigned -File .\scripts\dev.ps1 DatabaseStart
```

Start the backend and frontend in two separate PowerShell terminals at the same repository root:

```powershell
powershell -NoProfile -ExecutionPolicy RemoteSigned -File .\scripts\dev.ps1 Backend
```

```powershell
powershell -NoProfile -ExecutionPolicy RemoteSigned -File .\scripts\dev.ps1 Frontend
```

Open `http://localhost:5173`. Keep one Vite process on port `5173`: if Vite reports a command lock, use the page served by the existing terminal. To restart it, press `Ctrl+C` in that Vite terminal, then run the frontend command once. Do not use `--bypass-lock`.

The database stores local development records under the ignored `.local` directory. Backend authentication keys use `.local/auth-current` by default and must remain stable between restarts. An explicit `TRUSTGATE_AUTH_DIR` environment variable overrides that default. The setup and configuration guide covers Firebase browser configuration, optional providers, safe database tests, and troubleshooting: [Development setup](docs/DEVELOPMENT_SETUP.md).

### Ports and live checks

| Address | Service |
| --- | --- |
| `http://localhost:5173` | React application and same-origin `/api` proxy |
| `http://127.0.0.1:8000/api/v1/health` | API liveness |
| `http://127.0.0.1:8000/api/v1/ready` | MongoDB and transaction readiness |
| `127.0.0.1:27028` | Local MongoDB replica set |

Use `/status` to see configured service and model availability. A successful API liveness check does not mean the database is ready. Unknown, unavailable, and empty states remain visible instead of being replaced by sample results.

## Check the project

Run the relevant commands from the repository root:

```powershell
powershell -NoProfile -ExecutionPolicy RemoteSigned -File .\scripts\dev.ps1 TestBackend
powershell -NoProfile -ExecutionPolicy RemoteSigned -File .\scripts\dev.ps1 TestDatabase
powershell -NoProfile -ExecutionPolicy RemoteSigned -File .\scripts\dev.ps1 TestFrontend
powershell -NoProfile -ExecutionPolicy RemoteSigned -File .\scripts\dev.ps1 Lint
powershell -NoProfile -ExecutionPolicy RemoteSigned -File .\scripts\dev.ps1 Build
```

`TestDatabase` explicitly targets the dedicated test database and removes only its named scratch collections. Do not repoint it at unrelated databases. The command records actual results; an optional model skip is not a passing inference result. See [test plan](docs/TEST_PLAN.md) and [progress evidence](docs/PROGRESS.md).

## Responsible use and limitations

- Enter only synthetic or consented test data. Do not submit passwords, OTPs, bank credentials, or private recordings without permission.
- A low-risk result means only that the checked evidence did not produce stronger findings. Models and rules can miss scams or misread content.
- Familiar faces, voices, account names, and contact responses do not establish identity. Independently contact the person or organization through a known channel.
- The application stores saved analysis and simulated payment records for owner review. It does not initiate a financial transaction.
- Firebase sends authentication messages. External trusted-contact, security, and payment notifications are unavailable; contact approval is confined to the visibly synthetic demo inbox.
- Video analysis is unavailable unless a separate worker isolation gate is satisfied. No validated synthetic-voice or visual deepfake model is configured.
- The local prototype has not passed live mailbox, Google-account, full browser, deployment, or production security review. It is not production-ready.

Read the [user guide](docs/USER_GUIDE.md), [scam detection guide](docs/SCAM_DETECTION_GUIDE.md), [audio guide](docs/AUDIO_ANALYSIS_GUIDE.md), [financial risk guide](docs/FINANCIAL_RISK_GUIDE.md), and [security reports](docs/COMPLETE_PRODUCT_AUDIT.md). The current phase status and remaining manual steps are in [project progress](docs/PROGRESS.md).


## Clone and project structure

```powershell
git clone https://github.com/VemireddyBhavana/TrustGate-AI.git
cd TrustGate-AI
```

- `frontend/src/pages/` — React pages (`PublicPages.jsx`, `AccountPages.jsx`, `DashboardPage.jsx`, `MessagePages.jsx`, `AudioScanner.jsx`, `VideoScanner.jsx`, `FinancialPages.jsx`, `RiskWorkspace.jsx`, `VerificationPages.jsx`, `ReportPage.jsx`).
- `backend/app/api/routes/` — FastAPI route handlers (`accounts.py`, `messages.py`, `audio.py`, `video.py`, `financial.py`, `risk.py`, `verification.py`, `dashboard.py`, `system.py`).
- `backend/app/services/` — Core business logic, Firebase/auth verification, and risk engine services.
- `docs/` — Architecture, API design, database schema, security requirements, threat model, and Phase 1–12 reports.
