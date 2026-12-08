# Phase 5.8E — Dual-ASR Tenglish Feasibility Experiment Design

## 1. Existing Architecture & Exact Invocations
- **IndicConformer Tenglish (Experiment A)**:
  - Production route: `AsrRouter` -> `IndicConformerTenglishProvider` (`apps/windows/src-tauri/src/asr/tenglish.rs`) + Silero VAD (`audio_vad.rs`, `> 15s`) + `tenglish_vocab.rs` (Phase 5.6B + 5.8C).
  - Isolated invocation: `vad_benchmark.exe silero <wav_path>` (runs `SileroVadDetector` -> `sherpa-onnx-offline.exe --nemo-ctc-model=indicconformer-te.int8.onnx --tokens=indicconformer-tokens.txt --num-threads=4 --decoding-method=greedy_search <seg_wav>` -> `TranscriptAssembler` -> `transliterate_telugu_to_roman` -> `restore_english_vocabulary`).
- **Whisper Small Q5_1 (Experiment B)**:
  - Production route: `WhisperProvider::run_cli` (`apps/windows/src-tauri/src/asr/whisper.rs`) with `LanguageConfig` for `"tenglish"` when `DWANI_TENGLISH_INDIC_ENABLED=0`.
  - Exact CLI invocation: `whisper-cli.exe -m ggml-small-q5_1.bin -f <wav_path> -l en -nt --no-prints --prompt "Nenu Dwani application build chestunnanu. Telugu and English support kavali. Eroju meeting undi, repu demo cheddam."`
- **Timestamps / Alignment Limitation**:
  - Production Whisper runs with `-nt` (`--no-timestamps`) and `sherpa-onnx-offline.exe` returns `{"text": "..."}` without word-level timestamps.
  - Therefore, token alignment uses Silero VAD segment boundaries (when `> 15s`) plus order-preserving sequence alignment and phonetic consonant-skeleton similarity between IndicConformer Roman tokens and Whisper English tokens.

## 2. Dataset Status
- `phase58d_unseen_dataset.json` defines 12 sentences (`S01`–`S12`, 24 recordings). None of those 24 WAVs have been recorded on disk yet (`missing_count = 24`).
- The experiment runs on the **6 available verified Tenglish WAV recordings** on disk (plus `eval_phase58e` manifest reporting all 24 missing Phase 5.8D slots without fabricating any data).

## 3. Fusion Strategies Tested (Experiment C)
- **Strategy A (IndicConformer-primary + Whisper English recovery)**: Keeps IndicConformer Telugu & `tenglish_vocab` restorations; replaces unmapped IndicConformer Roman tokens with aligned Whisper English words only when phonetic consonant-skeleton similarity `>= 0.55`.
- **Strategy B (Whisper-primary + IndicConformer Telugu fallback)**: Keeps Whisper English words; substitutes IndicConformer tokens where Whisper tokens diverge from IndicConformer Telugu phonetics.
- **Strategy C (Agreement + Phonetic-Evidence Token Fusion)**: Uses DP token alignment; prefers agreed tokens, `tenglish_vocab` canonical terms, or phonetically-supported Whisper English spellings (`>= 0.55`), otherwise preserves IndicConformer Telugu Roman tokens.

## 4. Exact Reproduction Command
```powershell
python tests/experiments/phase58e/run_phase58e.py
```
