# TrustGate AI development instructions

TrustGate AI is an educational financial cybersecurity project. Its purpose is to help people pause and independently verify suspicious requests before they act. The demonstration uses simulated payments and synthetic or consented test data. The project owner is learning cybersecurity and plans a ten-day implementation across 12 phases.

## Phase and Git workflow

- Read `docs/PROGRESS.md` and the assigned phase in `docs/PROJECT_PLAN.md` before editing. Inspect the workspace, existing diffs, and relevant design documents. Preserve existing work and functionality.
- Complete only the phase the owner assigned. Work in small, focused changes. Follow existing Git conventions once a repository exists. Never commit, push, or rewrite history without explicit approval.
- Document security decisions, assumptions, design changes, and open questions in the relevant specifications and `docs/PROGRESS.md`. Run the applicable checks, record actual outcomes and gaps, and mark completion only after the phase acceptance criteria are met. Stop and wait for explicit approval before starting the next phase.
- Do not provision paid resources without explicit approval. Never connect TrustGate AI to real payment rails, initiate or authorize financial transactions, or claim to block a real transfer. Keep notifications in the isolated demo transport unless a subsequent assignment authorizes live delivery to consented contacts.

## Architecture and code standards

- Follow the contracts in `docs/ARCHITECTURE.md`, `docs/API_DESIGN.md`, and `docs/DATABASE_DESIGN.md`. Keep HTTP handlers thin and separate schemas, application rules, persistence, analysis, and delivery adapters. Keep security decisions server-side. Use typed interfaces and explicit state transitions.
- Scope account-owned operations to the authenticated owner. Derive verification context from the server's stored snapshot. Use atomic predicates and transactions for shared state and audit events. Define retry and failure behavior alongside each write path.
- Prefer simple, reusable components, explicit validation, safe defaults, pinned compatible dependencies, and readable names. Maintain keyboard navigation, clear labels, and accessible status feedback.
- Explain important decisions in plain language. Define unfamiliar terms at first use and show how they relate to a concrete TrustGate AI scenario.

## Local development conventions

- Use Node.js 24, Python 3.12, and the checked-in `frontend/package-lock.json` and backend requirements files. Use `scripts/dev.ps1` and `npm.cmd` from PowerShell. Keep portable runtimes, caches, and keys in the ignored `.local` directory, and Python packages in `backend/.venv`.
- Use the Vite `/api` proxy on loopback and retain a narrow CORS policy. Keep browser configuration public. Use `GET /api/v1/health` for API liveness and `GET /api/v1/ready` for live database readiness. Never report failed or skipped infrastructure checks as successful.
- Use the authenticated, TLS-protected `trustgate-dev` replica set for local development. Run transaction tests only against the dedicated workspace database and clean up their named scratch collections. Preserve each developer's unrelated databases and settings. See `docs/DEVELOPMENT_SETUP.md` for the verified workflow.

## Security and evidence

- Show live service responses or records created by the running application in normal user views. Use empty or unavailable states when records or services are missing. Keep generated fixtures in tests and clearly identified examples in documentation. Payment records always come from the simulator.
- Store INR as integer paise. Scope beneficiaries, assessments and requests to the authenticated owner. Bind decisions to immutable server snapshots. Treat recipient history as evidence and keep changed destinations separate from prior familiarity. Derive approval and restriction states on the server, preserve credential restrictions, and keep payment completion behind the approved future verification workflow. A ham result carries no financial decision authority.
- Keep trained-model output, rule findings, and evaluation results separately labeled. Run actual inference on submitted content when an integrity-checked model supports it. Report missing models or unsupported languages explicitly. Use verified datasets and held-out evaluation for any performance claims.
- Keep access and refresh credentials in Secure, HttpOnly `__Host-` cookies. Match exact origins and validate CSRF for browser writes. Check active user and session state on each protected request. Serialize browser refreshes, revoke a verified replay, and use MongoDB transactions for critical session changes and their audit events.

- Enforce the controls in `docs/SECURITY_REQUIREMENTS.md`. Treat submitted content, files, URLs, model outputs, and provider responses as untrusted. Prevent executable upload handling and automatic fetching of suspicious links. Keep authorization and decision policy independent of AI outputs.
- Never hardcode secrets or store raw passwords, OTPs, or banking credentials. Keep secrets, request contents, media, and contact details out of telemetry. Use data minimization and expire short-lived material server-side.
- Use `docs/TEST_PLAN.md` for applicable unit, integration, security, and end-to-end checks. Test authorization, denied paths, replay resistance, and concurrent changes for any affected feature. Use only authorized environments and synthetic or consented data.
- Never fabricate tests, model results, confidence, accuracy, statistics, or implemented capabilities. Verify external claims against primary sources. Report unknown, failed, or unsupported analysis explicitly and keep experimental models off the mandatory path.
- Keep provider keys in the ignored backend configuration. Record Resend API acceptance, mail-server delivery, and mailbox arrival separately. Gemini requests use explicit consent and server-selected topics.
