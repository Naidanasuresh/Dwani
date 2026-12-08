# Dwani Phase 5.12B — Controlled Vocabulary Integration Validation Report

**Status**: Validated in isolated experimental files only. Production `apps/windows/src-tauri/src/asr/tenglish_vocab.rs`, ASR routing, models, and previous experiments were **NOT** modified.

---

## 1. Exact Files Created (Isolated)

- `tests/experiments/phase512b/tenglish_core.rs` — Isolated Rust transliteration module harness.
- `tests/experiments/phase512b/tenglish_vocab_candidate.rs` — Isolated copy of `tenglish_vocab.rs` with the 9 approved candidates + 10 Rust unit tests.
- `tests/experiments/phase512b/phase512b_validate.py` — Identical-input benchmark, latency, RSS memory, and candidate check script.
- `tests/experiments/phase512b/phase512b_results.json` — Raw benchmark metrics and candidate outputs.
- `tests/experiments/phase512b/phase512b_validation_report.md` — This validation report.

*(Production baseline verified read-only: `cargo test --manifest-path apps\windows\src-tauri\Cargo.toml --lib tenglish` → `16 passed; 0 failed`.)*

---

## 2. Nine Candidate-Level Before / After Examples

| Tier | Raw Telugu Input | Baseline Output | Candidate Output | Expected |
| --- | --- | --- | --- | --- |
| Tier 1 | `కంప్యూటర్` | `kampyootar` | `computer` | `computer` |
| Tier 1 | `మోడల్` | `modal` | `model` | `model` |
| Tier 1 | `యాక్యురెసీ` | `yaakyuresee` | `accuracy` | `accuracy` |
| Tier 1 | `టెక్నికల్` | `teknikal` | `technical` | `technical` |
| Tier 1 | `రియాక్ట్` | `riyaakt` | `React` | `React` |
| Tier 1 | `రికగ్నైజ్` | `rikagnaij` | `recognize` | `recognize` |
| Tier 2 | `టెక్నికల్ వడ్స్` | `teknikal vads` | `technical words` | `technical words` |
| Tier 2 | `వాయిస్ టైపింగ్ ీచర్` | `voice typing char` | `voice typing feature` | `voice typing feature` |
| Tier 2 | `ఇంగ్లీష్ లో అఔట్ట్` | `English lo aautt` | `English lo output` | `English lo output` |

---

## 3. Telugu Corruption & Edge-Case Test Results

- **Isolated Rust candidate test suite** (`rustc --test tests\experiments\phase512b\tenglish_core.rs`): **10 passed; 0 failed** (`0.00s`).
  - Verified punctuation (`(రియాక్ట్)`, `వాయిస్ టైపింగ్ ీచర్!`, `ఇంగ్లీష్ లో అఔట్ట్.`), capitalization (`React`, `English lo output`), whitespace normalization, repeated words (`మోడల్ మోడల్?`), and suffix attachment (`కంప్యూటర్లో` → `computer lo`, `రియాక్ట్కి` → `React ki`).
  - Verified standalone ambiguous tokens are **not** corrupted (`వైస్ ఎస్పర్ ఆర్ వడ్స్ ీచర్ అఔట్ట్` → `vais espar aar vads char aautt`).
  - Verified plain `వాయిస్ టైపింగ్` still matches when not followed by `ీచర్`.
- **Native Telugu regression suite (`phase512b_validate.py`)**: **`native_telugu_safety_pass = True`** across all 3 configurations (`మొదలు పెట్టిన పని పూర్తి చేయాలి` → `modalu pettina pani poorti cheyaali`, etc.).

---

## 4. Identical-Input Benchmark Comparison (`TG-BM-01`–`TG-BM-06`, 262 Ref Words)

| Configuration | WER | CER | Telugu Acc | English Acc | Code-Switch Pres | Latency (6 clips) | RSS RAM |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **Baseline** | `27.86%` (`73/262`) | `21.05%` | `81.25%` | `66.42%` | `61.11%` | `1.719 ms` | `19.16 MB` |
| **Tier 1** | **25.19%** (`66/262`) | **18.95%** | **81.25%** | **71.64%** | **66.67%** | `1.5817 ms` | `19.54 MB` |
| **Tier 1 + Tier 2** | **24.05%** (`63/262`) | **18.44%** | **81.25%** | **73.88%** | **69.05%** | `1.6991 ms` | `19.60 MB` |

- **Regressions / false replacements**: **0** across all 6 verified recordings and all Rust/Python Telugu safety tests.
- **Latency & RAM**: Vocab restoration pass takes **~1.7 ms total** across all 6 recordings (~0.28 ms/clip) with negligible static table memory (`< 0.5 MB` process delta).

---

## 5. Recommendation

**APPROVE** — Ready for production integration into `apps/windows/src-tauri/src/asr/tenglish_vocab.rs` upon your explicit go-ahead (note: `("వాయిస్", "టైపింగ్", "ీచర్")` must remain ordered before `("వాయిస్", "టైపింగ్")` in `PHRASE_LOANWORDS`). Waiting for your approval before modifying production code.
