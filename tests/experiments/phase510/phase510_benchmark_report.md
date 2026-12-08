# Dwani Phase 5.10 — Tenglish Benchmark Preparation Report

## 1. Current ASR Architecture Inspected

Inspected production modules in `apps/windows/src-tauri/src/asr/`:
- `router.rs` (`AsrRouter`) & `language_registry.rs` (`resolve_language_config_with_flag`): Routes `"tenglish"` to `ProviderId::IndicConformerTenglish` when `DWANI_TENGLISH_INDIC_ENABLED=1`, otherwise falls back to `ProviderId::Whisper` (`asr_lang: "en"`, `TENGLISH_PROMPT`).
- `tenglish.rs` (`IndicConformerTenglishProvider`):
  1. Executes `IndicConformerProvider::run_cli` (`sherpa-onnx-offline.exe` with Telugu IndicConformer) to emit `raw_telugu` (Telugu Unicode script).
  2. Converts `raw_telugu` via deterministic rule-based `transliterate_telugu_to_roman` (context-sensitive anusvara + matra deduplication).
  3. Applies `normalize_english_loanwords` via `tenglish_vocab.rs` (`ENGLISH_LOANWORDS` and `PHRASE_LOANWORDS`).

---

## 2. Current Benchmark Coverage

- **Verified Audio + Reference Transcripts (`6` clips, `202.18 s`, `262` reference words)**:
  - Imported from `tests/experiments/phase58e/phase58e_recording_manifest.json` and `run_phase58e.py`:
    - `Telugu-dominant Tenglish`: **3** verified (`TG-BM-01` / `AV04`, `TG-BM-02` / `AV05`, `TG-BM-03` / `AV06`), all normal speed, clean audio.
    - `Technical vocabulary`: **2** verified (`TG-BM-04` / `AV01`, `TG-BM-05` / `AV02`), all normal speed, clean audio.
    - `Natural conversational speech`: **1** verified (`TG-BM-06` / `AV03`), normal speed, `quiet_low_gain` (`-58.7 dBFS` unnormalized).
    - `English-dominant Tenglish`: **0** verified.
    - `Balanced Telugu-English`: **0** verified.
    - `Names and places`: **0** verified.
- **Unverified Recordings on Disk**: `98` `.wav` files exist in `C:\Users\naida\AppData\Local\com.dwani.desktop\recordings\`, of which only `6` have locked, verified reference transcripts in experiment manifests.
- **Unrecorded Prompt-Only Datasets**:
  - Phase 5.8D (`phase58d_unseen_dataset.json`): `12` sentences × `2` speeds = **24 slots, 0 recorded**.
  - Phase 5.9A/B (`tests/experiments/phase59a/test_cases.json` & `phase59b_benchmark.py`): `10` Tenglish text cases + `6` regression text cases, **0 audio recordings**.

---

## 3. Existing Model Weaknesses (Observed in Phase 5.8E & 5.9A/B)

1. **Telugu-script-only intermediate bottleneck (IndicConformer)**:
   - IndicConformer outputs only Telugu Unicode (`raw_telugu`). English words must be decoded phonetically as Telugu script and rescued by exact dictionary entries in `tenglish_vocab.rs`.
   - On `AV01`–`AV06` (Phase 5.8E), IndicConformer Tenglish achieved **81.2% Telugu token accuracy** vs **66.4% English token accuracy** (`27.9%` overall WER). Unmapped English words appear as phonetic Telugu-Roman spellings (e.g., `modal`, `aadiyo`, `kampyootar`, `yaakyuresee`, `teknikal`).
2. **Whisper Small (`-l en`) failure on Tenglish**:
   - In Phase 5.8E, Whisper Small Q5_1 scored **79.8% WER** (`6.2%` Telugu token accuracy, `41.8%` English token accuracy), dropping ~90% of `AV01`, translating Telugu clauses into English on `AV02`, and corrupting Telugu phonetics on `AV04`–`AV06`.
   - Dual-ASR fusion (Strategies A/B/C) degraded overall WER (`29.0%`–`31.3%` vs `27.9%` IndicConformer alone) and added heavy latency/RAM (`1,745.3 MB` peak parallel RAM).
3. **Quiet audio & speaking-speed sensitivity**:
   - Unnormalized quiet speech (`AV03`, `-58.7 dBFS`) caused IndicConformer to drop to `89.4%` WER (resolved to `21.3%` WER by Phase 5.7C `DWANI_AUDIO_NORMALIZATION=1`).
4. **LLM post-correction limitations (Phase 5.9A/B)**:
   - `qwen2.5-coder:7b` uses `5.1 GB` RAM on CPU, times out at `30s` on long clips (`AV02`, `AV04`), cannot fix unmapped phonetic spellings (`modal`, `aadiyo`), and leaves real Phase 5.6C WER unchanged at `24.3%`.

---

## 4. Missing Test Cases (`15` Pending Slots in `benchmark_dataset.json`)

- **English-dominant Tenglish** (`TG-BM-09` to `TG-BM-11`): 0 audio clips exist; need recordings where English syntax dominates with Telugu clause endings/connectors.
- **Balanced Telugu-English** (`TG-BM-12` to `TG-BM-14`): Need everyday/office balanced clips beyond software-dev monologues.
- **Names and places** (`TG-BM-17` to `TG-BM-19`): 0 audio clips exist; need South Indian personal names (`Suresh`, `Priya`, `Kiran`) and city/locality names (`Hyderabad`, `Bengaluru`, `Madhapur`, `HITEC City`, `Vijayawada`, `Visakhapatnam`).
- **Fast & noisy conversational speech** (`TG-BM-08`, `TG-BM-11`, `TG-BM-14`, `TG-BM-20`, `TG-BM-21`): Need fast-paced and noisy-environment recordings.
- **Unseen technical terms** (`TG-BM-15`, `TG-BM-16`): `Docker`, `container`, `environment`, `variables`, `authentication`, `endpoint`, `refresh`.

---

## 5. Recommended Next Experiments (Before Any Model Changes)

1. **Record & verify the 15 pending benchmark slots** (`TG-BM-07`–`TG-BM-21`) in real microphone sessions (`DWANI_KEEP_RECORDINGS=1`) and lock their human-verified `reference_transcript`s.
2. **Capture Vani baseline outputs** on the exact same WAV files (`TG-BM-01`–`TG-BM-21`) and populate `dwani_vs_vani_template.csv` to quantify exactly where Vani beats Dwani (e.g., English-dominant clauses, phonetic loanwords, proper nouns, fast speech).
3. **Run `evaluate_tenglish.py`** on both Dwani (`DWANI_TENGLISH_INDIC_ENABLED=1` + `DWANI_AUDIO_NORMALIZATION=1`) and Vani predictions to isolate whether Dwani's primary gap is acoustic/decoding (Telugu-only Conformer vs bilingual/multilingual ASR), vocabulary coverage, or Romanization consistency.
