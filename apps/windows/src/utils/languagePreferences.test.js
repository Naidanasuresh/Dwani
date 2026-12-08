import test from "node:test";
import assert from "node:assert/strict";
import {
  DEFAULT_MY_LANGUAGES,
  MY_LANGUAGES_CODES,
  loadLanguagePreferences,
  saveLanguagePreferences,
  validateMyLanguagesSelection,
} from "./languagePreferences.js";

function createMemoryStorage(initial = {}) {
  const map = new Map(Object.entries(initial));
  return {
    getItem: (k) => (map.has(k) ? map.get(k) : null),
    setItem: (k, v) => map.set(k, String(v)),
  };
}

test("new installation defaults to Auto Detect ON and English, Telugu, Hindi", () => {
  const storage = createMemoryStorage();
  const prefs = loadLanguagePreferences(storage);
  assert.equal(prefs.autoDetectEnabled, true);
  assert.equal(prefs.effectiveLanguage, "auto");
  assert.deepEqual(prefs.myLanguages, DEFAULT_MY_LANGUAGES);
  assert.equal(MY_LANGUAGES_CODES.includes("tenglish"), false);
});

test("existing manual language installation migrates without overwriting preference", () => {
  const storage = createMemoryStorage({ "dwani.language": "kn-IN" });
  const prefs = loadLanguagePreferences(storage);
  assert.equal(prefs.autoDetectEnabled, false);
  assert.equal(prefs.manualLanguage, "kn-IN");
  assert.equal(prefs.effectiveLanguage, "kn-IN");
  assert.equal(prefs.myLanguages.includes("kn-IN"), true);
});

test("empty-selection validation rejects empty My Languages", () => {
  const validation = validateMyLanguagesSelection([]);
  assert.equal(validation.valid, false);
  assert.match(validation.error, /at least one/i);

  const storage = createMemoryStorage();
  const saved = saveLanguagePreferences(storage, {
    autoDetectEnabled: true,
    manualLanguage: "en-US",
    myLanguages: [],
  });
  assert.equal(saved.ok, false);
});

test("saving preferences persists across restart and rejects invalid codes", () => {
  const storage = createMemoryStorage();
  const saved = saveLanguagePreferences(storage, {
    autoDetectEnabled: true,
    manualLanguage: "te-IN",
    myLanguages: ["te-IN", "en-US", "te-IN", "tenglish", "invalid"],
  });
  assert.equal(saved.ok, true);
  assert.deepEqual(saved.preferences.myLanguages, ["te-IN", "en-US"]);

  const reloaded = loadLanguagePreferences(storage);
  assert.equal(reloaded.autoDetectEnabled, true);
  assert.equal(reloaded.manualLanguage, "te-IN");
  assert.deepEqual(reloaded.myLanguages, ["te-IN", "en-US"]);
});
