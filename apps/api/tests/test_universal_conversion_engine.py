from __future__ import annotations

import json
import os
import unittest
import wave
from io import BytesIO
from unittest.mock import AsyncMock, patch

import httpx

import main
from auth import AuthenticatedUser, require_user
from db import database
from language_conversion import (
    LANGUAGE_REGISTRY,
    ConversionRouteError,
    resolve_conversion_route,
)
from sarvam_provider import SarvamProvider, SarvamTranscript
from translation_service import (
    SarvamMayuraTranslationProvider,
    TranslateRequest,
    TranslationProviderError,
)


def make_wav(seconds: int = 1) -> bytes:
    buffer = BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(16_000)
        wav.writeframes(b"\x00\x00" * (16_000 * seconds))
    return buffer.getvalue()


class ConversionRouterUnitTests(unittest.TestCase):
    def test_registry_contains_only_six_launch_languages(self) -> None:
        expected_six = {"te-IN", "hi-IN", "ta-IN", "kn-IN", "ml-IN", "en-IN"}
        self.assertEqual(set(LANGUAGE_REGISTRY.keys()), expected_six)
        for code in expected_six:
            self.assertTrue(LANGUAGE_REGISTRY[code].asr_supported)
            self.assertTrue(LANGUAGE_REGISTRY[code].translation_supported)

    def test_rule_a_same_language_same_script(self) -> None:
        for src, tgt in [("te-IN", "Telugu"), ("hi-IN", "Hindi"), ("ta-IN", "Tamil"), ("en-IN", "English")]:
            route = resolve_conversion_route(src, tgt, target_script="native", processing_mode="translate")
            self.assertEqual(route.rule, "RULE_A_IDENTITY")
            self.assertEqual(route.operations, ("asr",))
            self.assertFalse(route.requires_translation)
            self.assertFalse(route.requires_transliteration)

    def test_rule_b_same_language_roman_script(self) -> None:
        for src, tgt, script in [
            ("te-IN", "Tenglish", None),
            ("te-IN", "Tenglish", "native"),
            ("te-IN", "Telugu", "roman"),
            ("hi-IN", "Hinglish", None),
            ("ta-IN", "Tamilish", None),
            ("kn-IN", "Kanglish", None),
            ("ml-IN", "Malayamish", None),
        ]:
            route = resolve_conversion_route(src, tgt, target_script=script, processing_mode="translate")
            self.assertEqual(route.rule, "RULE_B_TRANSLITERATE")
            self.assertEqual(route.operations, ("asr", "transliterate"))
            self.assertFalse(route.requires_translation)
            self.assertTrue(route.requires_transliteration)

    def test_rule_c_different_language_native_script(self) -> None:
        for src, tgt in [
            ("te-IN", "Hindi"),
            ("te-IN", "English"),
            ("en-IN", "Telugu"),
            ("en-IN", "Hindi"),
            ("ta-IN", "Telugu"),
            ("hi-IN", "Telugu"),
            ("ml-IN", "Kannada"),
            ("kn-IN", "Tamil"),
        ]:
            route = resolve_conversion_route(src, tgt, target_script="native", processing_mode="translate")
            self.assertEqual(route.rule, "RULE_C_TRANSLATE")
            self.assertEqual(route.operations, ("asr", "translate"))
            self.assertTrue(route.requires_translation)
            self.assertFalse(route.requires_transliteration)

    def test_rule_d_different_language_roman_script(self) -> None:
        for src, tgt, script in [
            ("te-IN", "Hinglish", None),
            ("ta-IN", "Tenglish", None),
            ("ml-IN", "Kanglish", None),
            ("kn-IN", "Tanglish", None),
            ("hi-IN", "Tamilish", None),
            ("ml-IN", "Telugu", "roman"),
            ("te-IN", "Malayamish", None),
            ("ta-IN", "Hindi", "roman"),
        ]:
            route = resolve_conversion_route(src, tgt, target_script=script, processing_mode="translate")
            self.assertEqual(route.rule, "RULE_D_TRANSLATE_AND_TRANSLITERATE")
            self.assertEqual(route.operations, ("asr", "translate", "transliterate"))
            self.assertTrue(route.requires_translation)
            self.assertTrue(route.requires_transliteration)

    def test_rejects_unsupported_scripts_and_out_of_scope_languages(self) -> None:
        eng_route = resolve_conversion_route("te-IN", "English", target_script="roman", processing_mode="translate")
        self.assertEqual(eng_route.rule, "RULE_C_TRANSLATE")
        self.assertFalse(eng_route.requires_transliteration)

        for out_of_scope in ("Bengali", "Marathi", "Gujarati", "Punjabi", "Odia", "Assamese", "Klingon"):
            with self.assertRaises(ConversionRouteError) as err:
                resolve_conversion_route("te-IN", out_of_scope, target_script="native", processing_mode="translate")
            self.assertEqual(err.exception.code, "UNSUPPORTED_LANGUAGE")

        with self.assertRaises(ConversionRouteError) as script_err:
            resolve_conversion_route("te-IN", "Telugu", target_script="cyrillic", processing_mode="translate")
        self.assertEqual(script_err.exception.code, "UNSUPPORTED_SCRIPT")


class SarvamUniversalProviderTests(unittest.IsolatedAsyncioTestCase):
    async def test_rule_b_skips_mayura_and_calls_only_transliterate(self) -> None:
        calls: list[tuple[str, dict]] = []

        def handler(request: httpx.Request) -> httpx.Response:
            data = json.loads(request.read().decode("utf-8"))
            calls.append((request.url.path, data))
            if request.url.path == "/transliterate":
                return httpx.Response(200, json={"transliterated_text": "main kal office jaaunga"})
            raise AssertionError(f"Unexpected endpoint called in Rule B: {request.url.path}")

        provider = SarvamMayuraTranslationProvider()
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            with patch.dict(os.environ, {"SARVAM_API_KEY": "test-key"}):
                out, model = await provider.translate(
                    client,
                    TranslateRequest(
                        text="मैं कल office जाऊँगा",
                        source_language="Hindi",
                        target_language="Hinglish",
                    ),
                )
        self.assertGreaterEqual(len(calls), 1)
        self.assertTrue(all(path == "/transliterate" for path, _ in calls))
        self.assertEqual(model, "sarvam-transliterate")
        self.assertIn("office", out)

    async def test_rule_c_calls_only_mayura_and_never_transliterate(self) -> None:
        calls: list[str] = []

        def handler(request: httpx.Request) -> httpx.Response:
            calls.append(request.url.path)
            if request.url.path == "/translate":
                return httpx.Response(200, json={"translated_text": "मैं कल ऑफिस जाऊँगा।"})
            raise AssertionError(f"Unexpected endpoint called in Rule C: {request.url.path}")

        provider = SarvamMayuraTranslationProvider()
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            with patch.dict(os.environ, {"SARVAM_API_KEY": "test-key"}):
                out, model = await provider.translate(
                    client,
                    TranslateRequest(
                        text="నేను రేపు ఆఫీస్ కి వెళ్తాను.",
                        source_language="Telugu",
                        target_language="Hindi",
                        target_script="native",
                    ),
                )
        self.assertEqual(calls, ["/translate"])
        self.assertEqual(out, "मैं कल ऑफिस जाऊँगा।")
        self.assertEqual(model, "mayura:v1")

    async def test_rule_d_translates_first_then_transliterates_target(self) -> None:
        calls: list[tuple[str, dict]] = []

        def handler(request: httpx.Request) -> httpx.Response:
            data = json.loads(request.read().decode("utf-8"))
            calls.append((request.url.path, data))
            if request.url.path == "/translate":
                self.assertEqual(data["source_language_code"], "ta-IN")
                self.assertEqual(data["target_language_code"], "te-IN")
                return httpx.Response(200, json={"translated_text": "నేను రేపు ఆఫీసుకు వెళ్తాను."})
            raise AssertionError(f"Unexpected endpoint: {request.url.path}")

        provider = SarvamMayuraTranslationProvider()
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            with patch.dict(os.environ, {"SARVAM_API_KEY": "test-key"}):
                out, model = await provider.translate(
                    client,
                    TranslateRequest(
                        text="நான் நாளை அலுவலகத்திற்கு செல்வேன்.",
                        source_language="Tamil",
                        target_language="Telugu",
                        target_script="roman",
                    ),
                )
        self.assertEqual([p for p, _ in calls], ["/translate"])
        self.assertEqual(model, "mayura:v1+indic_romanizer")
        self.assertEqual(out, "Nenu repu office ku veltaanu.")

    async def test_rule_d_non_telugu_target_calls_mayura_then_sarvam_transliterate(self) -> None:
        calls: list[tuple[str, dict]] = []

        def handler(request: httpx.Request) -> httpx.Response:
            data = json.loads(request.read().decode("utf-8"))
            calls.append((request.url.path, data))
            if request.url.path == "/translate":
                self.assertEqual(data["source_language_code"], "te-IN")
                self.assertEqual(data["target_language_code"], "hi-IN")
                return httpx.Response(200, json={"translated_text": "मैं कल ऑफिस जाऊँगा।"})
            if request.url.path == "/transliterate":
                self.assertEqual(data["source_language_code"], "hi-IN")
                self.assertEqual(data["target_language_code"], "en-IN")
                return httpx.Response(200, json={"transliterated_text": "main kal office jaaunga."})
            raise AssertionError(f"Unexpected endpoint: {request.url.path}")

        provider = SarvamMayuraTranslationProvider()
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            with patch.dict(os.environ, {"SARVAM_API_KEY": "test-key"}):
                out, model = await provider.translate(
                    client,
                    TranslateRequest(
                        text="నేను రేపు ఆఫీస్ కి వెళ్తాను.",
                        source_language="Telugu",
                        target_language="Hindi",
                        target_script="roman",
                    ),
                )
        self.assertEqual(calls[0][0], "/translate")
        self.assertGreaterEqual(len(calls), 2)
        self.assertTrue(all(p == "/transliterate" for p, _ in calls[1:]))
        self.assertEqual(model, "mayura:v1+sarvam-transliterate")
        self.assertIn("office", out.lower())

    async def test_rule_b_telugu_uses_indic_romanizer_by_default_and_sarvam_when_configured(self) -> None:
        calls: list[str] = []

        def handler(request: httpx.Request) -> httpx.Response:
            calls.append(request.url.path)
            if request.url.path == "/transliterate":
                return httpx.Response(200, json={"transliterated_text": "nenu repu office ki velthanu."})
            raise AssertionError(f"Unexpected endpoint: {request.url.path}")

        provider = SarvamMayuraTranslationProvider()
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            with patch.dict(os.environ, {"SARVAM_API_KEY": "test-key"}, clear=False):
                os.environ.pop("DWANI_TELUGU_ROMANIZER", None)
                out_det, model_det = await provider.translate(
                    client,
                    TranslateRequest(
                        text="నేను రేపు ఆఫీస్ కి వెళ్తాను.",
                        source_language="Telugu",
                        target_language="Tenglish",
                        target_script="roman",
                    ),
                )
                self.assertEqual(calls, [])
                self.assertEqual(model_det, "indic_romanizer")
                self.assertEqual(out_det, "Nenu repu office ki veltaanu.")

            with patch.dict(
                os.environ,
                {"SARVAM_API_KEY": "test-key", "DWANI_TELUGU_ROMANIZER": "sarvam"},
            ):
                out_sarvam, model_sarvam = await provider.translate(
                    client,
                    TranslateRequest(
                        text="నేను రేపు ఆఫీస్ కి వెళ్తాను.",
                        source_language="Telugu",
                        target_language="Tenglish",
                        target_script="roman",
                    ),
                )
                self.assertEqual(calls, ["/transliterate"])
                self.assertEqual(model_sarvam, "sarvam-transliterate")
                self.assertEqual(out_sarvam, "Nenu repu office ki velthanu.")

    async def test_rule_d_error_propagates_without_fallback(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(502, json={"error": {"message": "Upstream down"}})

        provider = SarvamMayuraTranslationProvider()
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            with patch.dict(os.environ, {"SARVAM_API_KEY": "test-key"}):
                with self.assertRaises(TranslationProviderError):
                    await provider.translate(
                        client,
                        TranslateRequest(
                            text="நான் நாளை அலுவலகத்திற்கு செல்வேன்.",
                            source_language="Tamil",
                            target_language="Tenglish",
                        ),
                    )


class TranscriptionsUniversalPipelineTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self._prev_http_client = getattr(main.app.state, "http_client", None)
        self._test_http_client = httpx.AsyncClient()
        main.app.state.http_client = self._test_http_client
        main.app.dependency_overrides[require_user] = lambda: AuthenticatedUser(
            id="user-1",
            issuer="https://sgp.cloud.appwrite.io/v1",
            subject="user-1",
        )

    async def asyncTearDown(self) -> None:
        main.app.dependency_overrides.pop(require_user, None)
        await self._test_http_client.aclose()
        if self._prev_http_client is not None:
            main.app.state.http_client = self._prev_http_client
        elif hasattr(main.app.state, "http_client"):
            delattr(main.app.state, "http_client")

    async def test_transcriptions_executes_rule_b_c_d_exact_sequences(self) -> None:
        wav_bytes = make_wav(1)

        with (
            patch.dict(
                os.environ,
                {
                    "CLOUD_ASR_ENABLED": "true",
                    "SARVAM_API_KEY": "test-key",
                    "SARVAM_END_USER_TERMS_APPROVED": "true",
                    "SARVAM_EPHEMERAL_RETENTION_CONFIRMED": "true",
                },
            ),
            patch.object(database, "get_cloud_audio_consent", new=AsyncMock(return_value={"accepted": True})),
            patch.object(database, "consume_user_rate_limit", new=AsyncMock(return_value=1)),
            patch.object(database, "record_usage_event", new=AsyncMock()),
            patch.object(database, "update_usage_event", new=AsyncMock()),
        ):
            # Rule B: te-IN + targetLanguage=Telugu + targetScript=roman -> ASR then deterministic indic_romanizer ONLY
            calls_b: list[str] = []

            async def fake_tx_b(_client, text: str, src: str, tgt: str) -> dict[str, str]:
                calls_b.append(f"/transliterate:{src}->{tgt}")
                return {"transliterated_text": "nenu repu office ki veltanu."}

            with (
                patch.object(
                    main.sarvam_provider,
                    "transcribe",
                    new=AsyncMock(
                        return_value=SarvamTranscript(
                            transcript="నేను రేపు office కి వెళ్తాను.",
                            language_code="te-IN",
                            language_probability=0.95,
                            provider_request_id="req-b",
                            sarvam_api_latency_ms=400,
                        )
                    ),
                ),
                patch.object(SarvamProvider, "transliterate", side_effect=fake_tx_b),
            ):
                async with httpx.AsyncClient(
                    transport=httpx.ASGITransport(app=main.app), base_url="http://testserver"
                ) as api_client:
                    resp_b = await api_client.post(
                        "/v1/transcriptions",
                        files={"audio": ("rec.wav", wav_bytes, "audio/wav")},
                        data={
                            "language": "te-IN",
                            "outputMode": "codemix",
                            "processingMode": "translate",
                            "targetLanguage": "Telugu",
                            "targetScript": "roman",
                        },
                    )
            self.assertEqual(resp_b.status_code, 200, resp_b.text)
            body_b = resp_b.json()
            self.assertEqual(body_b["conversionRule"], "RULE_B_TRANSLITERATE")
            self.assertEqual(body_b["operationsExecuted"], ["asr", "transliterate"])
            self.assertTrue(body_b["conversionApplied"])
            self.assertEqual(body_b["transliterationProvider"], "indic_romanizer")
            self.assertEqual(body_b["transcript"], "Nenu repu office ki veltaanu.")
            self.assertEqual(calls_b, [])

            # Rule C: te-IN -> Hindi (native) -> ASR then Mayura ONLY
            calls_c: list[str] = []

            def mock_c(request: httpx.Request) -> httpx.Response:
                calls_c.append(request.url.path)
                if request.url.path == "/translate":
                    return httpx.Response(200, json={"translated_text": "मैं कल ऑफिस जाऊँगा।"})
                raise AssertionError(f"Forbidden endpoint in Rule C: {request.url.path}")

            mock_client_c = httpx.AsyncClient(transport=httpx.MockTransport(mock_c))
            main.app.state.http_client = mock_client_c
            with (
                patch.object(
                    main.sarvam_provider,
                    "transcribe",
                    new=AsyncMock(
                        return_value=SarvamTranscript(
                            transcript="నేను రేపు ఆఫీస్ కి వెళ్తాను.",
                            language_code="te-IN",
                            language_probability=0.95,
                            provider_request_id="req-c",
                            sarvam_api_latency_ms=420,
                        )
                    ),
                ),
            ):
                async with httpx.AsyncClient(
                    transport=httpx.ASGITransport(app=main.app), base_url="http://testserver"
                ) as api_client:
                    resp_c = await api_client.post(
                        "/v1/transcriptions",
                        files={"audio": ("rec.wav", wav_bytes, "audio/wav")},
                        data={
                            "language": "te-IN",
                            "outputMode": "transcribe",
                            "processingMode": "translate",
                            "targetLanguage": "Hindi",
                            "targetScript": "native",
                        },
                    )
            await mock_client_c.aclose()
            self.assertEqual(resp_c.status_code, 200, resp_c.text)
            body_c = resp_c.json()
            self.assertEqual(calls_c, ["/translate"])
            self.assertEqual(body_c["conversionRule"], "RULE_C_TRANSLATE")
            self.assertEqual(body_c["operationsExecuted"], ["asr", "translate"])
            self.assertEqual(body_c["transcript"], "मैं कल ऑफिस जाऊँगा।")

            # Rule D: ta-IN -> Telugu (Roman) -> ASR -> Mayura -> deterministic indic_romanizer
            calls_d: list[tuple[str, dict]] = []

            def mock_d(request: httpx.Request) -> httpx.Response:
                data = json.loads(request.read().decode("utf-8"))
                calls_d.append((request.url.path, data))
                if request.url.path == "/translate":
                    return httpx.Response(200, json={"translated_text": "నేను రేపు office కు వెళ్తాను."})
                raise AssertionError(f"Unexpected endpoint in Rule D: {request.url.path}")

            mock_client_d = httpx.AsyncClient(transport=httpx.MockTransport(mock_d))
            main.app.state.http_client = mock_client_d
            with (
                patch.object(
                    main.sarvam_provider,
                    "transcribe",
                    new=AsyncMock(
                        return_value=SarvamTranscript(
                            transcript="நான் நாளை office செல்வேன்.",
                            language_code="ta-IN",
                            language_probability=0.95,
                            provider_request_id="req-d",
                            sarvam_api_latency_ms=450,
                        )
                    ),
                ),
            ):
                async with httpx.AsyncClient(
                    transport=httpx.ASGITransport(app=main.app), base_url="http://testserver"
                ) as api_client:
                    resp_d = await api_client.post(
                        "/v1/transcriptions",
                        files={"audio": ("rec.wav", wav_bytes, "audio/wav")},
                        data={
                            "language": "ta-IN",
                            "outputMode": "codemix",
                            "processingMode": "translate",
                            "targetLanguage": "Telugu",
                            "targetScript": "roman",
                        },
                    )
            await mock_client_d.aclose()
            self.assertEqual(resp_d.status_code, 200, resp_d.text)
            body_d = resp_d.json()
            self.assertEqual([p for p, _ in calls_d], ["/translate"])
            self.assertEqual(body_d["conversionRule"], "RULE_D_TRANSLATE_AND_TRANSLITERATE")
            self.assertEqual(body_d["operationsExecuted"], ["asr", "translate", "transliterate"])
            self.assertEqual(body_d["transliterationProvider"], "indic_romanizer")
            self.assertEqual(body_d["intermediateTranslatedText"], "నేను రేపు office కు వెళ్తాను.")
            self.assertEqual(body_d["transcript"], "Nenu repu office ku veltaanu.")
            self.assertIn("translation_ms", body_d["stageTimingsMs"])
            self.assertIn("transliteration_ms", body_d["stageTimingsMs"])

    async def test_languages_registry_endpoint(self) -> None:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=main.app), base_url="http://testserver"
        ) as api_client:
            resp = await api_client.get("/v1/languages/registry")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        by_code = {item["code"]: item for item in data["languages"]}
        self.assertIn("te-IN", by_code)
        self.assertEqual(by_code["te-IN"]["romanLabel"], "Tenglish")

    async def test_telugu_and_english_to_hinglish_regression_and_validation(self) -> None:
        wav_bytes = make_wav(1)

        with (
            patch.dict(
                os.environ,
                {
                    "CLOUD_ASR_ENABLED": "true",
                    "SARVAM_API_KEY": "test-key",
                    "SARVAM_END_USER_TERMS_APPROVED": "true",
                    "SARVAM_EPHEMERAL_RETENTION_CONFIRMED": "true",
                },
            ),
            patch.object(database, "get_cloud_audio_consent", new=AsyncMock(return_value={"accepted": True})),
            patch.object(database, "consume_user_rate_limit", new=AsyncMock(return_value=1)),
            patch.object(database, "record_usage_event", new=AsyncMock()),
            patch.object(database, "update_usage_event", new=AsyncMock()),
        ):
            # 1. Telugu -> Hinglish even with stale targetScript="native" & outputMode="codemix":
            # Must force Saaras mode="transcribe", call Mayura(te-IN -> hi-IN), then Transliterate(hi-IN -> en-IN).
            asr_modes_seen: list[str] = []
            calls_te_hi: list[tuple[str, dict]] = []

            async def fake_asr_te(_client, _audio, _lang, mode):
                asr_modes_seen.append(mode)
                return SarvamTranscript(
                    transcript="నేను రేపు ఆఫీసుకు వెళ్తాను.",
                    language_code="te-IN",
                    language_probability=0.98,
                    provider_request_id="req-te-hi",
                    sarvam_api_latency_ms=300,
                )

            def mock_te_hi(request: httpx.Request) -> httpx.Response:
                data = json.loads(request.read().decode("utf-8"))
                calls_te_hi.append((request.url.path, data))
                if request.url.path == "/translate":
                    self.assertEqual(data["source_language_code"], "te-IN")
                    self.assertEqual(data["target_language_code"], "hi-IN")
                    return httpx.Response(200, json={"translated_text": "मैं कल ऑफिस जाऊँगा।"})
                if request.url.path == "/transliterate":
                    self.assertEqual(data["source_language_code"], "hi-IN")
                    self.assertEqual(data["target_language_code"], "en-IN")
                    self.assertNotIn("నేను", data["input"])
                    return httpx.Response(200, json={"transliterated_text": "main kal office jaaunga."})
                raise AssertionError(f"Unexpected endpoint: {request.url.path}")

            mock_client_1 = httpx.AsyncClient(transport=httpx.MockTransport(mock_te_hi))
            main.app.state.http_client = mock_client_1
            with patch.object(main.sarvam_provider, "transcribe", side_effect=fake_asr_te):
                async with httpx.AsyncClient(
                    transport=httpx.ASGITransport(app=main.app), base_url="http://testserver"
                ) as api_client:
                    resp1 = await api_client.post(
                        "/v1/transcriptions",
                        files={"audio": ("rec.wav", wav_bytes, "audio/wav")},
                        data={
                            "language": "te-IN",
                            "outputMode": "codemix",
                            "processingMode": "translate",
                            "targetLanguage": "Hinglish",
                            "targetScript": "native",
                        },
                    )
            await mock_client_1.aclose()
            self.assertEqual(resp1.status_code, 200, resp1.text)
            self.assertEqual(asr_modes_seen, ["transcribe"])
            self.assertEqual(calls_te_hi[0][0], "/translate")
            self.assertTrue(all(p == "/transliterate" for p, _ in calls_te_hi[1:]))
            b1 = resp1.json()
            self.assertEqual(b1["conversionRule"], "RULE_D_TRANSLATE_AND_TRANSLITERATE")
            self.assertEqual(b1["intermediateTranslatedText"], "मैं कल ऑफिस जाऊँगा।")
            self.assertEqual(b1["transcript"], "Main kal office jaaunga.")

            # 2. English speech (even when UI selected te-IN) -> Hinglish:
            # Must route Mayura(en-IN -> hi-IN) -> Transliterate(hi-IN -> en-IN).
            calls_en_hi: list[tuple[str, dict]] = []

            def mock_en_hi(request: httpx.Request) -> httpx.Response:
                data = json.loads(request.read().decode("utf-8"))
                calls_en_hi.append((request.url.path, data))
                if request.url.path == "/translate":
                    self.assertEqual(data["source_language_code"], "en-IN")
                    self.assertEqual(data["target_language_code"], "hi-IN")
                    return httpx.Response(200, json={"translated_text": "मैं कल ऑफिस जाऊँगा।"})
                if request.url.path == "/transliterate":
                    self.assertEqual(data["source_language_code"], "hi-IN")
                    self.assertEqual(data["target_language_code"], "en-IN")
                    return httpx.Response(200, json={"transliterated_text": "main kal office jaaunga."})
                raise AssertionError(f"Unexpected endpoint: {request.url.path}")

            mock_client_2 = httpx.AsyncClient(transport=httpx.MockTransport(mock_en_hi))
            main.app.state.http_client = mock_client_2
            with patch.object(
                main.sarvam_provider,
                "transcribe",
                new=AsyncMock(
                    return_value=SarvamTranscript(
                        transcript="I will go to the office tomorrow.",
                        language_code="te-IN",
                        language_probability=0.55,
                        provider_request_id="req-en-hi",
                        sarvam_api_latency_ms=280,
                    )
                ),
            ):
                async with httpx.AsyncClient(
                    transport=httpx.ASGITransport(app=main.app), base_url="http://testserver"
                ) as api_client:
                    resp2 = await api_client.post(
                        "/v1/transcriptions",
                        files={"audio": ("rec.wav", wav_bytes, "audio/wav")},
                        data={
                            "language": "te-IN",
                            "outputMode": "transcribe",
                            "processingMode": "translate",
                            "targetLanguage": "Hinglish",
                            "targetScript": "roman",
                        },
                    )
            await mock_client_2.aclose()
            self.assertEqual(resp2.status_code, 200, resp2.text)
            self.assertEqual(calls_en_hi[0][0], "/translate")
            self.assertEqual(resp2.json()["transcript"], "Main kal office jaaunga.")

            # 3. Screenshot failure guards:
            # 3a. Mayura returns untranslated English source -> must reject 502, never return 200.
            mock_client_3a = httpx.AsyncClient(
                transport=httpx.MockTransport(
                    lambda _req: httpx.Response(200, json={"translated_text": "I will go to the office tomorrow."})
                )
            )
            main.app.state.http_client = mock_client_3a
            with patch.object(
                main.sarvam_provider,
                "transcribe",
                new=AsyncMock(
                    return_value=SarvamTranscript(
                        transcript="I will go to the office tomorrow.",
                        language_code="en-IN",
                        language_probability=0.99,
                        provider_request_id="req-bad-pass",
                        sarvam_api_latency_ms=200,
                    )
                ),
            ):
                async with httpx.AsyncClient(
                    transport=httpx.ASGITransport(app=main.app), base_url="http://testserver"
                ) as api_client:
                    resp3a = await api_client.post(
                        "/v1/transcriptions",
                        files={"audio": ("rec.wav", wav_bytes, "audio/wav")},
                        data={
                            "language": "en-US",
                            "processingMode": "translate",
                            "targetLanguage": "Hinglish",
                        },
                    )
            await mock_client_3a.aclose()
            self.assertEqual(resp3a.status_code, 502)
            self.assertEqual(resp3a.json()["code"], "TRANSLATION_OUTPUT_INVALID")

            # 3b. Mayura returns wrong Indic script (Telugu instead of Hindi) -> must reject 502.
            mock_client_3b = httpx.AsyncClient(
                transport=httpx.MockTransport(
                    lambda _req: httpx.Response(200, json={"translated_text": "నేను రేపు ఆఫీసుకు వెళ్తాను."})
                )
            )
            main.app.state.http_client = mock_client_3b
            with patch.object(
                main.sarvam_provider,
                "transcribe",
                new=AsyncMock(
                    return_value=SarvamTranscript(
                        transcript="నేను రేపు ఆఫీసుకు వెళ్తాను.",
                        language_code="te-IN",
                        language_probability=0.99,
                        provider_request_id="req-wrong-script",
                        sarvam_api_latency_ms=200,
                    )
                ),
            ):
                async with httpx.AsyncClient(
                    transport=httpx.ASGITransport(app=main.app), base_url="http://testserver"
                ) as api_client:
                    resp3b = await api_client.post(
                        "/v1/transcriptions",
                        files={"audio": ("rec.wav", wav_bytes, "audio/wav")},
                        data={
                            "language": "te-IN",
                            "processingMode": "translate",
                            "targetLanguage": "Hinglish",
                        },
                    )
            await mock_client_3b.aclose()
            self.assertEqual(resp3b.status_code, 502)

            # 3c. Mayura timeout -> 503 TRANSLATION_PROVIDER_TIMEOUT.
            def mock_timeout(_req: httpx.Request) -> httpx.Response:
                raise httpx.ReadTimeout("Mayura timed out")

            mock_client_3c = httpx.AsyncClient(transport=httpx.MockTransport(mock_timeout))
            main.app.state.http_client = mock_client_3c
            with patch.object(
                main.sarvam_provider,
                "transcribe",
                new=AsyncMock(
                    return_value=SarvamTranscript(
                        transcript="నేను రేపు ఆఫీసుకు వెళ్తాను.",
                        language_code="te-IN",
                        language_probability=0.99,
                        provider_request_id="req-timeout",
                        sarvam_api_latency_ms=200,
                    )
                ),
            ):
                async with httpx.AsyncClient(
                    transport=httpx.ASGITransport(app=main.app), base_url="http://testserver"
                ) as api_client:
                    resp3c = await api_client.post(
                        "/v1/transcriptions",
                        files={"audio": ("rec.wav", wav_bytes, "audio/wav")},
                        data={
                            "language": "te-IN",
                            "processingMode": "translate",
                            "targetLanguage": "Hinglish",
                        },
                    )
            await mock_client_3c.aclose()
            self.assertEqual(resp3c.status_code, 503)
            self.assertEqual(resp3c.json()["code"], "TRANSLATION_PROVIDER_TIMEOUT")

            # 4. Exact screenshot regression: Telugu -> Tenglish must NEVER use Mayura
            # and must NEVER accept "Maine raaju office-Ki jaavtanale."
            from translation_service import validate_translation_output

            ok_bad, bad_reason = validate_translation_output(
                "నేను రేపు ఆఫీసుకు వెళ్తాను.",
                "Maine raaju office-Ki jaavtanale.",
                "Telugu",
                "Tenglish",
                is_roman_target=True,
                is_identity=False,
            )
            self.assertFalse(ok_bad)
            self.assertEqual(bad_reason, "tenglish_contains_hindi_or_corrupted_tokens")

            # Also verify Telugu -> Tenglish via /v1/transcriptions forces ASR mode="transcribe",
            # uses deterministic indic_romanizer, never calls /translate or /transliterate, and returns build IDs.
            te_tenglish_modes: list[str] = []

            async def fake_asr_tenglish(_client, _audio, _lang, mode):
                te_tenglish_modes.append(mode)
                return SarvamTranscript(
                    transcript="నేను రేపు ఆఫీసుకి వెళ్తాను.",
                    language_code="te-IN",
                    language_probability=0.99,
                    provider_request_id="req-te-tenglish",
                    sarvam_api_latency_ms=250,
                )

            async def forbid_tx_tenglish(_client, _text: str, _src: str, _tgt: str) -> dict[str, str]:
                raise AssertionError("Sarvam /transliterate must not be called when indic_romanizer is active")

            mock_client_4 = httpx.AsyncClient(
                transport=httpx.MockTransport(
                    lambda req: (_ for _ in ()).throw(
                        AssertionError(f"Mayura must not be called for Telugu -> Tenglish: {req.url.path}")
                    )
                )
            )
            main.app.state.http_client = mock_client_4
            with (
                patch.object(main.sarvam_provider, "transcribe", side_effect=fake_asr_tenglish),
                patch.object(SarvamProvider, "transliterate", side_effect=forbid_tx_tenglish),
            ):
                async with httpx.AsyncClient(
                    transport=httpx.ASGITransport(app=main.app), base_url="http://testserver"
                ) as api_client:
                    resp4 = await api_client.post(
                        "/v1/transcriptions",
                        files={"audio": ("rec.wav", wav_bytes, "audio/wav")},
                        data={
                            "language": "te-IN",
                            "outputMode": "codemix",
                            "processingMode": "translate",
                            "targetLanguage": "Tenglish",
                            "targetScript": "native",
                        },
                    )
            await mock_client_4.aclose()
            self.assertEqual(resp4.status_code, 200, resp4.text)
            b4 = resp4.json()
            self.assertEqual(te_tenglish_modes, ["transcribe"])
            self.assertEqual(b4["conversionRule"], "RULE_B_TRANSLITERATE")
            self.assertEqual(b4["operationsExecuted"], ["asr", "transliterate"])
            self.assertEqual(b4["transliterationProvider"], "indic_romanizer")
            self.assertEqual(b4["transcript"], "Nenu repu office ki veltaanu.")
            self.assertEqual(b4["targetScript"], "Latn")
            self.assertEqual(b4["backendBuildId"], main.BACKEND_BUILD_ID)
            self.assertEqual(b4["conversionRouterVersion"], main.CONVERSION_ROUTER_VERSION)
            self.assertIsInstance(b4["apiPid"], int)

            # 5. Realistic Tenglish positive and negative validation fixtures:
            # Valid Tenglish with hyphenated suffixes (office-ki/office-ku), -maine suffixes,
            # English "Main gate", proper nouns, numbers, punctuation, and long sentences must PASS.
            valid_tenglish_cases = [
                ("నేను రేపు ఆఫీసుకు వెళ్తాను.", "Nenu repu office ku velthanu."),
                ("నేను రేపు office-కి వెళ్తాను.", "Nenu repu office-ki velthanu."),
                ("నేను రేపు office-కు వెళ్తాను.", "Nenu repu office-ku velthanu."),
                ("సమయమైనే చెప్పండి, ఇది ముఖ్యమైన విషయం.", "Samayamaine cheppandi, idi mukhyamaina vishayam."),
                ("Main gate దగ్గర meeting ఉంది.", "Main gate daggara meeting undi."),
                ("రాజు గారు రేపు హైదరాబాద్ నుండి వస్తారు.", "Raju garu repu Hyderabad nundi vastharu."),
                (
                    "మా college meeting 2026 డిసెంబర్ 15న ఉదయం 10:30కి ఉంది, దయచేసి అందరూ time కి రండి.",
                    "Maa college meeting 2026 December 15na udayam 10:30ki undi, dayachesi andaru time ki randi.",
                ),
            ]
            for src_te, expected_teng in valid_tenglish_cases:
                ok_v, reason_v = validate_translation_output(
                    src_te,
                    expected_teng,
                    "Telugu",
                    "Tenglish",
                    is_roman_target=True,
                    is_identity=False,
                )
                self.assertTrue(ok_v, f"Valid Tenglish rejected ({reason_v}): {expected_teng}")

            # Negative cases: actual Hindi output or hybrid Hindi-corrupted output must be rejected.
            for bad_out in (
                "Maine repu office Ki jaa ta.",
                "Rupu office Ki jaantaa.",
                "Maine raaju office-Ki jaavtanale.",
                "Main kal office jaaunga.",
                "Hum kal meeting karunga.",
            ):
                ok_neg, reason_neg = validate_translation_output(
                    "నేను రేపు ఆఫీసుకు వెళ్తాను.",
                    bad_out,
                    "Telugu",
                    "Tenglish",
                    is_roman_target=True,
                    is_identity=False,
                )
                self.assertFalse(ok_neg, f"Invalid Hindi/corrupted output accepted: {bad_out}")
                self.assertEqual(reason_neg, "tenglish_contains_hindi_or_corrupted_tokens")

            # 6. Five required Telugu -> Tenglish full-sentence fixtures end-to-end via /v1/transcriptions
            # Default deterministic indic_romanizer: Mayura and Sarvam /transliterate are NEVER called.
            linguistic_fixtures_det = [
                ("రేపు ఆఫీస్ కి వెళ్తాను.", "Repu office ki veltaanu."),
                ("నేను రేపు ఆఫీసుకు వెళ్తాను.", "Nenu repu office ku veltaanu."),
                ("నేను రేపు ఆఫీసుకి వెళ్తాను.", "Nenu repu office ki veltaanu."),
                ("నేను రేపు కాలేజీకి వెళ్తాను.", "Nenu repu college ki veltaanu."),
                ("నేను మీకు రేపు రిపోర్ట్ పంపిస్తాను.", "Nenu meeku repu report pampistaanu."),
                ("ఈ రోజు మీటింగ్ ఉంది.", "Ee roju meeting undi."),
            ]
            for raw_te, expected_teng in linguistic_fixtures_det:
                async def fake_asr_det(_client, _audio, _lang, mode, text=raw_te):
                    self.assertEqual(mode, "transcribe")
                    return SarvamTranscript(
                        transcript=text,
                        language_code="te-IN",
                        language_probability=0.98,
                        provider_request_id="req-det",
                        sarvam_api_latency_ms=200,
                    )

                async def forbid_tx_det(_client, _text: str, _src: str, _tgt: str) -> dict[str, str]:
                    raise AssertionError("Sarvam /transliterate must not be called when indic_romanizer is active")

                mock_client_det = httpx.AsyncClient(
                    transport=httpx.MockTransport(
                        lambda req: (_ for _ in ()).throw(
                            AssertionError(f"Mayura must not be called for Tenglish: {req.url.path}")
                        )
                    )
                )
                main.app.state.http_client = mock_client_det
                with (
                    patch.object(main.sarvam_provider, "transcribe", side_effect=fake_asr_det),
                    patch.object(SarvamProvider, "transliterate", side_effect=forbid_tx_det),
                ):
                    async with httpx.AsyncClient(
                        transport=httpx.ASGITransport(app=main.app), base_url="http://testserver"
                    ) as api_client:
                        resp_det = await api_client.post(
                            "/v1/transcriptions",
                            files={"audio": ("rec.wav", wav_bytes, "audio/wav")},
                            data={
                                "language": "te-IN",
                                "processingMode": "translate",
                                "targetLanguage": "Tenglish",
                                "targetScript": "roman",
                            },
                        )
                await mock_client_det.aclose()
                self.assertEqual(resp_det.status_code, 200, resp_det.text)
                det_json = resp_det.json()
                self.assertEqual(det_json["transcript"], expected_teng)
                self.assertEqual(det_json["transliterationProvider"], "indic_romanizer")
                self.assertEqual(det_json["conversionRule"], "RULE_B_TRANSLITERATE")
                self.assertEqual(det_json["operationsExecuted"], ["asr", "transliterate"])
                self.assertEqual(det_json["validationStatus"], "passed_romanized")
                self.assertEqual(det_json["finalOutputSource"], "sarvam_cloud")

            # Verify DWANI_TELUGU_ROMANIZER=sarvam still routes through Sarvam /transliterate and rejects invalid outputs.
            linguistic_fixtures = [
                ("రేపు ఆఫీస్ కి వెళ్తాను.", "repu office ki veltaanu.", "Repu office ki veltaanu."),
                ("నేను రేపు కాలేజీకి వెళ్తాను.", "nenu repu kaaleji ki veltaanu.", "Nenu repu college ki veltaanu."),
                ("నేను మీకు రేపు రిపోర్ట్ పంపిస్తాను.", "nenu meeku repu riport pampisthaanu.", "Nenu meeku repu report pampisthaanu."),
                ("నేను మీతో తర్వాత మాట్లాడతాను.", "nenu meetho tarvaatha maatlaadathaanu.", "Nenu meetho tarvaatha maatlaadathaanu."),
                ("ఈ రోజు మీటింగ్ ఉంది.", "ee roju meetiing undi.", "Ee roju meeting undi."),
            ]
            with patch.dict(os.environ, {"DWANI_TELUGU_ROMANIZER": "sarvam"}):
                for raw_te, sarvam_tx_raw, expected_teng in linguistic_fixtures:
                    tx_calls: list[str] = []

                    async def fake_asr_ling(_client, _audio, _lang, mode, text=raw_te):
                        self.assertEqual(mode, "transcribe")
                        return SarvamTranscript(
                            transcript=text,
                            language_code="te-IN",
                            language_probability=0.98,
                            provider_request_id="req-ling",
                            sarvam_api_latency_ms=200,
                        )

                    async def fake_tx_ling(_client, text: str, src: str, tgt: str, out=sarvam_tx_raw, seen=tx_calls) -> dict[str, str]:
                        self.assertEqual(src, "te-IN")
                        self.assertEqual(tgt, "en-IN")
                        seen.append(text)
                        return {"transliterated_text": out}

                    mock_client_ling = httpx.AsyncClient(
                        transport=httpx.MockTransport(
                            lambda req: (_ for _ in ()).throw(
                                AssertionError(f"Mayura must not be called for Tenglish: {req.url.path}")
                            )
                        )
                    )
                    main.app.state.http_client = mock_client_ling
                    with (
                        patch.object(main.sarvam_provider, "transcribe", side_effect=fake_asr_ling),
                        patch.object(SarvamProvider, "transliterate", side_effect=fake_tx_ling),
                    ):
                        async with httpx.AsyncClient(
                            transport=httpx.ASGITransport(app=main.app), base_url="http://testserver"
                        ) as api_client:
                            resp_ling = await api_client.post(
                                "/v1/transcriptions",
                                files={"audio": ("rec.wav", wav_bytes, "audio/wav")},
                                data={
                                    "language": "te-IN",
                                    "processingMode": "translate",
                                    "targetLanguage": "Tenglish",
                                    "targetScript": "roman",
                                },
                            )
                    await mock_client_ling.aclose()
                    self.assertEqual(resp_ling.status_code, 200, resp_ling.text)
                    self.assertEqual(tx_calls, [raw_te], "Must send full sentence in a single /transliterate call")
                    ling_json = resp_ling.json()
                    self.assertEqual(ling_json["transcript"], expected_teng)
                    self.assertEqual(ling_json["transliterationProvider"], "sarvam_transliterate")
                    self.assertEqual(ling_json["conversionRule"], "RULE_B_TRANSLITERATE")
                    self.assertEqual(ling_json["operationsExecuted"], ["asr", "transliterate"])
                    self.assertEqual(ling_json["validationStatus"], "passed_romanized")
                    self.assertEqual(ling_json["finalOutputSource"], "sarvam_cloud")

                # Verify /v1/transcriptions rejects "Maine repu office Ki jaa ta." and "Rupu office Ki jaantaa." with HTTP 502
                for bad_tx_output in ("Maine repu office Ki jaa ta.", "Rupu office Ki jaantaa."):
                    async def fake_tx_bad(_client, text: str, src: str, tgt: str, out=bad_tx_output) -> dict[str, str]:
                        return {"transliterated_text": out}

                    with (
                        patch.object(
                            main.sarvam_provider,
                            "transcribe",
                            new=AsyncMock(
                                return_value=SarvamTranscript(
                                    transcript="రేపు ఆఫీస్ కి వెళ్తాను.",
                                    language_code="te-IN",
                                    language_probability=0.98,
                                    provider_request_id="req-bad-tx",
                                    sarvam_api_latency_ms=200,
                                )
                            ),
                        ),
                        patch.object(SarvamProvider, "transliterate", side_effect=fake_tx_bad),
                    ):
                        async with httpx.AsyncClient(
                            transport=httpx.ASGITransport(app=main.app), base_url="http://testserver"
                        ) as api_client:
                            resp_bad_tx = await api_client.post(
                                "/v1/transcriptions",
                                files={"audio": ("rec.wav", wav_bytes, "audio/wav")},
                                data={
                                    "language": "te-IN",
                                    "processingMode": "translate",
                                    "targetLanguage": "Tenglish",
                                    "targetScript": "roman",
                                },
                            )
                    self.assertEqual(resp_bad_tx.status_code, 502)
                    self.assertEqual(resp_bad_tx.json()["code"], "TRANSLATION_OUTPUT_INVALID")

            # 7. Cross-language 6-language sample routes via /v1/transcriptions
            cross_routes = [
                ("te-IN", "Telugu", "native", "నేను బాగున్నాను.", "te-IN", "నేను బాగున్నాను.", None, "RULE_A_IDENTITY"),
                ("te-IN", "Hindi", "native", "నేను రేపు ఆఫీసుకు వెళ్తాను.", "hi-IN", "मैं कल ऑफिस जाऊँगा।", None, "RULE_C_TRANSLATE"),
                ("en-IN", "Hindi", "native", "I will go to the office tomorrow.", "hi-IN", "मैं कल ऑफिस जाऊँगा।", None, "RULE_C_TRANSLATE"),
                ("kn-IN", "Hindi", "native", "ನಾನು ನಾಳೆ ಕಚೇರಿಗೆ ಹೋಗುತ್ತೇನೆ.", "hi-IN", "मैं कल ऑफिस जाऊँगा।", None, "RULE_C_TRANSLATE"),
                ("hi-IN", "Hinglish", "roman", "मैं कल ऑफिस जाऊँगा।", "hi-IN", "मैं कल ऑफिस जाऊँगा।", "Main kal office jaunga.", "RULE_B_TRANSLITERATE"),
                ("ta-IN", "Tenglish", "roman", "நான் நாளை அலுவலகம் செல்வேன்.", "te-IN", "నేను రేపు ఆఫీసుకు వెళ్తాను.", "Nenu repu office ku veltaanu.", "RULE_D_TRANSLATE_AND_TRANSLITERATE"),
                ("ml-IN", "Tenglish", "roman", "ഞാൻ നാളെ ഓഫീസിൽ പോകും.", "te-IN", "నేను రేపు ఆఫీసుకు వెళ్తాను.", "Nenu repu office ku veltaanu.", "RULE_D_TRANSLATE_AND_TRANSLITERATE"),
            ]
            for src_code, tgt_name, tgt_script, src_text, tgt_code, native_out, roman_out, expected_rule in cross_routes:
                def mock_cross(request: httpx.Request, n_out=native_out, r_out=roman_out) -> httpx.Response:
                    if request.url.path == "/translate":
                        return httpx.Response(200, json={"translated_text": n_out})
                    if request.url.path == "/transliterate":
                        return httpx.Response(200, json={"transliterated_text": r_out or n_out})
                    raise AssertionError(f"Unexpected endpoint: {request.url.path}")

                mock_client_cross = httpx.AsyncClient(transport=httpx.MockTransport(mock_cross))
                main.app.state.http_client = mock_client_cross
                with patch.object(
                    main.sarvam_provider,
                    "transcribe",
                    new=AsyncMock(
                        return_value=SarvamTranscript(
                            transcript=src_text,
                            language_code=src_code,
                            language_probability=0.97,
                            provider_request_id="req-cross",
                            sarvam_api_latency_ms=220,
                        )
                    ),
                ):
                    async with httpx.AsyncClient(
                        transport=httpx.ASGITransport(app=main.app), base_url="http://testserver"
                    ) as api_client:
                        resp_cross = await api_client.post(
                            "/v1/transcriptions",
                            files={"audio": ("rec.wav", wav_bytes, "audio/wav")},
                            data={
                                "language": src_code,
                                "processingMode": "translate",
                                "targetLanguage": tgt_name,
                                "targetScript": tgt_script,
                            },
                        )
                await mock_client_cross.aclose()
                self.assertEqual(resp_cross.status_code, 200, resp_cross.text)
                c_json = resp_cross.json()
                self.assertEqual(c_json["conversionRule"], expected_rule)
                self.assertTrue(c_json["conversionCompleted"])
                self.assertEqual(c_json["conversionApplied"], expected_rule != "RULE_A_IDENTITY")
                self.assertEqual(c_json["transcript"], roman_out or native_out)


class IndicRomanizerTeluguTests(unittest.TestCase):
    def test_deterministic_telugu_to_tenglish_with_loanword_normalization(self) -> None:
        from indic_romanizer import transliterate_indic_to_roman
        from translation_service import _normalize_telugu_loanword_romanizations

        cases = [
            ("నేను రేపు ఆఫీస్ కి వెళ్తాను.", "nenu repu office ki veltaanu."),
            ("నేను రేపు ఆఫీసుకు వెళ్తాను.", "nenu repu office ku veltaanu."),
            ("నేను రేపు ఆఫీసుకి వెళ్తాను.", "nenu repu office ki veltaanu."),
            ("నేను మీకు రేపు రిపోర్ట్ పంపిస్తాను.", "nenu meeku repu report pampistaanu."),
            ("ఈ రోజు మీటింగ్ ఉంది.", "ee roju meeting undi."),
            ("నేను రేపు office కి వెళ్తాను.", "nenu repu office ki veltaanu."),
            (
                "మా college meeting 2026 డిసెంబర్ 15న ఉదయం 10:30కి ఉంది, దయచేసి అందరూ time కి రండి.",
                "maa college meeting 2026 disembar 15na udayam 10:30ki undi, dayachesi andaroo time ki randi.",
            ),
            ("", ""),
        ]
        for raw_te, expected in cases:
            roman = transliterate_indic_to_roman(raw_te, "Telugu")
            normalized = _normalize_telugu_loanword_romanizations(roman, "te-IN")
            self.assertEqual(normalized, expected)
