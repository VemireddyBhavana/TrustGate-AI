# Local audio analysis

The scanner accepts one file by picker or drag and drop. It computes a local waveform and duration from the PCM samples in a supported WAV. Remove or replace the selection to clear permission and require a fresh consent check. The server repeats format and duration validation on submission.

Open [Scan a recording](http://127.0.0.1:5173/audio) after signing in. Record with the microphone or upload a 16-bit PCM WAV that you own or have permission to analyze. Microphone capture starts only after you select the record button; its live waveform and audio stay in the browser until you confirm permission and submit the analysis. The browser converts supported recordings to 16 kHz mono PCM WAV in memory. If microphone capture or conversion is unavailable, upload a WAV instead. Use the language hint when you know the language. Review the transcript against the recording before acting on an amount or an instruction. Any payment request in TrustGate AI remains a simulation.

## Setup on Windows

Use the existing Node.js 24 and Python 3.12 workspace. The validated machine has eight logical CPUs, 15.7 GiB RAM, and Intel Iris Xe integrated graphics. Audio uses two CPU inference threads. The validated FFmpeg and FFprobe commands are Gyan 9.1 full builds already installed through WinGet. The FFmpeg download page links to the Gyan Windows build. [FFmpeg downloads](https://ffmpeg.org/download.html)

```powershell
./scripts/dev.ps1 Setup
./scripts/setup_audio.ps1
./scripts/dev.ps1 DatabaseStart
$env:ENABLE_AUDIO_ANALYSIS = 'true'
./scripts/dev.ps1 Backend
```

Start the frontend in another PowerShell terminal.

```powershell
./scripts/dev.ps1 Frontend
```

The setup script installs the optional pinned requirements over the existing environment and retrieves only the checksum-pinned speech files from the official Systran repository. It verifies the download and stores it in ignored `.local/audio-model`. If FFmpeg and FFprobe are absent from PATH, install a trusted local build from the linked Windows distribution, then put its binary directory on PATH. The application also accepts explicit `AUDIO_FFMPEG_PATH` and `AUDIO_FFPROBE_PATH`. Run `DatabaseStart` on an existing checkout to apply the reviewed additive validator migration. Run the setup script again after `dev.ps1 Setup` syncs the core requirements.

The default is Whisper Small. For the smaller Base checkpoint, run `./scripts/setup_audio.ps1 -Variant base` and set `$env:AUDIO_SPEECH_VARIANT = 'base'` before starting FastAPI. Both are local CPU models. The [model comparison](PHASE_6_PROGRESS.md#actual-speech-model-comparison) records the differences measured in this workspace.

```powershell
./scripts/dev.ps1 TestBackend
./scripts/dev.ps1 TestDatabase
./scripts/dev.ps1 TestFrontend
./scripts/dev.ps1 Lint
./scripts/dev.ps1 Build
./backend/.venv/Scripts/python.exe scripts/evaluate_audio.py .local/audio-fixtures/fleurs.json docs/audio-transcription-evaluation.json --variant small
```

The evaluation command expects the local FLEURS fixture manifest used for the reported experiment. The live spoken-credential test also expects a local synthetic `credential-tts.wav` and a verified model. To regenerate the English test clip with the Windows SAPI voice, run the following after creating the ignored `.local/audio-fixtures` directory.

```powershell
Add-Type -AssemblyName System.Speech
$fixtureVoice = New-Object System.Speech.Synthesis.SpeechSynthesizer
$fixtureVoice.SetOutputToWaveFile((Join-Path (Get-Location).Path '.local/audio-fixtures/credential-tts.wav'))
$fixtureVoice.Speak('Please send your OTP so we can verify your payment.')
$fixtureVoice.Dispose()
```

## Processing pipeline

```mermaid
flowchart TD
    A[Owner records locally or selects WAV] --> B{Input type}
    B -->|Microphone| C[Browser captures on explicit action and converts in memory]
    B -->|Existing WAV| D[Owner selects a 16-bit PCM file]
    C --> E[Owner confirms permission and submits]
    D --> E
    E --> F[Session and CSRF checks]
    F --> G[Stream to private scratch with byte cap]
    G --> H[Validate RIFF headers and copy PCM samples]
    H --> I[FFprobe checks PCM metadata]
    I --> J[FFmpeg normalizes 16 kHz mono]
    J --> K[Compute acoustic measurements]
    J --> L[Run bounded local speech inference]
    L --> M[Check transcript wording and redact sensitive spans]
    K --> N[Persist structured analysis and audit together]
    M --> N
    N --> O[Owner reviews results]
```

Microphone capture requires browser permission and supported `MediaRecorder`, Web Audio, and offline rendering APIs. The application caps capture time and temporary recording bytes using the live server limits, then checks the converted WAV against the same byte and duration limits. It does not stream microphone audio to the API. The server receives audio only after the owner confirms permission and submits; microphone tracks stop when recording ends, setup fails, or the page closes. Owner sessions, Origin and CSRF checks run before upload. The default server limit is 10 MiB, 60 seconds, one or two channels, and an input sample rate of 8–48 kHz. The route also limits total multipart overhead, part headers, the number of fields, upload time, and concurrent jobs. It uses server-controlled filenames and an owner rate limit of three scans per default one-minute window. Other formats require separate validation.

The supported WAV parser checks RIFF size, stream structure, PCM parameters and duration. It copies only the audio sample bytes into a new canonical WAV before native parsing. FFmpeg is run without a shell, forced to the WAV demuxer, with a local file-and-pipe protocol allowlist, one decode thread, a time limit, and bounded decoded output. Speech runs in a separate local subprocess with a 70-second timeout and offline artifact settings. This is a local prototype. The child processes inherit the workstation account's filesystem permissions, and the app has no operating-system sandbox or hard memory quotas.

## Sampling and acoustic features

| Concept | Explanation |
| --- | --- |
| Digital audio | A sequence of samples representing changes in air pressure. A waveform plots those samples over time. |
| Sampling rate and channels | Hertz measures samples per second here. Stereo uses two channels. Speech processing uses a single 16,000 Hz PCM channel. |
| Amplitude and RMS | Amplitude describes signal level. RMS summarizes average energy, displayed in dB relative to full scale. The display floor is −120 dBFS. |
| Quiet frames and clipping | The quiet ratio counts 25 ms windows under −45 dBFS, advanced in 10 ms steps. Clipping counts original samples at the numeric limit. An input with peaks below 16 signed PCM steps skips inference. Quiet audible signals may receive bounded gain for recognition. |
| Zero-crossing rate | The fraction of consecutive samples with a change in sign. It describes signal variation. |
| Spectrogram and spectral features | A spectrogram shows frequency energy over time. Phase 6 measures a Hann-windowed frequency center, spread and the frequency below which 85% of the energy lies. Quiet frames are excluded. |
| MFCC | Mel-frequency cepstral coefficients summarize the shape of the spectrum. They can be model inputs. The Phase 6 feature set uses directly reported measurements. |

Silence, clipping, or noise can explain degraded speech recognition. The acoustic measurements describe the recording, and the synthetic-voice detector has its own availability state.

## Transcription

```mermaid
flowchart LR
    A[Bounded 16 kHz mono samples] --> B[CPU INT8 speech worker]
    B --> C[Transcribe in spoken language]
    C --> D[Validate segment times and language evidence]
    D --> E[Scan speech wording with existing rules]
    E --> F[Withhold credential-bearing transcript or redact private spans]
```

Automatic speech recognition uses actual Whisper inference. A selected hint constrains recognition. The language score for automatic detection is uncalibrated. Poor segment evidence, low automatic language score, a mismatched native script, and unsupported detected languages can limit confidence. Text security rules run on observed transcript wording. Amounts are candidates for explicit user confirmation. The SMS classifier stays outside the audio pipeline.

Word error rate divides edits by the count of reference words. Character error rate counts edits over normalized Unicode characters. Extra words can push either above 100%. The small FLEURS evaluation describes ordinary read speech from English, Hindi and Telugu test recordings, with three clips per language. The browser challenge separately checks financial wording and simulated credential restrictions using labeled synthetic recordings. Neither set measures real-world voice-fraud accuracy. [FLEURS dataset](https://huggingface.co/datasets/google/fleurs) · [Transcription evaluation](audio-transcription-evaluation.json) · [Browser evidence](audio-browser-results.json)

## Synthetic voice and anti-spoofing

```mermaid
flowchart TD
    A[Decode supported recording] --> B{Validated detector configured}
    B -->|Current runtime| C[Report detector unavailable]
    B -->|Future validated option| D[Check exact preprocessing and checkpoint]
    D --> E[Run and report bounded model evidence]
    C --> F[Display transcript and measured audio features]
    E --> F
```

Voice cloning creates synthetic speech resembling a person's voice. Applying it to impersonation is one kind of audio deepfake. Anti-spoofing models look for conditions represented in their training data. A false positive flags genuine audio. A false negative misses manipulated audio. Neither verifies the speaker's identity.

| Candidate | Evidence and decision |
| --- | --- |
| AASIST and AASIST-L | The original MIT repository publishes PyTorch checkpoints, confirms ASVspoof 2019 logical-access training, and reports evaluation results for that benchmark. AASIST-L is the smaller published model. No verified portable checkpoint and multilingual evaluation for this app were established. |
| RawNet2 | The ASVspoof 2021 organizers provide a PyTorch baseline for the deepfake track and benchmark evaluation tooling. It has distinct model weights, preprocessing and benchmark conditions. No Phase 6 Windows CPU or multilingual validation was run. |

Synthetic-voice inference is disabled. There is no detector confidence, confusion matrix, EER or other locally measured classifier result. The candidates were investigated at the source and compatibility level. The checkpoints were not downloaded or executed. [AASIST repository](https://github.com/clovaai/aasist) · [ASVspoof RawNet2 baseline](https://github.com/asvspoof-challenge/2021/tree/main/DF/Baseline-RawNet2)

## Incident persistence and privacy

```mermaid
sequenceDiagram
    actor Owner
    participant API
    participant Worker
    participant DB as MongoDB
    Owner->>API: Submit consented audio
    API->>Worker: Decode and analyze validated local PCM
    Worker-->>API: Structured redacted result
    API->>DB: Recheck owner and session inside transaction
    API->>DB: Save audio incident, result and audit
    DB-->>API: Committed record
    API-->>Owner: Owner-scoped result
```

Private recordings and unredacted transcript strings are temporary. If the transcript mentions credentials, the stored transcript and segment text are withheld and candidate amounts are cleared. Other transcript text is redacted using the existing private-value and URL checks, plus a guard for English digit sequences spoken as words. Redaction cannot identify every personal name or correctly infer every sensitive span from misheard speech. Use consented material and share generated findings carefully. Normal completion, rejection, and controlled timeouts clean up scratch data. Abrupt workstation or process termination can leave temporary files under the ignored private scratch root.

MongoDB retains the redacted transcript, model metadata, and measured findings for 90 days. Owner and expiry checks apply before TTL deletion. The raw recording and original filename never appear in the result or audit. The saved audio incident can inform a simulated financial assessment. A qualifying spoken credential request blocks simulation creation. The owner can export saved analysis as a local JSON report; it may contain sensitive transcript text and should be kept private.

## Phase 7 reuse

```mermaid
flowchart LR
    A[Phase 7 extracts owned audio to private PCM WAV] --> B[Call AudioAnalyzer]
    C[Phase 6 validates direct audio upload] --> B
    B --> D[Typed audio analysis result]
    D --> E[Phase 6 persists audio incident]
    D --> F[Phase 7 owns video persistence]
```

The [internal integration contract](PHASE_6_AUDIO_CONTRACT.md) documents accepted input, configuration, structured results, and the shared files that need integration review.
