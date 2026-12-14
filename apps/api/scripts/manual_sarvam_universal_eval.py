"""Manual developer-only live Sarvam Universal Conversion Engine evaluation script.

Requires explicit `--authorize-live-credits` flag and `SARVAM_API_KEY` in environment.
Never imported or run during automated test suites.
"""
from __future__ import annotations

import argparse
import asyncio
import os
import sys
from pathlib import Path

API_DIR = Path(__file__).resolve().parents[1]
if str(API_DIR) not in sys.path:
    sys.path.insert(0, str(API_DIR))

import httpx

from language_conversion import LANGUAGE_REGISTRY, resolve_conversion_route
from translation_service import SarvamMayuraTranslationProvider, TranslateRequest


SAMPLE_FIXTURES: list[tuple[str, str, str, str]] = [
    ("te-IN", "Tenglish", "roman", "రేపు ఆఫీస్ కి వెళ్తాను."),
    ("te-IN", "Hinglish", "roman", "నేను రేపు ఆఫీసుకు వెళ్తాను."),
    ("te-IN", "Hindi", "native", "నేను రేపు ఆఫీసుకు వెళ్తాను."),
    ("bn-IN", "Tamil", "native", "আমি কাল অফিসে যাব।"),
    ("as-IN", "Malayalam", "native", "মই কাইলৈ অফিচলৈ যাম।"),
]


async def run_live_eval() -> None:
    provider = SarvamMayuraTranslationProvider()
    async with httpx.AsyncClient() as client:
        for src, tgt, script, text in SAMPLE_FIXTURES:
            route = resolve_conversion_route(
                src, tgt, script, processing_mode="translate", include_asr=False, text_length=len(text)
            )
            out, model = await provider.translate(
                client,
                TranslateRequest.model_construct(
                    text=text,
                    source_language=route.source_name,
                    target_language=route.target_name,
                    target_script=script,
                    translation_mode=route.translation_mode or "modern-colloquial",
                ),
            )
            print(f"[{route.rule}] {src} -> {tgt} ({script}) | model={model} | out={out}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Authorized live Sarvam universal conversion check")
    parser.add_argument(
        "--authorize-live-credits",
        action="store_true",
        help="Explicitly confirm spending live Sarvam API credits",
    )
    args = parser.parse_args()
    if not args.authorize_live_credits:
        print("Aborted: pass --authorize-live-credits to run live Sarvam API calls.")
        return 1
    if not os.getenv("SARVAM_API_KEY", "").strip():
        print("Aborted: SARVAM_API_KEY is not set.")
        return 1
    print(f"Registered languages: {len(LANGUAGE_REGISTRY)}")
    asyncio.run(run_live_eval())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
