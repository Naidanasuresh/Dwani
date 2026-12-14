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
from typing import Any, AsyncIterator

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


BACKEND_BUILD_ID = "conv-router-v2-4509e0d"
CONVERSION_ROUTER_VERSION = "2.0.0"


class Liveness(BaseModel):
    status: str = "alive"
    backendBuildId: str = BACKEND_BUILD_ID
    conversionRouterVersion: str = CONVERSION_ROUTER_VERSION
    apiPid: int = Field(default_factory=os.getpid)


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
    model: str = "saaras:v4"
    providerRequestId: str | None
    outputMode: str
    rawTranscript: str | None = None
    romanizedApplied: bool = False
    conversionApplied: bool = False
    conversionCompleted: bool = False
    conversionRule: str | None = None
    operationsExecuted: list[str] | None = None
    targetScript: str | None = None
    intermediateTranslatedText: str | None = None
    rawTransliteratedTranscript: str | None = None
    validationStatus: str | None = None
    finalOutputSource: str = "sarvam_cloud"
    translationProvider: str | None = None
    translationModel: str | None = None
    transliterationProvider: str | None = None
    conversion: dict[str, Any] | None = None
    backendBuildId: str = BACKEND_BUILD_ID
    conversionRouterVersion: str = CONVERSION_ROUTER_VERSION
    apiPid: int = Field(default_factory=os.getpid)
    correlationId: str | None = None
    processingMs: int
    sarvamApiLatencyMs: int | None = None
    audioDurationMs: int
    stageTimingsMs: dict[str, int] | None = None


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
    target_language: str | None = Form(default=None, alias="targetLanguage"),
    target_script: str | None = Form(default=None, alias="targetScript"),
    processing_mode: str = Form(default="auto", alias="processingMode"),
    correlation_id: str | None = Form(default=None, alias="correlationId"),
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

    consent_started = time.perf_counter()
    try:
        consent = await database.get_cloud_audio_consent(user.id)
    except Exception:
        await audio.close()
        raise HTTPException(
            status_code=503,
            detail={"code": "DATABASE_UNAVAILABLE", "message": "The service is temporarily unavailable."},
        ) from None
    consent_ms = int((time.perf_counter() - consent_started) * 1000)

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

    rate_started = time.perf_counter()
    try:
        request_count = await database.consume_user_rate_limit(user.id)
    except Exception:
        await audio.close()
        raise HTTPException(
            status_code=503,
            detail={"code": "DATABASE_UNAVAILABLE", "message": "The service is temporarily unavailable."},
        ) from None
    rate_limit_ms = int((time.perf_counter() - rate_started) * 1000)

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

    from language_conversion import (
        ConversionRouteError,
        resolve_conversion_route,
        resolve_language_metadata,
    )

    if processing_mode.strip().lower() == "translate" and (target_language or "").strip():
        # Translate mode must always transcribe speech in native/original script first,
        # never using Saaras "codemix" as a substitute for conversion.
        resolved_mode = "transcribe"
    elif processing_mode.strip().lower() not in {"raw", "clean"} and (target_language or "").strip():
        pre_src_meta = resolve_language_metadata(language)
        pre_tgt_meta = resolve_language_metadata(target_language)
        if pre_src_meta is not None and (
            pre_tgt_meta is None
            or pre_src_meta.canonical_code != pre_tgt_meta.canonical_code
        ):
            resolved_mode = "transcribe"

    started = time.perf_counter()
    request_id = uuid.UUID(request.state.request_id)
    provider_id = "sarvam_saaras_v4"
    usage_language = language_code

    # Reserve a metadata-only usage row before calling the billable provider.
    # If the process stops mid-request, the attempt is still visible in usage.
    reserve_started = time.perf_counter()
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
    usage_reserve_ms = int((time.perf_counter() - reserve_started) * 1000)

    try:
        result = await sarvam_provider.transcribe(
            request.app.state.http_client,
            audio_bytes,
            language_code,
            resolved_mode,
        )
    except SarvamProviderError as exc:
            # Reaching this point means every operation required by the resolved route
        # completed successfully, including the no-op identity route.
        conversion_completed = True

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

    raw_sarvam_transcript = result.transcript
    final_transcript = result.transcript
    transliteration_ms = 0
    translation_ms = 0
    romanized_applied = False
    conversion_applied = False
    conversion_completed = False
    conversion_rule: str | None = "RULE_A_IDENTITY"
    operations_executed: list[str] = ["asr"]
    resolved_target_script: str | None = None
    intermediate_translated: str | None = None
    raw_transliterated_transcript: str | None = None
    validation_status: str | None = None
    translation_provider_used: str | None = None
    translation_model_used: str | None = None
    transliteration_provider_used: str | None = None
    conversion_summary: dict[str, Any] | None = None

    detected_language = result.language_code or (
        None if language_code == "unknown" else language_code
    )
    from translation_service import (
        SarvamMayuraTranslationProvider,
        TranslateRequest,
        TranslationProviderError,
        _INDIC_RUN_RE,
        _detect_script_source,
        _transliterate_preserving_english,
        active_transliteration_provider,
        detect_romanized_variant,
        detect_tenglish,
        validate_translation_output,
    )

    roman_variants = {
        "tenglish",
        "hinglish",
        "tamlish",
        "tanglish",
        "tamilish",
        "kanglish",
        "manglish",
        "malayamish",
    }
    has_explicit_conversion = (
        processing_mode.strip().lower() not in {"raw", "clean"}
        and bool((target_language or "").strip())
    )
    wants_same_lang_roman = (
        language.strip().lower() in roman_variants
        or (target_script or "").strip().lower() in {"roman", "latn", "latin"}
    )

    if has_explicit_conversion or wants_same_lang_roman:
        effective_src_for_route = detected_language or (
            language if language.strip().lower() not in {"auto", "unknown"} else "auto"
        )
        if (
            has_explicit_conversion
            and language.strip().lower() not in roman_variants
            and effective_src_for_route not in {"auto", "en-IN"}
            and not _INDIC_RUN_RE.search(raw_sarvam_transcript)
            and not detect_tenglish(raw_sarvam_transcript)
            and detect_romanized_variant(raw_sarvam_transcript) is None
            and _detect_script_source(raw_sarvam_transcript) == "English"
        ):
            effective_src_for_route = "en-IN"
        if (target_language or "").strip():
            effective_tgt_for_route = (target_language or "").strip()
        elif language.strip().lower() in roman_variants:
            effective_tgt_for_route = language.strip()
        elif effective_src_for_route != "auto":
            effective_tgt_for_route = effective_src_for_route
        else:
            effective_tgt_for_route = language
        try:
            route = resolve_conversion_route(
                effective_src_for_route,
                effective_tgt_for_route,
                target_script,
                processing_mode="translate",
                include_asr=True,
                text_length=len(raw_sarvam_transcript),
            )
        except ConversionRouteError as exc:
            raise HTTPException(
                status_code=exc.status_code,
                detail={"code": exc.code, "message": exc.message},
            ) from None

        conversion_rule = route.rule
        operations_executed = list(route.operations)
        resolved_target_script = route.target_script
        translation_provider_used = route.translation_provider
        translation_model_used = route.translation_model
        conversion_summary = {
            "sourceLanguage": route.source_language,
            "targetLanguage": route.target_language,
            "targetScript": "roman" if route.target_is_roman else "native",
            "conversionRule": route.rule,
            "operationsExecuted": list(route.operations),
            "translationProvider": route.translation_provider,
            "translationModel": route.translation_model,
        }

        if route.rule == "RULE_A_IDENTITY":
            # Identity means the requested language/script already matches.
            # The conversion request is complete, but the transcript was not changed.
            conversion_applied = False
            validation_status = "passed_identity"
        elif route.rule == "RULE_B_TRANSLITERATE":
            src_code = route.transliteration_language or detected_language or "te-IN"
            src_meta_b = resolve_language_metadata(src_code)
            roman_label_b = (
                src_meta_b.roman_label if src_meta_b is not None else effective_tgt_for_route
            )
            if _INDIC_RUN_RE.search(raw_sarvam_transcript) and src_code not in {"unknown", "en-IN"}:
                tx_started = time.perf_counter()
                transliteration_provider_used = active_transliteration_provider(src_code)
                try:
                    final_transcript = await _transliterate_preserving_english(
                        request.app.state.http_client,
                        raw_sarvam_transcript,
                        src_code,
                    )
                    raw_transliterated_transcript = final_transcript
                    romanized_applied = True
                    conversion_applied = True
                except TranslationProviderError as exc:
                    raise HTTPException(
                        status_code=exc.status_code,
                        detail={"code": exc.code, "message": exc.message},
                    ) from None
                transliteration_ms = int((time.perf_counter() - tx_started) * 1000)
                ok_b, b_status = validate_translation_output(
                    raw_sarvam_transcript,
                    final_transcript,
                    src_meta_b.display_name if src_meta_b else "auto",
                    roman_label_b,
                    is_roman_target=True,
                    is_identity=False,
                )
                validation_status = b_status
                if not ok_b:
                    raise HTTPException(
                        status_code=502,
                        detail={
                            "code": "TRANSLATION_OUTPUT_INVALID",
                            "message": f"Romanized {roman_label_b} output failed validation ({b_status}).",
                        },
                    )
            elif not _INDIC_RUN_RE.search(raw_sarvam_transcript):
                transliteration_provider_used = active_transliteration_provider(src_code)
                raw_transliterated_transcript = raw_sarvam_transcript
                ok_b, b_status = validate_translation_output(
                    raw_sarvam_transcript,
                    raw_sarvam_transcript,
                    src_meta_b.display_name if src_meta_b else "auto",
                    roman_label_b,
                    is_roman_target=True,
                    is_identity=False,
                )
                validation_status = b_status
                if not ok_b:
                    raise HTTPException(
                        status_code=502,
                        detail={
                            "code": "TRANSLATION_OUTPUT_INVALID",
                            "message": f"Romanized {roman_label_b} output failed validation ({b_status}).",
                        },
                    )
                romanized_applied = True
                conversion_applied = True
        elif route.rule in {"RULE_C_TRANSLATE", "RULE_D_TRANSLATE_AND_TRANSLITERATE"}:
            src_meta = resolve_language_metadata(effective_src_for_route)
            src_name_for_val = src_meta.display_name if src_meta else "auto"
            tgt_name_for_val = route.translation_target_language or route.target_name
            tr_started = time.perf_counter()
            try:
                mayura = SarvamMayuraTranslationProvider()
                translated_native, used_tx_model = await mayura.translate(
                    request.app.state.http_client,
                    TranslateRequest.model_construct(
                        text=raw_sarvam_transcript,
                        source_language=src_name_for_val,
                        target_language=tgt_name_for_val,
                        target_script="native",
                        translation_mode=route.translation_mode or "modern-colloquial",
                    ),
                )
                translation_model_used = used_tx_model
            except TranslationProviderError as exc:
                raise HTTPException(
                    status_code=exc.status_code,
                    detail={"code": exc.code, "message": exc.message},
                ) from None
            translation_ms = int((time.perf_counter() - tr_started) * 1000)
            ok_native, native_status = validate_translation_output(
                raw_sarvam_transcript,
                translated_native,
                src_name_for_val,
                tgt_name_for_val,
                is_roman_target=False,
                is_identity=False,
            )
            if not ok_native:
                raise HTTPException(
                    status_code=502,
                    detail={
                        "code": "TRANSLATION_OUTPUT_INVALID",
                        "message": f"Intermediate {tgt_name_for_val} translation failed validation ({native_status}).",
                    },
                )
            intermediate_translated = translated_native
            final_transcript = translated_native
            conversion_applied = True
            validation_status = native_status

            if route.rule == "RULE_D_TRANSLATE_AND_TRANSLITERATE" and route.transliteration_language:
                tx_started = time.perf_counter()
                transliteration_provider_used = active_transliteration_provider(route.transliteration_language)
                try:
                    final_transcript = await _transliterate_preserving_english(
                        request.app.state.http_client,
                        translated_native,
                        route.transliteration_language,
                    )
                    raw_transliterated_transcript = final_transcript
                    romanized_applied = True
                except TranslationProviderError as exc:
                    raise HTTPException(
                        status_code=exc.status_code,
                        detail={"code": exc.code, "message": exc.message},
                    ) from None
                transliteration_ms = int((time.perf_counter() - tx_started) * 1000)

                tgt_meta_for_val = resolve_language_metadata(route.target_language)
                roman_val_target = (
                    tgt_meta_for_val.roman_label
                    if tgt_meta_for_val is not None
                    else effective_tgt_for_route
                )
                ok_roman, roman_status = validate_translation_output(
                    raw_sarvam_transcript,
                    final_transcript,
                    src_name_for_val,
                    roman_val_target,
                    is_roman_target=True,
                    is_identity=False,
                )
                validation_status = roman_status
                if not ok_roman:
                    raise HTTPException(
                        status_code=502,
                        detail={
                            "code": "TRANSLATION_OUTPUT_INVALID",
                            "message": f"Romanized {roman_val_target} output failed validation ({roman_status}).",
                        },
                    )
                if src_name_for_val == "Telugu" and route.target_name == "Hindi":
                    leaked_telugu = (
                        "repu",
                        "velthanu",
                        "vellanu",
                        "ayyaka",
                        "chesanu",
                        "cheyyi",
                        "office-ki",
                        "office-ku",
                    )
                    lowered_out = final_transcript.lower()
                    if any(tok in lowered_out for tok in leaked_telugu):
                        raise HTTPException(
                            status_code=502,
                            detail={
                                "code": "TRANSLATION_OUTPUT_INVALID",
                                "message": "Romanized Hindi output contained untranslated Telugu fragments.",
                            },
                        )

    processing_ms = int((time.perf_counter() - started) * 1000)
    usage_language = detected_language or "unknown"

    finalize_started = time.perf_counter()
    try:
        await database.update_usage_event(
            request_id, usage_language, processing_ms, "succeeded",
        )
    except Exception:
        # The pre-call usage row remains counted as a failed attempt. Do not
        # discard a successful transcript because final metadata update failed.
        logger.exception("failed to finalize successful ASR usage event")
    usage_finalize_ms = int((time.perf_counter() - finalize_started) * 1000)

    # Audio bytes are request-scoped memory only; no audio or transcript is logged.
    logger.info(
        "transcription conversion route resolved",
        extra={
            "correlation_id": correlation_id,
            "source_language": language,
            "detected_language": detected_language,
            "target_language": target_language,
            "target_script": resolved_target_script,
            "output_mode": resolved_mode,
            "conversion_rule": conversion_rule,
            "operations_executed": operations_executed,
        },
    )
    return TranscriptionResponse(
        requestId=request_id,
        transcript=final_transcript,
        rawTranscript=raw_sarvam_transcript,
        romanizedApplied=romanized_applied,
        conversionApplied=conversion_applied,
        conversionCompleted=conversion_completed,
        conversionRule=conversion_rule,
        operationsExecuted=operations_executed,
        targetScript=resolved_target_script,
        intermediateTranslatedText=intermediate_translated,
        rawTransliteratedTranscript=raw_transliterated_transcript,
        validationStatus=validation_status,
        finalOutputSource="sarvam_cloud",
        translationProvider=translation_provider_used,
        translationModel=translation_model_used,
        transliterationProvider=transliteration_provider_used,
        conversion=conversion_summary,
        correlationId=correlation_id,
        language=detected_language,
        languageProbability=result.language_probability,
        provider=provider_id,
        model="saaras:v4",
        providerRequestId=result.provider_request_id,
        outputMode=resolved_mode,
        processingMs=processing_ms,
        sarvamApiLatencyMs=result.sarvam_api_latency_ms,
        audioDurationMs=audio_metadata.duration_ms,
        stageTimingsMs={
            "consent_ms": consent_ms,
            "rate_limit_ms": rate_limit_ms,
            "usage_reserve_ms": usage_reserve_ms,
            "sarvam_api_latency_ms": result.sarvam_api_latency_ms or 0,
            "translation_ms": translation_ms,
            "transliteration_ms": transliteration_ms,
            "usage_finalize_ms": usage_finalize_ms,
        },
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
    if text_task_router.is_sarvam_only_mode():
        if body.task.value != "translate":
            raise HTTPException(
                status_code=503,
                detail={
                    "code": "TEXT_CLEANUP_UNAVAILABLE_IN_SARVAM_ONLY_MODE",
                    "message": f"Text task '{body.task.value}' is unavailable in Sarvam-only mode (OpenAI/Qwen/Gemini are disabled); original transcript preserved.",
                },
            )
        if not os.getenv("SARVAM_API_KEY", "").strip():
            raise HTTPException(
                status_code=503,
                detail={"code": "TEXT_INFERENCE_NOT_CONFIGURED", "message": "Sarvam translation is not configured yet."},
            )
    elif not text_task_router.provider.is_configured(body.task):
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
        route_meta = translation_service.consume_last_metadata() or {}
    except TranslationProviderError as exc:
        translation_service.consume_last_metadata()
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
        route_type=route_meta.get("route_type"),
        intermediate_language=route_meta.get("intermediate_language"),
        stage_models=route_meta.get("stage_models"),
        stage_latencies_ms=route_meta.get("stage_latencies_ms"),
        validation_status=route_meta.get("validation_status"),
        processing_duration_ms=processing_ms,
        request_id=str(request_id),
    )


@app.post("/v1/transliterate", tags=["Translation"])
async def transliterate_text(
    request: Request,
    body: dict[str, str],
    user: AuthenticatedUser = Depends(require_user),
):
    """Transliterate text explicitly through Sarvam AI (/transliterate)."""
    consent = await database.get_cloud_audio_consent(user.id)
    if not consent["accepted"]:
        raise HTTPException(
            status_code=403,
            detail={"code": "CLOUD_PROCESSING_CONSENT_REQUIRED", "message": "Explicit cloud-processing consent is required."},
        )
    text = (body.get("input") or body.get("text") or "").strip()
    source_code = (body.get("source_language_code") or "").strip()
    target_code = (body.get("target_language_code") or "").strip()
    if not text or not source_code or not target_code:
        raise HTTPException(status_code=400, detail={"code": "INVALID_TRANSLITERATE_INPUT", "message": "input, source_language_code, and target_language_code are required."})
    try:
        res = await sarvam_provider.transliterate(request.app.state.http_client, text, source_code, target_code)
    except SarvamProviderError as exc:
        raise HTTPException(status_code=exc.status_code, detail={"code": exc.code, "message": exc.message}) from None
    return {
        "transliterated_text": res.get("transliterated_text", ""),
        "provider": "sarvam_transliterate",
        "request_id": res.get("request_id") or request.state.request_id,
    }


@app.post("/v1/language-id", tags=["Translation"])
async def identify_text_language(
    request: Request,
    body: dict[str, str],
    user: AuthenticatedUser = Depends(require_user),
):
    """Identify text language and script explicitly through Sarvam AI (/text-lid)."""
    consent = await database.get_cloud_audio_consent(user.id)
    if not consent["accepted"]:
        raise HTTPException(
            status_code=403,
            detail={"code": "CLOUD_PROCESSING_CONSENT_REQUIRED", "message": "Explicit cloud-processing consent is required."},
        )
    text = (body.get("input") or body.get("text") or "").strip()
    if not text:
        raise HTTPException(status_code=400, detail={"code": "INVALID_LID_INPUT", "message": "input text is required."})
    try:
        res = await sarvam_provider.identify_language(request.app.state.http_client, text)
    except SarvamProviderError as exc:
        raise HTTPException(status_code=exc.status_code, detail={"code": exc.code, "message": exc.message}) from None
    return {
        "language_code": res.get("language_code"),
        "script_code": res.get("script_code"),
        "provider": "sarvam_text_lid",
        "request_id": res.get("request_id") or request.state.request_id,
    }

@app.get("/v1/languages/registry", tags=["Translation"])
async def get_language_registry():
    """Return authoritative Dwani language and script capability metadata."""
    from language_conversion import LANGUAGE_REGISTRY

    return {
        "backendBuildId": BACKEND_BUILD_ID,
        "conversionRouterVersion": CONVERSION_ROUTER_VERSION,
        "languages": [
            {
                "code": m.canonical_code,
                "displayName": m.display_name,
                "sarvamCode": m.sarvam_code,
                "nativeScript": m.native_script,
                "romanScript": m.roman_script,
                "romanLabel": m.roman_label,
                "aliases": list(m.aliases),
                "asrSupported": m.asr_supported,
                "mayuraSupported": m.mayura_supported,
                "sarvamTranslateSupported": m.sarvam_translate_supported,
                "translationSupported": m.translation_supported,
                "transliterationSupported": m.transliteration_supported,
                "supportedTargetScripts": sorted(m.supported_target_scripts),
            }
            for m in LANGUAGE_REGISTRY.values()
        ],
    }


@app.get("/", include_in_schema=False)
async def root():
    return {"service": "dwani-cloud-api", "version": "1.0.0"}
