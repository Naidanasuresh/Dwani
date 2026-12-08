# Dwani Phase 5.10 — Tenglish Accuracy Benchmark

Isolated benchmark preparation directory for evaluating Dwani's Tenglish ASR accuracy against Vani without modifying production code, ASR routing, or existing Phase 5.8/5.9 experiment artifacts.

## Contents

- `benchmark_dataset.json`: Benchmark manifest containing the 6 verified existing recordings (`AV01`–`AV06`) and 15 structured `pending_recording` slots (`TG-BM-07`–`TG-BM-21`) across all 6 required categories.
- `recording_guide.md`: Step-by-step recording workflow, exact scripts for `TG-BM-07`–`TG-BM-21`, preservation rules, and Dwani vs Vani evaluation workflow.
- `recording_checklist.json`: Per-slot tracking manifest for WAV format, SHA-256, manual transcript verification, and Dwani/Vani evaluation status.
- `evaluate_tenglish.py`: Standalone Python evaluation framework computing WER, CER, Telugu word accuracy, English word accuracy, code-switch preservation, Romanized Telugu consistency, inference latency (ms & RTF), and peak RAM (MB).
- `dwani_vs_vani_template.md`: Side-by-side comparison template for Dwani vs Vani (unpopulated; no fabricated Vani results).
- `dwani_vs_vani_template.csv`: Machine-readable CSV version of the Dwani vs Vani comparison template.
- `phase510_benchmark_report.md`: Coverage audit, existing model weaknesses, missing test cases, and recommended next experiments.

## Usage

Validate dataset schema and verify on-disk audio files (no inference):

```powershell
python tests\experiments\phase510\evaluate_tenglish.py --validate
```

Score a JSON file of `{ "id": "...", "hypothesis": "...", "latency_ms": ..., "peak_ram_mb": ... }` predictions:

```powershell
python tests\experiments\phase510\evaluate_tenglish.py --predictions path\to\preds.json --system "Vani"
```
