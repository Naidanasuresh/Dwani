# Phase 5.13A — Manual Real-World Follow-Up Test (`manual_examples`)

> **Status**: Waiting for the 5 Tenglish sentences, user-recorded normal/quiet WAV files (`DWANI_KEEP_RECORDINGS=1`), and manually verified spoken transcripts. No audio or results have been fabricated.

## Workflow

1. Set `$env:DWANI_KEEP_RECORDINGS = "1"` and `$env:DWANI_TENGLISH_INDIC_ENABLED = "1"` before launching Dwani.
2. Record each of the 5 sentences at **normal** volume and **quiet** volume (keeping all original `rec-*.wav` files intact).
3. Populate `tests/experiments/phase513a/manual_examples/manifest_template.json` with each `wav_path`, `volume_condition` (`normal` / `quiet`), and manually verified `verified_transcript`.
4. Run:
   ```powershell
   python tests\experiments\phase513a\manual_examples\run_manual_examples.py
   ```
   This runs every WAV under `DWANI_AUDIO_NORMALIZATION=0` and `DWANI_AUDIO_NORMALIZATION=1` and records Audio RMS/peak, applied gain, raw Telugu ASR output, transliteration output, vocabulary restoration output, final output, WER/CER, latency, and peak RAM.
