import json
import os
import sys
from typing import Any

REPO_ROOT = r"C:\Users\naida\OneDrive\Desktop\Dwani"
PHASE510_DIR = os.path.join(REPO_ROOT, "tests", "experiments", "phase510")
PHASE512_DIR = os.path.join(REPO_ROOT, "tests", "experiments", "phase512")

sys.path.insert(0, PHASE510_DIR)
from evaluate_tenglish import score_utterance  # noqa: E402

VIRAMA = "\u0C4D"
ANUSVARA = "\u0C02"
VISARGA = "\u0C03"

INDEP_VOWELS = {
    "\u0C05": "a", "\u0C06": "aa", "\u0C07": "i", "\u0C08": "ee", "\u0C09": "u",
    "\u0C0A": "oo", "\u0C0B": "ru", "\u0C0E": "e", "\u0C0F": "e", "\u0C10": "ai",
    "\u0C12": "o", "\u0C13": "o", "\u0C14": "au",
}

CONSONANTS = {
    "\u0C15": "k", "\u0C16": "kh", "\u0C17": "g", "\u0C18": "gh", "\u0C19": "ng",
    "\u0C1A": "ch", "\u0C1B": "chh", "\u0C1C": "j", "\u0C1D": "jh", "\u0C1E": "ny",
    "\u0C1F": "t", "\u0C20": "th", "\u0C21": "d", "\u0C22": "dh", "\u0C23": "n",
    "\u0C24": "t", "\u0C25": "th", "\u0C26": "d", "\u0C27": "dh", "\u0C28": "n",
    "\u0C2A": "p", "\u0C2B": "ph", "\u0C2C": "b", "\u0C2D": "bh", "\u0C2E": "m",
    "\u0C2F": "y", "\u0C30": "r", "\u0C31": "r", "\u0C32": "l", "\u0C33": "l",
    "\u0C35": "v", "\u0C36": "sh", "\u0C37": "sh", "\u0C38": "s", "\u0C39": "h",
}

LABIALS = {"\u0C2A", "\u0C2B", "\u0C2C", "\u0C2D", "\u0C2E"}

MATRAS = {
    "\u0C3E": "aa", "\u0C3F": "i", "\u0C40": "ee", "\u0C41": "u", "\u0C42": "oo",
    "\u0C43": "ru", "\u0C46": "e", "\u0C47": "e", "\u0C48": "ai", "\u0C4A": "o",
    "\u0C4B": "o", "\u0C4C": "au",
}

BASE_LOANWORDS: dict[str, str] = {
    "ఆఫీస్": "office", "ఆఫీసు": "office", "ప్రాజెక్ట్": "project", "ల్యాప్టాప్": "laptop",
    "స్టార్టప్": "startup", "స్టార్టఅప్": "startup", "కస్టమర్స్": "customers", "డేటాబేస్": "database",
    "ఏపీఐ": "API", "కంప్లీట్": "complete", "డిస్కస్": "discuss", "అక్వేర్": "acquire",
    "అక్వైర్": "acquire", "ఎక్వైర్": "acquire", "ఎక్వేర్": "acquire", "వర్క్": "work",
    "మీటింగ్": "meeting", "అప్లికేషన్": "application", "అప్లికేషన్స్": "applications",
    "ఆండ్రాయిడ్": "Android", "అండ్": "and", "విండోస్": "Windows", "న్యూ": "new",
    "రికార్డ్స్": "records", "మార్నింగ్": "morning", "ప్రిపేర్": "prepare", "ఇన్సర్ట్": "insert",
    "ప్రొఫెషనల్": "professional", "ఈమెయిల్": "email", "ధ్వని": "Dwani",
    "మల్టీలింగల్": "multilingual", "మల్టీలింగ్వల్": "multilingual", "డెవలప్": "develop",
    "డెవలప్మెంట్": "development", "ప్లాట్ఫామ్": "platform", "ప్లాట్ఫామ్స్": "platforms",
    "యూజర్": "user", "యూజర్స్": "users", "కీబోర్డ్": "keyboard", "ప్రెస్": "press",
    "స్టార్ట్": "start", "స్పీచ్": "speech", "రికగ్నైజేషన్": "recognition", "రికగ్నిషన్": "recognition",
    "తెలుగు": "Telugu", "లాంగ్వేజ్": "language", "విస్పర్": "Whisper", "యూజ్": "use",
    "యూస్": "use", "ఇంగ్లీష్": "English", "ఇంప్రూవ్": "improve", "రోమన్": "Roman",
    "స్క్రిప్ట్": "script", "కన్వర్ట్": "convert", "లాంగ్": "long", "ఆడియో": "audio",
    "రికార్డింగ్": "recording", "రికార్డింగ్స్": "recordings", "మల్టిపుల్": "multiple",
    "సెగ్మెంట్": "segment", "సెగ్మెంట్స్": "segments", "డివైడ్": "divide",
    "సీక్వెన్షియల్": "sequential", "ప్రాసెస్": "process", "ఫైనల్": "final",
    "ట్రాన్స్క్రిప్ట్": "transcript", "కరెక్ట్": "correct", "ఆర్డర్": "order",
    "కంబైన్": "combine", "ఇంపార్టెంట్": "important", "ఒరిజినల్": "original",
    "ప్రిజర్వ్": "preserve", "డూప్లికేట్": "duplicate", "వర్డ్": "word", "వర్డ్స్": "words",
    "మిస్సింగ్": "missing", "సెంటెన్స్": "sentence", "సెంటెన్సెస్": "sentences",
}

BASE_PHRASES: list[tuple[tuple[str, ...], str]] = [
    (("సి", "సిలేలో", "వడ్"), "Silero VAD"),
    (("సిలేలో", "వడ్"), "Silero VAD"),
    (("సిలేరో", "వ్యాడ్"), "Silero VAD"),
    (("సిలేరో", "వాడ్"), "Silero VAD"),
    (("లాంగ్వేజ్", "కి", "ఎస్పర్"), "language ki Whisper"),
    (("వర్డ్స్", "ఆర్", "మిస్సింగ్"), "words or missing"),
    (("ఫైల్ల్", "ట్రాన్స్క్రిప్ట్"), "final transcript"),
    (("ఆడియోిక", "రికార్డింగ్"), "audio recording"),
    (("ఇండిక్", "కన్ఫర్మర్"), "IndicConformer"),
    (("వాయిస్", "టైపింగ్"), "voice typing"),
    (("వైస్", "టైపింగ్"), "voice typing"),
    (("షార్ట్", "కట్"), "shortcut"),
    (("డేటా", "బేస్"), "database"),
]

TELUGU_SUFFIXES = [("కి", "ki"), ("లో", "lo"), ("ని", "ni"), ("తో", "to"), ("కు", "ku")]


def sanitize_telugu_sequences(text: str) -> str:
    out = []
    prev = None
    for ch in text:
        if (ch == VIRAMA or ch in MATRAS) and ch == prev:
            continue
        out.append(ch)
        prev = ch
    return " ".join("".join(out).split())


def transliterate(text: str) -> str:
    s = sanitize_telugu_sequences(text)
    chars = list(s)
    out = []
    i = 0
    while i < len(chars):
        ch = chars[i]
        if ch in INDEP_VOWELS:
            out.append(INDEP_VOWELS[ch])
            i += 1
        elif ch in CONSONANTS:
            out.append(CONSONANTS[ch])
            if i + 1 < len(chars):
                nxt = chars[i + 1]
                if nxt == VIRAMA:
                    i += 2
                    continue
                if nxt in MATRAS:
                    out.append(MATRAS[nxt])
                    i += 2
                    continue
            out.append("a")
            i += 1
        elif ch == ANUSVARA:
            nxt = chars[i + 1] if i + 1 < len(chars) else None
            out.append("n" if (nxt in CONSONANTS and nxt not in LABIALS) else "m")
            i += 1
        elif ch == VISARGA:
            out.append("h")
            i += 1
        elif ch == VIRAMA or ch in MATRAS:
            i += 1
        else:
            out.append(ch)
            i += 1
    return " ".join("".join(out).split())


def restore(raw_telugu: str, loanwords: dict[str, str], phrases: list[tuple[tuple[str, ...], str]]) -> str:
    tokens = sanitize_telugu_sequences(raw_telugu).split()
    out: list[str] = []
    i = 0
    while i < len(tokens):
        matched = False
        for p_words, eng in phrases:
            n = len(p_words)
            if i + n <= len(tokens) and tuple(tokens[i : i + n]) == p_words:
                out.append(eng)
                i += n
                matched = True
                break
        if matched:
            continue
        tok = tokens[i]
        if tok in loanwords:
            out.append(loanwords[tok])
        else:
            suf_hit = None
            for te_s, ro_s in TELUGU_SUFFIXES:
                if tok.endswith(te_s) and len(tok) > len(te_s):
                    stem = tok[: -len(te_s)]
                    if stem in loanwords:
                        suf_hit = f"{loanwords[stem]} {ro_s}"
                        break
            out.append(suf_hit if suf_hit else transliterate(tok))
        i += 1
    return " ".join(out)


NATIVE_TELUGU_SAFETY_CASES = [
    ("నేను ఇవాళ ఇంటికి వెళ్లి భోజనం చేస్తాను", "nenu ivaala intiki velli bhojanam chestaanu"),
    ("మొదలు పెట్టిన పని పూర్తి చేయాలి", "modalu pettina pani poorti cheyaali"),
    ("ఆమె మాటలు విని అందరూ నవ్వారు", "aame maatalu vini andaroo navvaaru"),
    ("బయట వర్షం పడుతోంది కాబట్టి గొడుగు తీసుకొని వెళ్ళు", "bayata varsham padutondi kaabatti godugu teesukoni vellu"),
]


def evaluate_config(
    label: str,
    entries: list[dict[str, Any]],
    raw_cache: dict[str, Any],
    loanwords: dict[str, str],
    phrases: list[tuple[tuple[str, ...], str]],
) -> dict[str, Any]:
    per_utt = []
    tot_ref = tot_edits = tot_tel_m = tot_tel_t = tot_eng_m = tot_eng_t = tot_sw_p = tot_sw_t = 0
    cer_sum = 0.0
    for e in entries:
        uid = e["id"]
        hyp = restore(raw_cache[uid]["raw_telugu"], loanwords, phrases)
        sc = score_utterance(e, hyp)
        sc["hypothesis"] = hyp
        per_utt.append(sc)
        tot_ref += sc["ref_words"]
        tot_edits += sum(sc["sdi"])
        tot_tel_m += sc["counts"]["tel_match"]
        tot_tel_t += sc["counts"]["tel_total"]
        tot_eng_m += sc["counts"]["eng_match"]
        tot_eng_t += sc["counts"]["eng_total"]
        tot_sw_p += sc["counts"]["switches_preserved"]
        tot_sw_t += sc["counts"]["switches_total"]
        cer_sum += sc["cer_pct"]

    native_safety_pass = all(restore(te, loanwords, phrases) == expected for te, expected in NATIVE_TELUGU_SAFETY_CASES)
    return {
        "config": label,
        "overall_wer_pct": round(100.0 * tot_edits / max(1, tot_ref), 2),
        "word_edits": tot_edits,
        "total_ref_words": tot_ref,
        "avg_cer_pct": round(cer_sum / len(entries), 2),
        "telugu_word_acc_pct": round(100.0 * tot_tel_m / max(1, tot_tel_t), 2),
        "english_word_acc_pct": round(100.0 * tot_eng_m / max(1, tot_eng_t), 2),
        "code_switch_preservation_pct": round(100.0 * tot_sw_p / max(1, tot_sw_t), 2),
        "native_telugu_safety_pass": native_safety_pass,
        "utterances": per_utt,
    }


def main() -> None:
    with open(os.path.join(PHASE510_DIR, "benchmark_dataset.json"), "r", encoding="utf-8") as f:
        dataset = json.load(f)
    with open(os.path.join(PHASE512_DIR, "raw_telugu_cache.json"), "r", encoding="utf-8") as f:
        raw_cache = json.load(f)
    with open(os.path.join(PHASE512_DIR, "phase512_candidate_vocabulary.json"), "r", encoding="utf-8") as f:
        cand = json.load(f)

    verified = [e for e in dataset["entries"] if e["reference_status"] == "verified_from_audio"]

    tier1_loan = dict(BASE_LOANWORDS)
    for item in cand["tier1_verified_exact_tokens"]:
        tier1_loan[item["raw_telugu"]] = item["restored_english"]

    tier12_phrases = [
        (tuple(p["raw_telugu_phrase"]), p["restored_english"])
        for p in cand["tier2_verified_contextual_phrases"]
    ] + list(BASE_PHRASES)

    res_base = evaluate_config("baseline_production_vocab", verified, raw_cache, BASE_LOANWORDS, BASE_PHRASES)
    res_t1 = evaluate_config("tier1_safe_exact", verified, raw_cache, tier1_loan, BASE_PHRASES)
    res_t12 = evaluate_config("tier1_plus_contextual_phrases", verified, raw_cache, tier1_loan, tier12_phrases)

    out = {"configs": [res_base, res_t1, res_t12]}
    out_path = os.path.join(PHASE512_DIR, "phase512_results.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2, ensure_ascii=False)

    for cfg in out["configs"]:
        print(
            f"{cfg['config']:30s} | WER={cfg['overall_wer_pct']:5.2f}% ({cfg['word_edits']}/{cfg['total_ref_words']}) "
            f"| CER={cfg['avg_cer_pct']:5.2f}% | Tel={cfg['telugu_word_acc_pct']:5.2f}% "
            f"| Eng={cfg['english_word_acc_pct']:5.2f}% | Switch={cfg['code_switch_preservation_pct']:5.2f}% "
            f"| NativeSafe={cfg['native_telugu_safety_pass']}"
        )


if __name__ == "__main__":
    main()
