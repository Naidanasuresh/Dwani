import concurrent.futures
import ctypes
import ctypes.wintypes as wintypes
import difflib
import hashlib
import json
import os
import re
import subprocess
import time
import wave

REPO_ROOT = r"C:\Users\naida\OneDrive\Desktop\Dwani"
OUT_DIR = os.path.join(REPO_ROOT, "tests", "experiments", "phase58e")
os.makedirs(OUT_DIR, exist_ok=True)

SCRATCH = r"C:\Users\naida\.gemini\antigravity\brain\03d74fea-22b7-480f-857a-04fa81a30d11\scratch"
P58D_DATASET = os.path.join(SCRATCH, "phase58d_unseen_dataset.json")
REC_DIR = os.path.join(os.environ["LOCALAPPDATA"], "com.dwani.desktop", "recordings")

VAD_EXE = os.path.join(REPO_ROOT, "apps", "windows", "src-tauri", "target", "debug", "vad_benchmark.exe")
WHISPER_CLI = os.path.join(os.environ["LOCALAPPDATA"], "com.dwani.desktop", "bin", "whisper-cli.exe")
WHISPER_MODEL = os.path.join(os.environ["LOCALAPPDATA"], "com.dwani.desktop", "models", "ggml-small-q5_1.bin")
TENGLISH_PROMPT = "Nenu Dwani application build chestunnanu. Telugu and English support kavali. Eroju meeting undi, repu demo cheddam."

AVAILABLE_RECORDINGS = [
    {
        "id": "AV01",
        "category": "software_development",
        "speed": "normal",
        "wav": os.path.join(REC_DIR, "rec-1796105482050-4.wav"),
        "ref": "nenu Dwani ane multilingual voice typing application develop chestunnaanu ee application Windows and Android platforms lo work avvaali user e application lo unnaa sare keyboard shortcut press chesi voice typing start cheyagalagaali speech recognition kosam Telugu language ki IndicConformer use chestunnaamu English language ki Whisper use chestunnaamu English recognition improve cheyadaaniki Telugu speech ni Roman English script loki convert chestunnaamu long audio recordings ni Silero VAD use chesi multiple segments gaa divide chestunnaamu prati segment ni sequential gaa process chesi final transcript correct order lo combine cheyyaali important gaa original audio recording preserve cheyyaali duplicate words or missing sentences undakoodadu",
        "english_tokens": {"dwani", "multilingual", "voice", "typing", "application", "develop", "windows", "and", "android", "platforms", "work", "user", "keyboard", "shortcut", "press", "start", "speech", "recognition", "telugu", "language", "indicconformer", "use", "english", "whisper", "improve", "roman", "script", "convert", "long", "audio", "recordings", "silero", "vad", "multiple", "segments", "divide", "sequential", "process", "final", "transcript", "correct", "order", "combine", "important", "original", "recording", "preserve", "duplicate", "words", "or", "missing", "sentences"},
    },
    {
        "id": "AV02",
        "category": "software_development",
        "speed": "normal",
        "wav": os.path.join(REC_DIR, "rec-1796105265590-3.wav"),
        "ref": "nenu ivaala morning Dwani application meeda work chestunnaanu mana application lo voice typing feature ni improve cheyyaali user Telugu and English mixed gaa maatlaadinappudu correct gaa recognize chesi Roman English lo output ivvaali Dwani kosam speech recognition model accuracy ni test chesi test chestunnaanu technical words like React Rust Tauri database and API correct gaa recognize avvaali",
        "english_tokens": {"morning", "dwani", "application", "work", "voice", "typing", "feature", "improve", "user", "telugu", "and", "english", "mixed", "correct", "recognize", "roman", "output", "speech", "recognition", "model", "accuracy", "test", "technical", "words", "like", "react", "rust", "tauri", "database", "api"},
    },
    {
        "id": "AV03",
        "category": "natural_code_mixed_quiet",
        "speed": "normal",
        "wav": os.path.join(REC_DIR, "rec-1796062357898-4.wav"),
        "ref": "nenu ivaala morning office ki velli Dwani project meeda work chestunnaa chestaanu mana application lo voice typing feature improve cheyyaali Telugu and English mixed gaa maatlaadinappudu correct gaa recognize chesi Roman English lo output ivvaali long recording ni small segments gaa divide chesi transcription accuracy improve cheyyaali",
        "english_tokens": {"morning", "office", "dwani", "project", "work", "application", "voice", "typing", "feature", "improve", "telugu", "and", "english", "mixed", "correct", "recognize", "roman", "output", "long", "recording", "small", "segments", "divide", "transcription", "accuracy"},
    },
    {
        "id": "AV04",
        "category": "everyday_conversation",
        "speed": "normal",
        "wav": os.path.join(REC_DIR, "rec-1796105169879-2.wav"),
        "ref": "nenu prati roju udayam aaru gantalaku nidra lechi vyaayaamam chestaanu aa tarvaata alpaahaaram chesi computer mundu koorchuntaanu ee roju maa kotta project gurinchi snehitulato charchinchi konni mukhyamaina maarpulu cheyyaalani nirnayinchukunnaanu saayantram aa panini poorti chesi intiki veltaanu",
        "english_tokens": {"computer", "project"},
    },
    {
        "id": "AV05",
        "category": "everyday_short",
        "speed": "normal",
        "wav": os.path.join(REC_DIR, "rec-1796105117848-1.wav"),
        "ref": "nenu ee roju udayam tvaragaa lechaanu alpaahaaram chesina tarvaata naa computer lo kotta project pani praarambhinchaanu",
        "english_tokens": {"computer", "project"},
    },
    {
        "id": "AV06",
        "category": "business_short",
        "speed": "normal",
        "wav": os.path.join(REC_DIR, "rec-1796106495453-6.wav"),
        "ref": "nenu ivaala office ki veltunnaanu",
        "english_tokens": {"office"},
    },
]

# Win32 Job Object for Peak RAM
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
class IO_COUNTERS(ctypes.Structure):
    _fields_ = [("r", ctypes.c_uint64), ("w", ctypes.c_uint64), ("o", ctypes.c_uint64), ("rt", ctypes.c_uint64), ("wt", ctypes.c_uint64), ("ot", ctypes.c_uint64)]
class JOBOBJECT_BASIC_LIMIT_INFORMATION(ctypes.Structure):
    _fields_ = [("p", ctypes.c_int64), ("j", ctypes.c_int64), ("f", wintypes.DWORD), ("minw", ctypes.c_size_t), ("maxw", ctypes.c_size_t), ("a", wintypes.DWORD), ("aff", ctypes.c_size_t), ("pr", wintypes.DWORD), ("sc", wintypes.DWORD)]
class JOBOBJECT_EXTENDED_LIMIT_INFORMATION(ctypes.Structure):
    _fields_ = [("b", JOBOBJECT_BASIC_LIMIT_INFORMATION), ("io", IO_COUNTERS), ("pm", ctypes.c_size_t), ("jm", ctypes.c_size_t), ("ppm", ctypes.c_size_t), ("pjm", ctypes.c_size_t)]


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def wav_duration_s(path: str) -> float:
    with wave.open(path, "rb") as w:
        return round(w.getnframes() / w.getframerate(), 2)


def run_job(cmd: list[str]) -> tuple[str, str, int, float]:
    job = kernel32.CreateJobObjectW(None, None)
    t0 = time.perf_counter()
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8")
    kernel32.AssignProcessToJobObject(job, int(proc._handle))
    out, err = proc.communicate()
    ms = int((time.perf_counter() - t0) * 1000)
    info = JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
    ret = wintypes.DWORD(0)
    kernel32.QueryInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info), ctypes.byref(ret))
    kernel32.CloseHandle(job)
    if proc.returncode != 0:
        raise RuntimeError(f"Command failed: {err}")
    return out.strip(), err.strip(), ms, round(info.pjm / (1024 * 1024), 1)


def run_indic(wav_path: str) -> tuple[dict, int, float]:
    out, _, ms, pmb = run_job([VAD_EXE, "silero", wav_path])
    return json.loads(out), ms, pmb


def run_whisper(wav_path: str) -> tuple[str, int, float]:
    out, _, ms, pmb = run_job([
        WHISPER_CLI, "-m", WHISPER_MODEL, "-f", wav_path,
        "-l", "en", "-nt", "--no-prints", "--prompt", TENGLISH_PROMPT,
    ])
    return out, ms, pmb


def phonetic_skeleton(word: str) -> str:
    w = re.sub(r"[^a-z]", "", word.lower())
    w = w.replace("ph", "f").replace("aa", "a").replace("ee", "i").replace("oo", "u")
    w = w.replace("ck", "k").replace("c", "k").replace("q", "k").replace("z", "s")
    # Collapse consecutive duplicates
    out = []
    for ch in w:
        if not out or out[-1] != ch:
            out.append(ch)
    return "".join(out)


def phonetic_sim(a: str, b: str) -> float:
    sa, sb = phonetic_skeleton(a), phonetic_skeleton(b)
    if not sa or not sb:
        return 0.0
    return difflib.SequenceMatcher(None, sa, sb).ratio()


def nw(s: str) -> list[str]:
    return re.sub(r"[^\w\s]", " ", s.lower()).split()


def ed(a, b) -> int:
    m, n = len(a), len(b)
    dp = list(range(n + 1))
    for i in range(1, m + 1):
        p = dp[0]; dp[0] = i
        for j in range(1, n + 1):
            c = dp[j]; dp[j] = min(dp[j]+1, dp[j-1]+1, p + (0 if a[i-1]==b[j-1] else 1)); p = c
    return dp[n]


def wer_cer(ref: str, hyp: str) -> tuple[int, int, int, int]:
    rw, hw = nw(ref), nw(hyp)
    rc = re.sub(r"\s+", " ", ref.lower().strip())
    hc = re.sub(r"\s+", " ", hyp.lower().strip())
    return ed(rw, hw), len(rw), ed(rc, hc), len(rc)


def token_accuracy_by_lang(ref: str, hyp: str, eng_set: set[str]) -> tuple[int, int, int, int]:
    rw, hw = nw(ref), nw(hyp)
    sm = difflib.SequenceMatcher(None, rw, hw)
    eng_ok = eng_tot = tel_ok = tel_tot = 0
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        for idx in range(i1, i2):
            tok = rw[idx]
            is_eng = tok in eng_set
            if is_eng:
                eng_tot += 1
                if tag == "equal":
                    eng_ok += 1
            else:
                tel_tot += 1
                if tag == "equal":
                    tel_ok += 1
    return eng_ok, eng_tot, tel_ok, tel_tot


def fuse_strategy_a(indic_final: str, indic_roman: str, whisper_text: str, restored_set: set[str]) -> tuple[str, list[dict]]:
    """IndicConformer primary + Whisper English recovery via phonetic alignment."""
    iw = indic_final.split()
    rw = indic_roman.split()
    ww = re.sub(r"[^\w\s']", " ", whisper_text).split()
    # Align using lowercase skeletons
    sk_i = [phonetic_skeleton(t) for t in iw]
    sk_w = [phonetic_skeleton(t) for t in ww]
    sm = difflib.SequenceMatcher(None, sk_i, sk_w)
    out = list(iw)
    replacements = []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "replace" and (i2 - i1) == 1 and (j2 - j1) == 1:
            itok = iw[i1]
            wtok = ww[j1]
            if itok.lower() in restored_set:
                continue
            sim = phonetic_sim(itok, wtok)
            if sim >= 0.58 and wtok.isalpha() and len(wtok) >= 3:
                out[i1] = wtok
                replacements.append({"from": itok, "to": wtok, "sim": round(sim, 2)})
    return " ".join(out), replacements


def fuse_strategy_b(indic_final: str, whisper_text: str) -> str:
    """Whisper primary + IndicConformer Telugu recovery."""
    iw = indic_final.split()
    ww = re.sub(r"[^\w\s']", " ", whisper_text).split()
    sk_i = [phonetic_skeleton(t) for t in iw]
    sk_w = [phonetic_skeleton(t) for t in ww]
    sm = difflib.SequenceMatcher(None, sk_w, sk_i)
    out = []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            out.extend(ww[i1:i2])
        elif tag == "replace":
            # Prefer IndicConformer when phonetic similarity is low (Telugu words Whisper garbled)
            if (i2 - i1) == 1 and (j2 - j1) == 1 and phonetic_sim(ww[i1], iw[j1]) >= 0.70:
                out.append(ww[i1])
            else:
                out.extend(iw[j1:j2])
        elif tag == "insert":
            out.extend(iw[j1:j2])
        # delete: omit extra Whisper hallucinations not in IndicConformer
    return " ".join(out)


def fuse_strategy_c(indic_final: str, whisper_text: str, restored_set: set[str]) -> str:
    """Order-preserving DP token fusion with canonical-vocab & phonetic-evidence gating."""
    iw = indic_final.split()
    ww = re.sub(r"[^\w\s']", " ", whisper_text).split()
    sk_i = [phonetic_skeleton(t) for t in iw]
    sk_w = [phonetic_skeleton(t) for t in ww]
    sm = difflib.SequenceMatcher(None, sk_i, sk_w)
    out = []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            for k in range(i2 - i1):
                itok, wtok = iw[i1 + k], ww[j1 + k]
                out.append(itok if itok.lower() in restored_set else wtok)
        elif tag == "replace":
            if (i2 - i1) == 1 and (j2 - j1) == 1:
                itok, wtok = iw[i1], ww[j1]
                if itok.lower() not in restored_set and phonetic_sim(itok, wtok) >= 0.58 and wtok.isalpha():
                    out.append(wtok)
                else:
                    out.append(itok)
            else:
                out.extend(iw[i1:i2])
        elif tag == "delete":
            out.extend(iw[i1:i2])
    return " ".join(out)


# Step 2: Manifest (24 missing Phase 5.8D slots + 6 available verified WAVs)
with open(P58D_DATASET, encoding="utf-8") as f:
    p58d = json.load(f)

manifest = {
    "phase58d_expected": 24,
    "phase58d_present": 0,
    "phase58d_missing": 24,
    "phase58d_slots": [],
    "available_verified_recordings": [],
}
for s in p58d["sentences"]:
    for spd in ("normal", "fast"):
        wp = s.get(f"{spd}_wav")
        manifest["phase58d_slots"].append({
            "id": s["id"], "speed": spd, "wav_path": wp,
            "exists": bool(wp and os.path.isfile(wp)),
            "reference_status": "prompt_only_unrecorded",
        })

for rec in AVAILABLE_RECORDINGS:
    exists = os.path.isfile(rec["wav"])
    manifest["available_verified_recordings"].append({
        "id": rec["id"], "category": rec["category"], "speed": rec["speed"],
        "wav_path": rec["wav"], "exists": exists,
        "duration_s": wav_duration_s(rec["wav"]) if exists else None,
        "sha256": sha256_file(rec["wav"]) if exists else None,
        "reference_status": "verified_from_audio",
    })

with open(os.path.join(OUT_DIR, "phase58e_recording_manifest.json"), "w", encoding="utf-8") as f:
    json.dump(manifest, f, indent=2)

# Step 3 & 4: Run Experiments A, B, C on the 6 available verified WAVs
model_comp = []
fusion_res = []
agg = {k: [0, 0, 0, 0, 0, 0, 0, 0] for k in ("indic", "whisper", "fusion_a", "fusion_b", "fusion_c")}

for rec in AVAILABLE_RECORDINGS:
    wpath = rec["wav"]
    indic_rep, indic_ms, indic_mb = run_indic(wpath)
    whisp_txt, whisp_ms, whisp_mb = run_whisper(wpath)

    restored_set = set()
    for seg in indic_rep["segments"]:
        for ch in seg["vocabulary_changes"]:
            for tok in ch["normalized_token"].lower().split():
                restored_set.add(tok)

    fa_txt, fa_reps = fuse_strategy_a(indic_rep["final_tenglish"], indic_rep["roman_transliteration"], whisp_txt, restored_set)
    fb_txt = fuse_strategy_b(indic_rep["final_tenglish"], whisp_txt)
    fc_txt = fuse_strategy_c(indic_rep["final_tenglish"], whisp_txt, restored_set)

    sys_outputs = {
        "indic": indic_rep["final_tenglish"],
        "whisper": whisp_txt,
        "fusion_a": fa_txt,
        "fusion_b": fb_txt,
        "fusion_c": fc_txt,
    }
    sys_scores = {}
    for k, hyp in sys_outputs.items():
        we, rw, ce, rc = wer_cer(rec["ref"], hyp)
        eo, et, to, tt = token_accuracy_by_lang(rec["ref"], hyp, rec["english_tokens"])
        for idx, val in enumerate([we, rw, ce, rc, eo, et, to, tt]):
            agg[k][idx] += val
        sys_scores[k] = {
            "wer": round(we / rw * 100, 1),
            "cer": round(ce / rc * 100, 1),
            "eng_acc": round(eo / max(1, et) * 100, 1),
            "tel_acc": round(to / max(1, tt) * 100, 1),
            "output": hyp,
        }

    model_comp.append({
        "id": rec["id"], "category": rec["category"], "wav": os.path.basename(wpath),
        "duration_s": wav_duration_s(wpath),
        "indic_ms": indic_ms, "indic_peak_mb": indic_mb, "indic_segs": indic_rep["segment_count"],
        "indic_raw_te": indic_rep["raw_telugu"], "indic_roman": indic_rep["roman_transliteration"],
        "whisper_ms": whisp_ms, "whisper_peak_mb": whisp_mb, "whisper_raw": whisp_txt,
        "seq_total_ms": indic_ms + whisp_ms,
        "scores": sys_scores,
    })
    fusion_res.append({
        "id": rec["id"], "fusion_a_replacements": fa_reps,
        "scores": {k: sys_scores[k] for k in ("fusion_a", "fusion_b", "fusion_c")},
    })
    print(
        f"{rec['id']} ({wav_duration_s(wpath)}s) | "
        f"Indic={sys_scores['indic']['wer']}% (T={sys_scores['indic']['tel_acc']}%, E={sys_scores['indic']['eng_acc']}%) | "
        f"Whisper={sys_scores['whisper']['wer']}% (T={sys_scores['whisper']['tel_acc']}%, E={sys_scores['whisper']['eng_acc']}%) | "
        f"FusA={sys_scores['fusion_a']['wer']}% FusB={sys_scores['fusion_b']['wer']}% FusC={sys_scores['fusion_c']['wer']}%"
    )

# Step 6: Sequential vs Parallel test on AV02 (39.65s)
av02 = AVAILABLE_RECORDINGS[1]["wav"]
t_seq0 = time.perf_counter()
_, ims, imb = run_indic(av02)
_, wms, wmb = run_whisper(av02)
seq_ms = int((time.perf_counter() - t_seq0) * 1000)

# Parallel under one Job Object
job = kernel32.CreateJobObjectW(None, None)
tp0 = time.perf_counter()
p_ind = subprocess.Popen([VAD_EXE, "silero", av02], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8")
p_whi = subprocess.Popen([WHISPER_CLI, "-m", WHISPER_MODEL, "-f", av02, "-l", "en", "-nt", "--no-prints", "--prompt", TENGLISH_PROMPT], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8")
kernel32.AssignProcessToJobObject(job, int(p_ind._handle))
kernel32.AssignProcessToJobObject(job, int(p_whi._handle))
p_ind.communicate(); p_whi.communicate()
par_ms = int((time.perf_counter() - tp0) * 1000)
info = JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
ret = wintypes.DWORD(0)
kernel32.QueryInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info), ctypes.byref(ret))
kernel32.CloseHandle(job)
par_mb = round(info.pjm / (1024 * 1024), 1)

agg_summary = {
    k: {
        "wer": round(v[0] / v[1] * 100, 1),
        "cer": round(v[2] / v[3] * 100, 1),
        "eng_acc": round(v[4] / max(1, v[5]) * 100, 1),
        "tel_acc": round(v[6] / max(1, v[7]) * 100, 1),
        "word_edits": v[0], "ref_words": v[1],
    }
    for k, v in agg.items()
}
perf_summary = {
    "test_wav": os.path.basename(av02),
    "sequential_ms": seq_ms, "sequential_peak_mb": max(imb, wmb),
    "parallel_ms": par_ms, "parallel_peak_mb": par_mb,
}
print("AGGREGATE:", agg_summary)
print("SEQ vs PAR:", perf_summary)

with open(os.path.join(OUT_DIR, "phase58e_model_comparison.json"), "w", encoding="utf-8") as f:
    json.dump({"aggregate": agg_summary, "seq_vs_parallel": perf_summary, "recordings": model_comp}, f, ensure_ascii=False, indent=2)
with open(os.path.join(OUT_DIR, "phase58e_fusion_results.json"), "w", encoding="utf-8") as f:
    json.dump({"aggregate": agg_summary, "recordings": fusion_res}, f, ensure_ascii=False, indent=2)
