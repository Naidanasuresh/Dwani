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
  ├─ routes ASR through a replaceable server-side provider (next milestone)
  └─ records usage metadata (never raw audio by default)
          |
          +── PostgreSQL: users + usage events
          +── ASR provider: self-hosted or commercial (not wired yet)
```

## Current runtime

- `GET /health/live` — process liveness; independent of dependencies.
- `GET /health/ready` — checks PostgreSQL connectivity.
- `GET /v1/usage/me` — JWT-protected usage summary.
- `POST /v1/transcriptions` — authenticated placeholder returns `503 ASR_PROVIDER_NOT_CONFIGURED` until a provider is wired.
- `GET /` — service identity.

Authentication fails closed if issuer, audience or JWKS URL is missing. Only RS256 and ES256 JWT signatures are accepted. Token verification checks signature, issuer, audience, expiry and required claims. API logs do not include bearer tokens, audio or transcript text.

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

- No audio or transcript columns in the initial database schema.
- No provider secrets in desktop/mobile clients.
- Usage events store user, provider, language, duration, outcome and estimated cost metadata.
- Do not log audio, transcript, bearer tokens or provider API keys.
- Do not retain recordings by default.
- Provider choice remains server-side and replaceable.

## Before production

1. Select an OIDC identity provider and configure exact issuer, audience and JWKS URL.
2. Add per-user/per-IP rate limits and plan/usage enforcement.
3. Implement a provider adapter with strict upload byte/duration limits and no persistent audio storage by default.
4. Benchmark Telugu/Tenglish, Indian English and other supported languages using a consented evaluation set.
5. Add request tracing, cost attribution, deployment, backups, monitoring and security tests.
6. Configure HTTPS, private PostgreSQL networking, TLS, least-privilege DB role and secret management.

## Scope note

The health and authenticated usage routes are implemented. Cloud ASR, audio upload, translation, subscription billing and deployment are not implemented yet. The transcription route intentionally returns a clear 503 rather than pretending to transcribe audio.
