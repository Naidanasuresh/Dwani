import { LANGUAGE_OPTIONS } from "../data/sampleDictations.js";

export const MY_LANGUAGES_CODES = [
  "en-US",
  "te-IN",
  "hi-IN",
  "kn-IN",
  "ta-IN",
  "ml-IN",
];

export const DEFAULT_MY_LANGUAGES = ["en-US", "te-IN", "hi-IN"];
export const DEFAULT_MANUAL_LANGUAGE = "en-US";

export const STORAGE_KEYS = {
  legacyLanguage: "dwani.language",
  myLanguages: "dwani.myLanguages",
  autoDetectEnabled: "dwani.autoDetectEnabled",
  manualLanguage: "dwani.manualLanguage",
};

export const MY_LANGUAGES_OPTIONS = MY_LANGUAGES_CODES.map((code) => {
  const match = LANGUAGE_OPTIONS.find((opt) => opt.code === code);
  return {
    code,
    label: match ? match.label : code,
  };
});

export function normalizeMyLanguages(codes) {
  if (!Array.isArray(codes)) return [];
  const validSet = new Set(MY_LANGUAGES_CODES);
  const deduped = [];
  for (const raw of codes) {
    if (typeof raw !== "string") continue;
    const trimmed = raw.trim();
    if (validSet.has(trimmed) && !deduped.includes(trimmed)) {
      deduped.push(trimmed);
    }
  }
  return deduped;
}

export function validateMyLanguagesSelection(codes) {
  const normalized = normalizeMyLanguages(codes);
  if (normalized.length === 0) {
    return {
      valid: false,
      languages: [],
      error: "Select at least one language in My Languages.",
    };
  }
  return {
    valid: true,
    languages: normalized,
    error: null,
  };
}

function isValidManualLanguageOption(code) {
  return (
    typeof code === "string" &&
    code !== "auto" &&
    LANGUAGE_OPTIONS.some((opt) => opt.code === code)
  );
}

export function loadLanguagePreferences(storage) {
  if (!storage) {
    return {
      autoDetectEnabled: true,
      manualLanguage: DEFAULT_MANUAL_LANGUAGE,
      myLanguages: [...DEFAULT_MY_LANGUAGES],
      effectiveLanguage: "auto",
    };
  }

  const rawMy = storage.getItem(STORAGE_KEYS.myLanguages);
  const rawAuto = storage.getItem(STORAGE_KEYS.autoDetectEnabled);
  const rawManual = storage.getItem(STORAGE_KEYS.manualLanguage);
  const legacyLang = storage.getItem(STORAGE_KEYS.legacyLanguage);

  let myLanguages = [...DEFAULT_MY_LANGUAGES];
  if (rawMy) {
    try {
      const parsed = JSON.parse(rawMy);
      const normalized = normalizeMyLanguages(parsed);
      if (normalized.length > 0) {
        myLanguages = normalized;
      }
    } catch {
      // Ignore corrupt JSON and keep safe defaults.
    }
  }

  let autoDetectEnabled = true;
  if (rawAuto === "true" || rawAuto === "false") {
    autoDetectEnabled = rawAuto === "true";
  } else if (legacyLang) {
    autoDetectEnabled = legacyLang === "auto";
  }

  let manualLanguage = DEFAULT_MANUAL_LANGUAGE;
  if (isValidManualLanguageOption(rawManual)) {
    manualLanguage = rawManual;
  } else if (isValidManualLanguageOption(legacyLang)) {
    manualLanguage = legacyLang;
  }

  // On migration from an existing manual selection, include it in My Languages if supported.
  if (!rawMy && isValidManualLanguageOption(legacyLang)) {
    const validSet = new Set(MY_LANGUAGES_CODES);
    if (validSet.has(legacyLang) && !myLanguages.includes(legacyLang)) {
      myLanguages = [...myLanguages, legacyLang];
    }
  }

  const effectiveLanguage = autoDetectEnabled ? "auto" : manualLanguage;
  return {
    autoDetectEnabled,
    manualLanguage,
    myLanguages,
    effectiveLanguage,
  };
}

export function saveLanguagePreferences(storage, { autoDetectEnabled, manualLanguage, myLanguages }) {
  const validation = validateMyLanguagesSelection(myLanguages);
  if (!validation.valid) {
    return { ok: false, error: validation.error };
  }

  const safeManual = isValidManualLanguageOption(manualLanguage)
    ? manualLanguage
    : DEFAULT_MANUAL_LANGUAGE;
  const safeAuto = Boolean(autoDetectEnabled);
  const effectiveLanguage = safeAuto ? "auto" : safeManual;

  if (storage) {
    storage.setItem(STORAGE_KEYS.myLanguages, JSON.stringify(validation.languages));
    storage.setItem(STORAGE_KEYS.autoDetectEnabled, String(safeAuto));
    storage.setItem(STORAGE_KEYS.manualLanguage, safeManual);
    storage.setItem(STORAGE_KEYS.legacyLanguage, effectiveLanguage);
  }

  return {
    ok: true,
    preferences: {
      autoDetectEnabled: safeAuto,
      manualLanguage: safeManual,
      myLanguages: validation.languages,
      effectiveLanguage,
    },
  };
}
