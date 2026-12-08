import argparse
import ctypes
import ctypes.wintypes as wintypes
import difflib
import json
import os
import re
import subprocess
import time
import wave
from typing import Any


DEFAULT_DATASET = os.path.join(os.path.dirname(__file__), "benchmark_dataset.json")


def tokenize(text: str) -> list[str]:
    return re.findall(r"[a-z0-9']+", text.lower())


def levenshtein_ops(ref: list[Any], hyp: list[Any]) -> tuple[int, int, int, int, list[tuple[str, Any, Any]]]:
    """Returns (edits, substitutions, deletions, insertions, alignment_ops)."""
    n, m = len(ref), len(hyp)
    dp = [[0] * (m + 1) for _ in range(n + 1)]
    bt = [[""] * (m + 1) for _ in range(n + 1)]
    for i in range(1, n + 1):
        dp[i][0] = i
        bt[i][0] = "D"
    for j in range(1, m + 1):
        dp[0][j] = j
        bt[0][j] = "I"
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            cost = 0 if ref[i - 1] == hyp[j - 1] else 1
            choices = [
                (dp[i - 1][j - 1] + cost, "M" if cost == 0 else "S"),
                (dp[i - 1][j] + 1, "D"),
                (dp[i][j - 1] + 1, "I"),
            ]
            dp[i][j], bt[i][j] = min(choices, key=lambda x: x[0])

    subs = dels = ins = 0
    ops: list[tuple[str, Any, Any]] = []
    i, j = n, m
    while i > 0 or j > 0:
        op = bt[i][j]
        if op in ("M", "S"):
            if op == "S":
                subs += 1
            ops.append((op, ref[i - 1], hyp[j - 1]))
            i -= 1
            j -= 1
        elif op == "D":
            dels += 1
            ops.append(("D", ref[i - 1], None))
            i -= 1
        else:
            ins += 1
            ops.append(("I", None, hyp[j - 1]))
            j -= 1
    ops.reverse()
    return dp[n][m], subs, dels, ins, ops


def normalize_roman_telugu(token: str) -> str:
    """Canonicalizes common Romanized Telugu vowel-length & aspiration variants for consistency scoring."""
    t = token.lower()
    t = t.replace("aa", "a").replace("ee", "i").replace("oo", "u")
    t = re.sub(r"(.)\1+", r"\1", t)
    return t


def score_utterance(entry: dict[str, Any], hypothesis: str) -> dict[str, Any]:
    ref_text = entry["reference_transcript"]
    ref_words = tokenize(ref_text)
    hyp_words = tokenize(hypothesis)

    w_edits, w_sub, w_del, w_ins, w_ops = levenshtein_ops(ref_words, hyp_words)
    wer = round(100.0 * w_edits / max(1, len(ref_words)), 2)

    ref_chars = list(re.sub(r"\s+", " ", ref_text.lower()).strip())
    hyp_chars = list(re.sub(r"\s+", " ", hypothesis.lower()).strip())
    c_edits, _, _, _, _ = levenshtein_ops(ref_chars, hyp_chars)
    cer = round(100.0 * c_edits / max(1, len(ref_chars)), 2)

    eng_set = {t.lower() for t in entry.get("english_tokens", [])}
    tel_total = tel_match = eng_total = eng_match = 0
    roman_sim_scores: list[float] = []
    roman_canonical_match = 0

    for op, rw, hw in w_ops:
        if rw is None:
            continue
        if rw in eng_set:
            eng_total += 1
            if op == "M":
                eng_match += 1
        else:
            tel_total += 1
            if op == "M":
                tel_match += 1
                roman_sim_scores.append(1.0)
                roman_canonical_match += 1
            elif hw is not None:
                sim = difflib.SequenceMatcher(None, normalize_roman_telugu(rw), normalize_roman_telugu(hw)).ratio()
                roman_sim_scores.append(sim)
                if normalize_roman_telugu(rw) == normalize_roman_telugu(hw):
                    roman_canonical_match += 1
            else:
                roman_sim_scores.append(0.0)

    # Code-switch boundary preservation: count transitions (TE->EN or EN->TE) in ref
    ref_langs = ["EN" if w in eng_set else "TE" for w in ref_words]
    ref_switches = [(i, ref_langs[i], ref_langs[i + 1]) for i in range(len(ref_langs) - 1) if ref_langs[i] != ref_langs[i + 1]]
    matched_idx = set()
    ref_idx = 0
    for op, rw, hw in w_ops:
        if rw is not None:
            if op == "M":
                matched_idx.add(ref_idx)
            ref_idx += 1
    switches_preserved = sum(1 for i, _, _ in ref_switches if i in matched_idx and (i + 1) in matched_idx)

    return {
        "id": entry["id"],
        "category": entry["test_category"],
        "ref_words": len(ref_words),
        "wer_pct": wer,
        "cer_pct": cer,
        "sdi": [w_sub, w_del, w_ins],
        "telugu_word_acc_pct": round(100.0 * tel_match / max(1, tel_total), 2) if tel_total else None,
        "english_word_acc_pct": round(100.0 * eng_match / max(1, eng_total), 2) if eng_total else None,
        "code_switch_preservation_pct": round(100.0 * switches_preserved / max(1, len(ref_switches)), 2) if ref_switches else None,
        "roman_telugu_consistency_pct": round(100.0 * sum(roman_sim_scores) / max(1, len(roman_sim_scores)), 2) if roman_sim_scores else None,
        "roman_canonical_match_pct": round(100.0 * roman_canonical_match / max(1, tel_total), 2) if tel_total else None,
        "counts": {
            "tel_match": tel_match,
            "tel_total": tel_total,
            "eng_match": eng_match,
            "eng_total": eng_total,
            "switches_preserved": switches_preserved,
            "switches_total": len(ref_switches),
        },
    }


def measure_process_job(cmd: list[str]) -> dict[str, Any]:
    """Runs a CLI ASR command inside a Win32 Job Object to record wall-clock latency_ms and peak_ram_mb."""
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    class IO_COUNTERS(ctypes.Structure):
        _fields_ = [("r", ctypes.c_uint64), ("w", ctypes.c_uint64), ("o", ctypes.c_uint64), ("rt", ctypes.c_uint64), ("wt", ctypes.c_uint64), ("ot", ctypes.c_uint64)]

    class JOBOBJECT_BASIC_LIMIT_INFORMATION(ctypes.Structure):
        _fields_ = [("p", ctypes.c_int64), ("j", ctypes.c_int64), ("f", wintypes.DWORD), ("minw", ctypes.c_size_t), ("maxw", ctypes.c_size_t), ("a", wintypes.DWORD), ("aff", ctypes.c_size_t), ("pr", wintypes.DWORD), ("sc", wintypes.DWORD)]

    class JOBOBJECT_EXTENDED_LIMIT_INFORMATION(ctypes.Structure):
        _fields_ = [("b", JOBOBJECT_BASIC_LIMIT_INFORMATION), ("io", IO_COUNTERS), ("pm", ctypes.c_size_t), ("jm", ctypes.c_size_t), ("ppm", ctypes.c_size_t), ("pjm", ctypes.c_size_t)]

    job = kernel32.CreateJobObjectW(None, None)
    t0 = time.perf_counter()
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8")
    kernel32.AssignProcessToJobObject(job, int(proc._handle))
    out, err = proc.communicate()
    latency_ms = int((time.perf_counter() - t0) * 1000)
    info = JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
    ret = wintypes.DWORD(0)
    kernel32.QueryInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info), ctypes.byref(ret))
    kernel32.CloseHandle(job)
    return {
        "returncode": proc.returncode,
        "stdout": out.strip(),
        "stderr": err.strip(),
        "latency_ms": latency_ms,
        "peak_ram_mb": round(info.pjm / (1024 * 1024), 1),
    }


def validate_dataset(dataset_path: str) -> None:
    with open(dataset_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    entries = data["entries"]
    verified = [e for e in entries if e["reference_status"] == "verified_from_audio"]
    pending = [e for e in entries if e["reference_status"] != "verified_from_audio"]

    print(f"Dataset entries: {len(entries)} total ({len(verified)} verified_from_audio, {len(pending)} pending_recording)")
    by_cat: dict[str, dict[str, int]] = {}
    for e in entries:
        cat = e["test_category"]
        by_cat.setdefault(cat, {"verified": 0, "pending": 0})
        if e["reference_status"] == "verified_from_audio":
            by_cat[cat]["verified"] += 1
        else:
            by_cat[cat]["pending"] += 1

    for cat, counts in by_cat.items():
        print(f"  - {cat}: {counts['verified']} verified, {counts['pending']} pending")

    missing_on_disk = []
    for e in verified:
        p = e.get("audio_path")
        if not p or not os.path.exists(p):
            missing_on_disk.append(e["id"])
        else:
            with wave.open(p, "rb") as w:
                dur = round(w.getnframes() / w.getframerate(), 2)
                if abs(dur - e["duration_s"]) > 0.1:
                    print(f"  [WARN] {e['id']} duration mismatch: disk={dur}s vs manifest={e['duration_s']}s")
    if missing_on_disk:
        print(f"  [WARN] Missing verified WAVs on disk: {missing_on_disk}")
    else:
        print("All verified WAV paths exist on disk.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Dwani Phase 5.10 Tenglish Benchmark Evaluator")
    parser.add_argument("--dataset", default=DEFAULT_DATASET)
    parser.add_argument("--validate", action="store_true", help="Validate dataset manifest and audio paths")
    parser.add_argument("--predictions", help="JSON file of predictions keyed by entry id or list of {id, hypothesis, latency_ms?, peak_ram_mb?}")
    parser.add_argument("--system", default="System", help="System label for report output")
    args = parser.parse_args()

    if args.validate or not args.predictions:
        validate_dataset(args.dataset)
        if not args.predictions:
            return

    with open(args.dataset, "r", encoding="utf-8") as f:
        dataset = json.load(f)
    with open(args.predictions, "r", encoding="utf-8") as f:
        raw_preds = json.load(f)

    pred_map = {p["id"]: p for p in raw_preds} if isinstance(raw_preds, list) else raw_preds
    scored = []
    for entry in dataset["entries"]:
        if entry["reference_status"] != "verified_from_audio":
            continue
        if entry["id"] not in pred_map:
            continue
        pred = pred_map[entry["id"]]
        res = score_utterance(entry, pred["hypothesis"])
        res["latency_ms"] = pred.get("latency_ms")
        res["peak_ram_mb"] = pred.get("peak_ram_mb")
        if entry.get("duration_s") and pred.get("latency_ms") is not None:
            res["rtf"] = round((pred["latency_ms"] / 1000.0) / entry["duration_s"], 3)
        scored.append(res)

    print(json.dumps({"system": args.system, "scored_count": len(scored), "results": scored}, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
