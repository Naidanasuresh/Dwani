"""Authoritative multilingual translation service for Dwani Cloud API.

Provides a replaceable provider abstraction (Sarvam Mayura or OpenAI-compatible
LLM gateway) behind one shared service. Credentials stay server-side and text
is never logged or persisted.
"""
from __future__ import annotations

import asyncio
from collections import OrderedDict
import gc
import os
import re
import threading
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
    "kanglish": "Kanglish",
    "manglish": "Malayamish",
    "malayamish": "Malayamish",
}

SUPPORTED_CODE_MIXED_SOURCES: dict[str, str] = {
    "tenglish": "Tenglish (Telugu-English code-mixed speech)",
    "hinglish": "Hinglish (Hindi-English code-mixed speech)",
    "tamlish": "Tanglish (Tamil-English code-mixed speech)",
    "tanglish": "Tanglish (Tamil-English code-mixed speech)",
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
    "kanglish": "kn-IN",
    "manglish": "ml-IN",
    "auto": "auto",
}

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
    translation_mode: str | None = Field(default="modern-colloquial", max_length=32)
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
        if norm_source != "auto" and norm_source == norm_target:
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
    processing_duration_ms: int
    request_id: str


class TranslationProvider(Protocol):
    provider_name: str

    def is_configured(self) -> bool: ...

    async def translate(
        self, client: httpx.AsyncClient, request: TranslateRequest
    ) -> tuple[str, str]: ...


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
        if len(request.text) > self.max_input_chars:
            raise TranslationProviderError(
                "TRANSLATION_INPUT_TOO_LONG",
                f"Sarvam Mayura supports up to {self.max_input_chars} characters per translation request.",
                400,
            )

        src_key = request.source_language or "auto"
        source_code = _SARVAM_LANG_CODES.get(src_key, "auto")
        target_code = _SARVAM_LANG_CODES[request.target_language]
        mode = (
            "code-mixed"
            if src_key in SUPPORTED_CODE_MIXED_SOURCES
            else (request.translation_mode or "modern-colloquial")
        )

        payload: dict[str, Any] = {
            "input": request.text,
            "source_language_code": source_code,
            "target_language_code": target_code,
            "model": self.model_name,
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
        if response.status_code >= 400:
            raise TranslationProviderError(
                "TRANSLATION_PROVIDER_UNAVAILABLE",
                "The translation provider could not process this request.",
                503,
            )

        try:
            data = response.json()
            translated = data.get("translated_text")
        except ValueError:
            translated = None
        if not isinstance(translated, str) or not translated.strip():
            raise TranslationProviderError(
                "TRANSLATION_PROVIDER_INVALID_RESPONSE",
                "The translation provider returned an empty or invalid response.",
                503,
            )
        return translated.strip(), self.model_name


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

    is_tenglish = src == "tenglish" or (src == "auto" and detect_tenglish(request.text))
    roman_target_variant = tgt if tgt in VARIANT_BASE_LANGUAGE else None
    effective_tgt = VARIANT_BASE_LANGUAGE[tgt] if roman_target_variant else tgt

    roman_other_src: str | None = None
    if not is_tenglish:
        if src in {"hinglish", "tanglish", "tamlish", "kanglish", "malayamish", "manglish"}:
            roman_other_src = src
        elif src == "auto":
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
            return working_text, short_circuit_route

        # Direct or 2-hop English pivot
        if effective_src != "English":
            hop1_model = (
                "Helsinki-NLP/opus-mt-hi-en"
                if effective_src == "Hindi"
                else "Helsinki-NLP/opus-mt-dra-en"
            )
            used_models.append(hop1_model.rsplit("/", 1)[-1])
            intermediate = self._run_hop(hop1_model, working_text)
            if effective_tgt != "English":
                intermediate = _expand_pivot_contractions(intermediate)
        else:
            intermediate = working_text

        if effective_tgt == "English":
            out = intermediate
        elif effective_tgt == "Hindi":
            used_models.append("opus-mt-en-hi")
            out = self._run_hop("Helsinki-NLP/opus-mt-en-hi", intermediate)
        else:
            prefix = self._DRAVIDIAN_PREFIX[effective_tgt]
            used_models.append("opus-mt-en-dra")
            out = self._run_hop("Helsinki-NLP/opus-mt-en-dra", f"{prefix} {intermediate}")

        if not out:
            raise TranslationProviderError(
                "TRANSLATION_PROVIDER_INVALID_RESPONSE",
                "OPUS-MT returned an empty translation.",
                503,
            )

        if roman_target_variant:
            out = transliterate_indic_to_roman(out, effective_tgt)
            used_models.append(f"translit->{roman_target_variant.lower()}")

        return out, "+".join(used_models)

    async def translate(
        self, client: httpx.AsyncClient, request: TranslateRequest
    ) -> tuple[str, str]:
        if not self.is_configured():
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
            return working_text, short_circuit_route

        src_code = self._LANG_CODES.get(effective_src)
        tgt_code = self._LANG_CODES.get(effective_tgt)
        if not src_code or not tgt_code:
            raise TranslationProviderError(
                "TRANSLATION_UNSUPPORTED_LANGUAGE",
                f"IndicTrans2 does not support {effective_src} -> {effective_tgt}.",
                400,
            )

        model_id = self._model_id_for_pair(effective_src, effective_tgt)
        used_models.append(model_id.rsplit("/", 1)[-1])
        out = self._run_inference(model_id, working_text, src_code, tgt_code)
        if not out:
            raise TranslationProviderError(
                "TRANSLATION_PROVIDER_INVALID_RESPONSE",
                "IndicTrans2 returned an empty translation.",
                503,
            )

        if roman_target_variant:
            out = transliterate_indic_to_roman(out, effective_tgt)
            used_models.append(f"translit->{roman_target_variant.lower()}")

        return out, "+".join(used_models)

    async def translate(
        self, client: httpx.AsyncClient, request: TranslateRequest
    ) -> tuple[str, str]:
        if not self.is_configured():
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

    async def translate(
        self, client: httpx.AsyncClient, request: TranslateRequest
    ) -> tuple[str, str, str]:
        translated, model = await self.provider.translate(client, request)
        return translated, self.provider.provider_name, model


translation_service = TranslationService()
