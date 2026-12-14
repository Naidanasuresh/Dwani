"""Budget-guarded Sarvam-Only AI Evaluation Runner.

Evaluates Sarvam AI endpoints (Saaras v4 ASR, Mayura Translate, Transliterate,
and Text-LID) across Dwani's 11 language modes without exposing secrets or
exceeding the configured INR budget cap.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import math
import os
from pathlib import Path
import statistics
import sys
import time
from typing import Any
import uuid

import httpx

REPO_ROOT = Path(__file__).resolve().parents[3]
API_DIR = REPO_ROOT / "apps" / "api"
if str(API_DIR) not in sys.path:
    sys.path.insert(0, str(API_DIR))

def load_env_file(env_path: Path) -> None:
    if not env_path.is_file():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))
from sarvam_provider import (  # noqa: E402
    SarvamBudgetExceededError,
    SarvamBudgetGuard,
    SarvamProvider,
    SarvamProviderError,
    inspect_wav,
    resolve_sarvam_options,
)
from translation_service import (  # noqa: E402
    SarvamMayuraTranslationProvider,
    TranslateRequest,
    TranslationProviderError,
)

LANGUAGES_11 = [
    ("Telugu", "te-IN"),
    ("Tenglish", "tenglish"),
    ("English", "en-IN"),
    ("Hindi", "hi-IN"),
    ("Hinglish", "hinglish"),
    ("Tamil", "ta-IN"),
    ("Tanglish", "tanglish"),
    ("Malayalam", "ml-IN"),
    ("Kannada", "kn-IN"),
    ("kanglish", "kanglish"),
    ("malayamish", "malayamish"),
]

SAMPLE_TEXT_CORPUS: dict[str, dict[str, str]] = {
    "Telugu": {"text": "నేను రేపు ఉదయం తొమ్మిది గంటలకు ఆఫీసుకు వెళ్తాను.", "lang_code": "te-IN"},
    "Tenglish": {"text": "Nenu repu morning 9 ki office ki velthanu.", "lang_code": "te-IN"},
    "English": {"text": "I will attend the project review meeting tomorrow at 9 AM.", "lang_code": "en-IN"},
    "Hindi": {"text": "मैं कल सुबह नौ बजे ऑफिस जाऊँगा।", "lang_code": "hi-IN"},
    "Hinglish": {"text": "Main kal subah 9 baje office jaunga.", "lang_code": "hi-IN"},
    "Tamil": {"text": "நான் நாளை காலை ஒன்பது மணிக்கு அலுவலகத்திற்கு செல்வேன்.", "lang_code": "ta-IN"},
    "Tanglish": {"text": "Naan naalai morning 9 manikku office ku poven.", "lang_code": "ta-IN"},
    "Malayalam": {"text": "ഞാൻ നാളെ രാവിലെ ഒൻപത് മണിക്ക് ഓഫീസിൽ പോകും.", "lang_code": "ml-IN"},
    "Kannada": {"text": "ನಾನು ನಾಳೆ ಬೆಳಿಗ್ಗೆ ಒಂಬತ್ತು ಗಂಟೆಗೆ ಕಚೇರಿಗೆ ಹೋಗುತ್ತೇನೆ.", "lang_code": "kn-IN"},
    "kanglish": {"text": "Naanu naale beligge 9 gantege office ge hoguttene.", "lang_code": "kn-IN"},
    "malayamish": {"text": "Njan naale ravile 9 manikku office il pokum.", "lang_code": "ml-IN"},
}


def _levenshtein(seq_a: list[str], seq_b: list[str]) -> int:
    dp = list(range(len(seq_b) + 1))
    for i, tok_a in enumerate(seq_a, 1):
        prev = dp[0]
        dp[0] = i
        for j, tok_b in enumerate(seq_b, 1):
            cur = dp[j]
            cost = 0 if tok_a == tok_b else 1
            dp[j] = min(dp[j] + 1, dp[j - 1] + 1, prev + cost)
            prev = cur
    return dp[-1]


def compute_wer_cer(ref: str, hyp: str) -> tuple[float, float]:
    ref_words = ref.strip().split()
    hyp_words = hyp.strip().split()
    wer = _levenshtein(ref_words, hyp_words) / max(1, len(ref_words))
    ref_chars = list(ref.strip())
    hyp_chars = list(hyp.strip())
    cer = _levenshtein(ref_chars, hyp_chars) / max(1, len(ref_chars))
    return round(wer, 4), round(cer, 4)


def summarize_latencies(latencies_ms: list[int]) -> dict[str, float]:
    if not latencies_ms:
        return {"avg_ms": 0.0, "median_ms": 0.0, "p95_ms": 0.0}
    ordered = sorted(latencies_ms)
    p95_idx = min(len(ordered) - 1, math.ceil(0.95 * len(ordered)) - 1)
    return {
        "avg_ms": round(statistics.mean(ordered), 1),
        "median_ms": round(statistics.median(ordered), 1),
        "p95_ms": float(ordered[p95_idx]),
    }


async def run_evaluation(
    *,
    live_text: bool = False,
    audio_manifest: Path | None = None,
    budget_inr: float = 2.0,
) -> dict[str, Any]:
    load_env_file(API_DIR / ".env")
    has_key = bool(os.getenv("SARVAM_API_KEY", "").strip())
    guard = SarvamBudgetGuard(budget_inr=budget_inr)
    sarvam = SarvamProvider()
    mayura = SarvamMayuraTranslationProvider()

    asr_records: list[dict[str, Any]] = []
    text_records: list[dict[str, Any]] = []
    latest_balance: str | None = None

    async with httpx.AsyncClient(timeout=httpx.Timeout(30.0)) as client:
        # 1. ASR Evaluation (only if real audio manifest is provided)
        if audio_manifest and audio_manifest.exists():
            manifest = json.loads(audio_manifest.read_text(encoding="utf-8"))
            for item in manifest.get("recordings", []):
                wav_path = Path(item["wav_path"])
                if not wav_path.is_file():
                    continue
                audio_bytes = wav_path.read_bytes()
                meta = inspect_wav(audio_bytes)
                for mode in item.get("modes", ["transcribe", "translate", "verbatim", "translit", "codemix"]):
                    corr_id = f"eval-asr-{uuid.uuid4().hex[:10]}"
                    lang_code, resolved_mode = resolve_sarvam_options(item["language"], mode)
                    t0 = time.perf_counter()
                    try:
                        est_cost = guard.reserve_asr(meta.duration_ms)
                        res = await sarvam.transcribe(client, audio_bytes, lang_code, resolved_mode)
                        latency_ms = int((time.perf_counter() - t0) * 1000)
                        latest_balance = res.credits_balance or latest_balance
                        ref = item.get("reference_transcript")
                        wer, cer = compute_wer_cer(ref, res.transcript) if ref else (None, None)
                        asr_records.append({
                            "correlation_id": corr_id,
                            "language": item["language"],
                            "mode": resolved_mode,
                            "model": "saaras:v4",
                            "duration_ms": meta.duration_ms,
                            "sample_rate": meta.sample_rate,
                            "latency_ms": latency_ms,
                            "rtf": round((latency_ms / 1000.0) / max(0.001, meta.duration_ms / 1000.0), 3),
                            "status": "succeeded",
                            "http_status": 200,
                            "estimated_cost_inr": round(est_cost, 5),
                            "credits_balance": res.credits_balance,
                            "wer": wer,
                            "cer": cer,
                        })
                    except (SarvamBudgetExceededError, SarvamProviderError) as exc:
                        latency_ms = int((time.perf_counter() - t0) * 1000)
                        asr_records.append({
                            "correlation_id": corr_id,
                            "language": item["language"],
                            "mode": resolved_mode,
                            "model": "saaras:v4",
                            "duration_ms": meta.duration_ms,
                            "sample_rate": meta.sample_rate,
                            "latency_ms": latency_ms,
                            "status": "failed",
                            "http_status": exc.status_code,
                            "error_code": exc.code,
                        })

        # 2. Text APIs (/translate, /transliterate, /text-lid) when --live-text is passed
        if live_text and has_key:
            for lang_name, item in SAMPLE_TEXT_CORPUS.items():
                text = item["text"]
                src_code = item["lang_code"]

                # A. /text-lid
                corr_lid = f"eval-lid-{uuid.uuid4().hex[:10]}"
                t0 = time.perf_counter()
                try:
                    est = guard.reserve_text(len(text), is_lid=True)
                    lid_res = await sarvam.identify_language(client, text)
                    latency_ms = int((time.perf_counter() - t0) * 1000)
                    latest_balance = lid_res.get("_credits_balance") or latest_balance
                    text_records.append({
                        "correlation_id": corr_lid,
                        "operation": "text_lid",
                        "language": lang_name,
                        "latency_ms": latency_ms,
                        "status": "succeeded",
                        "http_status": 200,
                        "detected_language_code": lid_res.get("language_code"),
                        "detected_script_code": lid_res.get("script_code"),
                        "estimated_cost_inr": round(est, 5),
                        "credits_balance": lid_res.get("_credits_balance"),
                    })
                except (SarvamBudgetExceededError, SarvamProviderError) as exc:
                    text_records.append({
                        "correlation_id": corr_lid,
                        "operation": "text_lid",
                        "language": lang_name,
                        "latency_ms": int((time.perf_counter() - t0) * 1000),
                        "status": "failed",
                        "http_status": exc.status_code,
                        "error_code": exc.code,
                    })

                # B. /transliterate (to en-IN Roman or back to native script)
                if lang_name != "English":
                    tgt_code = src_code if lang_name.islower() or lang_name in {"Tenglish", "Hinglish", "Tanglish"} else "en-IN"
                    src_for_tx = "en-IN" if tgt_code != "en-IN" else src_code
                    corr_tx = f"eval-tx-{uuid.uuid4().hex[:10]}"
                    t0 = time.perf_counter()
                    try:
                        est = guard.reserve_text(len(text))
                        tx_res = await sarvam.transliterate(client, text, src_for_tx, tgt_code)
                        latency_ms = int((time.perf_counter() - t0) * 1000)
                        latest_balance = tx_res.get("_credits_balance") or latest_balance
                        text_records.append({
                            "correlation_id": corr_tx,
                            "operation": "transliterate",
                            "language": lang_name,
                            "source_code": src_for_tx,
                            "target_code": tgt_code,
                            "latency_ms": latency_ms,
                            "status": "succeeded",
                            "http_status": 200,
                            "estimated_cost_inr": round(est, 5),
                            "credits_balance": tx_res.get("_credits_balance"),
                        })
                    except (SarvamBudgetExceededError, SarvamProviderError) as exc:
                        text_records.append({
                            "correlation_id": corr_tx,
                            "operation": "transliterate",
                            "language": lang_name,
                            "latency_ms": int((time.perf_counter() - t0) * 1000),
                            "status": "failed",
                            "http_status": exc.status_code,
                            "error_code": exc.code,
                        })

                # C. /translate (mayura:v1) -> English (or Telugu for English)
                tgt_lang = "Telugu" if lang_name == "English" else "English"
                corr_tr = f"eval-tr-{uuid.uuid4().hex[:10]}"
                t0 = time.perf_counter()
                try:
                    est = guard.reserve_text(len(text))
                    _out, model_used = await mayura.translate(
                        client,
                        TranslateRequest(text=text, source_language=lang_name, target_language=tgt_lang),
                    )
                    latency_ms = int((time.perf_counter() - t0) * 1000)
                    text_records.append({
                        "correlation_id": corr_tr,
                        "operation": "translate",
                        "model": model_used,
                        "language": lang_name,
                        "target_language": tgt_lang,
                        "latency_ms": latency_ms,
                        "status": "succeeded",
                        "http_status": 200,
                        "estimated_cost_inr": round(est, 5),
                    })
                except (SarvamBudgetExceededError, TranslationProviderError) as exc:
                    text_records.append({
                        "correlation_id": corr_tr,
                        "operation": "translate",
                        "language": lang_name,
                        "latency_ms": int((time.perf_counter() - t0) * 1000),
                        "status": "failed",
                        "http_status": getattr(exc, "status_code", 503),
                        "error_code": getattr(exc, "code", "TRANSLATION_ERROR"),
                    })

    summary = {
        "sarvam_key_configured": has_key,
        "budget_limit_inr": guard.budget_inr,
        "estimated_spent_inr": round(guard.spent_inr, 5),
        "operations_executed": guard.operations,
        "latest_credits_balance_header": latest_balance,
        "asr_status": "EXECUTED" if asr_records else "SKIPPED_NO_AUDIO_CORPUS",
        "asr_records": asr_records,
        "asr_latency_summary": summarize_latencies([r["latency_ms"] for r in asr_records if r["status"] == "succeeded"]),
        "text_records": text_records,
        "text_latency_summary": summarize_latencies([r["latency_ms"] for r in text_records if r["status"] == "succeeded"]),
    }
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="Budget-guarded Sarvam-Only AI Evaluation")
    parser.add_argument("--live-text", action="store_true", help="Run live Sarvam text API checks (/text-lid, /transliterate, /translate)")
    parser.add_argument("--manifest", type=Path, default=None, help="JSON manifest of real WAV recordings + reference transcripts")
    parser.add_argument("--budget-inr", type=float, default=2.0, help="Hard INR budget cap for this evaluation run")
    parser.add_argument("--out", type=Path, default=REPO_ROOT / "docs" / "eval" / "sarvam_eval_results.json")
    args = parser.parse_args()

    res = asyncio.run(run_evaluation(live_text=args.live_text, audio_manifest=args.manifest, budget_inr=args.budget_inr))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({
        "sarvam_key_configured": res["sarvam_key_configured"],
        "asr_status": res["asr_status"],
        "operations_executed": res["operations_executed"],
        "estimated_spent_inr": res["estimated_spent_inr"],
        "latest_credits_balance_header": res["latest_credits_balance_header"],
        "text_records_count": len(res["text_records"]),
        "text_latency_summary": res["text_latency_summary"],
    }, indent=2))


if __name__ == "__main__":
    main()
