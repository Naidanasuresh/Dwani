"""Dwani Cloud API v1 runtime.

The ASR endpoint remains unavailable until a server-side provider adapter is
configured. It deliberately does not accept or persist audio in this stage.
"""
from __future__ import annotations

import logging
import os
import uuid
from contextlib import asynccontextmanager
from datetime import date, datetime, timezone
from typing import AsyncIterator

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from auth import AuthenticatedUser, require_user
from db import database

logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"))
logger = logging.getLogger("dwani.api")


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    try:
        await database.connect()
        logger.info("database pool initialized")
    except Exception as exc:
        # Keep liveness available while readiness correctly reports failure.
        logger.error("database initialization failed: %s", type(exc).__name__)
    yield
    await database.close()


app = FastAPI(
    title="Dwani Cloud API",
    version="1.0.0",
    description="Cloud API for Dwani multilingual speech productivity.",
    docs_url="/docs" if os.getenv("API_DOCS_ENABLED", "false").lower() == "true" else None,
    redoc_url=None,
    lifespan=lifespan,
)

def resolve_usage_period(
    period_start: date | None,
    period_end: date | None,
    today: date | None = None,
) -> tuple[date, date]:
    current_day = today or datetime.now(timezone.utc).date()
    start = period_start or current_day.replace(day=1)
    end = period_end or current_day
    if start > end:
        raise ValueError("The from date must be on or before the to date.")
    if (end - start).days > 366:
        raise ValueError("Usage queries are limited to 367 calendar days.")
    return start, end



class Liveness(BaseModel):
    status: str = "alive"


class Readiness(BaseModel):
    status: str
    dependencies: dict[str, str]


class UsageSummary(BaseModel):
    periodStart: date
    periodEnd: date
    requestCount: int
    audioDurationMs: int
    estimatedCostMicrousd: int | None


@app.middleware("http")
async def request_id_middleware(request: Request, call_next):
    request_id = request.headers.get("x-request-id")
    try:
        request_id = str(uuid.UUID(request_id)) if request_id else str(uuid.uuid4())
    except (ValueError, TypeError, AttributeError):
        request_id = str(uuid.uuid4())

    request.state.request_id = request_id
    response = await call_next(request)
    response.headers["X-Request-ID"] = request_id
    return response


@app.exception_handler(HTTPException)
async def http_exception_handler(request: Request, exc: HTTPException):
    detail = exc.detail
    if not isinstance(detail, dict):
        detail = {"code": "REQUEST_FAILED", "message": str(detail)}
    body = {**detail, "requestId": getattr(request.state, "request_id", str(uuid.uuid4()))}
    return JSONResponse(status_code=exc.status_code, content=body, headers=exc.headers)


@app.get("/health/live", response_model=Liveness, tags=["Health"])
async def live() -> Liveness:
    return Liveness()


@app.get("/health/ready", response_model=Readiness, tags=["Health"])
async def ready() -> JSONResponse | Readiness:
    try:
        database_up = await database.ping()
    except Exception:
        database_up = False

    dependencies = {"database": "up" if database_up else "down"}
    if not database_up:
        return JSONResponse(
            status_code=503,
            content={"status": "not_ready", "dependencies": dependencies},
        )
    return Readiness(status="ready", dependencies=dependencies)


@app.get("/v1/usage/me", response_model=UsageSummary, tags=["Usage"])
async def get_my_usage(
    period_start: date | None = Query(default=None, alias="from"),
    period_end: date | None = Query(default=None, alias="to"),
    user: AuthenticatedUser = Depends(require_user),
):
    try:
        start, end = resolve_usage_period(period_start, period_end)
    except ValueError as exc:
        code = "INVALID_DATE_RANGE" if period_start and period_end and period_start > period_end else "DATE_RANGE_TOO_LARGE"
        raise HTTPException(
            status_code=400,
            detail={"code": code, "message": str(exc)},
        ) from None

    try:
        result = await database.usage_summary(uuid.UUID(user.id), start, end)
    except Exception:
        logger.exception("usage query failed")
        raise HTTPException(
            status_code=503,
            detail={"code": "DATABASE_UNAVAILABLE", "message": "Usage data is temporarily unavailable."},
        ) from None
    return result


@app.post("/v1/transcriptions", tags=["Transcription"])
async def transcribe(_: AuthenticatedUser = Depends(require_user)):
    raise HTTPException(
        status_code=503,
        detail={
            "code": "ASR_PROVIDER_NOT_CONFIGURED",
            "message": "Cloud transcription is not enabled yet. Use the available local speech provider.",
        },
    )


@app.get("/", include_in_schema=False)
async def root():
    return {"service": "dwani-cloud-api", "version": "1.0.0"}
