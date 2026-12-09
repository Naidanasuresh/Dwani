from __future__ import annotations

import os
import unittest
import wave
from datetime import date
from io import BytesIO
from unittest.mock import AsyncMock, patch

import httpx

import main
from auth import AuthenticatedUser, require_user
from db import database
from sarvam_provider import SarvamTranscript


def make_wav() -> bytes:
    buffer = BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(16_000)
        wav.writeframes(b"\x00\x00" * 16_000)
    return buffer.getvalue()


class TranscriptionRouteTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.user = AuthenticatedUser(
            id="b4c66d2d-86f5-4ad0-8bd1-7b4f40b8e0b2",
            issuer="https://identity.example.test/",
            subject="route-test-user",
        )
        main.app.dependency_overrides[require_user] = lambda: self.user
        main.app.state.http_client = object()

    async def asyncTearDown(self) -> None:
        main.app.dependency_overrides.clear()
        if hasattr(main.app.state, "http_client"):
            del main.app.state.http_client

    async def request(self, client: httpx.AsyncClient):
        return await client.post(
            "/v1/transcriptions",
            files={"audio": ("recording.wav", make_wav(), "audio/wav")},
            data={"language": "tenglish"},
        )

    async def test_cloud_audio_consent_can_be_granted_and_revoked(self) -> None:
        with patch.object(
            database,
            "set_cloud_audio_consent",
            new=AsyncMock(return_value={
                "accepted": True,
                "disclosureVersion": "dwani-cloud-audio-v1",
                "consentedAt": "2026-12-08T10:00:00+00:00",
            }),
        ) as save_consent:
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=main.app),
                base_url="http://test",
            ) as client:
                granted = await client.put(
                    "/v1/privacy/cloud-audio-consent",
                    json={"accepted": True, "disclosureVersion": "dwani-cloud-audio-v1"},
                )
        self.assertEqual(granted.status_code, 200)
        self.assertTrue(granted.json()["accepted"])
        save_consent.assert_awaited_once()
        self.assertEqual(save_consent.await_args.args[-1], "dwani-cloud-audio-v1")

        with patch.object(
            database,
            "set_cloud_audio_consent",
            new=AsyncMock(return_value={
                "accepted": False,
                "disclosureVersion": None,
                "consentedAt": None,
            }),
        ) as revoke_consent:
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=main.app),
                base_url="http://test",
            ) as client:
                revoked = await client.put(
                    "/v1/privacy/cloud-audio-consent",
                    json={"accepted": False},
                )
        self.assertEqual(revoked.status_code, 200)
        self.assertFalse(revoked.json()["accepted"])
        revoke_consent.assert_awaited_once()
        self.assertIsNone(revoke_consent.await_args.args[-1])

    async def test_grant_requires_a_nonblank_disclosure_version(self) -> None:
        with patch.object(
            database, "set_cloud_audio_consent", new=AsyncMock()
        ) as save_consent:
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=main.app),
                base_url="http://test",
            ) as client:
                response = await client.put(
                    "/v1/privacy/cloud-audio-consent",
                    json={"accepted": True, "disclosureVersion": "   "},
                )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["code"], "DISCLOSURE_VERSION_REQUIRED")
        save_consent.assert_not_awaited()

    async def test_cloud_asr_is_disabled_by_default(self) -> None:
        with (
            patch.dict(os.environ, {"CLOUD_ASR_ENABLED": "false"}),
            patch.object(database, "consume_user_rate_limit", new=AsyncMock()) as consume,
        ):
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=main.app),
                base_url="http://test",
            ) as client:
                response = await self.request(client)

        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["code"], "CLOUD_ASR_DISABLED")
        consume.assert_not_awaited()

    async def test_success_returns_transcript_and_records_usage(self) -> None:
        provider_result = SarvamTranscript(
            transcript="Hello mama",
            language_code="te-IN",
            language_probability=None,
            provider_request_id="sarvam-123",
        )
        with (
            patch.dict(
                os.environ,
                {
                    "CLOUD_ASR_ENABLED": "true",
                    "CLOUD_ASR_USER_RPM": "10",
                    "MAX_AUDIO_BYTES": "10485760",
                    "SARVAM_END_USER_TERMS_APPROVED": "true",
                    "SARVAM_EPHEMERAL_RETENTION_CONFIRMED": "true",
                },
            ),
            patch.object(database, "get_cloud_audio_consent", new=AsyncMock(return_value={"accepted": True})),
            patch.object(database, "consume_user_rate_limit", new=AsyncMock(return_value=1)),
            patch.object(database, "record_usage_event", new=AsyncMock()) as reserve_usage,
            patch.object(database, "update_usage_event", new=AsyncMock()) as finalize_usage,
            patch.object(main.sarvam_provider, "transcribe", new=AsyncMock(return_value=provider_result)),
        ):
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=main.app),
                base_url="http://test",
            ) as client:
                response = await self.request(client)

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["transcript"], "Hello mama")
        self.assertEqual(payload["language"], "te-IN")
        self.assertEqual(payload["outputMode"], "translit")
        self.assertEqual(payload["provider"], "sarvam_saaras_v4")
        self.assertEqual(payload["audioDurationMs"], 1000)
        self.assertTrue(payload["requestId"])
        reserve_usage.assert_awaited_once()
        self.assertEqual(reserve_usage.await_args.args[-1], "failed")
        finalize_usage.assert_awaited_once()
        self.assertEqual(finalize_usage.await_args.args[-1], "succeeded")

    async def test_provider_compliance_gate_blocks_end_user_traffic(self) -> None:
        with (
            patch.dict(
                os.environ,
                {
                    "CLOUD_ASR_ENABLED": "true",
                    "SARVAM_END_USER_TERMS_APPROVED": "false",
                    "SARVAM_EPHEMERAL_RETENTION_CONFIRMED": "false",
                },
            ),
            patch.object(database, "consume_user_rate_limit", new=AsyncMock()) as consume,
        ):
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=main.app),
                base_url="http://test",
            ) as client:
                response = await self.request(client)

        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["code"], "SARVAM_COMPLIANCE_NOT_CONFIRMED")
        consume.assert_not_awaited()

    async def test_transcription_requires_explicit_user_consent(self) -> None:
        with (
            patch.dict(
                os.environ,
                {
                    "CLOUD_ASR_ENABLED": "true",
                    "SARVAM_END_USER_TERMS_APPROVED": "true",
                    "SARVAM_EPHEMERAL_RETENTION_CONFIRMED": "true",
                },
            ),
            patch.object(database, "get_cloud_audio_consent", new=AsyncMock(return_value={"accepted": False})),
            patch.object(database, "consume_user_rate_limit", new=AsyncMock()) as consume,
        ):
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=main.app),
                base_url="http://test",
            ) as client:
                response = await self.request(client)

        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json()["code"], "CLOUD_AUDIO_CONSENT_REQUIRED")
        consume.assert_not_awaited()

    async def test_per_user_rate_limit_returns_429(self) -> None:
        with (
            patch.dict(
                os.environ,
                {
                    "CLOUD_ASR_ENABLED": "true",
                    "CLOUD_ASR_USER_RPM": "1",
                    "MAX_AUDIO_BYTES": "10485760",
                    "SARVAM_END_USER_TERMS_APPROVED": "true",
                    "SARVAM_EPHEMERAL_RETENTION_CONFIRMED": "true",
                },
            ),
            patch.object(database, "get_cloud_audio_consent", new=AsyncMock(return_value={"accepted": True})),
            patch.object(database, "consume_user_rate_limit", new=AsyncMock(return_value=2)),
        ):
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=main.app),
                base_url="http://test",
            ) as client:
                response = await self.request(client)

        self.assertEqual(response.status_code, 429)
        self.assertEqual(response.json()["code"], "USER_RATE_LIMITED")
        self.assertIn("retry-after", response.headers)

    async def test_rejects_unsupported_mime_types_and_accepts_valid_wav_mimes(self) -> None:
        env = {
            "CLOUD_ASR_ENABLED": "true",
            "CLOUD_ASR_USER_RPM": "10",
            "MAX_AUDIO_BYTES": "10485760",
            "SARVAM_END_USER_TERMS_APPROVED": "true",
            "SARVAM_EPHEMERAL_RETENTION_CONFIRMED": "true",
        }
        with (
            patch.dict(os.environ, env),
            patch.object(database, "get_cloud_audio_consent", new=AsyncMock(return_value={"accepted": True})),
            patch.object(database, "consume_user_rate_limit", new=AsyncMock(return_value=1)),
        ):
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=main.app),
                base_url="http://test",
            ) as client:
                for bad_mime in ("text/plain", "application/json", "audio/mpeg", ""):
                    response = await client.post(
                        "/v1/transcriptions",
                        files={"audio": ("recording.wav", make_wav(), bad_mime)},
                        data={"language": "tenglish"},
                    )
                    self.assertEqual(response.status_code, 400)
                    self.assertEqual(response.json()["code"], "INVALID_TRANSCRIPTION_INPUT")

        self.assertTrue(main.is_allowed_wav_mime_type("audio/wav"))
        self.assertTrue(main.is_allowed_wav_mime_type("audio/x-wav"))
        self.assertTrue(main.is_allowed_wav_mime_type("audio/wave; codecs=1"))
        self.assertFalse(main.is_allowed_wav_mime_type("audio/mpeg"))
        self.assertFalse(main.is_allowed_wav_mime_type(None))


if __name__ == "__main__":
    unittest.main()
