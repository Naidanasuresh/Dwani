# Dwani Phase 5.9A — LLM Intelligent Text Correction Prototype

Isolated Python prototype evaluating local `qwen2.5-coder:7b` via Ollama (`http://localhost:11434`) for post-ASR transcript correction in **English**, **Telugu**, and **Tenglish**.

## Prerequisites
- Windows 11 with PowerShell 5.1+
- Python 3.10+ (uses standard library only; no `pip install` needed)
- Local Ollama (`0.40.19`) running at `http://localhost:11434` with `qwen2.5-coder:7b` installed

## Files
- `language_rules.py` — `LanguageMode` enum, input bounds, script/anti-hallucination output validators.
- `correction_prompts.py` — mode-specific system prompts (`English`, `Telugu`, `Tenglish`).
- `correction_engine.py` — `CorrectionResult` + local Ollama `/api/chat` client (`temperature=0.0`, `seed=42`).
- `test_cases.json` — 30 manually reviewed test cases (10 English, 10 Telugu, 10 Tenglish).
- `benchmark.py` — runs all 30 cases, safety/reliability tests, and 3x consistency check.
- `results.json` — raw benchmark outputs and metrics.
- `evaluation_report.md` — quantitative analysis and answers to all 10 evaluation questions.

## How to Run (Windows PowerShell)
```powershell
# 1. Verify Ollama and model
ollama --version
ollama list

# 2. Run the 30-case benchmark + safety suite
python tests/experiments/phase59a/benchmark.py
```
