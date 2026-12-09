from __future__ import annotations

import os
import unittest
import wave
from io import BytesIO
from unittest.mock import patch

import httpx

from sarvam_provider import (
    SarvamProvider,
    SarvamProviderError,
    inspect_wav,
    resolve_sarvam_options,
)


def make_wav(seconds: int = 1) -> bytes:
    buffer = BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(16_000)
        wav.writeframes(b"\x00\x00" * (16_000 * seconds))
    return buffer.getvalue()


class SarvamProviderTests(unittest.IsolatedAsyncioTestCase):
    def test_language_aliases_preserve_dwani_code_mixed_modes(self) -> None:
        self.assertEqual(resolve_sarvam_options("tenglish"), ("te-IN", "translit"))
        self.assertEqual(resolve_sarvam_options("hinglish"), ("hi-IN", "translit"))
        self.assertEqual(resolve_sarvam_options("tamlish"), ("ta-IN", "translit"))
        self.assertEqual(resolve_sarvam_options("kanglish"), ("kn-IN", "translit"))
        self.assertEqual(resolve_sarvam_options("manglish"), ("ml-IN", "translit"))
        self.assertEqual(resolve_sarvam_options("auto"), ("unknown", "transcribe"))
        self.assertEqual(resolve_sarvam_options("te-IN"), ("te-IN", "transcribe"))

    def test_rejects_unsupported_language_and_output_mode(self) -> None:
        with self.assertRaises(ValueError):
            resolve_sarvam_options("xx-XX")
        with self.assertRaises(ValueError):
            resolve_sarvam_options("te-IN", "unsupported")

    def test_wav_duration_and_channel_metadata(self) -> None:
        meta = inspect_wav(make_wav(2))
        self.assertEqual(meta.duration_ms, 2000)
        self.assertEqual(meta.sample_rate, 16_000)
        self.assertEqual(meta.channels, 1)

    def test_rejects_invalid_and_over_30_second_audio(self) -> None:
        with self.assertRaisesRegex(ValueError, "valid PCM WAV"):
            inspect_wav(b"not-a-wave")
        with self.assertRaisesRegex(ValueError, "30 seconds"):
            inspect_wav(make_wav(31))

    async def test_posts_audio_and_parses_saaras_v4_response(self) -> None:
        captured: dict[str, object] = {}

        def handler(request: httpx.Request) -> httpx.Response:
            captured["url"] = str(request.url)
            captured["headers"] = request.headers
            captured["body"] = request.read()
            return httpx.Response(
                200,
                json={
                    "request_id": "sarvam-request-1",
                    "transcript": "హలో, ఎలా ఉన్నారు?",
                    "language_code": "te-IN",
                    "language_probability": 0.97,
                },
            )

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            with patch.dict(os.environ, {"SARVAM_API_KEY": "server-test-key"}):
                result = await SarvamProvider().transcribe(
                    client, make_wav(), "te-IN", "transcribe"
                )

        self.assertEqual(result.transcript, "హలో, ఎలా ఉన్నారు?")
        self.assertEqual(result.language_code, "te-IN")
        self.assertEqual(result.language_probability, 0.97)
        self.assertEqual(result.provider_request_id, "sarvam-request-1")
        self.assertIn("api-subscription-key", captured["headers"])
        self.assertIn(b"model", captured["body"])
        self.assertIn(b"saaras:v4", captured["body"])
        self.assertIn(b"recording.wav", captured["body"])

    async def test_missing_provider_key_fails_closed(self) -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda _: httpx.Response(200))) as client:
            with patch.dict(os.environ, {"SARVAM_API_KEY": ""}):
                with self.assertRaises(SarvamProviderError) as raised:
                    await SarvamProvider().transcribe(client, make_wav(), "te-IN", "transcribe")
        self.assertEqual(raised.exception.status_code, 503)
        self.assertEqual(raised.exception.code, "SARVAM_NOT_CONFIGURED")

    async def test_provider_insufficient_credits_is_a_service_error(self) -> None:
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(lambda _: httpx.Response(402))
        ) as client:
            with patch.dict(os.environ, {"SARVAM_API_KEY": "server-test-key"}):
                with self.assertRaises(SarvamProviderError) as raised:
                    await SarvamProvider().transcribe(client, make_wav(), "te-IN", "transcribe")

        self.assertEqual(raised.exception.status_code, 503)
        self.assertEqual(raised.exception.code, "ASR_PROVIDER_QUOTA_EXHAUSTED")

    async def test_provider_rate_limit_is_not_retried(self) -> None:
        calls = 0

        def handler(_: httpx.Request) -> httpx.Response:
            nonlocal calls
            calls += 1
            return httpx.Response(429)

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            with patch.dict(os.environ, {"SARVAM_API_KEY": "server-test-key"}):
                with self.assertRaises(SarvamProviderError) as raised:
                    await SarvamProvider().transcribe(client, make_wav(), "te-IN", "transcribe")

        self.assertEqual(calls, 1)
        self.assertEqual(raised.exception.code, "ASR_PROVIDER_RATE_LIMITED")

    async def test_invalid_credentials_timeout_and_empty_transcript_errors(self) -> None:
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(lambda _: httpx.Response(401))
        ) as client:
            with patch.dict(os.environ, {"SARVAM_API_KEY": "bad-key"}):
                with self.assertRaises(SarvamProviderError) as raised:
                    await SarvamProvider().transcribe(client, make_wav(), "te-IN", "translit")
        self.assertEqual(raised.exception.code, "ASR_PROVIDER_CREDENTIALS")

        def timeout_handler(_: httpx.Request) -> httpx.Response:
            raise httpx.ReadTimeout("timed out")

        async with httpx.AsyncClient(transport=httpx.MockTransport(timeout_handler)) as client:
            with patch.dict(os.environ, {"SARVAM_API_KEY": "server-test-key"}):
                with self.assertRaises(SarvamProviderError) as raised:
                    await SarvamProvider().transcribe(client, make_wav(), "hi-IN", "translit")
        self.assertEqual(raised.exception.code, "ASR_PROVIDER_TIMEOUT")

        async with httpx.AsyncClient(
            transport=httpx.MockTransport(lambda _: httpx.Response(200, json={"transcript": "   "}))
        ) as client:
            with patch.dict(os.environ, {"SARVAM_API_KEY": "server-test-key"}):
                with self.assertRaises(SarvamProviderError) as raised:
                    await SarvamProvider().transcribe(client, make_wav(), "ta-IN", "translit")
        self.assertEqual(raised.exception.code, "ASR_PROVIDER_EMPTY_TRANSCRIPT")


if __name__ == "__main__":
    unittest.main()
