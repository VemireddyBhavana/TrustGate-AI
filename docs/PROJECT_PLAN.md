# Project plan

Ten working days from the start of Phase 1, with one beginner developer using the documented checkpoints. Day numbers are relative and estimates include verification and note-taking. Start each successive phase only after explicit approval. Delayed approvals, tools, hosting, or database access can move dates. Mark optional work deferred explicitly before leaving its phase.

## Features and release boundary

| Priority | Scope |
| --- | --- |
| Mandatory MVP | Secure accounts and protected owner records, English message scanning, social engineering and financial intent rules, beneficiary familiarity and amount checks, explainable score with coverage, contact enrollment with channel proof and consent, isolated demo inbox, independent confirmation and denial, simulated pause and manual review, dashboard and incident history, audit trail, security and integration checks. |
| High-priority enhancements | Hindi and Telugu text analysis in native scripts and selected transliteration, audio transcription and spoken scam analysis, video upload and audio extraction, standalone detailed reports, email delivery to consented contacts. Result details are mandatory and can appear inside incident history. |
| Experimental | Synthetic voice and video indicators and advanced multimodal aggregation. Each requires approved artifacts, per-modality validation, and a feature flag. |
| Future scope | Real-time WhatsApp or phone monitoring, production-scale fraud infrastructure and prospective financial institution integrations. Any proposal for real banking or UPI belongs to a separately governed project and is excluded from this application. |

## Twelve phases

| Phase and estimate | Dependency | Tasks and deliverables | Acceptance gate |
| --- | --- | --- | --- |
| 1. Fundamentals, requirements and design · 1 day | Brief and workspace | Explain cybersecurity concepts, define roles and acceptance cases, model boundaries and threats, review stack, specify data and API, plan evaluation. Deliver 13 design documents. | Cross-check contracts and diagrams. Document limitations and risks. Implementation remains pending. |
| 2. Setup · 0.5 day | 1 | Initialize local Git and frontend/backend layout. Select compatible runtime versions, lockfiles, environment templates, local run commands, and transaction-capable development DB plan. | Both skeletons start locally, dependencies resolve, config samples contain placeholders, and commit/push approval rules are respected. |
| 3. Backend, database and authentication · 1 day | 2 | Add config, health checks, FastAPI services and data layer, indexes and validators, register/login/refresh/logout, profile, session revocation, CSRF and object authorization. | Accounts authenticate safely, logout revokes sessions, ownership checks isolate users, and contract and authorization checks pass. |
| 4. Scam and social engineering detection · 0.75 day | 3 | Normalize text in memory, redact credential values, detect financial intent, manipulation and suspicious URL patterns. Prepare multilingual fixtures and add curated phrases as time allows. | English synthetic acceptance cases pass, rule explanations map to evidence, and unsupported input states have safe handling. |
| 5. Financial and beneficiary risk · 0.75 day | 3–4 | Parse INR and ambiguous amounts, require explicit structured payment details, compare scoped simulated history, and add beneficiary history and provenance. | Unfamiliarity and amount signals match fixtures. Missing or ambiguous data is visible. |
| 6. Audio · 0.5 day | 3–4 | Evaluate bounded upload and transcription prerequisites, route transcripts through text analysis, and assess potential audio-detector artifacts. | Secure optional transcription is verified or its flag stays off with an explicit `unavailable` path. |
| 7. Video · 0.5 day | 6 | Evaluate format limits, extract audio, and plan or smoke-check bounded frame and face processing if security gates are met. | Secure optional video audio extraction is verified or stays off. Missing audio and optional visual evidence are explicit. |
| 8. Risk and decision rules · 0.5 day | 4–5 and optional outputs of 6–7 | Combine versioned evidence, enforce coverage and credential guards, and specify how decisions are reproduced from stored signals. | Threshold, missing-evidence, deduplication, and policy override cases pass with all media disabled. |
| 9. Verification and payment simulation · 1.5 days | 3, 5, 8 | Implement channel consent and enrollment, gated contact management, demo delivery, verification responses and expiry, snapshot checks, and manual review transitions with audit. | Fixture high-risk payments pause. Replay, competing responses, expiry, denial, and state changes preserve restrictions and audit consistency. |
| 10. Frontend · 1 day | 3–5, 8–9 | Build responsive navigation, scan and financial views, contact and verification flows, incident detail, dashboard, and simulated review. Enable optional pages when supported. | Key flows pass keyboard and mobile-width checks, dashboard counts match records, and coverage and simulation wording are clear. |
| 11. Security testing and deployment · 1 day | 3–10 | Run mandatory suites, fix release blockers, run dependency checks, evaluate enabled analysis, and stage a local or approved no-cost demo. | Mandatory tests pass, evidence is recorded, unresolved issues are triaged, and a local reproducible demo is available when hosting is unapproved or unsuitable. |
| 12. Documentation and demonstration · 1 day | 11 | Record actual feature status, update setup and results, prepare presentation and demonstrate one confirmation and one blocked outcome. | A second reader can run the demo, results are traceable, and limitations and deferred items are visible. |

## Ten-day schedule

| Day | Allocation | Checkpoint |
| --- | --- | --- |
| 1 | Phase 1 | Design baseline and approval checkpoint. |
| 2 | Phase 2 (0.5), Phase 3 (0.5) | Local layout, environment and initial data/auth setup. |
| 3 | Phase 3 (0.5), Phase 4 (0.5) | Protected APIs and first scanner rules. |
| 4 | Phase 4 (0.25), Phase 5 (0.75) | Text and financial fixtures pass. |
| 5 | Phase 6 (0.5), Phase 7 (0.5) | Time-box optional media. |
| 6 | Phase 8 (0.5), Phase 9 (0.5) | Text-only decisions and contact-enrollment start. |
| 7 | Phase 9 (1) | End-to-end verification and payment gate. |
| 8 | Phase 10 (1) | Integrated browser flow and owner history. |
| 9 | Phase 11 (1) | Security, accessibility and integration validation. |
| 10 | Phase 12 (1) | Documented final demo and phase records. |

## Contingencies

- Day 5 is the media cutoff. When a supported and safely bounded worker is unavailable, keep optional media behind feature flags. Preserve the user's text and financial entry route and describe missing evidence. A prewritten synthetic transcript may demonstrate the text flow with a fixture label, separate from media capabilities.
- Use deterministic English rules first. Defer unvalidated language support and per-language claims. Prioritize native-script reviews over broader transliteration if capacity is limited.
- Use the isolated demo inbox and a local transaction-capable MongoDB replica set when email or hosting is unavailable. If a transaction-capable database cannot be validated, keep state-changing release gates closed and record the dependency.
- Use the available local demo for Phase 11 if deployment approval or infrastructure is unavailable. Show unresolved mandatory failures as release blockers, and defer charts polish, report export, advanced models, and live email first.

See [requirements](REQUIREMENTS.md), [test plan](TEST_PLAN.md), and [progress](PROGRESS.md).

## Phase 10 assignment checkpoint

Phase 10 is in progress in the isolated integration worktree. The code includes queued video admission, a separate local worker process, an atomic ten-job queue cap, and owner-scoped result finalization. Automated backend, MongoDB, frontend, lint, build and dependency checks are recorded in [PHASE_10_IMPLEMENTATION_REPORT.md](PHASE_10_IMPLEMENTATION_REPORT.md). Phase acceptance is not complete: OS-level media isolation/resource controls, authenticated browser/responsive/report checks and a video-with-speech fixture remain pending. Phase 11 deployment and Phase 12 demonstration work have not started.
