# Optional Gemini explanation setup

Firebase Authentication provides account sign-in, verification, and password-reset emails. It does not provide TrustGate-specific notifications. See FIREBASE_AUTH_SETUP.md and EMAIL_DELIVERY_GUIDE.md for current account-email behavior and limits.

Gemini is an optional explanation provider. It does not decide whether a simulated payment can proceed, and its output cannot override the rule-based application decision. A user must give explicit consent for each provider request. The server sends only minimized findings and a redacted, predefined question topic.

## Configure privately

1. Review Google model availability, data terms, and usage limits for your project. Do not activate paid billing for local verification.
2. If you choose to use a key, place it only in the ignored backend/.env file. Do not paste keys in chat or commit them.

    ENABLE_GEMINI=true
    GEMINI_API_KEY=your-google-ai-studio-key
    GEMINI_MODEL=gemini-3.5-flash-lite
    GEMINI_TIMEOUT_SECONDS=12
    GEMINI_REQUEST_LIMIT=5

3. Restart FastAPI with the existing scripts/dev.ps1 Backend workflow while preserving TRUSTGATE_AUTH_DIR.
4. Sign in, open AI Security Assistant, select a synthetic saved finding, explicitly consent for that request, and verify the visible response labels it as Gemini-generated. A provider error or malformed answer must use the local guidance path.
5. Leave ENABLE_GEMINI=false when the feature is not needed.

The backend keeps this key server-side. Do not use real payment credentials, private message contents, or sensitive personal data in a provider request. The local decision engine remains authoritative; Gemini text cannot create, approve, or complete any payment action.

Regression mocks do not prove real provider availability, model quality, mailbox delivery, or language accuracy. Record only observed provider responses and keep unavailable or unsupported states explicit.