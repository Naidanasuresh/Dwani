# Phase 5.8E — Dual-ASR Tenglish Evaluation Report

## 1. Dataset & Manifest Status
- **Phase 5.8D Unseen Dataset (`phase58d_unseen_dataset.json`)**: `24` expected recordings (`S01`–`S12` normal + fast) are currently **missing** (`0` present, `24` unrecorded). None were fabricated.
- **Available Verified Dataset**: Evaluated on all **6 verified Tenglish WAV recordings** on disk (`AV01`–`AV06`, totaling `262` reference words across `202.18 s` of audio). See `phase58e_recording_manifest.json` for SHA-256 hashes and durations.

---

## 2. Aggregate Comparison (Total Edits / Total Reference Words)

| System / Strategy | Word Edits / Ref Words | Overall WER | Overall CER | English Token Acc | Telugu Token Acc |
|---|---|---|---|---|---|
| **Exp A: IndicConformer Tenglish** | `73 / 262` | **27.9%** | **21.5%** | **66.4%** | **81.2%** |
| **Exp B: Whisper Small Q5_1 (`-l en`)** | `209 / 262` | **79.8%** | **56.1%** | 41.8% | 6.2% |
| **Exp C — Strategy A** (Indic primary + Whisper Eng) | `76 / 262` | 29.0% | 21.8% | 66.4% | 78.9% |
| **Exp C — Strategy B** (Whisper primary + Indic Tel) | `82 / 262` | 31.3% | 22.2% | 66.4% | 74.2% |
| **Exp C — Strategy C** (Token DP + phonetic fusion) | `82 / 262` | 31.3% | 22.2% | 66.4% | 74.2% |

---

## 3. Per-Recording Results

| ID | File (Dur) | Indic WER (Tel / Eng) | Whisper WER (Tel / Eng) | Fus A WER | Fus B WER | Fus C WER | Indic Time / RAM | Whisper Time / RAM |
|---|---|---|---|---|---|---|---|---|
| `AV01` | `rec-1796105482050-4.wav` (76.64s) | **3.0%** (`97.1% / 98.5%`) | 94.0% (`2.9% / 7.7%`) | 3.0% | 4.0% | 4.0% | 131.2s / 770.4 MB | 23.6s / 978.0 MB |
| `AV02` | `rec-1796105265590-3.wav` (39.65s) | **35.1%** (`85.0% / 54.1%`) | 68.4% (`0.0% / 67.6%`) | 35.1% | 35.1% | 35.1% | 64.4s / 769.3 MB | 16.6s / 975.8 MB |
| `AV03` | `rec-1796062357898-4.wav` (42.69s, quiet) | 89.4% (`15.0% / 7.4%`) | **48.9%** (`15.0% / 81.5%`) | 89.4% | 89.4% | 89.4% | 51.9s / 770.2 MB | 16.9s / 975.7 MB |
| `AV04` | `rec-1796105169879-2.wav` (27.53s) | **13.5%** (`91.4% / 50.0%`) | 94.6% (`5.7% / 100.0%`) | 16.2% | 24.3% | 24.3% | 41.5s / 767.3 MB | 27.8s / 982.7 MB |
| `AV05` | `rec-1796105117848-1.wav` (11.60s) | **18.8%** (`100.0% / 50.0%`) | 93.8% (`7.1% / 50.0%`) | 25.0% | 37.5% | 37.5% | 10.9s / 766.7 MB | 9.1s / 971.1 MB |
| `AV06` | `rec-1796106495453-6.wav` (4.07s) | **0.0%** (`100.0% / 100.0%`) | 60.0% (`25.0% / 100.0%`) | 20.0% | 20.0% | 20.0% | 11.5s / 735.7 MB | 7.5s / 971.1 MB |

---

## 4. Sequential vs. Parallel Resource Test (`AV02`, 39.65s)

| Mode | Wall-Clock Time | Peak Job RAM |
|---|---|---|
| **IndicConformer only** | `64,390 ms` | `769.3 MB` |
| **Whisper Small only** | `16,607 ms` | `975.8 MB` |
| **Dual-ASR Sequential** | `83,075 ms` (83.1 s) | `976.3 MB` |
| **Dual-ASR Parallel** | `46,916 ms` (46.9 s) | `1,745.3 MB` (**1.75 GB**) |

---

## 5. Key Diagnostic Findings
1. **Why Whisper failed on Tenglish**:
   - On `AV01` (76.64s), Whisper dropped ~90% of the recording (`"Nenu Dwaniane multilingual voice typing application develop chestunnanu. is is"`).
   - On `AV02` (39.65s), Whisper **translated Telugu into English** (`"I am working on Dwani application this morning. I want to improve voice typing..."`), breaking Tenglish semantics and token alignment.
   - On `AV04`–`AV06`, Whisper corrupted Telugu words into inconsistent spellings (`kotha`, `taruwata`, `baltunnanu`), causing Fusion A/B/C to **degrade** Telugu accuracy (`81.2%` → `78.9%` / `74.2%`).
2. **Where Whisper did better**: Only on `AV03` (the unnormalized `-58.7 dBFS` quiet clip, `48.9%` vs `89.4%`) and English-only `React, Rust, Tauri` inside `AV02` — whereas Phase 5.7C bounded audio normalization (`DWANI_AUDIO_NORMALIZATION=1`) already fixed `AV03` on IndicConformer to **21.3% WER** without Whisper!
3. **Alignment Limitation**: With `-nt` on Whisper and no word timestamps from `sherpa-onnx-offline.exe`, plus Whisper translating Telugu clauses into English, reliable token-level alignment across both models could not be achieved.
