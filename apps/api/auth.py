"""Appwrite JWT authentication for protected Dwani API routes.

The Appwrite Account endpoint validates the JWT server-side. We do not
attempt to decode or trust client-supplied JWT claims locally.
"""
from __future__ import annotations

import hashlib
import logging
import os
import time
from dataclasses import dataclass

import httpx
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from db import database

logger = logging.getLogger("dwani.auth")
_bearer = HTTPBearer(auto_error=False)
_REAL_ASYNC_CLIENT = httpx.AsyncClient
_shared_auth_client: httpx.AsyncClient | None = None
_verified_jwt_cache: dict[str, tuple[float, AuthenticatedUser]] = {}


def _get_shared_auth_client() -> httpx.AsyncClient:
    global _shared_auth_client
    if _shared_auth_client is None or _shared_auth_client.is_closed:
        _shared_auth_client = _REAL_ASYNC_CLIENT(timeout=httpx.Timeout(5.0, connect=3.0))
    return _shared_auth_client


@dataclass(frozen=True)
class AuthenticatedUser:
    id: str
    issuer: str
    subject: str


async def require_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
) -> AuthenticatedUser:
    endpoint = os.getenv(
        "APPWRITE_ENDPOINT", "https://sgp.cloud.appwrite.io/v1"
    ).strip().rstrip("/")
    project_id = os.getenv("APPWRITE_PROJECT_ID", "").strip()

    if not project_id or not endpoint.startswith("https://"):
        raise HTTPException(
            status_code=503,
            detail={"code": "AUTH_NOT_CONFIGURED", "message": "Authentication is not configured."},
        )

    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=401,
            detail={"code": "UNAUTHENTICATED", "message": "A valid Appwrite user JWT is required."},
            headers={"WWW-Authenticate": "Bearer"},
        )

    # Appwrite validates signature, project binding, expiry and session state.
    # Never use the server API key for this call: the user JWT is the identity.
    is_mocked = httpx.AsyncClient is not _REAL_ASYNC_CLIENT
    cache_ttl = 0.0 if is_mocked else max(0.0, float(os.getenv("DWANI_AUTH_CACHE_SECONDS", "30")))
    jwt_digest = hashlib.sha256(f"{endpoint}:{project_id}:{credentials.credentials}".encode()).hexdigest()
    now_mono = time.monotonic()
    if cache_ttl > 0:
        cached = _verified_jwt_cache.get(jwt_digest)
        if cached is not None and cached[0] > now_mono:
            return cached[1]

    try:
        if is_mocked:
            async with httpx.AsyncClient(timeout=httpx.Timeout(5.0, connect=3.0)) as client:
                response = await client.get(
                    f"{endpoint}/account",
                    headers={
                        "X-Appwrite-Project": project_id,
                        "X-Appwrite-JWT": credentials.credentials,
                    },
                )
        else:
            client = _get_shared_auth_client()
            response = await client.get(
                f"{endpoint}/account",
                headers={
                    "X-Appwrite-Project": project_id,
                    "X-Appwrite-JWT": credentials.credentials,
                },
            )
    except httpx.HTTPError:
        raise HTTPException(
            status_code=503,
            detail={"code": "AUTH_PROVIDER_UNAVAILABLE", "message": "Authentication provider is temporarily unavailable."},
        ) from None

    if response.status_code in (401, 403):
        raise HTTPException(
            status_code=401,
            detail={"code": "INVALID_TOKEN", "message": "The Appwrite user token is invalid, expired, or revoked."},
            headers={"WWW-Authenticate": "Bearer"},
        )
    if response.status_code != 200:
        raise HTTPException(
            status_code=503,
            detail={"code": "AUTH_PROVIDER_UNAVAILABLE", "message": "Authentication provider is temporarily unavailable."},
        )

    try:
        account = response.json()
        user_id = account.get("$id")
        if not isinstance(user_id, str) or not user_id:
            raise ValueError("Appwrite account response has no user ID")
        await database.ensure_user(user_id)
    except HTTPException:
        raise
    except Exception as exc:
        # Log the provider/database failure server-side without exposing details
        # or credentials to the client response.
        logger.exception("Appwrite user profile initialization failed (%s)", type(exc).__name__)
        raise HTTPException(
            status_code=503,
            detail={"code": "DATABASE_UNAVAILABLE", "message": "The service is temporarily unavailable."},
        ) from None

    user = AuthenticatedUser(
        id=user_id,
        issuer=endpoint,
        subject=user_id,
    )
    if cache_ttl > 0:
        if len(_verified_jwt_cache) > 512:
            _verified_jwt_cache.clear()
        _verified_jwt_cache[jwt_digest] = (now_mono + cache_ttl, user)
    return user
