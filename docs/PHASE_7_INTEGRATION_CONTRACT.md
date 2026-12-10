# Phase 7 integration contract

This handoff applies after owner approval. Phases 1–6 keep video ingestion disabled. The audio extraction interface and its limits are documented separately. [Phase 6 audio contract](PHASE_6_AUDIO_CONTRACT.md) · [Media security requirements](SECURITY_REQUIREMENTS.md#optional-media-controls)

| Area | Integration requirement |
| --- | --- |
| Authentication | Reuse the API's owner and writable-owner dependencies with active session checks, exact Origin and CSRF on writes. Derive owner identity on the server. Preserve bounded request sizes and throttle before decoding. |
| Frontend | Add a lazy page inside the existing workspace shell after availability can be verified. Reuse loading, error, consent and result patterns. Media playback uses a scoped browser object URL. |
| Media containment | Keep video bytes outside the web root. Use an isolated worker with restricted filesystem and network access, server-owned filenames, hard job resource limits, timeouts and cleanup. Verify SR-17 and T-13 before exposing intake. |
| Audio reuse | Normalize an authorized extracted track to the validated PCM WAV contract. Share the transcription and wording result without creating a second audio incident. Represent absent audio independently from visual findings. |
| Storage | Add a distinct incident kind and versioned typed result through reviewed additive MongoDB validators. Store an owner-scoped incident, result and sanitized event atomically, with retention. Preserve the message and audio response shapes and pagination. |
| Dashboard | Include video only after owner-scoped joins on video results exist. Use separate categories and counts for actual evidence. Start with genuine zero values on fresh accounts. Keep existing message and audio counts comparable. |
| Reports | Extend the authorized detail endpoint and printable report with a typed section for the new evidence. Use saved findings and limits and omit raw media. JSON must only use the owned result. |
| Assistant | The current interface sends minimized, bounded findings and a predefined topic with request consent. Keep video, audio, raw transcripts, user questions and account details local. Add a dedicated transformation for any future video findings. |
| Availability | Report decoder, audio track, vision and synthetic-media states independently. Missing or inconclusive optional evidence must preserve access to the existing text and simulation paths. |

Current Phase 1–6 API additions include the audio availability `decoder.status` field and assistant `language` request option. `consent:false` selects English local guidance. The application has printable message, audio and financial report routes at `/reports/:kind/:id`. These changes require no MongoDB validator migration. Keep video routes and flags isolated until the Phase 7 review.

## Branch and ownership boundary

Keep the other developer's Phase 7 work on its existing branch. Do not overwrite, reset, or replace that branch with this Phase 1–6 work. Integrate only after the owner approves and the branch owner reviews the additive changes and any shared-file conflicts. Preserve the current video-disabled defaults until the Phase 7 isolation, hostile-input, resource, timeout and cleanup gates pass. Do not start Phases 8 or 9 as part of this handoff.
