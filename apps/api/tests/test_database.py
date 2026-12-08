from __future__ import annotations

import os
import uuid
import unittest
from datetime import date
from pathlib import Path

from db import Database


@unittest.skipUnless(os.getenv("DATABASE_URL"), "DATABASE_URL is required for PostgreSQL integration tests")
class DatabaseIntegrationTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.database = Database()
        await self.database.connect()
        assert self.database.pool is not None
        migration = Path(__file__).parents[1] / "migrations" / "001_initial_schema.sql"
        async with self.database.pool.acquire() as connection:
            await connection.execute(migration.read_text(encoding="utf-8"))
        self.issuer = "https://identity.integration-test.invalid/"
        self.subject = f"test-{uuid.uuid4()}"

    async def asyncTearDown(self) -> None:
        if self.database.pool is not None:
            async with self.database.pool.acquire() as connection:
                await connection.execute(
                    """
                    DELETE FROM usage_events
                    WHERE user_id IN (
                        SELECT id FROM users WHERE auth_issuer = $1 AND auth_subject = $2
                    )
                    """,
                    self.issuer,
                    self.subject,
                )
                await connection.execute(
                    "DELETE FROM users WHERE auth_issuer = $1 AND auth_subject = $2",
                    self.issuer,
                    self.subject,
                )
        await self.database.close()

    async def test_identity_is_idempotently_mapped_and_usage_is_aggregated(self) -> None:
        user_id = await self.database.ensure_user(self.issuer, self.subject)
        second_id = await self.database.ensure_user(self.issuer, self.subject)
        self.assertEqual(user_id, second_id)

        initial_consent = await self.database.get_cloud_audio_consent(user_id)
        self.assertFalse(initial_consent["accepted"])
        granted = await self.database.set_cloud_audio_consent(
            user_id, True, "dwani-cloud-audio-v1"
        )
        self.assertTrue(granted["accepted"])
        self.assertEqual(granted["disclosureVersion"], "dwani-cloud-audio-v1")
        revoked = await self.database.set_cloud_audio_consent(user_id, False, None)
        self.assertFalse(revoked["accepted"])
        async with self.database.pool.acquire() as connection:
            consent_events = await connection.fetch(
                """
                SELECT accepted, disclosure_version
                FROM cloud_audio_consent_events
                WHERE user_id = $1
                ORDER BY created_at ASC
                """,
                user_id,
            )
        self.assertEqual(len(consent_events), 2)
        self.assertTrue(consent_events[0]["accepted"])
        self.assertFalse(consent_events[1]["accepted"])
        self.assertEqual(consent_events[1]["disclosure_version"], "dwani-cloud-audio-v1")

        first_count = await self.database.consume_user_rate_limit(user_id)
        second_count = await self.database.consume_user_rate_limit(user_id)
        self.assertEqual(first_count, 1)
        self.assertEqual(second_count, 2)

        request_id = uuid.uuid4()
        await self.database.record_usage_event(
            request_id, user_id, "test-provider", "unknown", 12000, 0, "failed"
        )
        # Request IDs are unique; replaying a meter write must not double-count.
        await self.database.record_usage_event(
            request_id, user_id, "test-provider", "unknown", 12000, 0, "failed"
        )
        await self.database.update_usage_event(request_id, "te-IN", 800, "succeeded")

        async with self.database.pool.acquire() as connection:
            event = await connection.fetchrow(
                "SELECT outcome, processing_duration_ms FROM usage_events WHERE request_id = $1",
                request_id,
            )
        self.assertEqual(event["outcome"], "succeeded")
        self.assertEqual(event["processing_duration_ms"], 800)

        summary = await self.database.usage_summary(
            user_id,
            date.today(),
            date.today(),
        )
        self.assertGreaterEqual(summary["requestCount"], 1)
        self.assertGreaterEqual(summary["audioDurationMs"], 12000)
        # Cost is intentionally null until provider invoice reconciliation is wired.
        self.assertIsNone(summary["estimatedCostMicrousd"])


if __name__ == "__main__":
    unittest.main()
