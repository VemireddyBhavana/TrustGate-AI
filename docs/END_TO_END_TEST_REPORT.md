# Phase 10 end-to-end and regression test report

Run date: 2026-12-11 (Asia/Kolkata). Tested on Windows with Python 3.12.13, Node 24.23.0, local FFmpeg/FFprobe 9.1, and the authenticated TLS MongoDB replica set on the dedicated Phase 10 database. Tests used generated synthetic media and test accounts. No live payment rail or provider operation was used.

## Results

| Suite/check | Result |
| --- | --- |
| Backend without MongoDB | 132 passed; 56 MongoDB tests deselected. |
| Dedicated MongoDB suite | 55 passed; 1 optional speech-model case skipped; 132 non-Mongo tests deselected. |
| Latest cancellation regression | 1 passed, 7 deselected. Added after the full MongoDB suite to verify that a foreign account receives 404 when cancelling another owner's queued video job. |
| Frontend Vitest | 68 passed across 13 test files in a standalone Node 24.23.0 run. |
| Ruff lint | Passed for backend application and tests; targeted formatting checks passed for changed Python files. |
| Whole backend Ruff format check | 12 existing untouched files would be reformatted; those files were not changed. |
| ESLint | Passed. |
| Vite production build | Passed after the mobile layout correction; 3,306 modules transformed. |
| npm audit | Zero vulnerabilities reported. |
| pip-audit | No known vulnerabilities reported across core, development, and optional audio requirements. |
| Bandit | 20 Low findings, 0 Medium/High; exit status 1. Reviewed findings are subprocess heuristics and credential-field/digest-key identifier strings. |
| git diff --check | Passed for the tracked diff before final patch generation. |

An earlier frontend attempt overlapped the database suite and saw one dashboard asynchronous wait failure plus a worker timeout. The clean isolated rerun passed all 68 tests. The overlapping run is retained as a failed attempt and is not counted as passing evidence.

## Video workflow coverage

MongoDB/API tests cover consent, upload admission, the 202 queued response, status polling, queue count updates, worker claim and processing, authenticated owner finalization, exact idempotent replay, conflicting idempotency rejection, foreign-owner denial, history/risk/dashboard projection, and the ten-job waiting-queue cap. Saturation returns HTTP 503 without incrementing the queue counter. Concurrent admission was exercised against MongoDB. The local database setup checks that the worker database role can access worker job and queue collections but cannot read owner job records or incidents.

The final focused cancellation test also verified cross-account cancellation denial and successful cancellation by the owner. The full MongoDB suite ran before this last test-only addition; only the changed cancellation case was rerun afterward.

A generated video with a synthetic tone track was processed and its audio was extracted. The test confirmed that transcript availability is explicit rather than fabricated when no supported speech model is configured. A combined synthetic risk case used saved message and audio records, extracted video audio, and simulated financial/beneficiary evidence; the credential restriction remained in place and a saved risk JSON response excluded the raw generated WAV filename. The visual media result remained not_evaluated.

Cleanup coverage verifies expired queued jobs, stale leases, queue reconciliation, generated-file deletion, and preservation of active jobs and unrelated paths. It does not verify that the Kubernetes CronJob runs. A synthetic process parent/child test verifies Windows process-tree termination on timeout. A media probe test rejects a network URL through the file-only protocol allowlist.

## Browser checks

An isolated Chrome session loaded the public homepage and the /login route. At 390 px and 320 px viewport widths, the document width matched the viewport and the homepage hero remained within the viewport. The mobile menu opened, closed on Escape, and its Sign in link navigated to /login.

No authenticated browser session was available. Signed-in dashboard workflows, authenticated media upload, keyboard-only walkthroughs, report download contents, and Print/Save as PDF visual and Unicode checks remain pending. The API was not started during this public layout check.

## Security and model limitations

The local Windows worker runs under the developer's account and is not an OS sandbox. No hard CPU, memory, or disk quotas, local egress enforcement, or multi-host coordination were verified. Kubernetes worker and cleanup manifests have static text checks, but were not built, deployed, or exercised; the database CIDR remains a placeholder, and the policy depends on a network-plugin-enforced NetworkPolicy.

The video-with-audio test verifies extraction only. No authorized speech fixture or validated speech model was available, so transcription was unavailable. No visual deepfake or synthetic-voice model is configured; no model quality or confidence claim is made. Video remains disabled by default. Payments are simulated and no media outcome has payment authority.

No live Resend acceptance or delivery, Gemini request, SMS/WhatsApp delivery, independent contact identity verification, or real payment was tested in this Phase 10 run.

See the Phase 10 implementation report for the security gates and the Phase 11 deployment plan for the unexecuted deployment options.