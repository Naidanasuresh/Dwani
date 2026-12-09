import { invoke } from "@tauri-apps/api/core";
import { emit, listen } from "@tauri-apps/api/event";

export const DESKTOP_ONLY_MESSAGE =
  "Native audio recording is available in the Dwani desktop app.";

export function isTauriRuntime() {
  return (
    typeof window !== "undefined" &&
    typeof window.__TAURI_INTERNALS__?.invoke === "function"
  );
}

function desktopOnlyError() {
  return {
    code: "desktop_only",
    message: DESKTOP_ONLY_MESSAGE,
  };
}

export async function startRecording(deviceName = null) {
  if (!isTauriRuntime()) {
    throw desktopOnlyError();
  }
  return invoke("start_recording", { deviceName });
}

export async function stopRecording() {
  if (!isTauriRuntime()) {
    throw desktopOnlyError();
  }
  return invoke("stop_recording");
}

export async function cancelRecording() {
  if (!isTauriRuntime()) {
    throw desktopOnlyError();
  }
  return invoke("cancel_recording");
}

export async function listInputDevices() {
  if (!isTauriRuntime()) {
    return [];
  }
  return invoke("list_input_devices");
}

export async function openRecordingFolder() {
  if (!isTauriRuntime()) {
    throw desktopOnlyError();
  }
  return invoke("open_recording_folder");
}

export async function openRecordingFile(filePath) {
  if (!isTauriRuntime()) {
    throw desktopOnlyError();
  }
  return invoke("open_recording_file", { filePath });
}

export async function getSttStatus() {
  if (!isTauriRuntime()) {
    return null;
  }
  return invoke("get_stt_status");
}

export async function getHotkeyStatus() {
  if (!isTauriRuntime()) {
    return null;
  }
  return invoke("get_hotkey_status");
}

export async function playFeedbackSound(effect, { enabled = true, volume = 0.8 } = {}) {
  if (!isTauriRuntime()) {
    return false;
  }
  return invoke("play_feedback_sound", { effect, enabled, volume });
}

export async function setHudVisible(
  visible,
  positionPreset = "bottom-center",
  mode = "idle",
) {
  if (!isTauriRuntime()) {
    return;
  }
  return invoke("set_hud_visible", { visible, positionPreset, mode });
}

export async function emitHudState(payload) {
  if (!isTauriRuntime()) {
    return;
  }
  return emit("dwani://hud-state", payload);
}

export async function onHudState(handler) {
  if (!isTauriRuntime()) {
    return () => {};
  }
  return listen("dwani://hud-state", (event) => {
    handler(event.payload);
  });
}

export async function emitHudAction(action) {
  if (!isTauriRuntime()) {
    return;
  }
  return emit("dwani://hud-action", action);
}

export async function onHudAction(handler) {
  if (!isTauriRuntime()) {
    return () => {};
  }
  return listen("dwani://hud-action", (event) => {
    handler(event.payload);
  });
}

export async function insertTextAtFocus({
  text,
  sessionKey = null,
  autoInsert = true,
  clipboardFallback = true,
}) {
  if (!isTauriRuntime()) {
    return {
      status: "skipped",
      inserted: false,
      clipboardCopied: false,
      clipboardRestored: false,
      targetApp: null,
      reason: DESKTOP_ONLY_MESSAGE,
    };
  }
  return invoke("insert_text_at_focus", {
    text,
    sessionKey,
    autoInsert,
    clipboardFallback,
  });
}

export async function transcribeRecording(
  filePath,
  language = "en-US",
  processingMode = "auto",
  translationTarget = null,
  preferredLanguages = null,
) {
  if (!isTauriRuntime()) {
    throw desktopOnlyError();
  }
  return invoke("transcribe_recording", {
    filePath,
    language,
    processingMode,
    translationTarget,
    preferredLanguages,
  });
}

export async function readRecordingWavBytes(filePath) {
  if (!isTauriRuntime()) {
    throw desktopOnlyError();
  }
  return invoke("read_recording_wav_bytes", { filePath });
}

export async function cleanupRecordingWav(filePath) {
  if (!isTauriRuntime()) {
    return;
  }
  return invoke("cleanup_recording_wav", { filePath });
}

export async function getTranslationSession() {
  if (!isTauriRuntime()) {
    return { active: false, targetLanguage: null };
  }
  return invoke("get_translation_session");
}

export async function setTranslationSession({
  active,
  targetLanguage = null,
  reset = false,
}) {
  if (!isTauriRuntime()) {
    return { active: false, targetLanguage: null };
  }
  return invoke("set_translation_session", {
    active,
    targetLanguage,
    reset,
  });
}

export async function reprocessTranscript({
  rawText,
  language = "en-US",
  processingMode = "auto",
  translationTarget = null,
}) {
  if (!isTauriRuntime()) {
    return null;
  }
  return invoke("reprocess_transcript", {
    rawText,
    language,
    processingMode,
    translationTarget,
  });
}

export async function onHotkeyToggle(handler) {
  if (!isTauriRuntime()) {
    return () => {};
  }
  return listen("dwani://hotkey-toggle", () => {
    handler();
  });
}

export async function onAudioLevel(handler) {
  if (!isTauriRuntime()) {
    return () => {};
  }
  return listen("dwani://audio-level", (event) => {
    const level = typeof event.payload?.level === "number" ? event.payload.level : 0;
    handler(level);
  });
}

export async function onRecordingError(handler) {
  if (!isTauriRuntime()) {
    return () => {};
  }
  return listen("dwani://recording-error", (event) => {
    handler(formatAudioError(event.payload));
  });
}

const ERROR_HINTS = {
  no_microphone_found:
    "Connect a microphone or check your Windows sound input settings.",
  microphone_access_denied:
    "Enable microphone access in Windows Settings → Privacy & security → Microphone.",
  device_disconnected:
    "Your microphone was disconnected. Reconnect it and try recording again.",
  unsupported_sample_format:
    "Try selecting a different input device or checking its Windows audio format.",
  audio_buffer_overrun:
    "Audio capture fell behind disk writing. Close heavy background tasks and try again.",
  engine_not_installed:
    "Place whisper-cli.exe in %LOCALAPPDATA%\\com.dwani.desktop\\bin\\ (or set DWANI_WHISPER_BIN).",
  model_not_found:
    "Download ggml-small-q5_1.bin to %LOCALAPPDATA%\\com.dwani.desktop\\models\\ (or set DWANI_WHISPER_MODEL).",
  transcription_failed:
    "Local speech recognition failed. Verify the Whisper binary and model file.",
};

export function formatAudioError(err) {
  if (!err) {
    return {
      code: "internal_error",
      message: "An unknown audio error occurred.",
      hint: null,
    };
  }

  if (typeof err === "string") {
    return {
      code: "internal_error",
      message: err,
      hint: null,
    };
  }

  const code = err.code || "internal_error";
  const message = err.message || "Audio operation failed.";
  const hint = ERROR_HINTS[code] || null;

  return { code, message, hint };
}
