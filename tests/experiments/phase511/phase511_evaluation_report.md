# Dwani Phase 5.11 — Hybrid Telugu-English ASR Fusion Evaluation Report

**Dataset**: All `6` verified Phase 5.10 WAV recordings (`TG-BM-01`–`TG-BM-06` / `AV01`–`AV06`, `202.18 s`, `262` reference words; `15` pending slots remain unrecorded).  
**Models**: `indicconformer-te.int8.onnx` (`sherpa-onnx-offline.exe`) + `ggml-small-q5_1.bin` (`whisper-cli.exe`), `DWANI_AUDIO_NORMALIZATION=0` (production default).

---

## 1. Aggregate Comparison (Approaches A–E)

| Approach | Word Edits / 262 | Overall WER | Avg CER | Telugu Acc | English Acc | Code-Switch Pres | Roman Consistency | Total Latency / RTF |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| **A: IndicConformer-only** | `73 / 262` | **27.86%** | 21.05% | **81.25%** | 66.42% | 61.11% | 84.68% | `171,974 ms` (`0.851`) |
| **B: Whisper Multilingual (`-l auto`)** | `262 / 262` | **100.00%** | 96.93% | 0.00% | 0.00% | 0.00% | 0.00% | `795,845 ms` (`3.936`) |
| **C: Token-Level Fusion** | `70 / 262` | **26.72%** | 20.00% | **81.25%** | 68.66% | 62.70% | 84.68% | *(sleep-skewed)* |
| **D: Timestamp-Aware Fusion** | `66 / 262` | **25.19%** | **19.62%** | **81.25%** | **71.64%** | **63.49%** | **84.72%** | *(sleep-skewed)* |
| **E: Speech-Region Routing** | `67 / 262` | **25.57%** | 20.31% | **81.25%** | 70.90% | 61.90% | 84.72% | `405,848 ms` (`2.007`) |

> **Latency & RAM Note**: During `TG-BM-04`, the host machine entered overnight sleep while running `C`/`D`, skewing `C`/`D`'s `total_latency_ms` (`~38.9M ms`). Active CPU timing is accurately captured in `A` (`171.97 s`, `RTF 0.851`), `B` (`795.85 s`, `RTF 3.936`), and `E` (`405.85 s`, `RTF 2.007` — **2.36×** slower than `A`). `peak_ram_mb` in `phase511_results.json` read `0.0` due to 64-bit Win32 struct padding; verified Phase 5.8E Job Object peak RAM for the same binaries is `769.3 MB` (IndicConformer), `975.8 MB` (Whisper Small), and `1,745.3 MB` (parallel Dual-ASR).

---

## 2. Per-Utterance WER Breakdown

| ID (`Source`) | Duration | A: Indic | B: Whisper `-l auto` | C: Token Fusion | D: Timestamp Fusion | E: Region Routing |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `TG-BM-01` (`AV04`) | 27.53s | 13.51% | 100.0% (`te`) | 13.51% | 13.51% | 13.51% |
| `TG-BM-02` (`AV05`) | 11.60s | 18.75% | 100.0% (`te`) | **12.50%** | **12.50%** | 18.75% |
| `TG-BM-03` (`AV06`) | 4.07s | 0.00% | 100.0% (`hi`) | 0.00% | 0.00% | 0.00% |
| `TG-BM-04` (`AV01`) | 76.64s | **3.00%** | 100.0% (`te`) | **3.00%** | **3.00%** | 5.00% *(regressed)* |
| `TG-BM-05` (`AV02`) | 39.65s | 35.09% | 100.0% (`te`) | 31.58% | 26.32% | **22.81%** |
| `TG-BM-06` (`AV03`, quiet) | 42.69s | 89.36% | 100.0% (`te`) | 89.36% | **87.23%** | **87.23%** |

---

## 3. Key Diagnostic Findings

1. **Why Approach B (`Whisper -l auto`) failed completely (100% WER)**:
   - Whisper detected `te` (Telugu script) on 5 clips and `hi` (Hindi Devanagari) on `TG-BM-03`. Because it outputs non-Roman scripts in multilingual auto mode, it cannot produce Romanized Tenglish directly.
2. **Where Timestamp-Aware Fusion (D) succeeded**:
   - Preserved **100% of IndicConformer's Telugu accuracy** (`81.25%` across all clips, zero Telugu-to-English corruptions).
   - Recovered real phonetic English loanwords using temporal alignment (`±0.65 s`) + phonetic similarity: `kampyootar → computer` (`TG-BM-02`), `teknikal → Technical`, `vads → words`, `k → like`, `riyaakt → React`, `res → Rust` (`TG-BM-05`), and `adng → and` (`TG-BM-06`), improving English accuracy from **66.42% → 71.64%** (`+5.22` pp) and overall WER from **27.86% → 25.19%**.
3. **Where Hybrid Fusion still fell short**:
   - **Small net gain vs. cost**: Overall WER improved by only **-2.67 percentage points** (`7` fewer edits out of `262` words), while requiring **2.36× CPU time** (`RTF 2.007` in `E` vs `0.851` in `A`) and `~976 MB–1.75 GB` peak RAM.
   - **False substitution risk in Region Routing (E)**: On `TG-BM-04`, `E` replaced `language → long` and `recordings → recording`, regressing `TG-BM-04` WER from `3.00%` to `5.00%`.
   - **Quiet audio bottleneck**: On `TG-BM-06` (`-58.7 dBFS`), all unnormalized hybrid approaches stayed at `87.23%–89.36%` WER (whereas Phase 5.7C bounded normalization `DWANI_AUDIO_NORMALIZATION=1` alone brought `AV03` to `21.3%` WER).
   - **Whisper English-specialist blind spots**: On `TG-BM-01` (`AV04`) and `TG-BM-04` (`AV01`), Whisper `-l en` still dropped ~90% of `AV01` or translated Telugu clauses, leaving many segments without valid English alignment targets.
