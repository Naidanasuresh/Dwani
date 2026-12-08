"""OIDC JWT verification for protected Dwani API routes."""
from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from typing import Any
from urllib.parse import urlparse

import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt import InvalidTokenError
from jwt import PyJWKClient

from db import database

_bearer = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class AuthenticatedUser:
    id: str
    issuer: str
    subject: str


@lru_cache(maxsize=4)
def _jwks_client(url: str) -> PyJWKClient:
    return PyJWKClient(url, cache_keys=True, max_cached_keys=16, timeout=5)


async def require_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
) -> AuthenticatedUser:
    issuer = os.getenv("AUTH_ISSUER", "").strip()
    audience = os.getenv("AUTH_AUDIENCE", "").strip()
    jwks_url = os.getenv("AUTH_JWKS_URL", "").strip()

    parsed_jwks_url = urlparse(jwks_url)
    if (
        not issuer
        or not audience
        or parsed_jwks_url.scheme != "https"
        or not parsed_jwks_url.netloc
    ):
        raise HTTPException(
            status_code=503,
            detail={"code": "AUTH_NOT_CONFIGURED", "message": "Authentication is not configured."},
        )

    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=401,
            detail={"code": "UNAUTHENTICATED", "message": "A valid access token is required."},
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        signing_key = _jwks_client(jwks_url).get_signing_key_from_jwt(
            credentials.credentials
        )
        claims: dict[str, Any] = jwt.decode(
            credentials.credentials,
            signing_key.key,
            algorithms=["RS256", "ES256"],
            audience=audience,
            issuer=issuer,
            options={"require": ["exp", "iat", "iss", "sub", "aud"]},
            leeway=30,
        )
        subject = claims.get("sub")
        token_issuer = claims.get("iss")
        if not isinstance(subject, str) or not subject or not isinstance(token_issuer, str):
            raise InvalidTokenError("Missing subject or issuer")
    except jwt.PyJWKClientConnectionError:
        raise HTTPException(
            status_code=503,
            detail={"code": "AUTH_PROVIDER_UNAVAILABLE", "message": "Authentication provider is temporarily unavailable."},
        ) from None
    except (InvalidTokenError, jwt.PyJWKClientError):
        raise HTTPException(
            status_code=401,
            detail={"code": "INVALID_TOKEN", "message": "The access token is invalid or expired."},
            headers={"WWW-Authenticate": "Bearer"},
        ) from None
    except Exception:
        # Network/JWKS outages must fail closed, but are not token failures.
        raise HTTPException(
            status_code=503,
            detail={"code": "AUTH_PROVIDER_UNAVAILABLE", "message": "Authentication provider is temporarily unavailable."},
        ) from None

    try:
        user_id = await database.ensure_user(token_issuer, subject)
    except Exception:
        raise HTTPException(
            status_code=503,
            detail={"code": "DATABASE_UNAVAILABLE", "message": "The service is temporarily unavailable."},
        ) from None

    return AuthenticatedUser(id=str(user_id), issuer=token_issuer, subject=subject)
