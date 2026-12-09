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
  const response = await fetch(`${apiBase}${path}`, {
    ...options,
    headers: {
      Accept: "application/json",
      ...(options.body ? { "Content-Type": "application/json" } : {}),
      Authorization: `Bearer ${jwtResult.jwt}`,
      ...options.headers,
    },
  });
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

  const response = await fetch(`${apiBase}/v1/transcriptions`, {
    method: "POST",
    headers: {
      Accept: "application/json",
      Authorization: `Bearer ${jwtResult.jwt}`,
    },
    body: formData,
  });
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
