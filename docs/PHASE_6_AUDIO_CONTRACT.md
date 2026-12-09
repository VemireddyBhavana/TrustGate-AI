# Phase 6 audio contract for media integration

Phase 7 can reuse the audio analyzer directly after extracting an authorized audio track. The service performs analysis only. The caller owns authentication, consent, job state, and persistence. Analyzing a video track through this interface creates no audio incident.

```python
analyzer.analyze_audio_file(validated_local_audio_path, AnalysisOptions(language_hint="auto"))
```

Invoke this synchronous method in a bounded worker. Supply a regular local PCM WAV file under the analyzer's configured private scratch directory. For video, write the extracted track to a private per-request directory as signed 16-bit PCM, one or two channels, at 8–48 kHz. Reject remote references and symlinks. The service repeats container validation before passing a stripped PCM file to FFmpeg.

## HTTP integration

| Endpoint | Phase 6 behavior |
| --- | --- |
| `GET /api/v1/analysis/audio/availability` | Owner session. Returns decoder availability, accepted format, limits, speech availability and independent detector availability. |
| `POST /api/v1/analysis/audio` | Owner session, allowed Origin and CSRF. Multipart `file`, `consent=true`, and optional `languageHint`. Returns `201` after one incident, result and audit commit. |
| `GET /api/v1/incidents?kind=audio` | Owner audio history with the existing signed pagination. Omit `kind` to include text, or select `kind=message` for text only. |
| `GET /api/v1/incidents/{id}` and `/{id}/analysis` | Owner detail and latest result. Audio adds `latestAnalysis.textAnalysis` alongside separate acoustic, speech and detector data. |

The upload request returns `413` for an oversized body, `415` for unsupported input, `422` for invalid consent, structure or duration, `429` on the owner limit, and `503` for unavailable required components or busy processing. An unavailable optional model can still produce a completed acoustic result. The finance API accepts an owned audio incident through its existing `sourceIncidentId` field and preserves credential restrictions.

## Internal data

| Input or return value | Contract |
| --- | --- |
| Input limits | Default file size cap 10 MiB and duration cap 60 seconds. RIFF WAV with one signed 16-bit audio stream. Extraction may choose mono 16 kHz. |
| Options | `language_hint` accepts `auto`, `en`, `hi`, or `te`. A hint is an owner selection and does not prove the spoken language. |
| Result | `AudioAnalysisResult` holds audio metadata, transcription and segment timestamps, measured acoustic features, quality findings, synthetic-voice status, and transcript-derived `TextResult` when speech evidence is available. |
| Privacy | Pass only a file the owner is authorized to analyze. Raw audio and unredacted transcription stay in private scratch or process memory. Store only the response's redacted transcript and typed evidence. Callers clean up the supplied input. |
| Model states | Transcription can be available, unavailable, inconclusive, or not evaluated. Synthetic-voice analysis reports unavailable in the current version. Both expose reasons independently of text and acoustic findings. |
| Errors | `AudioFailure` exposes a bounded code and HTTP mapping. Typical codes include `audio_unsupported`, `audio_invalid`, `audio_duration`, `audio_decode_timeout`, and `audio_unavailable`. Do not forward paths or stderr. |

The JSON excerpt below illustrates the shape. Values are examples for implementers.

```json
{
  "metadata": {"codec":"pcm_s16le","sampleRate":16000,"channels":1,"durationSeconds":5.5,"normalizedSampleRate":16000},
  "transcription":{"status":"available","language":"hi","languageSource":"hint","segments":[]},
  "syntheticVoice":{"status":"unavailable","reason":"No validated synthetic-voice checkpoint is configured."}
}
```

Integration touches the main application router, ingress body handling, message incident validator, incident history, and financial source lookup. Phase 7 should merge each media kind into the shared incident schema using a separate validation branch. Use the same root and executable settings from the Phase 6 setup instructions. Keep video persistence and policy under the video route.
