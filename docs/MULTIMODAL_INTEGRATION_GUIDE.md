# Multimodal integration guide

## Scope

This guide describes the current local Phase 10 integration of saved message, audio, video, financial, and central-risk records. Inputs must be synthetic or consented. Payments remain simulated. The video route stays disabled by default until its asynchronous isolated-worker security boundary is complete.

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

The central risk service loads only saved incidents belonging to the authenticated owner. It uses immutable source IDs and existing analysis results. Video speech observations flow through the existing audio/text result contract once; the video incident is not duplicated as a separate audio incident. Missing, unavailable, inconclusive, and not-evaluated states are preserved as coverage information. Missing media is not evidence that a request is safe.

## Video API and data lifecycle

- `GET /api/v1/analysis/video/availability` reports service, FFmpeg/FFprobe, frame, face, speech, and visual-model availability to an authenticated owner.
- `POST /api/v1/analysis/video` requires a writable owner session, same-origin CSRF protections, `Idempotency-Key`, one multipart file, and explicit `consent=true`. Multipart data is streamed with size and time bounds. The server ignores client filenames for storage and uses an opaque temporary name.
- A new job returns `202` with a status URL. `GET /api/v1/analysis/video/jobs/{id}` is owner-scoped; after a worker result reaches `ready`, the owner makes a separate authenticated completion request. Exact completed replay returns `200`; a conflicting key returns `409`. A global MongoDB counter limits waiting jobs to ten. A full queue returns `503 video_queue_full` and removes the new staged file/reservation.
- A successful upload persists a minimized video result in the existing incident/result collections, plus an owner-scoped idempotency reservation. A 90-day TTL bounds reservation retention. Temporary upload and extracted audio files are removed after processing.
- The report/UI expose metadata, sampled frame coverage, detector status, audio status, limitations, and saved findings. Raw media, private filesystem paths, and frame coordinates are not returned.

## Capability interpretation

| Capability | Current meaning |
| --- | --- |
| FFmpeg / FFprobe | Local version 9.1. Used for bounded metadata, frame, and optional audio processing. |
| Face detection | Haar fallback may count faces in sampled frames. It does not recognize a person or prove a video is authentic. |
| Video quality | Coverage context only. Poor quality is not a fraud or deepfake finding. |
| Video audio | `no_audio_track`, extraction failure, or extracted status is separate from speech-analysis availability. A video with no audio does not imply safety. |
| Speech analysis | Reuses the Phase 6 analyzer when that service is explicitly enabled and available. The current Phase 10 environment has no verified local speech model and the analyzer is disabled by default. |
| Visual deepfake model | No validated checkpoint is configured; finding remains `not_evaluated`. A file's presence alone would not qualify it for inference. |
| Synthetic voice model | Unavailable; no synthetic voice score or confidence is produced. |

## Decision and payment boundary

Risk rules and payment restrictions remain server-side and independent of media/model output. Credential disclosure stays restricted even if a contact confirms. Contact responses do not complete simulated payments. A separate recent owner reauthentication and manual review remain required by the Phase 9 policy. No actual payment integration exists.

## Security boundary still required

The decoder now runs in a separate worker process with a MongoDB identity limited to worker jobs and queue state. Its atomic counter caps waiting jobs at ten, and a local lock allows one worker per staging directory. Worker leases and a persisted deadline bound normal tool calls; the local MongoDB role test confirms it cannot read owner incidents or owner-facing video jobs. These controls do not create an OS security boundary: the worker shares the developer's OS identity, no-egress and hard process-tree CPU/memory limits are not enforced, a stuck Python/OpenCV call cannot be forcibly terminated by the job deadline, and orphan cleanup stops when the worker is down. The local lock does not coordinate multiple hosts. Keep video disabled until those controls are independently enforced and tested. The current API no longer processes media synchronously.

## Test evidence

The MongoDB integration suite passed the synthetic H.264 upload, consent, persistence, replay/conflict, history, risk, and owner-isolation assertions. It did not validate real-world model quality, a video speech track, a deepfake detector, independent identity, or any external notification. See [Phase 10 implementation report](PHASE_10_IMPLEMENTATION_REPORT.md) and [end-to-end test report](END_TO_END_TEST_REPORT.md).

