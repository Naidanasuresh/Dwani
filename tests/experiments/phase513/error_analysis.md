# Dwani Phase 5.13 — Error Analysis

## 1. Benchmark Comparison vs. Pre-5.12C Baseline (`TG-BM-01`–`TG-BM-06`, 262 Ref Words)

| Metric | Pre-5.12C Baseline | **Phase 5.13 (Production 5.12C)** | Delta |
| --- | ---: | ---: | ---: |
| **Evaluated Recordings** | `6` (`0` of `TG-BM-07`–`21`) | **`6`** (`0` of `TG-BM-07`–`21`) | `—` |
| **Overall WER** | `27.86%` (`73` edits) | **`24.05%`** (`63` edits) | **-3.81 pp** |
| **Avg CER** | `21.05%` | **`18.44%`** | **-2.61 pp** |
| **Telugu Word Accuracy** | `81.25%` | **`81.25%`** | `0.00 pp` |
| **English Word Accuracy** | `66.42%` | **`73.88%`** | **+7.46 pp** |
| **Code-Switch Preservation** | `61.11%` | **`69.05%`** | **+7.94 pp** |
| **Avg Romanized Consistency** | `84.68%` | **`84.68%`** | `0.00 pp` |
| **False Vocab Replacements** | `0` | **`0`** | `0` |
| **End-to-End Latency / RTF** | `171,974 ms` (`0.851`) | **`140,763 ms`** (`0.696`) | — |
| **CPU Time / Utilization** | — | **`287,715 ms`** (`204.4%` avg) | — |
| **Peak RAM** | `~770 MB` | **`771.9 MB`** | — |

---

## 2. Categorization of Remaining Errors (`63` Total Word Edits)

1. **Quiet / Noisy Speech Failures (`41` edits in `TG-BM-06` alone — 65.1% of all remaining errors!)**:
   - `TG-BM-06` (`AV03`, `-58.7 dBFS` quiet audio, `DWANI_AUDIO_NORMALIZATION=0` default): IndicConformer collapsed after the first 5 words (`నేను ఇవాళ ఆఫీస్ కి వెళ్ మ గు అడ్ంగ్`), producing `41` deletions/substitutions out of `47` reference words (`87.23%` WER).
   - *Note*: Phase 5.7C/5.7D already showed `DWANI_AUDIO_NORMALIZATION=1` recovers `AV03` to `21.3%` WER.
2. **Acoustic Recognition Errors (`9` edits across `TG-BM-01`, `02`, `04`, `05`)**:
   - CTC stutters/duplications: `కం` before `కూర్చుంటాను` (`TG-BM-01`), `చే పని` before `ప్రారంభించాను` (`TG-BM-02`), `చేయగలిగి` before `చేయగలగాలి` (`TG-BM-04`).
   - Dropped plural/suffixes: `సెంటెన్స్` (`sentence`) instead of `sentences` (`TG-BM-04`), `చేసిన` instead of `చేసి` (`TG-BM-01`).
3. **English-to-Telugu Phonetic Substitutions & Truncations (`7` edits in `TG-BM-05`)**:
   - `యూర్` (`yoor` for `user`), `ఇంగ్లీ` (`inglee` for `English`), `రిక్ైజ` (`rikja` for `recognize`), `ైక్` (`k` for `like`), `మనీ` (`manee` for `Dwani`), plus `రెస్ౌ` (`res` for `Rust Tauri`, **word-boundary merging**), and `మిక్గా` (`mikgaa` for `mixed gaa`, **word-boundary merging**).
4. **Transliteration Errors (`6` minor vowel-length / retroflex-lateral variants across `TG-BM-01`, `04`, `05`)**:
   - `వెళతాను` → `velataanu` vs ref `veltaanu` (`TG-BM-01`), `చేయాలని` → `cheyaalani` vs ref `cheyyaalani` (`TG-BM-01`), `చేయాలి` → `cheyaali` vs ref `cheyyaali` (`TG-BM-04`, `05`).
5. **Missing Vocabulary**: **0** remaining clean unmapped English words in `TG-BM-01`–`TG-BM-06` after Phase 5.12C!
6. **Telugu Corruption / False Vocabulary Replacements**: **0**.

---

## 3. Generalization Gap (`TG-BM-07`–`TG-BM-21`)

Because `0` of `TG-BM-07`–`TG-BM-21` have verified reference transcripts yet (`10` valid new WAVs on disk remain unmapped/unverified), generalization to **English-dominant Tenglish**, **Balanced Telugu-English**, **Names and places**, **Fast speech**, and **Noisy speech** remains unmeasured.
