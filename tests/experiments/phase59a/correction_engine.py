from dataclasses import asdict, dataclass
import json
import time
import urllib.error
import urllib.request

from correction_prompts import get_system_prompt
from language_rules import LanguageMode, validate_correction_output, validate_input_text

DEFAULT_OLLAMA_URL = "http://localhost:11434"
DEFAULT_MODEL_NAME = "qwen2.5-coder:7b"
DEFAULT_TIMEOUT_SECONDS = 30.0


@dataclass
class CorrectionResult:
    rawTranscript: str
    correctedTranscript: str
    languageMode: str
    modelName: str
    processingTimeMs: int
    success: bool
    error: str | None = None

    def to_dict(self) -> dict:
        return asdict(self)


def correct_transcript(
    raw_transcript: str,
    language_mode: LanguageMode,
    model_name: str = DEFAULT_MODEL_NAME,
    ollama_url: str = DEFAULT_OLLAMA_URL,
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
) -> CorrectionResult:
    t0 = time.perf_counter()

    input_err = validate_input_text(raw_transcript)
    if input_err is not None:
        return CorrectionResult(
            rawTranscript=raw_transcript if raw_transcript is not None else "",
            correctedTranscript=raw_transcript if raw_transcript is not None else "",
            languageMode=language_mode.value,
            modelName=model_name,
            processingTimeMs=int((time.perf_counter() - t0) * 1000),
            success=False,
            error=input_err,
        )

    payload = {
        "model": model_name,
        "stream": False,
        "messages": [
            {"role": "system", "content": get_system_prompt(language_mode)},
            {"role": "user", "content": raw_transcript},
        ],
        "options": {
            "temperature": 0.0,
            "seed": 42,
            "top_p": 0.9,
            "num_predict": max(128, min(1024, len(raw_transcript) + 128)),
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
    except urllib.error.HTTPError as err:
        detail = ""
        try:
            detail = err.read().decode("utf-8", errors="ignore")
        except Exception:
            pass
        msg = f"Ollama HTTP {err.code}: {detail or err.reason}"
        if err.code == 404 or "not found" in detail.lower():
            msg = f"Model '{model_name}' not found in Ollama ({detail or err.reason})."
        return CorrectionResult(
            rawTranscript=raw_transcript,
            correctedTranscript=raw_transcript,
            languageMode=language_mode.value,
            modelName=model_name,
            processingTimeMs=int((time.perf_counter() - t0) * 1000),
            success=False,
            error=msg,
        )
    except urllib.error.URLError as err:
        reason = str(err.reason)
        if "timed out" in reason.lower():
            reason = f"Ollama request timed out after {timeout_seconds}s."
        else:
            reason = f"Ollama unavailable at {ollama_url}: {reason}"
        return CorrectionResult(
            rawTranscript=raw_transcript,
            correctedTranscript=raw_transcript,
            languageMode=language_mode.value,
            modelName=model_name,
            processingTimeMs=int((time.perf_counter() - t0) * 1000),
            success=False,
            error=reason,
        )
    except TimeoutError:
        return CorrectionResult(
            rawTranscript=raw_transcript,
            correctedTranscript=raw_transcript,
            languageMode=language_mode.value,
            modelName=model_name,
            processingTimeMs=int((time.perf_counter() - t0) * 1000),
            success=False,
            error=f"Ollama request timed out after {timeout_seconds}s.",
        )
    except Exception as err:
        return CorrectionResult(
            rawTranscript=raw_transcript,
            correctedTranscript=raw_transcript,
            languageMode=language_mode.value,
            modelName=model_name,
            processingTimeMs=int((time.perf_counter() - t0) * 1000),
            success=False,
            error=f"Unexpected Ollama client error: {err}",
        )

    try:
        parsed = json.loads(body)
        candidate = parsed.get("message", {}).get("content", "")
    except Exception as err:
        return CorrectionResult(
            rawTranscript=raw_transcript,
            correctedTranscript=raw_transcript,
            languageMode=language_mode.value,
            modelName=model_name,
            processingTimeMs=int((time.perf_counter() - t0) * 1000),
            success=False,
            error=f"Invalid JSON response from Ollama: {err}",
        )

    ok, checked_or_err = validate_correction_output(raw_transcript, candidate, language_mode)
    if not ok:
        return CorrectionResult(
            rawTranscript=raw_transcript,
            correctedTranscript=raw_transcript,
            languageMode=language_mode.value,
            modelName=model_name,
            processingTimeMs=int((time.perf_counter() - t0) * 1000),
            success=False,
            error=f"Validation rejected model output: {checked_or_err}",
        )

    return CorrectionResult(
        rawTranscript=raw_transcript,
        correctedTranscript=checked_or_err,
        languageMode=language_mode.value,
        modelName=model_name,
        processingTimeMs=int((time.perf_counter() - t0) * 1000),
        success=True,
        error=None,
    )
