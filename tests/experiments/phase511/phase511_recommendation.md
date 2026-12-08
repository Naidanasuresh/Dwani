# Dwani Phase 5.11 — Recommendation

## Decision

**Do NOT integrate Dual-ASR (IndicConformer + Whisper) hybrid fusion into Dwani's production pipeline.**

Although **Approach D (Timestamp-Aware Fusion)** outperformed both single-model baselines on the 6 verified Phase 5.10 clips (**25.19% WER** vs **27.86%** IndicConformer-only and **100.0%** Whisper multilingual `-l auto`) with zero Telugu regressions (**81.25%** Telugu accuracy preserved), the **+2.67 percentage point WER gain** does not justify **>2× CPU latency** (`RTF 2.007` vs `0.851`) and **+207 MB to +976 MB extra RAM** on a CPU-only laptop.

---

## Evidence Summary

1. **Whisper multilingual (`-l auto`) is unusable for Tenglish**: Scored **100.0% WER** by emitting Telugu/Hindi Unicode scripts instead of Romanized Tenglish.
2. **Timestamp-aware fusion (`D`) is the best hybrid strategy**: Beat `A` (`25.19%` vs `27.86%` WER), raising English token accuracy from `66.42% → 71.64%` by rescuing `computer`, `Technical`, `words`, `like`, `React`, `Rust`, and `and`.
3. **Speech-region routing (`E`) is unsafe**: Regressed `TG-BM-04` (`3.00% → 5.00%` WER) via false substitutions (`language → long`, `recordings → recording`).
4. **Cost-benefit verdict**: Deterministic `tenglish_vocab.rs` mappings + `DWANI_AUDIO_NORMALIZATION=1` capture most of the same technical loanword fixes (`React`, `Rust`, `Tauri`, `computer`, `model`, `technical`, `words`) at **0 ms extra latency** and **0 MB extra RAM**.

---

## Recommended Path Forward

1. **Keep production single-model routing** (`IndicConformerTenglishProvider` with `DWANI_TENGLISH_INDIC_ENABLED=1` and `DWANI_AUDIO_NORMALIZATION=1`).
2. **Add the missing high-frequency loanwords** observed in Phase 5.11 (`React`, `Rust`, `Tauri`, `computer`, `model`, `technical`, `output`, `accuracy`, `mixed`, `test`) to `tenglish_vocab.rs` once Phase 5.10 recordings (`TG-BM-07`–`TG-BM-21`) are collected.
3. **Complete the 15 pending Phase 5.10 recordings and Vani comparison** before considering any heavier acoustic/multilingual model replacement.
