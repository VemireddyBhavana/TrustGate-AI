# TrustGate AI

**Intelligent Financial Fraud Prevention and Trusted Verification System**

**Stop Fraud Before Money Is Transferred.**


## The problem

In a hypothetical case, a father receives a video call from someone who looks and sounds like his daughter. The caller claims an emergency, asks for ₹50,000, and urges him to keep the request secret. The father recognizes the apparent face and voice and sends the money. An independent check through a channel established before the call would give him a chance to question the request. The FTC describes this pattern and advises contacting the person using a number already known to be theirs. [FTC guidance on AI-enabled family emergency scams](https://consumer.ftc.gov/consumer-alerts/2023/03/scammers-use-ai-enhance-their-family-emergency-schemes)

## Planned solution and objectives

- Flag suspicious requests from pasted messages and explain manipulation, payment intent, requests for credentials, and unusual beneficiary or amount details. Inspect URL text locally without fetching it.
- Combine those signals into a readable risk assessment with evidence coverage and a suggested next step.
- Pause a risky simulated transfer, ask a previously enrolled contact through a separate channel, and let the user make a separate review decision after positive verification.
- Show incident history, verification and transaction states, and a dashboard derived from stored records. Keep an audit trail of security decisions.
- Expand coverage to English, Telugu, and Hindi, including selected transliterated variants. Add bounded audio transcription and video audio extraction when validated. Evaluate possible synthetic audio and video indicators separately.

## Planned system

The React interface will send requests to a FastAPI service. The service will enforce access, run a CPU-friendly text and financial analysis, store structured results in MongoDB, and control contact verification and simulated payment states. A restricted worker is planned for optional audio and video processing. The essential pause-and-verify path uses a separate demo inbox and works independently of media models and live notifications.

The proposed stack is React and Vite, Tailwind CSS, React Router, Recharts, and a `fetch` wrapper. The backend uses Python, FastAPI, Uvicorn, Pydantic v2, MongoDB with PyMongo Async, signed JWT access tokens, and Argon2id. Pytest and optional Postman collections cover development checks. Optional media uses FFmpeg and a small multilingual Whisper model, with OpenCV, PyTorch, Transformers, or scikit-learn added where justified. Hosting and exact dependency versions are pending. [Architecture and compatibility review](docs/ARCHITECTURE.md)

## Phase 9 trusted-contact demo

Phase 9 adds owner-scoped contact enrollment, explicit consent, a separate synthetic inbox, one-time incident review links, and a final owner review for simulator records. Verification timelines come from retained owner-scoped audit events; minimized JSON and print-to-PDF reports use saved verification details. The demo inbox accepts only assigned `@demo.invalid` labels, keeps pending link material in process memory, and sends no external contact email. Firebase Authentication handles account verification and password recovery; TrustGate contact and security notifications remain unavailable externally. Contact confirmation does not complete a payment; all completion remains a simulation state.

## Development status and roadmap

Authenticated message scans use a trained English SMS spam classifier where supported, check wording and links offline, and store bounded evidence in MongoDB. Selected Hindi and Telugu cues have rule coverage. The local website includes owner-scoped simulator beneficiaries, INR financial assessments, audio analysis when explicitly enabled, security reports, email account workflows, and an optional consent-gated Gemini explanation. New accounts have empty history and receive a review finding when payment history is insufficient. This is not a production or live fraud-prevention service. [Progress](docs/PROGRESS.md) · [Financial risk guide](docs/FINANCIAL_RISK_GUIDE.md) · [Email and Gemini setup](docs/EMAIL_AI_SETUP.md)

1. Cybersecurity fundamentals, requirements, and system design
2. Environment setup and project initialization
3. Backend, database, and secure authentication
4. Scam, social engineering, and multilingual text analysis
5. Financial and beneficiary risk analysis
6. Audio transcription and experimental synthetic-audio analysis
7. Video processing and experimental synthetic-video analysis
8. Central risk assessment and decision engine
9. Trusted-contact verification and simulated payment prevention
10. Frontend and security dashboard
11. Cybersecurity testing and deployment
12. Documentation, presentation, and final demonstration

[Ten-day plan, dependencies, and acceptance criteria](docs/PROJECT_PLAN.md)

## Run locally on Windows

See the [user guide](docs/USER_GUIDE.md) for the main browser flows and the [Phase 1–6 verification report](docs/PHASE_1_TO_6_FINAL_REPORT.md) for measured results and open provider checks.

The verified project runtimes are Node.js 24.23.0 and Python 3.12.13, with Git, uv, OpenSSL from Git for Windows, and MongoDB Community 8.0.40. The project can use portable runtimes from `.local/runtime` and an isolated Python environment at `backend/.venv`. [Installation and configuration guide](docs/DEVELOPMENT_SETUP.md)

From the project root, run setup and start the workspace database. The database launcher generates local credentials automatically and supplies the API with its connection settings. The component `.env.example` files show optional overrides.

```powershell
powershell -NoProfile -ExecutionPolicy RemoteSigned -File .\scripts\dev.ps1 Setup
powershell -NoProfile -ExecutionPolicy RemoteSigned -File .\scripts\dev.ps1 DatabaseStart
```

Run the following in two separate PowerShell windows, both at the project root. Open `http://localhost:5173` to see live service status. The API is at `http://127.0.0.1:8000/api/v1`.

```powershell
powershell -NoProfile -ExecutionPolicy RemoteSigned -File .\scripts\dev.ps1 Backend
powershell -NoProfile -ExecutionPolicy RemoteSigned -File .\scripts\dev.ps1 Frontend
```

Use the same script with `TestBackend`, `TestDatabase`, `TestFrontend`, `Lint`, `Build`, or `Check`. The database suite requires the running workspace replica set. Stop Vite and FastAPI with `Ctrl+C` in their terminals, then run `DatabaseStop` to preserve the local database files for the next session. [Testing and troubleshooting](docs/DEVELOPMENT_SETUP.md#check-and-test)

Open `/register` and use an email address you control plus a passphrase of at least 15 characters. Firebase Email/Password and Google authentication require the privately configured Firebase project ID, Web API key, and Web App ID; see [Firebase Authentication setup](docs/FIREBASE_AUTH_SETUP.md). Firebase's hosted action pages handle verification and password reset. TrustGate-specific external notifications are unavailable. The backend keeps its local authentication keys in the ignored, restricted `.local/auth-current` directory through `TRUSTGATE_AUTH_DIR`. [Authentication guide](docs/AUTHENTICATION_GUIDE.md)

## Local authentication and connectivity verification - 2026-12-14

The current local services are running on MongoDB `27028`, FastAPI `8000`, and Vite `5173`. The reported API 502s were caused by Windows denying `scripts/local_auth.py` access to the older `.local/auth` directory before FastAPI could start. The original keys were preserved. This workspace now uses the ignored, restricted `.local/auth-current` directory through `TRUSTGATE_AUTH_DIR`; keep it stable across backend restarts or browser sessions will need a new sign-in. To start another backend process from the project root, set the override first:

```powershell
$env:TRUSTGATE_AUTH_DIR = (Join-Path (Get-Location) '.local\auth-current')
powershell -NoProfile -ExecutionPolicy RemoteSigned -File .\scripts\dev.ps1 Backend
```

The earlier API 502 root cause was FastAPI failing before bind because Windows denied access to the previous auth-key directory; `TRUSTGATE_AUTH_DIR` preserves the keys under `.local/auth-current`. Current Firebase implementation and verification status are recorded in the [Firebase report](docs/FIREBASE_AUTHENTICATION_REPORT.md), [authentication report](docs/AUTHENTICATION_VERIFICATION_REPORT.md), [email delivery guide](docs/EMAIL_DELIVERY_GUIDE.md), [console/network audit](docs/CONSOLE_AND_NETWORK_AUDIT.md), and [manual test report](docs/MANUAL_END_TO_END_TEST_REPORT.md). The live Firebase password endpoint was reached with a synthetic invalid credential pair and returned the expected generic `401`; successful account authentication, provider email acceptance, inbox receipt, and Google popup remain pending manual verification. Phase 10 remains partial; Phase 11 and Phase 12 have not started.

## Scan a message

Use `/scan` to submit a message and `/incidents` to reopen stored results. English SMS spam predictions use the locally trained model. The scores are uncalibrated. English input from other sources gets a dataset limitation, and Hindi, Telugu, mixed, or uncertain input gets partial rule coverage. The scanner analyzes links offline. It stores only result data and bounded evidence. [Scanner guide](docs/SCAM_DETECTION_GUIDE.md)

To enable model predictions, obtain the official UCI dataset, verify its checksum, and train the local artifact with the commands in the setup guide. The scanner reports rule findings and an unavailable model status if the artifact is absent or unverified. [Dataset manifest](datasets/manifest.json) · [Training and evaluation commands](docs/DEVELOPMENT_SETUP.md#train-and-evaluate-the-sms-model)

## Limitations and responsible use

- Payments are simulation records only. Use the project for education and authorized testing, with fictional or consented material. Avoid submitting real banking credentials, OTPs, or private recordings.
- A low-risk label describes signals the system found in available evidence. Detection can miss scams, especially with unfamiliar languages, slang, or degraded media. The score is a rule-based index. Model availability and uncertainty are reported separately.
- A familiar face or voice and a trusted contact's confirmation each provide limited evidence. Real decisions require independent checks through known channels. If asked to share a password, OTP, or banking credential, stop and contact the institution using a channel you already trust.

Start with the [cybersecurity learning guide](docs/CYBERSECURITY_BASICS.md), [requirements](docs/REQUIREMENTS.md), or [threat model](docs/THREAT_MODEL.md).

## Phase 10 integration status

The Phase 10 branch integrates consented video jobs with owner-scoped history, central risk assessment, dashboard counts, and reports. Upload admission returns `202`; a separate worker consumes a MongoDB-backed queue capped at ten waiting jobs. Owners can cancel queued jobs. Media processing uses a cancellable child process, fixed FFmpeg arguments, file-only protocol access, and process-tree termination on timeout. An independent cleanup command and Kubernetes worker/cleanup templates are included.
TrustGate AI is an educational cybersecurity prototype for people deciding how to respond to suspicious financial requests. It explains signals such as urgency, secrecy, requests for credentials, and unfamiliar recipients, and demonstrates a simulated pause-and-review workflow.

The Phase 10 integration checkpoint 18a74cf is on the feature branch. The finalization hardening was committed as e447e7a and pushed to origin/feature/phase-10-product-integration. Phase 10 remains partial: the Windows worker is not an OS sandbox, the Kubernetes image/network/storage templates have not been built or applied, and CPU/memory/disk enforcement plus CNI egress rules remain unverified. Keep video disabled by default. No validated visual deepfake or synthetic-voice model is configured. See the [Phase 10 report](docs/PHASE_10_IMPLEMENTATION_REPORT.md), [multimodal guide](docs/MULTIMODAL_INTEGRATION_GUIDE.md), and [test report](docs/END_TO_END_TEST_REPORT.md).

## Firebase authentication status

Firebase authentication is active in the local FastAPI process. The backend loaded the Firebase project settings from the ignored `backend/.env`, and `/api/v1/auth/firebase-config` returns the expected public SDK configuration directly and through Vite. The root-level path `backend.env` does not exist; `backend/.env` is the file the application loads. Health, database readiness, and CSRF return `200`; anonymous protected-profile requests return the expected `401`. A real Firebase sign-in request with a reserved synthetic identity returned `401 invalid_credentials`, confirming the live email/password request path without creating an account or sending email. Registration, successful sign-in, email actions, Google popup, password reset, and browser Console/Network inspection still require your manual account and mailbox actions. Unsupported TrustGate-specific external notifications remain unavailable. See the Firebase and manual verification reports for exact results.
