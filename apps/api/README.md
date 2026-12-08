# Dwani Cloud API — v1 foundation

This directory defines the first cloud-backend contract for Dwani. It is an additive service boundary: the Windows/Android clients and existing local ASR providers remain usable when the cloud API is unavailable.

## Architecture

```
Windows / Android client
  ├─ captures audio locally
  ├─ requests a short-lived authenticated API call
  └─ receives transcript + processing metadata
          |
          v
Dwani API (stateless)
  ├─ validates JWT issuer/audience and user identity
  ├─ enforces request size, duration, rate and usage limits
  ├─ routes ASR through a replaceable provider interface
  ├─ applies cleanup only after ASR and validates output
  └─ records usage metadata (never raw audio by default)
          |
          +── PostgreSQL: users + usage events
          +── ASR provider: self-hosted or commercial
          +── optional temporary object storage (not enabled in v1)
```

## Decisions for this foundation

- **Cloud-first, local-compatible:** cloud processing is an additional route; it does not replace local Whisper/IndicConformer.
- **Provider-neutral:** API contracts do not expose Sarvam or any model vendor to clients. Provider selection stays server-side.
- **No audio retention by default:** audio is streamed to the selected ASR provider where possible. The v1 schema stores usage metadata only, not audio or transcript text.
- **No provider secrets in clients:** API keys and model credentials exist only in server-side secret configuration.
- **Metering is metadata-only:** record user, provider, language, duration, outcome and request ID. Do not log audio, transcript, bearer tokens or API keys.
- **Identity-provider neutral:** the API accepts a JWT issued by a configured trusted issuer. Selecting and wiring an identity provider is a separate implementation step; do not invent a local password flow or ship an insecure placeholder.
- **Fail closed:** missing auth configuration, database connectivity or usage-limit configuration must not silently make protected routes public.

## API contract

See [openapi.yaml](./openapi.yaml). Initial endpoints:

- `GET /health/live` — process liveness; no dependencies.
- `GET /health/ready` — readiness; must include database connectivity once the runtime adapter is implemented.
- `POST /v1/transcriptions` — authenticated audio transcription contract.
- `GET /v1/usage/me` — authenticated usage summary.

The OpenAPI file is a contract, not a claim that these routes are already deployed.

## Database

Apply migrations in lexical order from [migrations/](./migrations/). The first migration creates:

- `users`: internal user ID mapped to a trusted external identity subject.
- `usage_events`: append-only request-level usage metadata with idempotent request IDs.

No audio, transcript, refresh token, password, API key or payment-card data is stored by this schema.

## Local PostgreSQL for development

From this directory:

```sh
docker compose up -d db
```

Copy `.env.example` to `.env` for the future API runtime. Never commit real secrets. The compose database is for local development only; production must use managed/private PostgreSQL, TLS, backups and a least-privilege application role.

## Before production

1. Implement the Node API runtime and PostgreSQL adapter.
2. Select and configure a JWT issuer (issuer + audience allowlist, JWKS verification, expiry checks).
3. Add per-user and per-IP rate limits plus plan/usage enforcement.
4. Implement a provider adapter and benchmark Telugu/Tenglish against a consented evaluation set.
5. Stream audio with strict byte/duration limits; do not write temporary audio to persistent storage unless the user explicitly opts in.
6. Add request tracing and cost attribution without logging personal audio/transcripts.
7. Add deployment, migrations, backup/restore, monitoring and security tests.

## Status

This is the API/database foundation contract only. No API server, identity provider, ASR cloud worker, production database, billing system or deployment has been implemented by this change.
