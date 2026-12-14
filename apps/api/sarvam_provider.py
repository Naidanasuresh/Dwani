"""Server-side adapter for Sarvam Saaras v4 REST speech-to-text.

Provider credentials stay on the API server. Audio is sent directly from
request memory to Sarvam and is never written to Dwani's persistent storage.
"""
from __future__ import annotations

import math
import os
import time
import wave
from dataclasses import dataclass
from io import BytesIO
from typing import Any

import httpx

SARVAM_STT_ENDPOINT = "https://api.sarvam.ai/speech-to-text"
SARVAM_TRANSLITERATE_ENDPOINT = "https://api.sarvam.ai/transliterate"
SARVAM_TEXT_LID_ENDPOINT = "https://api.sarvam.ai/text-lid"
SARVAM_MODEL = "saaras:v4"
MAX_AUDIO_DURATION_MS = 30_000
SUPPORTED_OUTPUT_MODES = {"transcribe", "translate", "translit", "codemix", "verbatim"}

_LANGUAGE_CODES = {
    "as-in", "bn-in", "brx-in", "doi-in", "en-in", "gu-in", "hi-in",
    "kn-in", "kok-in", "ks-in", "mai-in", "ml-in", "mni-in", "mr-in",
    "ne-in", "od-in", "pa-in", "sa-in", "sat-in", "sd-in", "ta-in",
    "te-in", "ur-in",
}
_CODE_MIXED_MODES = {
    "tenglish": ("te-IN", "translit"),
    "hinglish": ("hi-IN", "translit"),
    "tamlish": ("ta-IN", "translit"),
    "tanglish": ("ta-IN", "translit"),
    "tamilish": ("ta-IN", "translit"),
    "kanglish": ("kn-IN", "translit"),
    "manglish": ("ml-IN", "translit"),
    "malayamish": ("ml-IN", "translit"),
}


class SarvamProviderError(Exception):
    def __init__(self, code: str, message: str, status_code: int = 503) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


@dataclass(frozen=True)
class AudioMetadata:
    duration_ms: int
    sample_rate: int
    channels: int


@dataclass(frozen=True)
class SarvamTranscript:
    transcript: str
    language_code: str | None
    language_probability: float | None
    provider_request_id: str | None
    credits_balance: str | None = None
    sarvam_api_latency_ms: int | None = None


class SarvamBudgetExceededError(SarvamProviderError):
    def __init__(self, estimated_total_inr: float, budget_inr: float) -> None:
        super().__init__(
            "SARVAM_EVAL_BUDGET_EXCEEDED",
            f"Evaluation budget guard stopped request: estimated {estimated_total_inr:.4f} INR exceeds limit {budget_inr:.4f} INR.",
            402,
        )


class SarvamBudgetGuard:
    """Tracks estimated INR spend for Sarvam API evaluation calls and halts before exceeding budget."""

    ASR_INR_PER_MIN = 0.49
    TEXT_INR_PER_1K_CHARS = 2.00
    LID_INR_PER_1K_CHARS = 0.35

    def __init__(self, budget_inr: float = 5.0) -> None:
        self.budget_inr = max(0.0, float(budget_inr))
        self.spent_inr = 0.0
        self.operations = 0

    def reserve_asr(self, duration_ms: int) -> float:
        cost = (max(1, duration_ms) / 60_000.0) * self.ASR_INR_PER_MIN
        return self._reserve(cost)

    def reserve_text(self, char_count: int, *, is_lid: bool = False) -> float:
        rate = self.LID_INR_PER_1K_CHARS if is_lid else self.TEXT_INR_PER_1K_CHARS
        cost = (max(1, char_count) / 1000.0) * rate
        return self._reserve(cost)

    def _reserve(self, cost: float) -> float:
        if self.spent_inr + cost > self.budget_inr:
            raise SarvamBudgetExceededError(self.spent_inr + cost, self.budget_inr)
        self.spent_inr += cost
        self.operations += 1
        return cost


def inspect_wav(audio: bytes) -> AudioMetadata:
    if not audio:
        raise ValueError("The audio file is empty.")
    try:
        with wave.open(BytesIO(audio), "rb") as wav:
            if wav.getcomptype() != "NONE":
                raise ValueError("Only uncompressed PCM WAV audio is supported.")
            frames = wav.getnframes()
            sample_rate = wav.getframerate()
            channels = wav.getnchannels()
            if frames <= 0 or sample_rate <= 0 or channels not in (1, 2):
                raise ValueError("The WAV audio header is invalid.")
            duration_ms = round(frames * 1000 / sample_rate)
    except (wave.Error, EOFError) as exc:
        raise ValueError("The uploaded file is not a valid PCM WAV recording.") from exc

    if duration_ms <= 0:
        raise ValueError("The audio recording has no usable duration.")
    if duration_ms > MAX_AUDIO_DURATION_MS:
        raise ValueError("Sarvam REST transcription supports recordings up to 30 seconds.")
    return AudioMetadata(duration_ms, sample_rate, channels)


def resolve_sarvam_options(language: str, output_mode: str | None = None) -> tuple[str, str]:
    normalized = language.strip().lower()
    default_mode = "transcribe"

    if normalized in {"auto", "unknown"}:
        language_code = "unknown"
    elif normalized in _CODE_MIXED_MODES:
        language_code, default_mode = _CODE_MIXED_MODES[normalized]
    elif normalized in {"en", "en-us", "en-gb"}:
        language_code = "en-IN"
    else:
        language_parts = normalized.split("-", 1)
        language_code = (
            f"{language_parts[0].lower()}-{language_parts[1].upper()}"
            if len(language_parts) == 2
            else normalized
        )
        if language_code.lower() not in _LANGUAGE_CODES:
            raise ValueError("The selected language is not supported by the configured speech provider.")

    mode = (output_mode or default_mode).strip().lower()
    if mode not in SUPPORTED_OUTPUT_MODES:
        raise ValueError("The requested speech output mode is not supported.")
    return language_code, mode


class SarvamProvider:
    async def transcribe(
        self,
        client: httpx.AsyncClient,
        audio: bytes,
        language_code: str,
        output_mode: str,
    ) -> SarvamTranscript:
        api_key = os.getenv("SARVAM_API_KEY", "").strip()
        if not api_key:
            raise SarvamProviderError(
                "SARVAM_NOT_CONFIGURED",
                "The cloud speech provider is not configured.",
                503,
            )

        api_started = time.perf_counter()
        try:
            response = await client.post(
                SARVAM_STT_ENDPOINT,
                headers={"api-subscription-key": api_key},
                data={
                    "model": SARVAM_MODEL,
                    "language_code": language_code,
                    "mode": output_mode,
                },
                files={"file": ("recording.wav", audio, "audio/wav")},
            )
        except httpx.TimeoutException:
            raise SarvamProviderError(
                "ASR_PROVIDER_TIMEOUT",
                "The speech provider timed out. Please try again.",
                503,
            ) from None
        except httpx.RequestError:
            raise SarvamProviderError(
                "ASR_PROVIDER_UNAVAILABLE",
                "The speech provider is temporarily unavailable.",
                503,
            ) from None
        sarvam_api_latency_ms = int((time.perf_counter() - api_started) * 1000)

        if response.status_code in (401, 403):
            raise SarvamProviderError(
                "ASR_PROVIDER_CREDENTIALS",
                "The server-side speech provider credentials were rejected.",
                503,
            )
        if response.status_code == 429:
            raise SarvamProviderError(
                "ASR_PROVIDER_RATE_LIMITED",
                "The speech provider rate limit was reached. Please retry shortly.",
                503,
            )
        if response.status_code == 402:
            raise SarvamProviderError(
                "ASR_PROVIDER_QUOTA_EXHAUSTED",
                "The server-side speech provider has insufficient credits.",
                503,
            )
        if response.status_code == 413:
            raise SarvamProviderError(
                "ASR_PROVIDER_REJECTED_AUDIO",
                "The speech provider rejected the audio size or duration.",
                413,
            )
        if response.status_code >= 500:
            raise SarvamProviderError(
                "ASR_PROVIDER_UNAVAILABLE",
                "The speech provider is temporarily unavailable.",
                503,
            )
        if response.status_code >= 400:
            raise SarvamProviderError(
                "ASR_PROVIDER_REJECTED_AUDIO",
                "The speech provider rejected the audio request.",
                400,
            )

        try:
            payload: dict[str, Any] = response.json()
        except ValueError:
            raise SarvamProviderError(
                "ASR_PROVIDER_INVALID_RESPONSE",
                "The speech provider returned an invalid response.",
                503,
            ) from None

        transcript = payload.get("transcript")
        if not isinstance(transcript, str):
            raise SarvamProviderError(
                "ASR_PROVIDER_INVALID_RESPONSE",
                "The speech provider response did not contain a transcript.",
                503,
            )
        if not transcript.strip():
            raise SarvamProviderError(
                "ASR_PROVIDER_EMPTY_TRANSCRIPT",
                "The speech provider returned an empty transcript.",
                503,
            )

        detected_language = payload.get("language_code")
        if detected_language is not None and not isinstance(detected_language, str):
            detected_language = None

        probability = payload.get("language_probability")
        if probability is not None:
            try:
                probability = float(probability)
            except (TypeError, ValueError):
                probability = None
            if probability is not None and (
                not math.isfinite(probability) or not 0.0 <= probability <= 1.0
            ):
                probability = None

        provider_request_id = payload.get("request_id")
        if not isinstance(provider_request_id, str):
            provider_request_id = None

        credits_balance = response.headers.get("x-credits-balance")

        return SarvamTranscript(
            transcript=transcript.strip(),
            language_code=detected_language,
            language_probability=probability,
            provider_request_id=provider_request_id,
            credits_balance=credits_balance,
            sarvam_api_latency_ms=sarvam_api_latency_ms,
        )

    async def transliterate(
        self,
        client: httpx.AsyncClient,
        input_text: str,
        source_language_code: str,
        target_language_code: str,
    ) -> dict[str, Any]:
        api_key = os.getenv("SARVAM_API_KEY", "").strip()
        if not api_key:
            raise SarvamProviderError("SARVAM_NOT_CONFIGURED", "The cloud speech provider is not configured.", 503)
        try:
            response = await client.post(
                SARVAM_TRANSLITERATE_ENDPOINT,
                headers={"api-subscription-key": api_key},
                json={
                    "input": input_text,
                    "source_language_code": source_language_code,
                    "target_language_code": target_language_code,
                },
            )
        except httpx.TimeoutException:
            raise SarvamProviderError("SARVAM_TIMEOUT", "Sarvam transliteration timed out.", 503) from None
        except httpx.RequestError:
            raise SarvamProviderError("SARVAM_UNAVAILABLE", "Sarvam transliteration is unavailable.", 503) from None
        if response.status_code in (401, 403):
            raise SarvamProviderError("SARVAM_CREDENTIALS_REJECTED", "Sarvam credentials were rejected.", 503)
        if response.status_code == 402:
            raise SarvamProviderError("SARVAM_QUOTA_EXHAUSTED", "Sarvam credits exhausted.", 503)
        if response.status_code == 429:
            raise SarvamProviderError("SARVAM_RATE_LIMITED", "Sarvam rate limit reached.", 503)
        if response.status_code >= 400:
            raise SarvamProviderError("SARVAM_BAD_REQUEST", f"Sarvam transliteration rejected (HTTP {response.status_code}).", 400 if response.status_code < 500 else 503)
        data = response.json()
        data["_credits_balance"] = response.headers.get("x-credits-balance")
        return data

    async def identify_language(
        self,
        client: httpx.AsyncClient,
        input_text: str,
    ) -> dict[str, Any]:
        api_key = os.getenv("SARVAM_API_KEY", "").strip()
        if not api_key:
            raise SarvamProviderError("SARVAM_NOT_CONFIGURED", "The cloud speech provider is not configured.", 503)
        try:
            response = await client.post(
                SARVAM_TEXT_LID_ENDPOINT,
                headers={"api-subscription-key": api_key},
                json={"input": input_text},
            )
        except httpx.TimeoutException:
            raise SarvamProviderError("SARVAM_TIMEOUT", "Sarvam language ID timed out.", 503) from None
        except httpx.RequestError:
            raise SarvamProviderError("SARVAM_UNAVAILABLE", "Sarvam language ID is unavailable.", 503) from None
        if response.status_code in (401, 403):
            raise SarvamProviderError("SARVAM_CREDENTIALS_REJECTED", "Sarvam credentials were rejected.", 503)
        if response.status_code == 402:
            raise SarvamProviderError("SARVAM_QUOTA_EXHAUSTED", "Sarvam credits exhausted.", 503)
        if response.status_code == 429:
            raise SarvamProviderError("SARVAM_RATE_LIMITED", "Sarvam rate limit reached.", 503)
        if response.status_code >= 400:
            raise SarvamProviderError("SARVAM_BAD_REQUEST", f"Sarvam language ID rejected (HTTP {response.status_code}).", 400 if response.status_code < 500 else 503)
        data = response.json()
        data["_credits_balance"] = response.headers.get("x-credits-balance")
        return data
