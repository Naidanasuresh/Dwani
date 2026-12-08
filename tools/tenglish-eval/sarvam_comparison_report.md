# Dwani Phase 6.1A — Sarvam Saaras v4 vs. OpenFlow-Telugish Comparison Report

**Evaluation Scope**:
- **Recordings**: `3` live microphone recordings from `tools/tenglish-eval/realtime/` (`15.59 s` total, `16,000 Hz, 16-bit, Mono`, quiet `-46.05` to `-54.70 dBFS` RMS).
- **Sarvam Config**: `model="saaras:v4"`, `language_code="te-IN"`, `mode="translit"` (results from `tools/tenglish-eval/sarvam_results.json`; zero additional API calls made).
- **OpenFlow Config**: `telugish-whisper-small-int8` and `telugish-whisper-tiny-int8` (`tools/tenglish-eval/realtime/realtime_session_report.json`).
- **WER / CER Status**: **Not calculated (`N/A`)** — no manually confirmed reference transcripts exist for these 3 realtime recordings, and none were fabricated.

---

## 1. Side-by-Side Transcript & Latency Comparison

| # | Audio File (Duration / RMS) | System | Latency | Raw Transcript |
| ---: | --- | --- | ---: | --- |
| **1** | `utterance_20261202_125413_01.wav`<br>(`5.96 s`, `-49.57 dBFS`) | **Sarvam `saaras:v4`** | `3,411.3 ms` | `Hello mama, ippudu movie veldam.` |
| | | **OpenFlow Small INT8** | `2,251.0 ms` | `Hello mamma, ippudu movie velladamu.` |
| | | **OpenFlow Tiny INT8** | `390.6 ms` | `Thalu mamma eppu mugi vellava` |
| **2** | `utterance_20261202_125433_02.wav`<br>(`4.28 s`, `-54.70 dBFS`) | **Sarvam `saaras:v4`** | `1,102.3 ms` | `Hello mama, repu movieku podama?` |
| | | **OpenFlow Small INT8** | `2,265.8 ms` | `Hello mama daveku movie kippudama` |
| | | **OpenFlow Tiny INT8** | `419.6 ms` | `Thelamama devalu mugu mugu mugu mugu` |
| **3** | `utterance_20261202_125534_03.wav`<br>(`5.35 s`, `-46.05 dBFS`) | **Sarvam `saaras:v4`** | `918.6 ms` | `Repu madhyahnam biryani thini cinemaki veldhama?` |
| | | **OpenFlow Small INT8** | `2,320.9 ms` | `Rebhu madhya hana biriyanik dini sinima veladama.` |
| | | **OpenFlow Tiny INT8** | `379.7 ms` | `vebha madhya haram gri aneka thini sinima grajama` |

*(Sarvam request IDs: `20261202_60082dd5-955d-497b-ab2a-fdce3a50c810`, `20261202_58e3e698-0ff7-405f-8cdf-49f95952eee8`, `20261202_1f75a6a0-b912-4245-be42-c2bf71232020`.)*

---

## 2. Qualitative Comparison

1. **Overall Intelligibility & Quiet-Audio Robustness**:
   - **Sarvam `saaras:v4`** produced clean, natural, grammatically coherent WhatsApp-style Tenglish across all 3 quiet (`-46` to `-55 dBFS`) recordings, including accurate question-mark punctuation (`podama?`, `veldhama?`) and zero repetition loops.
   - **OpenFlow Small INT8** understood `#1` reasonably well (`mamma`, `velladamu`), degraded noticeably on `#2` (`daveku movie kippudama`), and mangled `#3` (`Rebhu madhya hana biriyanik dini sinima veladama.`).
   - **OpenFlow Tiny INT8** broke down on all 3 quiet takes (`Thalu mamma eppu mugi vellava`, `mugu mugu mugu mugu`, `gri aneka thini sinima grajama`).
2. **Latency**:
   - **Sarvam `saaras:v4`**: `918.6 ms` – `3,411.3 ms` (`avg 1,810.7 ms`, includes HTTP network round-trip).
   - **OpenFlow Small INT8**: `2,251.0 ms` – `2,320.9 ms` (`avg 2,279.2 ms`, local CPU).
   - **OpenFlow Tiny INT8**: `379.7 ms` – `419.6 ms` (`avg 396.6 ms`, local CPU).

---

## 3. Roman Telugu Spelling Inconsistencies & English Preservation Issues

### Sarvam `saaras:v4`
- **Roman Telugu consistency**: Minor aspiration variation across utterances (`veldam` in `#1` vs `veldhama` in `#3`, `madhyahnam` / `thini` using `dh`/`th` while `veldam` uses `d`).
- **English preservation & suffix attachment**: English words (`Hello`, `movie`, `biryani`, `cinema`) were preserved accurately in Latin spelling, though Telugu case suffixes attached directly to English stems without spaces (`movieku`, `cinemaki`) — natural in casual WhatsApp Tenglish, though differing from Dwani's space-separated convention (`movie ku`, `cinema ki`).
- **Possible omitted particle in `#1`**: `movie veldam` vs `movie ki veldam` (cannot confirm without a manually verified reference transcript).

### OpenFlow Small & Tiny INT8
- **English preservation failures**: Small turned `biryani` → `biriyanik` and `cinema` → `sinima`; Tiny turned `movie` → `mugi`/`mugu` and `cinema` → `sinima`.
- **Roman Telugu corruption**: Small produced `Rebhu madhya hana` (`Repu madhyahnam`), `daveku ... kippudama` (`repu ... podama?`), and `mamma` (`mama`). Tiny produced severe phonetic drift and a 4× repetition hallucination (`mugu mugu mugu mugu`).

---

## 4. Next Step (Optional)
If you want exact WER/CER numbers for these 3 clips, reply with your manually confirmed spoken transcripts for `01`, `02`, and `03` and I can compute WER/CER locally against the already-saved `sarvam_results.json` and `realtime_session_report.json` with zero additional API calls.
