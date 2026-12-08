from __future__ import annotations

import os
import unittest
from unittest.mock import AsyncMock, patch

from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials

from auth import require_user


class FakeResponse:
    def __init__(self, status_code: int, payload: dict):
        self.status_code = status_code
        self._payload = payload

    def json(self):
        return self._payload


class FakeAsyncClient:
    response = FakeResponse(200, {"$id": "appwrite-user-123"})

    def __init__(self, *args, **kwargs):
        self.kwargs = kwargs
        self.request_args = None

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False

    async def get(self, url, headers):
        self.request_args = (url, headers)
        return self.response


class AppwriteJwtAuthTests(unittest.IsolatedAsyncioTestCase):
    async def test_missing_project_configuration_fails_closed(self):
        with patch.dict(os.environ, {"APPWRITE_PROJECT_ID": ""}):
            with self.assertRaises(HTTPException) as raised:
                await require_user(None)
        self.assertEqual(raised.exception.status_code, 503)
        self.assertEqual(raised.exception.detail["code"], "AUTH_NOT_CONFIGURED")

    async def test_missing_bearer_token_is_rejected(self):
        with patch.dict(os.environ, {"APPWRITE_PROJECT_ID": "dwani"}):
            with self.assertRaises(HTTPException) as raised:
                await require_user(None)
        self.assertEqual(raised.exception.status_code, 401)

    async def test_valid_appwrite_jwt_resolves_user_id(self):
        fake_client = FakeAsyncClient()
        with (
            patch.dict(os.environ, {
                "APPWRITE_ENDPOINT": "https://sgp.cloud.appwrite.io/v1",
                "APPWRITE_PROJECT_ID": "dwani",
            }),
            patch("auth.httpx.AsyncClient", return_value=fake_client),
            patch("auth.database.ensure_user", new_callable=AsyncMock) as ensure_user,
        ):
            user = await require_user(
                HTTPAuthorizationCredentials(scheme="Bearer", credentials="short-lived-user-jwt")
            )

        self.assertEqual(user.id, "appwrite-user-123")
        self.assertEqual(user.subject, "appwrite-user-123")
        self.assertEqual(
            fake_client.request_args[0],
            "https://sgp.cloud.appwrite.io/v1/account",
        )
        self.assertEqual(
            fake_client.request_args[1],
            {
                "X-Appwrite-Project": "dwani",
                "X-Appwrite-JWT": "short-lived-user-jwt",
            },
        )
        ensure_user.assert_awaited_once_with("appwrite-user-123")

    async def test_expired_or_revoked_jwt_returns_401(self):
        fake_client = FakeAsyncClient()
        fake_client.response = FakeResponse(401, {"message": "JWT expired"})
        with (
            patch.dict(os.environ, {"APPWRITE_PROJECT_ID": "dwani"}),
            patch("auth.httpx.AsyncClient", return_value=fake_client),
        ):
            with self.assertRaises(HTTPException) as raised:
                await require_user(
                    HTTPAuthorizationCredentials(scheme="Bearer", credentials="expired-token")
                )
        self.assertEqual(raised.exception.status_code, 401)
        self.assertEqual(raised.exception.detail["code"], "INVALID_TOKEN")

    async def test_appwrite_outage_returns_503(self):
        fake_client = FakeAsyncClient()
        fake_client.response = FakeResponse(500, {"message": "Unavailable"})
        with (
            patch.dict(os.environ, {"APPWRITE_PROJECT_ID": "dwani"}),
            patch("auth.httpx.AsyncClient", return_value=fake_client),
        ):
            with self.assertRaises(HTTPException) as raised:
                await require_user(
                    HTTPAuthorizationCredentials(scheme="Bearer", credentials="user-token")
                )
        self.assertEqual(raised.exception.status_code, 503)
        self.assertEqual(raised.exception.detail["code"], "AUTH_PROVIDER_UNAVAILABLE")


if __name__ == "__main__":
    unittest.main()
