"""Phase 2.4.2 IndicTrans2TranslationProvider unit and integration tests."""
from __future__ import annotations

import asyncio
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

API_DIR = Path(__file__).resolve().parents[1]
if str(API_DIR) not in sys.path:
    sys.path.insert(0, str(API_DIR))

import httpx  # noqa: E402

import main  # noqa: E402
from auth import AuthenticatedUser, require_user  # noqa: E402
from db import database  # noqa: E402
from translation_service import (  # noqa: E402
    IndicTrans2TranslationProvider,
    OpenSourceOpusTranslationProvider,
    TranslateRequest,
    TranslationProviderError,
    TranslationService,
)


def _has_indictrans2_stack() -> bool:
    try:
        import torch  # noqa: F401
        import transformers  # noqa: F401
        from IndicTransToolkit import IndicProcessor  # noqa: F401
        return True
    except ImportError:
        return False


def _has_cached_indictrans2_models() -> bool:
    hub = Path.home() / ".cache" / "huggingface" / "hub"
    required = (
        "models--ai4bharat--indictrans2-en-indic-dist-200M",
        "models--ai4bharat--indictrans2-indic-en-dist-200M",
        "models--ai4bharat--indictrans2-indic-indic-dist-320M",
    )
    return all((hub / name / "snapshots").exists() for name in required)


class IndicTrans2ProviderUnitTests(unittest.TestCase):
    def test_provider_selection_preserves_opus_default_and_supports_indictrans2(self) -> None:
        svc = TranslationService()
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("DWANI_TRANSLATION_PROVIDER", None)
            self.assertIsInstance(svc.provider, OpenSourceOpusTranslationProvider)
            self.assertEqual(svc.provider.provider_name, "opus_mt")

        with patch.dict(os.environ, {"DWANI_TRANSLATION_PROVIDER": "indictrans2"}):
            self.assertIsInstance(svc.provider, IndicTrans2TranslationProvider)
            self.assertEqual(svc.provider.provider_name, "indictrans2")

        with patch.dict(os.environ, {"DWANI_TRANSLATION_PROVIDER": "opus_mt"}):
            self.assertIsInstance(svc.provider, OpenSourceOpusTranslationProvider)

    def test_model_id_routing_and_configurable_overrides(self) -> None:
        provider = IndicTrans2TranslationProvider()
        self.assertEqual(
            provider._model_id_for_pair("English", "Telugu"),
            "ai4bharat/indictrans2-en-indic-dist-200M",
        )
        self.assertEqual(
            provider._model_id_for_pair("Telugu", "English"),
            "ai4bharat/indictrans2-indic-en-dist-200M",
        )
        self.assertEqual(
            provider._model_id_for_pair("Telugu", "Hindi"),
            "ai4bharat/indictrans2-indic-indic-dist-320M",
        )
        with patch.dict(
            os.environ,
            {"DWANI_INDICTRANS2_EN_INDIC_MODEL": "/opt/models/it2-en-indic"},
        ):
            self.assertEqual(
                provider._model_id_for_pair("English", "Tamil"),
                "/opt/models/it2-en-indic",
            )

    @patch.dict(sys.modules, {"transformers": MagicMock()})
    def test_lru_cache_eviction_limits_resident_models(self) -> None:
        provider = IndicTrans2TranslationProvider(max_resident_models=1)
        fake_tok = MagicMock()
        fake_mod = MagicMock()
        with (
            patch.object(provider, "_resolve_device", return_value="cpu"),
            patch("transformers.AutoTokenizer.from_pretrained", return_value=fake_tok) as tok_loader,
            patch("transformers.AutoModelForSeq2SeqLM.from_pretrained", return_value=fake_mod),
        ):
            provider._get_model("model-a")
            self.assertEqual(list(provider._models.keys()), ["model-a"])
            provider._get_model("model-a")
            self.assertEqual(tok_loader.call_count, 1)

            provider._get_model("model-b")
            self.assertEqual(list(provider._models.keys()), ["model-b"])
            self.assertEqual(len(provider._models), 1)

    def test_error_handling_and_no_silent_fallback(self) -> None:
        provider = IndicTrans2TranslationProvider()

        async def _call(req: TranslateRequest):
            async with httpx.AsyncClient() as client:
                return await provider.translate(client, req)

        with patch.object(provider, "is_configured", return_value=False):
            with self.assertRaises(TranslationProviderError) as ctx:
                asyncio.run(_call(TranslateRequest(text="Hello", source_language="English", target_language="Telugu")))
            self.assertEqual(ctx.exception.code, "TRANSLATION_NOT_CONFIGURED")
            self.assertEqual(ctx.exception.status_code, 503)

        with patch.object(provider, "is_configured", return_value=True), patch.object(provider, "_run_inference", side_effect=OSError("missing weights")):
            with self.assertRaises(TranslationProviderError) as ctx:
                asyncio.run(_call(TranslateRequest(text="Hello", source_language="English", target_language="Telugu")))
            self.assertEqual(ctx.exception.code, "TRANSLATION_PROVIDER_UNAVAILABLE")
            self.assertEqual(ctx.exception.status_code, 503)

        with patch.object(provider, "is_configured", return_value=True), patch.object(provider, "_run_inference", return_value=""):
            with self.assertRaises(TranslationProviderError) as ctx:
                asyncio.run(_call(TranslateRequest(text="Hello", source_language="English", target_language="Telugu")))
            self.assertEqual(ctx.exception.code, "TRANSLATION_PROVIDER_INVALID_RESPONSE")
            self.assertEqual(ctx.exception.status_code, 503)

        with self.assertRaises(TranslationProviderError) as ctx:
            asyncio.run(
                _call(
                    TranslateRequest(
                        text="word " * 500,
                        source_language="English",
                        target_language="Telugu",
                    )
                )
            )
        self.assertEqual(ctx.exception.code, "TRANSLATION_INPUT_TOO_LONG")
        self.assertEqual(ctx.exception.status_code, 400)

    @patch.dict(sys.modules, {"transformers": MagicMock()})
    def test_resilience_missing_corrupt_and_oom_errors(self) -> None:
        provider = IndicTrans2TranslationProvider(max_resident_models=1)

        async def _call():
            async with httpx.AsyncClient() as client:
                return await provider.translate(
                    client,
                    TranslateRequest(
                        text="Hello",
                        source_language="English",
                        target_language="Telugu",
                    ),
                )

        with patch.object(provider, "is_configured", return_value=True), patch.object(provider, "_get_processor", return_value=MagicMock()), patch.object(provider, "_resolve_device", return_value="cpu"):
            for exc in (
                FileNotFoundError("missing snapshot"),
                ValueError("corrupt safetensors header"),
                MemoryError("unable to allocate"),
            ):
                with self.subTest(exc=type(exc).__name__):
                    with patch("transformers.AutoTokenizer.from_pretrained", side_effect=exc):
                        with self.assertRaises(TranslationProviderError) as ctx:
                            asyncio.run(_call())
                        self.assertEqual(ctx.exception.code, "TRANSLATION_PROVIDER_UNAVAILABLE")
                        self.assertEqual(ctx.exception.status_code, 503)

    @patch.dict(sys.modules, {"transformers": MagicMock()})
    def test_concurrent_eviction_waits_for_in_use_model(self) -> None:
        import threading

        provider = IndicTrans2TranslationProvider(max_resident_models=1)
        entered_a = threading.Event()
        release_a = threading.Event()
        events: list[str] = []

        def fake_tok(model_id, **kwargs):
            events.append(f"load:{model_id}")
            return MagicMock()

        with (
            patch.object(provider, "_resolve_device", return_value="cpu"),
            patch("transformers.AutoTokenizer.from_pretrained", side_effect=fake_tok),
            patch("transformers.AutoModelForSeq2SeqLM.from_pretrained", return_value=MagicMock()),
        ):
            def worker_a():
                _, _, _, tracked = provider._acquire_model("model-a", track_use=True)
                events.append("use_start:model-a")
                entered_a.set()
                release_a.wait(timeout=5)
                events.append("use_end:model-a")
                if tracked:
                    provider._release_model("model-a")

            def worker_b():
                entered_a.wait(timeout=5)
                _, _, _, tracked = provider._acquire_model("model-b", track_use=True)
                events.append("use:model-b")
                if tracked:
                    provider._release_model("model-b")

            ta = threading.Thread(target=worker_a)
            tb = threading.Thread(target=worker_b)
            ta.start()
            tb.start()
            release_a.wait(timeout=0.05)
            release_a.set()
            ta.join(timeout=5)
            tb.join(timeout=5)

        self.assertLess(events.index("use_end:model-a"), events.index("use:model-b"))
        self.assertEqual(len(provider._models), 1)
        self.assertIn("model-b", provider._models)


@unittest.skipUnless(
    _has_indictrans2_stack() and _has_cached_indictrans2_models(),
    "Cached IndicTrans2 distilled models and IndicTransToolkit are required",
)
class IndicTrans2LiveCpuTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._prev_local = os.environ.get("DWANI_INDICTRANS2_LOCAL_ONLY")
        os.environ["DWANI_INDICTRANS2_LOCAL_ONLY"] = "1"
        cls.provider = IndicTrans2TranslationProvider(max_resident_models=1)
        cls.service = TranslationService(provider=cls.provider)

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._prev_local is None:
            os.environ.pop("DWANI_INDICTRANS2_LOCAL_ONLY", None)
        else:
            os.environ["DWANI_INDICTRANS2_LOCAL_ONLY"] = cls._prev_local

    def _run_translate(self, **kwargs):
        async def _call():
            async with httpx.AsyncClient() as client:
                return await self.service.translate(client, TranslateRequest(**kwargs))

        return asyncio.run(_call())

    def test_en_to_all_indic_and_indic_to_en_and_direct_indic(self) -> None:
        cases = [
            ("English", "Telugu", "I will go to the office tomorrow.", "indictrans2-en-indic-dist-200M", lambda s: any(0x0C00 <= ord(c) <= 0x0C7F for c in s)),
            ("English", "Hindi", "I will go to the office tomorrow.", "indictrans2-en-indic-dist-200M", lambda s: any(0x0900 <= ord(c) <= 0x097F for c in s)),
            ("English", "Tamil", "I will go to the office tomorrow.", "indictrans2-en-indic-dist-200M", lambda s: any(0x0B80 <= ord(c) <= 0x0BFF for c in s)),
            ("English", "Kannada", "I will go to the office tomorrow.", "indictrans2-en-indic-dist-200M", lambda s: any(0x0C80 <= ord(c) <= 0x0CFF for c in s)),
            ("English", "Malayalam", "I will go to the office tomorrow.", "indictrans2-en-indic-dist-200M", lambda s: any(0x0D00 <= ord(c) <= 0x0D7F for c in s)),
            ("Telugu", "English", "నేను రేపు ఆఫీసుకు వెళ్తాను.", "indictrans2-indic-en-dist-200M", lambda s: any("a" <= c.lower() <= "z" for c in s)),
            ("Hindi", "English", "मैं कल कार्यालय जाऊंगा।", "indictrans2-indic-en-dist-200M", lambda s: any("a" <= c.lower() <= "z" for c in s)),
            ("Tamil", "English", "நான் நாளை அலுவலகம் செல்கிறேன்.", "indictrans2-indic-en-dist-200M", lambda s: any("a" <= c.lower() <= "z" for c in s)),
            ("Kannada", "English", "ನಾನು ನಾಳೆ ಕಚೇರಿಗೆ ಹೋಗುತ್ತೇನೆ.", "indictrans2-indic-en-dist-200M", lambda s: any("a" <= c.lower() <= "z" for c in s)),
            ("Malayalam", "English", "ഞാൻ നാളെ ഓഫീസിലേക്ക് പോകും.", "indictrans2-indic-en-dist-200M", lambda s: any("a" <= c.lower() <= "z" for c in s)),
            ("Telugu", "Hindi", "నేను రేపు ఆఫీసుకు వెళ్తాను.", "indictrans2-indic-indic-dist-320M", lambda s: any(0x0900 <= ord(c) <= 0x097F for c in s)),
            ("Hindi", "Telugu", "मैं कल कार्यालय जाऊंगा।", "indictrans2-indic-indic-dist-320M", lambda s: any(0x0C00 <= ord(c) <= 0x0C7F for c in s)),
            ("Telugu", "Tamil", "నేను రేపు ఆఫీసుకు వెళ్తాను.", "indictrans2-indic-indic-dist-320M", lambda s: any(0x0B80 <= ord(c) <= 0x0BFF for c in s)),
        ]
        for src, tgt, text, expected_route, validator in cases:
            with self.subTest(src=src, tgt=tgt):
                out, prov, route = self._run_translate(
                    text=text,
                    source_language=src,
                    target_language=tgt,
                )
                self.assertEqual(prov, "indictrans2")
                self.assertEqual(route, expected_route)
                self.assertTrue(out.strip())
                self.assertTrue(validator(out), f"Unexpected script for {src}->{tgt}: {out!r}")
        self.assertLessEqual(len(self.provider._models), 1)

    def test_tenglish_and_hinglish_normalization_with_indictrans2(self) -> None:
        out_te_en, prov, route = self._run_translate(
            text="Nenu repu office ki velthanu",
            source_language="tenglish",
            target_language="English",
        )
        self.assertEqual(prov, "indictrans2")
        self.assertEqual(route, "tenglish-engine-v1+indictrans2-indic-en-dist-200M")
        self.assertIn("office", out_te_en.lower())

        out_hi_te, prov2, route2 = self._run_translate(
            text="Main kal office mein report bhejunga",
            source_language="hinglish",
            target_language="Telugu",
        )
        self.assertEqual(prov2, "indictrans2")
        self.assertEqual(route2, "hinglish-engine-v1+indictrans2-indic-indic-dist-320M")
        self.assertTrue(any(0x0C00 <= ord(c) <= 0x0C7F for c in out_hi_te))

    def test_translate_endpoint_uses_indictrans2_when_selected(self) -> None:
        async def _call_endpoint():
            user = AuthenticatedUser(id="usr_it2", issuer="test", subject="usr_it2")
            main.app.dependency_overrides[require_user] = lambda: user
            main.app.state.http_client = httpx.AsyncClient()
            try:
                with (
                    patch.dict(os.environ, {"DWANI_TRANSLATION_PROVIDER": "indictrans2"}),
                    patch.object(main.translation_service, "_indictrans2_provider", self.provider),
                    patch.object(database, "get_cloud_audio_consent", new=AsyncMock(return_value={"accepted": True})),
                    patch.object(database, "consume_user_rate_limit", new=AsyncMock(return_value=1)),
                    patch.object(database, "record_usage_event", new=AsyncMock()),
                    patch.object(database, "update_usage_event", new=AsyncMock()),
                ):
                    async with httpx.AsyncClient(
                        transport=httpx.ASGITransport(app=main.app),
                        base_url="http://test",
                    ) as client:
                        return await client.post(
                            "/v1/translate",
                            json={
                                "text": "I will go to the office tomorrow.",
                                "source_language": "English",
                                "target_language": "Telugu",
                            },
                        )
            finally:
                main.app.dependency_overrides.pop(require_user, None)
                await main.app.state.http_client.aclose()
                del main.app.state.http_client

        resp = asyncio.run(_call_endpoint())
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertEqual(body["provider"], "indictrans2")
        self.assertEqual(body["model"], "indictrans2-en-indic-dist-200M")
        self.assertTrue(any(0x0C00 <= ord(c) <= 0x0C7F for c in body["translated_text"]))


if __name__ == "__main__":
    unittest.main()
