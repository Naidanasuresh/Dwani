# Dwani Phase 5.13 — Recommendation

## Summary

- The Phase 5.12C production vocabulary integration is **verified stable** (`24.05%` WER, `73.88%` English accuracy, `81.25%` Telugu accuracy, `0` false replacements, `771.9 MB` peak RAM, `RTF 0.696`).
- However, **generalization across `TG-BM-07`–`TG-BM-21` cannot be claimed yet** because `0 / 15` new slots have mapped WAV files and manually verified reference transcripts.

---

## Recommended Next Actions (No Production Code Changes)

1. **Map and manually verify the `10` valid unmapped WAVs** recorded on `2026-12-01` (`22:34`–`22:49`) in `%LOCALAPPDATA%\com.dwani.desktop\recordings\` (and discard/re-record the corrupted `rec-1796144559035-7.wav`), updating `tests/experiments/phase510/benchmark_dataset.json` and `recording_checklist.json`.
2. **Record any remaining missing slots** among `TG-BM-07`–`TG-BM-21` (especially **Names and places**, **English-dominant**, **fast**, and **noisy** categories) to reach full `15 / 15` coverage.
3. **Re-run `run_phase513.py` once `TG-BM-07`–`TG-BM-21` are verified** (and evaluate both `DWANI_AUDIO_NORMALIZATION=0` and `DWANI_AUDIO_NORMALIZATION=1`, since `65.1%` of current remaining errors come from the single unnormalized quiet clip `TG-BM-06`).
4. **Collect Vani outputs on the same verified WAVs** to complete the Dwani vs. Vani comparison before planning any acoustic/vocabulary Phase 5.14 changes.
