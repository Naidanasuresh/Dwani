"""Appwrite TablesDB persistence for Dwani's metadata-only cloud API.

Never pass audio bytes or transcript text to this module. The API key is
server-side only; Appwrite user JWTs are validated separately by auth.py.
"""
from __future__ import annotations

import hashlib
import json
import os
import uuid
from datetime import date, datetime, timezone
from typing import Any
from urllib.parse import quote

import httpx


class AppwriteError(RuntimeError):
    def __init__(self, status_code: int, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code


class Database:
    def __init__(self) -> None:
        self.client: httpx.AsyncClient | None = None
        self.endpoint = ""
        self.project_id = ""
        self.database_id = ""

    async def connect(self) -> None:
        self.endpoint = os.getenv("APPWRITE_ENDPOINT", "https://sgp.cloud.appwrite.io/v1").rstrip("/")
        self.project_id = os.getenv("APPWRITE_PROJECT_ID", "").strip()
        self.database_id = os.getenv("APPWRITE_DATABASE_ID", "dwani-main").strip()
        api_key = os.getenv("APPWRITE_API_KEY", "").strip()
        if not self.project_id or not self.database_id or not api_key:
            raise RuntimeError("Appwrite project, database and server API key must be configured")
        self.client = httpx.AsyncClient(
            base_url=self.endpoint,
            timeout=httpx.Timeout(8.0, connect=4.0),
            headers={
                "X-Appwrite-Project": self.project_id,
                "X-Appwrite-Key": api_key,
                "Content-Type": "application/json",
            },
            follow_redirects=False,
        )
        await self.ping()

    async def close(self) -> None:
        if self.client is not None:
            await self.client.aclose()
            self.client = None

    def _table_url(self, table_id: str, suffix: str = "") -> str:
        return (
            f"/tablesdb/{quote(self.database_id, safe='')}/tables/"
            f"{quote(table_id, safe='')}/rows{suffix}"
        )

    async def _request(
        self,
        method: str,
        path: str,
        *,
        json_body: dict[str, Any] | None = None,
        params: list[tuple[str, str]] | None = None,
        expected: tuple[int, ...] = (200, 201),
    ) -> dict[str, Any]:
        if self.client is None:
            raise RuntimeError("Appwrite is unavailable")
        response = await self.client.request(method, path, json=json_body, params=params)
        if response.status_code not in expected:
            try:
                payload = response.json()
                message = f'HTTP {response.status_code}: {payload.get("message", "Appwrite request failed")}'
            except Exception:
                message = "Appwrite request failed"
            raise AppwriteError(response.status_code, message)
        if not response.content:
            return {}
        return response.json()

    async def ping(self) -> bool:
        await self._request(
            "GET",
            f"/tablesdb/{quote(self.database_id, safe='')}",
            expected=(200,),
        )
        return True

    async def ensure_user(self, user_id: str) -> str:
        # The Appwrite Auth user ID is the stable Dwani user key. It is used
        # as the row ID so profile creation is idempotent without a second map.
        try:
            await self._request(
                "GET", self._table_url("user_profiles", f"/{quote(user_id, safe='')}"),
                expected=(200,),
            )
        except AppwriteError as exc:
            if exc.status_code != 404:
                raise
            try:
                await self._request(
                    "POST", self._table_url("user_profiles"),
                    json_body={"rowId": user_id, "data": {"created_at": _iso_now()}},
                    expected=(201,),
                )
            except AppwriteError as create_exc:
                # Another request may have created the same profile first.
                if create_exc.status_code != 409:
                    raise
        return user_id

    async def get_cloud_audio_consent(self, user_id: str) -> dict[str, Any]:
        row = await self._request(
            "GET", self._table_url("user_profiles", f"/{quote(user_id, safe='')}"),
            expected=(200,),
        )
        return {
            "accepted": row.get("cloud_audio_consent_at") is not None,
            "disclosureVersion": row.get("cloud_audio_consent_version"),
            "consentedAt": row.get("cloud_audio_consent_at"),
        }

    async def set_cloud_audio_consent(
        self, user_id: str, accepted: bool, disclosure_version: str | None
    ) -> dict[str, Any]:
        current = await self.get_cloud_audio_consent(user_id)
        consented_at = _iso_now() if accepted else None
        version = disclosure_version if accepted else None

        # Record the explicit action before updating the current profile. The
        # append-only audit row is retained even if the profile update fails.
        await self._request(
            "POST", self._table_url("cloud_audio_consent_events"),
            json_body={"rowId": str(uuid.uuid4()), "data": {
                "user_id": user_id,
                "accepted": accepted,
                "disclosure_version": disclosure_version if accepted else current["disclosureVersion"],
                "created_at": _iso_now(),
            }},
            expected=(201,),
        )
        row = await self._request(
            "PATCH", self._table_url("user_profiles", f"/{quote(user_id, safe='')}"),
            json_body={"data": {
                "cloud_audio_consent_at": consented_at,
                "cloud_audio_consent_version": version,
            }},
            expected=(200,),
        )
        return {
            "accepted": row.get("cloud_audio_consent_at") is not None,
            "disclosureVersion": row.get("cloud_audio_consent_version"),
            "consentedAt": row.get("cloud_audio_consent_at"),
        }

    async def consume_user_rate_limit(self, user_id: str) -> int:
        now = datetime.now(timezone.utc).replace(second=0, microsecond=0)
        window = now.isoformat()
        # One deterministic row per user/minute. Atomic increment prevents
        # concurrent requests from bypassing the per-user RPM guard.
        row_id = hashlib.sha256(f"{user_id}:{window}".encode()).hexdigest()[:32]
        try:
            row = await self._request(
                "POST", self._table_url("api_rate_limits"),
                json_body={"rowId": row_id, "data": {"window_start": window, "request_count": 1}},
                expected=(201,),
            )
            return int(row.get("request_count", 1))
        except AppwriteError as exc:
            if exc.status_code != 409:
                raise
        row = await self._request(
            "PATCH",
            self._table_url("api_rate_limits", f"/{row_id}/request_count/increment"),
            json_body={"value": 1},
            expected=(200,),
        )
        return int(row.get("request_count", 0))

    async def record_usage_event(
        self,
        request_id: uuid.UUID,
        user_id: str,
        provider: str,
        language_code: str,
        audio_duration_ms: int,
        processing_duration_ms: int,
        outcome: str,
    ) -> None:
        try:
            await self._request(
                "POST", self._table_url("usage_events"),
                json_body={"rowId": str(request_id), "data": {
                    "request_id": str(request_id),
                    "user_id": user_id,
                    "provider": provider,
                    "language_code": language_code,
                    "audio_duration_ms": audio_duration_ms,
                    "processing_duration_ms": processing_duration_ms,
                    "outcome": outcome,
                    "created_at": _iso_now(),
                }},
                expected=(201,),
            )
        except AppwriteError as exc:
            # A retry with the same request ID must not double-count usage.
            if exc.status_code != 409:
                raise

    async def update_usage_event(
        self, request_id: uuid.UUID, language_code: str,
        processing_duration_ms: int, outcome: str,
    ) -> None:
        await self._request(
            "PATCH", self._table_url("usage_events", f"/{request_id}"),
            json_body={"data": {
                "language_code": language_code,
                "processing_duration_ms": processing_duration_ms,
                "outcome": outcome,
            }},
            expected=(200,),
        )

    async def usage_summary(
        self, user_id: str, period_start: date, period_end: date
    ) -> dict[str, Any]:
        end_exclusive = date.fromordinal(period_end.toordinal() + 1)
        base_queries = [
            json.dumps({"method": "equal", "attribute": "user_id", "values": [user_id]}),
            json.dumps({"method": "greaterThanEqual", "attribute": "created_at", "values": [f"{period_start.isoformat()}T00:00:00.000Z"]}),
            json.dumps({"method": "lessThan", "attribute": "created_at", "values": [f"{end_exclusive.isoformat()}T00:00:00.000Z"]}),
        ]
        rows: list[dict[str, Any]] = []
        offset = 0
        while True:
            queries = base_queries + [
                json.dumps({"method": "limit", "values": [5000]}),
                json.dumps({"method": "offset", "values": [offset]}),
            ]
            result = await self._request(
                "GET", self._table_url("usage_events"),
                params=[("queries[]", query) for query in queries],
                expected=(200,),
            )
            page = result.get("rows", [])
            rows.extend(page)
            if len(page) < 5000:
                break
            offset += len(page)
        return {
            "periodStart": period_start.isoformat(),
            "periodEnd": period_end.isoformat(),
            "requestCount": len(rows),
            "audioDurationMs": sum(int(row.get("audio_duration_ms", 0)) for row in rows),
            "estimatedCostMicrousd": (
                sum(int(row["estimated_cost_microusd"]) for row in rows if row.get("estimated_cost_microusd") is not None)
                if any(row.get("estimated_cost_microusd") is not None for row in rows)
                else None
            ),
        }


def _iso_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


database = Database()
