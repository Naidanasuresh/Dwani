import test from "node:test";
import assert from "node:assert/strict";
import { applyCloudTextTaskForResult } from "./cloudTextTask.js";

test("persistent translate mode sends single translate task with targetLanguage", async () => {
  const calls = [];
  const res = await applyCloudTextTaskForResult({
    sttResult: {
      text: "Nenu office ki vellanu",
      rawText: "Nenu office ki vellanu",
      detectedLanguage: "en",
      codeMixProfile: "tenglish",
      translationStatus: "unavailable",
      translationSession: { active: false, targetLanguage: null },
      intent: { type: "none" },
    },
    processingMode: "translate",
    translationTarget: "Hindi",
    language: "tenglish",
    runTask: async (payload) => {
      calls.push(payload);
      return { text: "मैं ऑफिस गया" };
    },
  });

  assert.equal(calls.length, 1);
  assert.deepEqual(calls[0], {
    task: "translate",
    text: "Nenu office ki vellanu",
    sourceLanguage: "tenglish",
    targetLanguage: "Hindi",
  });
  assert.equal(res.finalText, "मैं ऑफिस गया");
  assert.equal(res.cloudTaskApplied, true);
});

test("voice-triggered persistent translation session translates subsequent utterances", async () => {
  const calls = [];
  const res = await applyCloudTextTaskForResult({
    sttResult: {
      text: "Good morning everyone",
      rawText: "Good morning everyone",
      detectedLanguage: "en",
      translationStatus: "unavailable",
      translationSession: { active: true, targetLanguage: "Malayalam" },
      intent: { type: "none" },
    },
    processingMode: "auto",
    translationTarget: "Telugu",
    language: "auto",
    runTask: async (payload) => {
      calls.push(payload);
      return { text: "എല്ലാവർക്കും സുപ്രഭാതം" };
    },
  });

  assert.equal(calls.length, 1);
  assert.equal(calls[0].task, "translate");
  assert.equal(calls[0].targetLanguage, "Malayalam");
  assert.equal(res.finalText, "എല്ലാവർക്കും സുപ്രഭാതം");
});

test("VTT translate_once strips command and passes source_text and target_language once", async () => {
  const calls = [];
  const res = await applyCloudTextTaskForResult({
    sttResult: {
      text: "Isko Tamil mein translate karo",
      rawText: "Good morning. Isko Tamil mein translate karo.",
      detectedLanguage: "hi",
      translationStatus: "unavailable",
      intent: {
        type: "translate_once",
        source_text: "Good morning.",
        target_language: "Tamil",
      },
    },
    processingMode: "auto",
    translationTarget: "Telugu",
    language: "auto",
    runTask: async (payload) => {
      calls.push(payload);
      return { text: "காலை வணக்கம்." };
    },
  });

  assert.equal(calls.length, 1);
  assert.equal(calls[0].task, "translate");
  assert.equal(calls[0].text, "Good morning.");
  assert.equal(calls[0].targetLanguage, "Tamil");
  assert.equal(res.finalText, "காலை வணக்கம்.");
});

test("clarification_required skips cloud call and preserves original text", async () => {
  let called = 0;
  const res = await applyCloudTextTaskForResult({
    sttResult: {
      text: "Translate this",
      rawText: "Translate this",
      translationStatus: "clarification_required",
      intent: { type: "needs_clarification" },
    },
    processingMode: "auto",
    translationTarget: "Telugu",
    language: "auto",
    runTask: async () => {
      called += 1;
      return { text: "should not run" };
    },
  });

  assert.equal(called, 0);
  assert.equal(res.vttClarification, true);
  assert.equal(res.finalText, "Translate this");
});

test("consent denied or unauthenticated (null response) preserves original text", async () => {
  const res = await applyCloudTextTaskForResult({
    sttResult: {
      text: "Hello team",
      rawText: "Hello team",
      detectedLanguage: "en",
      translationStatus: "unavailable",
      intent: { type: "none" },
    },
    processingMode: "translate",
    translationTarget: "Tamil",
    language: "en-US",
    runTask: async () => null,
  });

  assert.equal(res.cloudTaskApplied, false);
  assert.equal(res.finalText, "Hello team");
});

test("provider failure preserves original text and sets non-blocking notice", async () => {
  const res = await applyCloudTextTaskForResult({
    sttResult: {
      text: "Hello team",
      rawText: "Hello team",
      detectedLanguage: "en",
      translationStatus: "unavailable",
      intent: { type: "none" },
    },
    processingMode: "translate",
    translationTarget: "Kannada",
    language: "en-US",
    runTask: async () => {
      throw new Error("The text provider is temporarily unavailable.");
    },
  });

  assert.equal(res.cloudTaskApplied, false);
  assert.equal(res.finalText, "Hello team");
  assert.match(res.cloudTaskNotice, /Cloud translation unavailable; kept the original transcript\./);
});

test("ordinary auto dictation without translation intent runs cleanup, not translate", async () => {
  const calls = [];
  await applyCloudTextTaskForResult({
    sttResult: {
      text: "hello team",
      rawText: "hello team",
      detectedLanguage: "en",
      translationStatus: "not_requested",
      translationSession: { active: false, targetLanguage: null },
      intent: { type: "none" },
    },
    processingMode: "auto",
    translationTarget: "Telugu",
    language: "en-US",
    runTask: async (payload) => {
      calls.push(payload);
      return { text: "Hello, team." };
    },
  });

  assert.equal(calls.length, 1);
  assert.equal(calls[0].task, "cleanup");
});

test("dedicated translateTask (/v1/translate) is used when provided with idempotencyKey", async () => {
  const translateCalls = [];
  let cleanupCalled = false;
  const res = await applyCloudTextTaskForResult({
    sttResult: {
      text: "Nenu repu office ki velthanu",
      rawText: "Nenu repu office ki velthanu",
      detectedLanguage: "en",
      codeMixProfile: "tenglish",
      translationStatus: "unavailable",
      translationSession: { active: false, targetLanguage: null },
      intent: { type: "none" },
    },
    processingMode: "translate",
    translationTarget: "English",
    language: "tenglish",
    idempotencyKey: "rec-123.wav",
    runTask: async () => {
      cleanupCalled = true;
      return { text: "wrong" };
    },
    translateTask: async (payload) => {
      translateCalls.push(payload);
      return { text: "I have to go to the office tomorrow." };
    },
  });

  assert.equal(cleanupCalled, false);
  assert.equal(translateCalls.length, 1);
  assert.deepEqual(translateCalls[0], {
    text: "Nenu repu office ki velthanu",
    sourceLanguage: "tenglish",
    targetLanguage: "English",
    idempotencyKey: "rec-123.wav",
  });
  assert.equal(res.finalText, "I have to go to the office tomorrow.");
  assert.equal(res.isTranslation, true);
  assert.equal(res.targetLanguage, "English");
});
