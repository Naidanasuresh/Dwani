from __future__ import annotations

import os
import unittest
from unittest.mock import patch

import httpx

from tenglish_engine import detect_tenglish, process_tenglish, transliterate_phonetic_telugu
from tests.tenglish_eval_corpus import CORPUS
from translation_service import (
    OpenSourceOpusTranslationProvider,
    TranslateRequest,
    TranslationProviderError,
)


class TenglishEngineTests(unittest.TestCase):
    def test_target_tenglish_examples(self) -> None:
        r1 = process_tenglish("Nenu repu office ki velthanu")
        self.assertTrue(r1.detected_tenglish)
        self.assertEqual(r1.telugu_script_text, "నేను రేపు ఆఫీసుకు వెళ్తాను")

        r2 = process_tenglish("Meeting ayyaka call cheyyi")
        self.assertTrue(r2.detected_tenglish)
        self.assertEqual(r2.telugu_script_text, "మీటింగ్ అయ్యాక call చేయి")
        self.assertIn("call", r2.preserved_english_tokens)

        r3 = process_tenglish("Nenu project complete chesanu")
        self.assertTrue(r3.detected_tenglish)
        self.assertEqual(r3.telugu_script_text, "నేను project complete చేశాను")
        self.assertEqual(r3.preserved_english_tokens, ["project", "complete"])

    def test_preserves_technical_terms_brands_numbers_dates_and_suffixes(self) -> None:
        r = process_tenglish(
            "Dwani API Python lo build chesamu, GitHub lo commit cheyyi. Repu 10:30 ki demo undi."
        )
        self.assertTrue(r.detected_tenglish)
        for term in ("Dwani", "API", "Python", "GitHub", "10:30", "demo"):
            self.assertIn(term, r.telugu_script_text)
        self.assertIn("చేశాము", r.telugu_script_text)
        self.assertIn("చేయి", r.telugu_script_text)

        r_suf = process_tenglish("Nenu projectlo APIki update isthanu.")
        self.assertIn("project లో", r_suf.telugu_script_text)
        self.assertIn("API కి", r_suf.telugu_script_text)

    def test_phonetic_fallback_handles_unseen_telugu_words(self) -> None:
        out = transliterate_phonetic_telugu("kaluddam")
        self.assertTrue(any("\u0c00" <= ch <= "\u0c7f" for ch in out))

    def test_negative_pure_english_native_telugu_and_hinglish_not_converted(self) -> None:
        for text in (
            "Please review the React PR on GitHub before 5 PM.",
            "I will go to the office tomorrow.",
            "నేను రేపు ఆఫీసుకు వెళ్తాను.",
            "Kal office jaakar project report complete kiya.",
            "Isko Tamil mein translate karo.",
        ):
            self.assertFalse(detect_tenglish(text), f"False positive on: {text}")
            res = process_tenglish(text)
            self.assertEqual(res.telugu_script_text, text)

    def test_110_sentence_evaluation_corpus_thresholds(self) -> None:
        self.assertGreaterEqual(len(CORPUS), 100)
        tenglish_cases = [c for c in CORPUS if c.expected_detect_tenglish]
        neg_cases = [c for c in CORPUS if not c.expected_detect_tenglish]

        exact_tel = 0
        eng_total = 0
        eng_kept = 0
        suf_total = 0
        suf_ok = 0

        for c in tenglish_cases:
            r = process_tenglish(c.input_text)
            if r.telugu_script_text.lower() == c.expected_telugu_script.lower():
                exact_tel += 1
            for tok in c.preserved_english_tokens:
                eng_total += 1
                if tok.lower() in r.telugu_script_text.lower():
                    eng_kept += 1
            for suf in c.expected_suffix_splits:
                suf_total += 1
                if suf.lower() in r.telugu_script_text.lower():
                    suf_ok += 1

        false_positives = sum(1 for c in neg_cases if process_tenglish(c.input_text).detected_tenglish)
        self.assertEqual(false_positives, 0)
        self.assertGreaterEqual(exact_tel / len(tenglish_cases), 0.90)
        self.assertGreaterEqual(eng_kept / eng_total, 0.98)
        self.assertEqual(suf_ok, suf_total)

    def test_personal_dictionary_custom_terms_and_normalization_policy(self) -> None:
        r = process_tenglish(
            "Sureshki WhatsApp lo message pampinchu, AcmeCorplo 250 users unnaru.",
            custom_terms=["Suresh", "AcmeCorp"],
        )
        self.assertIn("Suresh కి", r.telugu_script_text)
        self.assertIn("AcmeCorp లో", r.telugu_script_text)
        self.assertIn("WhatsApp లో", r.telugu_script_text)
        self.assertIn("250", r.telugu_script_text)

        # Capitalized Telugu words must NOT be assumed English.
        r_cap = process_tenglish("Nenu Repu Meeru kaluddam.")
        self.assertIn("నేను", r_cap.telugu_script_text)
        self.assertIn("రేపు", r_cap.telugu_script_text)
        self.assertIn("మీరు", r_cap.telugu_script_text)


class TenglishTranslationIntegrationTests(unittest.IsolatedAsyncioTestCase):
    async def test_opus_provider_routes_tenglish_to_telugu_and_rejects_hinglish(self) -> None:
        provider = OpenSourceOpusTranslationProvider()
        if not provider.is_configured():
            self.skipTest("OPUS-MT dependencies not installed")
        async with httpx.AsyncClient() as client:
            out, model = await provider.translate(
                client,
                TranslateRequest(
                    text="Nenu project complete chesanu",
                    source_language="tenglish",
                    target_language="Telugu",
                ),
            )
            self.assertEqual(out, "నేను project complete చేశాను")
            self.assertEqual(model, "tenglish-engine-v1")

            auto_out, auto_model = await provider.translate(
                client,
                TranslateRequest(
                    text="Meeting ayyaka call cheyyi",
                    source_language="auto",
                    target_language="Telugu",
                ),
            )
            self.assertEqual(auto_out, "మీటింగ్ అయ్యాక call చేయి")
            self.assertEqual(auto_model, "tenglish-engine-v1")

            hi_out, hi_model = await provider.translate(
                client,
                TranslateRequest(
                    text="Kal office jaakar report bheja",
                    source_language="hinglish",
                    target_language="Hindi",
                ),
            )
            self.assertIn("कल", hi_out)
            self.assertEqual(hi_model, "hinglish-engine-v1")

    async def test_real_tenglish_to_english_via_opus_mt_when_cached(self) -> None:
        provider = OpenSourceOpusTranslationProvider()
        if not provider.is_configured():
            self.skipTest("OPUS-MT dependencies not installed")
        with patch.dict(os.environ, {"DWANI_OPUS_LOCAL_ONLY": "1"}):
            async with httpx.AsyncClient() as client:
                try:
                    out, model = await provider.translate(
                        client,
                        TranslateRequest(
                            text="Nenu repu office ki velthanu",
                            source_language="tenglish",
                            target_language="English",
                        ),
                    )
                except Exception as exc:
                    self.skipTest(f"Cached OPUS-MT model not available: {exc}")
        self.assertIn("office", out.lower())
        self.assertIn("tomorrow", out.lower())
        self.assertEqual(model, "tenglish-engine-v1+opus-mt-dra-en")


if __name__ == "__main__":
    unittest.main()
