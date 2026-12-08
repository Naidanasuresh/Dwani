# Dwani Phase 5.12 — Recommendation

## Decision

**YES — Recommend implementing the Phase 5.12 Tier 1 (6 exact tokens) + Tier 2 (3 contextual phrases) vocabulary additions in `tenglish_vocab.rs`**, after Phase 5.10 recordings (`TG-BM-07`–`TG-BM-21`) are collected or as a targeted Phase 5.12B production patch.

---

## Rationale

1. **Outperforms Dual-ASR fusion at zero runtime cost**:
   - **Tier 1** (`కంప్యూటర్ → computer`, `మోడల్ → model`, `యాక్యురెసీ → accuracy`, `టెక్నికల్ → technical`, `రియాక్ట్ → React`, `రికగ్నైజ్ → recognize`) lowers overall WER from **27.86% → 25.19%** (`66.42% → 71.64%` English accuracy), matching Phase 5.11's Dual-ASR Timestamp Fusion (`25.19%`) with **0 ms extra latency** and **0 MB extra RAM**.
   - **Tier 1 + Tier 2** (adding strictly gated contextual phrases `టెక్నికల్ వడ్స్ → technical words`, `వాయిస్ టైపింగ్ ీచర్ → voice typing feature`, `ఇంగ్లీష్ లో అఔట్ట్ → English lo output`) lowers overall WER further to **24.05%** (`73.88%` English accuracy, `69.05%` code-switch preservation).
2. **Zero Telugu regressions**:
   - Telugu word accuracy remained **81.25%** across all 6 verified recordings, and all native Telugu safety regression cases passed (`NativeSafe = True`).
3. **Clear boundary of dictionary restoration**:
   - Truncated/merged/ambiguous CTC artifacts (`మనీ`, `యూర్`, `ఇంగ్లీ`, `మిక్గా`, `రిక్ైజ`, `ైక్`, `రెస్ౌ`) should **not** be added to the dictionary; those require acoustic/normalization improvements (`DWANI_AUDIO_NORMALIZATION=1`) or a genuinely bilingual/code-switching acoustic model if needed after Phase 5.10 Vani benchmarking.
4. **Tier 3 prospective words** (`Rust`, `Tauri`, `Docker`, `container`, `server`, `testing`, `backend`, `presentation`, `manager`, `slides`, `train`, `authentication`, `endpoint`, `token`, `environment`) should be validated against actual `TG-BM-07`–`TG-BM-21` recordings before adding.
