# Phase 11 deployment readiness plan

Preparation only: Phase 11 has not started. No cloud resources were created, no public deployment occurred, and no hosting provider was selected. Keep payments in simulation and video disabled until its mandatory worker controls are verified.

## Readiness status

| Area | Current evidence | Gate before deployment |
| --- | --- | --- |
| Frontend | React/Vite tests, ESLint, and production build pass. | Select static hosting, exact production origin, CSP, HTTPS, and authenticated browser/report accessibility checks. |
| FastAPI | Local loopback API and readiness/liveness endpoints. | Select private service hosting, TLS termination, request limits, health probes, secret manager, logging, and rollback policy. |
| MongoDB | Authenticated TLS replica set; transaction tests use a dedicated Phase 10 database. | Choose a transaction-capable topology, private network paths, least-privilege identities, encrypted backups, restore tests, and deletion process. |
| Authentication | Cookie, CSRF, session, and owner-scope security suites pass. | Verify HTTPS `__Host-` cookies, exact origins, key rotation, rate limits, session revocation, and incident recovery. |
| Notifications / Gemini | No Phase 10 live provider delivery or generation. | Authorize consented test recipients and topics separately; distinguish API acceptance, mail-server delivery, and inbox arrival. |
| Video worker | Cancellable child process, fixed media protocol, process-tree timeout, worker-only database role, transactional queue cap, lease cleanup, and deployment templates. | Build a reviewed image digest; verify non-root execution, read-only root, capabilities, CNI egress policy, private staging mount, hard resource limits, worker crash cleanup, and database permissions in staging. Keep feature disabled before this gate. |
| Models | No validated visual deepfake/synthetic-voice model; video speech model unavailable. | Verify provenance, license, checksum, preprocessing, inference resource budget, held-out evaluation, and explicit abstention before enabling a model. |
| Operations | Local liveness and database-readiness endpoints documented. | Add redacted monitoring, alerts, backup/restore practice, incident response, retention/deletion automation, and spend limits. |

## Hosting options to evaluate in Phase 11

| Option | Fit for TrustGate AI | Prerequisites and limits |
| --- | --- | --- |
| Managed Kubernetes (for example, a private cluster with an enforcing CNI) | Strong fit for a dedicated worker Deployment, restricted namespace, NetworkPolicy, resource limits, and independent cleanup CronJob. The repository includes an unapplied manifest template. | Operator must verify CNI policy enforcement, private RWX volume behavior and permissions, runtime class, image digest, egress rules, database path, and API/worker shared-storage contract. A manifest alone is not proof of isolation. Kubernetes recommends non-root, read-only root filesystem, dropped capabilities, and resource requests/limits. [Kubernetes application security checklist](https://kubernetes.io/docs/concepts/security/application-security-checklist/) · [Kubernetes resource management](https://kubernetes.io/docs/concepts/configuration/manage-resources-containers/). |
| AWS ECS on Fargate | Possible managed alternative for one task per worker or a small dedicated service, with task isolation and read-only root filesystem support. | The worker still needs private staging/queue coordination, security-group egress limited to MongoDB and required storage, resource sizing, task termination and a separate scheduled cleanup task. Fargate does not support the `disableNetworking` task option, so egress must be controlled by network placement/security groups. Verify exact storage semantics before selecting. [Fargate task isolation](https://docs.aws.amazon.com/AmazonECS/latest/developerguide/security-fargate-ec2.html) · [ECS task parameters](https://docs.aws.amazon.com/AmazonECS/latest/developerguide/task_definition_parameters.html). |
| Generic serverless web hosting or shared Python process | Suitable only for static frontend or ordinary API work, not the untrusted-media decoder by itself. | Do not colocate FFmpeg processing with API secrets or assume a separate Python process is an OS security boundary. |

No option has been selected, priced, provisioned, or deployed. Choose only after the owner approves Phase 11 and after isolated-worker staging tests.

## Target deployment architecture

- Serve the built frontend from a static host/CDN over HTTPS. Keep only public API origin/configuration in frontend assets; use exact-origin API policy and restrictive CSP.
- Run FastAPI on a private managed container/service behind HTTPS ingress. Store JWT/digest/provider keys in a host secret manager; never in the frontend. Keep production cookies Secure, HttpOnly, `__Host-` scoped, and validate browser CSRF.
- Run video processing in a dedicated non-root container/task, separate from API credentials, on a read-only application filesystem with only a bounded writable scratch mount. Set CPU, memory, ephemeral storage, process/time limits, and termination grace. Deny ingress and allow egress only for DNS, authenticated TLS MongoDB, and any explicitly selected private object store.
- Use a transaction-capable MongoDB replica set. Keep separate API and worker database identities. The worker identity must not read owner incidents, contacts, sessions, or application credentials. Use database transactions for queue counter changes, job state and audit changes.
- Keep upload staging private and encrypted, with generated keys, short retention, active-job-aware cleanup, and deletion tests. Prefer an isolated private object store only if a shared volume is operationally unsuitable; never expose media through public static hosting.
- Run independent cleanup on a scheduler with alerting and a bounded deadline. Verify after worker kill/restart that expired queued/running jobs are terminalized, queue counters reconcile, and only inactive generated files are removed.
- Monitor queue age, worker heartbeat, failure and timeout counts, cleanup age, database readiness, rate limits, and resource saturation. Exclude request contents, media, secrets, contact details, and raw identifiers from telemetry.
- Define encrypted backups and tested restore/deletion procedures for database metadata. Short-lived raw media should not be backed up unless an explicit retention purpose is approved.
- Pin Python/Node dependencies, OS packages, FFmpeg/FFprobe and model artifacts independently. Build reproducibly and scan the final image. Define rollback to a video-disabled application configuration.

## Local handoff

Continue Phase 10 from `feature/phase-10-product-integration` in `D:\TrustGate-AI-Phase10`. Use `scripts/dev.ps1` for local API/worker/database commands and the checked-in `frontend/package-lock.json`. Keep video disabled by default. Phase 11 requires a separate explicit assignment; do not deploy from this plan.
