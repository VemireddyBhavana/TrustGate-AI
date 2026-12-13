# System architecture

## Phase 3 authentication decision

The current workspace reads reports through the existing owner-authorized incident or financial detail API. React renders a printable view and constructs JSON locally from the saved result. The dashboard aggregates owner records through a dedicated repository. The optional Gemini adapter receives bounded finding descriptions and a predefined question topic only after request consent.

Use same-origin `__Host-` cookies with Secure, HttpOnly for credentials, and SameSite Strict. The readable CSRF cookie is bound to one server-side session. Anonymous registration and login use a separate short-lived signed CSRF challenge and an exact Origin check. Local browser verification uses the loopback origin. Authentication remains disabled unless valid server keys are configured. Keep fixed-duration sessions in a dedicated MongoDB collection so each session can expire independently. Store only keyed digests of current and used refresh credentials. A verified reuse revokes that session in the same transaction as its audit event. The access token carries no profile data and every request still checks live session and account state.

This design uses a modular monolith for the MVP. One FastAPI application owns account and decision logic, and MongoDB stores owner records. Media processing is an optional worker boundary. Verification spans an independent pre-enrolled channel, a separate contact browser, and the server's payment state. The [REST contract](API_DESIGN.md), [data model](DATABASE_DESIGN.md), and [security controls](SECURITY_REQUIREMENTS.md) define the details.

## 1. High-level system

```mermaid
flowchart LR
    subgraph Clients[Client zone]
        Owner[Owner browser]
        Contact[Contact browser]
    end
    subgraph App[Application zone]
        Edge[HTTPS origin and reverse proxy]
        API[FastAPI and domain policy]
        Rules[Text and financial analyzers]
        Delivery[Verification delivery adapter]
    end
    subgraph Data[Private data zone]
        DB[(MongoDB replica set)]
        Staging[(Private media staging)]
    end
    subgraph WorkerZone[Restricted processing zone]
        Worker[Optional media worker]
    end
    Inbox[Separate demo inbox or approved provider]
    Owner --> Edge
    Contact --> Edge
    Edge --> API
    API --> Rules
    API --> DB
    API --> Delivery
    Delivery --> Inbox
    Inbox --> Contact
    API --> Staging
    Staging --> Worker
    API --> Worker
    Worker --> API
```

| Component | Responsibilities |
| --- | --- |
| Frontend | React routes for landing, register/login, dashboard, message scanner, audio, video, financial checker, trusted contacts, verification center, incident history and detail/report, and profile/settings. Include a separate public contact review page with no owner session dependency. Share typed API client, form primitives, focus management, visible status and help. Disable optional processing views or explain their availability. |
| API and application services | Versioned `/api/v1` REST. Router validates schemas, auth dependencies derive actor and owner, services apply transitions, repositories scope data access. Use centralized audit, rate-limits, consistent errors, and correlation IDs. |
| Analysis | Separate normalization and sensitive-value removal, message rules, financial extractors, scoped beneficiary history, and versioned risk policy. Optional models return bounded evidence records through an adapter. |
| Data | MongoDB via PyMongo Async, schema validation, owner-partitioned indexes, retention, TTL for supporting cleanup, and multi-document transactions for critical shared writes. |
| Contact delivery | Claim a queued verification from its record, mint a short-lived one-time link, and send minimal content through the enrolled route. Demo inbox has independent access. A real provider is optional and gated. |
| Media | Validate, stage under service-generated identifiers, process as a low-privilege isolated job, then return typed status and structured output. The decoder gets only a bounded local blob and cannot contact the network or access runtime application secrets. |

## 2. Scam analysis data flow

```mermaid
flowchart LR
    Submit[User submits message] --> Auth[Authenticate and validate limits]
    Auth --> Prep[Normalize text in memory]
    Prep --> Redact[Remove sensitive values]
    Redact --> Rules[Detect intent and manipulation]
    Redact --> URL[Inspect URL text without retrieval]
    Rules --> Policy[Deduplicate and apply versioned risk rules]
    URL --> Policy
    Details[Owner reviewed INR amount and simulated beneficiary] --> Fin[Compute scoped financial indicators]
    History[(Completed simulation history)] --> Fin
    Fin --> Policy
    Policy --> Save[(Structured signals and incident)]
    Save --> Result[Explain coverage risk and next action]
```

Phase 8 uses `phase8-categorical-1` instead of the original provisional additive scores. A deterministic service maps owned saved evidence into typed observations, collapses correlated warnings into policy categories, and records the concern and simulator disposition independently. Explicit negative checks, unavailable evidence, and unsupported checks are kept distinct. The financial write path compares the exact payment and source binding inside the existing owner-fenced transaction. [Risk engine design](PHASE_8_RISK_ENGINE_DESIGN.md) · [Policy reference](RISK_POLICY_REFERENCE.md)

Phase 5 uses confirmed integer paise and a fictional beneficiary destination. Familiarity requires a prior completed simulation for the same owner, beneficiary and destination revision. The amount rule compares the owner’s preceding 90-day median of at least five eligible completions. It flags amounts at least twice the median and at least ₹5,000 higher. Missing history, an absent source message, and a linked scan with partial wording coverage lead to review. Stored Phase 4 indicators carry forward to a new financial incident, including the source analysis version and original eligibility cutoff. The stored model prediction is advisory. See the [financial risk guide](FINANCIAL_RISK_GUIDE.md).

## 3. Audio and video pipeline

```mermaid
flowchart TD
    Upload[Optional consented upload] --> Validate[Validate count bytes and container]
    Validate --> Stage[Private staged blob]
    Stage --> Decode[Restricted decode with resource limits]
    Decode --> Track{Media kind}
    Track -->|Audio| ASR[Transcribe bounded audio]
    Track -->|Video| Extract[Extract bounded audio track]
    Extract --> ASR
    Track -->|Video experiment| Frames[Sample bounded frames and detect faces]
    Decode -->|Audio experiment| Features[Extract bounded audio features]
    ASR --> Text[Analyze transcript in memory]
    Frames --> Indicator[Optional model evidence or unavailable]
    Features --> Indicator
    Text --> Result[Store structured evidence and processing state]
    Indicator --> Result
    Validate -->|Rejected| Failure[Return safe rejection or failure status]
    Decode -->|Timed out or failed| Failure
    ASR -->|No usable speech| Failure
    Result --> Cleanup[Delete staged and derived files]
    Failure --> Cleanup
```

Process audio without a user-visible transcript artifact. Optional audio and video endpoints return `202` after bounded ingress and admission. The incident carries job status and a claim lease for a single bounded worker. Use private volatile staging without persistence to disk, swap, proxy temp files, or backups. A restart can lose a job's blob and must mark the job failed. `no_audio`, poor transcript quality, missing model, and timeout produce distinct safe reason codes. Remove staging data after terminal processing and cap its lifetime at 24 hours if cleanup must retry. Workers handle FFmpeg as a patched executable invoked using fixed arguments on local paths without shell evaluation. The decoder runs outside the API privilege boundary.

## 4. Trusted-contact verification sequence

```mermaid
sequenceDiagram
    actor Owner
    participant API as TrustGate API
    participant DB as MongoDB
    participant Channel as Enrolled channel
    actor Contact
    Owner->>API: Reauthenticate and enroll contact before incident
    API->>DB: Commit pending contact and channel proof request
    API->>Channel: Deliver expiring enrollment invitation
    Channel->>Contact: Open invitation in independent browser
    Contact->>API: Prove channel possession and explicitly consent
    API->>DB: Atomically activate contact and audit
    Owner->>API: Ask eligible contact to verify paused simulation
    API->>DB: Commit bound request and queued delivery
    API->>Channel: Deliver opaque single-use link
    Channel->>Contact: Open verification in independent browser
    Contact->>API: Preview exact amount and alias
    Contact->>API: Explicitly confirm or deny
    API->>DB: Atomically consume request and apply decision
    API-->>Owner: Show updated hold or ready-for-review state
    Owner->>API: Separately review the exact simulated payment
```

Enrollment proves control of the channel and records consent. Incident verification attests to an exact request through that channel. Both use a 256-bit opaque secret, a purpose-specific digest, and application-checked expiry. The link opens a public page. Its fragment carries the capability, which the page moves into transient memory and clears from the address bar. Preview uses a POST without consumption. Confirmation and denial require explicit action and are consumed once. The simulation still needs the authenticated owner's step. The owner receives no contact capability through the account API.

Use a 24-hour contact cooling period before the original incident. Require owner reauthentication within five minutes to start enrollment, revoke or replace contacts, start incident verification, or complete final review. Replacement revokes the old record and starts enrollment with a new record. An active contact must remain eligible at response and final review. The demo may advance an injected test clock or start with labeled historical fixtures, using the same policy as the application.

Phase 5 version 2 snapshots use a canonical UTF-8 array and SHA-256. The fixed field order includes snapshot version, owner ID, incident ID, transaction ID, assessment ID and version, currency, amount, beneficiary ID and name, canonical recipient reference, destination revision, method, purpose, and source incident and analysis identifiers and version. Version and owner checks protect the server-stored snapshot on submission and review. Phase 9 will use this snapshot for its verification binding. [RFC 8785 JSON Canonicalization Scheme](https://www.rfc-editor.org/rfc/rfc8785.html)

A changed amount or beneficiary requires a new financial assessment and simulated transaction, with the original eligibility cutoff carried forward when sourced from an earlier incident. The contact responds before the link expires. Final review must occur within 30 minutes of the financial assessment. When the deadline or a dependency becomes stale, enforce restriction immediately on reads and writes even if cleanup has yet to run.

## 5. Simulated payment pause and review

```mermaid
flowchart TD
    Input[User confirms structured INR details] --> Guard{Credential disclosure detected}
    Guard -->|Yes| Block[Block simulation and show stop guidance]
    Guard -->|No| Assessment{Fresh low risk with usable coverage}
    Assessment -->|Yes| Review[Ready for owner review]
    Assessment -->|No| Hold[Pause and restrict]
    Hold --> Verify{Eligible contact and new verification possible}
    Verify -->|No| Restrict[Remain restricted or cancel]
    Verify -->|Yes| Pending[Await independent response]
    Pending -->|Confirmed| Review
    Pending -->|Denied expired or unavailable| Restrict
    Review --> Authorize{Owner reauth and current policy checks}
    Authorize -->|Pass| Complete[Mark simulation completed and audit]
    Authorize -->|Fail| Restrict
    Review -->|Cancel| Cancel[Mark simulation cancelled and audit]
    Restrict -->|Cancel| Cancel
```

Stored transaction states are `paused`, `ready_for_review`, `completed`, and `cancelled`. A usable low-risk transfer can go directly to manual review. Other eligible transfers remain paused until confirmed. Denial and expiry of an incident request consume that attempt and leave the simulation restricted. Revoked deliveries with a defined delivery failure permit an explicit rate-limited retry only while the current assessment and contact are eligible. Once a request was denied or expired, there is no reissue for that transaction. Prevent mixed credential-disclosure/payment cases at assessment-to-transaction creation and recheck the authoritative decision at final review. Maintain status and audit atomically. Show failure and age in the UI without allowing client state to authorize a transition.

## 6. Proposed database relationships

```mermaid
erDiagram
    USERS ||--o{ TRUSTED_CONTACTS : owns
    USERS ||--o{ INCIDENTS : owns
    USERS ||--o{ ANALYSIS_RESULTS : owns
    USERS ||--o{ BENEFICIARIES : owns
    USERS ||--o{ SIMULATED_TRANSACTIONS : owns
    USERS ||--o{ VERIFICATION_REQUESTS : owns
    USERS ||--o{ AUDIT_LOGS : owns
    INCIDENTS ||--o{ ANALYSIS_RESULTS : contains
    INCIDENTS ||--o| SIMULATED_TRANSACTIONS : supports
    ANALYSIS_RESULTS ||--o| SIMULATED_TRANSACTIONS : assesses
    BENEFICIARIES ||--o{ SIMULATED_TRANSACTIONS : recorded_for
    TRUSTED_CONTACTS ||--o{ VERIFICATION_REQUESTS : receives
    SIMULATED_TRANSACTIONS o|--o{ VERIFICATION_REQUESTS : binds
```

MongoDB references are application-validated identifiers. Enrollment requests reference a contact and have no transaction. Incident requests reference exactly one transaction. Analysis is append-only while retained. Critical actions use a short MongoDB transaction and a conditional state/version write. Acquire a shared write fence on the affected contact for incident request, reply, final review, and revocation so competing changes conflict and recheck on retry. The payment state and required audit event commit together. The application passes idempotency keys on retriable creates. Use a local replica set or a compatible Atlas cluster and verify transaction capability early. [MongoDB transaction documentation](https://www.mongodb.com/docs/manual/core/transactions/)

## Trust boundaries, communication, and failure handling

| Boundary or failure | Rules |
| --- | --- |
| B1 · Browser → edge/API | Browser sends JSON or bounded multipart on the same origin, with secure cookies and anti-CSRF checks on credentialed writes. The API scopes resources using validated session ownership. It returns typed error codes and correlation IDs. |
| B2 · API → private MongoDB | Use TLS, validated schema, least-privilege identities, and owner predicates, never raw query objects from clients. A failed required database write aborts the transition. Reconcile ambiguous commits using idempotency lookups. |
| B3 · API/staging → restricted media worker | Allow only narrow job results and a scoped blob. If full queue, failed media worker or unsupported input, expose a safe state and keep text/manual guidance available. |
| B4 · API → notification transport → independent contact | Send minimum details. Delivery service reports a delivery outcome and cannot invoke decision transitions. Failed or uncertain delivery keeps the hold. No alternate channel supplied by the original request is eligible. |
| B5 · Submitted content and model outputs → analysis/policy | Treat everything as data. Validate and bound output, and never grant tool access or payment authority. Timeouts and unknown states preserve policy restrictions. |

## Deployment and stack review

Target a single HTTPS origin serving the static React build and proxying `/api/v1` to a FastAPI service. For local development, a Vite proxy can preserve same-origin API behavior. Keep MongoDB private and restrict staging and worker egress. Keep the demo inbox in a separate access context. Choose a supported host after Phase 2 compatibility checks, resource and throttling tests, and cost review. Local demonstration using a replica set is the fallback. Provisioning and deployment remain future phases.

| Layer | Decision and compatibility concern |
| --- | --- |
| Frontend | React, Vite, Tailwind's Vite plugin, React Router, and Recharts. Prefer a thin same-origin `fetch` wrapper unless Axios serves a concrete need. Select a supported Node LTS line such as 24 and verify package engine ranges before locking versions. Phase 1 observed Node `v26.13.1` on the workstation and PowerShell blocks `npm.ps1`. `npm.cmd` is available. [Vite requirements](https://vite.dev/guide/) · [Node release lines](https://nodejs.org/en/about/previous-releases) · [Tailwind Vite integration](https://tailwindcss.com/docs/installation/using-vite) |
| Backend and data | FastAPI, Uvicorn, Pydantic v2 and PyMongo Async. Prefer Python 3.12 provisionally for shared wheel availability and check the selected versions on Windows and the eventual deployment target. Phase 1 observed Python 3.14.2. MongoDB recommends PyMongo Async as the migration target from Motor. Confirm whether an approved Atlas free cluster meets transaction, storage and access assumptions before adopting it. [FastAPI Pydantic guidance](https://fastapi.tiangolo.com/how-to/migrate-from-pydantic-v1-to-pydantic-v2/) · [PyMongo migration](https://www.mongodb.com/docs/languages/python/pymongo-driver/current/reference/migration/) · [Atlas Free limits](https://www.mongodb.com/docs/atlas/reference/free-shared-limitations/) |
| Security and tests | Argon2id through a maintained binding, audited JOSE/JWT library, secure configuration, Pytest, and optional Postman. Select and pin supported releases in Phase 2 and review vulnerabilities during Phases 2 and 11. [OWASP password storage](https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html) · [JWT best practices](https://www.rfc-editor.org/rfc/rfc8725.html) |
| AI/media | Text rules run on a CPU, without a neural dependency. Evaluate local Whisper `tiny` or `base` and FFmpeg before adding media. OpenCV, Librosa, scikit-learn, Transformers, and PyTorch are optional and need a clear feature or evaluation need. Confirm binaries, CPU/GPU wheels, memory, and latency on the selected host before any enablement. [Whisper documentation](https://github.com/openai/whisper#available-models-and-languages) · [PyTorch installation](https://docs.pytorch.org/get-started/locally/) |

## Phase 10 current video implementation boundary

The Phase 10 video adapter follows the documented Phase 7 contract; the Phase 7 source branch was not available in the inspected refs. Saved video incidents flow once through the owner-scoped central risk service. Dashboard and report projections use saved owner records. Video remains disabled by default.

Uploads are streamed into generated private staging paths and create separate owner-facing and worker-only records. The MongoDB worker identity is limited to `video_worker_jobs` and `video_queue_state`. An atomic counter caps waiting jobs at ten; leases and job deadlines fence worker completion. Owners can cancel queued jobs, while running jobs return a conflict. A process-local file lock prevents two local processes from sharing the same staging directory; it is not a distributed lock.

Media analysis runs in a cancellable child process. FFmpeg/FFprobe use fixed argument arrays, `shell=False`, and the `file` protocol allowlist. A subprocess timeout terminates its process tree with Windows `taskkill /T /F` or a POSIX process group. Upload size is capped at 25 MiB, duration at 60 seconds, dimensions at 1920 by 1080, and sampled frames at 32. The overall job deadline is 120 seconds. Local Windows development has no enforced CPU or memory sandbox, and a disk quota was not verified.

The Linux Kubernetes template under `deploy/video-worker/` declares a non-root UID, read-only container root, no Linux capabilities, `RuntimeDefault` seccomp, CPU/memory/ephemeral-storage limits, a private shared staging claim, restricted namespace policy, and a DNS/Mongo-only egress policy. Its PVC class, image digest, database address, and CNI enforcement are placeholders. The API must mount the same private volume and use the configured shared-group permissions. No Kubernetes cluster, CNI, or container runtime was available to apply or verify these controls. A separate cleanup CronJob now runs stale-job, expired-lease, upload-directory, and audio-scratch cleanup, but its production schedule and storage semantics remain unverified.

The local queue cap and lock do not coordinate multiple hosts. Keep video disabled until deployment identity, network policy, storage permissions, runtime limits, and cleanup scheduling are verified in the selected environment. See the [Phase 10 implementation report](PHASE_10_IMPLEMENTATION_REPORT.md).
