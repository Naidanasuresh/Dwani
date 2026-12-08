import difflib
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from correction_engine import correct_transcript
from language_rules import LanguageMode
from tenglish_protection import PROTECTED_TELUGU_TOKENS, correct_tenglish_protected

SCRATCH = r"C:\Users\naida\.gemini\antigravity\brain\03d74fea-22b7-480f-857a-04fa81a30d11\scratch"
P56C_JSON = os.path.join(SCRATCH, "phase56c_results.json")

REGRESSION_CASES = [
    {
        "id": "REG01",
        "raw": "Mana React application lo backend integration complete cheyali.",
        "reference": "Mana React application lo backend integration complete cheyali.",
    },
    {
        "id": "REG02",
        "raw": "Nenu React application lo API integration chesthunnanu.",
        "reference": "Nenu React application lo API integration chesthunnanu.",
    },
    {
        "id": "REG03",
        "raw": "Nenu Python lo coding chesthunnanu.",
        "reference": "Nenu Python lo coding chesthunnanu.",
    },
    {
        "id": "REG04",
        "raw": "Mana startup customers ni ela acquire cheyyali?",
        "reference": "Mana startup customers ni ela acquire cheyyali?",
    },
    {
        "id": "REG05",
        "raw": "Nenu Dwani application lo voice typing feature develop chesanu.",
        "reference": "Nenu Dwani application lo voice typing feature develop chesanu.",
    },
    {
        "id": "REG06",
        "raw": "Mana application lo Telugu and English mixed speech ni accurate ga recognize cheyyali.",
        "reference": "Mana application lo Telugu and English mixed speech ni accurate ga recognize cheyyali.",
    },
]

REAL_56C_REFS = {
    "rec-1796105265590-3.wav": "nenu ivaala morning Dwani application meeda work chestunnaanu mana application lo voice typing feature ni improve cheyyaali user Telugu and English mixed gaa maatlaadinappudu correct gaa recognize chesi Roman English lo output ivvaali Dwani kosam speech recognition model accuracy ni test chesi test chestunnaanu technical words like React Rust Tauri database and API correct gaa recognize avvaali",
    "rec-1796105169879-2.wav": "nenu prati roju udayam aaru gantalaku nidra lechi vyaayaamam chestaanu aa tarvaata alpaahaaram chesi computer mundu koorchuntaanu ee roju maa kotta project gurinchi snehitulato charchinchi konni mukhyamaina maarpulu cheyyaalani nirnayinchukunnaanu saayantram aa panini poorti chesi intiki veltaanu",
    "rec-1796105117848-1.wav": "nenu ee roju udayam tvaragaa lechaanu alpaahaaram chesina tarvaata naa computer lo kotta project pani praarambhinchaanu",
    "rec-1796106495453-6.wav": "nenu ivaala office ki veltunnaanu",
}


def nw(s: str) -> list[str]:
    return re.sub(r"[^\w\s]", " ", s.lower()).split()


def ed_sdi(a, b) -> tuple[int, int, int, int]:
    m, n = len(a), len(b)
    dp = [[0] * (n + 1) for _ in range(m + 1)]
    for i in range(m + 1): dp[i][0] = i
    for j in range(n + 1): dp[0][j] = j
    for i in range(1, m + 1):
        for j in range(1, n + 1):
            cost = 0 if a[i - 1] == b[j - 1] else 1
            dp[i][j] = min(dp[i - 1][j] + 1, dp[i][j - 1] + 1, dp[i - 1][j - 1] + cost)
    i, j = m, n
    sub = dele = ins = 0
    while i > 0 or j > 0:
        if i > 0 and j > 0 and a[i - 1] == b[j - 1] and dp[i][j] == dp[i - 1][j - 1]:
            i -= 1; j -= 1
        elif i > 0 and j > 0 and dp[i][j] == dp[i - 1][j - 1] + 1:
            sub += 1; i -= 1; j -= 1
        elif i > 0 and dp[i][j] == dp[i - 1][j] + 1:
            dele += 1; i -= 1
        else:
            ins += 1; j -= 1
    return dp[m][n], sub, dele, ins


def score_pair(ref: str, hyp: str):
    rw, hw = nw(ref), nw(hyp)
    rc = re.sub(r"\s+", " ", ref.lower().strip())
    hc = re.sub(r"\s+", " ", hyp.lower().strip())
    we, s, d, i = ed_sdi(rw, hw)
    ce, _, _, _ = ed_sdi(rc, hc)
    return we, s, d, i, len(rw), ce, len(rc), (hyp.strip() == ref.strip())


def telugu_token_preservation(ref: str, hyp: str) -> tuple[int, int]:
    rw = nw(ref)
    hw = nw(hyp)
    sm = difflib.SequenceMatcher(None, rw, hw)
    kept = tot = 0
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        for idx in range(i1, i2):
            if rw[idx] in PROTECTED_TELUGU_TOKENS:
                tot += 1
                if tag == "equal":
                    kept += 1
    return kept, tot


def run_suite(cases: list[dict], label: str) -> dict:
    rows = []
    agg = {k: [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0] for k in ("raw", "p59a", "p59b")}
    # indices: we, s, d, i, rw, ce, rc, exact, ms, tel_kept, tel_tot
    for tc in cases:
        raw = tc["raw"]
        ref = tc.get("reference")
        res_a = correct_transcript(raw, LanguageMode.TENGLISH)
        res_b, mask = correct_tenglish_protected(raw)

        entry = {
            "id": tc["id"],
            "raw": raw,
            "reference": ref,
            "p59a_out": res_a.correctedTranscript,
            "p59a_ms": res_a.processingTimeMs,
            "p59b_out": res_b.correctedTranscript,
            "p59b_ms": res_b.processingTimeMs,
            "p59b_ok": res_b.success,
            "p59b_err": res_b.error,
            "protected_count": len(mask.placeholders),
        }

        if ref:
            for sys_k, hyp, ms in [("raw", raw, 0), ("p59a", res_a.correctedTranscript, res_a.processingTimeMs), ("p59b", res_b.correctedTranscript, res_b.processingTimeMs)]:
                we, s, d, i, rw, ce, rc, ex = score_pair(ref, hyp)
                tk, tt = telugu_token_preservation(ref, hyp)
                a = agg[sys_k]
                a[0] += we; a[1] += s; a[2] += d; a[3] += i; a[4] += rw
                a[5] += ce; a[6] += rc; a[7] += int(ex); a[8] += ms
                a[9] += tk; a[10] += tt
                entry[f"{sys_k}_wer"] = round(we / rw * 100, 1)
                entry[f"{sys_k}_cer"] = round(ce / rc * 100, 1)

        rows.append(entry)
        print(f"[{label}] {tc['id']} | raw={entry.get('raw_wer')}% -> 5.9A={entry.get('p59a_wer')}% -> 5.9B={entry.get('p59b_wer')}% ({res_b.processingTimeMs}ms) | {res_b.correctedTranscript}")

    summary = {}
    scored_n = sum(1 for tc in cases if tc.get("reference"))
    for k, a in agg.items():
        summary[k] = {
            "wer": round(a[0] / max(1, a[4]) * 100, 1),
            "cer": round(a[5] / max(1, a[6]) * 100, 1),
            "sdi": [a[1], a[2], a[3]],
            "exact_match": f"{a[7]}/{scored_n}",
            "tel_preserved": f"{a[9]}/{a[10]} ({round(a[9]/max(1,a[10])*100, 1)}%)",
            "avg_ms": int(a[8] / max(1, scored_n)),
        }
    return {"summary": summary, "cases": rows}


def main():
    with open(os.path.join(HERE, "test_cases.json"), encoding="utf-8") as f:
        all_59a = json.load(f)

    tenglish_59a = [c for c in all_59a if c["mode"] == "Tenglish"]
    res_59a_tenglish = run_suite(tenglish_59a, "5.9A-Tenglish")
    res_reg = run_suite(REGRESSION_CASES, "Regression")

    # Real-world Phase 5.6C IndicConformer Tenglish outputs (kept separate)
    with open(P56C_JSON, encoding="utf-8") as f:
        p56c = json.load(f)
    real_cases = [
        {
            "id": r["name"],
            "raw": r["final_tenglish"],
            "reference": REAL_56C_REFS[r["name"]],
        }
        for r in p56c["recordings"]
        if r["name"] in REAL_56C_REFS
    ]
    res_real = run_suite(real_cases, "Real-5.6C")

    # Explicit assertion checks for required guards
    tg07 = next(c for c in res_59a_tenglish["cases"] if c["id"] == "TG07")
    tg10 = next(c for c in res_59a_tenglish["cases"] if c["id"] == "TG10")
    checks = {
        "mana_not_manchu": "Manchu" not in tg07["p59b_out"] and "Mana" in tg07["p59b_out"],
        "chese_not_cheese": "cheese" not in tg10["p59b_out"] and "chese" in tg10["p59b_out"],
        "no_placeholder_leak": all("__TE" not in c["p59b_out"] for c in res_59a_tenglish["cases"] + res_reg["cases"] + res_real["cases"]),
    }

    out = {
        "suite_59a_tenglish": res_59a_tenglish,
        "suite_regression": res_reg,
        "suite_real_56c": res_real,
        "explicit_checks": checks,
    }
    with open(os.path.join(HERE, "phase59b_results.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)

    print("\n=== SUMMARIES ===")
    print("5.9A Tenglish:", res_59a_tenglish["summary"])
    print("Regression   :", res_reg["summary"])
    print("Real 5.6C    :", res_real["summary"])
    print("Checks       :", checks)


if __name__ == "__main__":
    main()
