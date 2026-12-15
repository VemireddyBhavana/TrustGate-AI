# Phase 10 integration contract

This document prepares future integration work; it does not implement Phase 10. Payments remain simulated, video and synthetic-media checks remain unavailable unless the other developer supplies validated implementation, and owner authorization remains server-side.

## Evidence ownership

- Phase 4/5 message and financial services own their saved analysis records.
- Phase 6 owns audio incident processing and its transcript/acoustic observations.
- Phase 7 owns video upload admission, temporary processing, extracted audio, face observations, and any experimental video-model output.
- Phase 8 owns normalized evidence, deterministic policy decisions, current risk assessment persistence, and explanation provenance.
- Phase 9 owns contact consent, channel delivery records, capability responses, and the separate owner review of a simulated request.
- Phase 10 may join these records into the authenticated workspace, but must not make frontend state authoritative or duplicate provider/model inference.

## Phase 7 inputs

Integrate only an owner-scoped saved video incident returned by the Phase 7 service. A video result must expose availability, processing state, file validation outcome, supported codec/duration limits, actual detector outputs, provenance/version, and explicit missing/unsupported states. Preserve a separate field for experimental deepfake model results. A face match or synthetic-media score alone has no identity or payment authority.

The media worker must not fetch URLs, execute uploaded files, expose temporary paths, or persist raw recordings beyond configured short retention. Reuse Phase 6 transcription only through its existing service contract after audio extraction and format/duration validation. Keep extraction/transcription findings traceable to the video incident and do not count the same speech evidence twice.

## Phase 8/9 boundary

Risk assessment reads saved evidence by owner and immutable record/version IDs. Missing evidence remains `unavailable` or `not_evaluated`; it is not a negative finding. Gemini may explain the stored observations but cannot author scores, pass/fail model gates, contacts, or financial decisions. The server revalidates the current risk and financial snapshot before verification or owner review. A contact response can never repair missing evidence or override a restriction.

Dashboard counters and reports must be projections of saved owner records. Preserve source IDs, analysis/model versions, evidence status, limitations, and whether an item is synthetic or experimental. Do not claim video/deepfake success unless the model artifact, execution path, and held-out evaluation are verified.

## API and database integration

Agree one route contract before merging: `POST /api/v1/analysis/video` (multipart, consented upload, strict size/duration cap), owner-only incident/detail/history routes, and owner-scoped saved evidence. Reuse the existing `Incident` collection with `kind=video` only if Phase 7 schema validator and retention migration explicitly permit the shape; otherwise define a versioned video-evidence collection referenced by incident ID. Do not add a second competing `VideoAnalysis` response contract.

The central risk service should normalize records into versioned evidence entries with `sourceType`, `sourceId`, `resultVersion`, `status`, `observations`, `provenance`, and `limitations`. Keep raw media and full transcripts out of risk summaries and Gemini prompts. Transactional writes and owner filtering follow current MongoDB contracts.

## Expected shared-file conflicts

Before integration, compare branch diffs for `backend/app/main.py`, `backend/app/core/config.py`, `backend/app/db/messages.py`, `backend/app/db/dashboard.py`, `backend/app/api/routes/system.py`, `backend/app/services/risk.py`, `frontend/src/App.jsx`, `frontend/src/components/WorkspaceLayout.jsx`, `frontend/src/pages/DashboardPage.jsx`, API/database/security docs, `scripts/local_mongo.py`, and shared test fixtures. This branch modifies app wiring, settings, dashboard aggregation, frontend navigation, system status, strict incident validators and the Mongo launcher. Phase 7 changes in those files need a three-way review; do not copy files wholesale or alter the other developer's branch.

## Integration sequence and acceptance

1. Inspect Phase 7 branch/ref and its exact base without checking it out or modifying it.
2. Compare shared files against this Phase 9 checkpoint and list API/schema migrations.
3. Agree status/error enums and retention before adding video evidence to normalized risk inputs.
4. Integrate one thin route/service adapter and one navigation entry while preserving owner/CSRF/size checks.
5. Test signed-in ownership, unsupported files/codecs/languages, timeouts, cleanup, stale assessment bindings, credential restrictions, duplicate evidence prevention, and unavailable/experimental model states.
6. Verify dashboard/report values from saved records and preserve Phase 9 consent, cooling, delivery, cancellation, reauthentication, and simulated-only review behavior.
7. Run isolated MongoDB, backend, frontend, lint, build, accessibility, and browser regression checks; publish an implementation report with actual model and live-service evidence.

No Phase 10 code should start until the owner assigns that phase and the other developer's Phase 7 integration boundary is clear.

## Phase 10 assignment status - 2026-12-11

The owner assigned Phase 10. Integration work is in progress in the isolated `feature/phase-10-product-integration` worktree. The current code and actual test evidence are summarized in [Phase 10 implementation report](PHASE_10_IMPLEMENTATION_REPORT.md). The worker security boundary and authenticated browser acceptance remain open; this phase is not marked complete.
