"""Dwani Cloud API v1 runtime.

The cloud ASR path is disabled by default. When explicitly enabled, audio is
validated in memory and sent to the configured server-side provider without
being written to Dwani's persistent storage.
"""
from __future__ import annotations

import json
import logging
import os
import time
import uuid
from contextlib import asynccontextmanager
from datetime import date, datetime, timezone
from pathlib import Path
from typing import AsyncIterator

import httpx
from dotenv import load_dotenv
from fastapi import Depends, FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field


def load_local_env(env_path: Path | None = None) -> bool:
    """Load local .env without overriding existing process/container variables."""
    target = env_path or Path(__file__).resolve().with_name(".env")
    if not target.is_file():
        return False
    return bool(load_dotenv(dotenv_path=target, override=False))


load_local_env()

from auth import AuthenticatedUser, require_user
from db import database
from ai_gateway import (
    TextProviderError,
    TextTaskRequest,
    TextTaskResponse,
    text_task_router,
)
from translation_service import (
    TranslateRequest,
    TranslateResponse,
    TranslationProviderError,
    translation_service,
)
from sarvam_provider import (
    SarvamProvider,
    SarvamProviderError,
    inspect_wav,
    resolve_sarvam_options,
)

logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"))
logger = logging.getLogger("dwani.api")
sarvam_provider = SarvamProvider()


class RequestBodyTooLarge(Exception):
    pass


class RequestBodyLimitMiddleware:
    """Bound multipart upload bytes before FastAPI parses/spools the file."""

    def __init__(self, app, max_body_bytes: int) -> None:
        self.app = app
        self.max_body_bytes = max_body_bytes

    async def __call__(self, scope, receive, send):
        if (
            scope["type"] != "http"
            or scope.get("method") != "POST"
            or scope.get("path") != "/v1/transcriptions"
        ):
            await self.app(scope, receive, send)
            return

        request_id = str(uuid.uuid4())
        headers = dict(scope.get("headers", []))
        try:
            declared_length = int(headers.get(b"content-length", b"0"))
        except (TypeError, ValueError):
            declared_length = 0

        async def reject() -> None:
            body = json.dumps({
                "code": "PAYLOAD_TOO_LARGE",
                "message": "The audio upload exceeds the configured request limit.",
                "requestId": request_id,
            }).encode("utf-8")
            await send({
                "type": "http.response.start",
                "status": 413,
                "headers": [
                    (b"content-type", b"application/json"),
                    (b"content-length", str(len(body)).encode("ascii")),
                    (b"x-request-id", request_id.encode("ascii")),
                ],
            })
            await send({"type": "http.response.body", "body": body})

        if declared_length > self.max_body_bytes:
            await reject()
            return

        received = 0
        response_started = False

        async def limited_receive():
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > self.max_body_bytes:
                    raise RequestBodyTooLarge()
            return message

        async def tracked_send(message):
            nonlocal response_started
            if message["type"] == "http.response.start":
                response_started = True
            await send(message)

        try:
            await self.app(scope, limited_receive, tracked_send)
        except RequestBodyTooLarge:
            if not response_started:
                await reject()


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    app.state.http_client = httpx.AsyncClient(
        timeout=httpx.Timeout(60.0, connect=5.0),
        follow_redirects=False,
    )
    try:
        await database.connect()
        logger.info("database pool initialized")
    except Exception as exc:
        # Keep liveness available while readiness correctly reports failure.
        logger.error("database initialization failed: %s", type(exc).__name__)
    yield
    await database.close()
    await app.state.http_client.aclose()


app = FastAPI(
    title="Dwani Cloud API",
    version="1.0.0",
    description="Cloud API for Dwani multilingual speech productivity.",
    docs_url="/docs" if os.getenv("API_DOCS_ENABLED", "false").lower() == "true" else None,
    redoc_url=None,
    lifespan=lifespan,
)

# The desktop WebView calls the loopback API with a bearer JWT. No cookies or
# wildcard origins are needed; keep the allow-list explicit and configurable.
_default_cors_origins = "http://localhost:1420,http://127.0.0.1:1420,http://tauri.localhost,https://tauri.localhost,http://localhost"
_cors_origins = [
    origin.strip()
    for origin in os.getenv("DWANI_CORS_ORIGINS", _default_cors_origins).split(",")
    if origin.strip()
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "Accept", "Idempotency-Key"],
)
try:
    _max_audio_bytes = int(os.getenv("MAX_AUDIO_BYTES", "10485760"))
except ValueError:
    _max_audio_bytes = 10 * 1024 * 1024
app.add_middleware(
    RequestBodyLimitMiddleware,
    max_body_bytes=max(1, _max_audio_bytes) + 256 * 1024,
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


class CloudAudioConsentRequest(BaseModel):
    accepted: bool
    disclosureVersion: str | None = Field(default=None, max_length=64)


class CloudAudioConsentResponse(BaseModel):
    accepted: bool
    disclosureVersion: str | None
    consentedAt: datetime | None


class TranscriptionResponse(BaseModel):
    requestId: uuid.UUID
    transcript: str
    language: str | None
    languageProbability: float | None
    provider: str
    providerRequestId: str | None
    outputMode: str
    processingMs: int
    audioDurationMs: int


@app.middleware("http")
async def request_id_middleware(request: Request, call_next):
    # Always generate a server-owned ID: client-supplied IDs must not collide
    # with the unique usage_events.request_id key.
    request_id = str(uuid.uuid4())
    request.state.request_id = request_id
    response = await call_next(request)
    response.headers["X-Request-ID"] = request_id
    return response


@app.exception_handler(RequestBodyTooLarge)
async def request_body_too_large_handler(request: Request, _: RequestBodyTooLarge):
    body = {
        "code": "PAYLOAD_TOO_LARGE",
        "message": "The audio upload exceeds the configured request limit.",
        "requestId": getattr(request.state, "request_id", str(uuid.uuid4())),
    }
    return JSONResponse(status_code=413, content=body)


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
        code = "INVALID_DATE_RANGE" if "on or before" in str(exc) else "DATE_RANGE_TOO_LARGE"
        raise HTTPException(
            status_code=400,
            detail={"code": code, "message": str(exc)},
        ) from None

    try:
        result = await database.usage_summary(user.id, start, end)
    except Exception:
        logger.exception("usage query failed")
        raise HTTPException(
            status_code=503,
            detail={"code": "DATABASE_UNAVAILABLE", "message": "Usage data is temporarily unavailable."},
        ) from None
    return result


@app.get(
    "/v1/privacy/cloud-audio-consent",
    response_model=CloudAudioConsentResponse,
    tags=["Privacy"],
)
async def get_cloud_audio_consent(
    user: AuthenticatedUser = Depends(require_user),
):
    try:
        return await database.get_cloud_audio_consent(user.id)
    except Exception:
        raise HTTPException(
            status_code=503,
            detail={"code": "DATABASE_UNAVAILABLE", "message": "Privacy preferences are temporarily unavailable."},
        ) from None


@app.put(
    "/v1/privacy/cloud-audio-consent",
    response_model=CloudAudioConsentResponse,
    tags=["Privacy"],
)
async def update_cloud_audio_consent(
    consent: CloudAudioConsentRequest,
    user: AuthenticatedUser = Depends(require_user),
):
    disclosure_version = (
        consent.disclosureVersion.strip()
        if consent.disclosureVersion is not None
        else None
    )
    if consent.accepted and not disclosure_version:
        raise HTTPException(
            status_code=400,
            detail={"code": "DISCLOSURE_VERSION_REQUIRED", "message": "A disclosure version is required when granting cloud audio consent."},
        )
    try:
        return await database.set_cloud_audio_consent(
            user.id,
            consent.accepted,
            disclosure_version,
        )
    except Exception:
        raise HTTPException(
            status_code=503,
            detail={"code": "DATABASE_UNAVAILABLE", "message": "Privacy preferences could not be saved."},
        ) from None


ALLOWED_WAV_MIME_TYPES = {
    "audio/wav",
    "audio/x-wav",
    "audio/wave",
    "audio/vnd.wave",
}


def is_allowed_wav_mime_type(content_type: str | None) -> bool:
    if not content_type:
        return False
    base_type = content_type.split(";", 1)[0].strip().lower()
    return base_type in ALLOWED_WAV_MIME_TYPES


@app.post(
    "/v1/transcriptions",
    response_model=TranscriptionResponse,
    tags=["Transcription"],
)
async def transcribe(
    request: Request,
    audio: UploadFile = File(...),
    language: str = Form(...),
    output_mode: str | None = Form(default=None, alias="outputMode"),
    user: AuthenticatedUser = Depends(require_user),
):
    if os.getenv("CLOUD_ASR_ENABLED", "false").strip().lower() not in {"1", "true", "yes"}:
        await audio.close()
        raise HTTPException(
            status_code=503,
            detail={
                "code": "CLOUD_ASR_DISABLED",
                "message": "Cloud transcription is currently disabled. Use the available local speech provider.",
            },
        )

    # Sarvam's terms and data-retention settings must be confirmed for
    # Dwani's end-user SaaS model before this provider can serve customers.
    end_user_terms_approved = os.getenv(
        "SARVAM_END_USER_TERMS_APPROVED", "false"
    ).strip().lower() in {"1", "true", "yes"}
    ephemeral_retention_confirmed = os.getenv(
        "SARVAM_EPHEMERAL_RETENTION_CONFIRMED", "false"
    ).strip().lower() in {"1", "true", "yes"}
    if not end_user_terms_approved or not ephemeral_retention_confirmed:
        await audio.close()
        raise HTTPException(
            status_code=503,
            detail={
                "code": "SARVAM_COMPLIANCE_NOT_CONFIRMED",
                "message": "The provider's end-user SaaS terms and ephemeral audio-retention settings must be confirmed before cloud transcription is enabled.",
            },
        )

    try:
        consent = await database.get_cloud_audio_consent(user.id)
    except Exception:
        await audio.close()
        raise HTTPException(
            status_code=503,
            detail={"code": "DATABASE_UNAVAILABLE", "message": "The service is temporarily unavailable."},
        ) from None

    if not consent["accepted"]:
        await audio.close()
        raise HTTPException(
            status_code=403,
            detail={
                "code": "CLOUD_AUDIO_CONSENT_REQUIRED",
                "message": "Explicit cloud audio-processing consent is required before transcription.",
            },
        )

    try:
        user_rpm = max(1, int(os.getenv("CLOUD_ASR_USER_RPM", "10")))
        max_audio_bytes = max(1, int(os.getenv("MAX_AUDIO_BYTES", "10485760")))
    except ValueError:
        await audio.close()
        raise HTTPException(
            status_code=503,
            detail={"code": "CLOUD_ASR_CONFIGURATION_INVALID", "message": "Cloud transcription is not configured correctly."},
        ) from None

    try:
        request_count = await database.consume_user_rate_limit(user.id)
    except Exception:
        await audio.close()
        raise HTTPException(
            status_code=503,
            detail={"code": "DATABASE_UNAVAILABLE", "message": "The service is temporarily unavailable."},
        ) from None

    if request_count > user_rpm:
        await audio.close()
        retry_after = max(1, 60 - datetime.now(timezone.utc).second)
        raise HTTPException(
            status_code=429,
            detail={"code": "USER_RATE_LIMITED", "message": "Too many transcription requests. Please retry shortly."},
            headers={"Retry-After": str(retry_after)},
        )

    if not is_allowed_wav_mime_type(audio.content_type):
        await audio.close()
        raise HTTPException(
            status_code=400,
            detail={
                "code": "INVALID_TRANSCRIPTION_INPUT",
                "message": "Unsupported audio MIME type. Only WAV audio (audio/wav) is supported.",
            },
        )

    try:
        audio_bytes = await audio.read(max_audio_bytes + 1)
    finally:
        await audio.close()

    if len(audio_bytes) > max_audio_bytes:
        raise HTTPException(
            status_code=413,
            detail={"code": "AUDIO_TOO_LARGE", "message": "The audio file exceeds the configured upload limit."},
        )

    try:
        audio_metadata = inspect_wav(audio_bytes)
        language_code, resolved_mode = resolve_sarvam_options(language, output_mode)
    except ValueError as exc:
        raise HTTPException(
            status_code=400,
            detail={"code": "INVALID_TRANSCRIPTION_INPUT", "message": str(exc)},
        ) from None

    started = time.perf_counter()
    request_id = uuid.UUID(request.state.request_id)
    provider_id = "sarvam_saaras_v4"
    usage_language = language_code

    # Reserve a metadata-only usage row before calling the billable provider.
    # If the process stops mid-request, the attempt is still visible in usage.
    try:
        await database.record_usage_event(
            request_id, user.id, provider_id, usage_language,
            audio_metadata.duration_ms, 0, "failed",
        )
    except Exception:
        logger.exception("failed to reserve ASR usage event")
        raise HTTPException(
            status_code=503,
            detail={"code": "USAGE_METERING_UNAVAILABLE", "message": "Transcription is temporarily unavailable because usage metering is offline."},
        ) from None

    try:
        result = await sarvam_provider.transcribe(
            request.app.state.http_client,
            audio_bytes,
            language_code,
            resolved_mode,
        )
    except SarvamProviderError as exc:
        processing_ms = int((time.perf_counter() - started) * 1000)
        try:
            await database.update_usage_event(
                request_id, usage_language, processing_ms, "failed",
            )
        except Exception:
            logger.exception("failed to finalize failed ASR usage event")
        raise HTTPException(
            status_code=exc.status_code,
            detail={"code": exc.code, "message": exc.message},
        ) from None

    processing_ms = int((time.perf_counter() - started) * 1000)
    detected_language = result.language_code or (
        None if language_code == "unknown" else language_code
    )
    usage_language = detected_language or "unknown"

    try:
        await database.update_usage_event(
            request_id, usage_language, processing_ms, "succeeded",
        )
    except Exception:
        # The pre-call usage row remains counted as a failed attempt. Do not
        # discard a successful transcript because final metadata update failed.
        logger.exception("failed to finalize successful ASR usage event")

    # Audio bytes are request-scoped memory only; no audio or transcript is logged.
    return TranscriptionResponse(
        requestId=request_id,
        transcript=result.transcript,
        language=detected_language,
        languageProbability=result.language_probability,
        provider=provider_id,
        providerRequestId=result.provider_request_id,
        outputMode=resolved_mode,
        processingMs=processing_ms,
        audioDurationMs=audio_metadata.duration_ms,
    )



@app.post(
    "/v1/text-tasks",
    response_model=TextTaskResponse,
    tags=["AI Text"],
)
async def run_text_task(
    request: Request,
    body: TextTaskRequest,
    user: AuthenticatedUser = Depends(require_user),
):
    """Run one explicit text task through the configured model route."""
    if not text_task_router.provider.is_configured(body.task):
        raise HTTPException(
            status_code=503,
            detail={"code": "TEXT_INFERENCE_NOT_CONFIGURED", "message": "Text AI is not configured yet."},
        )

    try:
        consent = await database.get_cloud_audio_consent(user.id)
    except Exception:
        raise HTTPException(
            status_code=503,
            detail={"code": "PRIVACY_PREFERENCES_UNAVAILABLE", "message": "Privacy preferences are temporarily unavailable."},
        ) from None
    if not consent["accepted"]:
        raise HTTPException(
            status_code=403,
            detail={"code": "CLOUD_PROCESSING_CONSENT_REQUIRED", "message": "Explicit cloud-processing consent is required before sending transcript text to Dwani's AI service."},
        )

    try:
        user_rpm = max(1, int(os.getenv("CLOUD_TEXT_USER_RPM", "30")))
        request_count = await database.consume_user_rate_limit(user.id)
    except Exception:
        raise HTTPException(
            status_code=503,
            detail={"code": "RATE_LIMIT_UNAVAILABLE", "message": "AI text processing is temporarily unavailable."},
        ) from None
    if request_count > user_rpm:
        retry_after = max(1, 60 - datetime.now(timezone.utc).second)
        raise HTTPException(
            status_code=429,
            detail={"code": "USER_RATE_LIMITED", "message": "Too many AI requests. Please retry shortly."},
            headers={"Retry-After": str(retry_after)},
        )

    request_id = uuid.UUID(request.state.request_id)
    started = time.perf_counter()
    provider_name = text_task_router.provider.provider_name
    model_name = text_task_router.provider.model_for(body.task)
    language_code = body.sourceLanguage or "unknown"
    try:
        await database.record_usage_event(
            request_id, user.id, provider_name, language_code, 0, 0, "failed",
        )
    except Exception:
        logger.exception("failed to reserve AI text usage event")
        raise HTTPException(
            status_code=503,
            detail={"code": "USAGE_METERING_UNAVAILABLE", "message": "AI processing is unavailable because usage metering is offline."},
        ) from None

    try:
        output, provider_name, model_name = await text_task_router.execute(
            request.app.state.http_client, body,
        )
    except TextProviderError as exc:
        processing_ms = int((time.perf_counter() - started) * 1000)
        try:
            await database.update_usage_event(request_id, language_code, processing_ms, "failed")
        except Exception:
            logger.exception("failed to finalize failed AI text usage event")
        raise HTTPException(
            status_code=503,
            detail={"code": "TEXT_PROVIDER_UNAVAILABLE", "message": str(exc)},
        ) from None

    processing_ms = int((time.perf_counter() - started) * 1000)
    try:
        await database.update_usage_event(request_id, language_code, processing_ms, "succeeded")
    except Exception:
        logger.exception("failed to finalize successful AI text usage event")

    return TextTaskResponse(
        requestId=str(request_id), task=body.task, text=output,
        provider=provider_name, model=model_name, processingMs=processing_ms,
    )


@app.post(
    "/v1/translate",
    response_model=TranslateResponse,
    tags=["Translation"],
)
async def translate_text(
    request: Request,
    body: TranslateRequest,
    user: AuthenticatedUser = Depends(require_user),
):
    """Translate text explicitly through the configured replaceable translation provider."""
    if not translation_service.is_configured():
        raise HTTPException(
            status_code=503,
            detail={"code": "TRANSLATION_NOT_CONFIGURED", "message": "Cloud translation is not configured yet."},
        )

    try:
        consent = await database.get_cloud_audio_consent(user.id)
    except Exception:
        raise HTTPException(
            status_code=503,
            detail={"code": "PRIVACY_PREFERENCES_UNAVAILABLE", "message": "Privacy preferences are temporarily unavailable."},
        ) from None
    if not consent["accepted"]:
        raise HTTPException(
            status_code=403,
            detail={"code": "CLOUD_PROCESSING_CONSENT_REQUIRED", "message": "Explicit cloud-processing consent is required before sending text to Dwani's translation service."},
        )

    try:
        user_rpm = max(1, int(os.getenv("CLOUD_TEXT_USER_RPM", "30")))
        request_count = await database.consume_user_rate_limit(user.id)
    except Exception:
        raise HTTPException(
            status_code=503,
            detail={"code": "RATE_LIMIT_UNAVAILABLE", "message": "Translation is temporarily unavailable."},
        ) from None
    if request_count > user_rpm:
        retry_after = max(1, 60 - datetime.now(timezone.utc).second)
        raise HTTPException(
            status_code=429,
            detail={"code": "USER_RATE_LIMITED", "message": "Too many translation requests. Please retry shortly."},
            headers={"Retry-After": str(retry_after)},
        )

    idempotency_key = request.headers.get("Idempotency-Key", "").strip()
    request_id = (
        uuid.uuid5(uuid.NAMESPACE_URL, f"{user.id}:{idempotency_key}")
        if idempotency_key
        else uuid.UUID(request.state.request_id)
    )
    started = time.perf_counter()
    provider_name = translation_service.provider.provider_name
    language_pair = f"{body.source_language or 'auto'}->{body.target_language}"
    try:
        await database.record_usage_event(
            request_id, user.id, provider_name, language_pair, 0, 0, "failed",
        )
    except Exception:
        logger.exception("failed to reserve translation usage event")
        raise HTTPException(
            status_code=503,
            detail={"code": "USAGE_METERING_UNAVAILABLE", "message": "Translation is unavailable because usage metering is offline."},
        ) from None

    try:
        translated, provider_name, model_name = await translation_service.translate(
            request.app.state.http_client, body,
        )
    except TranslationProviderError as exc:
        processing_ms = int((time.perf_counter() - started) * 1000)
        try:
            await database.update_usage_event(request_id, language_pair, processing_ms, "failed")
        except Exception:
            logger.exception("failed to finalize failed translation usage event")
        raise HTTPException(
            status_code=exc.status_code,
            detail={"code": exc.code, "message": exc.message},
        ) from None

    processing_ms = int((time.perf_counter() - started) * 1000)
    try:
        await database.update_usage_event(request_id, language_pair, processing_ms, "succeeded")
    except Exception:
        logger.exception("failed to finalize successful translation usage event")

    return TranslateResponse(
        translated_text=translated,
        source_language=body.source_language or "auto",
        target_language=body.target_language,
        provider=provider_name,
        model=model_name,
        route=model_name,
        processing_duration_ms=processing_ms,
        request_id=str(request_id),
    )

@app.get("/", include_in_schema=False)
async def root():
    return {"service": "dwani-cloud-api", "version": "1.0.0"}
