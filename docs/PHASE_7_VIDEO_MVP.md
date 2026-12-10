# Phase 7 video MVP

The video scanner is an optional, synchronous evidence-processing path. It is not an identity check or a reliable
authenticity verdict. Keep it disabled unless the local media-security gates in the
[Phase 7 integration contract](PHASE_7_INTEGRATION_CONTRACT.md) have been reviewed.

## Availability and limits

The authenticated `GET /api/v1/analysis/video/availability` endpoint reports whether the pipeline is enabled and
whether optional model artifacts are present. The default configuration keeps `enable_video_analysis` false.

When enabled, `POST /api/v1/analysis/video` accepts one multipart `file`. Current defaults are:

- MP4, MOV, WebM, AVI, or MKV;
- 25 MiB maximum upload;
- 60 seconds maximum duration;
- 1920 x 1080 maximum decoded dimensions; and
- at most 32 uniformly sampled frames.

The server checks the filename extension and declared media type, then uses FFprobe to inspect the actual container,
streams, codecs, duration, and dimensions. FFmpeg and OpenCV process a server-named temporary file outside public
directories. The request is throttled and video processing is limited to one concurrent job per application process.
The deployment still needs the additional worker isolation, resource controls, and security testing specified in
the integration contract; a subprocess timeout alone is not a complete sandbox.

## What results mean

The result contains measured video metadata, sampled-frame timestamps and decode counts, OpenCV face detections,
basic brightness and blur measurements, and audio-track extraction details. Face detection does not identify a
person. Sparse or poor-quality evidence is reported as limited; it is not itself proof of manipulation.

The YuNet detector is used only when a configured compatible model is available. Otherwise, the installed OpenCV
frontal-face Haar cascade is used as a fallback. Both report face locations only.

There is no validated visual deepfake checkpoint in the current setup. Its result must remain `unavailable` or
`not_evaluated`; no score or authenticity label is produced. Extracted audio is normalized to temporary mono 16 kHz
WAV and deleted after the synchronous request. The current adapter reports that Phase 6 analysis is awaiting
integration; it does not yet invoke the Phase 6 transcription or voice-analysis service.

Saved incident and analysis records use the existing owner-scoped collections and retention behavior. Raw video,
frames, face crops, and extracted audio are not saved as incident artifacts. Video findings do not create or authorize
financial transactions.

## Verification and remaining gates

The implementation was exercised with a labeled synthetic H.264/AAC MP4: FFprobe measured its metadata, FFmpeg
decoded 32 sampled frames and extracted the audio track, and OpenCV ran the available face detector. This smoke test
does not validate face-detection accuracy or deepfake classification.

The automated checks recorded for the Phase 7 branch were 106 backend unit tests and 49 frontend tests passing, with
Ruff and the frontend production build passing. Live MongoDB persistence tests and browser verification remain
unverified. Do not mark the Phase 7 security gates complete or enable video processing for untrusted public uploads
until those checks and the isolation requirements pass.
