# Requirements

## Purpose and roles

Help a user pause and independently question a suspicious request before taking financial action. The release objective is an educational text-first demonstration with simulated INR transfers.

| Role | Permissions and limits |
| --- | --- |
| Visitor | View the landing page and register or sign in. |
| Account owner | Manage their profile and contacts. Submit input, view their own records, and act on their own simulated transactions. |
| Invited contact | Prove channel possession and consent, then independently confirm or deny one bound request through that channel. Has access only to the minimum information for the specific invitation. |
| Operator | Configure deployment and inspect redacted operational signals. Admin viewing or editing of user content is outside the MVP. Service identities perform narrowly scoped processing, delivery, and cleanup. |

## Functional requirements

M means mandatory, H high-priority enhancement, and E experimental. Checks reference [TEST_PLAN.md](TEST_PLAN.md).

| ID | Priority | Requirement | Acceptance evidence |
| --- | --- | --- | --- |
| FR-01 | M | Register with email and password, authenticate, refresh, log out, and maintain a private profile. | T-01 and T-02 prove valid onboarding, safe errors, revocation, and profile isolation. |
| FR-02 | M | Analyze pasted SMS, WhatsApp, or email text. Flag suspicious patterns and URLs using local parsing and explain signals. | T-04 covers the source choices, benign and suspicious text, and inert URL handling. |
| FR-03 | M | Identify urgency, secrecy, emergency/fear, emotional pressure, impersonation, discouragement of independent checks, and authority claims. | T-04 maps each labeled signal to an explanation and checks duplicate phrases. |
| FR-04 | M | Detect transfers and requests for OTPs, passwords, or banking credentials. Extract candidate INR amounts and present ambiguity. Collect a user-reviewed beneficiary alias and exact amount. | T-04 and T-05 cover explicit and ambiguous INR, mixed intent, and credential redaction and blocking. |
| FR-05 | M | Derive beneficiary familiarity from owner-scoped completed simulation history and compare amounts with earlier simulations. | T-05 distinguishes known, unfamiliar, and unknown and explains missing history. |
| FR-06 | M | Return a versioned risk score and band, supporting evidence, detection coverage, and safe next steps. | T-05 shows reproducible results without media, with unavailable checks visible and risk explained. |
| FR-07 | M | Verify contact channel ownership and consent before enrollment. Require recent account reauthentication for contact changes. Enforce the cooling period and pre-incident eligibility. | T-06 covers proof, explicit consent, timing, revocation, and change audit. |
| FR-08 | M | Send a minimal independent verification request through the previously enrolled channel. Require single-use, expiring responses bound to the exact payment. | T-07 through T-09 cover expiry, replay, delivery failure, races, mismatches, and minimized previews. |
| FR-09 | M | Pause medium, high, or incomplete simulated transfer assessments. Keep denied, expired, and unverified holds restricted. Require a separate authorized user review before completion. Block credential disclosures. | T-09, T-10, and T-15 prove the authoritative transition and independent review. |
| FR-10 | M | Show dashboard counts, incident history and detail, contact and verification status, and transaction outcomes to the record owner. | T-02 and T-11 verify access, dates, pagination, and counts against stored records. |
| FR-11 | M | Record security events and state decisions in an audit history with actor, time, target, and outcome. | T-09 and T-11 show faithful audit under concurrency, without secret data. |
| FR-12 | H | Analyze English, Telugu, and Hindi text, with native scripts and selected Roman-script variants. Surface unsupported or uncertain language. English coverage is mandatory under FR-02. | T-12 reports results by language and script with sample sizes. |
| FR-13 | H | Accept limited audio uploads, transcribe supported speech, and apply scam analysis to the transcript with quality and failure states. | T-13 and T-14 verify supported samples, uncertainty, consent, bounds, and fallback. |
| FR-14 | H | Accept limited video uploads and extract audio in a restricted worker. Handle silence or unavailable audio explicitly. | T-13 and T-14 verify bounded processing, audio and no-audio branches, and fallback. |
| FR-15 | H | Offer a standalone detailed report and optional live email through an approved provider. | T-11 covers report content and access. T-07 covers delivery outcomes, including safe demo delivery. |
| FR-16 | E | Evaluate audio feature-based synthetic indicators and sample bounded video frames with face detection for possible manipulation. Combine evidence only after validation. | T-14 checks held-out evaluation, provenance, and separate uncertainty. No output implies identity proof. |

## User stories and use cases

| Use case and user story | Main flow | Exception and expected outcome |
| --- | --- | --- |
| UC-01 · As a user, I want to understand a suspicious message (FR-02–06). | Paste the message, see signals, select a suggested safe next step, and optionally review structured transfer details. | Unsupported language or unclear amounts are called out. An OTP request produces stop guidance and no simulated credential path. |
| UC-02 · As a user, I want a second person to question a risky transfer (FR-07–09). | Enroll and consent through a separate inbox before the incident. Submit INR details, see the hold, send a request, and review the response. | No eligible contact, delivery failure, expiry, or denial keeps the simulation restricted. |
| UC-03 · As a contact, I want enough context to answer one request safely (FR-07–08). | Follow a scoped link from the enrolled channel, review the amount and alias, then explicitly confirm or deny. | Invalid links show a generic message. A consumed link cannot cause a second change. |
| UC-04 · As a user, I want to see what happened (FR-10–11). | View owner-only incidents, dashboard counts, verification state, and decision history. | Missing and other-owner records produce the same generic unavailable result. |
| UC-05 · As a user, I want help when I have only a recording (FR-13–16). | Consent to upload, check processing state, and review the eventual report. | Failed or disabled analysis offers text entry and independent checks. Missing evidence never supports a low-risk decision. |

## Inputs and outputs

| Input | Planned bounds and resulting output |
| --- | --- |
| Account and profile data | Normalized email, bounded password and display name, locale preference. Return sanitized profile and session status. |
| Message and locale | 1–8,000 Unicode characters with a separate 32 KiB HTTP JSON cap for text ingress. Source is `sms`, `whatsapp`, or `email`. The optional language hint is `en`, `te`, `hi`, or `auto`. Process raw text in memory and return signal codes, rationale, coverage and safe next actions. |
| Intended payment | Server-owned incident references, simulated beneficiary alias, integer INR minor units, and request key. User must review suggested values. Return a snapshot, history indicators, and simulated state. |
| Contact channel and response | Fictional demo address initially. Proof of possession and affirmative consent, then a scoped token and explicit confirm/deny for incident verification. Return minimal review context and a neutral response status. |
| Optional media | User attests permission to submit. Audio WAV/MP3/M4A ≤10 MiB, video MP4 ≤25 MiB and ≤720p, each ≤60 seconds. Validate actual container, codecs and streams and apply limits at ingress and decode. Return job ID and status, then structured signals or a safe failure. |
| Owner history and dashboard | Paginated incident list, safe narrative detail, statuses, and record-derived counts for an explicit time range. Seeded records carry a demo-data label. |

## Non-functional and acceptance requirements

| ID | Requirement and target | Acceptance check |
| --- | --- | --- |
| NFR-01 | Confidentiality, integrity, and availability by design. Enforce session, owner, and transition checks server-side. Apply every MVP control in the security specification. | T-01–03 and T-06–13 pass applicable security cases. |
| NFR-02 | Accessibility target WCAG 2.2 AA for key flows, with clear wording, visible focus, keyboard accessibility, text status and contrast, responsive reflow, and assistive-technology announcements. Maintain readable type sizes and clear action targets for senior users. | T-16 includes keyboard, screen reader, 200% zoom, and 320 CSS pixel width. Record supported checks and remaining issues. [W3C WCAG 2.2](https://www.w3.org/TR/WCAG22/) |
| NFR-03 | Pilot performance targets on the chosen demo host. Warm p95 ≤2 seconds for text analysis, ≤1 second for dashboard, measured with 10 concurrent synthetic sessions and 500 incidents per test account. Media acknowledges after validated upload within 2 seconds where measured separately and has a 120-second job wall-clock budget. | T-13 and T-17 report host, workload, sample count, latency, and failures. These are design targets. |
| NFR-04 | Privacy. Minimize stored data, clear raw sources within processing limits, redact sensitive data, enforce retention/deletion, and require permission for uploads. | T-11 and T-13 confirm data lifecycle and audit minimization. |
| NFR-05 | Reliability. Make transition writes atomic, use safe retries, enforce expiry on request paths, and report feature degradation without weakening holds. | T-07–10 and T-17 confirm consistent state with failures and concurrent writes. |
| NFR-06 | Explainability and usability. Show signal reasons, evidence coverage, distinct unknown states, a plain-language action, and a visible simulation label on all payment views. | T-05 and T-15 verify result boundary cases and interface language. |
| NFR-07 | Maintainability and traceability. Version rules and schemas, use typed validation, isolate adapters, and document compatible environments and verifiable results. | Phase gates record actual tests, model artifact provenance, and known gaps. |

## Constraints and assumptions

- Ten working days, one learner, phase-by-phase approval, and no paid resources without permission. A local demo is acceptable if external hosting remains undecided.
- A user can independently enroll a willing contact through a distinct channel in advance. The MVP uses an isolated synthetic inbox whose access is separate from the owner UI. Real delivery and production identity assurance are outside the mandatory release.
- Simulation history is sparse until users finish demo transactions or explicitly load labeled fixture history. Insufficient history constrains coverage and can cause a conservative pause.
- Transfers are INR simulations with example limits and retention windows. Hosting, public use, applicable privacy obligations, and live channel assumptions need review before exposing the application outside a controlled demo.
- The low-risk band and confirmed status communicate different facts. The user sees the analysis and the contact response before a separate simulation decision.
