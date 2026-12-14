from __future__ import annotations

import os
import unittest
from unittest.mock import AsyncMock, patch

import httpx
from pydantic import ValidationError

import main
from auth import AuthenticatedUser, require_user
from db import database
from translation_service import (
    OpenAICompatibleTranslationProvider,
    OpenSourceOpusTranslationProvider,
    SarvamMayuraTranslationProvider,
    TranslateRequest,
    TranslationProviderError,
    TranslationService,
    _transliterate_preserving_english,
    active_transliteration_provider,
)


class TranslateContractTests(unittest.TestCase):
    def test_rejects_blank_and_oversized_input(self) -> None:
        with self.assertRaises(ValidationError):
            TranslateRequest(text="   ", target_language="Telugu")
        with self.assertRaises(ValidationError):
            TranslateRequest(text="a" * 5001, target_language="Telugu")

    def test_rejects_unsupported_and_same_source_target_languages(self) -> None:
        for bad_target in ("Marathi", "Bengali", "Unknown"):
            with self.assertRaises(ValidationError):
                TranslateRequest(text="Hello", target_language=bad_target)

        for variant_target in ("Tenglish", "Hinglish", "Tanglish", "Kanglish", "Malayamish"):
            req = TranslateRequest(text="Hello", target_language=variant_target)
            self.assertEqual(req.target_language, variant_target)
        for bad_source in ("Marathi", "Bengali", "Klingon"):
            with self.assertRaises(ValidationError):
                TranslateRequest(text="Hello", source_language=bad_source, target_language="English")
        for same in ("English", "Telugu", "Hindi", "Kannada", "Tamil", "Malayalam"):
            with self.assertRaises(ValidationError):
                TranslateRequest(text="Hello", source_language=same, target_language=same)

    def test_allows_codemixed_into_canonical_targets_and_auto(self) -> None:
        req1 = TranslateRequest(
            text="Nenu repu office ki velthanu",
            source_language="tenglish",
            target_language="English",
        )
        self.assertEqual(req1.source_language, "tenglish")
        self.assertEqual(req1.target_language, "English")

        req2 = TranslateRequest(
            text="Nenu repu office ki velthanu",
            source_language="tenglish",
            target_language="Telugu",
        )
        self.assertEqual(req2.target_language, "Telugu")

        req3 = TranslateRequest(text="Hello", source_language="auto", target_language="Hindi")
        self.assertEqual(req3.source_language, "auto")


class SarvamMayuraAdapterTests(unittest.IsolatedAsyncioTestCase):
    async def test_defaults_to_formal_mode_and_honors_explicit_style(self) -> None:
        captured_payloads: list[dict] = []

        def handler(request: httpx.Request) -> httpx.Response:
            import json
            payload = json.loads(request.content.decode("utf-8"))
            captured_payloads.append(payload)
            translated = (
                "ನಾನು ನಾಳೆ ಕಚೇರಿಗೆ ಹೋಗುತ್ತೇನೆ."
                if payload["target_language_code"] == "kn-IN"
                else "நான் நாளை அலுவலகத்திற்குச் செல்வேன்."
            )
            return httpx.Response(200, json={"translated_text": translated})

        with patch.dict(os.environ, {"SARVAM_API_KEY": "sarvam-test-secret"}):
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                await SarvamMayuraTranslationProvider().translate(
                    client,
                    TranslateRequest(
                        text="నేను రేపు ఆఫీస్ కి వెళ్తాను.",
                        source_language="Telugu",
                        target_language="Kannada",
                    ),
                )
                await SarvamMayuraTranslationProvider().translate(
                    client,
                    TranslateRequest(
                        text="నేను రేపు ఆఫీస్ కి వెళ్తాను.",
                        source_language="Telugu",
                        target_language="Tamil",
                        translation_mode="modern-colloquial",
                    ),
                )

        self.assertEqual(captured_payloads[0]["mode"], "formal")
        self.assertEqual(captured_payloads[1]["mode"], "modern-colloquial")

    async def test_translates_tenglish_and_indic_benchmark_pairs(self) -> None:
        pairs = [
            ("Telugu", "English", "నేను రేపు ఆఫీసుకు వెళ్తాను.", "I will go to the office tomorrow."),
            ("tenglish", "English", "Nenu repu office ki velthanu", "I will go to the office tomorrow."),
            ("tenglish", "Telugu", "Nenu repu office ki velthanu", "నేను రేపు ఆఫీసుకు వెళ్తాను."),
            ("tenglish", "English", "Meeting ayyaka nenu meeku update isthanu.", "I will update you after the meeting."),
            ("English", "Telugu", "I will call you after reaching home.", "నేను ఇంటికి చేరుకున్న తర్వాత నీకు ఫోన్ చేస్తాను."),
            ("Hindi", "English", "मैं कल ऑफिस जाऊँगा।", "I will go to the office tomorrow."),
        ]
        for src, tgt, text, expected in pairs:
            def handler(_: httpx.Request, out=expected) -> httpx.Response:
                return httpx.Response(200, json={"translated_text": out})

            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                with patch.dict(os.environ, {"SARVAM_API_KEY": "sarvam-test-secret"}):
                    out, model = await SarvamMayuraTranslationProvider().translate(
                        client,
                        TranslateRequest(text=text, source_language=src, target_language=tgt),
                    )
            self.assertEqual(out, expected)
            self.assertEqual(model, "mayura:v1")

    async def test_handles_timeout_credentials_rate_limit_malformed_and_length(self) -> None:
        req = TranslateRequest(text="Hello", source_language="English", target_language="Telugu")

        def timeout_handler(_: httpx.Request) -> httpx.Response:
            raise httpx.ReadTimeout("timed out")

        async with httpx.AsyncClient(transport=httpx.MockTransport(timeout_handler)) as client:
            with patch.dict(os.environ, {"SARVAM_API_KEY": "sk_secret_123"}):
                with self.assertRaises(TranslationProviderError) as ctx:
                    await SarvamMayuraTranslationProvider().translate(client, req)
        self.assertEqual(ctx.exception.code, "TRANSLATION_PROVIDER_TIMEOUT")
        self.assertNotIn("sk_secret_123", ctx.exception.message)

        for status, expected_code in [
            (401, "TRANSLATION_PROVIDER_CREDENTIALS"),
            (402, "TRANSLATION_PROVIDER_QUOTA_EXHAUSTED"),
            (429, "TRANSLATION_PROVIDER_RATE_LIMITED"),
            (500, "TRANSLATION_PROVIDER_UNAVAILABLE"),
        ]:
            async with httpx.AsyncClient(
                transport=httpx.MockTransport(lambda _, s=status: httpx.Response(s))
            ) as client:
                with patch.dict(os.environ, {"SARVAM_API_KEY": "sk_secret_123"}):
                    with self.assertRaises(TranslationProviderError) as ctx:
                        await SarvamMayuraTranslationProvider().translate(client, req)
            self.assertEqual(ctx.exception.code, expected_code)
            self.assertNotIn("sk_secret_123", ctx.exception.message)

        async with httpx.AsyncClient(
            transport=httpx.MockTransport(lambda _: httpx.Response(200, json={"translated_text": "   "}))
        ) as client:
            with patch.dict(os.environ, {"SARVAM_API_KEY": "sk_secret_123"}):
                with self.assertRaises(TranslationProviderError) as ctx:
                    await SarvamMayuraTranslationProvider().translate(client, req)
        self.assertEqual(ctx.exception.code, "TRANSLATION_PROVIDER_INVALID_RESPONSE")

        # A successful HTTP response can still contain a valid JSON value of the
        # wrong shape (for example, a list). It must become a controlled provider
        # error rather than leaking AttributeError as an API 500.
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(lambda _: httpx.Response(200, json=["unexpected", "shape"]))
        ) as client:
            with patch.dict(os.environ, {"SARVAM_API_KEY": "sk_secret_123"}):
                with self.assertRaises(TranslationProviderError) as ctx:
                    await SarvamMayuraTranslationProvider().translate(client, req)
        self.assertEqual(ctx.exception.code, "TRANSLATION_PROVIDER_INVALID_RESPONSE")

        long_req = TranslateRequest(text="a" * 1001, source_language="English", target_language="Telugu")
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda _: httpx.Response(200))) as client:
            with patch.dict(os.environ, {"SARVAM_API_KEY": "sk_secret_123"}):
                with self.assertRaises(TranslationProviderError) as ctx:
                    await SarvamMayuraTranslationProvider().translate(client, long_req)
        self.assertEqual(ctx.exception.code, "TRANSLATION_INPUT_TOO_LONG")
        self.assertEqual(ctx.exception.status_code, 400)


class TranslateRouteTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.user = AuthenticatedUser(
            id="translate-user-1",
            issuer="https://identity.example.test/",
            subject="translate-user-1",
        )
        main.app.dependency_overrides[require_user] = lambda: self.user
        main.app.state.http_client = object()

    async def asyncTearDown(self) -> None:
        main.app.dependency_overrides.clear()
        if hasattr(main.app.state, "http_client"):
            del main.app.state.http_client

    async def test_cors_preflight_allows_windows_dev_origin_and_idempotency_key(self) -> None:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app), base_url="http://test") as client:
            resp = await client.options(
                "/v1/translate",
                headers={
                    "Origin": "http://127.0.0.1:1420",
                    "Access-Control-Request-Method": "POST",
                    "Access-Control-Request-Headers": "authorization,content-type,idempotency-key",
                },
            )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.headers.get("access-control-allow-origin"), "http://127.0.0.1:1420")
        allowed_headers = (resp.headers.get("access-control-allow-headers") or "").lower()
        self.assertIn("idempotency-key", allowed_headers)

    async def test_requires_auth_consent_and_configuration(self) -> None:
        main.app.dependency_overrides.pop(require_user, None)
        with patch.dict(
            os.environ,
            {
                "APPWRITE_ENDPOINT": "https://appwrite.example.test/v1",
                "APPWRITE_PROJECT_ID": "dwani-test",
            },
        ):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app), base_url="http://test") as client:
                unauth = await client.post(
                    "/v1/translate",
                    json={"text": "Hello", "target_language": "Telugu"},
                )
        self.assertEqual(unauth.status_code, 401)

        main.app.dependency_overrides[require_user] = lambda: self.user
        with patch.object(main.translation_service, "is_configured", return_value=False):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app), base_url="http://test") as client:
                unconfigured = await client.post(
                    "/v1/translate",
                    json={"text": "Hello", "target_language": "Telugu"},
                )
        self.assertEqual(unconfigured.status_code, 503)
        self.assertEqual(unconfigured.json()["code"], "TRANSLATION_NOT_CONFIGURED")

        with (
            patch.object(main.translation_service, "is_configured", return_value=True),
            patch.object(database, "get_cloud_audio_consent", new=AsyncMock(return_value={"accepted": False})),
        ):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app), base_url="http://test") as client:
                no_consent = await client.post(
                    "/v1/translate",
                    json={"text": "Hello", "target_language": "Telugu"},
                )
        self.assertEqual(no_consent.status_code, 403)
        self.assertEqual(no_consent.json()["code"], "CLOUD_PROCESSING_CONSENT_REQUIRED")

    async def test_success_usage_metering_and_idempotent_retry_key(self) -> None:
        with (
            patch.object(main.translation_service, "is_configured", return_value=True),
            patch.object(database, "get_cloud_audio_consent", new=AsyncMock(return_value={"accepted": True})),
            patch.object(database, "consume_user_rate_limit", new=AsyncMock(return_value=1)),
            patch.object(database, "record_usage_event", new=AsyncMock()) as reserve,
            patch.object(database, "update_usage_event", new=AsyncMock()) as finalize,
            patch.object(
                main.translation_service,
                "translate",
                new=AsyncMock(return_value=("I will go to the office tomorrow.", "sarvam_mayura", "mayura:v1")),
            ),
        ):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app), base_url="http://test") as client:
                r1 = await client.post(
                    "/v1/translate",
                    headers={"Idempotency-Key": "session-key-1"},
                    json={"text": "Nenu repu office ki velthanu", "source_language": "tenglish", "target_language": "English"},
                )
                r2 = await client.post(
                    "/v1/translate",
                    headers={"Idempotency-Key": "session-key-1"},
                    json={"text": "Nenu repu office ki velthanu", "source_language": "tenglish", "target_language": "English"},
                )
        self.assertEqual(r1.status_code, 200)
        self.assertEqual(r2.status_code, 200)
        p1 = r1.json()
        p2 = r2.json()
        self.assertEqual(p1["translated_text"], "I will go to the office tomorrow.")
        self.assertEqual(p1["provider"], "sarvam_mayura")
        self.assertEqual(p1["request_id"], p2["request_id"])
        self.assertEqual(reserve.await_args.args[1], "translate-user-1")
        self.assertEqual(reserve.await_args.args[3], "tenglish->English")
        self.assertEqual(finalize.await_args.args[-1], "succeeded")


class OpenSourceOpusProviderTests(unittest.IsolatedAsyncioTestCase):
    def test_default_service_selects_free_opus_mt_not_paid_provider(self) -> None:
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("DWANI_TRANSLATION_PROVIDER", None)
            svc = TranslationService()
            self.assertEqual(svc.provider.provider_name, "opus_mt")

    def test_detects_indic_scripts_for_auto_source(self) -> None:
        provider = OpenSourceOpusTranslationProvider()
        self.assertEqual(provider._detect_script_source("నేను రేపు ఆఫీసుకు వెళ్తాను."), "Telugu")
        self.assertEqual(provider._detect_script_source("मैं कल ऑफिस जाऊँगा।"), "Hindi")
        self.assertEqual(provider._detect_script_source("ನಾನು ನಾಳೆ ಕಚೇರಿಗೆ ಹೋಗುತ್ತೇನೆ"), "Kannada")
        self.assertEqual(provider._detect_script_source("நான் நாளை அலுவலகம் செல்கிறேன்"), "Tamil")
        self.assertEqual(provider._detect_script_source("ഞാൻ നാളെ ഓഫീസിൽ പോകും"), "Malayalam")
        self.assertEqual(provider._detect_script_source("Hello world"), "English")

    async def test_routes_hinglish_via_language_specific_normalizer_without_telugu_script(self) -> None:
        provider = OpenSourceOpusTranslationProvider()
        req = TranslateRequest(
            text="Kal office jaakar report bheja",
            source_language="hinglish",
            target_language="Hindi",
        )
        async with httpx.AsyncClient() as client:
            out, model = await provider.translate(client, req)
        self.assertIn("कल", out)
        self.assertEqual(model, "hinglish-engine-v1")
        self.assertFalse(any(0x0C00 <= ord(c) <= 0x0C7F for c in out))

    async def test_real_opus_mt_inference_when_cached(self) -> None:
        provider = OpenSourceOpusTranslationProvider()
        if not provider.is_configured():
            self.skipTest("OPUS-MT dependencies not installed")
        with patch.dict(os.environ, {"DWANI_OPUS_LOCAL_ONLY": "1"}):
            async with httpx.AsyncClient() as client:
                try:
                    te_en, m1 = await provider.translate(
                        client,
                        TranslateRequest(
                            text="నేను రేపు ఆఫీసుకు వెళ్తాను.",
                            source_language="Telugu",
                            target_language="English",
                        ),
                    )
                    en_te, m2 = await provider.translate(
                        client,
                        TranslateRequest(
                            text="I will call you after reaching home.",
                            source_language="English",
                            target_language="Telugu",
                        ),
                    )
                    hi_en, m3 = await provider.translate(
                        client,
                        TranslateRequest(
                            text="मैं कल ऑफिस जाऊँगा।",
                            source_language="Hindi",
                            target_language="English",
                        ),
                    )
                except Exception as exc:
                    self.skipTest(f"Cached OPUS-MT models not present locally: {exc}")
        self.assertIn("office", te_en.lower())
        self.assertTrue(any("\u0c00" <= c <= "\u0c7f" for c in en_te))
        self.assertIn("office", hi_en.lower())
        self.assertEqual(m1, "opus-mt-dra-en")
        self.assertEqual(m2, "opus-mt-en-dra")
        self.assertEqual(m3, "opus-mt-hi-en")


if __name__ == "__main__":
    unittest.main()


class DeterministicRomanizerProviderTests(unittest.IsolatedAsyncioTestCase):
    async def test_tamil_and_kannada_use_deterministic_romanizer_without_sarvam_calls(self) -> None:
        with patch.dict(
            os.environ,
            {
                "DWANI_TAMIL_ROMANIZER": "indic_romanizer",
                "DWANI_KANNADA_ROMANIZER": "indic_romanizer",
            },
        ):
            self.assertEqual(active_transliteration_provider("ta-IN"), "indic_romanizer")
            self.assertEqual(active_transliteration_provider("kn-IN"), "indic_romanizer")
            async with httpx.AsyncClient(
                transport=httpx.MockTransport(
                    lambda _: (_ for _ in ()).throw(AssertionError("Sarvam must not be called"))
                )
            ) as client:
                tamil = await _transliterate_preserving_english(
                    client, "நான் நாளை office-க்கு வருகிறேன்.", "ta-IN"
                )
                kannada = await _transliterate_preserving_english(
                    client, "ನಾನು ನಾಳೆ office ಗೆ ಬರುತ್ತೇನೆ.", "kn-IN"
                )

        self.assertIn("naan", tamil.lower())
        self.assertIn("naalai", tamil.lower())
        self.assertIn("office", tamil.lower())
        self.assertIn("naanu", kannada.lower())
        self.assertIn("naale", kannada.lower())
        self.assertIn("office", kannada.lower())

    def test_tamil_and_kannada_can_explicitly_use_sarvam_romanizer(self) -> None:
        with patch.dict(
            os.environ,
            {
                "DWANI_TAMIL_ROMANIZER": "sarvam",
                "DWANI_KANNADA_ROMANIZER": "sarvam",
            },
        ):
            self.assertEqual(active_transliteration_provider("ta-IN"), "sarvam_transliterate")
            self.assertEqual(active_transliteration_provider("kn-IN"), "sarvam_transliterate")
