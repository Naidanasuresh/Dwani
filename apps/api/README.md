# Dwani Cloud API — v1 (Appwrite adapter)

This cloud service is additive. Windows/Android clients and existing local ASR providers remain usable when the cloud API is unavailable.

## Architecture

```
Windows / Android client
  ├─ signs in directly with Appwrite Auth
  ├─ requests a short-lived Account.createJWT() token
  └─ sends Authorization: Bearer <Appwrite JWT> to Dwani
          |
          v
Dwani API (FastAPI)
  ├─ validates the token by calling Appwrite GET /account with X-Appwrite-JWT
  ├─ uses the returned Appwrite $id as the stable Dwani user ID
  ├─ uses a server-only Appwrite API key for metadata TablesDB operations
  └─ routes cloud ASR through the replaceable Saaras v4 provider adapter
          |
          +── Appwrite TablesDB: user profiles, usage, consent audit, rate limits
          +── Sarvam Saaras v4 (disabled by default; compliance gated)
```

Appwrite validates the user's JWT, including its project/session validity and expiry. Dwani does not decode unverified client claims. The server-side API key is used only for trusted metadata persistence and must never be shipped in a Windows or Android client.

## Appwrite setup

Project: `dwani` (Singapore). Database: `dwani-main`.

Required tables and columns are provisioned in the Appwrite project:
- `user_profiles`: `cloud_audio_consent_at`, `cloud_audio_consent_version`, `created_at`. Row ID is the Appwrite user ID.
- `usage_events`: `request_id`, `user_id`, `provider`, `language_code`, `audio_duration_ms`, `processing_duration_ms`, `outcome`, optional `estimated_cost_microusd`, `created_at`.
- `api_rate_limits`: `window_start`, `request_count`. A deterministic row per user/minute plus Appwrite atomic increment protects the per-user RPM guard.
- `cloud_audio_consent_events`: `user_id`, `accepted`, optional `disclosure_version`, `created_at`.

Create a project API key in the Appwrite Console and grant only these scopes: `databases.read` (readiness check), `rows.read`, and `rows.write`. Do not grant `users.write`, `keys.write`, or unrelated service scopes. Keep it in the deployment secret manager as `APPWRITE_API_KEY`; never commit it or share it with clients. The API key is intentionally not created by this PR.

## Configuration

Copy `.env.example` to `.env` and set:
- `APPWRITE_ENDPOINT=https://sgp.cloud.appwrite.io/v1`
- `APPWRITE_PROJECT_ID=dwani`
- `APPWRITE_DATABASE_ID=dwani-main`
- `APPWRITE_API_KEY` (server secret; required for persistence)

Client apps must first create an Appwrite session and then call `Account.createJWT()`. Send the returned short-lived JWT as `Authorization: Bearer <jwt>`. Do not send the Appwrite API key from clients. Do not substitute an Appwrite session secret or API key for the user JWT.

## API contract (preserved)

- `GET /health/live` — process liveness.
- `GET /health/ready` — checks Appwrite TablesDB connectivity.
- `GET /v1/usage/me` — authenticated usage summary.
- `GET /v1/privacy/cloud-audio-consent` and `PUT /v1/privacy/cloud-audio-consent` — read, grant or revoke consent.
- `POST /v1/transcriptions` — authenticated, consent-gated, feature-flagged Saaras v4 transcription for PCM WAV clips up to 30 seconds.
- `GET /` — service identity.

Response shapes, request field names, provider selection, WAV validation, upload size limits and Sarvam compliance gates remain unchanged.

## Privacy and security

- Audio and transcript content are never written to Appwrite.
- Usage rows contain metadata only: provider, language, durations, outcome and request ID.
- Cloud audio consent is explicit and revocable; grant/revoke actions create append-only audit rows.
- Per-user requests-per-minute counting uses an atomic TablesDB increment operation.
- Appwrite API key remains server-side. User JWT is sent only to Appwrite's Account endpoint for validation.
- API logs must not include bearer tokens, audio, transcript text or provider credentials.
- Cloud ASR remains disabled by default. It additionally requires `SARVAM_API_KEY`, `SARVAM_END_USER_TERMS_APPROVED=true`, `SARVAM_EPHEMERAL_RETENTION_CONFIRMED=true`, and the user's stored consent.
- Do not enable cloud ASR until the client displays clear audio-transmission disclosure and obtains explicit consent, and Sarvam's end-user SaaS terms and ephemeral-retention settings are confirmed for the actual account.

## Local checks

Requirements: Python 3.11+.

```sh
python -m venv .venv
# Windows PowerShell: .venv\\Scripts\\Activate.ps1
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
python -m compileall -q .
python -m unittest discover -s tests -v
uvicorn main:app --host 127.0.0.1 --port 8787
```

The unit tests mock Appwrite HTTP calls; no live Appwrite API key or user data is required to run CI. `GET /health/ready` remains not-ready until the runtime Appwrite key and project configuration are provided.

## Not production-ready yet

- Add Windows/Android Appwrite sign-in/session + createJWT integration and cloud consent UI.
- Confirm the deployed API key has least-privilege row scopes and rotate it through secret management.
- Add a live staging smoke test with a non-production Appwrite project.
- Confirm Appwrite Free tier quotas/limits against expected request volume.
- Add plan-level daily/monthly quotas, per-IP edge rate limiting, backups/monitoring and provider invoice reconciliation.
- Confirm Sarvam's written product-specific SaaS permission and ephemeral retention setting before enabling user traffic.
- Benchmark Telugu/Tenglish and Indian English against the existing local ASR path.

This PR changes only the cloud backend persistence/authentication adapter. Local ASR and existing Windows functionality are untouched.

## Windows desktop client connection

The Windows client uses the public Appwrite project endpoint/project ID and the Dwani API URL. Copy `apps/windows/.env.example` to `apps/windows/.env.local` and set the API URL for the machine running FastAPI. These values are public client configuration; never place `APPWRITE_API_KEY` in this file.

In Appwrite Console, add the desktop WebView origins as Web platforms for the `dwani` project:
- `tauri.localhost` for the packaged Windows Tauri WebView
- `localhost` for the Vite development WebView

The FastAPI service allows only the configured desktop origins through `DWANI_CORS_ORIGINS`. Its default allow-list is `http://localhost:1420,http://tauri.localhost,http://localhost`; override it with a comma-separated list for deployment. Authentication uses a short-lived user JWT in the Authorization header, not cookies.

The Settings screen supports Appwrite sign-in, usage lookup, explicit versioned consent grant and consent revocation. It does not upload audio. Cloud transcription remains a separate future feature and stays disabled until provider compliance and client-side audio controls are completed.

## AI text task gateway (new)

- `POST /v1/text-tasks` — authenticated text task endpoint for `cleanup`, `translate`, `summarize`, `rewrite`, and `format`.
- Requests contain `task`, `text`, optional `sourceLanguage` and `style`; translation additionally requires `targetLanguage`.
- The endpoint requires the user's explicit cloud-processing consent, applies the per-user rate limit, reserves a metadata-only usage event, and routes the request to one configured model.
- Provider URL, API key and model IDs are server-side only. Configure `DWANI_LLM_BASE_URL`, optional `DWANI_LLM_API_KEY`, `DWANI_LLM_PROVIDER`, and `DWANI_LLM_MODEL` in the API deployment environment. Per-task model overrides use `DWANI_LLM_MODEL_CLEANUP`, `DWANI_LLM_MODEL_TRANSLATE`, `DWANI_LLM_MODEL_SUMMARIZE`, `DWANI_LLM_MODEL_REWRITE`, and `DWANI_LLM_MODEL_FORMAT`.
- The adapter uses the OpenAI-compatible `/chat/completions` contract. A self-hosted compatible endpoint can be used; do not expose its credentials to clients.
- Text and prompts are request-scoped only and are not logged or stored. Existing `usage_events` records provider, source language, processing duration and outcome; token/cost accounting needs a future schema extension.
- The initial gateway uses one shared model unless per-task overrides are configured. Model selection must be benchmarked for Telugu/Tenglish quality, latency, commercial license and cost before production traffic.
- Cloud processing consent currently reuses the existing cloud-audio consent record. Before shipping the client integration, update the disclosure UI/text so users clearly understand that transcript text is sent to Dwani's cloud AI service too.

Example request:

```json
{
  "task": "translate",
  "text": "Nenu office ki vellanu",
  "sourceLanguage": "tenglish",
  "targetLanguage": "te-IN"
}
```

Example response:

```json
{
  "requestId": "server-generated-uuid",
  "task": "translate",
  "text": "నేను ఆఫీసుకు వెళ్లాను",
  "provider": "openai_compatible",
  "model": "configured-model-id",
  "processingMs": 420
}
```

Text inference is disabled until a model URL and model ID are configured. It is not enabled for end-user traffic by this code change alone.