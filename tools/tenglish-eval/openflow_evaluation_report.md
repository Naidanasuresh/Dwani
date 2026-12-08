# OpenFlow-Telugish Independent Evaluation Report (`tools/tenglish-eval/`)

**Repository**: `Johnwick0007/openflow-telugish`  
**License Verified**: `apache-2.0` (declared in `hf_openflow/README.md` YAML frontmatter).  
**Environment**: Isolated Python `3.15.1` venv (`tools/tenglish-eval/.venv`) using `ctranslate2==4.9.1`, `tokenizers==0.23.3`, `huggingface_hub==2.5.0`, `numpy==2.5.5`, `faster-whisper==1.2.1` (`--no-deps`; `av`/`onnxruntime` lack Python 3.15 Windows wheels and were stubbed for `wave`+`numpy` 16 kHz mono PCM decoding).  
**Benchmark Dataset**: All `6` verified Phase 5.10 WAV recordings (`TG-BM-01`–`TG-BM-06`, `202.18 s`, `262` reference words).

---

## 1. Aggregate Comparison vs. IndicConformer (Phase 5.12C + 5.13A)

| System / Model | Size | WER | CER | Telugu Acc | English Acc | Code-Switch Pres | Roman Consist. | Total Time / RTF | Peak RAM |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- | ---: |
| **IndicConformer (`NORM=0`)** | `658 MB` | `24.05%` (`63`) | `18.44%` | `81.25%` | `73.88%` | `69.05%` | `84.68%` | `144.0 s` (`0.712`) | `770.3 MB` |
| **IndicConformer (`NORM=1`)** | `658 MB` | **`11.83%`** (`31`) | **`5.98%`** | **`92.97%`** | **`86.57%`** | **`80.95%`** | **`84.68%`** | `149.9 s` (`0.741`) | `770.1 MB` |
| **`telugish-whisper-small-int8`** | `~237 MB` | `73.28%` (`192`) | `32.39%` | `39.84%` | `19.40%` | `6.35%` | `78.14%` | `28.3 s` (`0.140`) | `543.4 MB` |
| **`telugish-whisper-tiny-int8`** | `~39 MB` | `84.35%` (`221`) | `43.00%` | `21.88%` | `10.45%` | `4.76%` | `50.84%` | `4.8 s` (`0.024`) | `543.4 MB` |
| **`openflow-hybrid-tiny-int8`** *(Telugu script)* | `~37 MB` | `100.00%` (`262`) | `92.72%` | `0.00%` | `0.00%` | `0.00%` | `0.00%` | `30.3 s` (`0.150`) | `543.4 MB` |

---

## 2. Per-Recording WER & Qualitative Findings

| ID (`Source`) | Indic `NORM=0` | Indic `NORM=1` | OpenFlow Small E2E | OpenFlow Tiny E2E | OpenFlow Small Sample Output |
| --- | ---: | ---: | ---: | ---: | --- |
| `TG-BM-01` (`AV04`) | 10.81% | **10.81%** | 56.76% | 81.08% | `Nenu prathi roju udayam 6 gantalaku nadirlechi vyayavam chesthanu...` |
| `TG-BM-02` (`AV05`) | 12.50% | **12.50%** | 62.50% | 81.25% | `Meni ee roju udayam thoraga leesanu alapaharam chesina tharuvatha na computer...` |
| `TG-BM-03` (`AV06`) | 0.00% | **0.00%** | 100.00% | 100.00% | `Nero ni valla aaphis ki velthunnamu.` |
| `TG-BM-04` (`AV01`) | 3.00% | **3.00%** | 79.00% | 88.00% | `Nenu dhvani ane multilingual vayis taping aplikashan develop chesthunnaru...` |
| `TG-BM-05` (`AV02`) | 21.05% | **21.05%** | 78.95% | 80.70% | `Nenu eevalamorning dvani aplikeshan mida varp chesthunnanu...` |
| `TG-BM-06` (`AV03`, quiet) | 89.36% | **21.28%** | 68.09% | 82.98% | `Nenu eevalam morning aaphis ki velli thvari project mida work chesthundam...` |

### Key Observations
1. **Why `telugish-whisper-small-int8` & `tiny-int8` scored poorly**:
   - **English words corrupted into phonetic spellings**: `vayis taping aplikashan`, `varp`, `aplikeshan`, `aaphis` (19.4% English accuracy on Small, 10.45% on Tiny).
   - **Telugu word & grammar corruption**: `Nero ni valla` (`nenu ivaala`), `Meni`, `thoraga leesanu`, `thvari`, `eevalamorning` (compound merge), `chesthunnaru` vs `chestunnaanu` (39.84% Telugu accuracy on Small).
   - **Only advantage**: Very fast CPU inference (`RTF 0.140` / `0.024`) and lower Peak RAM (`543.4 MB`).
2. **`openflow-hybrid-tiny-int8`**:
   - Emits **Telugu Unicode script** directly (like IndicConformer, not Roman Tenglish), plus suffered UTF-8/truncation artifacts (`ేను వివాళ ఆఫీస్ కి వెళ్తున్న`) and semantic corruptions (`ధోని` / `స్వరీ` for `ధ్వని`, `దైప్టింగ్` for `టైపింగ్`).

---

## 3. Recommendation

**REJECT OpenFlow-Telugish for Dwani production integration.**

On Dwani's real verified recordings, **IndicConformer (`NORM=1`)** achieves **11.83% WER** (`92.97%` Telugu, `86.57%` English), outperforming the best OpenFlow-Telugish variant (`telugish-whisper-small-int8` at **73.28% WER**) by **61.45 percentage points**. Keep OpenFlow-Telugish isolated in `tools/tenglish-eval/` and do **not** integrate it into Dwani.
