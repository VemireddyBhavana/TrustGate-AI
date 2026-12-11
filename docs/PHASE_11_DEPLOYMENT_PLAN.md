# Phase 11 deployment readiness plan

This is preparation only. Phase 11 has not started. No cloud resources were created and nothing was deployed. Keep payment mode `simulation`; do not publish this local prototype or place provider keys in the frontend.

## Readiness status

| Area | Current evidence | Gate before deployment |
| --- | --- | --- |
| Application | Local FastAPI and React/Vite; frontend tests, lint, and build pass. | Complete authenticated browser, report, keyboard, and responsive verification. |
| Database | Local authenticated TLS replica set with transaction tests on an isolated database. | Select managed MongoDB topology, least-privilege identities, TLS, backup/restore and deletion controls. |
| Authentication | Secure cookie, CSRF, session, and owner-scope behavior covered by automated regressions. | Confirm production HTTPS, exact origins, secure `__Host-` cookies, key rotation, rate limits, and recovery delivery. |
| Notifications | Synthetic demo mode; no live Resend request during Phase 10. | Separately authorize a consented recipient, test provider acceptance and mailbox delivery, and record each state separately. |
| Gemini | Disabled in the test environment; no live request. | Obtain explicit consent, set server-side secret, verify redaction/fallback and bounded structured output. |
| Video | Feature disabled by default. Queued API admission, a separate worker process, worker-only MongoDB role, transactional ten-job queue cap, local worker lock, leases and deadline are implemented. | Add OS-level no-egress sandboxing, hard process-tree resource/termination limits, independently running crash cleanup, and multi-host concurrency controls. Verify video speech handling before enabling. |
| Models | English SMS model and checksum are local; no validated visual-deepfake or synthetic-voice model. | Review provenance, redistribution terms, checksum, held-out evaluation, abstention, and supported resource budget for each model. |
| Dependencies | `npm audit` found 0 vulnerabilities; pip-audit found no known issues across core, development and optional audio requirement sets; `uv pip check` passed for 59 installed packages. Current Bandit scan: 19 low findings, 0 medium/high, reviewed as subprocess heuristics and token-field/key-ID false positives. | Verify executable/model update and rollback policy. |
| Operations | Local readiness endpoints and isolated dev startup are documented. | Define redacted logs, monitoring, incident response, backup encryption, restore exercises, retention, and spend controls. |

## Environment plan

- Keep frontend configuration public and non-secret. Terminate HTTPS at an approved ingress and allow only exact application origins.
- Store MongoDB, Resend, and Gemini secrets in the chosen host's secret manager. Rotate keys without recording them in deployment logs or reports.
- Run MongoDB with transaction support, encrypted connections/storage, scoped application access, monitored backups, and a rehearsed owner-deletion process.
- Build the backend from pinned requirements and the frontend from `package-lock.json`. Pin and scan FFmpeg/FFprobe binaries and model artifacts independently of Python package audits.
- Do not expose raw uploads through static hosting or logs. Keep the media worker isolated from API credentials and outbound network access. Define short media retention and verify cleanup after failure and restart.
- Retain simulation-only payment policy. Any later request for real rails requires a separate project decision and authorization.

## Local handoff

Continue from `feature/phase-10-product-integration` in `D:\TrustGate-AI-Phase10`. Finish Phase 10 browser and restart checks and resolve the worker gate before considering any deployment work. Phase 11 requires a separate explicit assignment. Phase 12 remains unstarted.

