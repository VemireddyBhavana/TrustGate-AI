# TrustGate AI user guide

Use **Central risk assessment** to combine your saved message, audio and financial findings. Review the bound simulated payment details, evidence gaps, and suggested verification steps. The workspace provides saved history, JSON export, and a printable report. [Central risk assessment guide](CENTRAL_RISK_ENGINE_GUIDE.md)

TrustGate AI is a local learning prototype. Use fictional examples or content you have permission to analyze. All payments stay in the simulator. Verify unexpected requests independently through a contact method you already trust.

## Trusted-contact demo

1. Open [Trusted contacts](http://localhost:5173/contacts), reauthenticate, choose a fictional label and one assigned synthetic destination, then request consent.
2. Open the [isolated demo inbox](http://localhost:5173/demo-inbox), choose the same synthetic destination, and follow the one-time invitation. Explicit acceptance starts a 24-hour cooling period. A replacement needs new consent and a new cooling period.
3. After an eligible contact and a current central risk assessment exist, open [Independent verification](http://localhost:5173/verifications), choose the paused simulation and contact, then reauthenticate to create the demo request.
4. The contact reviews the exact simulated amount and recipient. Confirming records an advisory response and does not unpause or complete the simulation. The owner must return to the request, reauthenticate, and separately complete or cancel it.

The inbox is synthetic and process-memory only. Anyone who knows one of the fixed demo destinations can inspect messages addressed to it. The verification history links to a persisted event timeline and a print-ready report; JSON includes only minimized saved context and audit events. Do not use these pages for real contacts or real payment decisions. Restarting the API clears messages and revokes pending capabilities.

## Start on Windows

From `D:\TrustGate-AI-Phase9`, install dependencies on this isolated checkout and start the workspace MongoDB replica set. Do not switch to or modify the original shared `D:\TrustGate AI` checkout.

```powershell
powershell -NoProfile -ExecutionPolicy RemoteSigned -File .\scripts\dev.ps1 Setup
powershell -NoProfile -ExecutionPolicy RemoteSigned -File .\scripts\dev.ps1 DatabaseStart
```

Start FastAPI and Vite in separate PowerShell windows from the same directory. For optional audio setup, run `./scripts/setup_audio.ps1` first and set `$env:ENABLE_AUDIO_ANALYSIS = 'true'` in the backend window.

```powershell
powershell -NoProfile -ExecutionPolicy RemoteSigned -File .\scripts\dev.ps1 Backend
powershell -NoProfile -ExecutionPolicy RemoteSigned -File .\scripts\dev.ps1 Frontend
```

Open the site and check the API and database independently. [Website](http://localhost:5173/) · [API health](http://127.0.0.1:8000/api/v1/health) · [MongoDB readiness](http://127.0.0.1:8000/api/v1/ready)

## Try a suspicious request

1. Register with Firebase Email/Password and verify the address on the Firebase hosted page before signing in. New accounts have empty history. [Register](http://localhost:5173/register) · [Sign in](http://localhost:5173/login) · [Dashboard](http://localhost:5173/dashboard) · [Authentication setup](FIREBASE_AUTH_SETUP.md)
2. Choose the fictional family emergency sample in Message Scanner. Review the trained English SMS result separately from the rule findings. Links are inspected offline. A ham label describes the benchmark class and carries no payment authority. [Message Scanner](http://localhost:5173/scan)
3. If enabled, select or drop a supported WAV or explicitly start microphone recording. Stop the recording to preview the waveform and listen locally. Confirm permission before pressing **Analyze audio**. Compare the returned transcript with the recording, especially where money or credentials are mentioned. [Audio Scanner](http://localhost:5173/audio) · [Audio setup and limits](AUDIO_ANALYSIS_GUIDE.md)
4. Open **Explain these findings** to carry the saved analysis into the assistant, or ask a general question. Leave Gemini consent unchecked for local rule-based guidance. [AI Security Assistant](http://localhost:5173/ai-assistant)
5. Create a fictional beneficiary and assess a simulated INR request. Confirm the amount and destination independently when linking a saved scan. The server blocks simulation creation for credential-disclosure findings. Eligible requests can enter review and can be cancelled with recent password confirmation. [Beneficiaries](http://localhost:5173/beneficiaries) · [Financial assessment](http://localhost:5173/financial) · [Simulated payments](http://localhost:5173/simulations)
6. From a saved message, audio, financial or combined assessment, choose **View report**. The preview shows the saved decision, key actions, evidence gaps and a technical appendix. Choose **Download JSON**, or **Print / Save as PDF**, then **Save as PDF** in the browser dialog for an A4 file. Printable reports omit raw excerpts and transcripts. Keep downloaded files private. [Security reports](http://localhost:5173/reports) · [Central risk assessment](http://localhost:5173/risk) · [Report design guide](REPORT_DESIGN_GUIDE.md)

## Account and system

| Feature | Local page |
| --- | --- |
| Account details, verification status and unavailable external notices | [Profile](http://localhost:5173/profile) |
| Recent password confirmation, password change and active sessions | [Security settings](http://localhost:5173/security) |
| Request a new verification email | [Resend verification](http://localhost:5173/resend-verification) |
| Complete Firebase email verification | Follow the hosted Firebase email action link, then return to [sign in](http://localhost:5173/login) |
| Request password recovery | [Forgot password](http://localhost:5173/forgot-password) |
| Reset a password | Complete the reset on the Firebase hosted page, then follow its continue link back to TrustGate AI |
| Check live API, database and model availability | [System Status](http://localhost:5173/status) |
| Safety advice and data handling | [Workspace Help](http://localhost:5173/app-help) · [Public help](http://localhost:5173/help) · [Privacy](http://localhost:5173/privacy) |

Open the account menu and choose **Sign out** when finished. Stop FastAPI and Vite with `Ctrl+C` in their windows. Run `./scripts/dev.ps1 DatabaseStop` when you are finished with the workspace database. Its records remain on disk.

## Current verification limits

Check **System Status** for the capabilities available in your local session. Prior Phase 1–6 checks cover microphone recording, speech recognition, downloads, and consented Gemini explanations. Those earlier provider observations do not verify the current Firebase sign-in or reset flow. Firebase inbox delivery still needs mailbox-owner confirmation. Synthetic-voice detection remains unavailable. [Phase 1–6 verification report](PHASE_1_TO_6_FINAL_REPORT.md) · [Multilingual evaluation](MULTILINGUAL_EVALUATION.md)

## Video analysis (experimental local integration)

The authenticated workspace includes a video scanner when the local service reports it available. The scanner requires explicit consent and accepts up to 25 MiB, 60 seconds, 1920×1080, and 32 sampled frames. A queued job can be cancelled from the status view; running work cannot be cancelled through that endpoint. Review saved findings in incident history and reports. Frame counts, face counts, and video quality are coverage details, not identity verification or proof of a deepfake. Validated visual deepfake and synthetic-voice models are unavailable. Speech analysis is reported unavailable when the local analyzer/model is absent. Video remains disabled by default until deployment isolation controls are verified. Use only synthetic or consented media; do not submit private recordings.
