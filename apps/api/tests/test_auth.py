from __future__ import annotations

import os
import unittest
import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials

from auth import require_user


class JwtAuthTests(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        cls.public_key = cls.private_key.public_key()

    def make_token(self, **overrides: object) -> str:
        now = datetime.now(timezone.utc)
        claims = {
            "iss": "https://identity.example.test/",
            "aud": "dwani-api",
            "sub": "user-123",
            "iat": now,
            "exp": now + timedelta(minutes=5),
        }
        claims.update(overrides)
        return jwt.encode(claims, self.private_key, algorithm="RS256")

    async def test_missing_auth_configuration_fails_closed(self) -> None:
        with patch.dict(os.environ, {"AUTH_ISSUER": "", "AUTH_AUDIENCE": "", "AUTH_JWKS_URL": ""}):
            with self.assertRaises(HTTPException) as raised:
                await require_user(None)
        self.assertEqual(raised.exception.status_code, 503)
        self.assertEqual(raised.exception.detail["code"], "AUTH_NOT_CONFIGURED")

    async def test_valid_token_maps_external_identity(self) -> None:
        token = self.make_token()
        jwks = Mock()
        jwks.get_signing_key_from_jwt.return_value = SimpleNamespace(key=self.public_key)
        expected_id = uuid.uuid4()

        with (
            patch.dict(
                os.environ,
                {
                    "AUTH_ISSUER": "https://identity.example.test/",
                    "AUTH_AUDIENCE": "dwani-api",
                    "AUTH_JWKS_URL": "https://identity.example.test/.well-known/jwks.json",
                },
            ),
            patch("auth._jwks_client", return_value=jwks),
            patch("auth.database.ensure_user", new_callable=AsyncMock, return_value=expected_id) as ensure_user,
        ):
            user = await require_user(
                HTTPAuthorizationCredentials(scheme="Bearer", credentials=token)
            )

        self.assertEqual(user.id, str(expected_id))
        self.assertEqual(user.subject, "user-123")
        ensure_user.assert_awaited_once_with("https://identity.example.test/", "user-123")

    async def test_wrong_audience_is_rejected(self) -> None:
        token = self.make_token(aud="another-api")
        jwks = Mock()
        jwks.get_signing_key_from_jwt.return_value = SimpleNamespace(key=self.public_key)

        with (
            patch.dict(
                os.environ,
                {
                    "AUTH_ISSUER": "https://identity.example.test/",
                    "AUTH_AUDIENCE": "dwani-api",
                    "AUTH_JWKS_URL": "https://identity.example.test/.well-known/jwks.json",
                },
            ),
            patch("auth._jwks_client", return_value=jwks),
        ):
            with self.assertRaises(HTTPException) as raised:
                await require_user(
                    HTTPAuthorizationCredentials(scheme="Bearer", credentials=token)
                )

        self.assertEqual(raised.exception.status_code, 401)

    async def test_jwks_network_failure_returns_503(self) -> None:
        token = self.make_token()
        jwks = Mock()
        jwks.get_signing_key_from_jwt.side_effect = jwt.PyJWKClientConnectionError("offline")

        with (
            patch.dict(
                os.environ,
                {
                    "AUTH_ISSUER": "https://identity.example.test/",
                    "AUTH_AUDIENCE": "dwani-api",
                    "AUTH_JWKS_URL": "https://identity.example.test/.well-known/jwks.json",
                },
            ),
            patch("auth._jwks_client", return_value=jwks),
        ):
            with self.assertRaises(HTTPException) as raised:
                await require_user(
                    HTTPAuthorizationCredentials(scheme="Bearer", credentials=token)
                )

        self.assertEqual(raised.exception.status_code, 503)
        self.assertEqual(raised.exception.detail["code"], "AUTH_PROVIDER_UNAVAILABLE")

    async def test_invalid_signature_is_rejected(self) -> None:
        token = self.make_token()
        other_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        jwks = Mock()
        jwks.get_signing_key_from_jwt.return_value = SimpleNamespace(key=other_key.public_key())

        with (
            patch.dict(
                os.environ,
                {
                    "AUTH_ISSUER": "https://identity.example.test/",
                    "AUTH_AUDIENCE": "dwani-api",
                    "AUTH_JWKS_URL": "https://identity.example.test/.well-known/jwks.json",
                },
            ),
            patch("auth._jwks_client", return_value=jwks),
        ):
            with self.assertRaises(HTTPException) as raised:
                await require_user(
                    HTTPAuthorizationCredentials(scheme="Bearer", credentials=token)
                )

        self.assertEqual(raised.exception.status_code, 401)
        self.assertEqual(raised.exception.detail["code"], "INVALID_TOKEN")


if __name__ == "__main__":
    unittest.main()
