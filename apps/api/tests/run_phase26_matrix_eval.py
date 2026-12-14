"""Phase 2.6 Universal 11x11 (121-Pair) Multilingual Translation Matrix Evaluator.

Evaluates all 121 source -> target combinations across OPUS-MT and IndicTrans2
using locally cached models (no network downloads, no paid APIs).
Outputs:
- docs/eval/phase26_matrix_eval_dataset.json
- docs/eval/phase26_matrix_results.json
- docs/eval/phase26_human_review_worksheet.csv (UTF-8-SIG, PENDING_NATIVE_REVIEW)
- docs/PHASE_26_TRANSLATION_MATRIX_REPORT.md
"""
from __future__ import annotations

import asyncio
import csv
import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import sys
import time
from typing import Any

os.environ.setdefault("DWANI_OPUS_LOCAL_ONLY", "1")
os.environ.setdefault("DWANI_INDICTRANS2_LOCAL_ONLY", "1")
os.environ.setdefault("DWANI_INDICTRANS2_MAX_RESIDENT_MODELS", "1")

REPO_ROOT = Path(__file__).resolve().parents[3]
API_DIR = REPO_ROOT / "apps" / "api"
if str(API_DIR) not in sys.path:
    sys.path.insert(0, str(API_DIR))

from translation_service import (  # noqa: E402
    IndicTrans2TranslationProvider,
    OpenSourceOpusTranslationProvider,
    TranslateRequest,
    TranslationProviderError,
    TranslationService,
)

LANGUAGES = [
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

SAMPLE_TEXTS: dict[str, str] = {
    "English": "I will attend the project meeting tomorrow morning.",
    "Telugu": "నేను రేపు ఉదయం ప్రాజెక్ట్ మీటింగ్‌కు హాజరవుతాను.",
    "Hindi": "मैं कल सुबह प्रोजेक्ट मीटिंग में शामिल होऊँगा।",
    "Tamil": "நான் நாளை காலை திட்ட கூட்டத்தில் கலந்து கொள்வேன்.",
    "Kannada": "ನಾನು ನಾಳೆ ಬೆಳಿಗ್ಗೆ ಪ್ರಾಜೆಕ್ಟ್ ಸಭೆಯಲ್ಲಿ ಭಾಗವಹಿಸುತ್ತೇನೆ.",
    "Malayalam": "ഞാൻ നാളെ രാവിലെ പ്രോജക്ട് മീറ്റിംഗിൽ പങ്കെടുക്കും.",
    "Tenglish": "Nenu repu morning project meeting ki velthanu.",
    "Hinglish": "Main kal subah project meeting mein jaunga.",
    "Tanglish": "Naan naalai morning project meeting ku poven.",
    "Kanglish": "Naanu naale beligge project meeting ge hoguttene.",
    "Malayamish": "Njan naale ravile project meeting il pokum.",
}


class _PROCESS_MEMORY_COUNTERS(ctypes.Structure):
    _fields_ = [
        ("cb", wintypes.DWORD),
        ("PageFaultCount", wintypes.DWORD),
        ("PeakWorkingSetSize", ctypes.c_size_t),
        ("WorkingSetSize", ctypes.c_size_t),
        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
        ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
        ("PagefileUsage", ctypes.c_size_t),
        ("PeakPagefileUsage", ctypes.c_size_t),
    ]


def get_process_memory_mb() -> tuple[float, float]:
    """Return (current_rss_mb, peak_rss_mb) on Windows."""
    try:
        counters = _PROCESS_MEMORY_COUNTERS()
        counters.cb = ctypes.sizeof(_PROCESS_MEMORY_COUNTERS)
        handle = ctypes.windll.kernel32.GetCurrentProcess()
        fn = getattr(ctypes.windll.kernel32, "K32GetProcessMemoryInfo", None)
        if fn is None:
            psapi = ctypes.WinDLL("psapi")
            fn = psapi.GetProcessMemoryInfo
        if fn(handle, ctypes.byref(counters), counters.cb):
            return (
                round(counters.WorkingSetSize / (1024 * 1024), 1),
                round(counters.PeakWorkingSetSize / (1024 * 1024), 1),
            )
    except Exception:
        pass
    return 0.0, 0.0


async def evaluate_provider(provider_label: str, provider_obj: Any) -> dict[str, Any]:
    svc = TranslationService(provider=provider_obj)
    results: list[dict[str, Any]] = []
    counts = {"passed": 0, "identity": 0, "transliteration": 0, "failed": 0}
    seen_models: set[str] = set()

    mem_before = get_process_memory_mb()
    t_suite_start = time.perf_counter()

    for src in LANGUAGES:
        text = SAMPLE_TEXTS[src]
        for tgt in LANGUAGES:
            t0 = time.perf_counter()
            try:
                req = TranslateRequest(
                    text=text,
                    source_language=src,
                    target_language=tgt,
                )
            except ValueError as exc:
                elapsed_ms = int((time.perf_counter() - t0) * 1000)
                counts["identity"] += 1
                results.append(
                    {
                        "source_language": src,
                        "target_language": tgt,
                        "source_text": text,
                        "translated_text": text,
                        "provider": provider_label,
                        "model": "identity_schema_guard",
                        "route_type": "identity",
                        "intermediate_language": None,
                        "stage_models": None,
                        "stage_latencies_ms": None,
                        "validation_status": "same_language_guard",
                        "status": "identity",
                        "error_code": None,
                        "error_message": str(exc),
                        "latency_ms": elapsed_ms,
                        "cold_start": False,
                    }
                )
                continue
            try:
                translated, prov_name, model_name = await svc.translate(None, req)  # type: ignore[arg-type]
                meta = svc.consume_last_metadata() or {}
                elapsed_ms = int((time.perf_counter() - t0) * 1000)
                route_type = meta.get("route_type") or "direct"
                if route_type == "identity":
                    category = "identity"
                elif route_type == "transliteration":
                    category = "transliteration"
                else:
                    category = "passed"
                counts[category] += 1
                is_cold = model_name not in seen_models and route_type in {"direct", "pivot"}
                seen_models.add(model_name)
                results.append(
                    {
                        "source_language": src,
                        "target_language": tgt,
                        "source_text": text,
                        "translated_text": translated,
                        "provider": prov_name,
                        "model": model_name,
                        "route_type": route_type,
                        "intermediate_language": meta.get("intermediate_language"),
                        "stage_models": meta.get("stage_models"),
                        "stage_latencies_ms": meta.get("stage_latencies_ms"),
                        "validation_status": meta.get("validation_status"),
                        "status": category,
                        "error_code": None,
                        "error_message": None,
                        "latency_ms": elapsed_ms,
                        "cold_start": is_cold,
                    }
                )
            except TranslationProviderError as exc:
                svc.consume_last_metadata()
                elapsed_ms = int((time.perf_counter() - t0) * 1000)
                counts["failed"] += 1
                results.append(
                    {
                        "source_language": src,
                        "target_language": tgt,
                        "source_text": text,
                        "translated_text": None,
                        "provider": provider_label,
                        "model": None,
                        "route_type": "failed",
                        "intermediate_language": None,
                        "stage_models": None,
                        "stage_latencies_ms": None,
                        "validation_status": "rejected" if exc.code == "TRANSLATION_OUTPUT_INVALID" else "error",
                        "status": "failed",
                        "error_code": exc.code,
                        "error_message": exc.message,
                        "latency_ms": elapsed_ms,
                        "cold_start": False,
                    }
                )

    suite_ms = int((time.perf_counter() - t_suite_start) * 1000)
    mem_after = get_process_memory_mb()
    warm_latencies = [
        r["latency_ms"]
        for r in results
        if r["status"] == "passed" and not r["cold_start"]
    ]
    cold_latencies = [
        r["latency_ms"]
        for r in results
        if r["status"] == "passed" and r["cold_start"]
    ]
    return {
        "provider": provider_label,
        "total_pairs": len(results),
        "counts": counts,
        "suite_duration_ms": suite_ms,
        "memory_before_mb": mem_before,
        "memory_after_mb": mem_after,
        "avg_warm_latency_ms": round(sum(warm_latencies) / len(warm_latencies), 1) if warm_latencies else 0.0,
        "avg_cold_latency_ms": round(sum(cold_latencies) / len(cold_latencies), 1) if cold_latencies else 0.0,
        "results": results,
    }


async def main() -> None:
    eval_dir = REPO_ROOT / "docs" / "eval"
    eval_dir.mkdir(parents=True, exist_ok=True)

    dataset_path = eval_dir / "phase26_matrix_eval_dataset.json"
    dataset_path.write_text(
        json.dumps(
            {"languages": LANGUAGES, "sample_texts": SAMPLE_TEXTS},
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    print("Running OPUS-MT 11x11 (121 pairs)...", flush=True)
    opus_report = await evaluate_provider("opus_mt", OpenSourceOpusTranslationProvider())
    print("OPUS-MT counts:", opus_report["counts"], "mem:", opus_report["memory_after_mb"], flush=True)

    print("Running IndicTrans2 11x11 (121 pairs)...", flush=True)
    it2_report = await evaluate_provider("indictrans2", IndicTrans2TranslationProvider())
    print("IndicTrans2 counts:", it2_report["counts"], "mem:", it2_report["memory_after_mb"], flush=True)

    full_results = {
        "total_combinations": len(LANGUAGES) ** 2,
        "opus_mt": opus_report,
        "indictrans2": it2_report,
    }
    results_path = eval_dir / "phase26_matrix_results.json"
    results_path.write_text(json.dumps(full_results, ensure_ascii=False, indent=2), encoding="utf-8")

    # Write human-review CSV (UTF-8-SIG for Excel compatibility)
    csv_path = eval_dir / "phase26_human_review_worksheet.csv"
    it2_by_pair = {
        (r["source_language"], r["target_language"]): r for r in it2_report["results"]
    }
    with csv_path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow([
            "source_language",
            "target_language",
            "source_text",
            "opus_mt_output",
            "opus_mt_status",
            "opus_mt_route",
            "indictrans2_output",
            "indictrans2_status",
            "indictrans2_route",
            "meaning_score_1_5",
            "naturalness_score_1_5",
            "review_status",
            "reviewer_notes",
        ])
        for r_opus in opus_report["results"]:
            pair = (r_opus["source_language"], r_opus["target_language"])
            r_it2 = it2_by_pair[pair]
            writer.writerow([
                r_opus["source_language"],
                r_opus["target_language"],
                r_opus["source_text"],
                r_opus["translated_text"] or "",
                r_opus["status"],
                r_opus["route_type"],
                r_it2["translated_text"] or "",
                r_it2["status"],
                r_it2["route_type"],
                "",
                "",
                "PENDING_NATIVE_REVIEW",
                "",
            ])

    # Write Markdown report
    report_lines = [
        "# Dwani Phase 2.6 — Universal 11x11 Translation Matrix Report",
        "",
        "## Summary",
        f"- **Total combinations evaluated per provider**: {len(LANGUAGES) ** 2} (11 x 11)",
        "- **Active default provider**: `opus_mt` (preserved)",
        "- **Reference validation status**: Automated script/language validation executed; semantic quality marked `PENDING_NATIVE_REVIEW` in `docs/eval/phase26_human_review_worksheet.csv`.",
        "",
        "| Provider | Passed (NMT) | Identity | Transliteration | Failed | Avg Warm (ms) | Avg Cold (ms) | Peak RSS (MB) | Total Time (ms) |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
        f"| `opus_mt` | {opus_report['counts']['passed']} | {opus_report['counts']['identity']} | {opus_report['counts']['transliteration']} | {opus_report['counts']['failed']} | {opus_report['avg_warm_latency_ms']} | {opus_report['avg_cold_latency_ms']} | {opus_report['memory_after_mb'][1]} | {opus_report['suite_duration_ms']} |",
        f"| `indictrans2` | {it2_report['counts']['passed']} | {it2_report['counts']['identity']} | {it2_report['counts']['transliteration']} | {it2_report['counts']['failed']} | {it2_report['avg_warm_latency_ms']} | {it2_report['avg_cold_latency_ms']} | {it2_report['memory_after_mb'][1]} | {it2_report['suite_duration_ms']} |",
        "",
        "## Failed Cases",
    ]
    failed_any = False
    for label, rep in [("opus_mt", opus_report), ("indictrans2", it2_report)]:
        for r in rep["results"]:
            if r["status"] == "failed":
                failed_any = True
                report_lines.append(
                    f"- `{label}` {r['source_language']} -> {r['target_language']}: `{r['error_code']}` ({r['error_message']})"
                )
    if not failed_any:
        report_lines.append("- None (0 failed pairs across 121 x 2 evaluations).")

    report_lines.extend([
        "",
        "## Sample Cross-Language Outputs (Telugu -> All Indic + English)",
        "| Target | OPUS-MT Output | OPUS Route | IndicTrans2 Output | IndicTrans2 Route |",
        "|---|---|---|---|---|",
    ])
    for r_opus in opus_report["results"]:
        if r_opus["source_language"] == "Telugu" and r_opus["target_language"] in {
            "English", "Hindi", "Tamil", "Kannada", "Malayalam"
        }:
            r_it2 = it2_by_pair[("Telugu", r_opus["target_language"])]
            report_lines.append(
                f"| {r_opus['target_language']} | {r_opus['translated_text']} | {r_opus['route_type']} ({r_opus['model']}) | {r_it2['translated_text']} | {r_it2['route_type']} ({r_it2['model']}) |"
            )

    md_path = REPO_ROOT / "docs" / "PHASE_26_TRANSLATION_MATRIX_REPORT.md"
    md_path.write_text("\n".join(report_lines) + "\n", encoding="utf-8")
    print("Wrote matrix report to:", md_path, flush=True)


if __name__ == "__main__":
    asyncio.run(main())
