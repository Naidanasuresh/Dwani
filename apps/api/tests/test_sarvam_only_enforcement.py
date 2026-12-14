"""Strict Sarvam-only provider enforcement tests (no OPUS-MT, IndicTrans2, or OpenAI fallback)."""
from __future__ import annotations

import os
from pathlib import Path
import sys
import unittest
from unittest.mock import AsyncMock, patch

import httpx

API_DIR = Path(__file__).resolve().parents[1]
if str(API_DIR) not in sys.path:
    sys.path.insert(0, str(API_DIR))

from auth import AuthenticatedUser, require_user  # noqa: E402
from db import database  # noqa: E402
import main  # noqa: E402
from translation_service import (  # noqa: E402
    IndicTrans2TranslationProvider,
    OpenSourceOpusTranslationProvider,
    SarvamMayuraTranslationProvider,
    TranslateRequest,
    TranslationProviderError,
    TranslationService,
)


class SarvamOnlyEnforcementTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.user = AuthenticatedUser(
            id="sarvam-only-user-1",
            issuer="https://identity.example.test/",
            subject="sarvam-only-user-1",
        )
        main.app.dependency_overrides[require_user] = lambda: self.user
        main.app.state.http_client = object()

    async def asyncTearDown(self) -> None:
        main.app.dependency_overrides.clear()
        if hasattr(main.app.state, "http_client"):
            del main.app.state.http_client

    async def test_translation_service_forces_sarvam_mayura_even_when_opus_or_it2_configured(self) -> None:
        svc = TranslationService()
        with patch.dict(
            os.environ,
            {
                "DWANI_SARVAM_ONLY_EVAL": "1",
                "DWANI_TRANSLATION_PROVIDER": "opus_mt",
                "SARVAM_API_KEY": "sk_test_never_log",
            },
        ):
            self.assertIsInstance(svc.provider, SarvamMayuraTranslationProvider)
            with (
                patch.object(
                    OpenSourceOpusTranslationProvider,
                    "translate_with_metadata",
                    side_effect=AssertionError("OPUS-MT must not be invoked in Sarvam-only mode"),
                ),
                patch.object(
                    IndicTrans2TranslationProvider,
                    "translate_with_metadata",
                    side_effect=AssertionError("IndicTrans2 must not be invoked in Sarvam-only mode"),
                ),
                patch.object(
                    SarvamMayuraTranslationProvider,
                    "translate",
                    new=AsyncMock(side_effect=TranslationProviderError("TRANSLATION_PROVIDER_UNAVAILABLE", "Sarvam down", 503)),
                ),
            ):
                async with httpx.AsyncClient() as client:
                    with self.assertRaises(TranslationProviderError) as ctx:
                        await svc.translate(
                            client,
                            TranslateRequest(text="Hello", source_language="English", target_language="Telugu"),
                        )
                    self.assertEqual(ctx.exception.code, "TRANSLATION_PROVIDER_UNAVAILABLE")

    async def test_text_tasks_blocks_cleanup_and_routes_translate_to_sarvam_only(self) -> None:
        with (
            patch.dict(
                os.environ,
                {
                    "DWANI_SARVAM_ONLY_EVAL": "1",
                    "SARVAM_API_KEY": "sk_test_never_log",
                    "DWANI_TELUGU_ROMANIZER": "sarvam",
                    "DWANI_TAMIL_ROMANIZER": "sarvam",
                    "DWANI_KANNADA_ROMANIZER": "sarvam",
                },
            ),
            patch.object(database, "get_cloud_audio_consent", new=AsyncMock(return_value={"accepted": True})),
            patch.object(database, "consume_user_rate_limit", new=AsyncMock(return_value=1)),
            patch.object(database, "record_usage_event", new=AsyncMock()),
            patch.object(database, "update_usage_event", new=AsyncMock()),
            patch.object(
                main.text_task_router.provider,
                "generate",
                side_effect=AssertionError("OpenAI-compatible LLM must not be called in Sarvam-only mode"),
            ),
            patch.object(
                SarvamMayuraTranslationProvider,
                "translate",
                new=AsyncMock(return_value=("నమస్కారం", "mayura:v1")),
            ),
        ):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app), base_url="http://test") as client:
                cleanup_resp = await client.post(
                    "/v1/text-tasks",
                    json={"task": "cleanup", "text": "Nenu repu office ki velthanu."},
                )
                self.assertEqual(cleanup_resp.status_code, 503)
                self.assertEqual(cleanup_resp.json()["code"], "TEXT_CLEANUP_UNAVAILABLE_IN_SARVAM_ONLY_MODE")

                translate_resp = await client.post(
                    "/v1/text-tasks",
                    json={
                        "task": "translate",
                        "text": "Hello",
                        "sourceLanguage": "English",
                        "targetLanguage": "Telugu",
                    },
                )
                self.assertEqual(translate_resp.status_code, 200)
                data = translate_resp.json()
                self.assertEqual(data["provider"], "sarvam_mayura")
                self.assertEqual(data["model"], "mayura:v1")

    async def test_transliterate_and_language_id_endpoints_require_consent_and_call_sarvam(self) -> None:
        with patch.object(database, "get_cloud_audio_consent", new=AsyncMock(return_value={"accepted": False})):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app), base_url="http://test") as client:
                r1 = await client.post(
                    "/v1/transliterate",
                    json={"input": "నమస్కారం", "source_language_code": "te-IN", "target_language_code": "en-IN"},
                )
                r2 = await client.post("/v1/language-id", json={"input": "నమస్కారం"})
            self.assertEqual(r1.status_code, 403)
            self.assertEqual(r2.status_code, 403)

        with (
            patch.object(database, "get_cloud_audio_consent", new=AsyncMock(return_value={"accepted": True})),
            patch.object(
                main.sarvam_provider,
                "transliterate",
                new=AsyncMock(return_value={"transliterated_text": "namaskaaram", "request_id": "tx-100"}),
            ),
            patch.object(
                main.sarvam_provider,
                "identify_language",
                new=AsyncMock(return_value={"language_code": "te-IN", "script_code": "Telu", "request_id": "lid-100"}),
            ),
        ):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app), base_url="http://test") as client:
                ok_tx = await client.post(
                    "/v1/transliterate",
                    json={"input": "నమస్కారం", "source_language_code": "te-IN", "target_language_code": "en-IN"},
                )
                ok_lid = await client.post("/v1/language-id", json={"input": "నమస్కారం"})
            self.assertEqual(ok_tx.status_code, 200)
            self.assertEqual(ok_tx.json()["provider"], "sarvam_transliterate")
            self.assertEqual(ok_lid.status_code, 200)
            self.assertEqual(ok_lid.json()["provider"], "sarvam_text_lid")

    def test_rejects_degenerate_two_char_tenglish_output_like_aa(self) -> None:
        from translation_service import validate_translation_output

        ok, reason = validate_translation_output(
            "నేను రేపు ఆఫీసుకు వెళ్తాను.",
            "aa",
            "Telugu",
            "Tenglish",
            is_roman_target=True,
        )
        self.assertFalse(ok)
        self.assertEqual(reason, "degenerate_short_output")

    async def test_romanized_targets_use_transliteration_and_preserve_english_words(self) -> None:
        from sarvam_provider import SarvamProvider

        svc = TranslationService()
        transliterate_calls: list[tuple[str, str, str]] = []

        async def fake_transliterate(_client, text: str, src: str, tgt: str) -> dict[str, str]:
            transliterate_calls.append((text, src, tgt))
            mapping = {
                "నేను రేపు office కి వెళ్తాను.": "Nenu repu office ki velthanu.",
                "நான் நாளை office செல்ல வேண்டும்.": "Naan naalaikku office sella vendum.",
                "ನಾನು ನಾಳೆ office ಗೆ ಹೋಗುತ್ತೇನೆ.": "Naanu naale office ge hoguttene.",
                "मैं कल office जाऊँगा.": "Main kal office jaunga.",
                "ഞാൻ നാളെ office പോകും.": "Njan naale office pokum.",
                "నా laptop, meeting, project మరియు report 2026 పూర్తి అయ్యాయి!": "Naa laptop, meeting, project mariyu report 2026 poorthi ayyayi!",
            }
            return {"transliterated_text": mapping.get(text, text), "request_id": "tx-mock"}

        with (
            patch.dict(
                os.environ,
                {
                    "DWANI_SARVAM_ONLY_EVAL": "1",
                    "SARVAM_API_KEY": "sk_test_never_log",
                    "DWANI_TELUGU_ROMANIZER": "sarvam",
                    "DWANI_TAMIL_ROMANIZER": "sarvam",
                    "DWANI_KANNADA_ROMANIZER": "sarvam",
                },
            ),
            patch.object(SarvamProvider, "transliterate", side_effect=fake_transliterate),
            patch("httpx.AsyncClient.post", side_effect=AssertionError("Mayura /translate must not be called for Indic -> Romanized transliteration")),
        ):
            async with httpx.AsyncClient() as client:
                cases = [
                    ("నేను రేపు office కి వెళ్తాను.", "auto", "Tenglish", "Nenu repu office ki velthanu."),
                    ("நான் நாளை office செல்ல வேண்டும்.", "Tamil", "Tamilish", "Naan naalaikku office sella vendum."),
                    ("ನಾನು ನಾಳೆ office ಗೆ ಹೋಗುತ್ತೇನೆ.", "Kannada", "Kanglish", "Naanu naale office ge hoguttene."),
                    ("मैं कल office जाऊँगा।", "Hindi", "Hinglish", "Main kal office jaunga."),
                    ("ഞാൻ നാളെ office പോകും.", "Malayalam", "Malayamish", "Njan naale office pokum."),
                    (
                        "నా laptop, meeting, project మరియు report 2026 పూర్తి అయ్యాయి!",
                        "Telugu",
                        "Tenglish",
                        "Naa laptop, meeting, project mariyu report 2026 poorthi ayyayi!",
                    ),
                ]
                for src_text, src_lang, tgt_lang, expected in cases:
                    out, prov, model = await svc.translate(
                        client,
                        TranslateRequest(text=src_text, source_language=src_lang, target_language=tgt_lang),
                    )
                    self.assertEqual(prov, "sarvam_mayura")
                    self.assertEqual(model, "sarvam-transliterate")
                    self.assertEqual(out, expected)

                # Native-script output remains unchanged when requested via auto
                native_out, _p, native_model = await svc.translate(
                    client,
                    TranslateRequest(
                        text="నేను రేపు office కి వెళ్తాను.",
                        source_language="auto",
                        target_language="Telugu",
                    ),
                )
                self.assertEqual(native_model, "identity")
                self.assertEqual(native_out, "నేను రేపు office కి వెళ్తాను.")

                # English-only words preserved verbatim when target is Tenglish
                en_only_out, _p2, _m2 = await svc.translate(
                    client,
                    TranslateRequest(
                        text="office meeting laptop report project",
                        source_language="Tenglish",
                        target_language="Tenglish",
                    ),
                )
                self.assertEqual(en_only_out, "office meeting laptop report project")
        self.assertGreater(len(transliterate_calls), 0)

    async def test_transcriptions_codemix_preserves_raw_and_english_loanwords_with_stage_timings(self) -> None:
        import io
        import wave
        from sarvam_provider import SarvamProvider, SarvamTranscript

        buf = io.BytesIO()
        with wave.open(buf, "wb") as wav:
            wav.setnchannels(1)
            wav.setsampwidth(2)
            wav.setframerate(16000)
            wav.writeframes(b"\x00\x00" * 16000)
        wav_bytes = buf.getvalue()

        async def fake_tx(_client, text: str, src: str, tgt: str) -> dict[str, str]:
            mapping = {"నేను రేపు college కి వెళ్తాను.": "Nenu repu college ki velthanu."}
            return {"transliterated_text": mapping.get(text, text), "request_id": "tx-cm"}

        with (
            patch.dict(
                os.environ,
                {
                    "CLOUD_ASR_ENABLED": "true",
                    "SARVAM_END_USER_TERMS_APPROVED": "true",
                    "SARVAM_EPHEMERAL_RETENTION_CONFIRMED": "true",
                    "SARVAM_API_KEY": "sk_test_never_log",
                    "DWANI_TELUGU_ROMANIZER": "sarvam",
                },
            ),
            patch.object(database, "get_cloud_audio_consent", new=AsyncMock(return_value={"accepted": True})),
            patch.object(database, "consume_user_rate_limit", new=AsyncMock(return_value=1)),
            patch.object(database, "record_usage_event", new=AsyncMock()),
            patch.object(database, "update_usage_event", new=AsyncMock()),
            patch.object(
                main.sarvam_provider,
                "transcribe",
                new=AsyncMock(
                    return_value=SarvamTranscript(
                        transcript="నేను రేపు college కి వెళ్తాను.",
                        language_code="te-IN",
                        language_probability=0.95,
                        provider_request_id="sarvam-req-1",
                        sarvam_api_latency_ms=850,
                    )
                ),
            ),
            patch.object(SarvamProvider, "transliterate", side_effect=fake_tx),
        ):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app), base_url="http://test") as client:
                resp = await client.post(
                    "/v1/transcriptions",
                    data={"language": "tenglish", "outputMode": "codemix"},
                    files={"audio": ("recording.wav", wav_bytes, "audio/wav")},
                )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data["transcript"], "Nenu repu college ki velthanu.")
        self.assertEqual(data["rawTranscript"], "నేను రేపు college కి వెళ్తాను.")
        self.assertEqual(data["sarvamApiLatencyMs"], 850)
        self.assertEqual(data["audioDurationMs"], 1000)
        self.assertIn("transliteration_ms", data["stageTimingsMs"])
        self.assertEqual(data["stageTimingsMs"]["sarvam_api_latency_ms"], 850)

    async def test_auto_detect_translate_tenglish_protects_office_college_exam_meeting_laptop(self) -> None:
        import io
        import wave
        from sarvam_provider import SarvamProvider, SarvamTranscript

        buf = io.BytesIO()
        with wave.open(buf, "wb") as wav:
            wav.setnchannels(1)
            wav.setsampwidth(2)
            wav.setframerate(16000)
            wav.writeframes(b"\x00\x00" * 16000)
        wav_bytes = buf.getvalue()

        async def fake_tx(_client, text: str, src: str, tgt: str) -> dict[str, str]:
            mapping = {
                "నేను రేపు ఆఫీస్ కి వెళ్తాను.": "Nenu repu office ki velthanu.",
                "నేను రేపు కాలేజీకి వెళ్తాను.": "Nenu repu college ki velthanu.",
                "నాకు రేపు ఎగ్జామ్ ఉంది.": "Naaku repu exam undi.",
                "నేను రేపు మీటింగ్ కి వెళ్తాను.": "Nenu repu meeting ki velthanu.",
                "నేను ల్యాప్టాప్ తీసుకొస్తాను.": "Nenu laptop teesukosthanu.",
            }
            return {"transliterated_text": mapping.get(text, text), "request_id": "tx-auto"}

        cases = [
            ("నేను రేపు ఆఫీస్ కి వెళ్తాను.", "Nenu repu office ki velthanu."),
            ("నేను రేపు కాలేజీకి వెళ్తాను.", "Nenu repu college ki velthanu."),
            ("నాకు రేపు ఎగ్జామ్ ఉంది.", "Naaku repu exam undi."),
            ("నేను రేపు మీటింగ్ కి వెళ్తాను.", "Nenu repu meeting ki velthanu."),
            ("నేను ల్యాప్టాప్ తీసుకొస్తాను.", "Nenu laptop teesukosthanu."),
        ]

        with (
            patch.dict(
                os.environ,
                {
                    "CLOUD_ASR_ENABLED": "true",
                    "SARVAM_END_USER_TERMS_APPROVED": "true",
                    "SARVAM_EPHEMERAL_RETENTION_CONFIRMED": "true",
                    "SARVAM_API_KEY": "sk_test_never_log",
                    "DWANI_TELUGU_ROMANIZER": "sarvam",
                },
            ),
            patch.object(database, "get_cloud_audio_consent", new=AsyncMock(return_value={"accepted": True})),
            patch.object(database, "consume_user_rate_limit", new=AsyncMock(return_value=1)),
            patch.object(database, "record_usage_event", new=AsyncMock()),
            patch.object(database, "update_usage_event", new=AsyncMock()),
            patch.object(SarvamProvider, "transliterate", side_effect=fake_tx),
        ):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app), base_url="http://test") as client:
                for raw_telugu, expected in cases:
                    with patch.object(
                        main.sarvam_provider,
                        "transcribe",
                        new=AsyncMock(
                            return_value=SarvamTranscript(
                                transcript=raw_telugu,
                                language_code="te-IN",
                                language_probability=0.96,
                                provider_request_id="sarvam-auto-1",
                                sarvam_api_latency_ms=1100,
                            )
                        ),
                    ):
                        resp = await client.post(
                            "/v1/transcriptions",
                            data={
                                "language": "auto",
                                "outputMode": "codemix",
                                "targetLanguage": "Tenglish",
                                "correlationId": "corr-auto-1",
                            },
                            files={"audio": ("recording.wav", wav_bytes, "audio/wav")},
                        )
                    self.assertEqual(resp.status_code, 200)
                    data = resp.json()
                    self.assertEqual(data["transcript"], expected)
                    self.assertEqual(data["rawTranscript"], raw_telugu)
                    self.assertTrue(data["romanizedApplied"])
                    self.assertEqual(data["correlationId"], "corr-auto-1")
                    self.assertEqual(data["outputMode"], "codemix")
