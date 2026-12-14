import { Account, Client } from "appwrite";

export const FRONTEND_BUILD_ID = "win-ui-v2-4509e0d";

const endpoint = import.meta.env.VITE_APPWRITE_ENDPOINT || "https://sgp.cloud.appwrite.io/v1";
const projectId = import.meta.env.VITE_APPWRITE_PROJECT_ID || "";
const apiBase = (import.meta.env.VITE_DWANI_API_URL || "http://127.0.0.1:8787").replace(/\/$/, "");

const client = new Client().setEndpoint(endpoint).setProject(projectId);
const account = new Account(client);

let cachedJwt = null;
let cachedJwtExpiresAt = 0;
let cachedAccountOkAt = 0;
let cachedConsent = null;
let cachedConsentAt = 0;

const JWT_CACHE_TTL_MS = 10 * 60 * 1000;
const SESSION_CACHE_TTL_MS = 60 * 1000;

function clearAuthAndConsentCache() {
  cachedJwt = null;
  cachedJwtExpiresAt = 0;
  cachedAccountOkAt = 0;
  cachedConsent = null;
  cachedConsentAt = 0;
}

async function getValidJwt({ forceRefresh = false } = {}) {
  const now = Date.now();
  if (!forceRefresh && cachedJwt && now < cachedJwtExpiresAt) {
    return cachedJwt;
  }
  const jwtResult = await account.createJWT();
  cachedJwt = jwtResult.jwt;
  cachedJwtExpiresAt = now + JWT_CACHE_TTL_MS;
  return cachedJwt;
}

async function ensureSessionAndConsent() {
  const now = Date.now();
  if (now >= cachedAccountOkAt) {
    await account.get();
    cachedAccountOkAt = Date.now() + SESSION_CACHE_TTL_MS;
  }
  if (cachedConsent?.accepted && now < cachedConsentAt) {
    return cachedConsent;
  }
  const consent = await apiRequest("/v1/privacy/cloud-audio-consent");
  cachedConsent = consent;
  cachedConsentAt = Date.now() + SESSION_CACHE_TTL_MS;
  return consent;
}

export function isCloudAuthConfigured() {
  return Boolean(projectId && endpoint);
}

function requireConfiguration() {
  if (!isCloudAuthConfigured()) {
    throw new Error("Cloud sign-in is not configured. Set VITE_APPWRITE_PROJECT_ID in apps/windows/.env.local.");
  }
}

async function apiRequest(path, options = {}) {
  requireConfiguration();
  let jwt = await getValidJwt();
  let response;
  const send = (token) =>
    fetch(`${apiBase}${path}`, {
      ...options,
      headers: {
        Accept: "application/json",
        ...(options.body ? { "Content-Type": "application/json" } : {}),
        Authorization: `Bearer ${token}`,
        ...options.headers,
      },
    });
  try {
    response = await send(jwt);
    if (response.status === 401) {
      jwt = await getValidJwt({ forceRefresh: true });
      response = await send(jwt);
    }
  } catch (err) {
    const netErr = new Error(
      `Cannot reach Dwani Cloud API at ${apiBase}. Make sure the Dwani API server is running or check VITE_DWANI_API_URL.`
    );
    netErr.code = "CLOUD_API_UNREACHABLE";
    netErr.cause = err;
    throw netErr;
  }
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) {
    if (response.status === 401 || response.status === 403) {
      clearAuthAndConsentCache();
    }
    const message = payload?.message || payload?.detail?.message || `Cloud API request failed (HTTP ${response.status}).`;
    const error = new Error(message);
    error.status = response.status;
    error.code = payload?.code || payload?.detail?.code || "CLOUD_API_ERROR";
    throw error;
  }
  return payload;
}

export async function signInWithEmail(email, password) {
  requireConfiguration();
  await account.createEmailPasswordSession(email.trim(), password);
  return account.get();
}

export async function getSignedInAccount() {
  requireConfiguration();
  return account.get();
}

export async function signOutCloudAccount() {
  requireConfiguration();
  clearAuthAndConsentCache();
  return account.deleteSession("current");
}

export async function getCloudAccountData() {
  const [usage, consent] = await Promise.all([
    apiRequest("/v1/usage/me"),
    apiRequest("/v1/privacy/cloud-audio-consent"),
  ]);
  cachedConsent = consent;
  cachedConsentAt = Date.now() + SESSION_CACHE_TTL_MS;
  return { usage, consent };
}

export async function updateCloudAudioConsent(accepted, disclosureVersion) {
  const updated = await apiRequest("/v1/privacy/cloud-audio-consent", {
    method: "PUT",
    body: JSON.stringify({
      accepted,
      ...(accepted ? { disclosureVersion } : {}),
    }),
  });
  cachedConsent = updated;
  cachedConsentAt = Date.now() + SESSION_CACHE_TTL_MS;
  return updated;
}


/**
 * Run a transcript text task only after the user has explicitly accepted the
 * current Dwani cloud-processing disclosure. The server independently checks
 * the same consent and authorization before inference.
 */
export async function runCloudTextTask({ task, text, sourceLanguage, targetLanguage, style }) {
  if (!text?.trim() || !isCloudAuthConfigured()) return null;
  let consent;
  try {
    consent = await ensureSessionAndConsent();
  } catch {
    return null;
  }
  if (!consent?.accepted) return null;

  return apiRequest("/v1/text-tasks", {
    method: "POST",
    body: JSON.stringify({
      task,
      text,
      ...(sourceLanguage ? { sourceLanguage } : {}),
      ...(targetLanguage ? { targetLanguage } : {}),
      ...(style ? { style } : {}),
    }),
  });
}

/**
 * Transcribe a code-mixed WAV recording through Dwani's authenticated
 * `/v1/transcriptions` backend route (which holds SARVAM_API_KEY server-side).
 * Returns `null` when cloud auth is unconfigured, user is signed out, or
 * cloud audio-processing consent has not been granted.
 */
export async function transcribeCloudAudio({
  audioBytes,
  language,
  outputMode = "codemix",
  targetLanguage = null,
  targetScript = null,
  processingMode = null,
  correlationId = null,
}) {
  if (!audioBytes || !isCloudAuthConfigured()) return null;
  const authStartedAt = performance.now();
  let consent;
  try {
    consent = await ensureSessionAndConsent();
  } catch {
    return null;
  }
  if (!consent?.accepted) return null;

  let jwt = await getValidJwt();
  const authPrepMs = Math.round(performance.now() - authStartedAt);
  const formData = new FormData();
  const bytes = audioBytes instanceof Uint8Array ? audioBytes : new Uint8Array(audioBytes);
  formData.append("audio", new Blob([bytes], { type: "audio/wav" }), "recording.wav");
  formData.append("language", language);
  if (outputMode) {
    formData.append("outputMode", outputMode);
  }
  if (targetLanguage) {
    formData.append("targetLanguage", targetLanguage);
  }
  if (targetScript) {
    formData.append("targetScript", targetScript);
  }
  if (processingMode) {
    formData.append("processingMode", processingMode);
  }
  if (correlationId) {
    formData.append("correlationId", correlationId);
  }

  let response;
  const startedAt = performance.now();
  const sendUpload = (token) =>
    fetch(`${apiBase}/v1/transcriptions`, {
      method: "POST",
      headers: {
        Accept: "application/json",
        Authorization: `Bearer ${token}`,
      },
      body: formData,
    });
  try {
    response = await sendUpload(jwt);
    if (response.status === 401) {
      jwt = await getValidJwt({ forceRefresh: true });
      response = await sendUpload(jwt);
    }
  } catch (err) {
    const netErr = new Error(
      `Sarvam AI is currently unavailable. Please try again. (Cannot reach Dwani Cloud API at ${apiBase})`
    );
    netErr.code = "CLOUD_API_UNREACHABLE";
    netErr.cause = err;
    throw netErr;
  }
  const clientRoundTripMs = Math.round(performance.now() - startedAt);
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) {
    if (response.status === 401 || response.status === 403) {
      clearAuthAndConsentCache();
    }
    const message =
      payload?.message ||
      payload?.detail?.message ||
      `Sarvam AI is currently unavailable. Please try again. (HTTP ${response.status})`;
    const error = new Error(message);
    error.status = response.status;
    error.code = payload?.code || payload?.detail?.code || "CLOUD_ASR_ERROR";
    throw error;
  }
  const backendProcessingMs = payload.processingMs ?? null;
  const audioUploadMs =
    backendProcessingMs != null
      ? Math.max(0, clientRoundTripMs - backendProcessingMs)
      : null;
  return {
    ...payload,
    model: payload.model || "saaras:v4",
    sarvamApiLatencyMs: payload.sarvamApiLatencyMs ?? null,
    backendProcessingMs,
    audioUploadMs,
    authPrepMs,
    clientRoundTripMs,
  };
}

/**
 * Translate text explicitly through Dwani's `/v1/translate` endpoint using
 * Appwrite JWT auth, server-side consent verification, and optional Idempotency-Key.
 */
export async function translateCloudText({
  text,
  sourceLanguage = "auto",
  targetLanguage,
  targetScript = null,
  translationMode = "modern-colloquial",
  customTerms,
  idempotencyKey,
}) {
  if (!text?.trim() || !targetLanguage || !isCloudAuthConfigured()) return null;
  let consent;
  try {
    consent = await ensureSessionAndConsent();
  } catch {
    return null;
  }
  if (!consent?.accepted) return null;

  const payload = await apiRequest("/v1/translate", {
    method: "POST",
    headers: idempotencyKey ? { "Idempotency-Key": idempotencyKey } : undefined,
    body: JSON.stringify({
      text,
      source_language: sourceLanguage || "auto",
      target_language: targetLanguage,
      ...(targetScript ? { target_script: targetScript } : {}),
      translation_mode: translationMode,
      ...(Array.isArray(customTerms) && customTerms.length > 0
        ? { custom_terms: customTerms }
        : {}),
    }),
  });
  return {
    text: payload.translated_text,
    sourceLanguage: payload.source_language,
    targetLanguage: payload.target_language,
    provider: payload.provider,
    model: payload.model,
    route: payload.route || null,
    routeType: payload.route_type || null,
    intermediateLanguage: payload.intermediate_language || null,
    stageModels: payload.stage_models || null,
    stageLatenciesMs: payload.stage_latencies_ms || null,
    validationStatus: payload.validation_status || null,
    processingMs: payload.processing_duration_ms,
    requestId: payload.request_id,
    httpStatus: 200,
  };
}
