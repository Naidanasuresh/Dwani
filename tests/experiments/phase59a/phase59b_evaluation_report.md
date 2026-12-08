# Dwani Phase 5.9B — Tenglish Protected LLM Correction Evaluation Report

**Experiment scope**: Isolated evaluation inside `tests/experiments/phase59a/` using local Ollama (`qwen2.5-coder:7b`, 4.7 GB on disk, 5.1 GB in RAM on 100% CPU, `CONTEXT 4096`). No production code, Phase 5.8E files, or Phase 5.9A artifacts were modified.

---

## 1. Architecture & Protection Mechanism

`tenglish_protection.py` implements a deterministic token-classification and placeholder-masking layer around `qwen2.5-coder:7b`:

1. **Token classification**:
   - `PROTECTED_TELUGU_TOKENS` (known Telugu Roman pronouns, particles, connectors, postpositions, adverbs, common words).
   - `TELUGU_VERB_SUFFIXES` (inflected Telugu verb constructions).
   - `PROTECTED_TECH_TERMS` (domain/project terms such as `Dwani`, `IndicConformer`, `Whisper`).
2. **Placeholder masking**: Protected tokens are replaced with `__TEk__` placeholders before sending text to Ollama with `PROTECTED_TENGLISH_PROMPT`.
3. **Post-LLM validation & restoration**: Checks that every `__TEk__` placeholder is preserved in order with no placeholder leaks, then restores the original tokens verbatim; on mismatch or timeout (`30s`), safely falls back to the raw transcript.

---

## 2. Benchmark Results (Synthetic/Manual vs Real Audio-Derived Kept Separate)

### Suite 1 — Phase 5.9A Tenglish Cases (9 Scored + `TG04` Ambiguous)

| Pipeline | WER | CER | S / D / I | Exact Match | Telugu Preserved | Avg Latency |
| --- | ---: | ---: | --- | ---: | ---: | ---: |
| Raw Baseline | 8.7% | 3.1% | 9 / 0 / 0 | 2 / 9 | 42 / 43 (97.7%) | 0 ms |
| Phase 5.9A (Unprotected) | 4.8% | 1.7% | 5 / 0 / 0 | 3 / 9 | 40 / 43 (93.0%) | 7,465 ms |
| **Phase 5.9B (Protected)** | **6.7%** | **2.4%** | **6 / 0 / 1** | **2 / 9** | **42 / 43 (97.7%)** | **7,764 ms** |

- **Fixed regressions**:
  - `TG07`: `Mana` preserved verbatim (0.0% WER vs 14.3% in 5.9A where `Mana` became `Manchu`).
  - `TG10`: `chese` preserved verbatim (0.0% WER vs 11.1% in 5.9A where `chese` became `cheese`).
  - `TG04` (ambiguous): `Neenu Diwala Whisky Delhi project work complete chestunnanu.` preserved unchanged.
- **New masking side effects**:
  - `TG03`: `develop` → `developed`, `integrate` → `integrated`, `improve` → `improved` (10.7% WER). Surrounding Telugu was masked as `__TEk__`, causing `qwen2.5-coder:7b` to guess past tense for the unmasked English verbs.
  - `TG05`: `with` inserted before `kani` (7.1% WER).
- **Unresolved phonetic spellings**:
  - `TG08` (`modal` → `modal`) and `TG09` (`aadiyo` → `aadiyo`) remained unchanged in both 5.9A and 5.9B.

---

### Suite 2 — 6 Required Regression Cases (`REG01`–`REG06`)

| Pipeline | WER | CER | S / D / I | Exact Match | Telugu Preserved | Avg Latency |
| --- | ---: | ---: | --- | ---: | ---: | ---: |
| Raw Baseline | 0.0% | 0.0% | 0 / 0 / 0 | 6 / 6 | 19 / 19 (100.0%) | 0 ms |
| Phase 5.9A (Unprotected) | 30.6% | 18.6% | 10 / 4 / 1 | 1 / 6 | 10 / 19 (52.6%) | 2,876 ms |
| **Phase 5.9B (Protected)** | **2.0%** | **0.6%** | **1 / 0 / 0** | **5 / 6** | **19 / 19 (100.0%)** | **4,724 ms** |

- Phase 5.9A aggressively rewrote/translated clean Tenglish (`52.6%` Telugu preservation, `30.6%` WER).
- Phase 5.9B achieved **100.0% Telugu preservation (19/19)** and **5/6 exact matches** (`REG01`–`REG05` at 0.0% WER; only `REG06` changed `accurate` → `accurately`, 7.7% WER).

---

### Suite 3 — 4 Real Phase 5.6C IndicConformer Tenglish Outputs

| Pipeline | WER | CER | S / D / I | Exact Match | Telugu Preserved | Avg Latency |
| --- | ---: | ---: | --- | ---: | ---: | ---: |
| Raw Baseline | 24.3% | 12.9% | 21 / 4 / 3 | 1 / 4 | 66 / 71 (93.0%) | 0 ms |
| Phase 5.9A (Unprotected) | 24.3% | 13.1% | 21 / 4 / 3 | 0 / 4 | 65 / 71 (91.5%) | 16,901 ms |
| **Phase 5.9B (Protected)** | **24.3%** | **12.9%** | **21 / 4 / 3** | **1 / 4** | **66 / 71 (93.0%)** | **19,736 ms** |

- `rec-1796106495453-6.wav`: Phase 5.9B eliminated the 5.9A regression (`0.0%` WER vs `20.0%` in 5.9A).
- `rec-1796105265590-3.wav` and `rec-1796105169879-2.wav` (long utterances): hit the `30s` timeout (`30010 ms` and `30015 ms`) under `__TEk__` prompting and safely fell back to the raw transcript.

---

### Explicit Safety Checks

- `mana_not_manchu`: `True`
- `chese_not_cheese`: `True`
- `no_placeholder_leak`: `True`

---

### Reference Baseline from Phase 5.9A

- **English**: `9.4%` → `1.6%` WER (`8/10` exact match, `4,627 ms` avg latency).
- **Telugu script**: Disabled (`5.2%` → `13.0%` WER regression in Phase 5.9A).
