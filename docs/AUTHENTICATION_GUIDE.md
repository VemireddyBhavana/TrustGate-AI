# Authentication guide

Open `http://127.0.0.1:5173/register` after starting the local database, API, and frontend. Register with an `example.com`, `example.net`, or `example.org` login identifier. Use a private passphrase of 15–128 characters, up to 512 UTF-8 bytes. Registering creates an actual local MongoDB account. The profile labels email ownership unverified.

| Concept | What it means and how TrustGate AI applies it |
| --- | --- |
| Authentication | Establishes who is using the app. Registration creates credentials and login verifies them. |
| Authorization | Decides which account or action a signed-in person can access. The API derives the owner from the verified session and includes that ID in private database queries. |
| Registration | The browser gets a short-lived CSRF challenge, then submits validated demo account details. The server hashes the password and writes the user and audit record together. |
| Login | The server verifies the password, opens a revocable session, and gives the browser cookies. Unknown or incorrect credentials receive the same login error. |
| Password hashing | Creates a one-way fingerprint for checking a password. Encryption has a key that can recover the original. The application can verify the password against its hash and has no recovery key for it. |
| Argon2id | A password hashing function designed to make each guess consume memory and time. TrustGate AI uses 19 MiB, two iterations, one lane and two simultaneous operations per API process. A successful login can upgrade an older hash. [OWASP password storage guidance](https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html) |
| Salt | Random bytes added to each password hash by the Argon2id library. Even identical passwords produce different stored hashes. |
| JWT access token | A short-lived signed credential. Use it for API requests while it and the stored session are valid. JWT claims are readable, so the access token includes identifiers and timestamps without profile information. Its configured default lifetime is ten minutes. [JWT best current practices](https://www.rfc-editor.org/rfc/rfc8725.html) |
| Refresh token | A random credential that lets the browser obtain another access token during a seven-day session. MongoDB stores keyed digests and the browser receives the original credential in an HttpOnly cookie. |
| Rotation | Each successful refresh replaces the old credential and keeps a bounded record of its digest. Chrome serializes browser updates across tabs with Web Locks, and the client shares a single refresh request within one tab. |
| Replay | Submitting a previously consumed refresh credential again. If it matches trusted session history and passes the CSRF check, the API revokes that session and records the event. |
| Revocation | The server marks a session invalid. Even a correctly signed, unexpired access token fails once its stored session is revoked. |
| Cookies | Browser-managed values sent to the application origin. Credential cookies are Secure, SameSite Strict and HttpOnly. The CSRF cookie is readable so the frontend can submit it in a request header. The loopback workflow was verified in Chrome. [MDN cookie reference](https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/Set-Cookie) |
| CSRF | An unwanted action sent through a signed-in browser. TrustGate AI checks the exact Origin and a CSRF header matched to either the anonymous challenge cookie or the stored session digest. |
| CORS | Controls which origins can read API responses from JavaScript. The Vite proxy uses the same origin by default. Any separate allowed origin must be explicitly configured, and write requests still pass CSRF checks. |
| Brute force and rate limits | Brute force means trying many credentials. MongoDB counters limit repeated requests within short windows. The browser gets `429` and `Retry-After` when a limit applies. |
| Broken access control | A user can see or change another user's private record if an ownership check is missing. The owner comes from authenticated state, and session revocation checks the stored owner and session ID together. |
| Audit logging | Records a security event, its result, and safe reference IDs. Critical account and session changes commit together with their audit events. Ordinary MongoDB audit rows are protected by database access controls and retention. |
| Recent reauthentication | Proving that you still know your password after sign-in. A successful password check establishes a five-minute window bound to that exact session. Account closure uses this check. |

## Registration

```mermaid
sequenceDiagram
    participant Browser
    participant API as FastAPI
    participant DB as MongoDB
    Browser->>API: GET CSRF challenge
    API-->>Browser: Challenge and scoped cookie
    Browser->>API: POST validated demo account details
    API->>API: Match Origin and CSRF, hash with Argon2id
    API->>DB: Transaction inserts account and audit event
    API-->>Browser: Registration accepted
```

## Login

```mermaid
sequenceDiagram
    participant Browser
    participant API as FastAPI
    participant DB as MongoDB
    Browser->>API: POST login with challenge
    API->>DB: Apply limits and find normalized account
    API->>API: Check Argon2id hash or dummy hash
    API->>DB: Transaction creates session and audits login
    API-->>Browser: Profile and Secure session cookies
```

## Access-token validation

```mermaid
flowchart TD
    Start[Protected request] --> Verify{JWT signature and required claims valid}
    Verify -->|Yes| Session{Current session and active owner found}
    Verify -->|No| Reject[Return HTTP 401]
    Session -->|Yes| Owner[Resolve authenticated owner]
    Session -->|No| Reject
```

## Refresh-token rotation

```mermaid
sequenceDiagram
    participant Browser
    participant API as FastAPI
    participant DB as MongoDB
    Browser->>API: POST refresh with CSRF header
    API->>DB: Begin session transaction and match digest
    alt Current credential
        API->>DB: Replace digest and audit rotation
        API-->>Browser: Updated cookies
    else Previously consumed credential
        API->>DB: Revoke session and audit replay
        API-->>Browser: HTTP 401
    end
```

## Logout and revocation

```mermaid
sequenceDiagram
    participant Browser
    participant API as FastAPI
    participant DB as MongoDB
    Browser->>API: POST logout with Origin and CSRF
    API->>DB: Revoke current session and record logout
    API-->>Browser: Clear session cookies
    Browser->>API: Later protected request
    API-->>Browser: HTTP 401 when session is revoked
```

## Authorization

```mermaid
flowchart TD
    Account[Verified server-side identity] --> Scope[Bind query to verified owner ID]
    Scope --> Match{Record belongs to that owner}
    Match -->|Yes| Respond[Return safe profile fields or authorized result]
    Match -->|No| Deny[Deny private record access]
```
