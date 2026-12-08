# Phase 5.9B — Tenglish Protected LLM Correction Design

## Problem Addressed
In Phase 5.9A, `qwen2.5-coder:7b` improved Tenglish WER (`8.7% -> 4.8%`) by fixing English spelling errors (`intergration -> integration`, `pendng -> pending`, `platfoms -> platforms`, `conection -> connection`), **but** corrupted two genuine Telugu Roman tokens into English words (`Mana -> Manchu`, `chese -> cheese`).

## Architecture (`tenglish_protection.py`)
1. **Token Classification**:
   - `PROTECTED_TELUGU_TOKENS`: Known Telugu pronouns, postpositions, particles, connectors, adverbs, and common Telugu verb forms (`mana`, `nenu`, `chese`, `chesi`, `cheyali`, `chestunnanu`, `undi`, `kani`, `lo`, `ki`, etc.).
   - `TELUGU_VERB_SUFFIXES`: Conservative suffix check (`-tunnaanu`, `-tunnanu`, `-taanu`, `-thanu`, `-saanu`, `-yaali`, `-vaali`, etc.).
   - `PROTECTED_TECH_TERMS`: Canonical product/tech terms (`Dwani`, `React`, `Rust`, `Tauri`, `Python`, `API`, `Silero`, `VAD`, `IndicConformer`, `Whisper`, `Windows`, `Android`, `AI`).
2. **Placeholder Masking**:
   - Protected tokens are replaced with `__TE0__`, `__TE1__`, ... before calling `qwen2.5-coder:7b` (`temperature=0.0`, `seed=42`).
   - English words (`intergration`, `pendng`, `platfoms`, `conection`, `rikagnaijeshan`) remain unmasked so Qwen can fix spelling and punctuation.
3. **Post-LLM Validation & Restoration**:
   - Verifies every `__TEk__` placeholder survived intact, restores original tokens, strips no placeholders into user output, and falls back to `rawTranscript` if any placeholder was dropped or altered.
4. **Telugu-Script Policy**:
   - Telugu-script LLM correction remains **disabled** per Phase 5.9A regression (`5.2% -> 13.0%` WER).
