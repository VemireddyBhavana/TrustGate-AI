# Phase 10 end-to-end and regression test report

Run date: 2026-12-11 (Asia/Kolkata). Python 3.12.13, Node 24.23.0, authenticated TLS MongoDB replica set on the dedicated Phase 10 database, FFmpeg/FFprobe 9.1. No live provider credentials or payment rails were used.

## Results

| Suite/check | Result |
| --- | --- |
| Backend without Mongo cases | 125 passed, 2 optional audio skips, 50 deselected. |
| Dedicated MongoDB cases | 49 passed, 1 optional speech-model skip, 127 deselected. |
| Combined backend | 174 passed, 3 skipped, 0 failed across the separate runs. |
| Frontend Vitest | 67 passed across 13 files. |
| Ruff / ESLint | Passed. |
| Vite build | Passed; 3,306 modules transformed. Dashboard chunk 477.60 kB raw / 133.89 kB gzip. |
| npm audit | 0 vulnerabilities. |
| pip-audit | No known vulnerabilities across core, development, and optional audio requirements. |
| `uv pip check` | All 59 installed packages compatible. |
| Bandit | 19 low findings, 0 medium/high; findings reviewed as subprocess and token-field heuristics. |
| `git diff --check` | Passed. |

The non-Mongo test run disabled environment-file loading in that isolated test process because the sandbox denied access to the Phase 10 private Mongo environment file; the MongoDB suite ran via `scripts/dev.ps1 TestDatabase` against the named dedicated database. The normal Vite test/build attempts first hit sandbox write denials; approved reruns under Node 24 passed. One initial heartbeat-only rerun failed in an elevated temporary directory, then passed focused and in the full unit suite.

## Video workflow coverage

Automated MongoDB/API scenarios verify consent, `202` job admission, queue status, worker claim/processing, queue counter decrement, authenticated owner finalization, exact replay, conflicting idempotency key rejection, foreign-owner denial, saved history, risk assessment and dashboard counts. A queue saturation test admits ten synthetic H.264 jobs and verifies the next upload returns `503 video_queue_full` without raising the queue counter. The local Mongo setup verifies the worker role can access worker jobs and queue state but cannot read owner job records or incidents.

The media test generates a short synthetic H.264 MP4 without audio. It does not verify speech extraction/transcription, deepfake model quality, adversarial decoder containment, OS sandboxing, a real worker CLI restart, concurrent admission stress, or independent cleanup while the worker is stopped. The optional speech model and authorized local WAV fixture are unavailable, so the relevant audio cases remain skipped.

## Pending browser and service evidence

Authenticated browser, mobile/tablet, keyboard-only, reduced-motion, dashboard values from a signed-in owner, JSON export, Print / Save as PDF, Unicode/INR glyph layout, and responsive visual checks remain pending. The local configured URL is `http://127.0.0.1:5173`; this run did not start the Phase 10 services, so no live page check is claimed.

No live Resend acceptance/delivery, Gemini request, SMS/WhatsApp delivery, independent identity verification, or real payment was performed. Payments remain simulated. See [Phase 10 implementation report](PHASE_10_IMPLEMENTATION_REPORT.md) for the remaining OS-level worker security and acceptance gates.
