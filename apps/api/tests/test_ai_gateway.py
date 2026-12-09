from __future__ import annotations

import os
import unittest
from unittest.mock import AsyncMock, patch

import httpx
from pydantic import ValidationError

import main
from ai_gateway import OpenAICompatibleProvider, TextTask, TextTaskRequest, TaskRouter
from auth import AuthenticatedUser, require_user
from db import database


class TextTaskContractTests(unittest.TestCase):
    def test_translation_requires_target_language(self):
        with self.assertRaises(ValidationError):
            TextTaskRequest(task=TextTask.TRANSLATE, text="hello")

    def test_translation_rejects_target_for_other_tasks(self):
        with self.assertRaises(ValidationError):
            TextTaskRequest(task=TextTask.CLEANUP, text="hello", targetLanguage="te-IN")

    def test_blank_text_is_rejected(self):
        with self.assertRaises(ValidationError):
            TextTaskRequest(task=TextTask.CLEANUP, text="   ")

    def test_cleanup_prompt_preserves_code_mixed_language(self):
        req = TextTaskRequest(task=TextTask.CLEANUP, text="repu nenu office ki velta", sourceLanguage="tenglish")
        prompt = OpenAICompatibleProvider._system_prompt(req).lower()
        self.assertIn("never translate", prompt)
        self.assertIn("code-mixed", prompt)


class ProviderAdapterTests(unittest.IsolatedAsyncioTestCase):
    async def test_routes_task_to_configured_model_and_returns_text(self):
        provider = OpenAICompatibleProvider()
        provider.base_url = "https://llm.example.test/v1"
        provider.default_model = "general-multilingual"
        provider.provider_name = "test-provider"
        seen = {}

        async def handler(request: httpx.Request) -> httpx.Response:
            import json
            seen.update(json.loads(request.content))
            return httpx.Response(200, json={"choices": [{"message": {"content": "Hello."}}]})

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            result = await TaskRouter(provider).execute(
                client, TextTaskRequest(task=TextTask.CLEANUP, text="hello", sourceLanguage="en-US")
            )
        self.assertEqual(result, ("Hello.", "test-provider", "general-multilingual"))
        self.assertEqual(seen["model"], "general-multilingual")
        self.assertEqual(seen["temperature"], 0.0)


class TextTaskRouteTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.user = AuthenticatedUser(
            id="text-route-test-user", issuer="https://identity.example.test/", subject="text-route-test-user"
        )
        main.app.dependency_overrides[require_user] = lambda: self.user
        main.app.state.http_client = object()

    async def asyncTearDown(self) -> None:
        main.app.dependency_overrides.clear()
        if hasattr(main.app.state, "http_client"):
            del main.app.state.http_client

    async def _post(self, client: httpx.AsyncClient, body: dict):
        return await client.post("/v1/text-tasks", json=body)

    async def test_requires_cloud_processing_consent(self):
        with (
            patch.object(main.text_task_router.provider, "base_url", "https://llm.example.test/v1"),
            patch.object(main.text_task_router.provider, "default_model", "test-model"),
            patch.object(database, "get_cloud_audio_consent", new=AsyncMock(return_value={"accepted": False})),
            patch.object(database, "consume_user_rate_limit", new=AsyncMock()) as consume,
        ):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app), base_url="http://test") as client:
                response = await self._post(client, {"task": "cleanup", "text": "hello"})
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json()["code"], "CLOUD_PROCESSING_CONSENT_REQUIRED")
        consume.assert_not_awaited()

    async def test_rejects_unconfigured_model_without_calling_provider(self):
        with (patch.object(main.text_task_router.provider, "base_url", ""),
              patch.object(main.text_task_router.provider, "default_model", "")):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app), base_url="http://test") as client:
                response = await self._post(client, {"task": "cleanup", "text": "hello"})
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["code"], "TEXT_INFERENCE_NOT_CONFIGURED")

    async def test_success_records_metadata_and_returns_model_output(self):
        with (
            patch.object(main.text_task_router.provider, "base_url", "https://llm.example.test/v1"),
            patch.object(main.text_task_router.provider, "default_model", "general-model"),
            patch.dict(os.environ, {"CLOUD_TEXT_USER_RPM": "10"}),
            patch.object(database, "get_cloud_audio_consent", new=AsyncMock(return_value={"accepted": True})),
            patch.object(database, "consume_user_rate_limit", new=AsyncMock(return_value=1)),
            patch.object(database, "record_usage_event", new=AsyncMock()) as reserve,
            patch.object(database, "update_usage_event", new=AsyncMock()) as finalize,
            patch.object(main.text_task_router, "execute", new=AsyncMock(return_value=("Hello.", "test-provider", "general-model"))),
        ):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app), base_url="http://test") as client:
                response = await self._post(client, {"task": "cleanup", "text": "hello", "sourceLanguage": "en-US"})
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["text"], "Hello.")
        self.assertEqual(payload["provider"], "test-provider")
        self.assertEqual(payload["model"], "general-model")
        reserve.assert_awaited_once()
        self.assertEqual(reserve.await_args.args[4], 0)
        finalize.assert_awaited_once()
        self.assertEqual(finalize.await_args.args[-1], "succeeded")


if __name__ == "__main__":
    unittest.main()