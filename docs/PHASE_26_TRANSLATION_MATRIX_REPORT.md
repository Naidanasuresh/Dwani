# Dwani Phase 2.6 — Universal 11x11 Translation Matrix Report

## Summary
- **Total combinations evaluated per provider**: 121 (11 x 11)
- **Active default provider**: `opus_mt` (preserved)
- **Reference validation status**: Automated script/language validation executed; semantic quality marked `PENDING_NATIVE_REVIEW` in `docs/eval/phase26_human_review_worksheet.csv`.

| Provider | Passed (NMT) | Identity | Transliteration | Failed | Avg Warm (ms) | Avg Cold (ms) | Peak RSS (MB) | Total Time (ms) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `opus_mt` | 100 | 11 | 10 | 0 | 848.2 | 1013.3 | 0.0 | 93963 |
| `indictrans2` | 100 | 11 | 10 | 0 | 1216.1 | 1437.6 | 0.0 | 131195 |

## Failed Cases
- None (0 failed pairs across 121 x 2 evaluations).

## Sample Cross-Language Outputs (Telugu -> All Indic + English)
| Target | OPUS-MT Output | OPUS Route | IndicTrans2 Output | IndicTrans2 Route |
|---|---|---|---|---|
| English | I’m going to attend the meeting tomorrow morning. | direct (opus-mt-dra-en) | I will attend the project meeting tomorrow morning. | direct (indictrans2-indic-en-dist-200M) |
| Hindi | मैं कल सुबह सभा में उपस्थित होने जा रहा हूँ । | pivot (opus-mt-dra-en+opus-mt-en-hi) | मैं कल सुबह परियोजना बैठक में भाग लूंगा। | direct (indictrans2-indic-indic-dist-320M) |
| Tamil | நான் நாளை காலை கூட்டத்துக்குப் போகப் போகிறேன். | pivot (opus-mt-dra-en+opus-mt-en-dra) | நான் நாளை காலை ஒரு திட்டக் கூட்டத்தில் கலந்து கொள்வேன். | direct (indictrans2-indic-indic-dist-320M) |
| Kannada | ನಾಳೆ ಬೆಳಗ್ಗೆ ನಾನು ಕೂಟಕ್ಕೆ ಹಾಜರಾಗಲು ಹೋಗುತ್ತೇನೆ. | pivot (opus-mt-dra-en+opus-mt-en-dra) | ನಾನು ನಾಳೆ ಬೆಳಿಗ್ಗೆ ಪ್ರಾಜೆಕ್ಟ್ ಮೀಟಿಂಗ್ಗೆ ಹಾಜರಾಗುತ್ತೇನೆ. | direct (indictrans2-indic-indic-dist-320M) |
| Malayalam | ഞാൻ നാളെ രാവിലെ യോഗത്തിൽ സംബന്ധിക്കാൻ പോകുകയാണ്‌. | pivot (opus-mt-dra-en+opus-mt-en-dra) | നാളെ രാവിലെ ഞാൻ ഒരു പ്രോജക്ട് മീറ്റിംഗിൽ പങ്കെടുക്കും. | direct (indictrans2-indic-indic-dist-320M) |
