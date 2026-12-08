import ctypes
import ctypes.wintypes as wintypes
import json
import os
import sys
import time

REPO_ROOT = r"C:\Users\naida\OneDrive\Desktop\Dwani"
PHASE510_DIR = os.path.join(REPO_ROOT, "tests", "experiments", "phase510")
PHASE512_DIR = os.path.join(REPO_ROOT, "tests", "experiments", "phase512")
PHASE512B_DIR = os.path.join(REPO_ROOT, "tests", "experiments", "phase512b")

sys.path.insert(0, PHASE512_DIR)
import phase512_simulation as sim  # noqa: E402


def get_rss_mb() -> float:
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
    return round(pmc.WorkingSetSize / (1024 * 1024), 2)


def bench_latency(entries, raw_cache, loanwords, phrases, iters: int = 500) -> float:
    t0 = time.perf_counter()
    for _ in range(iters):
        for e in entries:
            sim.restore(raw_cache[e["id"]]["raw_telugu"], loanwords, phrases)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    return round(elapsed_ms / iters, 4)


def main() -> None:
    with open(os.path.join(PHASE510_DIR, "benchmark_dataset.json"), "r", encoding="utf-8") as f:
        dataset = json.load(f)
    with open(os.path.join(PHASE512_DIR, "raw_telugu_cache.json"), "r", encoding="utf-8") as f:
        raw_cache = json.load(f)
    with open(os.path.join(PHASE512_DIR, "phase512_candidate_vocabulary.json"), "r", encoding="utf-8") as f:
        cand = json.load(f)

    verified = [e for e in dataset["entries"] if e["reference_status"] == "verified_from_audio"]

    tier1_loan = dict(sim.BASE_LOANWORDS)
    for item in cand["tier1_verified_exact_tokens"]:
        tier1_loan[item["raw_telugu"]] = item["restored_english"]

    tier12_phrases = [
        (tuple(p["raw_telugu_phrase"]), p["restored_english"])
        for p in cand["tier2_verified_contextual_phrases"]
    ] + list(sim.BASE_PHRASES)

    configs = [
        ("baseline", sim.BASE_LOANWORDS, sim.BASE_PHRASES),
        ("tier1", tier1_loan, sim.BASE_PHRASES),
        ("tier1_plus_tier2", tier1_loan, tier12_phrases),
    ]

    results = []
    for name, lw, ph in configs:
        rss_before = get_rss_mb()
        ev = sim.evaluate_config(name, verified, raw_cache, lw, ph)
        lat_ms = bench_latency(verified, raw_cache, lw, ph)
        rss_after = get_rss_mb()
        ev["restore_pass_6_clips_ms"] = lat_ms
        ev["rss_mb"] = rss_after
        ev["rss_delta_mb"] = round(rss_after - rss_before, 2)
        results.append(ev)

    # 9 candidate-level before/after checks
    candidate_examples = []
    for item in cand["tier1_verified_exact_tokens"]:
        te = item["raw_telugu"]
        candidate_examples.append({
            "tier": "Tier 1",
            "raw_telugu": te,
            "baseline_output": sim.restore(te, sim.BASE_LOANWORDS, sim.BASE_PHRASES),
            "candidate_output": sim.restore(te, tier1_loan, tier12_phrases),
            "expected": item["restored_english"],
        })
    for item in cand["tier2_verified_contextual_phrases"]:
        te = " ".join(item["raw_telugu_phrase"])
        candidate_examples.append({
            "tier": "Tier 2",
            "raw_telugu": te,
            "baseline_output": sim.restore(te, sim.BASE_LOANWORDS, sim.BASE_PHRASES),
            "candidate_output": sim.restore(te, tier1_loan, tier12_phrases),
            "expected": item["restored_english"],
        })

    out = {"configs": results, "candidate_examples": candidate_examples}
    out_path = os.path.join(PHASE512B_DIR, "phase512b_results.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2, ensure_ascii=False)

    for r in results:
        print(
            f"{r['config']:18s} | WER={r['overall_wer_pct']:5.2f}% | CER={r['avg_cer_pct']:5.2f}% "
            f"| Tel={r['telugu_word_acc_pct']:5.2f}% | Eng={r['english_word_acc_pct']:5.2f}% "
            f"| Switch={r['code_switch_preservation_pct']:5.2f}% | Lat(6clips)={r['restore_pass_6_clips_ms']}ms | RSS={r['rss_mb']}MB"
        )


if __name__ == "__main__":
    main()
