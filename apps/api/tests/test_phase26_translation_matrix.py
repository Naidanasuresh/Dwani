"""Phase 2.6 regression tests for 11x11 translation matrix, output validation, and route metadata."""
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
    TranslateRequest,
    TranslationProviderError,
    TranslationService,
    validate_translation_output,
)

ALL_LANGUAGES = [
    "English",
    "Telugu",
    "Hindi",
    "Tamil",
    "Kannada",
    "Malayalam",
    "Tenglish",
    "Hinglish",
    "Tanglish",
    "Kanglish",
    "Malayamish",
]

SAMPLE_BY_LANG = {
    "English": "I will attend the project meeting tomorrow.",
    "Telugu": "నేను రేపు ప్రాజెక్ట్ మీటింగ్‌కు వెళ్తాను.",
    "Hindi": "मैं कल प्रोजेक्ट मीटिंग में जाऊँगा।",
    "Tamil": "நான் நாளை திட்ட கூட்டத்திற்கு செல்வேன்.",
    "Kannada": "ನಾನು ನಾಳೆ ಪ್ರಾಜೆಕ್ಟ್ ಸಭೆಗೆ ಹೋಗುತ್ತೇನೆ.",
    "Malayalam": "ഞാൻ നാളെ പ്രോജക്ട് മീറ്റിംഗിൽ പോകും.",
    "Tenglish": "Nenu repu project meeting ki velthanu.",
    "Hinglish": "Main kal project meeting mein jaunga.",
    "Tanglish": "Naan naalai project meeting ku poven.",
    "Kanglish": "Naanu naale project meeting ge hoguttene.",
    "Malayamish": "Njan naale project meeting il pokum.",
}


class OutputValidationTests(unittest.TestCase):
    def test_rejects_wrong_indic_script_and_unchanged_passthrough(self) -> None:
        ok_te_to_ta, reason_ta = validate_translation_output(
            "నేను రేపు ఆఫీసుకు వెళ్తాను.",
            "నేను రేపు ఆఫీసుకు వెళ్తాను.",
            "Telugu",
            "Tamil",
        )
        self.assertFalse(ok_te_to_ta)
        self.assertEqual(reason_ta, "unchanged_source_text")

        ok_wrong_script, reason_wrong = validate_translation_output(
            "నేను రేపు ఆఫీసుకు వెళ్తాను.",
            "నేను ఇక్కడ ఉన్నాను.",
            "Telugu",
            "Tamil",
        )
        self.assertFalse(ok_wrong_script)
        self.assertEqual(reason_wrong, "wrong_indic_script")

    def test_accepts_target_script_with_english_loanwords(self) -> None:
        ok, reason = validate_translation_output(
            "I completed my AI project.",
            "నేను నా AI ప్రాజెక్ట్ పూర్తి చేశాను.",
            "English",
            "Telugu",
        )
        self.assertTrue(ok)
        self.assertEqual(reason, "passed")

    def test_rejects_indic_script_in_english_or_romanized_targets(self) -> None:
        ok_en, reason_en = validate_translation_output(
            "నేను రేపు వస్తాను.",
            "నేను రేపు వస్తాను",
            "Telugu",
            "English",
        )
        self.assertFalse(ok_en)
        self.assertEqual(reason_en, "english_target_contains_indic_script")

        ok_roman, reason_roman = validate_translation_output(
            "నేను రేపు వస్తాను.",
            "నేను రేపు వస్తాను",
            "Telugu",
            "Tenglish",
            is_roman_target=True,
        )
        self.assertFalse(ok_roman)
        self.assertEqual(reason_roman, "roman_target_contains_indic_script")


class MatrixRouting121Tests(unittest.IsolatedAsyncioTestCase):
    async def test_all_121_combinations_route_with_valid_script_and_metadata(self) -> None:
        opus = OpenSourceOpusTranslationProvider()

        def fake_run_hop(model_id: str, text: str) -> str:
            if model_id.endswith("-en"):
                return "I will attend the meeting tomorrow."
            if model_id.endswith("-hi"):
                return SAMPLE_BY_LANG["Hindi"]
            for prefix, lang in [
                (">>tel<<", "Telugu"),
                (">>tam<<", "Tamil"),
                (">>kan<<", "Kannada"),
                (">>mal<<", "Malayalam"),
            ]:
                if text.startswith(prefix):
                    return SAMPLE_BY_LANG[lang]
            return SAMPLE_BY_LANG["Telugu"]

        svc = TranslationService(provider=opus)
        passed = 0
        identity = 0
        with patch.object(opus, "is_configured", return_value=True), patch.object(
            opus, "_run_hop", side_effect=fake_run_hop
        ):
            async with httpx.AsyncClient() as client:
                for src in ALL_LANGUAGES:
                    for tgt in ALL_LANGUAGES:
                        try:
                            req = TranslateRequest(
                                text=SAMPLE_BY_LANG[src],
                                source_language=src,
                                target_language=tgt,
                            )
                        except ValueError:
                            identity += 1
                            continue
                        out, prov_name, _model = await svc.translate(client, req)
                        meta = svc.consume_last_metadata()
                        self.assertEqual(prov_name, "opus_mt")
                        self.assertTrue(out.strip())
                        self.assertIsNotNone(meta)
                        self.assertIn(
                            meta["validation_status"],
                            {"passed", "passed_identity", "passed_romanized"},
                        )
                        if meta.get("route_type") == "identity":
                            identity += 1
                        else:
                            passed += 1
        self.assertEqual(identity, 11)
        self.assertEqual(passed + identity, 121)

    async def test_indictrans2_direct_indic_to_indic_route_metadata(self) -> None:
        it2 = IndicTrans2TranslationProvider()
        svc = TranslationService(provider=it2)
        with (
            patch.object(it2, "is_configured", return_value=True),
            patch.object(it2, "_run_inference", return_value=SAMPLE_BY_LANG["Tamil"]),
        ):
            async with httpx.AsyncClient() as client:
                out, prov_name, model = await svc.translate(
                    client,
                    TranslateRequest(
                        text=SAMPLE_BY_LANG["Telugu"],
                        source_language="Telugu",
                        target_language="Tamil",
                    ),
                )
                meta = svc.consume_last_metadata()
        self.assertEqual(prov_name, "indictrans2")
        self.assertEqual(model, "indictrans2-indic-indic-dist-320M")
        self.assertEqual(out, SAMPLE_BY_LANG["Tamil"])
        self.assertEqual(meta["route_type"], "direct")
        self.assertIsNone(meta["intermediate_language"])
        self.assertEqual(meta["validation_status"], "passed")


class TranslateEndpointValidationTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.user = AuthenticatedUser(
            id="phase26-user-1",
            issuer="https://identity.example.test/",
            subject="phase26-user-1",
        )
        main.app.dependency_overrides[require_user] = lambda: self.user
        main.app.state.http_client = object()

    async def asyncTearDown(self) -> None:
        main.app.dependency_overrides.clear()
        if hasattr(main.app.state, "http_client"):
            del main.app.state.http_client

    async def test_endpoint_rejects_wrong_language_output_with_502(self) -> None:
        opus = OpenSourceOpusTranslationProvider()
        svc = TranslationService(provider=opus)

        def broken_hop(model_id: str, text: str) -> str:
            if model_id.endswith("-en"):
                return "I will go to the office tomorrow."
            return "నేను రేపు ఆఫీసుకు వెళ్తాను."  # Wrong script (Telugu instead of Tamil)

        with (
            patch.object(main, "translation_service", svc),
            patch.object(opus, "is_configured", return_value=True),
            patch.object(opus, "_run_hop", side_effect=broken_hop),
            patch.object(database, "get_cloud_audio_consent", new=AsyncMock(return_value={"accepted": True})),
            patch.object(database, "consume_user_rate_limit", new=AsyncMock(return_value=1)),
            patch.object(database, "record_usage_event", new=AsyncMock()),
            patch.object(database, "update_usage_event", new=AsyncMock()),
        ):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app), base_url="http://test") as client:
                resp = await client.post(
                    "/v1/translate",
                    json={
                        "text": "నేను రేపు ఆఫీసుకు వెళ్తాను.",
                        "source_language": "Telugu",
                        "target_language": "Tamil",
                    },
                )
        self.assertEqual(resp.status_code, 502)
        self.assertEqual(resp.json()["code"], "TRANSLATION_OUTPUT_INVALID")
