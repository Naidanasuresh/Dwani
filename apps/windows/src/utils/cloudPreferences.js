import { ROMAN_SUPPORTED_TARGETS, TARGET_SCRIPT_OPTIONS, TRANSLATION_TARGETS } from "../data/sampleDictations.js";

export const CLOUD_PREFS_STORAGE_KEYS = {
  cloudAiEnabled: "dwani.cloudAiEnabled",
  processingMode: "dwani.processingMode",
  translationTarget: "dwani.translationTarget",
  translationScript: "dwani.translationScript",
};

const VALID_PROCESSING_MODES = new Set(["auto", "raw", "clean", "translate"]);
const VALID_TARGETS = new Set(TRANSLATION_TARGETS);
const VALID_SCRIPTS = new Set(TARGET_SCRIPT_OPTIONS.map((item) => item.id));

export const ROMAN_ALIAS_TO_NATIVE = {
  Tenglish: "Telugu",
  Hinglish: "Hindi",
  Tanglish: "Tamil",
  Tamilish: "Tamil",
  Tamlish: "Tamil",
  Kanglish: "Kannada",
  Malayamish: "Malayalam",
  Manglish: "Malayalam",
};

export function reconcileTargetAndScript(target, script = "native") {
  const normalizedTarget = VALID_TARGETS.has(target) ? target : "Telugu";
  if (Object.prototype.hasOwnProperty.call(ROMAN_ALIAS_TO_NATIVE, normalizedTarget)) {
    return {
      translationTarget: normalizedTarget,
      translationScript: "roman",
    };
  }
  if (!ROMAN_SUPPORTED_TARGETS.has(normalizedTarget)) {
    return {
      translationTarget: normalizedTarget,
      translationScript: "native",
    };
  }
  const candidateScript = typeof script === "string" ? script.trim().toLowerCase() : "";
  return {
    translationTarget: normalizedTarget,
    translationScript: VALID_SCRIPTS.has(candidateScript) ? candidateScript : "native",
  };
}

export function resolveScriptChange(currentTarget, nextScript) {
  const normalizedTarget = VALID_TARGETS.has(currentTarget) ? currentTarget : "Telugu";
  const candidateScript = typeof nextScript === "string" ? nextScript.trim().toLowerCase() : "";
  const normalizedScript = VALID_SCRIPTS.has(candidateScript) ? candidateScript : "native";

  if (
    normalizedScript === "native" &&
    Object.prototype.hasOwnProperty.call(ROMAN_ALIAS_TO_NATIVE, normalizedTarget)
  ) {
    return {
      translationTarget: ROMAN_ALIAS_TO_NATIVE[normalizedTarget],
      translationScript: "native",
    };
  }
  if (normalizedScript === "roman" && !ROMAN_SUPPORTED_TARGETS.has(normalizedTarget)) {
    return {
      translationTarget: normalizedTarget,
      translationScript: "native",
    };
  }
  return {
    translationTarget: normalizedTarget,
    translationScript: normalizedScript,
  };
}

export function loadCloudPreferences(storage) {
  let cloudAiEnabled = false;
  let processingMode = "auto";
  let translationTarget = "Telugu";
  let translationScript = "native";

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
      const rawScript = storage.getItem(CLOUD_PREFS_STORAGE_KEYS.translationScript);
      if (rawScript && VALID_SCRIPTS.has(rawScript.toLowerCase())) {
        translationScript = rawScript.toLowerCase();
      }
    } catch {
      // Ignore storage read errors and fall back to safe defaults.
    }
  }

  const reconciled = reconcileTargetAndScript(translationTarget, translationScript);

  return {
    cloudAiEnabled,
    processingMode,
    translationTarget: reconciled.translationTarget,
    translationScript: reconciled.translationScript,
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

export function saveTranslationScript(storage, script) {
  const candidate = typeof script === "string" ? script.trim().toLowerCase() : "";
  const normalized = VALID_SCRIPTS.has(candidate) ? candidate : "native";
  if (storage) {
    try {
      storage.setItem(CLOUD_PREFS_STORAGE_KEYS.translationScript, normalized);
    } catch {
      // Ignore storage write errors.
    }
  }
  return normalized;
}
