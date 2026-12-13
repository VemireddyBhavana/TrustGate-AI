# Multimodal integration guide

## Scope

This guide describes the Phase 10 integration of saved message, audio, video, financial, and central-risk records. Inputs must be synthetic or consented. Payments remain simulated. The video route stays disabled by default until the deployment worker boundary is verified.

## Evidence flow

```mermaid
flowchart LR
  M[Saved message incident] --> R[Owner-scoped risk assessment]
  A[Saved audio incident] --> R
  V[Consented saved video incident] --> R
  F[Saved financial context] --> R
  B[Owner beneficiary history] --> R
  R --> P[Server-side restriction and simulation policy]
  P --> H[Dashboard, history, and minimized reports]
```

The central risk service loads saved incidents belonging to the authenticated owner and binds them by immutable IDs. Video speech findings travel through the existing audio/text contract once; the video incident is not duplicated as a separate audio incident. Missing, unavailable, inconclusive, and not-evaluated states remain explicit. Missing media is not evidence that a request is safe. Credential restrictions and payment policy remain server-side, independent of media and AI outputs.

## Video API and data lifecycle

- `GET /api/v1/analysis/video/availability` reports service, FFmpeg/FFprobe, frame, face, speech, and visual-model availability to an authenticated owner.
- `POST /api/v1/analysis/video` requires a writable owner, CSRF validation, `Idempotency-Key`, one streamed multipart file, and explicit `consent=true`. Limits are 25 MiB, 60 seconds, 1920×1080, and 32 sampled frames.
- Admission returns `202` with a status URL. The authenticated owner polls `GET /api/v1/analysis/video/jobs/{id}`. A queued job can be cancelled with `POST /api/v1/analysis/video/jobs/{id}/cancel`; running jobs are not cancellable through this route. After `ready`, a separate owner-authenticated completion request persists the incident. Exact replay returns `200`, conflicting reuse returns `409`, and queue saturation returns `503`.
- The MongoDB counter caps waiting work at ten. Owner-facing records are separate from worker-only job fields. Queue changes are transactional. Leases and the stored job deadline detect stale processing. The local lock protects a shared staging directory on one host only; it is not distributed locking.
- Media is staged with generated names and deleted after terminal processing. The independent cleanup service expires queued jobs and stale worker leases, reconciles the counter, and removes generated terminal/orphan media and sufficiently old recognized upload/audio scratch directories. It avoids active jobs, symlinks, unrelated names, and paths outside configured roots.
- Reports and normal views expose saved metadata, sampled-frame coverage, detector state, audio/transcription availability, findings, and limitations. They do not expose raw media, private filesystem paths, or frame coordinates.

## Capability interpretation

| Capability | Current meaning |
| --- | --- |
| FFmpeg / FFprobe | Local version 9.1. Fixed argument arrays, `shell=False`, and a `file`-only protocol allowlist prevent arbitrary remote media protocols in decoder inputs. |
| Face detection | Haar fallback may count faces in sampled frames. It does not identify a person or prove authenticity. |
| Video quality | Coverage context only. Poor quality is not a fraud or deepfake finding. |
| Video audio | No track, extraction failure, or extracted audio is reported separately from speech-model availability. |
| Speech analysis | The adapter reuses the Phase 6 audio analyzer when explicitly enabled and available. This Phase 10 environment has no verified speech model for video speech; speech output remains unavailable. |
| Visual deepfake model | No validated checkpoint is configured; output remains `not_evaluated`. No inference or arbitrary score is claimed. |
| Synthetic voice model | Unavailable; no synthetic-voice score or confidence is produced. |

## Worker controls and deployment gate

Each media job runs in a cancellable child process. FFmpeg subprocesses run with a process group; timeouts terminate the Windows process tree or POSIX group. A controlled synthetic parent/child timeout test passes. The worker MongoDB role is limited to worker jobs and queue state. These controls do not create a local OS sandbox or hard local CPU/memory/disk quotas.

`deploy/video-worker/` contains a Kubernetes template for a non-root worker, read-only root filesystem, dropped capabilities, seccomp, CPU/memory/ephemeral-storage limits, private shared staging volume, DNS/Mongo-only egress, and a separate cleanup CronJob. The image digest, private database address, RWX storage class, API PVC mount, and CNI behavior need environment-specific configuration. No container runtime or Kubernetes cluster was available to build/apply the template. Kubernetes NetworkPolicy is effective only with an enforcing network plugin. Do not enable video until these controls and cleanup are verified in the selected environment.

## Decision and payment boundary

Risk rules and financial restrictions remain server-side and independent of media/model output. Credential disclosure stays restricted even if a contact confirms. Contact responses do not complete simulated payments. A separate recent owner reauthentication and manual review remain required by the Phase 9 policy. No actual payment integration exists.

## Test evidence

The video MongoDB/API tests use locally generated H.264 fixtures. The finalization suite covers queue concurrency and cap, queued cancellation, stale queue/lease expiration, active/unrelated path preservation, consent, owner isolation, processing, replay/conflict, and saved risk/dashboard results. It does not establish model quality, adversarial decoder resilience, production CNI/PVC enforcement, video speech transcription, or OS isolation on the Windows developer host. See [Phase 10 implementation report](PHASE_10_IMPLEMENTATION_REPORT.md) and [end-to-end test report](END_TO_END_TEST_REPORT.md).
