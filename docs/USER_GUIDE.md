# TrustGate AI user guide

TrustGate AI is a local learning prototype. Use fictional examples or content you have permission to analyze. All payments stay in the simulator. Verify unexpected requests independently through a contact method you already trust.

## Start on Windows

From `D:\TrustGate AI`, install dependencies on a fresh checkout and start the workspace MongoDB replica set.

```powershell
powershell -NoProfile -ExecutionPolicy RemoteSigned -File .\scripts\dev.ps1 Setup
powershell -NoProfile -ExecutionPolicy RemoteSigned -File .\scripts\dev.ps1 DatabaseStart
```

Start FastAPI and Vite in separate PowerShell windows from the same directory. For optional audio setup, run `./scripts/setup_audio.ps1` first and set `$env:ENABLE_AUDIO_ANALYSIS = 'true'` in the backend window.

```powershell
powershell -NoProfile -ExecutionPolicy RemoteSigned -File .\scripts\dev.ps1 Backend
powershell -NoProfile -ExecutionPolicy RemoteSigned -File .\scripts\dev.ps1 Frontend
```

Open the site and check the API and database independently. [Website](http://127.0.0.1:5173/) · [API health](http://127.0.0.1:8000/api/v1/health) · [MongoDB readiness](http://127.0.0.1:8000/api/v1/ready)

## Try a suspicious request

1. Create an account and sign in. New accounts have empty history and zero counts. When live email is configured, confirm email ownership in the same local browser before signing in. [Register](http://127.0.0.1:5173/register) · [Sign in](http://127.0.0.1:5173/login) · [Dashboard](http://127.0.0.1:5173/dashboard) · [Provider setup](EMAIL_AI_SETUP.md)
2. Choose the fictional family emergency sample in Message Scanner. Review the trained English SMS result separately from the rule findings. Links are inspected offline. A ham label describes the benchmark class and carries no payment authority. [Message Scanner](http://127.0.0.1:5173/scan)
3. If enabled, select or drop a supported WAV or explicitly start microphone recording. Stop the recording to preview the waveform and listen locally. Confirm permission before pressing **Analyze audio**. Compare the returned transcript with the recording, especially where money or credentials are mentioned. [Audio Scanner](http://127.0.0.1:5173/audio) · [Audio setup and limits](AUDIO_ANALYSIS_GUIDE.md)
4. Open **Explain these findings** to carry the saved analysis into the assistant, or ask a general question. Leave Gemini consent unchecked for local rule-based guidance. [AI Security Assistant](http://127.0.0.1:5173/ai-assistant)
5. Create a fictional beneficiary and assess a simulated INR request. Confirm the amount and destination independently when linking a saved scan. The server blocks simulation creation for credential-disclosure findings. Eligible requests can enter review and can be cancelled with recent password confirmation. [Beneficiaries](http://127.0.0.1:5173/beneficiaries) · [Financial assessment](http://127.0.0.1:5173/financial) · [Simulated payments](http://127.0.0.1:5173/simulations)
6. Open saved incidents, filter by message or audio, and search stored evidence previews. Each row shows its reference. Download the structured JSON or open the printable report and choose **Print or save as PDF**. Printable reports omit the raw evidence excerpts and transcripts. Keep structured downloads private. [Incident history](http://127.0.0.1:5173/incidents) · [Security reports](http://127.0.0.1:5173/reports)

## Account and system

| Feature | Local page |
| --- | --- |
| Account details, verification status and security email preference | [Profile](http://127.0.0.1:5173/profile) |
| Recent password confirmation, password change and active sessions | [Security settings](http://127.0.0.1:5173/security) |
| Request a new verification email | [Resend verification](http://127.0.0.1:5173/resend-verification) |
| Confirm a verification link | [Verify email](http://127.0.0.1:5173/verify-email) with the private fragment supplied by email |
| Request a recovery email | [Forgot password](http://127.0.0.1:5173/forgot-password) |
| Set a replacement password | [Reset password](http://127.0.0.1:5173/reset-password) with the private fragment supplied by email |
| Check live API, database and model availability | [System Status](http://127.0.0.1:5173/status) |
| Safety advice and data handling | [Workspace Help](http://127.0.0.1:5173/app-help) · [Public help](http://127.0.0.1:5173/help) · [Privacy](http://127.0.0.1:5173/privacy) |

Open the account menu and choose **Sign out** when finished. Stop FastAPI and Vite with `Ctrl+C` in their windows. Run `./scripts/dev.ps1 DatabaseStop` when you are finished with the workspace database. Its records remain on disk.

## Current verification limits

The current checkout is a local prototype. Check **System Status** at runtime rather than assuming optional providers are working: on the latest local check, audio processing and speech recognition were available, while synthetic-voice detection, transactional email and Gemini were unavailable. A live English WAV inference and the local rule-based assistant fallback were exercised. No real microphone hardware, email delivery or Gemini response was verified. Read the [Phase 1–6 verification report](PHASE_1_TO_6_FINAL_REPORT.md) and [multilingual evaluation](MULTILINGUAL_EVALUATION.md) before relying on language-specific results.
