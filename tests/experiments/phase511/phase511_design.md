# Dwani Phase 5.11 — Hybrid Telugu-English ASR Fusion Design

## 1. Infrastructure Feasibility Audit

Inspected production modules (`apps/windows/src-tauri/src/asr/router.rs`, `indic_conformer.rs`, `whisper.rs`, `tenglish.rs`, `provider.rs`, `stt.rs`, and `bin/vad_benchmark.rs`):

1. **Whisper Multilingual Mode**:
   - `ggml-small-q5_1.bin` (`190.1 MB`) has `model.multilingual = true`.
   - `whisper-cli.exe` supports `-l auto` (language auto-detection), `-l en`, `-l te`, and `--detect-language` (`-dl`).
   - Probe on `TG-BM-03` (`rec-1796106495453-6.wav`, `"nenu ivaala office ki veltunnaanu"`): `-l auto` misdetected `"language": "hi"` (Hindi) and emitted Devanagari text. Therefore, Whisper multilingual `-l auto` is unreliable as a standalone Tenglish recognizer, while `-l en` can serve as an English-specialist secondary decoder.
2. **Timestamps & Word-Level Confidence**:
   - `sherpa-onnx-offline.exe` (IndicConformer): Outputs JSON with subword `tokens` and `timestamps` (in seconds), allowing word-level `[start_s, end_s]` reconstruction via leading-space boundaries. However, `ys_log_probs` is `[]` (no word-level confidence).
   - `whisper-cli.exe -ojf`: Outputs JSON with token-level `timestamps` (`offsets.from`, `offsets.to` in ms) and token probability `p` (confidence), allowing word-level intervals and mean confidence.
3. **Independent WAV Processing & Pipeline**:
   - Both CLIs process 16 kHz, 16-bit mono PCM WAV files independently.
   - Production `stt.rs` runs Silero VAD segmentation (`SegmentPlanner`), optional bounded normalization (`DWANI_AUDIO_NORMALIZATION=1`), sequential per-segment ASR, and `TranscriptAssembler::assemble`, followed by `transliterate_telugu_to_roman` and `normalize_english_loanwords`.

---

## 2. Approaches Compared (`tests/experiments/phase511/`)

| ID | Approach | Description |
| --- | --- | --- |
| **A** | IndicConformer-only baseline | Production-equivalent `vad_benchmark.exe silero <wav>` (Silero VAD + IndicConformer + `tenglish_vocab.rs`). |
| **B** | Whisper multilingual-only baseline | `whisper-cli.exe -m ggml-small-q5_1.bin -l auto -ojf` on full WAV. |
| **C** | Full-audio dual-ASR token-level fusion | IndicConformer (`A`) + Whisper English specialist (`-l en -ojf --prompt TENGLISH_PROMPT`). Sequence-aligned token fusion with strict Telugu-protection and phonetic-similarity gating. |
| **D** | Timestamp-aware fusion | Word-level `[start_s, end_s]` from `sherpa-onnx-offline.exe` (per Silero VAD segment) aligned with Whisper `-l en -ojf` word-level `[start_s, end_s, p]` via temporal IoU / proximity (`±0.65 s`) and strict Telugu-protection gating. |
| **E** | Speech-region-based model routing | Silero VAD speech regions sliced from the WAV; each region is decoded by both IndicConformer and Whisper (`-l en -ojf`) and routed/merged per region using English-lexicon density, Whisper word confidence, and Telugu-protection guards. |

---

## 3. Strict Fusion Rules

1. **IndicConformer is primary for Telugu words**: Protected Telugu pronouns, postpositions, verbs, and suffixes are never overwritten by Whisper.
2. **Whisper is English specialist only**: A Whisper token may replace an IndicConformer token only if:
   - The IndicConformer token is **not** a protected Telugu word,
   - The Whisper token is a recognized English word (not a Telugu word and not punctuation/noise),
   - Either phonetic similarity (`SequenceMatcher` on consonant skeletons / normalized forms) exceeds threshold (`>= 0.52`), OR it is part of a contiguous multi-word English phrase where Whisper confidence `p >= 0.55` and IndicConformer emitted an unmapped phonetic loanword.
3. **Preserve order, code-switching, and uncertain words**: No translation, no sentence rewriting, no blind concatenation, and no hallucinated insertions/duplications.
