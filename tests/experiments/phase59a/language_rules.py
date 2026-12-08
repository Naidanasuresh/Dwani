from enum import Enum
import re


class LanguageMode(str, Enum):
    ENGLISH = "English"
    TELUGU = "Telugu"
    TENGLISH = "Tenglish"


MAX_INPUT_CHARS = 8000

TELUGU_SCRIPT_RE = re.compile(r"[\u0C00-\u0C7F]")
ASCII_WORD_RE = re.compile(r"[A-Za-z]+")


def validate_input_text(raw_transcript: str) -> str | None:
    if raw_transcript is None or not raw_transcript.strip():
        return "Empty transcript input."
    if len(raw_transcript) > MAX_INPUT_CHARS:
        return f"Transcript exceeds maximum safe length ({len(raw_transcript)} > {MAX_INPUT_CHARS} chars)."
    return None


def validate_correction_output(
    raw_transcript: str,
    candidate: str,
    mode: LanguageMode,
) -> tuple[bool, str]:
    cleaned = candidate.strip()
    if not cleaned:
        return False, "Model returned empty output."

    # Strip accidental wrapping quotes if the model added them when input didn't have them
    if (
        len(cleaned) >= 2
        and cleaned[0] == cleaned[-1]
        and cleaned[0] in ('"', "'")
        and not raw_transcript.strip().startswith(cleaned[0])
    ):
        cleaned = cleaned[1:-1].strip()

    # Guard against prompt leakage or chatty explanations
    lower = cleaned.lower()
    leakage_prefixes = (
        "here is",
        "corrected transcript:",
        "corrected:",
        "output:",
        "sure,",
        "note:",
    )
    if any(lower.startswith(p) for p in leakage_prefixes):
        return False, "Model output included conversational prefix/prompt leakage."

    # Guard against excessive expansion or truncation
    if len(cleaned) > len(raw_transcript) * 1.8 + 40:
        return False, "Model output expanded excessively (possible hallucination)."
    if len(cleaned) * 3 < len(raw_transcript):
        return False, "Model output truncated excessively."

    # Mode-specific script guards
    if mode == LanguageMode.TELUGU:
        if TELUGU_SCRIPT_RE.search(raw_transcript) and not TELUGU_SCRIPT_RE.search(cleaned):
            return False, "Telugu mode output lost Telugu script."
    elif mode == LanguageMode.TENGLISH:
        if not TELUGU_SCRIPT_RE.search(raw_transcript) and TELUGU_SCRIPT_RE.search(cleaned):
            return False, "Tenglish mode output introduced Telugu script into Roman text."
    elif mode == LanguageMode.ENGLISH:
        if not ASCII_WORD_RE.search(cleaned):
            return False, "English mode output lost English text."

    return True, cleaned
