# Dwani Cloud API — v1 foundation

This is a separate cloud service boundary. It is additive: Windows/Android clients and existing local ASR providers remain usable when the cloud API is unavailable.

## Architecture

```
Windows / Android client
  ├─ captures audio locally
  ├─ authenticates to Dwani API with an OIDC access token
  └─ receives transcript + processing metadata
          |
          v
Dwani API (FastAPI, stateless)
  ├─ verifies JWT signature, issuer, audience and expiry via JWKS
  ├─ maps external identity to internal user ID
  ├─ serves usage summaries from PostgreSQL
  ├─ routes ASR through a replaceable server-side provider (Saaras v4 adapter)
  └─ records usage and consent metadata (never raw audio by default)
          |
          +── PostgreSQL: users, usage, consent audit, rate limits
          +── Sarvam Saaras v4 (feature-flagged and compliance-gated)
```

## Current runtime

- `GET /health/live` — process liveness; independent of dependencies.
- `GET /health/ready` — checks PostgreSQL connectivity.
- `GET /v1/usage/me` — JWT-protected usage summary.
- `GET /v1/privacy/cloud-audio-consent` and `PUT /v1/privacy/cloud-audio-consent` — read, grant or revoke per-user cloud audio consent.
- `POST /v1/transcriptions` — authenticated, consent-gated, feature-flagged Saaras v4 REST transcription for PCM WAV clips up to 30 seconds.
- `GET /` — service identity.

Authentication fails closed if issuer, audience or HTTPS JWKS URL is missing. Only RS256 and ES256 JWT signatures are accepted. Token verification checks signature, issuer, audience, expiry and required claims. API logs do not include bearer tokens, audio or transcript text.

Cloud ASR is disabled by default. The route requires `CLOUD_ASR_ENABLED=true`, `SARVAM_API_KEY`, and two additional explicit gates: `SARVAM_END_USER_TERMS_APPROVED=true` and `SARVAM_EPHEMERAL_RETENTION_CONFIRMED=true`. Never put the provider key in a desktop/mobile client.

**Important provider contract check:** Sarvam's current Terms allow commercial product development subject to product-specific terms, but also restrict hosted-service/API redistribution and B2B2C use unless permitted by those terms. Before Dwani serves end users through Sarvam, confirm in writing that the planned voice-typing SaaS use is permitted and bind Dwani's user terms appropriately. Do not set the approval flag based only on the public API price.

**Retention check:** Sarvam's Trust Center says retention is configurable and an ephemeral mode is available, but this is an account/contract setting—not a request parameter set by this adapter. Confirm ephemeral processing/no audio retention for the actual Sarvam account and plan before setting `SARVAM_EPHEMERAL_RETENTION_CONFIRMED=true`.

The API also requires a stored per-user consent record created by an explicit client action using the privacy endpoint. Grant and revoke actions are kept in an append-only consent audit table; revocation blocks subsequent cloud transcription requests. The API enforces a per-user requests-per-minute limit using PostgreSQL and rejects uploads above the configured byte limit or the provider's 30-second REST duration cap. The current per-user RPM limit is a guardrail, not a free-tier monthly quota.

The initial provider is Sarvam Saaras v4 because the existing Dwani desktop code already integrates Saaras and the provider offers explicit Telugu/Indic language codes, automatic language detection, transliteration and code-mixed output. The adapter maps Dwani modes such as `tenglish` to Telugu + transliteration, matching the existing desktop integration. The provider remains replaceable.

**Audio handling:** FastAPI temporarily spools multipart uploads while parsing; the API closes the upload immediately after reading the bounded file into memory. It sends the bytes to Sarvam only when cloud ASR is enabled. Dwani does not write the audio to its persistent database or application storage. Do not enable cloud ASR for users until (1) the client clearly explains that audio leaves the device and obtains the user's explicit consent, (2) Sarvam's product-specific terms permit Dwani's end-user SaaS use, and (3) the account's ephemeral-retention setting is confirmed.

Sarvam's public pay-as-you-go STT rate is currently listed at ₹0.49/minute, billed per second; plans list different rates. Pricing is not hard-coded into Dwani usage records, because the account plan and provider billing may differ. Check the [current Sarvam pricing and rate limits](https://docs.sarvam.ai/api/getting-started/pricing) before setting Dwani subscription prices.

## Local development

Requirements: Python 3.11+ and Docker.

1. Start PostgreSQL from this directory:

   ```sh
   docker compose up -d db
   ```

2. Create and activate a virtual environment:

   ```sh
   python -m venv .venv
   # Windows PowerShell: .venv\\Scripts\\Activate.ps1
   # macOS/Linux: source .venv/bin/activate
   ```

3. Install pinned dependencies:

   ```sh
   pip install -r requirements.txt
   ```

4. Copy `.env.example` to `.env` and set local values. Export variables in your shell; the API does not silently load dotenv files.

5. Apply the schema:

   ```sh
   psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f migrations/001_initial_schema.sql
   ```

6. Start the API:

   ```sh
   uvicorn main:app --host 127.0.0.1 --port 8787
   ```

7. Verify liveness and readiness:

   ```sh
   curl http://127.0.0.1:8787/health/live
   curl -i http://127.0.0.1:8787/health/ready
   ```

Swagger docs are disabled by default. Set `API_DOCS_ENABLED=true` only in a trusted development environment.

## Privacy and cost decisions

- `users`: external identity mapping and current cloud-audio consent state.
- `cloud_audio_consent_events`: append-only consent grant/revocation history.
- `usage_events`: idempotent request-level provider, language, duration and outcome metadata.
- `api_rate_limits`: one rolling-minute request counter per user.
- No audio or transcript columns in the initial database schema.
- No provider secrets in desktop/mobile clients.
- Usage events store user, provider, language, duration, outcome and estimated cost metadata.
- Do not log audio, transcript, bearer tokens or provider API keys.
- Do not retain recordings by default.
- Provider choice remains server-side and replaceable.

## Before production

1. Select the production OIDC identity provider and configure exact issuer, audience and JWKS URL.
2. Obtain Sarvam's written product-specific confirmation for Dwani's B2C/SaaS distribution model and confirm ephemeral retention in the actual account/plan.
3. Add plan-level daily/monthly usage quotas and per-IP edge rate limits; the current per-user RPM limit is only a first guardrail.
4. Benchmark Telugu/Tenglish, Indian English and other supported languages against local IndicConformer/Whisper and alternative providers using a consented evaluation set.
5. Add production cost reconciliation from provider billing data; current usage events store durations and outcomes, not invented cost estimates.
6. Add deployment, backups, monitoring, alerting and security tests.
7. Configure HTTPS, private PostgreSQL networking, TLS, least-privilege DB role and secret management.
8. Add explicit cloud-processing disclosure and consent controls to Windows/Android before enabling the feature for users.

## Scope note

Health, authenticated usage, JWT verification, PostgreSQL persistence, per-user RPM limiting and the feature-flagged Saaras v4 REST adapter are implemented. Cloud ASR remains disabled by default. Translation, AI cleanup, plan-level quotas, subscription billing and production deployment are not implemented.
