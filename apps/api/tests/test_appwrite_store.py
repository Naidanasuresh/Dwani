from __future__ import annotations

import unittest
import uuid
from datetime import date
from unittest.mock import AsyncMock

from db import AppwriteError, Database


class AppwriteStoreTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.db = Database()
        self.db.client = object()
        self.db.database_id = "dwani-main"

    async def test_profile_creation_is_idempotent(self):
        self.db._request = AsyncMock(side_effect=[
            AppwriteError(404, "missing"),
            {"$id": "appwrite-user-1"},
        ])
        result = await self.db.ensure_user("appwrite-user-1")
        self.assertEqual(result, "appwrite-user-1")
        self.assertEqual(self.db._request.await_count, 2)
        create_call = self.db._request.await_args_list[1]
        self.assertEqual(create_call.args[0], "POST")
        self.assertTrue(create_call.args[1].endswith("/tables/user_profiles/rows"))
        self.assertEqual(create_call.kwargs["json_body"]["rowId"], "appwrite-user-1")
        self.assertEqual(create_call.kwargs["json_body"]["data"]["created_at"][-1], "Z")

    async def test_rate_limit_initial_row_then_atomic_increment(self):
        self.db._request = AsyncMock(side_effect=[
            {"request_count": 1},
            AppwriteError(409, "already exists"),
            {"request_count": 2},
        ])
        self.assertEqual(await self.db.consume_user_rate_limit("user-1"), 1)
        self.assertEqual(await self.db.consume_user_rate_limit("user-1"), 2)
        increment = self.db._request.await_args_list[2]
        self.assertEqual(increment.args[0], "PATCH")
        self.assertIn("/request_count/increment", increment.args[1])
        self.assertEqual(increment.kwargs["json_body"], {"value": 1})

    async def test_usage_summary_preserves_api_contract(self):
        self.db._request = AsyncMock(return_value={
            "rows": [
                {"audio_duration_ms": 1000, "estimated_cost_microusd": None},
                {"audio_duration_ms": 2500, "estimated_cost_microusd": None},
            ]
        })
        result = await self.db.usage_summary(
            "appwrite-user-1", date(2026, 12, 1), date(2026, 12, 8)
        )
        self.assertEqual(result, {
            "periodStart": "2026-12-01",
            "periodEnd": "2026-12-08",
            "requestCount": 2,
            "audioDurationMs": 3500,
            "estimatedCostMicrousd": None,
        })
        call = self.db._request.await_args
        self.assertEqual(call.args[0], "GET")
        self.assertEqual(call.kwargs["params"][0][0], "queries[]")

    async def test_usage_event_payload_contains_metadata_only(self):
        self.db._request = AsyncMock(return_value={})
        request_id = uuid.uuid4()
        await self.db.record_usage_event(
            request_id, "appwrite-user-1", "sarvam_saaras_v4", "te-IN", 1000, 500, "failed"
        )
        data = self.db._request.await_args.kwargs["json_body"]["data"]
        self.assertEqual(data["request_id"], str(request_id))
        self.assertNotIn("audio", data)
        self.assertNotIn("transcript", data)


if __name__ == "__main__":
    unittest.main()
