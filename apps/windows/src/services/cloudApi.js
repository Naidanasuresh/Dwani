import { Account, Client } from "appwrite";

const endpoint = import.meta.env.VITE_APPWRITE_ENDPOINT || "https://sgp.cloud.appwrite.io/v1";
const projectId = import.meta.env.VITE_APPWRITE_PROJECT_ID || "";
const apiBase = (import.meta.env.VITE_DWANI_API_URL || "http://127.0.0.1:8787").replace(/\/$/, "");

const client = new Client().setEndpoint(endpoint).setProject(projectId);
const account = new Account(client);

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
  const jwtResult = await account.createJWT();
  let response;
  try {
    response = await fetch(`${apiBase}${path}`, {
      ...options,
      headers: {
        Accept: "application/json",
        ...(options.body ? { "Content-Type": "application/json" } : {}),
        Authorization: `Bearer ${jwtResult.jwt}`,
        ...options.headers,
      },
    });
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
  return account.deleteSession("current");
}

export async function getCloudAccountData() {
  const [usage, consent] = await Promise.all([
    apiRequest("/v1/usage/me"),
    apiRequest("/v1/privacy/cloud-audio-consent"),
  ]);
  return { usage, consent };
}

export async function updateCloudAudioConsent(accepted, disclosureVersion) {
  return apiRequest("/v1/privacy/cloud-audio-consent", {
    method: "PUT",
    body: JSON.stringify({
      accepted,
      ...(accepted ? { disclosureVersion } : {}),
    }),
  });
}


/**
 * Run a transcript text task only after the user has explicitly accepted the
 * current Dwani cloud-processing disclosure. The server independently checks
 * the same consent and authorization before inference.
 */
export async function runCloudTextTask({ task, text, sourceLanguage, targetLanguage, style }) {
  if (!text?.trim() || !isCloudAuthConfigured()) return null;
  try {
    await account.get();
  } catch {
    return null;
  }
  const consent = await apiRequest("/v1/privacy/cloud-audio-consent");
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
export async function transcribeCloudAudio({ audioBytes, language, outputMode = "translit" }) {
  if (!audioBytes || !isCloudAuthConfigured()) return null;
  try {
    await account.get();
  } catch {
    return null;
  }
  const consent = await apiRequest("/v1/privacy/cloud-audio-consent");
  if (!consent?.accepted) return null;

  const jwtResult = await account.createJWT();
  const formData = new FormData();
  const bytes = audioBytes instanceof Uint8Array ? audioBytes : new Uint8Array(audioBytes);
  formData.append("audio", new Blob([bytes], { type: "audio/wav" }), "recording.wav");
  formData.append("language", language);
  if (outputMode) {
    formData.append("outputMode", outputMode);
  }

  let response;
  try {
    response = await fetch(`${apiBase}/v1/transcriptions`, {
      method: "POST",
      headers: {
        Accept: "application/json",
        Authorization: `Bearer ${jwtResult.jwt}`,
      },
      body: formData,
    });
  } catch (err) {
    const netErr = new Error(
      `Cannot reach Dwani Cloud API at ${apiBase} for cloud transcription. Make sure the Dwani API server is running.`
    );
    netErr.code = "CLOUD_API_UNREACHABLE";
    netErr.cause = err;
    throw netErr;
  }
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) {
    const message =
      payload?.message ||
      payload?.detail?.message ||
      `Cloud transcription failed (HTTP ${response.status}).`;
    const error = new Error(message);
    error.status = response.status;
    error.code = payload?.code || payload?.detail?.code || "CLOUD_ASR_ERROR";
    throw error;
  }
  return payload;
}

/**
 * Translate text explicitly through Dwani's `/v1/translate` endpoint using
 * Appwrite JWT auth, server-side consent verification, and optional Idempotency-Key.
 */
export async function translateCloudText({
  text,
  sourceLanguage = "auto",
  targetLanguage,
  translationMode = "modern-colloquial",
  customTerms,
  idempotencyKey,
}) {
  if (!text?.trim() || !targetLanguage || !isCloudAuthConfigured()) return null;
  try {
    await account.get();
  } catch {
    return null;
  }
  const consent = await apiRequest("/v1/privacy/cloud-audio-consent");
  if (!consent?.accepted) return null;

  const payload = await apiRequest("/v1/translate", {
    method: "POST",
    headers: idempotencyKey ? { "Idempotency-Key": idempotencyKey } : undefined,
    body: JSON.stringify({
      text,
      source_language: sourceLanguage || "auto",
      target_language: targetLanguage,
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
    processingMs: payload.processing_duration_ms,
    requestId: payload.request_id,
  };
}
