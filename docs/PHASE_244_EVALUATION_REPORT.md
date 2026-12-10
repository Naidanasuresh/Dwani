# Dwani Phase 2.4.4 — Translation Quality Evaluation Report

**Status**: Automated side-by-side evaluation complete (`300` items across `6` priority routes). **Human native-speaker review: `PENDING_NATIVE_REVIEW` (`0 / 300` reviewed).**  
**Active Default Provider**: `opus_mt` (unchanged; `.env` and production configuration untouched).

---

## 1. Deliverables

1. **Evaluation Dataset (300 sentences, 50 per priority route)**:
   - [phase244_eval_dataset.json](file:///c:/Users/naida/OneDrive/Desktop/Dwani/docs/eval/phase244_eval_dataset.json)
   - Balanced across all 8 required categories: Everyday conversation, Office & workplace, Technical vocabulary, Questions & instructions, Long sentences, Names & custom terms, Numbers/dates/currency, and Code-mixed Telugu-English speech.
   - **Reference Caveat**: Reference translations in `unreviewed_reference` are unreviewed baselines, not native-speaker validated ground truth.
2. **Reviewer-Ready CSV Worksheet (UTF-8-SIG for Excel)**:
   - [phase244_human_review_worksheet.csv](file:///c:/Users/naida/OneDrive/Desktop/Dwani/docs/eval/phase244_human_review_worksheet.csv)
   - Includes `source_text`, `unreviewed_reference`, `opus_mt_output`, `indictrans2_output`, per-sentence `chrF++` scores, and blank human-review columns (`meaning_preservation_1_5`, `grammar_1_5`, `naturalness_1_5`, `terminology_1_5`, `preferred_model`, `error_category`, `reviewer_comments = PENDING_NATIVE_REVIEW`).

---

## 2. Automated Language-Pair Quality Scores (`n = 50` per route)

> [!IMPORTANT]
> Automated `chrF++` and `BLEU` scores below (`sacrebleu 2.6.0`) were computed against **unreviewed** reference translations and **must not** be conflated with native-speaker human evaluation.

| Route | `n` | OPUS-MT Route | OPUS-MT chrF++ | OPUS-MT BLEU | IndicTrans2 Route | IndicTrans2 chrF++ | IndicTrans2 BLEU | chrF++ Delta |
|---|---|---|---|---|---|---|---|---|
| `Telugu → English` | 50 | `opus-mt-dra-en` | `34.74` | `11.39` | `indictrans2-indic-en-dist-200M` | **`78.76`** | **`60.22`** | **+44.02** |
| `English → Telugu` | 50 | `opus-mt-en-dra` | `35.24` | `10.79` | `indictrans2-en-indic-dist-200M` | **`62.49`** | **`29.32`** | **+27.25** |
| `Telugu → Hindi` | 50 | `opus-mt-dra-en+opus-mt-en-hi` | `26.26` | `6.56` | `indictrans2-indic-indic-dist-320M` | **`63.11`** | **`39.28`** | **+36.85** |
| `Hindi → Telugu` | 50 | `opus-mt-hi-en+opus-mt-en-dra` | `33.82` | `8.70` | `indictrans2-indic-indic-dist-320M` | **`60.47`** | **`30.40`** | **+26.65** |
| `Tenglish → English` | 50 | `tenglish-engine-v1+opus-mt-dra-en` | `18.78` | `4.26` | `tenglish-engine-v1+indictrans2-indic-en-dist-200M` | **`61.44`** | **`39.67`** | **+42.66** |
| `English → Hindi` | 50 | `opus-mt-en-hi` | `39.77` | `18.09` | `indictrans2-en-indic-dist-200M` | **`67.50`** | **`46.23`** | **+27.73** |

---

## 3. Side-by-Side Comparison & Observed Error Analysis

1. **Severe OPUS-MT Hallucinations Eliminated**:
   - `TENG-EN-06` (`"Varsham padindi, weather chaala bagundi."`): OPUS-MT produced `"Great dance, wide-eyed."`; IndicTrans2 produced `"Varsha Padindi and Weather are very nice."`.
   - `TENG-EN-28` (`"Network timeout vaste malli retry cheyyandi."`): OPUS-MT produced `"Netscape Technique launcher."`; IndicTrans2 produced `"Retry the network by timestamping."`.
   - `EN-TE-02` (`"Did you have breakfast this morning?"`): OPUS-MT produced `"మీరు ఈ ఉదయం అల్పాహారము తెలుసా?"` ("Do you know breakfast?"); IndicTrans2 produced `"ఈ ఉదయం మీరు అల్పాహారం తీసుకున్నారా?"` (grammatically natural Telugu; low `chrF++` `14.86` was due to reference wording `"టిఫిన్ చేశావా?"`).
2. **Remaining IndicTrans2 Error Categories Observed**:
   - **Tenglish Pre-Normalization Gaps (`TENG-EN-06`, `TENG-EN-28`)**: Colloquial Romanized Telugu words missing from `TELUGU_LEXICON` (`varsham`, `padindi`, `vaste`) fall back to phonetic transliteration, which `indic-en-dist-200M` occasionally treats as proper names or distorts.
   - **Brand/Acronym Transliteration (`EN-TE-40`, `EN-HI-40`)**: `IndicTrans2` transliterates ASCII product/model names into Indic script (`IndicTrans2` → `ఇండిక్ట్రాన్స్2` / `इंडिकट्रांस2`, `OPUS-MT` → `ఒపస్-ఎంటీ`). Placeholder protection for `custom_terms` should be evaluated in a future phase if verbatim ASCII brand retention is required in Indic outputs.
   - **Formal vs. Colloquial Register (`TE-HI-05`, `EN-TE-02`)**: `IndicTrans2` favors standard/formal register (`అల్పాహారం తీసుకున్నారా?`) over spoken colloquial register (`టిఫిన్ చేశావా?`). Native speakers should score whether formal register is acceptable or needs post-editing.

---

## 4. Human Review Instructions

Native Telugu and Hindi reviewers should open `docs/eval/phase244_human_review_worksheet.csv` in Excel or Google Sheets and score each row (1 = poor, 5 = excellent):
- **`meaning_preservation_1_5`**: Does the output preserve all facts, tense, negation, numbers, and names?
- **`grammar_1_5`**: Is the target-language grammar correct?
- **`naturalness_1_5`**: Does it sound natural to a native speaker?
- **`terminology_1_5`**: Are technical terms, brands, and domain words handled appropriately?
- **`preferred_model`**: `OPUS-MT`, `IndicTrans2`, `Tie`, or `Neither`.
- **`error_category`**: `None`, `Mistranslation`, `Hallucination`, `WrongTense/Register`, `DroppedTerm`, `Script/Transliteration`, or `TenglishNormalization`.

---

## 5. Staging & Production Recommendation

- **Staging**: **Recommended for controlled staging** (`DWANI_TRANSLATION_PROVIDER=indictrans2`, `DWANI_INDICTRANS2_LOCAL_ONLY=1`, `DWANI_INDICTRANS2_MAX_RESIDENT_MODELS=1`). Automated scores show a **+26.65 to +44.02 chrF++** gain across all 6 priority routes on CPU.
- **Production Default Switch**: **Hold until native-speaker human review** is completed on at least a stratified sample of `phase244_human_review_worksheet.csv`, and keep `opus_mt` as the instant rollback default.
