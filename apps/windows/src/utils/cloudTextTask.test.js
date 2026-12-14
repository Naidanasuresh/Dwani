import test from "node:test";
import assert from "node:assert/strict";
import { applyCloudTextTaskForResult, resolvePostTaskNotices } from "./cloudTextTask.js";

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
    targetScript: "native",
    idempotencyKey: "rec-123.wav",
  });
  assert.equal(res.finalText, "I have to go to the office tomorrow.");
  assert.equal(res.isTranslation, true);
  assert.equal(res.targetLanguage, "English");
});

test("VTT translate_once with empty source_text does not invoke translation", async () => {
  let called = false;
  const res = await applyCloudTextTaskForResult({
    sttResult: {
      text: "Translate this into Telugu.",
      rawText: "Translate this into Telugu.",
      translationStatus: "unavailable",
      translationSession: { active: false, targetLanguage: null },
      intent: { type: "translate_once", target_language: "Telugu", source_text: "" },
    },
    processingMode: "auto",
    translationTarget: "Telugu",
    language: "en-US",
    translateTask: async () => {
      called = true;
      return { text: "should not run" };
    },
    runTask: async () => {
      called = true;
      return { text: "should not run" };
    },
  });

  assert.equal(called, false);
  assert.equal(res.cloudTaskApplied, false);
  assert.equal(res.finalText, "Translate this into Telugu.");
});

test("Auto mode VTT separates translationNotice from cleanupNotice on error or unauthenticated state", async () => {
  const sttResult = {
    text: "నేను రేపు ఆఫీసుకు వెళ్తాను",
    rawText: "నేను రేపు ఆఫీసుకు వెళ్తాను. Translate this into English.",
    detectedLanguage: "te-IN",
    cleanupStatus: "skipped",
    cleanupNotice: null,
    translationStatus: "unavailable",
    translationSession: { active: false, targetLanguage: null },
    intent: {
      type: "translate_once",
      target_language: "English",
      source_text: "నేను రేపు ఆఫీసుకు వెళ్తాను",
    },
  };

  const unauthRes = await applyCloudTextTaskForResult({
    sttResult,
    processingMode: "auto",
    translationTarget: "Telugu",
    language: "te-IN",
    translateTask: async () => null,
  });
  const unauthNotices = resolvePostTaskNotices({ sttResult, cloudTaskResult: unauthRes });
  assert.equal(unauthNotices.cleanupNotice, null);
  assert.match(unauthNotices.translationNotice, /Sign in and enable Cloud AI/);

  const errRes = await applyCloudTextTaskForResult({
    sttResult,
    processingMode: "auto",
    translationTarget: "Telugu",
    language: "te-IN",
    translateTask: async () => {
      throw new Error("Cannot reach Dwani Cloud API");
    },
  });
  const errNotices = resolvePostTaskNotices({ sttResult, cloudTaskResult: errRes });
  assert.equal(errNotices.cleanupNotice, null);
  assert.match(errNotices.translationNotice, /Cloud translation unavailable.*Cannot reach Dwani Cloud API/);
  assert.equal(errRes.diagnostics.cloudApi.called, true);
  assert.equal(errRes.diagnostics.cloudApi.errorCode, "CLOUD_ERROR");
  assert.equal(unauthRes.diagnostics.frontend.skipReason, "auth_or_consent_inactive");
});

test("diagnostics keep ASR and translation independent and never leak local file paths in correlationId", async () => {
  const localPath = "C:\\Users\\demo\\AppData\\Local\\com.dwani.desktop\\recordings\\rec-123.wav";
  const sttResult = {
    text: "నేను రేపు ఆఫీసుకు వెళ్తాను",
    rawText: "నేను రేపు ఆఫీసుకు వెళ్తాను",
    provider: "indic_conformer",
    detectedLanguage: "te-IN",
    whisperLanguage: "te",
    processingMs: 310,
    cleanupStatus: "skipped",
    translationStatus: "not_requested",
    translationSession: { active: false, targetLanguage: null },
    intent: { type: "none", target_language: null, source_text: "" },
  };

  const noTranslate = await applyCloudTextTaskForResult({
    sttResult,
    processingMode: "raw",
    translationTarget: "Tamil",
    language: "te-IN",
    audioDurationMs: 2450,
    idempotencyKey: localPath,
  });
  assert.equal(noTranslate.diagnostics.asr.provider, "indic_conformer");
  assert.equal(noTranslate.diagnostics.asr.model, "Not available");
  assert.equal(noTranslate.diagnostics.asr.audioDurationMs, 2450);
  assert.equal(noTranslate.diagnostics.translation.executed, false);
  assert.equal(noTranslate.diagnostics.translation.provider, "Not executed");
  assert.equal(noTranslate.diagnostics.translation.model, "Not executed");
  assert.doesNotMatch(noTranslate.diagnostics.correlationId, /rec-123\.wav|Users|AppData/);

  const invalidOut = await applyCloudTextTaskForResult({
    sttResult: {
      ...sttResult,
      translationStatus: "unavailable",
      intent: {
        type: "translate_once",
        target_language: "Tamil",
        source_text: "నేను రేపు ఆఫీసుకు వెళ్తాను",
      },
    },
    processingMode: "auto",
    translationTarget: "Tamil",
    language: "te-IN",
    idempotencyKey: localPath,
    translateTask: async () => {
      const err = new Error("Translation output failed Tamil script validation.");
      err.status = 502;
      err.code = "TRANSLATION_OUTPUT_INVALID";
      throw err;
    },
  });
  assert.equal(invalidOut.finalText, sttResult.text);
  assert.equal(invalidOut.diagnostics.translation.httpStatus, 502);
  assert.equal(invalidOut.diagnostics.translation.errorCode, "TRANSLATION_OUTPUT_INVALID");
  assert.equal(invalidOut.diagnostics.translation.validationStatus, "rejected");
});

test("Tenglish detected under auto mode preserves Tenglish sourceIdentity and forwards asrModel", async () => {
  const calls = [];
  const res = await applyCloudTextTaskForResult({
    sttResult: {
      text: "Nenu repu college ki velthanu",
      rawText: "Nenu repu college ki velthanu",
      provider: "whisper",
      asrModel: "ggml-small-q5_1.bin",
      detectedLanguage: "Tenglish",
      detectedScript: "latin",
      cleanupStatus: "skipped",
      translationStatus: "not_requested",
      translationSession: { active: false, targetLanguage: null },
      intent: { type: "none", target_language: null, source_text: "" },
    },
    processingMode: "translate",
    translationTarget: "Telugu",
    language: "auto",
    translateTask: async (payload) => {
      calls.push(payload);
      return {
        text: "నేను రేపు కాలేజీకి వెళ్తాను",
        sourceLanguage: "Tenglish",
        targetLanguage: "Telugu",
        provider: "opus_mt",
        model: "tenglish-engine-v1",
        validationStatus: "passed",
        httpStatus: 200,
      };
    },
  });
  assert.equal(calls.length, 1);
  assert.equal(calls[0].sourceLanguage, "Tenglish");
  assert.equal(res.diagnostics.asr.model, "ggml-small-q5_1.bin");
  assert.equal(res.diagnostics.languageDetection.sourceIdentity, "Tenglish");
  assert.equal(res.diagnostics.languageDetection.requestedTargetIdentity, "Telugu");
});

test("backend-completed identity route is not translated twice and diagnostics show identity", async () => {
  let called = false;
  const res = await applyCloudTextTaskForResult({
    sttResult: {
      text: "నేను బాగున్నాను",
      rawText: "నేను బాగున్నాను",
      detectedLanguage: "te-IN",
      provider: "sarvam_saaras_v4",
      conversionCompleted: true,
      conversionApplied: false,
      conversionRule: "RULE_A_IDENTITY",
      operationsExecuted: ["asr"],
      validationStatus: "passed_identity",
      translationStatus: "translated",
      translationSession: { active: false, targetLanguage: null },
      intent: { type: "none" },
    },
    processingMode: "translate",
    translationTarget: "Telugu",
    targetScript: "native",
    language: "te-IN",
    translateTask: async () => {
      called = true;
      return { text: "duplicate translation" };
    },
    runTask: async () => {
      called = true;
      return { text: "duplicate task" };
    },
  });

  assert.equal(called, false);
  assert.equal(res.finalText, "నేను బాగున్నాను");
  assert.equal(res.diagnostics.frontend.skipReason, "conversion_already_applied");
  assert.equal(res.diagnostics.translation.executed, false);
  assert.equal(res.diagnostics.translation.validationStatus, "passed_identity");
});
