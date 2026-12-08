# Dwani Phase 5.13 — Expanded Real-World Tenglish Benchmark

Isolated evaluation of the integrated Phase 5.12C production Tenglish ASR pipeline (`IndicConformerTenglishProvider` + `tenglish_vocab.rs`) against the Phase 5.10 benchmark dataset.

## Dataset Availability Summary

- **Verified Benchmark Slots Evaluated**: **6** (`TG-BM-01`–`TG-BM-06`, `202.18 s`, `262` reference words).
- **`TG-BM-07`–`TG-BM-21` Evaluated**: **0 / 15** — all 15 slots remain `"prompt_only_unrecorded"` in `tests/experiments/phase510/benchmark_dataset.json` with `reference_transcript = null`.
- **Unmapped Recordings Found on Disk**: `11` new `.wav` files exist in `%LOCALAPPDATA%\com.dwani.desktop\recordings\` (`1` unfinalized/invalid WAV header `rec-1796144559035-7.wav` + `10` valid `16 kHz / 16-bit / Mono` WAVs, `3.05 s–14.93 s`). Because they are unmapped and lack manually verified reference transcripts, they were **not** scored against planned prompts.

## Files

- `run_phase513.py`: Dataset validation and production pipeline benchmark script (measures WER, CER, Telugu/English accuracy, code-switch preservation, Romanized consistency, wall latency, CPU time, and Win32 Job Object Peak RAM).
- `dataset_validation.json`: Exact WAV header validation for `TG-BM-01`–`TG-BM-06` and inventory of the `11` unmapped new WAVs on disk.
- `benchmark_results.json`: Production pipeline metrics on the `6` verified recordings.
- `error_analysis.md`: Categorization of all remaining errors across the `63` word edits.
- `phase513_recommendation.md`: Next-step recommendations without modifying production code.
