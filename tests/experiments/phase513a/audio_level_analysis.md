# Dwani Phase 5.13A — Controlled Audio Normalization Analysis

**Conditions**: Identical production IndicConformer + Phase 5.12C vocabulary + Silero VAD pipeline across all `6` verified Phase 5.10 WAVs (`202.18 s`, `262` reference words), toggling only `DWANI_AUDIO_NORMALIZATION=0` vs `DWANI_AUDIO_NORMALIZATION=1`.

---

## 1. Aggregate Comparison (`TG-BM-01`–`TG-BM-06`)

| Metric | `DWANI_AUDIO_NORMALIZATION=0` | `DWANI_AUDIO_NORMALIZATION=1` | Delta |
| --- | ---: | ---: | ---: |
| **Overall WER** | `24.05%` (`63 / 262`) | **`11.83%`** (`31 / 262`) | **-12.22 pp** (`-32` edits) |
| **Avg CER** | `18.44%` | **`5.98%`** | **-12.46 pp** |
| **Telugu Word Accuracy** | `81.25%` | **`92.97%`** | **+11.72 pp** |
| **English Word Accuracy** | `73.88%` | **`86.57%`** | **+12.69 pp** |
| **Code-Switch Preservation** | `69.05%` | **`80.95%`** | **+11.90 pp** |
| **End-to-End Wall Latency** | `144,035 ms` (`RTF 0.712`) | `149,914 ms` (`RTF 0.741`) | `+5,879 ms` (`+4.1%`) |
| **Total CPU Time** | `289,185 ms` | `303,124 ms` | `+13,939 ms` |
| **Peak RAM** | `770.3 MB` | **`770.1 MB`** | `-0.2 MB` (no overhead) |

---

## 2. Per-Recording Audio Levels, Gain & Accuracy

| ID (`Source`) | Input RMS / Peak (dBFS) | Activated? (Gain) | Output RMS / Peak (dBFS) | `NORM=0` WER / CER | `NORM=1` WER / CER | `NORM=0 → 1` Tel / Eng Acc |
| --- | --- | --- | --- | --- | --- | --- |
| `TG-BM-01` (`AV04`) | `-41.57` / `-20.52` | No (`0.0 dB`) | `-41.7` / `-20.5` | `10.81%` / `2.69%` | `10.81%` / `2.69%` | `91.43%` / `100.0%` → unchanged |
| `TG-BM-02` (`AV05`) | `-40.07` / `-19.31` | No (`0.0 dB`) | `-40.07` / `-19.31` | `12.50%` / `7.56%` | `12.50%` / `7.56%` | `100.0%` / `100.0%` → unchanged |
| `TG-BM-03` (`AV06`) | `-42.79` / `-23.69` | No (`0.0 dB`) | `-42.79` / `-23.69` | `0.00%` / `0.00%` | `0.00%` / `0.00%` | `100.0%` / `100.0%` → unchanged |
| `TG-BM-04` (`AV01`) | `-36.65` / `-13.80` | No (`0.0 dB`) | `-36.7` / `-13.8` | `3.00%` / `1.87%` | `3.00%` / `1.87%` | `97.14%` / `98.46%` → unchanged |
| `TG-BM-05` (`AV02`) | `-40.76` / `-17.64` | No (`0.0 dB`) | `-40.4` / `-17.6` | `21.05%` / `11.59%` | `21.05%` / `11.59%` | `85.00%` / `75.68%` → unchanged |
| **`TG-BM-06` (`AV03`)** | **`-58.74` / `-29.03`** | **Yes (`+24.0 dB`)** | **`-33.9` / `-5.0`** | `89.36%` / `86.94%` | **`21.28%` / `12.17%`** | `15.0% / 7.41%` → **`90.0% / 70.37%`** |

---

## 3. Safety Checks

1. **Normal-volume recordings untouched**: All 5 normal-volume clips (`TG-BM-01`–`TG-BM-05`, input RMS `-36.65` to `-42.79 dBFS`) received **0.0 dB** gain (`skipped_normal_volume` in `[AUDIO-NORM]` logs) and identical transcripts.
2. **Quiet speech (`TG-BM-06`) bounded without clipping**: All 4 Silero VAD segments (`-52.7` to `-64.1 dBFS` RMS, `-29.0` to `-40.1 dBFS` peak) triggered `activated_quiet_speech` at the capped `+24.0 dB` gain, bringing segment peaks to `-5.0` to `-16.1 dBFS` (**0 clipped samples**, safely below `0 dBFS` and `-3.0 dBFS` target).
3. **SNR / noise-floor gate**: Passed `audio_norm::tests` (`skips_constant_low_level_background_noise_by_snr_gate`, `skips_pure_silence_without_amplification`), and all 4 speech segments on `TG-BM-06` cleared the `>= 6.0 dB` SNR gate cleanly.
4. **Original WAV immutability**: `originals_unchanged = True` — SHA-256 hashes of all 6 original WAV files were identical before and after both runs.
