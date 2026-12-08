# Phase 5.8E — Dual-ASR Feasibility Recommendation

## Direct Answers to the 9 Evaluation Questions

1. **Does Whisper recover English words better?**  
   Only in isolated spots (`React, Rust, Tauri` in `AV02`, and unnormalized quiet audio in `AV03`). Overall across the 6 recordings, Whisper's English token accuracy was **lower** than IndicConformer + Phase 5.6B vocabulary restoration (**41.8% vs 66.4%**) because Whisper dropped 90% of `AV01`.
2. **Does Whisper damage Telugu recognition?**  
   **Yes, severely.** Whisper achieved only **6.2% Telugu token accuracy** (`79.8%` overall WER) and actively translated Telugu sentences into English (`AV02`) or mangled Telugu phonetics (`AV04`–`AV06`).
3. **Does IndicConformer preserve Telugu better?**  
   **Yes.** IndicConformer achieved **81.2% Telugu token accuracy** (and **97.1%–100%** on normal-volume recordings `AV01`, `AV05`, `AV06`).
4. **Can both outputs be aligned reliably?**  
   **No.** Neither CLI provides word timestamps in its production invocation, and Whisper's tendency to translate Telugu clauses into English or drop long segments breaks sequence alignment.
5. **Which fusion strategy performs best?**  
   **None beat IndicConformer alone.** Strategy A (`29.0%` WER), Strategy B (`31.3%`), and Strategy C (`31.3%`) all performed **worse** than IndicConformer alone (**27.9% WER**) due to Whisper-induced Telugu corruptions.
6. **What is the additional latency?**  
   On `AV02` (39.65s), Dual-ASR adds **+18.7 s** sequentially (`83.1 s` total) or **46.9 s** in parallel.
7. **What is the additional RAM usage?**  
   Sequential peaks at **976.3 MB** (+207 MB over IndicConformer); parallel spikes to **1,745.3 MB** (+976 MB).
8. **Is dual-ASR suitable for this laptop?**  
   **No.** On a 16 GB Intel Core i5 CPU laptop without a GPU, running both models adds heavy latency/RAM overhead while degrading accuracy.
9. **Should dual-ASR become the future production Tenglish architecture?**  
   **No — REJECT Dual-ASR (IndicConformer + Whisper Small) fusion.**

## Recommended Production Path Instead
1. **Default-enable IndicConformer Tenglish** (`DWANI_TENGLISH_INDIC_ENABLED=1` default, per Phase 5.8A).
2. **Default-enable bounded audio normalization** (`DWANI_AUDIO_NORMALIZATION=1` default, per Phase 5.7D, which already lowers `AV03` from `89.4%` to **21.3% WER**).
3. **Expand `tenglish_vocab.rs`** with remaining high-frequency technical words (`computer`, `model`, `accuracy`, `technical`, `React`, `Rust`, `Tauri`, `test`, `mixed`, `output`) rather than running Whisper in parallel.
