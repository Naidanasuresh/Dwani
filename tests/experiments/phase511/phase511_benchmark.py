import ctypes
import ctypes.wintypes as wintypes
import difflib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import wave
from typing import Any

REPO_ROOT = r"C:\Users\naida\OneDrive\Desktop\Dwani"
PHASE510_DATASET = os.path.join(REPO_ROOT, "tests", "experiments", "phase510", "benchmark_dataset.json")
PHASE510_DIR = os.path.join(REPO_ROOT, "tests", "experiments", "phase510")
OUT_DIR = os.path.join(REPO_ROOT, "tests", "experiments", "phase511")
os.makedirs(OUT_DIR, exist_ok=True)

sys.path.insert(0, PHASE510_DIR)
from evaluate_tenglish import score_utterance, tokenize  # noqa: E402

VAD_EXE = os.path.join(REPO_ROOT, "apps", "windows", "src-tauri", "target", "debug", "vad_benchmark.exe")
SHERPA_EXE = os.path.join(os.environ["LOCALAPPDATA"], "com.dwani.desktop", "bin", "sherpa-onnx-offline.exe")
INDIC_MODEL = os.path.join(os.environ["LOCALAPPDATA"], "com.dwani.desktop", "models", "indicconformer-te.int8.onnx")
INDIC_TOKENS = os.path.join(os.environ["LOCALAPPDATA"], "com.dwani.desktop", "models", "indicconformer-tokens.txt")
WHISPER_CLI = os.path.join(os.environ["LOCALAPPDATA"], "com.dwani.desktop", "bin", "whisper-cli.exe")
WHISPER_MODEL = os.path.join(os.environ["LOCALAPPDATA"], "com.dwani.desktop", "models", "ggml-small-q5_1.bin")
TENGLISH_PROMPT = "Nenu Dwani application build chestunnanu. Telugu and English support kavali. Eroju meeting undi, repu demo cheddam."

PROTECTED_TELUGU = {
    "nenu", "neenu", "memu", "manam", "mana", "maa", "naa", "nuvvu", "meeru", "meeku",
    "vaaru", "vaadu", "idi", "adi", "ee", "aa", "e", "oka", "konni", "anni", "prati",
    "ane", "ani", "lo", "loki", "ki", "ku", "ni", "nu", "tho", "to", "nunchi", "meeda",
    "kosam", "gurinchi", "mundu", "tarvaata", "taruvata", "tarvaatha", "lopla", "bayata",
    "daggara", "kani", "mariyu", "lekapothe", "kaani", "sare", "gaa", "ga", "kooda",
    "ivaala", "eevela", "repu", "udayam", "saayantram", "madhyaahnam", "roju", "vaaram",
    "cheyyaali", "cheyali", "chestunnaanu", "chestunnanu", "chestunnaa", "chestaanu",
    "cheddam", "cheddaam", "chesaanu", "chesi", "chese", "cheyyi", "cheyagalagaali",
    "avvaali", "avtundi", "avvaledu", "ayyinda", "ayyaaka", "ayinappudu", "undi", "unnayi",
    "unnaa", "unna", "veltaanu", "veltunnaanu", "velli", "vellu", "veldaam", "lechaanu",
    "lechi", "koorchuntaanu", "charchinchi", "nirnayinchukunnaanu", "praarambhinchaanu",
    "maatlaadinappudu", "matlaadaali", "ivvaali", "choodu", "kalavaali", "undakoodadu",
    "vyaayaamam", "alpaahaaram", "snehitulato", "mukhyamaina", "maarpulu", "panini",
    "poorti", "intiki", "tvaragaa", "kotta", "pani", "gantalaku", "aaru", "nidra",
    "aaphees", "aapheesu", "kompyootar", "kompyutar",
}

TELUGU_SUFFIXES = (
    "tunnaanu", "tunnanu", "taanu", "daam", "yaali", "aali", "aaru", "aanu",
    "inappudu", "unte", "undi", "ledu", "koodadu", "gurinchi", "loki", "nunchi",
)

# Curated English lexicon for specialist gating (non-Telugu common/tech words)
ENGLISH_SPECIALIST_LEXICON = {
    "dwani", "react", "rust", "tauri", "database", "api", "windows", "android",
    "whisper", "indicconformer", "silero", "vad", "docker", "kubernetes",
    "application", "voice", "typing", "develop", "development", "multilingual",
    "platforms", "platform", "work", "user", "users", "keyboard", "shortcut",
    "press", "start", "speech", "recognition", "telugu", "language", "use",
    "english", "improve", "roman", "script", "convert", "long", "audio",
    "recordings", "recording", "multiple", "segments", "segment", "divide",
    "sequential", "process", "final", "transcript", "correct", "order",
    "combine", "important", "original", "preserve", "duplicate", "words",
    "missing", "sentences", "morning", "feature", "mixed", "output", "model",
    "accuracy", "test", "technical", "like", "office", "project", "computer",
    "small", "transcription", "and", "or", "for", "the", "this", "that",
}


def is_protected_telugu(tok: str) -> bool:
    t = tok.lower()
    if t in PROTECTED_TELUGU:
        return True
    return len(t) >= 6 and t.endswith(TELUGU_SUFFIXES)


def consonant_skeleton(tok: str) -> str:
    t = tok.lower()
    t = t.replace("ph", "f").replace("sh", "s").replace("kh", "k").replace("bh", "b")
    t = t.replace("th", "t").replace("dh", "d").replace("gh", "g").replace("v", "w")
    t = re.sub(r"[aeiouy]", "", t)
    t = re.sub(r"(.)\1+", r"\1", t)
    return t


def phonetic_similarity(a: str, b: str) -> float:
    r1 = difflib.SequenceMatcher(None, a.lower(), b.lower()).ratio()
    sk1, sk2 = consonant_skeleton(a), consonant_skeleton(b)
    r2 = difflib.SequenceMatcher(None, sk1, sk2).ratio() if (sk1 or sk2) else 0.0
    return max(r1, 0.5 * r1 + 0.5 * r2)


def run_job(cmd: list[str]) -> tuple[str, str, int, float]:
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    class IO_COUNTERS(ctypes.Structure):
        _fields_ = [("r", ctypes.c_uint64), ("w", ctypes.c_uint64), ("o", ctypes.c_uint64), ("rt", ctypes.c_uint64), ("wt", ctypes.c_uint64), ("ot", ctypes.c_uint64)]

    class JOBOBJECT_BASIC_LIMIT_INFORMATION(ctypes.Structure):
        _fields_ = [("p", ctypes.c_int64), ("j", ctypes.c_int64), ("f", wintypes.DWORD), ("minw", ctypes.c_size_t), ("maxw", ctypes.c_size_t), ("a", wintypes.DWORD), ("aff", ctypes.c_size_t), ("pr", wintypes.DWORD), ("sc", ctypes.c_size_t)]

    class JOBOBJECT_EXTENDED_LIMIT_INFORMATION(ctypes.Structure):
        _fields_ = [("b", JOBOBJECT_BASIC_LIMIT_INFORMATION), ("io", IO_COUNTERS), ("pm", ctypes.c_size_t), ("jm", ctypes.c_size_t), ("ppm", ctypes.c_size_t), ("pjm", ctypes.c_size_t)]

    job = kernel32.CreateJobObjectW(None, None)
    t0 = time.perf_counter()
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace")
    kernel32.AssignProcessToJobObject(job, int(proc._handle))
    out, err = proc.communicate()
    ms = int((time.perf_counter() - t0) * 1000)
    info = JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
    ret = wintypes.DWORD(0)
    kernel32.QueryInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info), ctypes.byref(ret))
    kernel32.CloseHandle(job)
    if proc.returncode != 0:
        raise RuntimeError(f"Command failed ({proc.returncode}): {' '.join(cmd)}\n{err}")
    return out.strip(), err.strip(), ms, round(info.pjm / (1024 * 1024), 1)


def parse_whisper_time(ts: str) -> float:
    # "00:00:01,230" -> 1.23
    h, m, s_ms = ts.split(":")
    s, ms = s_ms.split(",")
    return int(h) * 3600 + int(m) * 60 + int(s) + int(ms) / 1000.0


def run_whisper_json(wav_path: str, lang: str, prompt: str | None, tmp_prefix: str) -> dict[str, Any]:
    cmd = [WHISPER_CLI, "-m", WHISPER_MODEL, "-f", wav_path, "-l", lang, "-ojf", "-of", tmp_prefix, "--no-prints"]
    if prompt:
        cmd.extend(["--prompt", prompt])
    _, _, ms, pmb = run_job(cmd)
    with open(tmp_prefix + ".json", "r", encoding="utf-8", errors="replace") as f:
        data = json.load(f)

    words: list[dict[str, Any]] = []
    full_text_parts: list[str] = []
    for seg in data.get("transcription", []):
        full_text_parts.append(seg.get("text", "").strip())
        cur_chars: list[str] = []
        cur_probs: list[float] = []
        cur_start: float | None = None
        cur_end: float | None = None
        for tok in seg.get("tokens", []):
            txt = tok.get("text", "")
            if txt.startswith("[_") and txt.endswith("]"):
                continue
            t_from = tok["offsets"]["from"] / 1000.0
            t_to = tok["offsets"]["to"] / 1000.0
            p = float(tok.get("p", 0.0))
            if txt.startswith(" ") and cur_chars:
                w = "".join(cur_chars).strip()
                if re.search(r"[A-Za-z0-9]", w):
                    words.append({
                        "word": re.sub(r"^[^A-Za-z0-9]+|[^A-Za-z0-9]+$", "", w),
                        "start": round(cur_start or t_from, 3),
                        "end": round(cur_end or t_to, 3),
                        "p": round(sum(cur_probs) / max(1, len(cur_probs)), 3),
                    })
                cur_chars = [txt]
                cur_probs = [p]
                cur_start = t_from
                cur_end = t_to
            else:
                if cur_start is None:
                    cur_start = t_from
                cur_chars.append(txt)
                cur_probs.append(p)
                cur_end = t_to
        if cur_chars:
            w = "".join(cur_chars).strip()
            if re.search(r"[A-Za-z0-9]", w):
                words.append({
                    "word": re.sub(r"^[^A-Za-z0-9]+|[^A-Za-z0-9]+$", "", w),
                    "start": round(cur_start or 0.0, 3),
                    "end": round(cur_end or 0.0, 3),
                    "p": round(sum(cur_probs) / max(1, len(cur_probs)), 3),
                })

    return {
        "detected_language": data.get("result", {}).get("language"),
        "text": " ".join(p for p in full_text_parts if p).strip(),
        "words": [w for w in words if w["word"]],
        "latency_ms": ms,
        "peak_ram_mb": pmb,
    }


def run_sherpa_with_timestamps(wav_path: str, offset_s: float = 0.0) -> dict[str, Any]:
    cmd = [
        SHERPA_EXE,
        f"--nemo-ctc-model={INDIC_MODEL}",
        f"--tokens={INDIC_TOKENS}",
        "--num-threads=4",
        "--decoding-method=greedy_search",
        wav_path,
    ]
    out, err, ms, pmb = run_job(cmd)
    raw_json = None
    for line in (out + "\n" + err).splitlines():
        s = line.strip()
        if s.startswith("{") and s.endswith("}"):
            try:
                raw_json = json.loads(s)
            except json.JSONDecodeError:
                pass
    if not raw_json:
        return {"text": "", "words": [], "latency_ms": ms, "peak_ram_mb": pmb}

    tokens = raw_json.get("tokens", [])
    timestamps = raw_json.get("timestamps", [])
    words = []
    cur_toks: list[str] = []
    cur_times: list[float] = []
    for tok, ts in zip(tokens, timestamps):
        if tok.startswith(" ") and cur_toks:
            words.append({
                "raw_telugu": "".join(cur_toks).strip(),
                "start": round(offset_s + cur_times[0], 3),
                "end": round(offset_s + cur_times[-1] + 0.08, 3),
            })
            cur_toks = [tok]
            cur_times = [float(ts)]
        else:
            cur_toks.append(tok)
            cur_times.append(float(ts))
    if cur_toks:
        words.append({
            "raw_telugu": "".join(cur_toks).strip(),
            "start": round(offset_s + cur_times[0], 3),
            "end": round(offset_s + cur_times[-1] + 0.08, 3),
        })
    return {"text": raw_json.get("text", ""), "words": words, "latency_ms": ms, "peak_ram_mb": pmb}


def slice_wav(src_wav: str, dst_wav: str, start_ms: int, end_ms: int) -> None:
    with wave.open(src_wav, "rb") as r:
        sr = r.getframerate()
        n_ch = r.getnchannels()
        sw = r.getsampwidth()
        s_idx = max(0, int(start_ms * sr / 1000))
        e_idx = min(r.getnframes(), int(end_ms * sr / 1000))
        r.setpos(s_idx)
        frames = r.readframes(max(0, e_idx - s_idx))
    with wave.open(dst_wav, "wb") as w:
        w.setnchannels(n_ch)
        w.setsampwidth(sw)
        w.setframerate(sr)
        w.writeframes(frames)


def fuse_token_level(indic_text: str, whisper_words: list[dict[str, Any]]) -> tuple[str, list[dict[str, Any]]]:
    """Approach C: Sequence-aligned token-level fusion with strict Telugu protection."""
    ind_tokens = indic_text.split()
    wh_tokens = [w["word"] for w in whisper_words]
    wh_lower = [w.lower() for w in wh_tokens]
    ind_lower = [t.lower() for t in ind_tokens]

    sm = difflib.SequenceMatcher(None, ind_lower, wh_lower, autojunk=False)
    fused: list[str] = []
    decisions: list[dict[str, Any]] = []

    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            for k in range(i1, i2):
                fused.append(ind_tokens[k])
        elif tag == "delete":
            # Never drop IndicConformer tokens (Whisper often drops Telugu or whole clauses)
            for k in range(i1, i2):
                fused.append(ind_tokens[k])
        elif tag == "insert":
            # Do not blindly insert Whisper-only words (prevents hallucinated translations/duplications)
            continue
        elif tag == "replace":
            span_i = ind_tokens[i1:i2]
            span_w = whisper_words[j1:j2]
            # Only perform 1-to-1 or aligned English-specialist replacement when safe
            for idx, itok in enumerate(span_i):
                if is_protected_telugu(itok):
                    fused.append(itok)
                    continue
                if idx < len(span_w):
                    wobj = span_w[idx]
                    wtok = wobj["word"]
                    wlow = wtok.lower()
                    sim = phonetic_similarity(itok, wtok)
                    if (
                        wlow in ENGLISH_SPECIALIST_LEXICON
                        and not is_protected_telugu(wlow)
                        and sim >= 0.52
                        and wtok != itok
                    ):
                        fused.append(wtok)
                        decisions.append({"rule": "C_phonetic_en", "from": itok, "to": wtok, "sim": round(sim, 3)})
                        continue
                fused.append(itok)
    return " ".join(fused), decisions


def fuse_timestamp_aware(
    indic_tokens_with_time: list[dict[str, Any]],
    whisper_words: list[dict[str, Any]],
) -> tuple[str, list[dict[str, Any]]]:
    """Approach D: Timestamp-aware fusion aligning IndicConformer word intervals to Whisper word intervals."""
    fused: list[str] = []
    decisions: list[dict[str, Any]] = []
    used_whisper: set[int] = set()

    for itok_obj in indic_tokens_with_time:
        itok = itok_obj["text"]
        istart, iend = itok_obj["start"], itok_obj["end"]
        if is_protected_telugu(itok):
            fused.append(itok)
            continue

        best_idx = None
        best_score = 0.0
        for widx, wobj in enumerate(whisper_words):
            if widx in used_whisper:
                continue
            wlow = wobj["word"].lower()
            if wlow not in ENGLISH_SPECIALIST_LEXICON or is_protected_telugu(wlow):
                continue
            # Temporal proximity: overlap or center distance <= 0.65s
            icenter = 0.5 * (istart + iend)
            wcenter = 0.5 * (wobj["start"] + wobj["end"])
            dist = abs(icenter - wcenter)
            if dist > 0.65:
                continue
            sim = phonetic_similarity(itok, wobj["word"])
            if sim >= 0.52:
                score = sim - 0.15 * dist
                if score > best_score:
                    best_score = score
                    best_idx = widx

        if best_idx is not None:
            wobj = whisper_words[best_idx]
            used_whisper.add(best_idx)
            if wobj["word"] != itok:
                decisions.append({
                    "rule": "D_timestamp_en",
                    "from": itok,
                    "to": wobj["word"],
                    "t_indic": [istart, iend],
                    "t_whisper": [wobj["start"], wobj["end"]],
                    "p": wobj["p"],
                })
            fused.append(wobj["word"])
        else:
            fused.append(itok)

    return " ".join(fused), decisions


def main() -> None:
    with open(PHASE510_DATASET, "r", encoding="utf-8") as f:
        dataset = json.load(f)

    verified_entries = [e for e in dataset["entries"] if e["reference_status"] == "verified_from_audio"]
    per_utterance: list[dict[str, Any]] = []

    with tempfile.TemporaryDirectory(prefix="phase511_") as tmpdir:
        for entry in verified_entries:
            uid = entry["id"]
            wav_path = entry["audio_path"]
            dur_s = entry["duration_s"]
            print(f"[{uid}] Processing {entry['audio_filename']} ({dur_s}s)...", flush=True)

            # Approach A: IndicConformer-only baseline (production VAD pipeline)
            vad_out, _, a_ms, a_ram = run_job([VAD_EXE, "silero", wav_path])
            a_json = json.loads(vad_out)
            a_text = a_json["final_tenglish"]

            # Approach B: Whisper multilingual-only baseline (-l auto)
            b_json = run_whisper_json(wav_path, "auto", None, os.path.join(tmpdir, f"{uid}_b"))
            b_text = b_json["text"]

            # Whisper English specialist (-l en) for Approaches C & D
            wh_en = run_whisper_json(wav_path, "en", TENGLISH_PROMPT, os.path.join(tmpdir, f"{uid}_en"))

            # Approach C: Full-audio dual-ASR token-level fusion
            c_text, c_decisions = fuse_token_level(a_text, wh_en["words"])

            # Approach D & E: Per-VAD-segment execution for timestamps (D) and speech-region routing (E)
            indic_words_timed: list[dict[str, Any]] = []
            d_extra_ms = 0
            d_max_ram = a_ram
            e_region_texts: list[str] = []
            e_decisions: list[dict[str, Any]] = []
            e_ms = a_json["vad_ms"]
            e_max_ram = 0.0

            for seg in a_json["segments"]:
                s_idx = seg["index"]
                seg_wav = os.path.join(tmpdir, f"{uid}_seg{s_idx}.wav")
                slice_wav(wav_path, seg_wav, seg["start_ms"], seg["end_ms"])

                # Sherpa tokens + timestamps for this VAD segment
                sh = run_sherpa_with_timestamps(seg_wav, offset_s=seg["start_ms"] / 1000.0)
                d_extra_ms += sh["latency_ms"]
                d_max_ram = max(d_max_ram, sh["peak_ram_mb"])

                # Map segment final_tenglish words onto sherpa timed words when counts align
                seg_final_words = seg["final_tenglish"].split()
                for wi, fw in enumerate(seg_final_words):
                    if wi < len(sh["words"]):
                        indic_words_timed.append({"text": fw, "start": sh["words"][wi]["start"], "end": sh["words"][wi]["end"]})
                    else:
                        indic_words_timed.append({"text": fw, "start": seg["start_ms"] / 1000.0, "end": seg["end_ms"] / 1000.0})

                # Approach E: Speech-region routing (Whisper -l en per VAD region)
                wh_seg = run_whisper_json(seg_wav, "en", TENGLISH_PROMPT, os.path.join(tmpdir, f"{uid}_seg{s_idx}_en"))
                e_ms += seg["asr_ms"] + wh_seg["latency_ms"]
                e_max_ram = max(e_max_ram, sh["peak_ram_mb"], wh_seg["peak_ram_mb"])

                # Region-level decision: fuse region tokens if English density is meaningful, else keep IndicConformer
                ind_seg_toks = seg["final_tenglish"].split()
                wh_seg_en_hits = sum(1 for w in wh_seg["words"] if w["word"].lower() in ENGLISH_SPECIALIST_LEXICON and w["p"] >= 0.55)
                if wh_seg_en_hits >= 2:
                    reg_fused, reg_dec = fuse_token_level(seg["final_tenglish"], wh_seg["words"])
                    e_region_texts.append(reg_fused)
                    e_decisions.extend(reg_dec)
                else:
                    e_region_texts.append(seg["final_tenglish"])

            # Note: for multi-segment overlap deduplication, keep A's overlap-resolved text if 1 segment, else join
            d_text, d_decisions = fuse_timestamp_aware(indic_words_timed, wh_en["words"])
            e_text = " ".join(t for t in e_region_texts if t).strip()

            # Score all 5 approaches
            approaches = {
                "A_indic_only": {"text": a_text, "latency_ms": a_ms, "peak_ram_mb": a_ram},
                "B_whisper_multi": {"text": b_text, "latency_ms": b_json["latency_ms"], "peak_ram_mb": b_json["peak_ram_mb"], "detected_lang": b_json["detected_language"]},
                "C_token_fusion": {"text": c_text, "latency_ms": a_ms + wh_en["latency_ms"], "peak_ram_mb": max(a_ram, wh_en["peak_ram_mb"]), "decisions": c_decisions},
                "D_timestamp_fusion": {"text": d_text, "latency_ms": d_extra_ms + wh_en["latency_ms"], "peak_ram_mb": max(d_max_ram, wh_en["peak_ram_mb"]), "decisions": d_decisions},
                "E_region_routing": {"text": e_text, "latency_ms": e_ms, "peak_ram_mb": e_max_ram, "decisions": e_decisions},
            }

            scored_approaches = {}
            for k, v in approaches.items():
                sc = score_utterance(entry, v["text"])
                sc["latency_ms"] = v["latency_ms"]
                sc["peak_ram_mb"] = v["peak_ram_mb"]
                sc["rtf"] = round((v["latency_ms"] / 1000.0) / dur_s, 3)
                sc["hypothesis"] = v["text"]
                if "detected_lang" in v:
                    sc["detected_lang"] = v["detected_lang"]
                if "decisions" in v:
                    sc["decisions"] = v["decisions"]
                scored_approaches[k] = sc

            per_utterance.append({
                "id": uid,
                "source_id": entry["source_id"],
                "audio_filename": entry["audio_filename"],
                "duration_s": dur_s,
                "reference_transcript": entry["reference_transcript"],
                "whisper_en_text": wh_en["text"],
                "approaches": scored_approaches,
            })

    # Aggregate totals across all 6 verified clips
    summary = {}
    approach_keys = ["A_indic_only", "B_whisper_multi", "C_token_fusion", "D_timestamp_fusion", "E_region_routing"]
    total_dur = sum(u["duration_s"] for u in per_utterance)
    for ak in approach_keys:
        tot_ref = sum(u["approaches"][ak]["ref_words"] for u in per_utterance)
        tot_edits = sum(sum(u["approaches"][ak]["sdi"]) for u in per_utterance)
        tot_tel_m = sum(u["approaches"][ak]["counts"]["tel_match"] for u in per_utterance)
        tot_tel_t = sum(u["approaches"][ak]["counts"]["tel_total"] for u in per_utterance)
        tot_eng_m = sum(u["approaches"][ak]["counts"]["eng_match"] for u in per_utterance)
        tot_eng_t = sum(u["approaches"][ak]["counts"]["eng_total"] for u in per_utterance)
        tot_sw_p = sum(u["approaches"][ak]["counts"]["switches_preserved"] for u in per_utterance)
        tot_sw_t = sum(u["approaches"][ak]["counts"]["switches_total"] for u in per_utterance)
        tot_lat = sum(u["approaches"][ak]["latency_ms"] for u in per_utterance)
        max_ram = max(u["approaches"][ak]["peak_ram_mb"] for u in per_utterance)
        avg_cer = round(sum(u["approaches"][ak]["cer_pct"] for u in per_utterance) / len(per_utterance), 2)
        avg_rom = round(sum(u["approaches"][ak]["roman_telugu_consistency_pct"] or 0 for u in per_utterance) / len(per_utterance), 2)
        summary[ak] = {
            "overall_wer_pct": round(100.0 * tot_edits / max(1, tot_ref), 2),
            "word_edits": tot_edits,
            "total_ref_words": tot_ref,
            "avg_cer_pct": avg_cer,
            "telugu_word_acc_pct": round(100.0 * tot_tel_m / max(1, tot_tel_t), 2),
            "english_word_acc_pct": round(100.0 * tot_eng_m / max(1, tot_eng_t), 2),
            "code_switch_preservation_pct": round(100.0 * tot_sw_p / max(1, tot_sw_t), 2),
            "avg_roman_telugu_consistency_pct": avg_rom,
            "total_latency_ms": tot_lat,
            "overall_rtf": round((tot_lat / 1000.0) / total_dur, 3),
            "peak_ram_mb": max_ram,
        }

    out = {"summary": summary, "utterances": per_utterance}
    out_path = os.path.join(OUT_DIR, "phase511_results.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2, ensure_ascii=False)
    print("Saved:", out_path)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
