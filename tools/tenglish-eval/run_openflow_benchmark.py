import ctypes
import ctypes.wintypes as wintypes
import json
import os
import struct
import sys
import time
import types
import wave
from typing import Any

# Stub av and onnxruntime because we decode 16 kHz mono PCM WAVs directly via stdlib wave + numpy
sys.modules["av"] = types.ModuleType("av")
sys.modules["onnxruntime"] = types.ModuleType("onnxruntime")

import numpy as np  # noqa: E402
from faster_whisper import WhisperModel  # noqa: E402

REPO_ROOT = r"C:\Users\naida\OneDrive\Desktop\Dwani"
PHASE510_DIR = os.path.join(REPO_ROOT, "tests", "experiments", "phase510")
PHASE513A_RESULTS = os.path.join(REPO_ROOT, "tests", "experiments", "phase513a", "normalization_results.json")
EVAL_DIR = os.path.join(REPO_ROOT, "tools", "tenglish-eval")
HF_DIR = os.path.join(EVAL_DIR, "hf_openflow", "models")

sys.path.insert(0, PHASE510_DIR)
from evaluate_tenglish import score_utterance  # noqa: E402


def get_peak_rss_mb() -> float:
    class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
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

    psapi = ctypes.WinDLL("psapi")
    kernel32 = ctypes.WinDLL("kernel32")
    kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESS_MEMORY_COUNTERS), wintypes.DWORD]
    pmc = PROCESS_MEMORY_COUNTERS()
    pmc.cb = ctypes.sizeof(pmc)
    psapi.GetProcessMemoryInfo(kernel32.GetCurrentProcess(), ctypes.byref(pmc), pmc.cb)
    return round(pmc.PeakWorkingSetSize / (1024 * 1024), 1)


def load_wav_f32(path: str) -> tuple[np.ndarray, float]:
    with wave.open(path, "rb") as w:
        assert w.getframerate() == 16000 and w.getnchannels() == 1 and w.getsampwidth() == 2
        raw = w.readframes(w.getnframes())
    samples = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    dur = round(len(samples) / 16000.0, 2)
    return samples, dur


def run_variant(name: str, model_subdir: str, entries: list[dict[str, Any]]) -> dict[str, Any]:
    model_dir = os.path.join(HF_DIR, model_subdir)
    t_load0 = time.perf_counter()
    model = WhisperModel(model_dir, device="cpu", compute_type="int8", cpu_threads=4)
    load_ms = round((time.perf_counter() - t_load0) * 1000.0, 1)

    utterances = []
    tot_ref = tot_edits = tm = tt = em = et = sp = st = 0
    cer_sum = rom_sum = tot_dur = 0.0
    tot_infer_ms = 0.0

    for e in entries:
        audio, dur_s = load_wav_f32(e["audio_path"])
        t0 = time.perf_counter()
        segments, info = model.transcribe(audio, language="en", beam_size=1, without_timestamps=True)
        hyp = " ".join(s.text.strip() for s in segments).strip()
        infer_ms = round((time.perf_counter() - t0) * 1000.0, 1)

        sc = score_utterance(e, hyp)
        sc["source_id"] = e["source_id"]
        sc["audio_filename"] = e["audio_filename"]
        sc["duration_s"] = dur_s
        sc["hypothesis"] = hyp
        sc["infer_ms"] = infer_ms
        sc["rtf"] = round((infer_ms / 1000.0) / dur_s, 3)
        sc["peak_rss_mb"] = get_peak_rss_mb()
        utterances.append(sc)

        tot_ref += sc["ref_words"]
        tot_edits += sum(sc["sdi"])
        tm += sc["counts"]["tel_match"]
        tt += sc["counts"]["tel_total"]
        em += sc["counts"]["eng_match"]
        et += sc["counts"]["eng_total"]
        sp += sc["counts"]["switches_preserved"]
        st += sc["counts"]["switches_total"]
        cer_sum += sc["cer_pct"]
        rom_sum += sc["roman_telugu_consistency_pct"] or 0.0
        tot_infer_ms += infer_ms
        tot_dur += dur_s
        print(f"  [{name}] {e['id']} ({e['source_id']}, {dur_s}s): WER={sc['wer_pct']}% | {infer_ms}ms | {hyp[:90]}", flush=True)

    summary = {
        "variant": name,
        "model_subdir": model_subdir,
        "load_ms": load_ms,
        "overall_wer_pct": round(100.0 * tot_edits / max(1, tot_ref), 2),
        "word_edits": tot_edits,
        "total_ref_words": tot_ref,
        "avg_cer_pct": round(cer_sum / len(entries), 2),
        "telugu_word_acc_pct": round(100.0 * tm / max(1, tt), 2),
        "english_word_acc_pct": round(100.0 * em / max(1, et), 2),
        "code_switch_preservation_pct": round(100.0 * sp / max(1, st), 2),
        "avg_roman_telugu_consistency_pct": round(rom_sum / len(entries), 2),
        "total_infer_ms": round(tot_infer_ms, 1),
        "overall_rtf": round((tot_infer_ms / 1000.0) / tot_dur, 3),
        "peak_rss_mb": get_peak_rss_mb(),
    }
    return {"summary": summary, "utterances": utterances}


def main() -> None:
    with open(os.path.join(PHASE510_DIR, "benchmark_dataset.json"), "r", encoding="utf-8") as f:
        ds = json.load(f)
    verified = [e for e in ds["entries"] if e["reference_status"] == "verified_from_audio"]

    with open(PHASE513A_RESULTS, "r", encoding="utf-8") as f:
        p513a = json.load(f)

    # Run priority order: 1. Small E2E, 2. Tiny E2E, 3. Hybrid Tiny
    variants = [
        ("openflow_small_e2e_int8", "telugish-whisper-small-int8"),
        ("openflow_tiny_e2e_int8", "telugish-whisper-tiny-int8"),
        ("openflow_hybrid_tiny_int8", "openflow-hybrid-tiny-int8"),
    ]

    results = {}
    for vname, subdir in variants:
        print(f"=== Running {vname} ({subdir}) ===", flush=True)
        results[vname] = run_variant(vname, subdir, verified)

    out = {
        "indic_norm_0_summary": p513a["norm_0"]["summary"],
        "indic_norm_1_summary": p513a["norm_1"]["summary"],
        "openflow_variants": results,
    }
    out_path = os.path.join(EVAL_DIR, "openflow_benchmark_results.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2, ensure_ascii=False)
    print("\n=== SUMMARY ===")
    print("IndicConformer NORM=0:", p513a["norm_0"]["summary"])
    print("IndicConformer NORM=1:", p513a["norm_1"]["summary"])
    for vname, res in results.items():
        print(vname + ":", res["summary"])


if __name__ == "__main__":
    main()
