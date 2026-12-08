"""Live, destructive-safe smoke test for Dwani's Appwrite TablesDB adapter.

Run from apps/api after setting APPWRITE_ENDPOINT, APPWRITE_PROJECT_ID,
APPWRITE_DATABASE_ID, and APPWRITE_API_KEY in the current shell:

    python .\\scripts\\appwrite_smoke_test.py

The script creates uniquely named synthetic rows and attempts to delete every
row it creates. It never prints credentials, audio, or transcript content.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import sys
import uuid
from datetime import date, datetime, timezone
from pathlib import Path

# Make the API package directory importable when this file is run by path.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from db import AppwriteError, Database


async def main() -> int:
    db = Database()
    # Appwrite row IDs are limited to 36 characters; a UUID fits exactly.
    user_id = str(uuid.uuid4())
    request_id = uuid.uuid4()
    rate_row_ids: set[str] = set()
    profile_created = False
    usage_attempted = False
    consent_event_ids: set[str] = set()
    failures: list[str] = []

    def rate_row_id(moment: datetime) -> str:
        window = moment.astimezone(timezone.utc).replace(second=0, microsecond=0).isoformat()
        return hashlib.sha256(f"{user_id}:{window}".encode()).hexdigest()[:32]

    async def check(label: str, operation) -> object | None:
        try:
            result = await operation
            print(f"PASS  {label}")
            return result
        except Exception as exc:
            status = getattr(exc, "status_code", None)
            detail = f" (HTTP {status})" if status else ""
            print(f"FAIL  {label}{detail}: {type(exc).__name__}: {exc}")
            failures.append(label)
            return None

    try:
        await db.connect()
        print("PASS  Appwrite database connection")

        ensured = await check("User profile create (idempotent)", db.ensure_user(user_id))
        if ensured is None:
            return 1
        profile_created = True

        consent = await check("Read initial consent state", db.get_cloud_audio_consent(user_id))
        if consent is None:
            return 1
        if consent.get("accepted") is not False:
            print("FAIL  New synthetic user should have no cloud-audio consent")
            failures.append("initial consent state")
        else:
            print("PASS  New synthetic user has no cloud-audio consent")

        granted = await check(
            "Grant consent and write audit event",
            db.set_cloud_audio_consent(user_id, True, "dwani-smoke-test-v1"),
        )
        if granted is not None and granted.get("accepted") is True:
            print("PASS  Consent grant persisted")
        elif granted is not None:
            print("FAIL  Consent grant did not persist as accepted")
            failures.append("consent grant persistence")

        revoked = await check(
            "Revoke consent and write audit event",
            db.set_cloud_audio_consent(user_id, False, None),
        )
        if revoked is not None and revoked.get("accepted") is False:
            print("PASS  Consent revocation persisted")
        elif revoked is not None:
            print("FAIL  Consent revocation did not persist")
            failures.append("consent revocation persistence")

        before = datetime.now(timezone.utc)
        rate_row_ids.add(rate_row_id(before))
        first_count = await check(
            "Rate-limit first request creates counter",
            db.consume_user_rate_limit(user_id),
        )
        after_first = datetime.now(timezone.utc)
        rate_row_ids.add(rate_row_id(after_first))
        second_count = await check(
            "Rate-limit second request atomically increments counter",
            db.consume_user_rate_limit(user_id),
        )
        after_second = datetime.now(timezone.utc)
        rate_row_ids.add(rate_row_id(after_second))
        if first_count is not None and second_count is not None:
            if first_count == 1 and second_count == 2:
                print("PASS  Rate-limit counter values are 1 then 2")
            else:
                print(
                    "FAIL  Expected rate-limit counts 1 then 2 in the same minute; "
                    f"received {first_count} then {second_count}. Rerun away from a minute boundary."
                )
                failures.append("atomic rate-limit increment")

        usage_attempted = True
        await check(
            "Write metadata-only usage event",
            db.record_usage_event(
                request_id,
                user_id,
                "dwani_smoke_test",
                "te-IN",
                1200,
                34,
                "failed",
            ),
        )

        summary = await check(
            "Read usage summary for current day",
            db.usage_summary(
                user_id, datetime.now(timezone.utc).date(), datetime.now(timezone.utc).date()
            ),
        )
        if summary is not None:
            if summary.get("requestCount", 0) >= 1 and summary.get("audioDurationMs", 0) >= 1200:
                print("PASS  Usage summary includes the synthetic usage event")
            else:
                print(f"FAIL  Usage summary did not include the expected event: {summary}")
                failures.append("usage summary aggregation")

        # Fetch consent audit IDs for this synthetic user so they can be removed.
        audit = await check(
            "Read consent audit rows for cleanup",
            db._request(
                "GET",
                db._table_url("cloud_audio_consent_events"),
                params=[("queries[]", json.dumps({
                    "method": "equal", "attribute": "user_id", "values": [user_id]
                }))],
                expected=(200,),
            ),
        )
        if audit is not None:
            consent_event_ids.update(
                str(row.get("$id")) for row in audit.get("rows", []) if row.get("$id")
            )

    except Exception as exc:
        status = getattr(exc, "status_code", None)
        detail = f" (HTTP {status})" if status else ""
        print(f"FAIL  Smoke test setup{detail}: {type(exc).__name__}: {exc}")
        failures.append("setup")
    finally:
        if db.client is not None:
            # Cleanup is best-effort and only targets this run's unique IDs.
            cleanup: list[tuple[str, str]] = [
                ("usage_events", str(request_id)),
                *[("cloud_audio_consent_events", row_id) for row_id in consent_event_ids],
                *[("api_rate_limits", row_id) for row_id in rate_row_ids],
            ]
            if profile_created:
                cleanup.append(("user_profiles", user_id))
            for table_id, row_id in cleanup:
                try:
                    await db._request(
                        "DELETE",
                        db._table_url(table_id, f"/{row_id}"),
                        expected=(204,),
                    )
                except AppwriteError as exc:
                    if exc.status_code != 404:
                        print(f"WARN  Cleanup could not delete a synthetic {table_id} row (HTTP {exc.status_code})")
                except Exception as exc:
                    print(f"WARN  Cleanup issue for synthetic {table_id} row: {type(exc).__name__}")
            await db.close()

    if failures:
        print(f"\nSMOKE TEST FAILED: {len(failures)} check(s) failed.")
        return 1
    print("\nSMOKE TEST PASSED: Appwrite persistence checks completed.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(asyncio.run(main()))
    except KeyboardInterrupt:
        print("\nInterrupted. Any created test records may need manual cleanup.")
        raise SystemExit(130)
