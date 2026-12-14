"""Phase 2.3 & 2.3.1 universal language-to-language translation integration tests."""
from __future__ import annotations

import asyncio
import os
import sys
import unittest
from pathlib import Path

API_DIR = Path(__file__).resolve().parents[1]
if str(API_DIR) not in sys.path:
    sys.path.insert(0, str(API_DIR))

import httpx  # noqa: E402
from pydantic import ValidationError  # noqa: E402

from romanized_indic_engine import (  # noqa: E402
    detect_romanized_variant,
    normalize_romanized_to_native,
)
from translation_service import (  # noqa: E402
    OpenSourceOpusTranslationProvider,
    TranslateRequest,
    TranslationProviderError,
    TranslationService,
)


def _has_opus_stack() -> bool:
    try:
        import torch  # noqa: F401
        import transformers  # noqa: F401
        return True
    except ImportError:
        return False


def _has_cached_opus_models() -> bool:
    hub = Path.home() / ".cache" / "huggingface" / "hub"
    required = (
        "models--Helsinki-NLP--opus-mt-dra-en",
        "models--Helsinki-NLP--opus-mt-en-dra",
        "models--Helsinki-NLP--opus-mt-hi-en",
        "models--Helsinki-NLP--opus-mt-en-hi",
    )
    return all((hub / name).exists() for name in required)


class UniversalTranslationValidationTests(unittest.TestCase):
    def test_accepts_all_eleven_targets(self) -> None:
        all_targets = (
            "English",
            "Telugu",
            "Hindi",
            "Kannada",
            "Tamil",
            "Malayalam",
            "Tenglish",
            "Hinglish",
            "Tanglish",
            "Kanglish",
            "Malayamish",
        )
        for target in all_targets:
            req = TranslateRequest(text="Hello", target_language=target)
            self.assertEqual(req.target_language, target)

    def test_rejects_empty_and_unsupported_languages(self) -> None:
        with self.assertRaises(ValidationError):
            TranslateRequest(text="   ", target_language="Hindi")
        with self.assertRaises(ValidationError):
            TranslateRequest(text="Hello", target_language="Marathi")
        with self.assertRaises(ValidationError):
            TranslateRequest(text="Hello", source_language="Marathi", target_language="English")

    def test_same_variant_source_and_target_returns_identity(self) -> None:
        provider = OpenSourceOpusTranslationProvider()
        for variant in ("Tenglish", "Hinglish", "Tanglish", "Kanglish", "Malayamish"):
            req = TranslateRequest(
                text="Test sentence",
                source_language=variant.lower(),
                target_language=variant,
            )
            out, route = provider._translate_sync(req)
            self.assertEqual(out, "Test sentence")
            self.assertEqual(route, "identity")

    def test_oversized_input_raises_400(self) -> None:
        provider = OpenSourceOpusTranslationProvider()
        req = TranslateRequest(text="a " * 1200, source_language="english", target_language="Hindi")
        with self.assertRaises(TranslationProviderError) as ctx:
            provider._translate_sync(req)
        self.assertEqual(ctx.exception.code, "TRANSLATION_INPUT_TOO_LONG")
        self.assertEqual(ctx.exception.status_code, 400)

    def test_romanized_indic_normalization_and_preservation(self) -> None:
        # Hinglish -> Devanagari (never Telugu script), preserving URL, email, numbers, custom_terms
        hi = normalize_romanized_to_native(
            "Main kal Dwani meeting mein https://dwani.ai aur dev@dwani.ai par 2026-12-10 ko report bhejunga",
            "hinglish",
            custom_terms=["Dwani"],
        )
        self.assertIn("मैं", hi.native_script_text)
        self.assertIn("https://dwani.ai", hi.native_script_text)
        self.assertIn("dev@dwani.ai", hi.native_script_text)
        self.assertIn("2026-12-10", hi.native_script_text)
        self.assertIn("Dwani", hi.native_script_text)
        self.assertFalse(any(0x0C00 <= ord(c) <= 0x0C7F for c in hi.native_script_text))

        # Tanglish -> Tamil script
        ta = normalize_romanized_to_native(
            "Naan naalai office la API deploy pannuven",
            "tanglish",
        )
        self.assertIn("நான்", ta.native_script_text)
        self.assertIn("API", ta.native_script_text)
        self.assertTrue(any(0x0B80 <= ord(c) <= 0x0BFF for c in ta.native_script_text))

        # Kanglish -> Kannada script
        kn = normalize_romanized_to_native(
            "Naanu naale Dwanige report kalisu maadbeku",
            "kanglish",
            custom_terms=["Dwani"],
        )
        self.assertIn("ನಾನು", kn.native_script_text)
        self.assertIn("Dwani ಗೆ", kn.native_script_text)
        self.assertTrue(any(0x0C80 <= ord(c) <= 0x0CFF for c in kn.native_script_text))

        # Malayamish -> Malayalam script
        ml = normalize_romanized_to_native(
            "Njaan naale Dwanikk email ayakkam",
            "malayamish",
            custom_terms=["Dwani"],
        )
        self.assertIn("ഞാൻ", ml.native_script_text)
        self.assertIn("Dwani ക്ക്", ml.native_script_text)
        self.assertTrue(any(0x0D00 <= ord(c) <= 0x0D7F for c in ml.native_script_text))

    def test_auto_detection_distinguishes_variants_and_english(self) -> None:
        self.assertEqual(detect_romanized_variant("Main kal office mein report bhejunga"), "hinglish")
        self.assertEqual(detect_romanized_variant("Naan naalai office poren"), "tanglish")
        self.assertEqual(detect_romanized_variant("Naanu naale office ge hogthini"), "kanglish")
        self.assertEqual(detect_romanized_variant("Njaan naale office il pokum"), "malayamish")
        self.assertIsNone(detect_romanized_variant("I will send the report tomorrow morning"))
        # Single incidental marker word must not trigger false Romanized detection
        self.assertIsNone(detect_romanized_variant("Please wear a sari to the event"))
        self.assertIsNone(detect_romanized_variant("The kal schedule is finalized"))

    def test_spelling_variations_across_variants(self) -> None:
        self.assertEqual(
            normalize_romanized_to_native("Main nahi aaunga", "hinglish").native_script_text,
            normalize_romanized_to_native("Main nahin aaunga", "hinglish").native_script_text,
        )
        self.assertEqual(
            normalize_romanized_to_native("Naan illa", "tanglish").native_script_text,
            normalize_romanized_to_native("Naan illai", "tanglish").native_script_text,
        )
        self.assertEqual(
            normalize_romanized_to_native("Naanu hogthini", "kanglish").native_script_text,
            normalize_romanized_to_native("Naanu hoguttene", "kanglish").native_script_text,
        )
        self.assertEqual(
            normalize_romanized_to_native("Njaan pokum", "malayamish").native_script_text,
            normalize_romanized_to_native("Njan pokum", "malayamish").native_script_text,
        )

    @patch.object(OpenSourceOpusTranslationProvider, "is_configured", return_value=True)
    def test_model_failures_timeouts_and_empty_outputs(self) -> None:
        from unittest.mock import patch

        provider = OpenSourceOpusTranslationProvider()

        async def _call(req: TranslateRequest):
            async with httpx.AsyncClient() as client:
                return await provider.translate(client, req)

        req = TranslateRequest(text="Hello", source_language="English", target_language="Hindi")
        with patch.object(provider, "is_configured", return_value=True), patch.object(provider, "_run_hop", side_effect=TimeoutError("timed out")):
            with self.assertRaises(TranslationProviderError) as ctx:
                asyncio.run(_call(req))
            self.assertEqual(ctx.exception.code, "TRANSLATION_PROVIDER_UNAVAILABLE")
            self.assertEqual(ctx.exception.status_code, 503)

        with patch.object(provider, "_run_hop", return_value=""):
            with self.assertRaises(TranslationProviderError) as ctx:
                asyncio.run(_call(req))
            self.assertEqual(ctx.exception.code, "TRANSLATION_PROVIDER_INVALID_RESPONSE")
            self.assertEqual(ctx.exception.status_code, 503)


@unittest.skipUnless(
    _has_opus_stack() and _has_cached_opus_models(),
    "Local OPUS-MT cached models and torch/transformers are required",
)
class UniversalOpusTranslationLiveModelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._prev_local_only = os.environ.get("DWANI_OPUS_LOCAL_ONLY")
        os.environ["DWANI_OPUS_LOCAL_ONLY"] = "1"
        cls.provider = OpenSourceOpusTranslationProvider()
        cls.service = TranslationService(provider=cls.provider)

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._prev_local_only is None:
            os.environ.pop("DWANI_OPUS_LOCAL_ONLY", None)
        else:
            os.environ["DWANI_OPUS_LOCAL_ONLY"] = cls._prev_local_only

    def _run_translate(self, **kwargs):
        async def _call():
            async with httpx.AsyncClient() as client:
                return await self.service.translate(client, TranslateRequest(**kwargs))

        return asyncio.run(_call())

    def test_canonical_direct_and_pivot_routes(self) -> None:
        cases = [
            ("Telugu", "English", "నేను రేపు ఆఫీసుకు వెళ్తాను.", lambda s: any("a" <= c.lower() <= "z" for c in s)),
            ("English", "Telugu", "I will go to the office tomorrow.", lambda s: any(0x0C00 <= ord(c) <= 0x0C7F for c in s)),
            ("English", "Hindi", "I will go to the office tomorrow.", lambda s: any(0x0900 <= ord(c) <= 0x097F for c in s)),
            ("Hindi", "English", "मैं कल कार्यालय जाऊंगा।", lambda s: any("a" <= c.lower() <= "z" for c in s)),
            ("English", "Tamil", "I will go to the office tomorrow.", lambda s: any(0x0B80 <= ord(c) <= 0x0BFF for c in s)),
            ("English", "Kannada", "I will go to the office tomorrow.", lambda s: any(0x0C80 <= ord(c) <= 0x0CFF for c in s)),
            ("English", "Malayalam", "I will go to the office tomorrow.", lambda s: any(0x0D00 <= ord(c) <= 0x0D7F for c in s)),
            ("Telugu", "Hindi", "నేను రేపు ఆఫీసుకు వెళ్తాను.", lambda s: any(0x0900 <= ord(c) <= 0x097F for c in s)),
            ("Hindi", "Telugu", "मैं कल कार्यालय जाऊंगा।", lambda s: any(0x0C00 <= ord(c) <= 0x0C7F for c in s)),
            ("Telugu", "Tamil", "నేను రేపు ఆఫీసుకు వెళ్తాను.", lambda s: any(0x0B80 <= ord(c) <= 0x0BFF for c in s)),
        ]
        for src, tgt, text, validator in cases:
            with self.subTest(src=src, tgt=tgt):
                translated, provider_name, route = self._run_translate(
                    text=text,
                    source_language=src,
                    target_language=tgt,
                )
                self.assertTrue(translated.strip(), f"Empty output for {src}->{tgt}")
                self.assertTrue(validator(translated), f"Unexpected script for {src}->{tgt}: {translated!r}")
                self.assertEqual(provider_name, "opus_mt")
                self.assertTrue(route)

    def test_bidirectional_romanized_translation_routes(self) -> None:
        # Tenglish <-> Hindi, Hinglish <-> Telugu
        te_hi, _, route_te_hi = self._run_translate(
            text="Nenu repu office ki velthanu",
            source_language="tenglish",
            target_language="Hindi",
        )
        self.assertTrue(any(0x0900 <= ord(c) <= 0x097F for c in te_hi))
        self.assertEqual(route_te_hi, "tenglish-engine-v1+opus-mt-dra-en+opus-mt-en-hi")

        hi_te_rom, _, route_hi_te_rom = self._run_translate(
            text="मैं कल कार्यालय जाऊंगा।",
            source_language="Hindi",
            target_language="Tenglish",
        )
        self.assertTrue(hi_te_rom.isascii() and hi_te_rom.strip())
        self.assertEqual(route_hi_te_rom, "opus-mt-hi-en+opus-mt-en-dra+translit->tenglish")

        hing_te, _, route_hing_te = self._run_translate(
            text="Main kal office mein report bhejunga",
            source_language="hinglish",
            target_language="Telugu",
        )
        self.assertTrue(any(0x0C00 <= ord(c) <= 0x0C7F for c in hing_te))
        self.assertEqual(route_hing_te, "hinglish-engine-v1+opus-mt-hi-en+opus-mt-en-dra")

        te_hing, _, route_te_hing = self._run_translate(
            text="నేను రేపు ఆఫీసుకు వెళ్తాను.",
            source_language="Telugu",
            target_language="Hinglish",
        )
        self.assertTrue(te_hing.isascii() and te_hing.strip())
        self.assertEqual(route_te_hing, "opus-mt-dra-en+opus-mt-en-hi+translit->hinglish")

        # Tanglish, Kanglish, Malayamish -> English & cross-variant
        ta_en, _, route_ta_en = self._run_translate(
            text="Naan naalai office poren",
            source_language="tanglish",
            target_language="English",
        )
        self.assertTrue(any("a" <= c.lower() <= "z" for c in ta_en))
        self.assertEqual(route_ta_en, "tanglish-engine-v1+opus-mt-dra-en")

        kn_en, _, route_kn_en = self._run_translate(
            text="Naanu naale office ge hogthini",
            source_language="kanglish",
            target_language="English",
        )
        self.assertTrue(any("a" <= c.lower() <= "z" for c in kn_en))
        self.assertEqual(route_kn_en, "kanglish-engine-v1+opus-mt-dra-en")

        ml_en, _, route_ml_en = self._run_translate(
            text="Njaan naale office il pokum",
            source_language="malayamish",
            target_language="English",
        )
        self.assertTrue(any("a" <= c.lower() <= "z" for c in ml_en))
        self.assertEqual(route_ml_en, "malayamish-engine-v1+opus-mt-dra-en")

        hing_teng, _, route_hing_teng = self._run_translate(
            text="Main kal office mein report bhejunga",
            source_language="hinglish",
            target_language="Tenglish",
        )
        self.assertTrue(hing_teng.isascii() and hing_teng.strip())
        self.assertIn("translit->tenglish", route_hing_teng)

        # Reverse & cross-variant directions for Tanglish, Kanglish, Malayamish
        reverse_cases = [
            ("English", "Tanglish", "Please deploy the API update before the morning standup."),
            ("English", "Kanglish", "Please deploy the API update before the morning standup."),
            ("English", "Malayamish", "Please deploy the API update before the morning standup."),
            ("Tanglish", "Hindi", "Naan naalai office la API deploy pannuven"),
            ("Hindi", "Tanglish", "मैं कल कार्यालय जाऊंगा।"),
            ("Kanglish", "Telugu", "Naanu naale office ge hogthini"),
            ("Telugu", "Kanglish", "నేను రేపు ఆఫీసుకు వెళ్తాను."),
            ("Malayamish", "Hindi", "Njaan naale office il pokum"),
            ("Hindi", "Malayamish", "मैं कल कार्यालय जाऊंगा।"),
        ]
        for src, tgt, text in reverse_cases:
            with self.subTest(src=src, tgt=tgt):
                out, _, route = self._run_translate(
                    text=text,
                    source_language=src,
                    target_language=tgt,
                )
                self.assertTrue(out.strip(), f"Empty output for {src}->{tgt}")
                self.assertTrue(route)

    def test_romanized_variant_targets(self) -> None:
        cases = [
            ("Telugu", "Tenglish", "నేను రేపు ఆఫీసుకు వెళ్తాను"),
            ("Hindi", "Hinglish", "मैं कल कार्यालय जाऊंगा"),
            ("Tamil", "Tanglish", "நான் நாளை அலுவலகம் செல்வேன்"),
            ("Kannada", "Kanglish", "ನಾನು ನಾಳೆ ಕಚೇರಿಗೆ ಹೋಗುತ್ತೇನೆ"),
            ("Malayalam", "Malayamish", "ഞാൻ നാളെ ഓഫീസിലേക്ക് പോകും"),
            ("English", "Hinglish", "I will go to the office tomorrow."),
        ]
        for src, tgt, text in cases:
            with self.subTest(src=src, tgt=tgt):
                translated, _, _ = self._run_translate(
                    text=text,
                    source_language=src,
                    target_language=tgt,
                )
                self.assertTrue(translated.strip())
                self.assertTrue(translated.isascii(), f"Expected ASCII Romanized output for {src}->{tgt}: {translated!r}")

    def test_preserves_numbers_and_custom_terms(self) -> None:
        translated, _, _ = self._run_translate(
            text="Nenu 2026-12-15 naadu Dwani meeting lo 45 minutes untanu",
            source_language="tenglish",
            target_language="Telugu",
            custom_terms=["Dwani"],
        )
        self.assertIn("2026-12-15", translated)
        self.assertIn("45", translated)
        self.assertIn("Dwani", translated)

    def test_long_text_translation(self) -> None:
        long_text = (
            "I will go to the office tomorrow morning at 9 AM. "
            "After the team meeting, I will review the project report and send the final summary."
        )
        translated, _, _ = self._run_translate(
            text=long_text,
            source_language="English",
            target_language="Hindi",
        )
        self.assertTrue(any(0x0900 <= ord(c) <= 0x097F for c in translated))


if __name__ == "__main__":
    unittest.main()
