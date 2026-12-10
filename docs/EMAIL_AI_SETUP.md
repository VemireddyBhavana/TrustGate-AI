# Resend and Gemini setup

These are optional, server-side integrations for the local TrustGate AI prototype. They do not connect to banks, payment rails, WhatsApp, phone calls, or trusted contacts. Payments remain simulated. Never put provider keys in frontend configuration or commit them.

If a provider key is exposed in chat, source control, logs, or screenshots, revoke it in the provider dashboard and create a replacement. Enter replacement keys only in the ignored `backend/.env` file; never paste them into chat.

## Resend transactional email

1. Create a Resend account. In **API Keys → Create API Key**, choose **Sending access**. Restrict the key to your domain when using a verified domain. Save the key directly in the ignored backend configuration. [Resend API key permissions](https://resend.com/docs/dashboard/api-keys/introduction)
2. For a one-mailbox test, use `onboarding@resend.dev` and the same mailbox you used for Resend. For another authorized mailbox, add a domain you already control under **Domains**, publish the required DNS records, and wait for **Verified**. Use a sender on that domain. Leave click tracking off for verification and reset links. [Test sender restriction](https://resend.com/docs/knowledge-base/403-error-resend-dev-domain) · [Verified domains](https://resend.com/docs/dashboard/domains/introduction)
3. If `backend/.env` does not already exist, copy the template and edit the copy:

   ```powershell
   Set-Location -LiteralPath 'D:\TrustGate AI'
   if (-not (Test-Path -LiteralPath 'backend\.env')) {
       Copy-Item -LiteralPath 'backend\.env.example' -Destination 'backend\.env'
   }
   notepad 'backend\.env'
   ```

4. Set these backend-only values in `backend/.env`:

   ```dotenv
   ENABLE_LIVE_EMAIL=true
   RESEND_API_KEY=re_...
   RESEND_FROM_ADDRESS=security@your-verified-domain.example
   RESEND_FROM_NAME=TrustGate AI
   PUBLIC_APP_URL=http://127.0.0.1:5173
   ```

   Replace the example address with your authorized sender. `PUBLIC_APP_URL` stays on loopback for this setup. Open the email link in a browser on the same computer as TrustGate AI. Reply-to configuration is outside the current adapter.
5. Restart FastAPI with `.\scripts\dev.ps1 Backend`. System Status shows **Configured, not tested** when the flag, key and sender are present. If live email is enabled, sign-in requires a verified address.
6. Register using the authorized mailbox. Open **Emails** in Resend and find the verification subject and time. An accepted send has a provider email ID. `Delivered` means the recipient mail server accepted the message. Check the inbox or spam folder separately. Record failures, bounces and missing inbox evidence as such. [Resend delivery event](https://resend.com/docs/webhooks/emails/delivered)
7. Exercise resend before verification. Open the newest verification link and select the confirmation button. A successful verification sends the welcome email. Reopening the link after consumption should report it unavailable. Use **Forgot password**, open the received link, submit a new password and check that the old password and old sessions no longer work. Verify the separate reset and change notices in the mailbox. For a financial alert, enable it in Profile on the verified account and save an eligible fictional assessment.

The app sends verification, recovery, welcome, password-change and eligible security-alert messages. Security-alert email is optional and requires a verified address and explicit account preference. Its content excludes payment amount and recipient. Recovery and resend endpoints intentionally return generic responses to prevent account enumeration. Tokens are random, purpose-bound, stored as keyed digests, short-lived, single-use, and rate-limited. Password reset and change revoke existing sessions.

If no valid Resend configuration is present, email sends are unavailable and the local app reports that state. Do not claim a message was delivered based only on app or provider acceptance.

## Gemini explanations

1. Sign in to Google AI Studio and open **API keys**. Select or create an authorized project and create a Gemini API key. Confirm the project's available models and active rate limits in AI Studio. Check pricing and data terms before use. For the local verification use synthetic content and an available no-cost tier. Keep billing disabled unless separately approved. [API key setup](https://ai.google.dev/gemini-api/docs/api-key) · [Rate limits](https://ai.google.dev/gemini-api/docs/rate-limits) · [Pricing](https://ai.google.dev/gemini-api/docs/pricing/)
2. Put the key only in the ignored backend `.env` file:

   ```dotenv
   ENABLE_GEMINI=true
   GEMINI_API_KEY=...
   GEMINI_MODEL=gemini-3.5-flash-lite
   GEMINI_TIMEOUT_SECONDS=12
   GEMINI_REQUEST_LIMIT=5
   ```

   Google's model catalog lists `gemini-3.5-flash-lite` as a stable model that supports structured output. It was listed by the configured project and supports `generateContent` in the 2026-12-10 local check. Do not change the model name unless project access or Google documentation changes. [Model catalog](https://ai.google.dev/gemini-api/docs/models) · [Structured output](https://ai.google.dev/gemini-api/docs/structured-output)
3. Restart FastAPI, sign in and open **AI Security Assistant**. Pick a synthetic saved scan or leave **General guidance** selected. Select per-request consent and send a suggested question. The server maps the free-form text to a predefined topic. The provider receives the topic, response-language selection, minimized finding descriptions, and coverage or limitations.
4. Record **Gemini-generated advice** and the selected model only after an actual validated reply. Repeat with message, audio and financial context, and select English, Hindi and Telugu for separate checks. Leave consent unchecked to exercise the local-only path. A provider error, timeout or invalid response uses English local guidance. Financial eligibility and policy remain server-controlled.

The Gemini response language selector requests a language from the model. It does not measure correctness or confirm native-speaker quality. Local guidance is currently English.

## Verification boundaries

### Current verification · 2026-12-10

The owner-authenticated integration endpoint reports configuration presence separately from live evidence. The following is the current local evidence:

- The old Gemini request returned HTTP `400 INVALID_ARGUMENT`, with the sanitized provider message `Unknown name "additional_properties" at 'generation_config.response_schema': Cannot find field.` The Pydantic schema's `additionalProperties: false` was incompatible with the Gemini API schema field set after SDK serialization. The adapter now sends only the supported structured fields and still validates all returned fields locally with `GeneratedExplanation`. It also leaves temperature at the model default, as Google recommends for earlier Gemini 3 models.
- A model-list request returned 68 models and included the configured stable `gemini-3.5-flash-lite` with `generateContent` support. The corrected request returned a non-empty JSON response that passed local schema validation, including a separate successful request after the owner privately rotated the API key. This establishes that the current key is accepted for generation on the configured model and the SDK's default Gemini `generateContent` endpoint is reachable. No `401`, `403`, `404` or `429` was observed; project quota values were not independently inspected.
- The official model page lists no-charge standard free-tier input/output pricing. The owner previously confirmed the AI Studio project is on the no-cost tier with billing disabled. No billing setting or paid resource was changed. Do not infer unlimited quota or validated Hindi/Telugu quality from these checks.
- The failure was caused by the structured request schema, not an unavailable model, network problem or known SDK incompatibility. The project uses the maintained Google GenAI Python SDK (`google-genai`); the response-schema workaround avoids sending the unsupported field.
- On the same day, the live MongoDB test suite initially inherited real Resend settings and logged `email_provider_request_failed` for test fixture addresses; the logs contain no provider acceptance. The owner later reported reviewing Resend activity, but did not provide specific event outcomes; acceptance and delivery for those attempts remain unverified. MongoDB test fixtures now explicitly disable live email and Gemini. The owner confirmed the prior Resend and Gemini keys were revoked/replaced privately after local diagnostic output exposed their values. Never reuse or copy the previous values.
- The earlier authorized Resend connectivity email returned `accepted`, and the owner confirmed receipt in the associated test mailbox; no separate Resend delivery event was collected. The full verification-email and password-recovery workflows are still awaiting owner sign-in and manual link completion. No email was sent during the isolated final regression run.
- Gemini is enabled in the ignored local configuration and FastAPI was restarted after the private key rotation. The local API and database readiness probes returned HTTP `200`. The owner reported signing in to the integrated browser, but a direct check of that exact session still returned to `/login` and `GET /api/v1/dashboard` returned HTTP `401`; authentication was not established. Message, audio, financial, language, consent-declined and prompt-injection scenarios through the authenticated assistant remain pending.

### Interactive verification update · 2026-12-10

- **Resend email verification:** The owner registered in the inspectable Chrome browser using the authorized mailbox with `onboarding@resend.dev`, received the verification email, and completed verification via `/verify-email#token=...`. MongoDB confirmed `users.email_verified = true`, the `email_verification` token marked `consumed`, an active session created, and audit events `account_registered` → `email_verification_requested` → `email_verification_succeeded` → `login_succeeded` → `session_created`. Token expiration, replay rejection (`404`), and resend rate limits were verified in live MongoDB integration tests (`test_email_verification_password_recovery_and_revocation`); interactive mailbox resend throttling and live `/forgot-password` → `/reset-password` email delivery were deferred by the owner.
- **Gemini explanations (`gemini-3.5-flash-lite`):** Confirmed `models/gemini-3.5-flash-lite` access via `client.models.get(...)`. Updated `JsonFormatter` in `backend/app/core/logging.py` to preserve sanitized `providerErrorCategory`, `providerHttpCode`, and `providerStatus` (previously dropped when `gemini.py` logged failures), added explicit output length bounds to `SYSTEM_INSTRUCTION`, and added a logging regression test. Live `GeminiExplanationService.explain()` synthetic calls succeeded (`mode="gemini"`, `financialAuthority="none"`, `paymentSimulationOnly=true`, `1.08–1.92 s`) for message (`en`), audio (`en`), financial (`en`), Hindi (`hi`), Telugu (`te`), general guidance (`en`), and prompt-injection defense (`en`), while declined consent returned `mode="local_only"` and disabled provider returned `mode="rule_fallback"`. Live browser `/ai-assistant?incident=6b1a383946bd21c77a633ba4` returned HTTP `200` with `mode="local_only"` (consent unchecked) and `mode="gemini"` (**Gemini-generated advice**, consent checked).

Keep keys, full message IDs, mailbox addresses, reset/verification links and token values out of shared evidence.
