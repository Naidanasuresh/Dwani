"""Task-routed text inference gateway for Dwani Cloud API.

Provider credentials and model IDs stay server-side. Request text is never
logged or persisted; only metadata-only usage events are recorded.
"""
from __future__ import annotations

import os
import time
from enum import Enum
from typing import Any

import httpx
from pydantic import BaseModel, Field, model_validator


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
    "ta": "Tamil",
    "ta-in": "Tamil",
    "tamil": "Tamil",
    "kn": "Kannada",
    "kn-in": "Kannada",
    "kannada": "Kannada",
    "ml": "Malayalam",
    "ml-in": "Malayalam",
    "malayalam": "Malayalam",
}

SUPPORTED_CODE_MIXED_SOURCES: dict[str, str] = {
    "tenglish": "Tenglish (Telugu-English code-mixed speech)",
    "hinglish": "Hinglish (Hindi-English code-mixed speech)",
    "tamlish": "Tanglish (Tamil-English code-mixed speech)",
    "tanglish": "Tanglish (Tamil-English code-mixed speech)",
    "tamilish": "Tanglish (Tamil-English code-mixed speech)",
    "kanglish": "Kanglish (Kannada-English code-mixed speech)",
    "manglish": "Manglish (Malayalam-English code-mixed speech)",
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
        return None
    key = raw.strip().lower()
    if not key or key in {"auto", "auto detect", "unknown"}:
        return "auto"
    if key in SUPPORTED_CODE_MIXED_SOURCES:
        return key
    if key in SUPPORTED_TRANSLATION_TARGETS:
        return SUPPORTED_TRANSLATION_TARGETS[key]
    return None


def describe_source_language(raw: str | None) -> str:
    if raw is None:
        return "the detected source language (including pure or code-mixed Indian-English speech)"
    key = raw.strip().lower()
    if not key or key in {"auto", "auto detect", "unknown"}:
        return "the detected source language (including pure or code-mixed Indian-English speech)"
    if key in SUPPORTED_CODE_MIXED_SOURCES:
        return SUPPORTED_CODE_MIXED_SOURCES[key]
    if key in SUPPORTED_TRANSLATION_TARGETS:
        return SUPPORTED_TRANSLATION_TARGETS[key]
    return raw.strip()


class TextTask(str, Enum):
    CLEANUP = "cleanup"
    TRANSLATE = "translate"
    SUMMARIZE = "summarize"
    REWRITE = "rewrite"
    FORMAT = "format"


class TextTaskRequest(BaseModel):
    task: TextTask
    text: str = Field(min_length=1, max_length=12000)
    sourceLanguage: str | None = Field(default=None, max_length=32)
    targetLanguage: str | None = Field(default=None, max_length=32)
    style: str | None = Field(default=None, max_length=64)

    @model_validator(mode="after")
    def validate_task_fields(self):
        if not self.text.strip():
            raise ValueError("Text must not be blank.")
        if self.sourceLanguage is not None and self.sourceLanguage.strip():
            if normalize_source_language(self.sourceLanguage) is None:
                raise ValueError(
                    f"Unsupported sourceLanguage '{self.sourceLanguage.strip()}'. "
                    "Supported languages: English, Telugu, Hindi, Kannada, Tamil, Malayalam, "
                    "Tenglish, Hinglish, Tanglish, Kanglish, Manglish, or auto."
                )
        if self.task == TextTask.TRANSLATE:
            raw_target = (self.targetLanguage or "").strip()
            if not raw_target:
                raise ValueError("targetLanguage is required for translation.")
            canonical_target = normalize_target_language(raw_target)
            if not canonical_target:
                raise ValueError(
                    f"Unsupported targetLanguage '{raw_target}'. Supported target languages: "
                    "English, Telugu, Hindi, Kannada, Tamil, Malayalam."
                )
            self.targetLanguage = canonical_target
        if self.task != TextTask.TRANSLATE and self.targetLanguage:
            raise ValueError("targetLanguage is only valid for translation.")
        return self


class TextTaskResponse(BaseModel):
    requestId: str
    task: TextTask
    text: str
    provider: str
    model: str
    processingMs: int


class TextProviderError(RuntimeError):
    pass


class OpenAICompatibleProvider:
    """Minimal replaceable adapter for OpenAI-compatible chat completions."""

    def __init__(self) -> None:
        self.base_url = os.getenv("DWANI_LLM_BASE_URL", "").strip().rstrip("/")
        self.api_key = os.getenv("DWANI_LLM_API_KEY", "").strip()
        self.provider_name = os.getenv("DWANI_LLM_PROVIDER", "openai_compatible").strip()
        self.default_model = os.getenv("DWANI_LLM_MODEL", "").strip()
        try:
            configured_timeout = float(os.getenv("DWANI_LLM_TIMEOUT_SECONDS", "30"))
        except ValueError:
            configured_timeout = 30.0
        self.timeout_seconds = min(90.0, max(3.0, configured_timeout))

    def model_for(self, task: TextTask) -> str:
        return os.getenv(f"DWANI_LLM_MODEL_{task.value.upper()}", self.default_model).strip()

    def is_configured(self, task: TextTask) -> bool:
        return bool(self.base_url and self.model_for(task))

    @staticmethod
    def _system_prompt(request: TextTaskRequest) -> str:
        language = request.sourceLanguage or "the input language"
        if request.task == TextTask.CLEANUP:
            return (
                "You are Dwani, a conservative speech transcript editor. Correct only clear spelling, "
                "grammar and punctuation errors. Preserve meaning, facts, names, numbers, negation, "
                "language and writing script. Preserve Telugu-English and other code-mixed speech; "
                "never translate or transliterate. Do not add explanations, labels or quotation marks. "
                f"Input language/mode: {language}. Return only the corrected transcript."
            )
        if request.task == TextTask.TRANSLATE:
            source_desc = describe_source_language(request.sourceLanguage)
            target = normalize_target_language(request.targetLanguage) or request.targetLanguage
            return (
                f"Translate faithfully from {source_desc} into {target}. "
                f"Interpret code-mixed phrasing naturally and output natural {target} script and grammar. "
                "Preserve the speaker's exact meaning, names, numbers, dates, URLs, and technical terms. "
                "Do not summarize or add commentary. Return only the translation."
            )
        if request.task == TextTask.SUMMARIZE:
            return "Summarize the supplied text faithfully. Preserve important facts and decisions. Return only the summary."
        if request.task == TextTask.REWRITE:
            return f"Rewrite the supplied text in this style: {request.style or 'clear and natural'}. Preserve its meaning and language. Return only the rewritten text."
        return f"Format the supplied text for readability in {request.style or 'plain text'}. Preserve all meaning and details. Return only the formatted text."

    async def generate(self, client: httpx.AsyncClient, request: TextTaskRequest) -> tuple[str, str]:
        model = self.model_for(request.task)
        if not self.base_url or not model:
            raise TextProviderError("Text inference is not configured.")
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        payload: dict[str, Any] = {
            "model": model,
            "messages": [
                {"role": "system", "content": self._system_prompt(request)},
                {"role": "user", "content": request.text},
            ],
            "temperature": 0.0 if request.task == TextTask.CLEANUP else 0.2,
            "max_tokens": min(4096, max(128, len(request.text) * 2)),
        }
        try:
            response = await client.post(
                f"{self.base_url}/chat/completions",
                headers=headers, json=payload, timeout=httpx.Timeout(self.timeout_seconds, connect=5.0),
            )
            response.raise_for_status()
            data = response.json()
            output = data["choices"][0]["message"]["content"]
            if not isinstance(output, str) or not output.strip():
                raise TextProviderError("The text provider returned an empty response.")
            return output.strip(), model
        except TextProviderError:
            raise
        except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError):
            raise TextProviderError("The text provider is temporarily unavailable.") from None


class TaskRouter:
    def __init__(self, provider: OpenAICompatibleProvider | None = None) -> None:
        self.provider = provider or OpenAICompatibleProvider()

    @staticmethod
    def is_sarvam_only_mode() -> bool:
        return os.getenv("DWANI_SARVAM_ONLY_EVAL", "0").strip() == "1"

    async def execute(self, client: httpx.AsyncClient, request: TextTaskRequest) -> tuple[str, str, str]:
        if self.is_sarvam_only_mode():
            if request.task == TextTask.TRANSLATE:
                from translation_service import (
                    SarvamMayuraTranslationProvider,
                    TranslateRequest,
                    TranslationProviderError,
                )

                mayura = SarvamMayuraTranslationProvider()
                try:
                    out, model = await mayura.translate(
                        client,
                        TranslateRequest(
                            text=request.text,
                            source_language=request.sourceLanguage or "auto",
                            target_language=request.targetLanguage or "English",
                        ),
                    )
                    return out, mayura.provider_name, model
                except TranslationProviderError as exc:
                    raise TextProviderError(exc.message) from None
            raise TextProviderError(
                f"Text task '{request.task.value}' is unavailable in Sarvam-only mode (OpenAI/Qwen/Gemini are disabled); original transcript preserved."
            )
        output, model = await self.provider.generate(client, request)
        return output, self.provider.provider_name, model


text_task_router = TaskRouter()