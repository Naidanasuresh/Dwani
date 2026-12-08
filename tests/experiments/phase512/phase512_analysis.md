# Dwani Phase 5.12 — Tenglish Vocabulary Failure Analysis

**Inspected files**:
- `apps/windows/src-tauri/src/asr/tenglish_vocab.rs` (`ENGLISH_LOANWORDS`, `PHRASE_LOANWORDS`, `TELUGU_SUFFIXES`, `restore_english_vocabulary`)
- `apps/windows/src-tauri/src/asr/tenglish.rs` (`sanitize_telugu_sequences`, `transliterate_telugu_to_roman`)
- Verified Phase 5.8E / 5.10 / 5.11 audio outputs (`TG-BM-01`–`TG-BM-06` / `AV01`–`AV06`, `262` reference words) and raw Telugu Unicode outputs (`raw_telugu_cache.json`).

---

## 1. Existing Rule Safety & False-Positive Audit (`tenglish_vocab.rs`)

- **Exact token matching (`ENGLISH_LOANWORDS`)**: Matches only exact Telugu Unicode stems (or stems after stripping `కి`, `లో`, `ని`, `తో`, `కు` in `TELUGU_SUFFIXES`). Zero Telugu-word corruptions were observed across `TG-BM-01`–`TG-BM-06` (`81.25%` Telugu accuracy unchanged) or native Telugu regression tests.
- **Contextual phrase gating (`PHRASE_LOANWORDS`)**: Ambiguous tokens such as `వడ్` (`VAD`), `వైస్` (`voice`), `ఎస్పర్` (`Whisper`), `ఆర్` (`or`), and `ఫైల్ల్` (`final`) are already safely gated inside multi-word phrases, preventing standalone Telugu corruption (`వైస్ ఎస్పర్ ఆర్` → `vais espar aar`).
- **Low-risk semantic note**: `("ధ్వని", "Dwani")` maps Telugu `ధ్వని` ("sound") to `Dwani` everywhere; appropriate for Dwani-domain speech, though worth noting for general Telugu usage.

---

## 2. Categorization of Every English-Word Error (`TG-BM-01`–`TG-BM-06`)

| Utterance | Raw Telugu (`IndicConformer`) | Current Output | Reference | Error Category | Dictionary-Correctable? |
| --- | --- | --- | --- | --- | --- |
| `TG-BM-01` | `కంప్యూటర్` | `kampyootar` | `computer` | **Missing vocabulary mapping** | **Yes (Tier 1)** |
| `TG-BM-02` | `కంప్యూటర్` | `kampyootar` | `computer` | **Missing vocabulary mapping** | **Yes (Tier 1)** |
| `TG-BM-04` | `సెంటెన్స్` | `sentence` | `sentences` | **Incorrect ASR recognition** (plural dropped) | No (singular is valid) |
| `TG-BM-05` | `మోడల్` | `modal` | `model` | **Missing vocabulary mapping** | **Yes (Tier 1)** |
| `TG-BM-05` | `యాక్యురెసీ` | `yaakyuresee` | `accuracy` | **Missing vocabulary mapping** | **Yes (Tier 1)** |
| `TG-BM-05` | `టెక్నికల్` | `teknikal` | `technical` | **Missing vocabulary mapping** | **Yes (Tier 1)** |
| `TG-BM-05` | `రియాక్ట్` | `riyaakt` | `React` | **Missing vocabulary mapping** | **Yes (Tier 1)** |
| `TG-BM-05` | `రికగ్నైజ్` | `rikagnaij` | `recognize` | **Missing vocabulary mapping** | **Yes (Tier 1)** |
| `TG-BM-05` | `టెక్నికల్ వడ్స్` | `teknikal vads` | `technical words` | **Phonetic transliteration** (`వడ్స్`) | **Yes (Tier 2 contextual)** |
| `TG-BM-05` | `వాయిస్ టైపింగ్ ీచర్` | `voice typing char` | `voice typing feature` | **Phonetic / truncated ASR** (`ీచర్`) | **Yes (Tier 2 contextual)** |
| `TG-BM-05` | `ఇంగ్లీష్ లో అఔట్ట్` | `English lo aautt` | `English lo output` | **Phonetic / truncated ASR** (`అఔట్ట్`) | **Yes (Tier 2 contextual)** |
| `TG-BM-05` | `యూర్` | `yoor` | `user` | **Incorrect ASR recognition** (CTC truncation) | No (unsafe global rule) |
| `TG-BM-05` | `ఇంగ్లీ` | `inglee` | `English` | **Incorrect ASR recognition** (final `ష్` dropped) | No (unsafe global rule) |
| `TG-BM-05` | `మిక్గా` | `mikgaa` | `mixed gaa` | **Word merging** + truncation | No (merged tokens) |
| `TG-BM-05` | `రిక్ైజ` | `rikja` | `recognize` | **Incorrect ASR recognition** (mid-word drop) | No (malformed CTC) |
| `TG-BM-05` | `మనీ` | `manee` | `Dwani` | **Ambiguous Telugu/English token** (`money`) | No (high collision risk) |
| `TG-BM-05` | `ైక్` | `k` | `like` | **Incorrect ASR recognition** (leading syllable drop) | No (fragment) |
| `TG-BM-05` | `రెస్ౌ` | `res` | `Rust Tauri` | **Word merging** + heavy truncation | No (merged tokens) |
| `TG-BM-06` | `వెళ్ మ గు అడ్ంగ్` | `vel ma gu adng` | `velli ... and` | **Incorrect ASR recognition** (quiet `-58.7 dBFS`) | No (solved by audio norm) |

*(Note: `TG-BM-04` also has `చేయగలిగి చేయగలగాలి` and `TG-BM-01`/`02` have `కం` / `చే` — those are Telugu CTC repetitions/stutters, not English-word errors.)*

---

## 3. Simulation Results (`phase512_simulation.py`)

| Configuration | Word Edits / 262 | Overall WER | Avg CER | Telugu Acc | English Acc | Code-Switch Pres | Native Telugu Safety |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| **Baseline (Production Vocab)** | `73 / 262` | `27.86%` | `21.05%` | `81.25%` | `66.42%` | `61.11%` | `True` |
| **Tier 1 (6 Safe Exact Tokens)** | `66 / 262` | **25.19%** | **18.95%** | **81.25%** | **71.64%** | **66.67%** | `True` |
| **Tier 1 + Tier 2 (3 Contextual Phrases)** | `63 / 262` | **24.05%** | **18.44%** | **81.25%** | **73.88%** | **69.05%** | `True` |

- **Comparison with Phase 5.11**: Tier 1 alone (`25.19%` WER) **matches** Phase 5.11 Timestamp-Aware Dual-ASR Fusion (`25.19%` WER), and Tier 1 + Tier 2 (`24.05%` WER) **beats** Dual-ASR Fusion (`25.19%`) at **0 ms extra latency** and **0 MB extra RAM**.
