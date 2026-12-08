"""PostgreSQL access for the Dwani API.

Only identity mappings and aggregate usage metadata are persisted here.
Audio bytes and transcript text must never be passed to this module.
"""
from __future__ import annotations

import os
import uuid
from datetime import date, datetime, timezone
from typing import Any

import asyncpg


class Database:
    def __init__(self) -> None:
        self.pool: asyncpg.Pool | None = None

    async def connect(self) -> None:
        dsn = os.getenv("DATABASE_URL", "").strip()
        if not dsn:
            raise RuntimeError("DATABASE_URL is not configured")

        ssl_value = os.getenv("DATABASE_SSL", "false").strip().lower()
        ssl: bool | str = ssl_value in {"1", "true", "yes", "require"}
        self.pool = await asyncpg.create_pool(
            dsn=dsn,
            min_size=1,
            max_size=int(os.getenv("DATABASE_POOL_MAX", "10")),
            command_timeout=5,
            timeout=5,
            ssl=ssl,
        )

    async def close(self) -> None:
        if self.pool is not None:
            await self.pool.close()
            self.pool = None

    async def ping(self) -> bool:
        if self.pool is None:
            return False
        async with self.pool.acquire() as connection:
            await connection.fetchval("SELECT 1")
        return True

    async def ensure_user(self, issuer: str, subject: str) -> uuid.UUID:
        if self.pool is None:
            raise RuntimeError("Database is unavailable")
        user_id = uuid.uuid4()
        async with self.pool.acquire() as connection:
            await connection.execute(
                """
                INSERT INTO users (id, auth_issuer, auth_subject)
                VALUES ($1, $2, $3)
                ON CONFLICT (auth_issuer, auth_subject) DO NOTHING
                """,
                user_id,
                issuer,
                subject,
            )
            existing_id = await connection.fetchval(
                """
                SELECT id FROM users
                WHERE auth_issuer = $1 AND auth_subject = $2
                """,
                issuer,
                subject,
            )
        if existing_id is None:
            raise RuntimeError("Unable to resolve authenticated user")
        return existing_id

    async def get_cloud_audio_consent(self, user_id: uuid.UUID) -> dict[str, Any]:
        if self.pool is None:
            raise RuntimeError("Database is unavailable")
        async with self.pool.acquire() as connection:
            row = await connection.fetchrow(
                """
                SELECT cloud_audio_consent_at, cloud_audio_consent_version
                FROM users WHERE id = $1
                """,
                user_id,
            )
        if row is None:
            raise RuntimeError("Authenticated user record was not found")
        return {
            "accepted": row["cloud_audio_consent_at"] is not None,
            "disclosureVersion": row["cloud_audio_consent_version"],
            "consentedAt": row["cloud_audio_consent_at"],
        }

    async def set_cloud_audio_consent(
        self,
        user_id: uuid.UUID,
        accepted: bool,
        disclosure_version: str | None,
    ) -> dict[str, Any]:
        if self.pool is None:
            raise RuntimeError("Database is unavailable")
        async with self.pool.acquire() as connection:
            async with connection.transaction():
                current_version = await connection.fetchval(
                    "SELECT cloud_audio_consent_version FROM users WHERE id = $1",
                    user_id,
                )
                row = await connection.fetchrow(
                    """
                    UPDATE users
                    SET cloud_audio_consent_at = CASE WHEN $2 THEN NOW() ELSE NULL END,
                        cloud_audio_consent_version = CASE WHEN $2 THEN $3 ELSE NULL END
                    WHERE id = $1
                    RETURNING cloud_audio_consent_at, cloud_audio_consent_version
                    """,
                    user_id,
                    accepted,
                    disclosure_version,
                )
                if row is None:
                    raise RuntimeError("Authenticated user record was not found")
                event_version = disclosure_version if accepted else current_version
                await connection.execute(
                    """
                    INSERT INTO cloud_audio_consent_events (
                        id, user_id, accepted, disclosure_version
                    ) VALUES ($1, $2, $3, $4)
                    """,
                    uuid.uuid4(),
                    user_id,
                    accepted,
                    event_version,
                )
        return {
            "accepted": row["cloud_audio_consent_at"] is not None,
            "disclosureVersion": row["cloud_audio_consent_version"],
            "consentedAt": row["cloud_audio_consent_at"],
        }

    async def consume_user_rate_limit(self, user_id: uuid.UUID) -> int:
        if self.pool is None:
            raise RuntimeError("Database is unavailable")
        window_start = datetime.now(timezone.utc).replace(second=0, microsecond=0)
        async with self.pool.acquire() as connection:
            count = await connection.fetchval(
                """
                INSERT INTO api_rate_limits (user_id, window_start, request_count)
                VALUES ($1, $2, 1)
                ON CONFLICT (user_id) DO UPDATE SET
                    window_start = EXCLUDED.window_start,
                    request_count = CASE
                        WHEN api_rate_limits.window_start = EXCLUDED.window_start
                        THEN api_rate_limits.request_count + 1
                        ELSE 1
                    END
                RETURNING request_count
                """,
                user_id,
                window_start,
            )
        return int(count)

    async def record_usage_event(
        self,
        request_id: uuid.UUID,
        user_id: uuid.UUID,
        provider: str,
        language_code: str,
        audio_duration_ms: int,
        processing_duration_ms: int,
        outcome: str,
    ) -> None:
        if self.pool is None:
            raise RuntimeError("Database is unavailable")
        async with self.pool.acquire() as connection:
            await connection.execute(
                """
                INSERT INTO usage_events (
                    id, request_id, user_id, provider, language_code,
                    audio_duration_ms, processing_duration_ms, outcome
                )
                VALUES ($1, $2, $3, $4, $5, $6, $7, $8)
                ON CONFLICT (request_id) DO NOTHING
                """,
                uuid.uuid4(),
                request_id,
                user_id,
                provider,
                language_code,
                audio_duration_ms,
                processing_duration_ms,
                outcome,
            )

    async def update_usage_event(
        self,
        request_id: uuid.UUID,
        language_code: str,
        processing_duration_ms: int,
        outcome: str,
    ) -> None:
        if self.pool is None:
            raise RuntimeError("Database is unavailable")
        async with self.pool.acquire() as connection:
            await connection.execute(
                """
                UPDATE usage_events
                SET language_code = $2,
                    processing_duration_ms = $3,
                    outcome = $4
                WHERE request_id = $1
                """,
                request_id,
                language_code,
                processing_duration_ms,
                outcome,
            )

    async def usage_summary(
        self, user_id: uuid.UUID, period_start: date, period_end: date
    ) -> dict[str, Any]:
        if self.pool is None:
            raise RuntimeError("Database is unavailable")
        async with self.pool.acquire() as connection:
            row = await connection.fetchrow(
                """
                SELECT
                    COUNT(*)::BIGINT AS request_count,
                    COALESCE(SUM(audio_duration_ms), 0)::BIGINT AS audio_duration_ms,
                    CASE
                        WHEN COUNT(estimated_cost_microusd) = 0 THEN NULL
                        ELSE SUM(estimated_cost_microusd)::BIGINT
                    END AS estimated_cost_microusd
                FROM usage_events
                WHERE user_id = $1
                  AND created_at >= $2::date
                  AND created_at < ($3::date + INTERVAL '1 day')
                """,
                user_id,
                period_start,
                period_end,
            )
        return {
            "periodStart": period_start.isoformat(),
            "periodEnd": period_end.isoformat(),
            "requestCount": row["request_count"],
            "audioDurationMs": row["audio_duration_ms"],
            "estimatedCostMicrousd": row["estimated_cost_microusd"],
        }


database = Database()
