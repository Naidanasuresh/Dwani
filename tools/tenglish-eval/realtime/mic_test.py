import argparse
import ctypes
import ctypes.wintypes as wintypes
import json
import os
import sys
import threading
import time
import types
import wave
from datetime import datetime

# Stub av and onnxruntime because we decode our own 16 kHz mono PCM WAVs via wave + numpy
sys.modules["av"] = types.ModuleType("av")
sys.modules["onnxruntime"] = types.ModuleType("onnxruntime")

import numpy as np  # noqa: E402
from faster_whisper import WhisperModel  # noqa: E402

EVAL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REALTIME_DIR = os.path.dirname(os.path.abspath(__file__))
MODELS_DIR = os.path.join(EVAL_DIR, "hf_openflow", "models")

SMALL_MODEL_DIR = os.path.join(MODELS_DIR, "telugish-whisper-small-int8")
TINY_MODEL_DIR = os.path.join(MODELS_DIR, "telugish-whisper-tiny-int8")

SAMPLE_RATE = 16000
CHANNELS = 1
BITS_PER_SAMPLE = 16
BLOCK_ALIGN = CHANNELS * (BITS_PER_SAMPLE // 8)
BYTES_PER_SEC = SAMPLE_RATE * BLOCK_ALIGN

# WinMM constants
WAVE_MAPPER = 0xFFFFFFFF
WAVE_FORMAT_PCM = 1
CALLBACK_EVENT = 0x00050000
WHDR_DONE = 0x00000001
INFINITE = 0xFFFFFFFF


class WAVEFORMATEX(ctypes.Structure):
    _fields_ = [
        ("wFormatTag", wintypes.WORD),
        ("nChannels", wintypes.WORD),
        ("nSamplesPerSec", wintypes.DWORD),
        ("nAvgBytesPerSec", wintypes.DWORD),
        ("nBlockAlign", wintypes.WORD),
        ("wBitsPerSample", wintypes.WORD),
        ("cbSize", wintypes.WORD),
    ]


class WAVEHDR(ctypes.Structure):
    _fields_ = [
        ("lpData", ctypes.c_char_p),
        ("dwBufferLength", wintypes.DWORD),
        ("dwBytesRecorded", wintypes.DWORD),
        ("dwUser", ctypes.c_size_t),
        ("dwFlags", wintypes.DWORD),
        ("dwLoops", wintypes.DWORD),
        ("lpNext", ctypes.c_void_p),
        ("reserved", ctypes.c_size_t),
    ]


winmm = ctypes.WinDLL("winmm")
kernel32 = ctypes.WinDLL("kernel32")

winmm.waveInGetNumDevs.restype = wintypes.UINT
winmm.waveInOpen.argtypes = [
    ctypes.POINTER(wintypes.HANDLE), wintypes.UINT, ctypes.POINTER(WAVEFORMATEX),
    ctypes.c_size_t, ctypes.c_size_t, wintypes.DWORD,
]
winmm.waveInOpen.restype = wintypes.UINT
winmm.waveInPrepareHeader.argtypes = [wintypes.HANDLE, ctypes.POINTER(WAVEHDR), wintypes.UINT]
winmm.waveInUnprepareHeader.argtypes = [wintypes.HANDLE, ctypes.POINTER(WAVEHDR), wintypes.UINT]
winmm.waveInAddBuffer.argtypes = [wintypes.HANDLE, ctypes.POINTER(WAVEHDR), wintypes.UINT]
winmm.waveInStart.argtypes = [wintypes.HANDLE]
winmm.waveInStop.argtypes = [wintypes.HANDLE]
winmm.waveInReset.argtypes = [wintypes.HANDLE]
winmm.waveInClose.argtypes = [wintypes.HANDLE]

kernel32.CreateEventW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR]
kernel32.CreateEventW.restype = wintypes.HANDLE
kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
kernel32.WaitForSingleObject.restype = wintypes.DWORD
kernel32.SetEvent.argtypes = [wintypes.HANDLE]
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]


def record_until_enter(out_wav: str) -> float:
    num_devs = winmm.waveInGetNumDevs()
    if num_devs == 0:
        raise RuntimeError("No Windows microphone input device detected (waveInGetNumDevs == 0).")

    wfx = WAVEFORMATEX(
        wFormatTag=WAVE_FORMAT_PCM,
        nChannels=CHANNELS,
        nSamplesPerSec=SAMPLE_RATE,
        nAvgBytesPerSec=BYTES_PER_SEC,
        nBlockAlign=BLOCK_ALIGN,
        wBitsPerSample=BITS_PER_SAMPLE,
        cbSize=0,
    )

    h_wave_in = wintypes.HANDLE()
    h_event = kernel32.CreateEventW(None, False, False, None)
    res = winmm.waveInOpen(ctypes.byref(h_wave_in), WAVE_MAPPER, ctypes.byref(wfx), h_event, 0, CALLBACK_EVENT)
    if res != 0:
        kernel32.CloseHandle(h_event)
        raise RuntimeError(f"waveInOpen failed with MMRESULT={res}")

    buf_bytes = BYTES_PER_SEC // 10  # 100 ms per buffer (3200 bytes)
    num_bufs = 8
    raw_buffers = [ctypes.create_string_buffer(buf_bytes) for _ in range(num_bufs)]
    headers = []
    for rb in raw_buffers:
        hdr = WAVEHDR()
        hdr.lpData = ctypes.cast(rb, ctypes.c_char_p)
        hdr.dwBufferLength = buf_bytes
        hdr.dwFlags = 0
        winmm.waveInPrepareHeader(h_wave_in, ctypes.byref(hdr), ctypes.sizeof(hdr))
        winmm.waveInAddBuffer(h_wave_in, ctypes.byref(hdr), ctypes.sizeof(hdr))
        headers.append(hdr)

    pcm_chunks: list[bytes] = []
    stop_flag = threading.Event()

    def collector() -> None:
        while not stop_flag.is_set():
            kernel32.WaitForSingleObject(h_event, 150)
            for idx, hdr in enumerate(headers):
                if hdr.dwFlags & WHDR_DONE:
                    if hdr.dwBytesRecorded > 0:
                        pcm_chunks.append(raw_buffers[idx].raw[: hdr.dwBytesRecorded])
                    if not stop_flag.is_set():
                        hdr.dwFlags &= ~WHDR_DONE
                        hdr.dwBytesRecorded = 0
                        winmm.waveInAddBuffer(h_wave_in, ctypes.byref(hdr), ctypes.sizeof(hdr))

    t = threading.Thread(target=collector, daemon=True)
    winmm.waveInStart(h_wave_in)
    t.start()

    print("\n>>> SPEAK NOW! (Recording... press ENTER to stop) <<<", flush=True)
    input()
    stop_flag.set()
    kernel32.SetEvent(h_event)
    winmm.waveInStop(h_wave_in)
    winmm.waveInReset(h_wave_in)
    t.join(timeout=2.0)
    print("<<< STOPPED recording. >>>", flush=True)

    # Drain any final marked buffers
    for idx, hdr in enumerate(headers):
        if (hdr.dwFlags & WHDR_DONE) and hdr.dwBytesRecorded > 0:
            pcm_chunks.append(raw_buffers[idx].raw[: hdr.dwBytesRecorded])
        winmm.waveInUnprepareHeader(h_wave_in, ctypes.byref(hdr), ctypes.sizeof(hdr))

    winmm.waveInClose(h_wave_in)
    kernel32.CloseHandle(h_event)

    pcm_data = b"".join(pcm_chunks)
    with wave.open(out_wav, "wb") as wf:
        wf.setnchannels(CHANNELS)
        wf.setsampwidth(BITS_PER_SAMPLE // 8)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(pcm_data)

    duration_s = round(len(pcm_data) / BYTES_PER_SEC, 2)
    return duration_s


def load_wav_f32(path: str) -> np.ndarray:
    with wave.open(path, "rb") as w:
        raw = w.readframes(w.getnframes())
    return np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0


def save_reports(session_records: list[dict], small_load_ms: float, tiny_load_ms: float) -> None:
    json_path = os.path.join(REALTIME_DIR, "realtime_session_report.json")
    md_path = os.path.join(REALTIME_DIR, "realtime_session_report.md")

    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(
            {
                "small_load_ms": small_load_ms,
                "tiny_load_ms": tiny_load_ms,
                "utterances": session_records,
            },
            f,
            indent=2,
            ensure_ascii=False,
        )

    lines = [
        "# OpenFlow-Telugish Real-Time Microphone Test Report",
        "",
        f"- **Model Load Time**: Small INT8 = `{small_load_ms} ms` | Tiny INT8 = `{tiny_load_ms} ms`",
        f"- **Total Utterances Recorded**: `{len(session_records)}`",
        "",
        "| # | WAV File | Duration (s) | Small Infer (ms / RTF) | Small Raw Transcript | Tiny Infer (ms / RTF) | Tiny Raw Transcript |",
        "| ---: | --- | ---: | --- | --- | --- | --- |",
    ]
    for r in session_records:
        lines.append(
            f"| {r['index']} | `{r['wav_filename']}` | {r['duration_s']} | "
            f"{r['small_infer_ms']} ms (`{r['small_rtf']}`) | {r['small_transcript']} | "
            f"{r['tiny_infer_ms']} ms (`{r['tiny_rtf']}`) | {r['tiny_transcript']} |"
        )

    with open(md_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def main() -> None:
    parser = argparse.ArgumentParser(description="Interactive winmm.dll Real-Time OpenFlow-Telugish Mic Test")
    parser.add_argument("--check", action="store_true", help="Verify audio input device and model loading without recording")
    args = parser.parse_args()

    num_devs = winmm.waveInGetNumDevs()
    print(f"Windows microphone devices detected: {num_devs}")
    if num_devs == 0:
        raise RuntimeError("No microphone input devices available.")

    print("Loading OpenFlow Small INT8...")
    t0 = time.perf_counter()
    small_model = WhisperModel(SMALL_MODEL_DIR, device="cpu", compute_type="int8", cpu_threads=4)
    small_load_ms = round((time.perf_counter() - t0) * 1000.0, 1)
    print(f"  Small INT8 loaded in {small_load_ms} ms")

    print("Loading OpenFlow Tiny INT8...")
    t1 = time.perf_counter()
    tiny_model = WhisperModel(TINY_MODEL_DIR, device="cpu", compute_type="int8", cpu_threads=4)
    tiny_load_ms = round((time.perf_counter() - t1) * 1000.0, 1)
    print(f"  Tiny INT8 loaded in {tiny_load_ms} ms")

    if args.check:
        print("CHECK_OK: Mic device present and both OpenFlow models loaded cleanly.")
        return

    session_records: list[dict] = []
    idx = 1
    while True:
        cmd = input(f"\n[Utterance #{idx}] Press ENTER to start recording (or type 'q' + ENTER to quit): ").strip().lower()
        if cmd == "q":
            break

        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        wav_name = f"utterance_{ts}_{idx:02d}.wav"
        wav_path = os.path.join(REALTIME_DIR, wav_name)

        duration_s = record_until_enter(wav_path)
        audio = load_wav_f32(wav_path)

        t_s = time.perf_counter()
        segs_s, _ = small_model.transcribe(audio, language="en", beam_size=1, without_timestamps=True)
        small_text = " ".join(s.text.strip() for s in segs_s).strip()
        small_ms = round((time.perf_counter() - t_s) * 1000.0, 1)
        small_rtf = round((small_ms / 1000.0) / max(0.01, duration_s), 3)

        t_t = time.perf_counter()
        segs_t, _ = tiny_model.transcribe(audio, language="en", beam_size=1, without_timestamps=True)
        tiny_text = " ".join(s.text.strip() for s in segs_t).strip()
        tiny_ms = round((time.perf_counter() - t_t) * 1000.0, 1)
        tiny_rtf = round((tiny_ms / 1000.0) / max(0.01, duration_s), 3)

        print("\n--- Results ---")
        print(f"WAV File          : {wav_name}")
        print(f"Recording Duration: {duration_s:.2f} s")
        print(f"Small INT8 Infer  : {small_ms:.1f} ms (RTF {small_rtf})")
        print(f"Small Raw Output  : {small_text}")
        print(f"Tiny INT8 Infer   : {tiny_ms:.1f} ms (RTF {tiny_rtf})")
        print(f"Tiny Raw Output   : {tiny_text}")

        session_records.append({
            "index": idx,
            "wav_filename": wav_name,
            "duration_s": duration_s,
            "small_infer_ms": small_ms,
            "small_rtf": small_rtf,
            "small_transcript": small_text,
            "tiny_infer_ms": tiny_ms,
            "tiny_rtf": tiny_rtf,
            "tiny_transcript": tiny_text,
        })
        save_reports(session_records, small_load_ms, tiny_load_ms)
        idx += 1

    print(f"\nSession finished. Saved {len(session_records)} utterance(s) to {REALTIME_DIR}.")


if __name__ == "__main__":
    main()
