# Dwani Phase 5.14 — Hima-ASR Independent Evaluation (`tools/tenglish-eval/`)

> **Status**: Step 1 (Data Inspection) and Step 2 (Feasibility & Dependency Audit) complete. **Waiting for explicit user approval** before installing any Python packages or downloading `Prahaladha/hima-asr` model weights.

---

## Step 1 — Existing Data Inspection

1. **`tests/experiments/phase513a/manual_examples/`**:
   - `manifest_template.json` contains `10` slots (`ME-01`–`ME-05`, `normal` + `quiet`), all currently **`wav_path: null`**, **`verified_transcript: null`** (unrecorded).
2. **Verified Preserved WAV Recordings (`tests/experiments/phase510/benchmark_dataset.json` + `tests/experiments/phase513a/normalization_results.json`)**:
   - `6` verified recordings exist (`16,000 Hz, 16-bit PCM, Mono`, total `202.18 s`, `262` verified reference words), **all tested under both `DWANI_AUDIO_NORMALIZATION=0` and `DWANI_AUDIO_NORMALIZATION=1`** in Phase 5.13A:
     - `TG-BM-01` (`AV04`): `rec-1796105169879-2.wav` (`27.53 s`), normal volume (`-41.57 dBFS` RMS / `-20.52 dBFS` peak), `0.0 dB` gain under NORM=1.
     - `TG-BM-02` (`AV05`): `rec-1796105117848-1.wav` (`11.60 s`), normal volume (`-40.07 dBFS` RMS / `-19.31 dBFS` peak), `0.0 dB` gain under NORM=1.
     - `TG-BM-03` (`AV06`): `rec-1796106495453-6.wav` (`4.07 s`), normal volume (`-42.79 dBFS` RMS / `-23.69 dBFS` peak), `0.0 dB` gain under NORM=1.
     - `TG-BM-04` (`AV01`): `rec-1796105482050-4.wav` (`76.64 s`), normal volume (`-36.65 dBFS` RMS / `-13.80 dBFS` peak), `0.0 dB` gain under NORM=1.
     - `TG-BM-05` (`AV02`): `rec-1796105265590-3.wav` (`39.65 s`), normal volume (`-40.76 dBFS` RMS / `-17.64 dBFS` peak), `0.0 dB` gain under NORM=1.
     - `TG-BM-06` (`AV03`): `rec-1796062357898-4.wav` (`42.69 s`), **quiet volume** (`-58.74 dBFS` RMS / `-29.03 dBFS` peak), `+24.0 dB` gain under NORM=1 (`89.36%` → `21.28%` WER).
   - *(Note: `10` additional valid `16 kHz / 16-bit / Mono` WAVs and `1` invalid WAV exist on disk from `2026-12-01 22:32–22:49` without mapped slots or manually verified transcripts.)*

---

## Step 2 — Hima-ASR Feasibility (`Prahaladha/hima-asr`)

- **Telugu & Code-Mixing Support**: Supports Telugu (`language="te"`) and code-mixed transcription (`style="mixed"`), built on **Qwen3-ASR** (audio encoder) + **Gemma 3 270M** (text writer).
- **CPU Inference**: Supported via PyTorch (`dtype=torch.float32`) or ONNX Runtime (`fp32` ~1.8 GB / `int8` ~487 MB / `q4` ~360 MB).
- **Download Size**: ~**920 MB – 1.21 GB** for standard PyTorch/Safetensors weights (plus ~**1.5–2.5 GB** for PyTorch CPU + Transformers + audio dependencies).
- **RAM Requirements**: **4–8 GB free system RAM** recommended for standard PyTorch CPU inference (`fp32`).
- **License & Commercial Implications**: Dual license **`apache-2.0-and-gemma`**:
  - Custom code, bridge, vote layer, and author weight adjustments: **Apache 2.0**.
  - Text-writer component (Gemma 3 270M): **Gemma Terms of Use** + **Gemma Prohibited Use Policy** (requires acceptance of Gemma terms; redistribution/commercial use must comply with Gemma Terms of Use and notice/prohibited-use clauses).
- **Proposed Dependencies (Isolated venv recommended — none currently installed, and system Python is `3.15.1` which may lack prebuilt `torch`/`torchaudio` Windows wheels)**:
  - `transformers>=5.13`, `torch` (CPU), `torchaudio`, `soundfile`, `safetensors`, `huggingface_hub` (or `onnxruntime` if using ONNX weights).
