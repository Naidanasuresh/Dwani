import test from "node:test";
import assert from "node:assert/strict";

import {
  CLOUD_PREFS_STORAGE_KEYS,
  loadCloudPreferences,
  reconcileTargetAndScript,
  resolveScriptChange,
  saveCloudAiEnabled,
  saveProcessingMode,
  saveTranslationTarget,
} from "./cloudPreferences.js";
import { saveLanguagePreferences } from "./languagePreferences.js";
import { applyCloudTextTaskForResult } from "./cloudTextTask.js";

function makeMemoryStorage(initial = {}) {
  const store = new Map(Object.entries(initial));
  return {
    getItem(key) {
      return store.has(key) ? store.get(key) : null;
    },
    setItem(key, value) {
      store.set(key, String(value));
    },
  };
}

test("stale Native script preference is reconciled to Roman for Hinglish and Tenglish", () => {
  const storage = makeMemoryStorage();
  storage.setItem(CLOUD_PREFS_STORAGE_KEYS.translationTarget, "Hinglish");
  storage.setItem(CLOUD_PREFS_STORAGE_KEYS.translationScript, "native");

  const loaded = loadCloudPreferences(storage);
  assert.equal(loaded.translationTarget, "Hinglish");
  assert.equal(loaded.translationScript, "roman");

  assert.deepEqual(reconcileTargetAndScript("Hinglish", "native"), {
    translationTarget: "Hinglish",
    translationScript: "roman",
  });
  assert.deepEqual(resolveScriptChange("Hinglish", "native"), {
    translationTarget: "Hindi",
    translationScript: "native",
  });
  assert.deepEqual(resolveScriptChange("English", "roman"), {
    translationTarget: "English",
    translationScript: "native",
  });
});

test("new installation defaults cloudAiEnabled to false, mode to auto, and target to Telugu", () => {
  const storage = makeMemoryStorage();
  const prefs = loadCloudPreferences(storage);
  assert.deepEqual(prefs, {
    cloudAiEnabled: false,
    processingMode: "auto",
    translationTarget: "Telugu",
    translationScript: "native",
  });
});

test("Cloud AI preference and processing mode persist across application restart", () => {
  const storage = makeMemoryStorage();
  saveCloudAiEnabled(storage, true);
  saveProcessingMode(storage, "translate");
  saveTranslationTarget(storage, "English");

  // Simulate full app restart with fresh loadCloudPreferences call
  const restored = loadCloudPreferences(storage);
  assert.deepEqual(restored, {
    cloudAiEnabled: true,
    processingMode: "translate",
    translationTarget: "English",
    translationScript: "native",
  });
});

test("changing source language, translation direction, and mode never resets Cloud AI", () => {
  const storage = makeMemoryStorage();
  saveCloudAiEnabled(storage, true);
  saveProcessingMode(storage, "translate");

  // Switch Telugu -> English
  saveLanguagePreferences(storage, {
    autoDetectEnabled: false,
    manualLanguage: "te-IN",
    myLanguages: ["en-US", "te-IN", "hi-IN"],
  });
  saveTranslationTarget(storage, "English");

  // Switch direction to English -> Telugu
  saveLanguagePreferences(storage, {
    autoDetectEnabled: false,
    manualLanguage: "en-US",
    myLanguages: ["en-US", "te-IN", "hi-IN"],
  });
  saveTranslationTarget(storage, "Telugu");

  // Switch to Hindi -> English, then Auto Detect
  saveLanguagePreferences(storage, {
    autoDetectEnabled: false,
    manualLanguage: "hi-IN",
    myLanguages: ["en-US", "te-IN", "hi-IN"],
  });
  saveTranslationTarget(storage, "English");
  saveLanguagePreferences(storage, {
    autoDetectEnabled: true,
    manualLanguage: "hi-IN",
    myLanguages: ["en-US", "te-IN", "hi-IN"],
  });

  const restored = loadCloudPreferences(storage);
  assert.equal(restored.cloudAiEnabled, true);
  assert.equal(restored.processingMode, "translate");
  assert.equal(restored.translationTarget, "English");
});

test("translation direction changes work across pairs and never silently fall back on provider error", async () => {
  const storage = makeMemoryStorage();
  saveCloudAiEnabled(storage, true);
  saveProcessingMode(storage, "translate");

  const calls = [];
  const translateTask = async (payload) => {
    calls.push(payload);
    if (payload.targetLanguage === "Hindi") {
      throw new Error("Translation provider unavailable");
    }
    return { text: `[${payload.sourceLanguage}->${payload.targetLanguage}] ${payload.text}` };
  };

  // Telugu -> English
  saveTranslationTarget(storage, "English");
  const teToEn = await applyCloudTextTaskForResult({
    sttResult: { text: "నేను ఆఫీసుకు వెళ్తాను", rawText: "నేను ఆఫీసుకు వెళ్తాను", detectedLanguage: "te-IN" },
    processingMode: loadCloudPreferences(storage).processingMode,
    translationTarget: loadCloudPreferences(storage).translationTarget,
    language: "te-IN",
    translateTask,
  });
  assert.equal(teToEn.cloudTaskApplied, true);
  assert.equal(teToEn.targetLanguage, "English");

  // Flip direction: English -> Telugu (Cloud AI stays enabled!)
  saveTranslationTarget(storage, "Telugu");
  const enToTe = await applyCloudTextTaskForResult({
    sttResult: { text: "I am going to the office", rawText: "I am going to the office", detectedLanguage: "en-US" },
    processingMode: loadCloudPreferences(storage).processingMode,
    translationTarget: loadCloudPreferences(storage).translationTarget,
    language: "en-US",
    translateTask,
  });
  assert.equal(enToTe.cloudTaskApplied, true);
  assert.equal(enToTe.targetLanguage, "Telugu");
  assert.equal(loadCloudPreferences(storage).cloudAiEnabled, true);

  // Tenglish -> Telugu
  const tengToTe = await applyCloudTextTaskForResult({
    sttResult: { text: "Nenu office ki velthanu", rawText: "Nenu office ki velthanu", codeMixProfile: "tenglish" },
    processingMode: loadCloudPreferences(storage).processingMode,
    translationTarget: "Telugu",
    language: "tenglish",
    translateTask,
  });
  assert.equal(tengToTe.cloudTaskApplied, true);
  assert.equal(calls[2].sourceLanguage, "tenglish");

  // Provider error on Hindi -> preserves original text, emits clear error, and keeps Cloud AI enabled
  const errRes = await applyCloudTextTaskForResult({
    sttResult: { text: "Hello", rawText: "Hello", detectedLanguage: "en-US" },
    processingMode: loadCloudPreferences(storage).processingMode,
    translationTarget: "Hindi",
    language: "en-US",
    translateTask,
  });
  assert.equal(errRes.cloudTaskApplied, false);
  assert.equal(errRes.finalText, "Hello");
  assert.match(errRes.cloudTaskNotice, /Cloud translation unavailable/);
  assert.equal(loadCloudPreferences(storage).cloudAiEnabled, true);
});
