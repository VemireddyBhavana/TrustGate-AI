# Financial risk guide

SIMULATION ONLY — No real money is transferred.

Open [financial assessment](http://127.0.0.1:5173/financial) after signing in. If a message prompted the payment, scan it, open its saved incident, and follow the assessment link. Choose a fictional recipient, enter or select the amount, then confirm both details. Read each reason before recording a simulated request. Find the record under **Simulated history** and cancel it from its detail screen if appropriate.

| Concept | What it means in TrustGate AI |
| --- | --- |
| Financial fraud | Someone uses deception to gain money or account access. An urgent family message, a fake bank official, and a changed invoice destination are examples. |
| Authorized push-payment fraud | The victim sends a payment themselves after being deceived about its purpose or recipient. A familiar password prompt or payment screen gives no evidence that the recipient is genuine. |
| Beneficiary risk | The beneficiary is the intended recipient. A new, recently added, or changed simulator destination needs independent confirmation. Prior activity only describes the same owner and destination revision. |
| Exact monetary arithmetic | ₹500.50 is exactly 50,050 paise. The decimal input becomes an integer and the simulator accepts ₹0.01 through ₹10,00,000. This cap bounds the educational examples. |
| Historical baseline and median | A baseline describes earlier activity. Sort completed simulations from the preceding 90 days and find the middle. With an even count, average the middle two and retain half a paise exactly. Five records are needed before comparison. |
| Transaction anomaly | An unusual amount triggers review when it is at least twice the owner's median and at least ₹5,000 higher. An unusual value is a prompt to check, and legitimate activity can trigger the same rule. |
| Cold start | A new owner has too little history for an amount baseline. The engine reports `insufficient_history`. Saving or cancelling a request contributes no completed history. |
| Velocity | The engine counts the owner's already-recorded requests in the preceding ten minutes, including cancellations. Three or more prior requests trigger review. The finding also shows activity for the same destination revision. |
| Duplicate review | For the same destination revision, the engine compares recent non-cancelled requests in a 15-minute window. It reports exact matches and similar amounts within the greater of ₹10 or 1% of the proposed amount, rounded down to paise. |
| Idempotency | Retrying a submission with the same key and assessment returns the existing row. A different payload using that key gets a conflict. A distinct assessment may still produce a separate paused request with duplicate evidence. |
| Race condition and atomic transaction | Overlapping actions can see the same starting state. The database fences writes for the account, checks record versions, enforces unique indexes, and commits each critical state change with its audit event. |
| Payment snapshot integrity | A snapshot freezes the exact amount, purpose, recipient destination and source versions at submission. SHA-256 detects a mismatch in the stored data. Database permissions, authenticated ownership and version checks also matter because access to both the data and hash would allow recomputation. |
| Explainable findings | Each finding identifies the rule, status, reason and normalized evidence. `not_evaluated`, `inconclusive`, `insufficient_history`, and `not_detected` have distinct meanings. |
| Independent verification | Call the person using a previously saved number, consult the official bank app, or confirm invoice changes through your established contact. Keep OTPs, PINs and passwords private. |

## Assessment workflow

```mermaid
flowchart TD
    A[Confirm INR and simulated recipient] --> B{Owned saved message linked}
    B -->|Yes| C[Load saved findings and analysis version]
    B -->|No| D[Mark message checks not evaluated]
    C --> E[Compare confirmed and extracted amounts]
    D --> F[Read owner history and destination version]
    E --> F
    F --> G{Credential request found}
    G -->|Yes| H[Return restriction and audit]
    G -->|No| I[Return reasons and review disposition]
```

The Phase 4 model's `ham` label means the SMS classifier did not label that input as spam. The financial evaluator reads the separately stored findings for urgency, threats, impersonation, emergencies, secrecy, destination changes, suspicious URLs, and credential requests. It also retains the stored model status. Selected Hindi, Telugu, Romanized, and mixed-language cues can produce findings while overall wording coverage remains limited. The recipient identity in the pasted message is currently an unevaluated comparison, so confirm the destination directly.

## Beneficiary workflow

```mermaid
flowchart TD
    A[Open owned beneficiary list] --> B[Save fictional name, reference and method]
    B --> C[Normalize and check owner scoped uniqueness]
    C --> D[Display masked reference and recorded history]
    D --> E{Owner changes or archives recipient}
    E -->|Change| F[Check version and increment destination version when needed]
    E -->|Archive| G[Mark archived and prevent new use]
    F --> H[Pause affected reviewable requests and preserve snapshots]
    G --> H
```

Use simulator references such as `sim-demo-shop`. Destination identity combines the beneficiary ID and destination revision. Changing the reference or method retains the earlier snapshots and starts unfamiliar history for the new revision.

## Simulated request states

```mermaid
stateDiagram-v2
    [*] --> paused: Review required
    [*] --> ready_for_review: Usable evidence
    ready_for_review --> paused: Assessment expires or recipient changes
    paused --> cancelled: Authenticated owner cancels
    ready_for_review --> cancelled: Authenticated owner cancels
    cancelled --> [*]
```

A credential-disclosure finding restricts submission before a payment record exists. Assessment is valid for 30 minutes. A normal Phase 5 account cannot generate completed history. The local integration suite creates clearly labeled completed fixtures solely to test the historical rules in scratch collections.

## Snapshot and assessment relationship

```mermaid
flowchart LR
    A[Optional saved message analysis] --> B[Owner financial assessment]
    C[Confirmed INR and recipient revision] --> B
    B --> D[Immutable payment snapshot]
    D --> E[Canonical array encoding and SHA-256]
    E --> F[Store alongside simulated request]
    F --> G[Verify digest on read and cancellation]
```

The version 2 snapshot uses a fixed-order array of integers, Unicode strings and nulls. Python encodes the array as compact UTF-8 JSON with no ASCII-only escaping, which follows the applicable subset of JSON Canonicalization Scheme. The digest covers the snapshot version, owner, financial incident, simulated request, assessment ID and version, currency, paise, beneficiary ID and name, canonical reference, destination version, method, purpose, and original message incident, analysis ID and version. [RFC 8785](https://www.rfc-editor.org/rfc/rfc8785.html)

## Idempotent submission

```mermaid
sequenceDiagram
    actor Owner
    participant API as FastAPI
    participant DB as MongoDB
    Owner->>API: Submit saved assessment with request key
    API->>DB: Look up owner and key digest
    alt Existing request with identical fingerprint
        DB-->>API: Return the saved request
        API-->>Owner: 200 replayed
    else New key
        API->>DB: Recheck assessment, recipient and evidence in transaction
        DB-->>API: Commit one request and audit or return restriction
        API-->>Owner: Review state or safe error
    end
```

## Persistence

```mermaid
flowchart TD
    A[React sends owner request] --> B[FastAPI validates session, CSRF and input]
    B --> C[Start MongoDB transaction]
    C --> D[Read scoped beneficiary, assessment and history]
    D --> E[Apply server rules and verify versions]
    E --> F[Write record and minimal audit]
    F --> G{Transaction committed}
    G -->|Yes| H[Return stored outcome]
    G -->|No| I[Return safe error and preserve existing records]
```

Incident and simulation records expire after 90 days. The API checks expiry on reads even while the database is waiting to remove expired records. Use synthetic inputs for exercises. The financial challenge provides evidence about the tested behaviors. Real-world fraud accuracy, recipient verification and operating thresholds still need independent evaluation. [MongoDB transactions](https://www.mongodb.com/docs/manual/core/transactions/) · [Synthetic challenge results](financial-challenge-results.json)
