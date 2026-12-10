# Dwani Phase 2.3.1 — Universal Language-to-Language Translation Matrix

**Status Legend** (each dimension is tracked separately — never conflate identity/transliteration with cross-language translation, human review, or production validation):

- **Identity**: Same language & script (`A -> A`), returns trimmed input without model inference (`11 / 121` pairs).
- **Transliteration / Normalization**: Same base language, script change only (`Tenglish <-> Telugu`, `Hinglish <-> Hindi`, `Tanglish <-> Tamil`, `Kanglish <-> Kannada`, `Malayamish <-> Malayalam`), NOT counted as translation (`10 / 121` pairs).
- **Direct Translation**: 1-hop OPUS-MT translation (`100` cross-language pairs total; `18` direct 1-hop + `82` English-pivot 2-hop).
- **Pivot Translation**: 2-hop English-pivot OPUS-MT (`source -> English -> target`), with optional Romanized source normalization and/or target Romanization.
- **Unsupported**: `0 / 121` routes unimplemented; however, Romanized source normalization uses deterministic language-specific lexicons + phonetic rules (unseen colloquial spellings outside lexicons have lower fidelity than native script or Sarvam Mayura).
- **Human-Reviewed**: `No` (`0 / 121` — requires native speaker review per language).
- **Production Validated**: `No` (`0 / 121` — requires live Appwrite staging credentials).

---

## 1. Per-Variant Components

| Variant | Source Normalization (Roman → Native) | Target Rendering (Native → Roman) | Preserved Tokens |
|---|---|---|---|
| **Tenglish** | `tenglish_engine.process_tenglish` (`tenglish-engine-v1`) | `indic_romanizer.transliterate_indic_to_roman(..., "Telugu")` | English terms, `custom_terms`, URLs, numbers, acronyms, CamelCase |
| **Hinglish** | `romanized_indic_engine` (`hinglish-engine-v1`, Devanagari) | `indic_romanizer.transliterate_indic_to_roman(..., "Hindi")` | English terms, `custom_terms`, URLs, emails, numbers, acronyms, proper nouns |
| **Tanglish / Tamlish** | `romanized_indic_engine` (`tanglish-engine-v1`, Tamil) | `indic_romanizer.transliterate_indic_to_roman(..., "Tamil")` | English terms, `custom_terms`, URLs, emails, numbers, acronyms, proper nouns |
| **Kanglish** | `romanized_indic_engine` (`kanglish-engine-v1`, Kannada) | `indic_romanizer.transliterate_indic_to_roman(..., "Kannada")` | English terms, `custom_terms`, URLs, emails, numbers, acronyms, proper nouns |
| **Malayamish / Manglish** | `romanized_indic_engine` (`malayamish-engine-v1`, Malayalam) | `indic_romanizer.transliterate_indic_to_roman(..., "Malayalam")` | English terms, `custom_terms`, URLs, emails, numbers, acronyms, proper nouns |

---

## 2. Full 11 × 11 Matrix (121 Pairs)

### Key
- `ID` = Identity (not translation)
- `TR` = Transliteration / script normalization only (not translation)
- `DT` = Direct 1-hop OPUS-MT translation
- `PT` = 2-hop English-pivot OPUS-MT translation

| Source \ Target | English | Telugu | Hindi | Kannada | Tamil | Malayalam | Tenglish | Hinglish | Tanglish | Kanglish | Malayamish |
|---|---|---|---|---|---|---|---|---|---|---|---|
| **English** | `ID` | `DT` (`en-dra`) | `DT` (`en-hi`) | `DT` (`en-dra`) | `DT` (`en-dra`) | `DT` (`en-dra`) | `DT` + `rom` | `DT` + `rom` | `DT` + `rom` | `DT` + `rom` | `DT` + `rom` |
| **Telugu** | `DT` (`dra-en`) | `ID` | `PT` | `PT` | `PT` | `PT` | `TR` (`rom`) | `PT` + `rom` | `PT` + `rom` | `PT` + `rom` | `PT` + `rom` |
| **Hindi** | `DT` (`hi-en`) | `PT` | `ID` | `PT` | `PT` | `PT` | `PT` + `rom` | `TR` (`rom`) | `PT` + `rom` | `PT` + `rom` | `PT` + `rom` |
| **Kannada** | `DT` (`dra-en`) | `PT` | `PT` | `ID` | `PT` | `PT` | `PT` + `rom` | `PT` + `rom` | `PT` + `rom` | `TR` (`rom`) | `PT` + `rom` |
| **Tamil** | `DT` (`dra-en`) | `PT` | `PT` | `PT` | `ID` | `PT` | `PT` + `rom` | `PT` + `rom` | `TR` (`rom`) | `PT` + `rom` | `PT` + `rom` |
| **Malayalam** | `DT` (`dra-en`) | `PT` | `PT` | `PT` | `PT` | `ID` | `PT` + `rom` | `PT` + `rom` | `PT` + `rom` | `PT` + `rom` | `TR` (`rom`) |
| **Tenglish** | `DT` (`te-eng`+`dra-en`) | `TR` (`te-eng`) | `PT` | `PT` | `PT` | `PT` | `ID` | `PT` + `rom` | `PT` + `rom` | `PT` + `rom` | `PT` + `rom` |
| **Hinglish** | `DT` (`hi-eng`+`hi-en`) | `PT` | `TR` (`hi-eng`) | `PT` | `PT` | `PT` | `PT` + `rom` | `ID` | `PT` + `rom` | `PT` + `rom` | `PT` + `rom` |
| **Tanglish** | `DT` (`ta-eng`+`dra-en`) | `PT` | `PT` | `PT` | `TR` (`ta-eng`) | `PT` | `PT` + `rom` | `PT` + `rom` | `ID` | `PT` + `rom` | `PT` + `rom` |
| **Kanglish** | `DT` (`kn-eng`+`dra-en`) | `PT` | `PT` | `TR` (`kn-eng`) | `PT` | `PT` | `PT` + `rom` | `PT` + `rom` | `PT` + `rom` | `ID` | `PT` + `rom` |
| **Malayamish** | `DT` (`ml-eng`+`dra-en`) | `PT` | `PT` | `PT` | `PT` | `TR` (`ml-eng`) | `PT` + `rom` | `PT` + `rom` | `PT` + `rom` | `PT` + `rom` | `ID` |

---

## 3. Coverage & Limitations Summary

- **Total Pairs**: `121`
- **Identity (`ID`)**: `11` (not counted as translation)
- **Transliteration / Script Normalization (`TR`)**: `10` (not counted as translation)
- **Actual Cross-Language Translation (`DT` + `PT`)**: **`100 / 100`** (`20` direct 1-hop OPUS-MT pairs + `80` English-pivot 2-hop OPUS-MT pairs)
  - Note: `English -> 5 canonical + 5 variants` = `10` direct 1-hop; `5 canonical + 5 variants -> English` = `10` direct 1-hop → **`20` direct 1-hop** + **`80` 2-hop English-pivot** = `100` translation routes.
- **Known Limitations**:
  1. Unseen colloquial spellings in `Hinglish`/`Tanglish`/`Kanglish`/`Malayamish` outside the deterministic lexicons fall back to phonetic character rules; Sarvam Mayura remains superior for ambiguous code-mixed idioms when cloud translation is enabled.
  2. English words inside Romanized input are preserved during normalization, which can cause OPUS-MT (`dra-en`/`hi-en`) to pass those English terms through directly in pivot routes.
  3. **Human-Reviewed**: `0 / 121` (pending native speaker review).
  4. **Production Validated**: `0 / 121` (pending live Appwrite staging credentials).
