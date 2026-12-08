# Dwani Phase 5.10 — Tenglish Recording Guide (`TG-BM-07` through `TG-BM-21`)

> **Strict Integrity Rule**: No recordings for `TG-BM-07`–`TG-BM-21` exist yet. Leave `reference_transcript` in `benchmark_dataset.json` as `null` until each WAV is actually recorded, listened to, and manually verified word-for-word against what was spoken.

---

## 1. Exact Sentence Scripts (15 Pending Slots)

Speak naturally in conversational Telugu-English code-mixing. If you naturally hesitate, repeat, or slightly rephrase a word during recording, **do not discard or re-record** unless clipped/inaudible — instead, record the exact spoken words in `reference_transcript` during manual verification.

### A. Telugu-Dominant Tenglish (`TG-BM-07` – `TG-BM-08`)
| ID | Speed | Audio Quality | Intended Script (Prompt) |
| --- | --- | --- | --- |
| `TG-BM-07` | `normal` | `clean_normal` | `repu madhyaahnam lunch tarvaata mana friends tho coffee ki veldaam` |
| `TG-BM-08` | `fast` | `pending_recording` *(target: `clean_fast`)* | `bayata varsham padutondi kabatti umbrella teesukoni bus stop ki vellu` |

### B. English-Dominant Tenglish (`TG-BM-09` – `TG-BM-11`)
| ID | Speed | Audio Quality | Intended Script (Prompt) |
| --- | --- | --- | --- |
| `TG-BM-09` | `normal` | `clean_normal` | `actually the deployment pipeline failed because cache invalidation sariggaa avvaledu` |
| `TG-BM-10` | `normal` | `clean_normal` | `please check the pull request comments before merging into main branch lekapothe conflicts vastaayi` |
| `TG-BM-11` | `fast` | `pending_recording` *(target: `clean_fast`)* | `I will share the quarterly presentation slides once meeting ayyaaka` |

### C. Balanced Telugu-English (`TG-BM-12` – `TG-BM-14`)
| ID | Speed | Audio Quality | Intended Script (Prompt) |
| --- | --- | --- | --- |
| `TG-BM-12` | `normal` | `clean_normal` | `next week sprint planning lo deadline gurinchi team tho matlaadaali` |
| `TG-BM-13` | `normal` | `clean_normal` | `client presentation kosam slides update chesi manager ki share cheyyi` |
| `TG-BM-14` | `fast` | `pending_recording` *(target: `clean_fast`)* | `ee vaaram weekend lo intlo family tho oka chinna trip plan cheddaam` |

### D. Technical Vocabulary (`TG-BM-15` – `TG-BM-16`)
| ID | Speed | Audio Quality | Intended Script (Prompt) |
| --- | --- | --- | --- |
| `TG-BM-15` | `normal` | `clean_normal` | `Docker container lo environment variables sariggaa configure chesaamo ledo choodu` |
| `TG-BM-16` | `normal` | `clean_normal` | `authentication token expire ayinappudu refresh endpoint call cheyyaali` |

### E. Names and Places (`TG-BM-17` – `TG-BM-19`)
| ID | Speed | Audio Quality | Intended Script (Prompt) |
| --- | --- | --- | --- |
| `TG-BM-17` | `normal` | `clean_normal` | `Suresh and Priya repu Hyderabad nunchi Bengaluru office ki travel chestunnaru` |
| `TG-BM-18` | `normal` | `clean_normal` | `Madhapur lo unna HITEC City metro station daggara Kiran ni kalavaali` |
| `TG-BM-19` | `normal` | `clean_normal` | `Vijayawada nunchi Visakhapatnam velle train booking status confirm ayyinda` |

### F. Natural Conversational Speech — Fast & Noisy (`TG-BM-20` – `TG-BM-21`)
| ID | Speed | Audio Quality | Intended Script (Prompt) |
| --- | --- | --- | --- |
| `TG-BM-20` | `fast` | `pending_recording` *(target: `clean_fast`)* | `nenu ipude ticket close chesaanu nuvvu staging environment lo oka saari verify cheyyi` |
| `TG-BM-21` | `normal` | `noisy` | `call cut chese mundu summary notes anni shared folder lo upload cheyyi` |

---

## 2. Recording Checklist

| Item | Requirement |
| --- | --- |
| **Microphone** | Use the same primary laptop/headset microphone across `TG-BM-07`–`TG-BM-21` (~15–25 cm distance, avoid rubbing or pop bursts). |
| **WAV Format** | **16 kHz, 16-bit signed PCM, Mono (1 channel)** — Dwani (`apps/windows/src-tauri/src/audio.rs`) automatically records in this exact format (`TARGET_SAMPLE_RATE = 16_000`, `TARGET_CHANNELS = 1`, `bits_per_sample = 16`). |
| **Duration** | ~**4 to 12 seconds** per single-sentence slot, including ~0.5 s silence before and after speech so VAD does not clip initial/final syllables. |
| **Audio Quality** | - `clean_normal` / `clean_fast`: Quiet room, normal speaking volume (avoid whisper-quiet `< -45 dBFS` unless intentionally testing quiet audio).<br>- `noisy` (`TG-BM-21`): Natural background noise (e.g., ceiling fan, AC, or ambient room/office chatter) without drowning out speech. |
| **File Naming** | Dwani creates `rec-<millis>-<seq>.wav` in `%LOCALAPPDATA%\com.dwani.desktop\recordings\`. Copy (never move/overwrite) each verified recording into `tests/experiments/phase510/audio/` as `<ID>.wav` (e.g., `TG-BM-07.wav` … `TG-BM-21.wav`) while keeping the original `rec-*.wav` intact. |

---

## 3. How to Preserve Original Recordings

1. **Enable recording retention before launching Dwani**:
   In `apps/windows/src-tauri/src/stt.rs`, Dwani deletes temporary WAVs unless `DWANI_KEEP_RECORDINGS=1` is set.
   ```powershell
   $env:DWANI_KEEP_RECORDINGS = "1"
   $env:DWANI_TENGLISH_INDIC_ENABLED = "1"
   ```
2. **Never edit, normalize, trim, or overwrite** files inside `%LOCALAPPDATA%\com.dwani.desktop\recordings\`.
3. Copy each finished recording into `tests/experiments/phase510/audio/<ID>.wav` and record its **SHA-256 hash**, duration, and original `rec-*.wav` filename in `recording_checklist.json` and `benchmark_dataset.json`.

---

## 4. Step-by-Step Recording Procedure

1. Open PowerShell and set the environment variables in the same shell that launches Dwani:
   ```powershell
   $env:DWANI_KEEP_RECORDINGS = "1"
   $env:DWANI_TENGLISH_INDIC_ENABLED = "1"
   ```
2. Launch the Dwani desktop app from that shell and select **Tenglish** mode.
3. For each slot `TG-BM-07` through `TG-BM-21`:
   - Check the required **speaking speed** (`normal` vs `fast`) and **environment** (`clean` vs `noisy` for `TG-BM-21`).
   - Start recording, wait ~0.5 s, speak the script naturally, wait ~0.5 s, stop recording.
   - Immediately note the newest `rec-*.wav` timestamp in `%LOCALAPPDATA%\com.dwani.desktop\recordings\`.
   - Play back the WAV to verify there is no clipping, truncation, or missing start/end word.
   - Copy (do not delete original) to `tests/experiments/phase510/audio/TG-BM-XX.wav`.
   - Manually transcribe **what was actually spoken** into `reference_transcript` in `benchmark_dataset.json` (leave `null` until verified), compute `telugu_word_count` and `english_word_count`, and change `reference_status` to `"verified_from_audio"`.
4. Run validation after updating `benchmark_dataset.json`:
   ```powershell
   python tests\experiments\phase510\evaluate_tenglish.py --validate
   ```

---

## 5. Safe Workflow to Evaluate the Same Audio in Dwani and Vani

To ensure a fair, apples-to-apples comparison without re-recording:

1. **Use the exact same frozen WAV files** (`TG-BM-01`–`TG-BM-21`) for both systems — never compare separate live microphone takes.
2. **Preserve audio immutability**: Verify SHA-256 hashes of every WAV before and after running Dwani and Vani.
3. **Evaluate Dwani offline/isolated**:
   - Run Dwani's Tenglish pipeline on each WAV (recording wall-clock `latency_ms` and `peak_ram_mb`), saving predictions to `tests/experiments/phase510/results_dwani.json`.
   - Score with:
     ```powershell
     python tests\experiments\phase510\evaluate_tenglish.py --predictions tests\experiments\phase510\results_dwani.json --system "Dwani"
     ```
4. **Evaluate Vani on the identical WAVs**:
   - Feed each identical WAV (`TG-BM-01`–`TG-BM-21`) through Vani (via Vani's audio/file input or virtual audio playback if Vani only accepts mic input, keeping playback gain calibrated and noise-free).
   - Log Vani's raw verbatim output, `latency_ms`, and `peak_ram_mb` (if local) into `tests/experiments/phase510/results_vani.json`.
   - Score with:
     ```powershell
     python tests\experiments\phase510\evaluate_tenglish.py --predictions tests\experiments\phase510\results_vani.json --system "Vani"
     ```
5. **Populate `dwani_vs_vani_template.csv` and `dwani_vs_vani_template.md`** using only the measured outputs from `evaluate_tenglish.py`.
