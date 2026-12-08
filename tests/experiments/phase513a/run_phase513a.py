import csv
import ctypes
import ctypes.wintypes as wintypes
import hashlib
import json
import math
import os
import re
import struct
import subprocess
import sys
import time
import wave
from typing import Any

REPO_ROOT = r"C:\Users\naida\OneDrive\Desktop\Dwani"
PHASE510_DIR = os.path.join(REPO_ROOT, "tests", "experiments", "phase510")
PHASE513A_DIR = os.path.join(REPO_ROOT, "tests", "experiments", "phase513a")
os.makedirs(PHASE513A_DIR, exist_ok=True)

sys.path.insert(0, PHASE510_DIR)
from evaluate_tenglish import score_utterance  # noqa: E402

VAD_EXE = os.path.join(REPO_ROOT, "apps", "windows", "src-tauri", "target", "debug", "vad_benchmark.exe")


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def wav_rms_peak_db(path: str) -> dict[str, float]:
    with wave.open(path, "rb") as w:
        raw = w.readframes(w.getnframes())
    samples = struct.unpack(f"<{len(raw)//2}h", raw)
    if not samples:
        return {"rms_dbfs": -99.0, "peak_dbfs": -99.0}
    sq_sum = sum((s / 32768.0) ** 2 for s in samples)
    rms = max(1e-9, math.sqrt(sq_sum / len(samples)))
    peak = max(1e-9, max(abs(s) for s in samples) / 32768.0)
    return {
        "rms_dbfs": round(20.0 * math.log10(rms), 2),
        "peak_dbfs": round(20.0 * math.log10(peak), 2),
    }


def parse_audio_norm_logs(stderr_text: str) -> list[dict[str, Any]]:
    logs = []
    pat = re.compile(
        r"\[AUDIO-NORM\] segment=(\d+) activated=(true|false) gain_db=([-\d.]+) "
        r"input_rms=([-\d.]+) output_rms=([-\d.]+) input_peak=([-\d.]+) output_peak=([-\d.]+) reason=(.+)"
    )
    for line in stderr_text.splitlines():
        m = pat.search(line.strip())
        if m:
            logs.append({
                "segment": int(m.group(1)),
                "activated": m.group(2) == "true",
                "gain_db": float(m.group(3)),
                "input_rms_db": float(m.group(4)),
                "output_rms_db": float(m.group(5)),
                "input_peak_db": float(m.group(6)),
                "output_peak_db": float(m.group(7)),
                "reason": m.group(8).strip(),
            })
    return logs


def run_job(cmd: list[str], env_override: dict[str, str]) -> dict[str, Any]:
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    class IO_COUNTERS(ctypes.Structure):
        _fields_ = [("ReadOperationCount", ctypes.c_uint64), ("WriteOperationCount", ctypes.c_uint64), ("OtherOperationCount", ctypes.c_uint64), ("ReadTransferCount", ctypes.c_uint64), ("WriteTransferCount", ctypes.c_uint64), ("OtherTransferCount", ctypes.c_uint64)]

    class JOBOBJECT_BASIC_LIMIT_INFORMATION(ctypes.Structure):
        _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64), ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t), ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD), ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD), ("SchedulingClass", wintypes.DWORD)]

    class JOBOBJECT_EXTENDED_LIMIT_INFORMATION(ctypes.Structure):
        _fields_ = [("BasicLimitInformation", JOBOBJECT_BASIC_LIMIT_INFORMATION), ("IoInfo", IO_COUNTERS), ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t), ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t)]

    class JOBOBJECT_BASIC_ACCOUNTING_INFORMATION(ctypes.Structure):
        _fields_ = [("TotalUserTime", ctypes.c_int64), ("TotalKernelTime", ctypes.c_int64), ("ThisPeriodTotalUserTime", ctypes.c_int64), ("ThisPeriodTotalKernelTime", ctypes.c_int64), ("TotalPageFaultCount", wintypes.DWORD), ("TotalProcesses", wintypes.DWORD), ("ActiveProcesses", wintypes.DWORD), ("TotalTerminatedProcesses", wintypes.DWORD)]

    kernel32.CreateJobObjectW.restype = wintypes.HANDLE
    kernel32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    kernel32.QueryInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]

    env = os.environ.copy()
    env.update(env_override)

    job = kernel32.CreateJobObjectW(None, None)
    t0 = time.perf_counter()
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace", env=env)
    kernel32.AssignProcessToJobObject(job, int(proc._handle))
    out, err = proc.communicate()
    wall_ms = int((time.perf_counter() - t0) * 1000)

    ext = JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
    acct = JOBOBJECT_BASIC_ACCOUNTING_INFORMATION()
    ret = wintypes.DWORD(0)
    kernel32.QueryInformationJobObject(job, 9, ctypes.byref(ext), ctypes.sizeof(ext), ctypes.byref(ret))
    kernel32.QueryInformationJobObject(job, 1, ctypes.byref(acct), ctypes.sizeof(acct), ctypes.byref(ret))
    kernel32.CloseHandle(job)

    if proc.returncode != 0:
        raise RuntimeError(f"Command failed: {err}")

    return {
        "stdout": out.strip(),
        "stderr": err.strip(),
        "wall_ms": wall_ms,
        "cpu_ms": int((acct.TotalUserTime + acct.TotalKernelTime) / 10_000),
        "peak_ram_mb": round(ext.PeakJobMemoryUsed / (1024 * 1024), 1),
    }


def run_mode(entries: list[dict[str, Any]], norm_flag: str, audio_meta: dict[str, Any]) -> dict[str, Any]:
    rows = []
    tot_ref = tot_edits = tm = tt = em = et = sp = st = tot_wall = tot_cpu = 0
    cer_sum = tot_dur = 0.0
    max_ram = 0.0

    for e in entries:
        uid = e["id"]
        run = run_job([VAD_EXE, "silero", e["audio_path"]], {"DWANI_AUDIO_NORMALIZATION": norm_flag})
        vad_json = json.loads(run["stdout"])
        norm_logs = parse_audio_norm_logs(run["stderr"])
        sc = score_utterance(e, vad_json["final_tenglish"])

        if norm_logs:
            max_gain = max(l["gain_db"] for l in norm_logs)
            any_act = any(l["activated"] for l in norm_logs)
            in_rms = round(sum(l["input_rms_db"] for l in norm_logs) / len(norm_logs), 1)
            out_rms = round(sum(l["output_rms_db"] for l in norm_logs) / len(norm_logs), 1)
            in_peak = max(l["input_peak_db"] for l in norm_logs)
            out_peak = max(l["output_peak_db"] for l in norm_logs)
        else:
            max_gain = 0.0
            any_act = False
            in_rms = out_rms = audio_meta[uid]["rms_dbfs"]
            in_peak = out_peak = audio_meta[uid]["peak_dbfs"]

        row = {
            "id": uid,
            "source_id": e["source_id"],
            "audio_filename": e["audio_filename"],
            "duration_s": e["duration_s"],
            "norm_flag": norm_flag,
            "file_rms_dbfs": audio_meta[uid]["rms_dbfs"],
            "file_peak_dbfs": audio_meta[uid]["peak_dbfs"],
            "seg_norm_activated": any_act,
            "max_applied_gain_db": max_gain,
            "seg_input_rms_dbfs": in_rms,
            "seg_output_rms_dbfs": out_rms,
            "seg_input_peak_dbfs": in_peak,
            "seg_output_peak_dbfs": out_peak,
            "norm_logs": norm_logs,
            "wer_pct": sc["wer_pct"],
            "cer_pct": sc["cer_pct"],
            "sdi": sc["sdi"],
            "telugu_word_acc_pct": sc["telugu_word_acc_pct"],
            "english_word_acc_pct": sc["english_word_acc_pct"],
            "code_switch_preservation_pct": sc["code_switch_preservation_pct"],
            "wall_ms": run["wall_ms"],
            "cpu_ms": run["cpu_ms"],
            "peak_ram_mb": run["peak_ram_mb"],
            "hypothesis": vad_json["final_tenglish"],
            "counts": sc["counts"],
            "ref_words": sc["ref_words"],
        }
        rows.append(row)

        tot_ref += sc["ref_words"]
        tot_edits += sum(sc["sdi"])
        tm += sc["counts"]["tel_match"]
        tt += sc["counts"]["tel_total"]
        em += sc["counts"]["eng_match"]
        et += sc["counts"]["eng_total"]
        sp += sc["counts"]["switches_preserved"]
        st += sc["counts"]["switches_total"]
        cer_sum += sc["cer_pct"]
        tot_wall += run["wall_ms"]
        tot_cpu += run["cpu_ms"]
        tot_dur += e["duration_s"]
        max_ram = max(max_ram, run["peak_ram_mb"])

    summary = {
        "norm_flag": norm_flag,
        "overall_wer_pct": round(100.0 * tot_edits / max(1, tot_ref), 2),
        "word_edits": tot_edits,
        "total_ref_words": tot_ref,
        "avg_cer_pct": round(cer_sum / len(entries), 2),
        "telugu_word_acc_pct": round(100.0 * tm / max(1, tt), 2),
        "english_word_acc_pct": round(100.0 * em / max(1, et), 2),
        "code_switch_preservation_pct": round(100.0 * sp / max(1, st), 2),
        "total_wall_ms": tot_wall,
        "total_cpu_ms": tot_cpu,
        "overall_rtf": round((tot_wall / 1000.0) / tot_dur, 3),
        "peak_ram_mb": max_ram,
    }
    return {"summary": summary, "utterances": rows}


def main() -> None:
    with open(os.path.join(PHASE510_DIR, "benchmark_dataset.json"), "r", encoding="utf-8") as f:
        ds = json.load(f)
    verified = [e for e in ds["entries"] if e["reference_status"] == "verified_from_audio"]

    audio_meta = {}
    for e in verified:
        uid = e["id"]
        lv = wav_rms_peak_db(e["audio_path"])
        audio_meta[uid] = {
            "sha256_before": sha256_file(e["audio_path"]),
            **lv,
        }

    res_0 = run_mode(verified, "0", audio_meta)
    res_1 = run_mode(verified, "1", audio_meta)

    originals_unchanged = True
    for e in verified:
        uid = e["id"]
        after = sha256_file(e["audio_path"])
        audio_meta[uid]["sha256_after"] = after
        if after != audio_meta[uid]["sha256_before"]:
            originals_unchanged = False

    out = {
        "originals_unchanged": originals_unchanged,
        "audio_metadata": audio_meta,
        "norm_0": res_0,
        "norm_1": res_1,
    }
    json_path = os.path.join(PHASE513A_DIR, "normalization_results.json")
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2, ensure_ascii=False)

    csv_path = os.path.join(PHASE513A_DIR, "per_recording_comparison.csv")
    with open(csv_path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow([
            "id", "source_id", "duration_s", "file_rms_dbfs", "file_peak_dbfs",
            "norm0_wer_pct", "norm1_wer_pct", "norm0_cer_pct", "norm1_cer_pct",
            "norm0_tel_acc", "norm1_tel_acc", "norm0_eng_acc", "norm1_eng_acc",
            "norm1_activated", "norm1_max_gain_db", "norm1_out_rms_dbfs", "norm1_out_peak_dbfs",
            "norm0_wall_ms", "norm1_wall_ms", "norm0_cpu_ms", "norm1_cpu_ms", "norm0_ram_mb", "norm1_ram_mb"
        ])
        for u0, u1 in zip(res_0["utterances"], res_1["utterances"]):
            w.writerow([
                u0["id"], u0["source_id"], u0["duration_s"], u0["file_rms_dbfs"], u0["file_peak_dbfs"],
                u0["wer_pct"], u1["wer_pct"], u0["cer_pct"], u1["cer_pct"],
                u0["telugu_word_acc_pct"], u1["telugu_word_acc_pct"], u0["english_word_acc_pct"], u1["english_word_acc_pct"],
                u1["seg_norm_activated"], u1["max_applied_gain_db"], u1["seg_output_rms_dbfs"], u1["seg_output_peak_dbfs"],
                u0["wall_ms"], u1["wall_ms"], u0["cpu_ms"], u1["cpu_ms"], u0["peak_ram_mb"], u1["peak_ram_mb"]
            ])

    print("ORIGINALS_UNCHANGED:", originals_unchanged)
    print("NORM=0:", json.dumps(res_0["summary"]))
    print("NORM=1:", json.dumps(res_1["summary"]))


if __name__ == "__main__":
    main()
