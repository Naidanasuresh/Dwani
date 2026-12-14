"""Authoritative multilingual translation service for Dwani Cloud API.

Provides a replaceable provider abstraction (Sarvam Mayura or OpenAI-compatible
LLM gateway) behind one shared service. Credentials stay server-side and text
is never logged or persisted.
"""
from __future__ import annotations

import asyncio
from collections import OrderedDict
import contextvars
import gc
import os
import re
import threading
import time
from typing import Any, Protocol

import httpx
from pydantic import BaseModel, Field, model_validator

from indic_romanizer import VARIANT_BASE_LANGUAGE, transliterate_indic_to_roman
from romanized_indic_engine import (
    detect_romanized_variant,
    normalize_romanized_to_native,
)
from tenglish_engine import detect_tenglish, process_tenglish

SUPPORTED_TRANSLATION_TARGETS: dict[str, str] = {
    "en": "English",
    "en-us": "English",
    "en-gb": "English",
    "en-in": "English",
    "english": "English",
    "te": "Telugu",
    "te-in": "Telugu",
    "telugu": "Telugu",
    "hi": "Hindi",
    "hi-in": "Hindi",
    "hindi": "Hindi",
    "kn": "Kannada",
    "kn-in": "Kannada",
    "kannada": "Kannada",
    "ta": "Tamil",
    "ta-in": "Tamil",
    "tamil": "Tamil",
    "ml": "Malayalam",
    "ml-in": "Malayalam",
    "malayalam": "Malayalam",
    "tenglish": "Tenglish",
    "hinglish": "Hinglish",
    "tamlish": "Tanglish",
    "tanglish": "Tanglish",
    "tamilish": "Tanglish",
    "kanglish": "Kanglish",
    "manglish": "Malayamish",
    "malayamish": "Malayamish",
}

SUPPORTED_CODE_MIXED_SOURCES: dict[str, str] = {
    "tenglish": "Tenglish (Telugu-English code-mixed speech)",
    "hinglish": "Hinglish (Hindi-English code-mixed speech)",
    "tamlish": "Tanglish (Tamil-English code-mixed speech)",
    "tanglish": "Tanglish (Tamil-English code-mixed speech)",
    "tamilish": "Tanglish (Tamil-English code-mixed speech)",
    "kanglish": "Kanglish (Kannada-English code-mixed speech)",
    "manglish": "Malayamish (Malayalam-English code-mixed speech)",
    "malayamish": "Malayamish (Malayalam-English code-mixed speech)",
}

_SARVAM_LANG_CODES: dict[str, str] = {
    "English": "en-IN",
    "Telugu": "te-IN",
    "Hindi": "hi-IN",
    "Kannada": "kn-IN",
    "Tamil": "ta-IN",
    "Malayalam": "ml-IN",
    "tenglish": "te-IN",
    "hinglish": "hi-IN",
    "tamlish": "ta-IN",
    "tanglish": "ta-IN",
    "tamilish": "ta-IN",
    "kanglish": "kn-IN",
    "manglish": "ml-IN",
    "malayamish": "ml-IN",
    "auto": "auto",
}


def is_sarvam_only_mode() -> bool:
    return os.getenv("DWANI_SARVAM_ONLY_EVAL", "0").strip() == "1"

ALLOWED_TRANSLATION_MODES = {
    "formal",
    "modern-colloquial",
    "classic-colloquial",
    "code-mixed",
}


def normalize_target_language(raw: str | None) -> str | None:
    if raw is None:
        return None
    key = raw.strip().lower()
    if not key:
        return None
    return SUPPORTED_TRANSLATION_TARGETS.get(key)


def normalize_source_language(raw: str | None) -> str | None:
    if raw is None:
        return "auto"
    key = raw.strip().lower()
    if not key or key in {"auto", "auto detect", "unknown"}:
        return "auto"
    if key in SUPPORTED_CODE_MIXED_SOURCES:
        if key == "tamlish":
            return "tanglish"
        if key == "manglish":
            return "malayamish"
        return key
    if key in SUPPORTED_TRANSLATION_TARGETS:
        return SUPPORTED_TRANSLATION_TARGETS[key]
    return None


def describe_source_language(raw: str | None) -> str:
    norm = normalize_source_language(raw)
    if norm is None:
        return (raw or "").strip() or "the detected source language"
    if norm == "auto":
        return "the detected source language (including pure or code-mixed Indian-English speech)"
    if norm in SUPPORTED_CODE_MIXED_SOURCES:
        return SUPPORTED_CODE_MIXED_SOURCES[norm]
    return norm


class TranslationProviderError(RuntimeError):
    def __init__(self, code: str, message: str, status_code: int = 503) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


class TranslateRequest(BaseModel):
    text: str = Field(min_length=1, max_length=5000)
    source_language: str | None = Field(default="auto", max_length=32)
    target_language: str = Field(min_length=1, max_length=32)
    target_script: str | None = Field(default=None, max_length=24)
    translation_mode: str | None = Field(default="formal", max_length=32)
    custom_terms: list[str] | None = Field(default=None, max_length=100)

    @model_validator(mode="after")
    def validate_translation_fields(self):
        if not self.text.strip():
            raise ValueError("Text must not be blank.")
        norm_source = normalize_source_language(self.source_language)
        if norm_source is None:
            raise ValueError(
                f"Unsupported source_language '{(self.source_language or '').strip()}'. "
                "Supported languages: English, Telugu, Hindi, Kannada, Tamil, Malayalam, "
                "Tenglish, Hinglish, Tanglish, Kanglish, Manglish, or auto."
            )
        norm_target = normalize_target_language(self.target_language)
        if not norm_target:
            raise ValueError(
                f"Unsupported target_language '{self.target_language.strip()}'. "
                "Supported target languages: English, Telugu, Hindi, Kannada, Tamil, Malayalam."
            )
        if norm_source != "auto" and norm_source == norm_target and not (self.target_script or "").strip():
            raise ValueError(
                f"source_language and target_language cannot both be {norm_target}."
            )
        mode = (self.translation_mode or "modern-colloquial").strip().lower()
        if mode not in ALLOWED_TRANSLATION_MODES:
            raise ValueError(
                "Unsupported translation_mode. Choose formal, modern-colloquial, classic-colloquial, or code-mixed."
            )
        self.source_language = norm_source
        self.target_language = norm_target
        self.translation_mode = mode
        return self


class TranslateResponse(BaseModel):
    translated_text: str
    source_language: str
    target_language: str
    provider: str
    model: str
    route: str | None = None
    route_type: str | None = None
    intermediate_language: str | None = None
    stage_models: list[str] | None = None
    stage_latencies_ms: dict[str, int] | None = None
    validation_status: str | None = None
    processing_duration_ms: int
    request_id: str


class TranslationProvider(Protocol):
    provider_name: str

    def is_configured(self) -> bool: ...

    async def translate(
        self, client: httpx.AsyncClient, request: TranslateRequest
    ) -> tuple[str, str]: ...


_INDIC_RUN_RE = re.compile(r"[\u0900-\u0963\u0966-\u0D7F]+(?:\s+[\u0900-\u0963\u0966-\u0D7F]+)*")

# Clear Telugu-script renderings of English loanwords that should stay in English
# rather than being phonetically transliterated (e.g. ఆఫీస్ -> aaphees).
_TELUGU_LOANWORD_REPLACEMENTS: tuple[tuple[str, str], ...] = (
    ("కాలేజీకి", "college ki"),
    ("కాలేజీలో", "college lo"),
    ("కాలేజీ", "college"),
    ("కాలేజ్", "college"),
    ("ఆఫీసుకు", "office ku"),
    ("ఆఫీసుకి", "office ki"),
    ("ఆఫీసులో", "office lo"),
    ("ఆఫీసు", "office"),
    ("ఆఫీస్", "office"),
    ("ఎగ్జామ్స్", "exams"),
    ("ఎగ్జామ్", "exam"),
    ("మీటింగ్", "meeting"),
    ("ల్యాప్‌టాప్", "laptop"),
    ("ల్యాప్టాప్", "laptop"),
    ("కంప్యూటర్", "computer"),
    ("ప్రాజెక్ట్", "project"),
    ("రిపోర్ట్", "report"),
    ("స్కూల్", "school"),
    ("ఇంటర్వ్యూ", "interview"),
    ("అప్లికేషన్", "application"),
    ("ఈమెయిల్", "email"),
    ("మెసేజ్", "message"),
    ("మొబైల్", "mobile"),
    ("ఫోన్", "phone"),
    ("మేనేజర్", "manager"),
    ("కంపెనీ", "company"),
    ("డాక్యుమెంట్", "document"),
    ("సాఫ్ట్‌వేర్", "software"),
    ("డెవలపర్", "developer"),
    ("ఇంజనీర్", "engineer"),
)


def _protect_indic_english_loanwords(text: str, src_code: str) -> str:
    if src_code != "te-IN":
        return text
    out = text
    for indic_word, english_word in _TELUGU_LOANWORD_REPLACEMENTS:
        if indic_word in out:
            out = out.replace(indic_word, english_word)
    return out


_ROMAN_LOANWORD_NORMALIZATIONS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\b(?:aapheesuku|aaphisuku)\b", re.IGNORECASE), "office ku"),
    (re.compile(r"\b(?:aapheesuki|aaphisuki)\b", re.IGNORECASE), "office ki"),
    (re.compile(r"\b(?:aapheesulo|aaphisulo)\b", re.IGNORECASE), "office lo"),
    (re.compile(r"\b(?:aaphis|aaphees|aaphisu)\b", re.IGNORECASE), "office"),
    (re.compile(r"\b(?:kaalejeeki|kaalejiki)\b", re.IGNORECASE), "college ki"),
    (re.compile(r"\b(?:kaalejeelo|kaalejilo)\b", re.IGNORECASE), "college lo"),
    (re.compile(r"\b(?:kaaleji|kaalejee|kalej)\b", re.IGNORECASE), "college"),
    (re.compile(r"\b(?:meetiing|miting)\b", re.IGNORECASE), "meeting"),
    (re.compile(r"\b(?:riport|reportu)\b", re.IGNORECASE), "report"),
    (re.compile(r"\b(?:egjaam|egzaam)\b", re.IGNORECASE), "exam"),
    (re.compile(r"\b(?:egjaams|egzaams)\b", re.IGNORECASE), "exams"),
    (re.compile(r"\b(?:lyaptap|laaptap)\b", re.IGNORECASE), "laptop"),
    (re.compile(r"\b(?:praajekt|prajekt)\b", re.IGNORECASE), "project"),
)


_DETERMINISTIC_ROMANIZER_LANGUAGES = {
    "te-IN": ("Telugu", "DWANI_TELUGU_ROMANIZER"),
    "ta-IN": ("Tamil", "DWANI_TAMIL_ROMANIZER"),
    "kn-IN": ("Kannada", "DWANI_KANNADA_ROMANIZER"),
}


def use_deterministic_romanizer(src_code: str) -> bool:
    config = _DETERMINISTIC_ROMANIZER_LANGUAGES.get(src_code)
    if config is None:
        return False
    _, env_name = config
    return os.getenv(env_name, "indic_romanizer").strip().lower() != "sarvam"


def use_deterministic_telugu_romanizer() -> bool:
    """Backward-compatible Telugu-specific configuration helper."""
    return use_deterministic_romanizer("te-IN")


def active_transliteration_provider(src_code: str) -> str:
    if use_deterministic_romanizer(src_code):
        return "indic_romanizer"
    return "sarvam_transliterate"


def _normalize_telugu_loanword_romanizations(text: str, src_code: str) -> str:
    if src_code != "te-IN":
        return text
    out = text
    for pattern, replacement in _ROMAN_LOANWORD_NORMALIZATIONS:
        out = pattern.sub(replacement, out)
    return out


async def _transliterate_preserving_english(
    client: httpx.AsyncClient,
    text: str,
    src_code: str,
) -> str:
    """Transliterate Indic text into Roman script while preserving ASCII English
    words, numbers, punctuation, and English loanwords.

    For Telugu, Tamil, and Kannada, uses the deterministic indic_romanizer by
    default. Each language can opt back into Sarvam /transliterate with its
    DWANI_<LANGUAGE>_ROMANIZER=sarvam environment setting.
    """
    from sarvam_provider import SarvamProvider, SarvamProviderError

    cleaned_in = text.replace("\u0964", ".").replace("\u0965", ".").strip()
    if not _INDIC_RUN_RE.search(cleaned_in):
        return cleaned_in

    romanizer_config = _DETERMINISTIC_ROMANIZER_LANGUAGES.get(src_code)
    if romanizer_config and use_deterministic_romanizer(src_code):
        base_language, _ = romanizer_config
        joined = transliterate_indic_to_roman(cleaned_in, base_language)
    elif len(cleaned_in) <= 1000:
        sarvam = SarvamProvider()
        try:
            tx = await sarvam.transliterate(client, cleaned_in, src_code, "en-IN")
        except SarvamProviderError as exc:
            raise TranslationProviderError(exc.code, exc.message, exc.status_code) from None
        joined = (tx.get("transliterated_text") or "").strip()
        if not joined:
            raise TranslationProviderError(
                "TRANSLATION_PROVIDER_INVALID_RESPONSE",
                "Sarvam transliteration returned empty output.",
                503,
            )
    else:
        sarvam = SarvamProvider()
        parts: list[str] = []
        last_end = 0
        for match in _INDIC_RUN_RE.finditer(cleaned_in):
            if match.start() > last_end:
                parts.append(cleaned_in[last_end : match.start()])
            indic_chunk = match.group(0)
            try:
                tx = await sarvam.transliterate(client, indic_chunk, src_code, "en-IN")
            except SarvamProviderError as exc:
                raise TranslationProviderError(exc.code, exc.message, exc.status_code) from None
            out_chunk = (tx.get("transliterated_text") or "").strip()
            if not out_chunk:
                raise TranslationProviderError(
                    "TRANSLATION_PROVIDER_INVALID_RESPONSE",
                    "Sarvam transliteration returned empty output.",
                    503,
                )
            parts.append(out_chunk)
            last_end = match.end()
        if last_end < len(cleaned_in):
            parts.append(cleaned_in[last_end:])
        joined = "".join(parts)

    joined = _normalize_telugu_loanword_romanizations(joined, src_code)
    joined = re.sub(r" {2,}", " ", joined).strip()
    if joined and joined[0].isascii() and joined[0].islower():
        joined = joined[0].upper() + joined[1:]
    return joined


class SarvamMayuraTranslationProvider:
    """Adapter for Sarvam AI Mayura (/translate, mayura:v1)."""

    provider_name = "sarvam_mayura"
    model_name = "mayura:v1"
    max_input_chars = 1000

    def __init__(self) -> None:
        self.endpoint = os.getenv(
            "SARVAM_TRANSLATE_ENDPOINT", "https://api.sarvam.ai/translate"
        ).strip()
        try:
            configured = float(os.getenv("DWANI_TRANSLATE_TIMEOUT_SECONDS", "20"))
        except ValueError:
            configured = 20.0
        self.timeout_seconds = min(60.0, max(3.0, configured))

    @staticmethod
    def _api_key() -> str:
        return os.getenv("SARVAM_API_KEY", "").strip()

    def is_configured(self) -> bool:
        return bool(self._api_key() and self.endpoint)

    async def translate(
        self, client: httpx.AsyncClient, request: TranslateRequest
    ) -> tuple[str, str]:
        api_key = self._api_key()
        if not api_key:
            raise TranslationProviderError(
                "TRANSLATION_NOT_CONFIGURED",
                "Cloud translation provider is not configured.",
                503,
            )

        from language_conversion import ConversionRouteError, resolve_conversion_route

        src_key = request.source_language or "auto"
        tgt_raw = request.target_language
        effective_src = VARIANT_BASE_LANGUAGE.get(src_key, src_key)
        if effective_src == "auto":
            if detect_tenglish(request.text):
                effective_src = "Telugu"
            elif (rom := detect_romanized_variant(request.text)) is not None:
                effective_src = VARIANT_BASE_LANGUAGE.get(rom.capitalize(), rom.capitalize())
            else:
                effective_src = _detect_script_source(request.text)
        elif (
            src_key.lower() not in SUPPORTED_CODE_MIXED_SOURCES
            and effective_src != "English"
            and not _INDIC_RUN_RE.search(request.text)
            and not detect_tenglish(request.text)
            and detect_romanized_variant(request.text) is None
            and _detect_script_source(request.text) == "English"
        ):
            # Spoken English transcribed under a non-English UI language selection
            # must be routed as English so Mayura translates instead of passing through.
            effective_src = "English"

        try:
            route = resolve_conversion_route(
                effective_src,
                tgt_raw,
                request.target_script,
                processing_mode="translate",
                include_asr=False,
                text_length=len(request.text),
            )
        except ConversionRouteError as exc:
            raise TranslationProviderError(exc.code, exc.message, exc.status_code) from None

        chosen_model = route.translation_model or self.model_name
        max_chars = 2000 if chosen_model == "sarvam-translate:v1" else self.max_input_chars
        if len(request.text) > max_chars:
            raise TranslationProviderError(
                "TRANSLATION_INPUT_TOO_LONG",
                f"{chosen_model} supports up to {max_chars} characters per translation request.",
                400,
            )

        roman_target_variant = (
            tgt_raw
            if tgt_raw in VARIANT_BASE_LANGUAGE
            else (route.target_name if route.target_is_roman else None)
        )
        effective_tgt = route.target_name

        if route.rule == "RULE_A_IDENTITY" or (
            src_key != "auto" and src_key.lower() == tgt_raw.lower() and not route.target_is_roman
        ):
            return request.text.strip(), "identity"

        # Rule B: Same language, Roman target script -> Transliterate ONLY (no translation).
        if route.rule == "RULE_B_TRANSLITERATE":
            tx_lang = route.transliteration_language or route.target_language
            out_tx = await _transliterate_preserving_english(client, request.text, tx_lang)
            tx_model = (
                "indic_romanizer"
                if active_transliteration_provider(tx_lang) == "indic_romanizer"
                else "sarvam-transliterate"
            )
            return out_tx, tx_model

        source_code = route.source_language if route.source_language != "auto" else "auto"
        target_code = route.target_language
        # Speech-to-text conversion must preserve the speaker's meaning before
        # optimizing for conversational style. Mayura's modern-colloquial and
        # code-mixed modes can paraphrase; use formal as the safe default.
        # Callers may still explicitly request another supported mode.
        mode = "formal" if chosen_model == "sarvam-translate:v1" else (
            request.translation_mode or "formal"
        )

        # If source is already the base language of the requested Romanized variant
        # (e.g., Telugu -> Tenglish, Tamil -> Tamilish), skip Mayura and transliterate
        # only Indic spans via Sarvam /transliterate while preserving English words.
        if effective_src == effective_tgt and roman_target_variant:
            tx_lang = route.transliteration_language or route.target_language
            out_tx = await _transliterate_preserving_english(client, request.text, tx_lang)
            tx_model = (
                "indic_romanizer"
                if active_transliteration_provider(tx_lang) == "indic_romanizer"
                else "sarvam-transliterate"
            )
            return out_tx, tx_model

        payload: dict[str, Any] = {
            "input": request.text,
            "source_language_code": source_code,
            "target_language_code": target_code,
            "model": chosen_model,
            "mode": mode,
        }
        try:
            response = await client.post(
                self.endpoint,
                headers={
                    "Content-Type": "application/json",
                    "api-subscription-key": api_key,
                },
                json=payload,
                timeout=httpx.Timeout(self.timeout_seconds, connect=5.0),
            )
        except httpx.TimeoutException:
            raise TranslationProviderError(
                "TRANSLATION_PROVIDER_TIMEOUT",
                "The translation provider timed out. Please try again.",
                503,
            ) from None
        except httpx.RequestError:
            raise TranslationProviderError(
                "TRANSLATION_PROVIDER_UNAVAILABLE",
                "The translation provider is temporarily unavailable.",
                503,
            ) from None

        if response.status_code in (401, 403):
            raise TranslationProviderError(
                "TRANSLATION_PROVIDER_CREDENTIALS",
                "The server-side translation provider credentials were rejected.",
                503,
            )
        if response.status_code == 429:
            raise TranslationProviderError(
                "TRANSLATION_PROVIDER_RATE_LIMITED",
                "The translation provider rate limit was reached. Please retry shortly.",
                503,
            )
        if response.status_code == 402:
            raise TranslationProviderError(
                "TRANSLATION_PROVIDER_QUOTA_EXHAUSTED",
                "The translation provider has insufficient credits. Check the provider balance before retrying.",
                503,
            )
        if response.status_code >= 400:
            raise TranslationProviderError(
                "TRANSLATION_PROVIDER_UNAVAILABLE",
                "The translation provider could not process this request.",
                503,
            )

        try:
            data = response.json()
            translated = data.get("translated_text") if isinstance(data, dict) else None
        except (TypeError, ValueError):
            translated = None
        if not isinstance(translated, str) or not translated.strip():
            raise TranslationProviderError(
                "TRANSLATION_PROVIDER_INVALID_RESPONSE",
                "The translation provider returned an empty or invalid response.",
                503,
            )
        out_text = translated.strip()
        ok_native, native_status = validate_translation_output(
            request.text,
            out_text,
            effective_src,
            effective_tgt,
            is_roman_target=False,
            is_identity=False,
        )
        if not ok_native:
            raise TranslationProviderError(
                "TRANSLATION_OUTPUT_INVALID",
                f"Sarvam Mayura output failed {effective_tgt} validation ({native_status}).",
                502,
            )
        if roman_target_variant:
            out_tx = await _transliterate_preserving_english(client, out_text, target_code)
            tx_model = (
                "indic_romanizer"
                if active_transliteration_provider(target_code) == "indic_romanizer"
                else "sarvam-transliterate"
            )
            return out_tx, f"{chosen_model}+{tx_model}"
        return out_text, chosen_model


class OpenAICompatibleTranslationProvider:
    """Adapter for OpenAI-compatible chat-completions translation."""

    def __init__(self) -> None:
        self.base_url = os.getenv("DWANI_LLM_BASE_URL", "").strip().rstrip("/")
        self.api_key = os.getenv("DWANI_LLM_API_KEY", "").strip()
        self.provider_name = os.getenv("DWANI_LLM_PROVIDER", "openai_compatible").strip()
        self.default_model = os.getenv("DWANI_LLM_MODEL", "").strip()
        try:
            configured = float(os.getenv("DWANI_LLM_TIMEOUT_SECONDS", "30"))
        except ValueError:
            configured = 30.0
        self.timeout_seconds = min(90.0, max(3.0, configured))

    def model_name(self) -> str:
        return os.getenv("DWANI_LLM_MODEL_TRANSLATE", self.default_model).strip()

    def is_configured(self) -> bool:
        return bool(self.base_url and self.model_name())

    @staticmethod
    def _system_prompt(request: TranslateRequest) -> str:
        source_desc = describe_source_language(request.source_language)
        target = request.target_language
        return (
            f"Translate faithfully from {source_desc} into {target}. "
            f"Interpret code-mixed phrasing naturally and output natural {target} script and grammar. "
            "Preserve the speaker's exact meaning, names, numbers, dates, URLs, and technical terms. "
            "Do not summarize or add commentary. Return only the translation."
        )

    async def translate(
        self, client: httpx.AsyncClient, request: TranslateRequest
    ) -> tuple[str, str]:
        model = self.model_name()
        if not self.base_url or not model:
            raise TranslationProviderError(
                "TRANSLATION_NOT_CONFIGURED",
                "Cloud translation provider is not configured.",
                503,
            )
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        payload: dict[str, Any] = {
            "model": model,
            "messages": [
                {"role": "system", "content": self._system_prompt(request)},
                {"role": "user", "content": request.text},
            ],
            "temperature": 0.2,
            "max_tokens": min(4096, max(128, len(request.text) * 2)),
        }
        try:
            response = await client.post(
                f"{self.base_url}/chat/completions",
                headers=headers,
                json=payload,
                timeout=httpx.Timeout(self.timeout_seconds, connect=5.0),
            )
            response.raise_for_status()
            data = response.json()
            output = data["choices"][0]["message"]["content"]
            if not isinstance(output, str) or not output.strip():
                raise TranslationProviderError(
                    "TRANSLATION_PROVIDER_INVALID_RESPONSE",
                    "The translation provider returned an empty response.",
                    503,
                )
            return output.strip(), model
        except TranslationProviderError:
            raise
        except httpx.TimeoutException:
            raise TranslationProviderError(
                "TRANSLATION_PROVIDER_TIMEOUT",
                "The translation provider timed out. Please try again.",
                503,
            ) from None
        except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError):
            raise TranslationProviderError(
                "TRANSLATION_PROVIDER_UNAVAILABLE",
                "The translation provider is temporarily unavailable.",
                503,
            ) from None


_PIVOT_CONTRACTIONS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\bI'll\b"), "I will"),
    (re.compile(r"\b([Ww]e|[Yy]ou|[Tt]hey|[Hh]e|[Ss]he)'ll\b"), r"\1 will"),
    (re.compile(r"\b([Ww])on't\b"), r"\1ill not"),
    (re.compile(r"\b([Cc])an't\b"), r"\1annot"),
    (re.compile(r"\b([Dd])on't\b"), r"\1o not"),
    (re.compile(r"\b([Dd])idn't\b"), r"\1id not"),
)


def _expand_pivot_contractions(text: str) -> str:
    """Expand common English contractions on internal 2-hop pivot intermediates."""
    out = text
    for pattern, replacement in _PIVOT_CONTRACTIONS:
        out = pattern.sub(replacement, out)
    return out


def _detect_script_source(text: str) -> str:
    for ch in text:
        code = ord(ch)
        if 0x0C00 <= code <= 0x0C7F:
            return "Telugu"
        if 0x0900 <= code <= 0x097F:
            return "Hindi"
        if 0x0C80 <= code <= 0x0CFF:
            return "Kannada"
        if 0x0B80 <= code <= 0x0BFF:
            return "Tamil"
        if 0x0D00 <= code <= 0x0D7F:
            return "Malayalam"
    return "English"


_INDIC_SCRIPT_RANGES: dict[str, tuple[int, int]] = {
    "Telugu": (0x0C00, 0x0C7F),
    "Hindi": (0x0900, 0x097F),
    "Marathi": (0x0900, 0x097F),
    "Sanskrit": (0x0900, 0x097F),
    "Nepali": (0x0900, 0x097F),
    "Bodo": (0x0900, 0x097F),
    "Dogri": (0x0900, 0x097F),
    "Konkani": (0x0900, 0x097F),
    "Maithili": (0x0900, 0x097F),
    "Kannada": (0x0C80, 0x0CFF),
    "Tamil": (0x0B80, 0x0BFF),
    "Malayalam": (0x0D00, 0x0D7F),
    "Bengali": (0x0980, 0x09FF),
    "Assamese": (0x0980, 0x09FF),
    "Gujarati": (0x0A80, 0x0AFF),
    "Punjabi": (0x0A00, 0x0A7F),
    "Odia": (0x0B00, 0x0B7F),
    "Urdu": (0x0600, 0x06FF),
    "Kashmiri": (0x0600, 0x06FF),
    "Sindhi": (0x0600, 0x06FF),
    "Manipuri": (0xABC0, 0xABFF),
    "Santali": (0x1C50, 0x1C7F),
}

_DISTINCT_SCRIPT_BLOCKS: tuple[tuple[int, int], ...] = (
    (0x0C00, 0x0C7F),  # Telu
    (0x0900, 0x097F),  # Deva
    (0x0C80, 0x0CFF),  # Knda
    (0x0B80, 0x0BFF),  # Taml
    (0x0D00, 0x0D7F),  # Mlym
    (0x0980, 0x09FF),  # Beng
    (0x0A80, 0x0AFF),  # Gujr
    (0x0A00, 0x0A7F),  # Guru
    (0x0B00, 0x0B7F),  # Orya
    (0x0600, 0x06FF),  # Arab
    (0xABC0, 0xABFF),  # Mtei
    (0x1C50, 0x1C7F),  # Olck
)


_ENGLISH_STOPWORDS = frozenset({
    "i", "am", "is", "are", "was", "were", "will", "would", "can", "could", "should",
    "the", "a", "an", "to", "in", "on", "at", "for", "of", "with", "from", "by",
    "this", "that", "these", "those", "you", "we", "they", "he", "she", "it",
    "my", "your", "our", "their", "and", "or", "but", "have", "has", "had",
    "do", "does", "did", "not", "go", "going", "come", "coming", "tomorrow", "today",
})
_ROMAN_INDIC_MARKERS = frozenset({
    "nenu", "nuvvu", "memu", "repu", "ivala", "ninna", "ki", "lo", "ni", "tho",
    "velthanu", "veltaanu", "vellali", "chesthanu", "cheyyali", "ayyaka", "undi",
    "main", "maim", "kal", "aaj", "mein", "mem", "hain", "nahi", "jaunga", "jaaoongaa",
    "naan", "naalai", "irukku", "poven", "naanu", "naale", "hoguttene", "njan", "pokum",
})


def _looks_like_plain_english_instead_of_roman_indic(text: str, target_variant: str) -> bool:
    if target_variant == "Tenglish" and detect_tenglish(text):
        return False
    if detect_romanized_variant(text) is not None:
        return False
    tokens = [t.lower() for t in re.findall(r"[A-Za-z]+", text)]
    if len(tokens) < 3:
        return False
    if any(t in _ROMAN_INDIC_MARKERS for t in tokens):
        return False
    if any(re.search(r"(aa|ee|oo)", t) for t in tokens):
        return False
    en_hits = sum(1 for t in tokens if t in _ENGLISH_STOPWORDS)
    return en_hits >= 2


_UNAMBIGUOUS_HINDI_VERB_RE = re.compile(
    r"\b(jaaunga|jaaungi|jaunga|jaungi|jaantaa|jaathaan|jaavtanale|karunga|karungi)\b",
    re.IGNORECASE,
)
_HINDI_PRONOUN_RE = re.compile(r"\b(main|maine|hum|aap)\b", re.IGNORECASE)
_HINDI_VERB_RE = re.compile(
    r"\b(jaa|raha|rahi|rahe|hoon|hain|tha|thi|the|karo|kijiye)\b",
    re.IGNORECASE,
)


def _contains_unintended_hindi_for_tenglish(text: str) -> bool:
    """Detect unintended Hindi-language or hybrid Hindi-corrupted output when
    Tenglish (Romanized Telugu) was requested, using whole-word evidence so
    valid Telugu suffixes (e.g. -maine) and code-mixed suffixes (e.g. office-ki,
    office-ku) are never rejected, while unambiguous Hindi verbs (e.g. jaantaa)
    are always caught.
    """
    if _UNAMBIGUOUS_HINDI_VERB_RE.search(text):
        return True
    return bool(_HINDI_PRONOUN_RE.search(text) and _HINDI_VERB_RE.search(text))


def validate_translation_output(
    source_text: str,
    output_text: str,
    source_language: str,
    target_language: str,
    *,
    is_roman_target: bool = False,
    is_identity: bool = False,
) -> tuple[bool, str]:
    """Validate that a translated output matches the requested target script/language
    and is not an unchanged cross-language passthrough.
    """
    cleaned = (output_text or "").strip()
    if not cleaned:
        return False, "empty_output"
    if is_identity:
        return True, "passed_identity"

    effective_src = VARIANT_BASE_LANGUAGE.get(source_language, source_language)
    effective_tgt = VARIANT_BASE_LANGUAGE.get(target_language, target_language)

    latin_count = sum(1 for ch in cleaned if ("A" <= ch <= "Z") or ("a" <= ch <= "z"))
    block_counts = {
        block: sum(1 for ch in cleaned if block[0] <= ord(ch) <= block[1])
        for block in _DISTINCT_SCRIPT_BLOCKS
    }
    total_indic = sum(block_counts.values())

    if effective_src != effective_tgt and cleaned == (source_text or "").strip():
        if len(cleaned) > 3 and any(ch.isalpha() for ch in cleaned):
            return False, "unchanged_source_text"

    src_stripped = (source_text or "").strip()
    if (len(src_stripped.split()) >= 2 or len(src_stripped) >= 10) and len(cleaned) <= 3:
        return False, "degenerate_short_output"

    if is_roman_target or target_language in VARIANT_BASE_LANGUAGE:
        if total_indic > 0:
            return False, "roman_target_contains_indic_script"
        if latin_count == 0 and any(ch.isalpha() for ch in cleaned):
            return False, "missing_roman_letters"
        if _looks_like_plain_english_instead_of_roman_indic(cleaned, target_language):
            return False, "roman_target_looks_like_plain_english"
        if effective_tgt == "Telugu" and _contains_unintended_hindi_for_tenglish(cleaned):
            return False, "tenglish_contains_hindi_or_corrupted_tokens"
        return True, "passed_romanized"

    if effective_tgt == "English":
        if total_indic > 0:
            return False, "english_target_contains_indic_script"
        if latin_count == 0 and any(ch.isalpha() for ch in cleaned):
            return False, "missing_english_letters"
        return True, "passed"

    if effective_tgt in _INDIC_SCRIPT_RANGES:
        target_block = _INDIC_SCRIPT_RANGES[effective_tgt]
        target_chars = block_counts.get(target_block, 0)
        other_indic_chars = total_indic - target_chars
        if other_indic_chars > 0:
            return False, "wrong_indic_script"
        if target_chars == 0:
            return False, "missing_target_script"
        return True, "passed"

    return True, "passed"


def _prepare_translation_plan(
    request: TranslateRequest,
) -> tuple[str, str, str, str | None, list[str], str | None]:
    """Resolve source/target canonical languages, Romanized pre-normalization,
    and short-circuit identity/transliteration routes without calling an NMT model.

    Returns `(working_text, effective_src, effective_tgt, roman_target_variant, used_models, short_circuit_route)`.
    When `short_circuit_route` is not None, `working_text` is already the final output.
    """
    src = request.source_language or "auto"
    tgt = request.target_language
    if src != "auto" and src.lower() == tgt.lower():
        return request.text.strip(), src, tgt, None, [], "identity"

    is_tenglish = src == "tenglish" or (
        src in {"auto", "English"} and detect_tenglish(request.text)
    )
    roman_target_variant = tgt if tgt in VARIANT_BASE_LANGUAGE else None
    effective_tgt = VARIANT_BASE_LANGUAGE[tgt] if roman_target_variant else tgt

    roman_other_src: str | None = None
    if not is_tenglish:
        if src in {"hinglish", "tanglish", "tamlish", "kanglish", "malayamish", "manglish"}:
            roman_other_src = src
        elif src in {"auto", "English"}:
            roman_other_src = detect_romanized_variant(request.text)

    if is_tenglish:
        tenglish_res = process_tenglish(
            request.text,
            force_tenglish=(src == "tenglish"),
            custom_terms=request.custom_terms,
        )
        if effective_tgt == "Telugu":
            if roman_target_variant == "Tenglish":
                return request.text.strip(), "Telugu", effective_tgt, roman_target_variant, [], "identity"
            return tenglish_res.telugu_script_text, "Telugu", effective_tgt, roman_target_variant, [], "tenglish-engine-v1"
        return tenglish_res.telugu_script_text, "Telugu", effective_tgt, roman_target_variant, ["tenglish-engine-v1"], None

    if roman_other_src is not None:
        norm_res = normalize_romanized_to_native(
            request.text,
            roman_other_src,
            custom_terms=request.custom_terms,
        )
        if effective_tgt == norm_res.base_language:
            if roman_target_variant and VARIANT_BASE_LANGUAGE[roman_target_variant] == norm_res.base_language:
                return request.text.strip(), norm_res.base_language, effective_tgt, roman_target_variant, [], "identity"
            return norm_res.native_script_text, norm_res.base_language, effective_tgt, roman_target_variant, [], f"{norm_res.variant}-engine-v1"
        return norm_res.native_script_text, norm_res.base_language, effective_tgt, roman_target_variant, [f"{norm_res.variant}-engine-v1"], None

    if src == "auto":
        src = _detect_script_source(request.text)
    if src == effective_tgt:
        out = (
            transliterate_indic_to_roman(request.text.strip(), effective_tgt)
            if roman_target_variant
            else request.text.strip()
        )
        route = f"translit:{src.lower()}->{tgt.lower()}" if roman_target_variant else "identity"
        return out, src, effective_tgt, roman_target_variant, [], route

    return request.text, src, effective_tgt, roman_target_variant, [], None


class OpenSourceOpusTranslationProvider:
    """Free, Apache 2.0 local/self-hosted translation via Helsinki-NLP OPUS-MT.

    Supports all 6 canonical Dwani launch languages in native scripts:
    English, Telugu, Hindi, Kannada, Tamil, and Malayalam (with English pivot
    for Indic-to-Indic pairs). Does not support Romanized code-mixed inputs
    (e.g. Tenglish) directly and fails explicitly rather than outputting gibberish.
    """

    provider_name = "opus_mt"
    max_input_chars = 2000
    _DRAVIDIAN_PREFIX = {
        "Telugu": ">>tel<<",
        "Tamil": ">>tam<<",
        "Kannada": ">>kan<<",
        "Malayalam": ">>mal<<",
    }

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._models: dict[str, tuple[Any, Any]] = {}

    def is_configured(self) -> bool:
        try:
            import torch  # noqa: F401
            from transformers import MarianMTModel, MarianTokenizer  # noqa: F401
            return True
        except ImportError:
            return False

    def _get_model(self, model_id: str) -> tuple[Any, Any]:
        with self._lock:
            cached = self._models.get(model_id)
            if cached is not None:
                return cached
            from transformers import MarianMTModel, MarianTokenizer

            local_only = os.getenv("DWANI_OPUS_LOCAL_ONLY", "0").strip() == "1"
            tok = MarianTokenizer.from_pretrained(model_id, local_files_only=local_only)
            mod = MarianMTModel.from_pretrained(model_id, local_files_only=local_only)
            mod.eval()
            self._models[model_id] = (tok, mod)
            return tok, mod

    def _run_hop(self, model_id: str, text: str) -> str:
        import torch

        tok, mod = self._get_model(model_id)
        inputs = tok([text], return_tensors="pt", padding=True, truncation=True)
        with torch.no_grad():
            gen = mod.generate(**inputs, max_new_tokens=256)
        return tok.decode(gen[0], skip_special_tokens=True).strip()

    def _detect_script_source(self, text: str) -> str:
        return _detect_script_source(text)

    def _translate_sync(self, request: TranslateRequest) -> tuple[str, str]:
        out, route, _meta = self._translate_sync_with_meta(request)
        return out, route

    def _translate_sync_with_meta(
        self, request: TranslateRequest
    ) -> tuple[str, str, dict[str, Any]]:
        if len(request.text) > self.max_input_chars:
            raise TranslationProviderError(
                "TRANSLATION_INPUT_TOO_LONG",
                f"OPUS-MT supports up to {self.max_input_chars} characters per request.",
                400,
            )

        (
            working_text,
            effective_src,
            effective_tgt,
            roman_target_variant,
            used_models,
            short_circuit_route,
        ) = _prepare_translation_plan(request)
        if short_circuit_route is not None:
            route_type = (
                "identity"
                if short_circuit_route == "identity"
                else "transliteration"
            )
            return (
                working_text,
                short_circuit_route,
                {
                    "route_type": route_type,
                    "intermediate_language": None,
                    "stage_models": [short_circuit_route],
                    "stage_latencies_ms": {},
                    "effective_source": effective_src,
                    "effective_target": effective_tgt,
                    "is_roman_target": bool(roman_target_variant),
                    "is_identity": short_circuit_route == "identity",
                },
            )

        stage_latencies_ms: dict[str, int] = {}
        is_pivot = effective_src != "English" and effective_tgt != "English"

        # Direct or 2-hop English pivot
        if effective_src != "English":
            hop1_model = (
                "Helsinki-NLP/opus-mt-hi-en"
                if effective_src == "Hindi"
                else "Helsinki-NLP/opus-mt-dra-en"
            )
            hop1_short = hop1_model.rsplit("/", 1)[-1]
            used_models.append(hop1_short)
            t0 = time.perf_counter()
            intermediate = self._run_hop(hop1_model, working_text)
            stage_latencies_ms[hop1_short] = int((time.perf_counter() - t0) * 1000)
            if effective_tgt != "English":
                inter_ok, inter_reason = validate_translation_output(
                    working_text,
                    intermediate,
                    effective_src,
                    "English",
                )
                if not inter_ok:
                    raise TranslationProviderError(
                        "TRANSLATION_OUTPUT_INVALID",
                        f"Intermediate English pivot failed validation ({inter_reason}).",
                        502,
                    )
                intermediate = _expand_pivot_contractions(intermediate)
        else:
            intermediate = working_text

        if effective_tgt == "English":
            out = intermediate
        elif effective_tgt == "Hindi":
            used_models.append("opus-mt-en-hi")
            t1 = time.perf_counter()
            out = self._run_hop("Helsinki-NLP/opus-mt-en-hi", intermediate)
            stage_latencies_ms["opus-mt-en-hi"] = int((time.perf_counter() - t1) * 1000)
        else:
            prefix = self._DRAVIDIAN_PREFIX[effective_tgt]
            used_models.append("opus-mt-en-dra")
            t1 = time.perf_counter()
            out = self._run_hop("Helsinki-NLP/opus-mt-en-dra", f"{prefix} {intermediate}")
            stage_latencies_ms["opus-mt-en-dra"] = int((time.perf_counter() - t1) * 1000)

        if not out:
            raise TranslationProviderError(
                "TRANSLATION_PROVIDER_INVALID_RESPONSE",
                "OPUS-MT returned an empty translation.",
                503,
            )

        if roman_target_variant:
            out = transliterate_indic_to_roman(out, effective_tgt)
            used_models.append(f"translit->{roman_target_variant.lower()}")

        meta = {
            "route_type": "pivot" if is_pivot else "direct",
            "intermediate_language": "English" if is_pivot else None,
            "stage_models": list(used_models),
            "stage_latencies_ms": stage_latencies_ms,
            "effective_source": effective_src,
            "effective_target": effective_tgt,
            "is_roman_target": bool(roman_target_variant),
            "is_identity": False,
        }
        return out, "+".join(used_models), meta

    async def translate_with_metadata(
        self, client: httpx.AsyncClient, request: TranslateRequest
    ) -> tuple[str, str, dict[str, Any]]:
        if len(request.text) > self.max_input_chars:
            raise TranslationProviderError(
                "TRANSLATION_INPUT_TOO_LONG",
                f"OPUS-MT supports up to {self.max_input_chars} characters per request.",
                400,
            )
        # Identity and deterministic romanized normalization/transliteration routes
        # do not need torch/transformers; only actual NMT hops require the model stack.
        requires_model = _prepare_translation_plan(request)[-1] is None
        if requires_model and not self.is_configured():
            raise TranslationProviderError(
                "TRANSLATION_NOT_CONFIGURED",
                "OPUS-MT dependencies (torch, transformers, sentencepiece) are not installed.",
                503,
            )
        try:
            return await asyncio.to_thread(self._translate_sync_with_meta, request)
        except TranslationProviderError:
            raise
        except Exception:
            raise TranslationProviderError(
                "TRANSLATION_PROVIDER_UNAVAILABLE",
                "Local OPUS-MT translation failed or model weights are unavailable.",
                503,
            ) from None

    async def translate(
        self, client: httpx.AsyncClient, request: TranslateRequest
    ) -> tuple[str, str]:
        if len(request.text) > self.max_input_chars:
            raise TranslationProviderError(
                "TRANSLATION_INPUT_TOO_LONG",
                f"OPUS-MT supports up to {self.max_input_chars} characters per request.",
                400,
            )
        # Keep no-model identity/normalization routes usable in minimal deployments.
        requires_model = _prepare_translation_plan(request)[-1] is None
        if requires_model and not self.is_configured():
            raise TranslationProviderError(
                "TRANSLATION_NOT_CONFIGURED",
                "OPUS-MT dependencies (torch, transformers, sentencepiece) are not installed.",
                503,
            )
        try:
            return await asyncio.to_thread(self._translate_sync, request)
        except TranslationProviderError:
            raise
        except Exception:
            raise TranslationProviderError(
                "TRANSLATION_PROVIDER_UNAVAILABLE",
                "Local OPUS-MT translation failed.",
                503,
            ) from None


class IndicTrans2TranslationProvider:
    """MIT-licensed AI4Bharat IndicTrans2 distilled translation provider.

    Supports all 6 canonical languages (English, Telugu, Hindi, Kannada, Tamil,
    Malayalam) with direct 1-hop Indic <-> Indic translation, plus Tenglish and
    Romanized Indic pre-normalization and target rendering.

    Models are loaded lazily on demand and bounded by an LRU cache
    (`DWANI_INDICTRANS2_MAX_RESIDENT_MODELS`, default 1) so all three models
    are not kept resident in RAM unnecessarily.
    """

    provider_name = "indictrans2"
    max_input_chars = 2000
    _LANG_CODES: dict[str, str] = {
        "English": "eng_Latn",
        "Telugu": "tel_Telu",
        "Hindi": "hin_Deva",
        "Kannada": "kan_Knda",
        "Tamil": "tam_Taml",
        "Malayalam": "mal_Mlym",
    }

    def __init__(self, max_resident_models: int | None = None) -> None:
        self._lock = threading.Lock()
        self._cond = threading.Condition(self._lock)
        self._infer_lock = threading.Lock()
        self._models: OrderedDict[str, tuple[Any, Any]] = OrderedDict()
        self._in_use: dict[str, int] = {}
        self._processor: Any = None
        if max_resident_models is None:
            try:
                max_resident_models = int(os.getenv("DWANI_INDICTRANS2_MAX_RESIDENT_MODELS", "1"))
            except ValueError:
                max_resident_models = 1
        self._max_resident_models = max(1, min(3, max_resident_models))

    def is_configured(self) -> bool:
        try:
            import torch  # noqa: F401
            from IndicTransToolkit import IndicProcessor  # noqa: F401
            from transformers import AutoModelForSeq2SeqLM, AutoTokenizer  # noqa: F401
            return True
        except ImportError:
            return False

    def _model_id_for_pair(self, effective_src: str, effective_tgt: str) -> str:
        if effective_src == "English":
            return os.getenv(
                "DWANI_INDICTRANS2_EN_INDIC_MODEL",
                "ai4bharat/indictrans2-en-indic-dist-200M",
            ).strip()
        if effective_tgt == "English":
            return os.getenv(
                "DWANI_INDICTRANS2_INDIC_EN_MODEL",
                "ai4bharat/indictrans2-indic-en-dist-200M",
            ).strip()
        return os.getenv(
            "DWANI_INDICTRANS2_INDIC_INDIC_MODEL",
            "ai4bharat/indictrans2-indic-indic-dist-320M",
        ).strip()

    def _resolve_device(self) -> str:
        import torch

        requested = os.getenv("DWANI_INDICTRANS2_DEVICE", "cpu").strip().lower()
        if requested == "cuda" and torch.cuda.is_available():
            return "cuda"
        return "cpu"

    def _get_processor(self) -> Any:
        with self._lock:
            if self._processor is None:
                from IndicTransToolkit import IndicProcessor

                self._processor = IndicProcessor(inference=True)
            return self._processor

    def _evict_if_needed_locked(self) -> None:
        while len(self._models) >= self._max_resident_models:
            evict_key = next(
                (k for k in self._models if self._in_use.get(k, 0) == 0),
                None,
            )
            if evict_key is None:
                self._cond.wait()
                continue
            evicted = self._models.pop(evict_key)
            self._in_use.pop(evict_key, None)
            del evicted
            gc.collect()

    def _get_model(self, model_id: str) -> tuple[Any, Any, str]:
        tok, mod, device, _ = self._acquire_model(model_id, track_use=False)
        return tok, mod, device

    def _acquire_model(
        self, model_id: str, track_use: bool = True
    ) -> tuple[Any, Any, str, bool]:
        with self._cond:
            cached = self._models.get(model_id)
            if cached is not None:
                self._models.move_to_end(model_id)
                tok, mod = cached
                if track_use:
                    self._in_use[model_id] = self._in_use.get(model_id, 0) + 1
                return tok, mod, self._resolve_device(), track_use

            from transformers import AutoModelForSeq2SeqLM, AutoTokenizer

            self._evict_if_needed_locked()
            local_only = os.getenv("DWANI_INDICTRANS2_LOCAL_ONLY", "1").strip() != "0"
            device = self._resolve_device()
            tok = AutoTokenizer.from_pretrained(
                model_id, trust_remote_code=True, local_files_only=local_only
            )
            mod = AutoModelForSeq2SeqLM.from_pretrained(
                model_id, trust_remote_code=True, local_files_only=local_only
            )
            mod.to(device)
            mod.eval()

            self._models[model_id] = (tok, mod)
            if track_use:
                self._in_use[model_id] = self._in_use.get(model_id, 0) + 1
            return tok, mod, device, track_use

    def _release_model(self, model_id: str) -> None:
        with self._cond:
            cur = self._in_use.get(model_id, 0)
            if cur <= 1:
                self._in_use.pop(model_id, None)
            else:
                self._in_use[model_id] = cur - 1
            self._cond.notify_all()

    def _run_inference(self, model_id: str, text: str, src_code: str, tgt_code: str) -> str:
        import torch

        ip = self._get_processor()
        tok, mod, device, tracked = self._acquire_model(model_id, track_use=True)
        try:
            with self._infer_lock:
                batch = ip.preprocess_batch([text], src_lang=src_code, tgt_lang=tgt_code)
                inputs = tok(
                    batch,
                    truncation=True,
                    padding="longest",
                    return_tensors="pt",
                    return_attention_mask=True,
                )
                if device != "cpu":
                    inputs = {k: v.to(device) for k, v in inputs.items()}
                with torch.no_grad():
                    gen = mod.generate(
                        **inputs,
                        use_cache=True,
                        min_length=0,
                        max_length=256,
                        num_beams=5,
                        num_return_sequences=1,
                    )
                decoded = tok.batch_decode(
                    gen.detach().cpu().tolist(),
                    skip_special_tokens=True,
                    clean_up_tokenization_spaces=True,
                )
                return ip.postprocess_batch(decoded, lang=tgt_code)[0].strip()
        finally:
            if tracked:
                self._release_model(model_id)

    def _translate_sync(self, request: TranslateRequest) -> tuple[str, str]:
        out, route, _meta = self._translate_sync_with_meta(request)
        return out, route

    def _translate_sync_with_meta(
        self, request: TranslateRequest
    ) -> tuple[str, str, dict[str, Any]]:
        if len(request.text) > self.max_input_chars:
            raise TranslationProviderError(
                "TRANSLATION_INPUT_TOO_LONG",
                f"IndicTrans2 supports up to {self.max_input_chars} characters per request.",
                400,
            )

        (
            working_text,
            effective_src,
            effective_tgt,
            roman_target_variant,
            used_models,
            short_circuit_route,
        ) = _prepare_translation_plan(request)
        if short_circuit_route is not None:
            route_type = (
                "identity"
                if short_circuit_route == "identity"
                else "transliteration"
            )
            return (
                working_text,
                short_circuit_route,
                {
                    "route_type": route_type,
                    "intermediate_language": None,
                    "stage_models": [short_circuit_route],
                    "stage_latencies_ms": {},
                    "effective_source": effective_src,
                    "effective_target": effective_tgt,
                    "is_roman_target": bool(roman_target_variant),
                    "is_identity": short_circuit_route == "identity",
                },
            )

        src_code = self._LANG_CODES.get(effective_src)
        tgt_code = self._LANG_CODES.get(effective_tgt)
        if not src_code or not tgt_code:
            raise TranslationProviderError(
                "TRANSLATION_UNSUPPORTED_LANGUAGE",
                f"IndicTrans2 does not support {effective_src} -> {effective_tgt}.",
                400,
            )

        model_id = self._model_id_for_pair(effective_src, effective_tgt)
        model_short = model_id.rsplit("/", 1)[-1]
        used_models.append(model_short)
        t0 = time.perf_counter()
        out = self._run_inference(model_id, working_text, src_code, tgt_code)
        infer_ms = int((time.perf_counter() - t0) * 1000)
        if not out:
            raise TranslationProviderError(
                "TRANSLATION_PROVIDER_INVALID_RESPONSE",
                "IndicTrans2 returned an empty translation.",
                503,
            )

        if roman_target_variant:
            out = transliterate_indic_to_roman(out, effective_tgt)
            used_models.append(f"translit->{roman_target_variant.lower()}")

        meta = {
            "route_type": "direct",
            "intermediate_language": None,
            "stage_models": list(used_models),
            "stage_latencies_ms": {model_short: infer_ms},
            "effective_source": effective_src,
            "effective_target": effective_tgt,
            "is_roman_target": bool(roman_target_variant),
            "is_identity": False,
        }
        return out, "+".join(used_models), meta

    async def translate_with_metadata(
        self, client: httpx.AsyncClient, request: TranslateRequest
    ) -> tuple[str, str, dict[str, Any]]:
        if len(request.text) > self.max_input_chars:
            raise TranslationProviderError(
                "TRANSLATION_INPUT_TOO_LONG",
                f"IndicTrans2 supports up to {self.max_input_chars} characters per request.",
                400,
            )
        # Short-circuit identity/transliteration routes are deterministic and do not
        # require the optional IndicTrans2 model dependencies.
        requires_model = _prepare_translation_plan(request)[-1] is None
        if requires_model and not self.is_configured():
            raise TranslationProviderError(
                "TRANSLATION_NOT_CONFIGURED",
                "IndicTrans2 dependencies (torch, transformers, IndicTransToolkit) are not installed.",
                503,
            )
        try:
            return await asyncio.to_thread(self._translate_sync_with_meta, request)
        except TranslationProviderError:
            raise
        except Exception:
            raise TranslationProviderError(
                "TRANSLATION_PROVIDER_UNAVAILABLE",
                "Local IndicTrans2 translation failed or model weights are unavailable.",
                503,
            ) from None

    async def translate(
        self, client: httpx.AsyncClient, request: TranslateRequest
    ) -> tuple[str, str]:
        if len(request.text) > self.max_input_chars:
            raise TranslationProviderError(
                "TRANSLATION_INPUT_TOO_LONG",
                f"IndicTrans2 supports up to {self.max_input_chars} characters per request.",
                400,
            )
        requires_model = _prepare_translation_plan(request)[-1] is None
        if requires_model and not self.is_configured():
            raise TranslationProviderError(
                "TRANSLATION_NOT_CONFIGURED",
                "IndicTrans2 dependencies (torch, transformers, IndicTransToolkit) are not installed.",
                503,
            )
        try:
            return await asyncio.to_thread(self._translate_sync, request)
        except TranslationProviderError:
            raise
        except Exception:
            raise TranslationProviderError(
                "TRANSLATION_PROVIDER_UNAVAILABLE",
                "Local IndicTrans2 translation failed or model weights are unavailable.",
                503,
            ) from None


class TranslationService:
    """Single authoritative translation service with replaceable provider."""

    _last_metadata_var: contextvars.ContextVar[dict[str, Any] | None] = contextvars.ContextVar(
        "dwani_translation_last_metadata", default=None
    )

    def __init__(self, provider: TranslationProvider | None = None) -> None:
        self._explicit_provider = provider
        self._opus_provider = OpenSourceOpusTranslationProvider()
        self._indictrans2_provider = IndicTrans2TranslationProvider()
        self._openai_provider = OpenAICompatibleTranslationProvider()
        self._sarvam_provider = SarvamMayuraTranslationProvider()

    @property
    def provider(self) -> TranslationProvider:
        if self._explicit_provider is not None:
            return self._explicit_provider
        if is_sarvam_only_mode():
            return self._sarvam_provider
        selected = os.getenv("DWANI_TRANSLATION_PROVIDER", "opus_mt").strip().lower()
        if selected == "indictrans2":
            return self._indictrans2_provider
        if selected == "sarvam_mayura":
            return self._sarvam_provider
        if selected == "openai_compatible":
            return self._openai_provider
        return self._opus_provider

    def is_configured(self) -> bool:
        return self.provider.is_configured()

    def consume_last_metadata(self) -> dict[str, Any] | None:
        meta = self._last_metadata_var.get()
        self._last_metadata_var.set(None)
        return meta

    async def translate(
        self, client: httpx.AsyncClient, request: TranslateRequest
    ) -> tuple[str, str, str]:
        prov = self.provider
        meta: dict[str, Any] = {}
        if hasattr(prov, "translate_with_metadata"):
            translated, model, meta = await prov.translate_with_metadata(client, request)
        else:
            translated, model = await prov.translate(client, request)

        script_norm = (request.target_script or "").strip().lower()
        wants_roman_script = script_norm in {"roman", "latn", "latin"}
        is_roman_target = bool(
            meta.get("is_roman_target")
            or request.target_language in VARIANT_BASE_LANGUAGE
            or (wants_roman_script and request.target_language != "English")
        )
        is_identity = bool(meta.get("is_identity") or model == "identity")
        src_for_val = str(meta.get("effective_source") or request.source_language or "auto")
        tgt_for_val = str(meta.get("effective_target") or request.target_language)
        if wants_roman_script and tgt_for_val != "English" and tgt_for_val not in VARIANT_BASE_LANGUAGE:
            inv_roman = {v: k for k, v in VARIANT_BASE_LANGUAGE.items()}
            tgt_for_val = inv_roman.get(tgt_for_val, tgt_for_val)

        ok, val_status = validate_translation_output(
            request.text,
            translated,
            src_for_val,
            tgt_for_val,
            is_roman_target=is_roman_target,
            is_identity=is_identity,
        )
        if not ok:
            self._last_metadata_var.set(
                {
                    "route_type": meta.get("route_type"),
                    "intermediate_language": meta.get("intermediate_language"),
                    "stage_models": meta.get("stage_models"),
                    "stage_latencies_ms": meta.get("stage_latencies_ms"),
                    "validation_status": f"rejected:{val_status}",
                }
            )
            raise TranslationProviderError(
                "TRANSLATION_OUTPUT_INVALID",
                f"Translation output failed {request.target_language} script/language validation ({val_status}).",
                502,
            )

        self._last_metadata_var.set(
            {
                "route_type": meta.get("route_type") or ("identity" if is_identity else "direct"),
                "intermediate_language": meta.get("intermediate_language"),
                "stage_models": meta.get("stage_models") or ([model] if model else None),
                "stage_latencies_ms": meta.get("stage_latencies_ms"),
                "validation_status": val_status,
            }
        )
        return translated, prov.provider_name, model


translation_service = TranslationService()
