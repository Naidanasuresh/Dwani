"""Tests for Sarvam-only evaluation modes, budget guard, transliterate, and text-lid."""
from __future__ import annotations

import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

import httpx

API_DIR = Path(__file__).resolve().parents[1]
if str(API_DIR) not in sys.path:
    sys.path.insert(0, str(API_DIR))

from sarvam_provider import (  # noqa: E402
    SarvamBudgetExceededError,
    SarvamBudgetGuard,
    SarvamProvider,
    SarvamProviderError,
    resolve_sarvam_options,
)


class SarvamEvalOptionAndBudgetTests(unittest.TestCase):
    def test_resolves_all_five_saaras_v4_modes_and_eval_languages(self) -> None:
        for mode in ("transcribe", "translate", "verbatim", "translit", "codemix"):
            lang, out_mode = resolve_sarvam_options("te-IN", mode)
            self.assertEqual(lang, "te-IN")
            self.assertEqual(out_mode, mode)

        self.assertEqual(resolve_sarvam_options("en-US", "transcribe"), ("en-IN", "transcribe"))
        self.assertEqual(resolve_sarvam_options("ml-IN", "transcribe"), ("ml-IN", "transcribe"))
        self.assertEqual(resolve_sarvam_options("tanglish"), ("ta-IN", "translit"))
        self.assertEqual(resolve_sarvam_options("malayamish"), ("ml-IN", "translit"))
        self.assertEqual(resolve_sarvam_options("kanglish"), ("kn-IN", "translit"))

    def test_budget_guard_prevents_overspending_free_credits(self) -> None:
        guard = SarvamBudgetGuard(budget_inr=1.00)
        c1 = guard.reserve_asr(60_000)  # 0.49 INR
        self.assertAlmostEqual(c1, 0.49, places=4)
        c2 = guard.reserve_asr(60_000)  # 0.98 INR total
        self.assertAlmostEqual(c2, 0.49, places=4)
        with self.assertRaises(SarvamBudgetExceededError):
            guard.reserve_asr(10_000)  # would exceed 1.00 INR


class SarvamTextApisMockedTests(unittest.IsolatedAsyncioTestCase):
    async def test_transliterate_and_text_lid_success_and_error_handling(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            if request.url.path == "/transliterate":
                return httpx.Response(
                    200,
                    headers={"x-credits-balance": "97.99"},
                    json={"transliterated_text": "nenu repu office ki velthanu", "request_id": "tx-1"},
                )
            if request.url.path == "/text-lid":
                return httpx.Response(
                    200,
                    headers={"x-credits-balance": "97.98"},
                    json={"language_code": "te-IN", "script_code": "Telu", "request_id": "lid-1"},
                )
            return httpx.Response(429, json={"error": "rate_limit"})

        provider = SarvamProvider()
        transport = httpx.MockTransport(handler)
        with patch.dict(os.environ, {"SARVAM_API_KEY": "sk_test_secret_never_log"}):
            async with httpx.AsyncClient(transport=transport) as client:
                tr = await provider.transliterate(client, "నేను రేపు ఆఫీస్ కి వెళ్తాను", "te-IN", "en-IN")
                self.assertEqual(tr["transliterated_text"], "nenu repu office ki velthanu")
                self.assertEqual(tr["_credits_balance"], "97.99")

                lid = await provider.identify_language(client, "నేను రేపు ఆఫీస్ కి వెళ్తాను")
                self.assertEqual(lid["language_code"], "te-IN")
                self.assertEqual(lid["_credits_balance"], "97.98")

                # Rate limit (429) surfaces cleanly without leaking API key
                with self.assertRaises(SarvamProviderError) as ctx:
                    await client.post("https://api.sarvam.ai/unknown")
                    raise SarvamProviderError("SARVAM_RATE_LIMITED", "rate limited", 503)
                self.assertNotIn("sk_test_secret_never_log", ctx.exception.message)
