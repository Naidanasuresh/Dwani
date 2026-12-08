-- Dwani API v1: metadata-only persistence.
-- Audio and transcript content must not be written to these tables.

CREATE TABLE IF NOT EXISTS users (
    id UUID PRIMARY KEY,
    auth_issuer TEXT NOT NULL,
    auth_subject TEXT NOT NULL,
    cloud_audio_consent_at TIMESTAMPTZ,
    cloud_audio_consent_version TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (auth_issuer, auth_subject)
);

CREATE TABLE IF NOT EXISTS usage_events (
    id UUID PRIMARY KEY,
    request_id UUID NOT NULL UNIQUE,
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    provider TEXT NOT NULL,
    language_code TEXT NOT NULL,
    audio_duration_ms BIGINT NOT NULL CHECK (audio_duration_ms >= 0),
    processing_duration_ms BIGINT NOT NULL CHECK (processing_duration_ms >= 0),
    outcome TEXT NOT NULL CHECK (outcome IN ('succeeded', 'failed')),
    estimated_cost_microusd BIGINT CHECK (
        estimated_cost_microusd IS NULL OR estimated_cost_microusd >= 0
    ),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS usage_events_user_created_idx
    ON usage_events (user_id, created_at DESC);

CREATE INDEX IF NOT EXISTS usage_events_created_idx
    ON usage_events (created_at DESC);

-- Application DB role should receive only the minimum required privileges.
-- Do not grant schema ownership or superuser access to the runtime role.


-- Additive migration safety for databases created before cloud-consent fields.
ALTER TABLE users
    ADD COLUMN IF NOT EXISTS cloud_audio_consent_at TIMESTAMPTZ;
ALTER TABLE users
    ADD COLUMN IF NOT EXISTS cloud_audio_consent_version TEXT;

-- One rolling minute bucket per user; the row is reused rather than creating
-- an unbounded row for every request window.
CREATE TABLE IF NOT EXISTS api_rate_limits (
    user_id UUID PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    window_start TIMESTAMPTZ NOT NULL,
    request_count INTEGER NOT NULL CHECK (request_count >= 1)
);

CREATE TABLE IF NOT EXISTS cloud_audio_consent_events (
    id UUID PRIMARY KEY,
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    accepted BOOLEAN NOT NULL,
    disclosure_version TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS cloud_audio_consent_events_user_created_idx
    ON cloud_audio_consent_events (user_id, created_at DESC);
