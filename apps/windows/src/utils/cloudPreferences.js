import { TRANSLATION_TARGETS } from "../data/sampleDictations.js";

export const CLOUD_PREFS_STORAGE_KEYS = {
  cloudAiEnabled: "dwani.cloudAiEnabled",
  processingMode: "dwani.processingMode",
  translationTarget: "dwani.translationTarget",
};

const VALID_PROCESSING_MODES = new Set(["auto", "raw", "clean", "translate"]);
const VALID_TARGETS = new Set(TRANSLATION_TARGETS);

export function loadCloudPreferences(storage) {
  let cloudAiEnabled = false;
  let processingMode = "auto";
  let translationTarget = "Telugu";

  if (storage) {
    try {
      cloudAiEnabled = storage.getItem(CLOUD_PREFS_STORAGE_KEYS.cloudAiEnabled) === "true";
      const rawMode = storage.getItem(CLOUD_PREFS_STORAGE_KEYS.processingMode);
      if (rawMode && VALID_PROCESSING_MODES.has(rawMode)) {
        processingMode = rawMode;
      }
      const rawTarget = storage.getItem(CLOUD_PREFS_STORAGE_KEYS.translationTarget);
      if (rawTarget && VALID_TARGETS.has(rawTarget)) {
        translationTarget = rawTarget;
      }
    } catch {
      // Ignore storage read errors and fall back to safe defaults.
    }
  }

  return {
    cloudAiEnabled,
    processingMode,
    translationTarget,
  };
}

export function saveCloudAiEnabled(storage, enabled) {
  const normalized = Boolean(enabled);
  if (storage) {
    try {
      storage.setItem(CLOUD_PREFS_STORAGE_KEYS.cloudAiEnabled, String(normalized));
    } catch {
      // Ignore storage write errors.
    }
  }
  return normalized;
}

export function saveProcessingMode(storage, mode) {
  const normalized = VALID_PROCESSING_MODES.has(mode) ? mode : "auto";
  if (storage) {
    try {
      storage.setItem(CLOUD_PREFS_STORAGE_KEYS.processingMode, normalized);
    } catch {
      // Ignore storage write errors.
    }
  }
  return normalized;
}

export function saveTranslationTarget(storage, target) {
  const normalized = VALID_TARGETS.has(target) ? target : "Telugu";
  if (storage) {
    try {
      storage.setItem(CLOUD_PREFS_STORAGE_KEYS.translationTarget, normalized);
    } catch {
      // Ignore storage write errors.
    }
  }
  return normalized;
}
