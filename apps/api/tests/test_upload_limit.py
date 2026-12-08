from __future__ import annotations

import unittest

from main import RequestBodyLimitMiddleware


class CaptureApp:
    def __init__(self) -> None:
        self.called = False

    async def __call__(self, scope, receive, send):
        self.called = True
        while True:
            message = await receive()
            if not message.get("more_body", False):
                break
        await send({"type": "http.response.start", "status": 204, "headers": []})
        await send({"type": "http.response.body", "body": b""})


class UploadLimitMiddlewareTests(unittest.IsolatedAsyncioTestCase):
    async def invoke(self, headers, chunks, limit=10):
        app = CaptureApp()
        middleware = RequestBodyLimitMiddleware(app, limit)
        messages = iter(chunks)
        sent = []

        async def receive():
            return next(messages)

        async def send(message):
            sent.append(message)

        scope = {
            "type": "http",
            "method": "POST",
            "path": "/v1/transcriptions",
            "headers": headers,
        }
        await middleware(scope, receive, send)
        status = next(message["status"] for message in sent if message["type"] == "http.response.start")
        return app.called, status

    async def test_rejects_declared_oversized_upload_before_body_parse(self):
        called, status = await self.invoke(
            [(b"content-length", b"11")],
            [{"type": "http.request", "body": b"", "more_body": False}],
        )
        self.assertFalse(called)
        self.assertEqual(status, 413)

    async def test_rejects_chunked_oversized_upload(self):
        called, status = await self.invoke(
            [],
            [{"type": "http.request", "body": b"12345678901", "more_body": True}],
        )
        self.assertTrue(called)
        self.assertEqual(status, 413)

    async def test_allows_upload_within_limit(self):
        called, status = await self.invoke(
            [(b"content-length", b"4")],
            [{"type": "http.request", "body": b"1234", "more_body": False}],
        )
        self.assertTrue(called)
        self.assertEqual(status, 204)


if __name__ == "__main__":
    unittest.main()
