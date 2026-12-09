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
        if self.task == TextTask.TRANSLATE and not (self.targetLanguage or "").strip():
            raise ValueError("targetLanguage is required for translation.")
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
            return (
                f"Translate faithfully from {language} into {request.targetLanguage}. Preserve meaning, "
                "names, numbers, URLs and technical terms. Do not summarize or add commentary. Return "
                "only the translation."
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

    async def execute(self, client: httpx.AsyncClient, request: TextTaskRequest) -> tuple[str, str, str]:
        output, model = await self.provider.generate(client, request)
        return output, self.provider.provider_name, model


text_task_router = TaskRouter()