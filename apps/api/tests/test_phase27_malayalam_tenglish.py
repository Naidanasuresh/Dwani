"""Phase 2.7 regression tests for Malayalam & Tenglish language identity, routing, and output validation."""
from __future__ import annotations

from pathlib import Path
import sys
import unittest
from unittest.mock import patch

import httpx

API_DIR = Path(__file__).resolve().parents[1]
if str(API_DIR) not in sys.path:
    sys.path.insert(0, str(API_DIR))

from indic_romanizer import transliterate_indic_to_roman  # noqa: E402
from translation_service import (  # noqa: E402
    OpenSourceOpusTranslationProvider,
    TranslateRequest,
    TranslationProviderError,
    TranslationService,
    validate_translation_output,
)


class Phase27MalayalamAndTenglishTests(unittest.IsolatedAsyncioTestCase):
    def test_ordinary_english_is_rejected_as_tenglish_output_while_loanwords_pass(self) -> None:
        ok_plain_en, reason_plain_en = validate_translation_output(
            "నేను రేపు కాలేజీకి వెళ్తాను.",
            "I will go to college tomorrow.",
            "Telugu",
            "Tenglish",
            is_roman_target=True,
        )
        self.assertFalse(ok_plain_en)
        self.assertEqual(reason_plain_en, "roman_target_looks_like_plain_english")

        ok_tenglish, reason_tenglish = validate_translation_output(
            "I will go to college tomorrow.",
            "Nenu repu college ki velthanu.",
            "English",
            "Tenglish",
            is_roman_target=True,
        )
        self.assertTrue(ok_tenglish)
        self.assertEqual(reason_tenglish, "passed_romanized")

    def test_hinglish_candra_vowel_romanization_leaves_no_indic_script(self) -> None:
        out = transliterate_indic_to_roman("मैं कल ऑफिस जाऊँगा।", "Hindi")
        self.assertFalse(any(0x0900 <= ord(ch) <= 0x0D7F for ch in out), f"leftover Indic char in {out!r}")

    async def test_tenglish_and_malayalam_routes_with_mocked_opus_hops(self) -> None:
        opus = OpenSourceOpusTranslationProvider()
        svc = TranslationService(provider=opus)

        def fake_hop(model_id: str, text: str) -> str:
            if model_id.endswith("-en"):
                if "കോളേജിൽ" in text or "നമസ്കാരം" in text:
                    return "Hello, how are you?"
                return "I will go to college tomorrow."
            if text.startswith(">>mal<<"):
                return "സുപ്രഭാതം, സുഖമാണോ?"
            return "నేను రేపు కాలేజీకి వెళ్తాను."

        with patch.object(opus, "is_configured", return_value=True), patch.object(
            opus, "_run_hop", side_effect=fake_hop
        ):
            async with httpx.AsyncClient() as client:
                # Tenglish -> English
                te_en, _p, _m = await svc.translate(
                    client,
                    TranslateRequest(
                        text="Nenu repu college ki velthanu",
                        source_language="tenglish",
                        target_language="English",
                    ),
                )
                self.assertEqual(te_en, "I will go to college tomorrow.")

                # Tenglish mislabeled as English -> Telugu still normalizes via Tenglish engine
                te_te, _p, _m = await svc.translate(
                    client,
                    TranslateRequest(
                        text="Nenu repu college ki velthanu",
                        source_language="English",
                        target_language="Telugu",
                    ),
                )
                self.assertIn("నేను", te_te)

                # Tenglish -> Tenglish preserves Tenglish
                te_preserve, _p, _m = await svc.translate(
                    client,
                    TranslateRequest(
                        text="Nenu repu college ki velthanu",
                        source_language="tenglish",
                        target_language="Tenglish",
                    ),
                )
                self.assertEqual(te_preserve, "Nenu repu college ki velthanu")

                # English -> Tenglish produces Romanized Telugu (not plain English)
                en_teng, _p, _m = await svc.translate(
                    client,
                    TranslateRequest(
                        text="I will go to college tomorrow.",
                        source_language="English",
                        target_language="Tenglish",
                    ),
                )
                self.assertIn("repu", en_teng.lower())

                # Malayalam -> English
                ml_en, _p, _m = await svc.translate(
                    client,
                    TranslateRequest(
                        text="നമസ്കാരം, സുഖമാണോ?",
                        source_language="ml-IN",
                        target_language="English",
                    ),
                )
                self.assertEqual(ml_en, "Hello, how are you?")

                # English -> Malayalam
                en_ml, _p, _m = await svc.translate(
                    client,
                    TranslateRequest(
                        text="Good morning, how are you?",
                        source_language="English",
                        target_language="Malayalam",
                    ),
                )
                self.assertTrue(any("\u0d00" <= ch <= "\u0d7f" for ch in en_ml))

        # Wrong-script Malayalam rejection
        with patch.object(opus, "is_configured", return_value=True), patch.object(
            opus, "_run_hop", return_value="నేను రేపు కాలేజీకి వెళ్తాను."
        ):
            async with httpx.AsyncClient() as client:
                with self.assertRaises(TranslationProviderError) as ctx:
                    await svc.translate(
                        client,
                        TranslateRequest(
                            text="Good morning.",
                            source_language="English",
                            target_language="Malayalam",
                        ),
                    )
                self.assertEqual(ctx.exception.code, "TRANSLATION_OUTPUT_INVALID")
