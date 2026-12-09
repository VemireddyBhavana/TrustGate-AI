# Phase 6 implementation and evidence

## Git checkpoint and integration

The working branch `feature/phase-6-audio` starts at published Phase 5 commit `2f12eac1a376f2d0da82f9fdedd89ab51fd2b74e`. Local and GitHub `main` matched before the branch was created. The working tree was clean. The preflight ran all 139 existing tests, including actual MongoDB readiness, accounts, the trained SMS classifier, and persisted financial restrictions.

The audio branch contains no video or trusted-contact implementation. The [Phase 7 audio contract](PHASE_6_AUDIO_CONTRACT.md) specifies a local function call and separate persistence ownership. Review the shared router, `incidents` validator, incident history, financial source adapter, startup/configuration, and frontend navigation during integration. Merge validator kinds additively and run workspace migrations before audio writes. Follow the [audio guide](AUDIO_ANALYSIS_GUIDE.md) for startup and privacy.

## Actual speech model comparison

The selected runtime uses Faster Whisper 1.2.1 with CTranslate2 4.9.2, CPU INT8, and two worker threads. The checksum-pinned Small model is the default and occupies 486,212,372 bytes across its four files. Base remains an explicit configuration option at 147,882,941 bytes. Both checkpoints are MIT-licensed conversions in their primary repositories. Their exact revisions and SHA-256 file digests are maintained in the [speech adapter](../backend/app/analysis/audio/speech.py). [Whisper Small model](https://huggingface.co/Systran/faster-whisper-small) · [Whisper Base model](https://huggingface.co/Systran/faster-whisper-base)

The same nine Google FLEURS test recordings were transcribed twice, three per language. This small convenience subset lacks demonstrated training or speaker disjointness. Error rates use the original text references and normalized Unicode code points. The source recordings are licensed CC BY 4.0. Audio files and model artifacts remain in ignored local storage. [Dataset](https://huggingface.co/datasets/google/fleurs) · [Small model per-clip results](audio-transcription-evaluation.json)

| Language | Base word error rate | Small word error rate | Small character error rate | Small automatic language matches | Small available transcripts |
| --- | ---: | ---: | ---: | ---: | ---: |
| English | 50.68% | 9.59% | 3.10% | 3/3 | 3/3 |
| Hindi | 100.00% | 66.13% | 37.85% | 3/3 | 3/3 |
| Telugu | 146.81% | 100.00% | 85.21% | 3/3 | 0/3 |

Small reduced errors on this sample. Its Telugu outputs remained inconclusive despite correct language identification. Hindi outputs included material wording errors. The API can still return available acoustic features and bounded transcript-derived findings when evidence is limited. Treat these as prompts to verify the original recording.

Measured median end-to-end Small pipeline time was 13.61 seconds for English, 11.57 seconds for Hindi, and 9.65 seconds for Telugu. Median real-time factors were 1.33, 1.77, and 1.38 respectively. Real-time factor is processing time divided by recording duration. Windows sampling during UI inference observed a speech-worker peak working set of 689 MiB. This measures worker resident memory on this workstation alongside other local services.

## Synthetic voice experiment

Experimental classification remains unavailable. Reviewed the primary AASIST/AASIST-L and ASVspoof RawNet2 resources. AASIST-L is a smaller research option, and published anti-spoofing benchmarks use their own datasets. A suitable Windows CPU checkpoint, safe serialization, and target-language evaluation were not established. No detector was executed and no synthetic-voice scores or metrics are reported. [Candidate review](AUDIO_ANALYSIS_GUIDE.md#synthetic-voice-and-anti-spoofing)

## Browser and database evidence

Chrome used an isolated Vite preview and FastAPI process on ports 5176 and 8006. The existing development services stayed running. A disposable owner started with genuinely empty history. Thirteen actual audio incidents were written and checked directly in authenticated MongoDB, including one scan in the deliberately missing-model configuration. The persisted records and audits survived restart. A second owner saw empty history and received HTTP 404 for the first owner's incident. The test redirected only the private test server to an unreachable local database endpoint to verify HTTP 503 for readiness and private incident detail. After restoration it checked existing records again, confirmed temporary-file cleanup, then removed only fixtures owned by the synthetic accounts. [Chrome evidence](audio-browser-results.json)

The English emergency recording produced urgency, claimed relationship, secrecy and payment findings, including an actual candidate amount of 5,000,000 paise. The fictitious bank officer recording produced threat, impersonation and verification-avoidance findings. The credential request triggered transcript withholding and HTTP 422 on simulated request creation. The ordinary invoice produced a candidate of 50,000 paise. No supported wording cue was detected in the intended Hindi or Telugu financial samples. The mixed sample produced urgency and payment intent and missed the Hindi secrecy cue. Corrupt WAV and unsupported MP3 fixtures received 422 and 415 respectively. Silence produced a quiet-frame ratio of 1.0 and a not-evaluated speech state. A missing speech checkpoint still produced measured acoustic output.

The functional challenge combined actual Microsoft SAPI and eSpeak-generated synthetic speech, two licensed FLEURS samples, noise and silence. It measured behavior on those inputs. The main runtime analyzes actual uploads and creates incident records only from completed local processing.

## Final regression and security results

| Check | Actual result |
| --- | --- |
| Backend unit and application | 92 passed. The six new cases cover input boundaries, timeouts, exact measured features, credential redaction and scratch cleanup. |
| Authenticated TLS MongoDB | 28 passed. The three audio cases cover denied uploads, busy processing, simultaneous record and audit rollback, owner isolation, and an actual spoken credential restriction. |
| React | 32 passed. The four new cases cover protected navigation, consent, multipart CSRF, actual-response rendering and failure states. |
| Lint and build | Ruff, ESLint, and the production Vite build passed. All 26 Mermaid diagrams parsed, including five new audio diagrams. |
| Dependency audits | No known vulnerabilities in the npm lockfile or in the combined core, development and optional audio Python pins checked through OSV. The initial audit flagged the earlier multipart pin, which was updated to `0.0.31`. OSV provided the final combined check after the PyPI advisory requests timed out. |
| Secret and artifact checks | Git-eligible text was scanned for common key and credential patterns. No match outside recognized configuration interpolation and loopback test fixtures. The local model, scratch and audio fixture paths are ignored. |

There were 152 passing tests, zero failures, and zero skips in the final Phase 6 runs. The primary evidence for false or missed wording cues is the browser report and the separate FLEURS evaluation.

### Acceptance

- [x] Phase 1–5 regressions and published checkpoint verified.
- [x] Authenticated bounded upload, verified FFmpeg decoding and measured preprocessing.
- [x] Actual local transcription and explicit English, Hindi and Telugu evaluation.
- [x] Measured acoustic output, redacted speech evidence, persisted financial cues and simulator restriction.
- [x] Real MongoDB transactions, owner isolation, temporary file cleanup and actual browser verification.
- [x] Tests, lint, production build, security checks and documented Phase 7 contract.
- [ ] Experimental synthetic-voice classification remains unavailable independently of the mandatory MVP.

## File inventory

| Area | Created | Modified |
| --- | --- | --- |
| Backend | `backend/app/analysis/audio/{__init__,media,speech,speech_worker}.py`, `backend/app/api/routes/audio.py`, `backend/app/schemas/audio.py`, `backend/app/security/audio_upload.py`, `backend/app/services/audio_analysis.py`. | `backend/.env.example`, `backend/app/analysis/{financial,scanner}.py`, `backend/app/api/routes/messages.py`, `backend/app/core/config.py`, `backend/app/db/messages.py`, `backend/app/main.py`, `backend/app/security/body_limit.py`, `backend/app/services/{financial,messages}.py`. |
| Tests and browser | `backend/tests/{test_audio_analysis,test_audio_api}.py`, `frontend/src/AudioScanner.test.jsx`, `frontend/src/pages/AudioScanner.jsx`. | `frontend/src/{App.jsx,styles.css}`, `frontend/src/pages/{FinancialPages,MessagePages}.jsx`, `frontend/src/services/auth.js`. |
| Setup and evaluation | `backend/requirements-audio.txt`, `scripts/setup_audio.ps1`, `scripts/evaluate_audio.py`. | `scripts/local_mongo.py`. |
| Documentation | `docs/AUDIO_ANALYSIS_GUIDE.md`, `docs/PHASE_6_AUDIO_CONTRACT.md`, `docs/PHASE_6_PROGRESS.md`, `docs/audio-transcription-evaluation.json`, `docs/audio-browser-results.json`. | `docs/PROGRESS.md`. Shared specification updates are listed in the integration contract for the eventual merge. |

The proposed commit message is `feat: add local audio transcription and scam analysis`.
