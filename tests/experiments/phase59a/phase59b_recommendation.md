# Dwani Phase 5.9B — Recommendation

## Decision

**Do NOT integrate LLM Tenglish correction into Dwani's default production pipeline at this stage.**

Keep Phase 5.9B isolated in `tests/experiments/phase59a/`. If an opt-in experimental mode is built later, gate it behind an explicit user toggle (off by default) and pair it with the Phase 5.9A English cleanup path (`9.4% → 1.6%` WER) while keeping pure Telugu script disabled (`5.2% → 13.0%` WER regression).

---

## Rationale

1. **Token protection solved Telugu corruption**:
   - Eliminated `Mana → Manchu` (`TG07`) and `chese → cheese` (`TG10`), with zero placeholder leaks (`__TEk__`).
   - Raised Telugu Roman preservation from `93.0%` → `97.7%` on Suite 1 and from `52.6%` (`30.6%` WER) → `100.0%` (`2.0%` WER) on `REG01`–`REG06`.
   - Eliminated the `rec-1796106495453-6.wav` real-audio regression (`20.0%` → `0.0%` WER).
2. **No net gain on real IndicConformer Tenglish transcripts**:
   - Overall WER on the 4 real Phase 5.6C recordings remained `24.3%` across Raw, 5.9A, and 5.9B.
   - Phonetic Telugu-scripted English errors (`modal`, `aadiyo`) still require deterministic vocabulary mappings or phonetic rules rather than LLM guessing.
3. **Masking side effects & CPU latency**:
   - Masking surrounding Telugu as `__TEk__` caused `qwen2.5-coder:7b` to alter unmasked English verb tense (`TG03`: `develop` → `developed`, `integrate` → `integrated`, `improve` → `improved`) and insert `with` before `kani` (`TG05`).
   - Long real recordings (`rec-1796105265590-3.wav`, `rec-1796105169879-2.wav`) exceeded the `30s` timeout on 100% CPU (`5.1 GB` RAM), averaging `19,736 ms` on Suite 3.

---

## Recommended Next Steps (If Continuing LLM Post-Processing)

1. Add a **post-LLM English verb-tense & word-insertion guard** so unmasked English base verbs and connector boundaries cannot be inflected or inserted around `__TEk__` tokens.
2. **Chunk or sentence-split** long transcripts before LLM inference so segments stay well below the `30s` timeout on CPU.
3. Keep using deterministic `tenglish_vocab.rs` mappings for recurring phonetic loanword errors (`modal`, `aadiyo`), reserving the LLM strictly for opt-in English/short-snippet cleanup.
