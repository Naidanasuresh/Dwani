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
