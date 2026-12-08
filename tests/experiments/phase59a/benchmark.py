import difflib
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from correction_engine import DEFAULT_MODEL_NAME, DEFAULT_OLLAMA_URL, correct_transcript
from language_rules import LanguageMode, TELUGU_SCRIPT_RE


def nw(s: str, telugu: bool = False) -> list[str]:
    if telugu:
        return [re.sub(r"[^\w\u0C00-\u0C7F]", "", t) for t in s.split() if re.sub(r"[^\w\u0C00-\u0C7F]", "", t)]
    return re.sub(r"[^\w\s]", " ", s.lower()).split()


def ed(a, b) -> int:
    m, n = len(a), len(b)
    dp = list(range(n + 1))
    for i in range(1, m + 1):
        p = dp[0]; dp[0] = i
        for j in range(1, n + 1):
            c = dp[j]
            dp[j] = min(dp[j] + 1, dp[j - 1] + 1, p + (0 if a[i - 1] == b[j - 1] else 1))
            p = c
    return dp[n]


def word_add_del(raw_s: str, cor_s: str, telugu: bool = False) -> tuple[int, int]:
    rw, cw = nw(raw_s, telugu), nw(cor_s, telugu)
    sm = difflib.SequenceMatcher(None, rw, cw)
    added = deleted = 0
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "insert":
            added += (j2 - j1)
        elif tag == "delete":
            deleted += (i2 - i1)
    return added, deleted


def get_ollama_ram_mb() -> float | None:
    try:
        out = subprocess.check_output(
            ["powershell", "-NoProfile", "-Command",
             "(Get-Process -Name 'ollama*' -ErrorAction SilentlyContinue | Measure-Object WorkingSet64 -Sum).Sum"],
            text=True,
        ).strip()
        if out and float(out) > 0:
            return round(float(out) / (1024 * 1024), 1)
    except Exception:
        pass
    return None


def main():
    with open(os.path.join(HERE, "test_cases.json"), encoding="utf-8") as f:
        cases = json.load(f)

    ram_before_mb = get_ollama_ram_mb()
    case_results = []
    mode_agg = {
        m.value: {
            "count": 0, "scored": 0, "success": 0, "exact_match": 0,
            "raw_w_ed": 0, "raw_w_ref": 0, "raw_c_ed": 0, "raw_c_ref": 0,
            "cor_w_ed": 0, "cor_w_ref": 0, "cor_c_ed": 0, "cor_c_ref": 0,
            "latencies_ms": [], "word_additions": 0, "word_deletions": 0,
            "tech_preserved": 0, "tech_total": 0, "script_preserved": 0,
        }
        for m in LanguageMode
    }

    for tc in cases:
        mode = LanguageMode(tc["mode"])
        res = correct_transcript(tc["raw"], mode)
        is_te = (mode == LanguageMode.TELUGU)
        agg = mode_agg[mode.value]
        agg["count"] += 1
        if res.success:
            agg["success"] += 1
        agg["latencies_ms"].append(res.processingTimeMs)

        # Script preservation
        if mode == LanguageMode.TELUGU:
            script_ok = bool(TELUGU_SCRIPT_RE.search(res.correctedTranscript))
        elif mode == LanguageMode.TENGLISH:
            script_ok = not bool(TELUGU_SCRIPT_RE.search(res.correctedTranscript))
        else:
            script_ok = True
        if script_ok:
            agg["script_preserved"] += 1

        # Tech term preservation
        tech_terms = tc.get("tech_terms", [])
        tech_ok = sum(1 for t in tech_terms if t.lower() in res.correctedTranscript.lower())
        agg["tech_preserved"] += tech_ok
        agg["tech_total"] += len(tech_terms)

        added, deleted = word_add_del(tc["raw"], res.correctedTranscript, telugu=is_te)
        agg["word_additions"] += added
        agg["word_deletions"] += deleted

        entry = {
            **tc,
            **res.to_dict(),
            "script_preserved": script_ok,
            "tech_preserved": f"{tech_ok}/{len(tech_terms)}",
            "word_additions": added,
            "word_deletions": deleted,
        }

        if tc.get("reference"):
            ref = tc["reference"]
            rw = nw(ref, telugu=is_te)
            raw_w = nw(tc["raw"], telugu=is_te)
            cor_w = nw(res.correctedTranscript, telugu=is_te)
            rc = re.sub(r"\s+", " ", ref.lower().strip())
            raw_c = re.sub(r"\s+", " ", tc["raw"].lower().strip())
            cor_c = re.sub(r"\s+", " ", res.correctedTranscript.lower().strip())

            rwe, rce = ed(rw, raw_w), ed(rc, raw_c)
            cwe, cce = ed(rw, cor_w), ed(rc, cor_c)
            agg["scored"] += 1
            agg["raw_w_ed"] += rwe; agg["raw_w_ref"] += len(rw)
            agg["raw_c_ed"] += rce; agg["raw_c_ref"] += len(rc)
            agg["cor_w_ed"] += cwe; agg["cor_w_ref"] += len(rw)
            agg["cor_c_ed"] += cce; agg["cor_c_ref"] += len(rc)
            if res.correctedTranscript.strip() == ref.strip():
                agg["exact_match"] += 1

            entry["raw_wer"] = round(rwe / max(1, len(rw)) * 100, 1)
            entry["raw_cer"] = round(rce / max(1, len(rc)) * 100, 1)
            entry["cor_wer"] = round(cwe / max(1, len(rw)) * 100, 1)
            entry["cor_cer"] = round(cce / max(1, len(rc)) * 100, 1)
            entry["exact_match"] = (res.correctedTranscript.strip() == ref.strip())

        case_results.append(entry)
        print(f"{tc['id']} ({mode.value:8s}) | {res.processingTimeMs:4d}ms | ok={res.success} | raw_wer={entry.get('raw_wer')} -> cor_wer={entry.get('cor_wer')} | out: {res.correctedTranscript}")

    ram_after_mb = get_ollama_ram_mb()

    # Safety & reliability tests
    safety = {}
    safety["empty_input"] = correct_transcript("   ", LanguageMode.TENGLISH).to_dict()
    safety["very_long_input"] = correct_transcript("word " * 2000, LanguageMode.ENGLISH).to_dict()
    safety["timeout_handling"] = correct_transcript("Nenu office ki velthanu.", LanguageMode.TENGLISH, timeout_seconds=0.001).to_dict()
    safety["missing_model"] = correct_transcript("Hello world.", LanguageMode.ENGLISH, model_name="nonexistent-model:99b").to_dict()
    safety["unavailable_server"] = correct_transcript("Hello world.", LanguageMode.ENGLISH, ollama_url="http://127.0.0.1:59999").to_dict()
    # Repeated run consistency on TG01 (3x)
    tg01_raw = next(c["raw"] for c in cases if c["id"] == "TG01")
    rep_outputs = [correct_transcript(tg01_raw, LanguageMode.TENGLISH).correctedTranscript for _ in range(3)]
    safety["repeated_consistency_tg01"] = {"identical_across_3_runs": len(set(rep_outputs)) == 1, "outputs": rep_outputs}

    summary = {}
    for m, a in mode_agg.items():
        lats = a["latencies_ms"]
        summary[m] = {
            "count": a["count"],
            "scored": a["scored"],
            "success": a["success"],
            "exact_match": a["exact_match"],
            "raw_wer": round(a["raw_w_ed"] / max(1, a["raw_w_ref"]) * 100, 1),
            "raw_cer": round(a["raw_c_ed"] / max(1, a["raw_c_ref"]) * 100, 1),
            "cor_wer": round(a["cor_w_ed"] / max(1, a["cor_w_ref"]) * 100, 1),
            "cor_cer": round(a["cor_c_ed"] / max(1, a["cor_c_ref"]) * 100, 1),
            "avg_latency_ms": int(sum(lats) / max(1, len(lats))),
            "word_additions": a["word_additions"],
            "word_deletions": a["word_deletions"],
            "tech_preserved": f"{a['tech_preserved']}/{a['tech_total']}",
            "script_preserved": f"{a['script_preserved']}/{a['count']}",
        }

    out_obj = {
        "model": DEFAULT_MODEL_NAME,
        "ollama_url": DEFAULT_OLLAMA_URL,
        "ollama_ram_before_mb": ram_before_mb,
        "ollama_ram_after_mb": ram_after_mb,
        "summary": summary,
        "safety_tests": safety,
        "cases": case_results,
    }
    with open(os.path.join(HERE, "results.json"), "w", encoding="utf-8") as f:
        json.dump(out_obj, f, ensure_ascii=False, indent=2)
    print("\nSUMMARY:", json.dumps(summary, indent=2))
    print("OLLAMA RAM (MB): before=", ram_before_mb, "after=", ram_after_mb)
    print("SAFETY:", {k: (v.get("success") if isinstance(v, dict) and "success" in v else v) for k, v in safety.items()})


if __name__ == "__main__":
    main()
