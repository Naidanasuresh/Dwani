from dataclasses import dataclass
import re

from correction_engine import DEFAULT_MODEL_NAME, DEFAULT_OLLAMA_URL, CorrectionResult, correct_transcript
from language_rules import LanguageMode, validate_input_text
import json
import time
import urllib.error
import urllib.request

# Curated Telugu Roman pronouns, particles, connectors, adverbs, nouns, and verb forms.
# Intentionally conservative: only tokens that are reliably Telugu in Tenglish contexts.
PROTECTED_TELUGU_TOKENS: set[str] = {
    "nenu", "neenu", "mana", "manam", "naa", "maa", "nuvvu", "meeku", "naaku", "meeru",
    "lo", "ki", "ni", "tho", "to", "gaa", "ga", "loki", "nundi", "nunchi", "meeda", "kosam", "gurinchi",
    "kani", "kaani", "inka", "mariyu", "leka", "leda", "kabatti", "anduke", "alaage",
    "ivaala", "ivala", "eevela", "repu", "ninna", "ipude", "ippudu", "tarvaata", "taruvata", "mundu",
    "ee", "aa", "e", "oka", "konni", "anni", "ento", "ela", "elaa", "ekkada", "epudu", "eppudu",
    "undi", "unna", "unnaa", "unnaanu", "unnam", "unnaamu", "ledu", "ledo", "sare", "konchem", "chala", "chaala",
    "ane", "ani", "anedi", "kotta", "paata", "pedda", "chinna", "manchi", "tvaragaa",
    "chese", "chesi", "chesaanu", "chesanu", "chesta", "chestaa", "chestaanu", "chestunnanu", "chestunanu",
    "chestunnaanu", "chestunnamu", "chestunnaam", "cheyali", "cheyaali", "cheyyali", "cheyyaali",
    "cheyyatam", "cheyagaligi", "cheyagalagaali", "cheddaam", "cheyyi",
    "vel", "velli", "velta", "veltaa", "veltaanu", "velthanu", "veltunnaanu", "veldaam", "vellu",
    "avvaali", "avtundi", "avuthundi", "ayyaaka", "ayinappudu", "ayyaayo", "ivvaali", "ivvali",
    "undakoodadu", "marchipovaddu", "maatlaadaali", "maatlaadinappudu",
    "prati", "roju", "udayam", "madhyaahnam", "saayantram", "aaru", "gantalaku", "nidra", "lechi",
    "vyaayaamam", "alpaahaaram", "koorchuntaanu", "snehitulato", "charchinchi", "mukhyamaina",
    "maarpulu", "nirnayinchukunnaanu", "panini", "poorti", "intiki", "lechaanu", "pani", "praarambhinchaanu",
    "sariggaa", "choodu", "saari", "bayata", "varsham", "padutondi", "teesukoni",
}

TELUGU_VERB_SUFFIXES: tuple[str, ...] = (
    "tunnaanu", "tunnanu", "tunnaamu", "tunnaam", "taanu", "thanu",
    "saanu", "sanu", "yaali", "yali", "vaali", "koodadu", "nappudu",
)

PROTECTED_TECH_TERMS: dict[str, str] = {
    "dwani": "Dwani",
    "react": "React",
    "rust": "Rust",
    "tauri": "Tauri",
    "python": "Python",
    "api": "API",
    "silero": "Silero",
    "vad": "VAD",
    "indicconformer": "IndicConformer",
    "whisper": "Whisper",
    "windows": "Windows",
    "android": "Android",
    "ai": "AI",
}


@dataclass
class ProtectedMask:
    masked_text: str
    placeholders: dict[str, str]
    protected_tokens: list[str]


def classify_token(core_lower: str) -> str:
    if core_lower in PROTECTED_TELUGU_TOKENS:
        return "telugu"
    if any(core_lower.endswith(suf) and len(core_lower) > len(suf) + 2 for suf in TELUGU_VERB_SUFFIXES):
        return "telugu_verb"
    if core_lower in PROTECTED_TECH_TERMS:
        return "tech_term"
    return "unprotected"


def _split_punct(tok: str) -> tuple[str, str, str]:
    s = 0
    while s < len(tok) and not tok[s].isalnum():
        s += 1
    e = len(tok)
    while e > s and not tok[e - 1].isalnum():
        e -= 1
    if s >= e:
        return tok, "", ""
    return tok[:s], tok[s:e], tok[e:]


def mask_protected_tokens(raw_text: str) -> ProtectedMask:
    tokens = raw_text.split()
    masked = []
    placeholders: dict[str, str] = {}
    protected_tokens: list[str] = []
    idx = 0

    for tok in tokens:
        pre, core, suf = _split_punct(tok)
        if not core:
            masked.append(tok)
            continue
        cls = classify_token(core.lower())
        if cls in ("telugu", "telugu_verb", "tech_term"):
            ph = f"__TE{idx}__"
            idx += 1
            restored_val = PROTECTED_TECH_TERMS[core.lower()] if cls == "tech_term" else core
            placeholders[ph] = restored_val
            protected_tokens.append(restored_val)
            masked.append(f"{pre}{ph}{suf}")
        else:
            masked.append(tok)

    return ProtectedMask(
        masked_text=" ".join(masked),
        placeholders=placeholders,
        protected_tokens=protected_tokens,
    )


def unmask_and_validate(masked_candidate: str, mask: ProtectedMask, raw_text: str) -> tuple[bool, str]:
    out = masked_candidate.strip()
    if not out:
        return False, "Empty model output."

    # Verify every placeholder survived intact (no dropped or corrupted Telugu words)
    for ph, original in mask.placeholders.items():
        if ph not in out:
            return False, f"Protected placeholder {ph} ({original}) was dropped or altered."
        out = out.replace(ph, original)

    # Ensure no stray __TE...__ placeholder remains
    if re.search(r"__TE\d+__", out):
        return False, "Unexpected unreplaced placeholder in output."

    # Length sanity guard
    if len(out) > len(raw_text) * 1.8 + 40:
        return False, "Output expanded excessively."
    if len(out) * 3 < len(raw_text):
        return False, "Output truncated excessively."

    return True, out


PROTECTED_TENGLISH_PROMPT = (
    "You are a conservative speech-to-text transcript corrector for Tenglish.\n"
    "Protected Telugu words and technical terms have been replaced with placeholders like __TE0__, __TE1__.\n"
    "Strict rules:\n"
    "1. NEVER delete, translate, reorder, or alter any __TE0__, __TE1__, ... placeholder.\n"
    "2. Fix ONLY obvious spelling mistakes on the remaining English words (e.g., intergration -> integration, pendng -> pending, platfoms -> platforms, conection -> connection).\n"
    "3. Apply punctuation conservatively (e.g., end-of-sentence period or question mark).\n"
    "4. Do NOT invent new words or rewrite grammar around placeholders.\n"
    "5. If an unmasked word is garbled or ambiguous, keep it unchanged.\n"
    "6. Return ONLY the corrected text with all __TE...__ placeholders intact."
)


def correct_tenglish_protected(
    raw_transcript: str,
    model_name: str = DEFAULT_MODEL_NAME,
    ollama_url: str = DEFAULT_OLLAMA_URL,
    timeout_seconds: float = 30.0,
) -> tuple[CorrectionResult, ProtectedMask]:
    t0 = time.perf_counter()
    input_err = validate_input_text(raw_transcript)
    if input_err is not None:
        empty_mask = ProtectedMask(raw_transcript or "", {}, [])
        return (
            CorrectionResult(
                rawTranscript=raw_transcript or "",
                correctedTranscript=raw_transcript or "",
                languageMode=LanguageMode.TENGLISH.value,
                modelName=model_name,
                processingTimeMs=int((time.perf_counter() - t0) * 1000),
                success=False,
                error=input_err,
            ),
            empty_mask,
        )

    mask = mask_protected_tokens(raw_transcript)
    # If every single token is protected, skip LLM call completely (0ms overhead!)
    if all(
        _split_punct(t)[1].startswith("__TE") or not _split_punct(t)[1]
        for t in mask.masked_text.split()
    ):
        return (
            CorrectionResult(
                rawTranscript=raw_transcript,
                correctedTranscript=mask.masked_text if not mask.placeholders else raw_transcript,
                languageMode=LanguageMode.TENGLISH.value,
                modelName=model_name,
                processingTimeMs=int((time.perf_counter() - t0) * 1000),
                success=True,
                error=None,
            ),
            mask,
        )

    payload = {
        "model": model_name,
        "stream": False,
        "messages": [
            {"role": "system", "content": PROTECTED_TENGLISH_PROMPT},
            {"role": "user", "content": mask.masked_text},
        ],
        "options": {
            "temperature": 0.0,
            "seed": 42,
            "top_p": 0.9,
            "num_predict": max(128, min(1024, len(mask.masked_text) + 128)),
        },
    }

    req = urllib.request.Request(
        url=f"{ollama_url.rstrip('/')}/api/chat",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    try:
        with urllib.request.urlopen(req, timeout=timeout_seconds) as resp:
            body = resp.read().decode("utf-8")
        candidate = json.loads(body).get("message", {}).get("content", "")
    except Exception as err:
        return (
            CorrectionResult(
                rawTranscript=raw_transcript,
                correctedTranscript=raw_transcript,
                languageMode=LanguageMode.TENGLISH.value,
                modelName=model_name,
                processingTimeMs=int((time.perf_counter() - t0) * 1000),
                success=False,
                error=f"Ollama error: {err}",
            ),
            mask,
        )

    ok, restored_or_err = unmask_and_validate(candidate, mask, raw_transcript)
    if not ok:
        # Safe fallback to raw transcript when protection check fails
        return (
            CorrectionResult(
                rawTranscript=raw_transcript,
                correctedTranscript=raw_transcript,
                languageMode=LanguageMode.TENGLISH.value,
                modelName=model_name,
                processingTimeMs=int((time.perf_counter() - t0) * 1000),
                success=False,
                error=restored_or_err,
            ),
            mask,
        )

    return (
        CorrectionResult(
            rawTranscript=raw_transcript,
            correctedTranscript=restored_or_err,
            languageMode=LanguageMode.TENGLISH.value,
            modelName=model_name,
            processingTimeMs=int((time.perf_counter() - t0) * 1000),
            success=True,
            error=None,
        ),
        mask,
    )
