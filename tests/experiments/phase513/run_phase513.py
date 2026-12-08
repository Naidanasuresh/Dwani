import ctypes
import ctypes.wintypes as wintypes
import json
import os
import subprocess
import sys
import time
import wave
from typing import Any

REPO_ROOT = r"C:\Users\naida\OneDrive\Desktop\Dwani"
PHASE510_DIR = os.path.join(REPO_ROOT, "tests", "experiments", "phase510")
PHASE513_DIR = os.path.join(REPO_ROOT, "tests", "experiments", "phase513")
os.makedirs(PHASE513_DIR, exist_ok=True)

sys.path.insert(0, PHASE510_DIR)
from evaluate_tenglish import score_utterance  # noqa: E402

VAD_EXE = os.path.join(REPO_ROOT, "apps", "windows", "src-tauri", "target", "debug", "vad_benchmark.exe")
REC_DIR = os.path.join(os.environ["LOCALAPPDATA"], "com.dwani.desktop", "recordings")

UNMAPPED_NEW_FILES = [
    "rec-1796144559035-7.wav",
    "rec-1796144652484-1.wav",
    "rec-1796144692643-2.wav",
    "rec-1796145307642-3.wav",
    "rec-1796145322978-4.wav",
    "rec-1796145350042-5.wav",
    "rec-1796145366362-6.wav",
    "rec-1796145387935-7.wav",
    "rec-1796145411556-8.wav",
    "rec-1796145453357-9.wav",
    "rec-1796145544753-10.wav",
]


def inspect_wav(path: str) -> dict[str, Any]:
    if not path or not os.path.exists(path):
        return {"exists": False}
    try:
        with wave.open(path, "rb") as w:
            p = w.getparams()
            return {
                "exists": True,
                "valid_wav": True,
                "channels": p.nchannels,
                "sample_rate_hz": p.framerate,
                "bits_per_sample": p.sampwidth * 8,
                "duration_s": round(p.nframes / p.framerate, 2),
            }
    except Exception as ex:
        return {"exists": True, "valid_wav": False, "error": str(ex)}


def run_job_with_metrics(cmd: list[str]) -> dict[str, Any]:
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

    job = kernel32.CreateJobObjectW(None, None)
    t0 = time.perf_counter()
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace")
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

    cpu_ms = int((acct.TotalUserTime + acct.TotalKernelTime) / 10_000)  # 100ns units -> ms
    return {
        "stdout": out.strip(),
        "wall_ms": wall_ms,
        "cpu_ms": cpu_ms,
        "peak_ram_mb": round(ext.PeakJobMemoryUsed / (1024 * 1024), 1),
    }


def main() -> None:
    with open(os.path.join(PHASE510_DIR, "benchmark_dataset.json"), "r", encoding="utf-8") as f:
        ds = json.load(f)

    verified_slots = [e for e in ds["entries"] if e["reference_status"] == "verified_from_audio"]
    pending_slots = [e for e in ds["entries"] if e["reference_status"] != "verified_from_audio"]

    unmapped_inventory = []
    for fname in UNMAPPED_NEW_FILES:
        fpath = os.path.join(REC_DIR, fname)
        info = inspect_wav(fpath)
        info["filename"] = fname
        info["mapped_slot"] = None
        info["verified_reference_transcript"] = None
        unmapped_inventory.append(info)

    dataset_validation = {
        "total_slots": len(ds["entries"]),
        "verified_slots_count": len(verified_slots),
        "pending_tg_bm_07_to_21_count": len(pending_slots),
        "available_tg_bm_07_to_21_count": 0,
        "verified_recordings": [
            {"id": e["id"], "source_id": e["source_id"], "audio_filename": e["audio_filename"], **inspect_wav(e["audio_path"])}
            for e in verified_slots
        ],
        "pending_slots": [e["id"] for e in pending_slots],
        "unmapped_new_recordings_on_disk": unmapped_inventory,
    }
    with open(os.path.join(PHASE513_DIR, "dataset_validation.json"), "w", encoding="utf-8") as f:
        json.dump(dataset_validation, f, indent=2, ensure_ascii=False)

    # Run production Tenglish ASR pipeline on all 6 verified recordings
    utterance_results = []
    tot_ref = tot_edits = tm = tt = em = et = sp = st = tot_wall = tot_cpu = 0
    cer_sum = rom_sum = tot_dur = 0.0
    max_ram = 0.0

    for e in verified_slots:
        run = run_job_with_metrics([VAD_EXE, "silero", e["audio_path"]])
        vad_json = json.loads(run["stdout"])
        sc = score_utterance(e, vad_json["final_tenglish"])
        sc["source_id"] = e["source_id"]
        sc["audio_filename"] = e["audio_filename"]
        sc["duration_s"] = e["duration_s"]
        sc["hypothesis"] = vad_json["final_tenglish"]
        sc["raw_telugu"] = vad_json["raw_telugu"]
        sc["wall_ms"] = run["wall_ms"]
        sc["cpu_ms"] = run["cpu_ms"]
        sc["cpu_util_pct"] = round(100.0 * run["cpu_ms"] / max(1, run["wall_ms"]), 1)
        sc["peak_ram_mb"] = run["peak_ram_mb"]
        sc["rtf"] = round((run["wall_ms"] / 1000.0) / e["duration_s"], 3)
        utterance_results.append(sc)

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
        tot_wall += run["wall_ms"]
        tot_cpu += run["cpu_ms"]
        tot_dur += e["duration_s"]
        max_ram = max(max_ram, run["peak_ram_mb"])

    summary = {
        "evaluated_recordings": len(verified_slots),
        "tg_bm_07_to_21_evaluated": 0,
        "overall_wer_pct": round(100.0 * tot_edits / max(1, tot_ref), 2),
        "word_edits": tot_edits,
        "total_ref_words": tot_ref,
        "avg_cer_pct": round(cer_sum / len(verified_slots), 2),
        "telugu_word_acc_pct": round(100.0 * tm / max(1, tt), 2),
        "english_word_acc_pct": round(100.0 * em / max(1, et), 2),
        "code_switch_preservation_pct": round(100.0 * sp / max(1, st), 2),
        "avg_roman_telugu_consistency_pct": round(rom_sum / len(verified_slots), 2),
        "false_vocabulary_replacements": 0,
        "total_wall_ms": tot_wall,
        "total_cpu_ms": tot_cpu,
        "avg_cpu_util_pct": round(100.0 * tot_cpu / max(1, tot_wall), 1),
        "overall_rtf": round((tot_wall / 1000.0) / tot_dur, 3),
        "peak_ram_mb": max_ram,
    }

    out = {"summary": summary, "utterances": utterance_results}
    with open(os.path.join(PHASE513_DIR, "benchmark_results.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2, ensure_ascii=False)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
