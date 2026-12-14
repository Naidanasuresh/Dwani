import test from "node:test";
import assert from "node:assert/strict";
import { isCodeMixedMode, transcribeWithCodeMixedCloud } from "./cloudAsr.js";
import { applyCloudTextTaskForResult } from "./cloudTextTask.js";
import { formatAsrProvider } from "./providerLabels.js";

test("isCodeMixedMode matches only the five code-mixed modes", () => {
  for (const mode of ["tenglish", "hinglish", "tamlish", "kanglish", "manglish"]) {
    assert.equal(isCodeMixedMode(mode), true);
  }
  for (const other of ["en-US", "en-GB", "te-IN", "hi-IN", "kn-IN", "ta-IN", "ml-IN", "auto"]) {
    assert.equal(isCodeMixedMode(other), false);
  }
});

test("all five code-mixed modes route through backend cloud ASR and delete WAV", async () => {
  for (const mode of ["tenglish", "hinglish", "tamlish", "kanglish", "manglish"]) {
    let cleaned = false;
    let localCalled = false;
    const res = await transcribeWithCodeMixedCloud({
      filePath: "C:\\recordings\\sample.wav",
      language: mode,
      processingMode: "auto",
      translationTarget: null,
      preferredLanguages: ["en-US", "te-IN", "hi-IN"],
      readWavBytes: async () => new Uint8Array([1, 2, 3]),
      cleanupWav: async () => {
        cleaned = true;
      },
      transcribeCloud: async ({ language, outputMode }) => ({
        transcript: `sample ${language}`,
        language: "te-IN",
        provider: "sarvam_saaras_v4",
        outputMode,
        processingMs: 120,
      }),
      reprocess: async ({ rawText }) => ({
        rawText,
        processedText: rawText,
        cleanupStatus: "skipped",
        cleanupProvider: "none",
        cleanupNotice: null,
        translationStatus: "not_requested",
        translationError: null,
        translationSession: { active: false, targetLanguage: null },
        intent: { type: "none" },
      }),
      transcribeLocal: async () => {
        localCalled = true;
        return {};
      },
    });

    assert.equal(cleaned, true);
    assert.equal(localCalled, false);
    assert.equal(res.provider, "sarvam_saaras_v4");
    assert.equal(formatAsrProvider(res.provider), "Sarvam Saaras v4 (Cloud)");
    assert.equal(res.text, `sample ${mode}`);
  }
});

test("non-code-mixed languages bypass cloud ASR and use local ASR directly", async () => {
  let cloudCalled = false;
  let localCalled = false;
  const res = await transcribeWithCodeMixedCloud({
    filePath: "C:\\recordings\\sample.wav",
    language: "te-IN",
    processingMode: "auto",
    translationTarget: null,
    preferredLanguages: ["te-IN"],
    readWavBytes: async () => new Uint8Array([1]),
    cleanupWav: async () => {},
    transcribeCloud: async () => {
      cloudCalled = true;
      return null;
    },
    reprocess: async () => null,
    transcribeLocal: async () => {
      localCalled = true;
      return { text: "నమస్కారం", provider: "indic_conformer" };
    },
  });

  assert.equal(cloudCalled, false);
  assert.equal(localCalled, true);
  assert.equal(res.provider, "indic_conformer");
});

test("Sarvam API error does NOT silently fall back to Whisper", async () => {
  let localCalled = false;
  let cleaned = false;
  await assert.rejects(
    () =>
      transcribeWithCodeMixedCloud({
        filePath: "C:\\recordings\\sample.wav",
        language: "tenglish",
        processingMode: "auto",
        translationTarget: null,
        preferredLanguages: ["en-US"],
        readWavBytes: async () => new Uint8Array([1, 2]),
        cleanupWav: async () => {
          cleaned = true;
        },
        transcribeCloud: async () => {
          const err = new Error("The speech provider timed out.");
          err.code = "ASR_PROVIDER_TIMEOUT";
          err.status = 503;
          throw err;
        },
        reprocess: async () => null,
        transcribeLocal: async () => {
          localCalled = true;
          return { text: "fallback", provider: "whisper" };
        },
      }),
    (err) => err.code === "ASR_PROVIDER_TIMEOUT",
  );
  assert.equal(localCalled, false);
  assert.equal(cleaned, false);
});

test("development fallback runs when user has no cloud consent/auth (null) or CLOUD_ASR_DISABLED", async () => {
  for (const outcome of ["null", "CLOUD_ASR_DISABLED"]) {
    let localCalled = false;
    const res = await transcribeWithCodeMixedCloud({
      filePath: "C:\\recordings\\sample.wav",
      language: "hinglish",
      processingMode: "auto",
      translationTarget: null,
      preferredLanguages: ["hi-IN"],
      readWavBytes: async () => new Uint8Array([1, 2]),
      cleanupWav: async () => {},
      transcribeCloud: async () => {
        if (outcome === "null") return null;
        const err = new Error("Cloud transcription is currently disabled.");
        err.code = "CLOUD_ASR_DISABLED";
        throw err;
      },
      reprocess: async () => null,
      transcribeLocal: async () => {
        localCalled = true;
        return {
          text: "Kal meeting hai",
          provider: "whisper",
          cleanupNotice: "Sarvam Saaras v4 is not configured; used local whisper development fallback.",
        };
      },
    });
    assert.equal(localCalled, true);
    assert.equal(res.provider, "whisper");
    assert.match(res.cleanupNotice, /development fallback/);
  }
});

test("sarvamOnlyEval routes pure languages (en-US, te-IN, ml-IN) to Sarvam and blocks local fallback", async () => {
  for (const lang of ["en-US", "te-IN", "ml-IN", "auto"]) {
    let localCalled = false;
    const calls = [];
    const res = await transcribeWithCodeMixedCloud({
      filePath: "C:\\recordings\\eval.wav",
      language: lang,
      processingMode: "auto",
      translationTarget: null,
      preferredLanguages: [lang],
      sarvamOnlyEval: true,
      readWavBytes: async () => new Uint8Array([1, 2, 3]),
      cleanupWav: async () => {},
      transcribeCloud: async (payload) => {
        calls.push(payload);
        return {
          transcript: "Sample transcript",
          language: lang,
          provider: "sarvam_saaras_v4",
          processingMs: 120,
        };
      },
      reprocess: async ({ rawText }) => ({ processedText: rawText, rawText }),
      transcribeLocal: async () => {
        localCalled = true;
        return { text: "local" };
      },
    });
    assert.equal(localCalled, false);
    assert.equal(calls[0].outputMode, "transcribe");
    assert.equal(res.provider, "sarvam_saaras_v4");
    assert.equal(res.codeMixProfile, null);
  }

  let localCalledOnMissingAuth = false;
  await assert.rejects(
    () =>
      transcribeWithCodeMixedCloud({
        filePath: "C:\\recordings\\eval.wav",
        language: "ml-IN",
        processingMode: "auto",
        translationTarget: null,
        preferredLanguages: ["ml-IN"],
        sarvamOnlyEval: true,
        readWavBytes: async () => new Uint8Array([1, 2]),
        cleanupWav: async () => {},
        transcribeCloud: async () => null,
        reprocess: async () => null,
        transcribeLocal: async () => {
          localCalledOnMissingAuth = true;
          return { text: "whisper" };
        },
      }),
    (err) => err.code === "SARVAM_EVAL_UNAVAILABLE",
  );
  assert.equal(localCalledOnMissingAuth, false);
});

test("Auto Detect + Translate -> Tenglish sends outputMode=codemix and skips duplicate /v1/translate", async () => {
  const cloudCalls = [];
  let translateCalled = false;
  const sttResult = await transcribeWithCodeMixedCloud({
    filePath: "C:\\recordings\\auto-tenglish.wav",
    language: "auto",
    processingMode: "translate",
    translationTarget: "Tenglish",
    preferredLanguages: ["en-US", "te-IN", "hi-IN"],
    sarvamOnlyEval: true,
    readWavBytes: async () => new Uint8Array([1, 2, 3]),
    cleanupWav: async () => {},
    transcribeCloud: async (payload) => {
      cloudCalls.push(payload);
      return {
        transcript: "Nenu repu office ki velthanu.",
        rawTranscript: "నేను రేపు office కి వెళ్తాను.",
        romanizedApplied: true,
        conversionCompleted: true,
        language: "te-IN",
        provider: "sarvam_saaras_v4",
        model: "saaras:v4",
        sarvamApiLatencyMs: 900,
        backendProcessingMs: 1100,
        audioDurationMs: 3000,
      };
    },
    reprocess: async ({ rawText }) => ({
      rawText,
      processedText: rawText,
      cleanupStatus: "skipped",
      cleanupProvider: "sarvam_only_no_llm",
      translationStatus: "not_requested",
      translationSession: { active: false, targetLanguage: null },
      intent: { type: "none" },
    }),
    transcribeLocal: async () => {
      throw new Error("Local ASR must never run");
    },
  });

  assert.equal(cloudCalls.length, 1);
  assert.equal(cloudCalls[0].outputMode, "transcribe");
  assert.equal(cloudCalls[0].targetLanguage, "Tenglish");
  assert.equal(sttResult.romanizedByAsr, true);
  assert.equal(sttResult.translationStatus, "translated");
  assert.equal(sttResult.rawSarvamTranscript, "నేను రేపు office కి వెళ్తాను.");

  const taskRes = await applyCloudTextTaskForResult({
    sttResult,
    processingMode: "translate",
    translationTarget: "Tenglish",
    language: "auto",
    audioDurationMs: 3000,
    translateTask: async () => {
      translateCalled = true;
      return { text: "duplicate" };
    },
  });
  assert.equal(translateCalled, false);
  assert.equal(taskRes.finalText, "Nenu repu office ki velthanu.");
});

test("targetLanguage=Telugu + targetScript=roman sends targetScript=roman, outputMode=codemix, and skips duplicate /v1/translate", async () => {
  const cloudCalls = [];
  let translateCalled = false;
  const sttResult = await transcribeWithCodeMixedCloud({
    filePath: "C:\\recordings\\ta-to-te-roman.wav",
    language: "ta-IN",
    processingMode: "translate",
    translationTarget: "Telugu",
    targetScript: "roman",
    preferredLanguages: ["ta-IN", "te-IN"],
    sarvamOnlyEval: true,
    readWavBytes: async () => new Uint8Array([1, 2, 3]),
    cleanupWav: async () => {},
    transcribeCloud: async (payload) => {
      cloudCalls.push(payload);
      return {
        transcript: "Nenu repu office ku velthanu.",
        rawTranscript: "நான் நாளை office செல்வேன்.",
        intermediateTranslatedText: "నేను రేపు office కు వెళ్తాను.",
        conversionApplied: true,
        conversionCompleted: true,
        conversionRule: "different_language_roman_script",
        operationsExecuted: ["asr", "translate", "transliterate"],
        romanizedApplied: true,
        conversionCompleted: true,
        targetScript: "roman",
        language: "ta-IN",
        provider: "sarvam_saaras_v4",
        model: "saaras:v4",
      };
    },
    reprocess: async ({ rawText }) => ({
      rawText,
      processedText: rawText,
      cleanupStatus: "skipped",
      cleanupProvider: "sarvam_only_no_llm",
      translationStatus: "not_requested",
      translationSession: { active: false, targetLanguage: null },
      intent: { type: "none" },
    }),
    transcribeLocal: async () => {
      throw new Error("Local ASR must never run");
    },
  });

  assert.equal(cloudCalls.length, 1);
  assert.equal(cloudCalls[0].outputMode, "transcribe");
  assert.equal(cloudCalls[0].targetLanguage, "Telugu");
  assert.equal(cloudCalls[0].targetScript, "roman");
  assert.equal(cloudCalls[0].processingMode, "translate");
  assert.equal(sttResult.conversionApplied, true);
  assert.equal(sttResult.conversionRule, "different_language_roman_script");
  assert.equal(sttResult.translationStatus, "translated");

  const taskRes = await applyCloudTextTaskForResult({
    sttResult,
    processingMode: "translate",
    translationTarget: "Telugu",
    targetScript: "roman",
    language: "ta-IN",
    translateTask: async () => {
      translateCalled = true;
      return { text: "duplicate" };
    },
  });
  assert.equal(translateCalled, false);
  assert.equal(taskRes.finalText, "Nenu repu office ku velthanu.");
});

test("Telugu -> Hinglish uses outputMode=transcribe (never codemix) and skips duplicate /v1/translate", async () => {
  const cloudCalls = [];
  let translateCalled = false;
  const sttResult = await transcribeWithCodeMixedCloud({
    filePath: "C:\\recordings\\te-to-hinglish.wav",
    language: "te-IN",
    processingMode: "translate",
    translationTarget: "Hinglish",
    targetScript: "roman",
    preferredLanguages: ["te-IN", "hi-IN", "en-US"],
    sarvamOnlyEval: true,
    readWavBytes: async () => new Uint8Array([1, 2, 3]),
    cleanupWav: async () => {},
    transcribeCloud: async (payload) => {
      cloudCalls.push(payload);
      return {
        transcript: "Main kal office jaaunga.",
        rawTranscript: "నేను రేపు ఆఫీసుకు వెళ్తాను.",
        intermediateTranslatedText: "मैं कल ऑफिस जाऊँगा।",
        conversionApplied: true,
        conversionCompleted: true,
        conversionRule: "RULE_D_TRANSLATE_AND_TRANSLITERATE",
        operationsExecuted: ["asr", "translate", "transliterate"],
        romanizedApplied: true,
        conversionCompleted: true,
        targetScript: "Latn",
        language: "te-IN",
        provider: "sarvam_saaras_v4",
        model: "saaras:v4",
      };
    },
    reprocess: async ({ rawText }) => ({
      rawText,
      processedText: rawText,
      cleanupStatus: "skipped",
      cleanupProvider: "sarvam_only_no_llm",
      translationStatus: "not_requested",
      translationSession: { active: false, targetLanguage: null },
      intent: { type: "none" },
    }),
    transcribeLocal: async () => {
      throw new Error("Local ASR must never run");
    },
  });

  assert.equal(cloudCalls.length, 1);
  assert.equal(cloudCalls[0].outputMode, "transcribe");
  assert.equal(cloudCalls[0].targetLanguage, "Hinglish");
  assert.equal(cloudCalls[0].targetScript, "roman");

  const taskRes = await applyCloudTextTaskForResult({
    sttResult,
    processingMode: "translate",
    translationTarget: "Hinglish",
    targetScript: "roman",
    language: "te-IN",
    translateTask: async () => {
      translateCalled = true;
      return { text: "duplicate" };
    },
  });
  assert.equal(translateCalled, false);
  assert.equal(taskRes.finalText, "Main kal office jaaunga.");
});

test("Telugu -> Tenglish skips /v1/text-tasks cleanup and records transliteration diagnostics cleanly", async () => {
  let cleanupCalled = false;
  const sttResult = await transcribeWithCodeMixedCloud({
    filePath: "C:\\recordings\\te-to-tenglish-clean.wav",
    language: "te-IN",
    processingMode: "translate",
    translationTarget: "Tenglish",
    targetScript: "roman",
    preferredLanguages: ["te-IN", "en-US"],
    sarvamOnlyEval: true,
    readWavBytes: async () => new Uint8Array([1, 2, 3]),
    cleanupWav: async () => {},
    transcribeCloud: async () => ({
      transcript: "Repu office ki veltaanu.",
      rawTranscript: "రేపు ఆఫీస్ కి వెళ్తాను.",
      rawTransliteratedTranscript: "Repu office ki veltaanu.",
      validationStatus: "passed_romanized",
      conversionApplied: true,
        conversionCompleted: true,
      conversionRule: "RULE_B_TRANSLITERATE",
      operationsExecuted: ["asr", "transliterate"],
      romanizedApplied: true,
        conversionCompleted: true,
      targetScript: "Latn",
      language: "te-IN",
      provider: "sarvam_saaras_v4",
      model: "saaras:v4",
      stageTimingsMs: { transliteration_ms: 145 },
    }),
    reprocess: async ({ rawText }) => ({
      rawText,
      processedText: rawText,
      cleanupStatus: "skipped",
      cleanupProvider: "sarvam_only_no_llm",
      translationStatus: "not_requested",
      translationSession: { active: false, targetLanguage: null },
      intent: { type: "none" },
    }),
    transcribeLocal: async () => {
      throw new Error("Local ASR must never run");
    },
  });

  const taskRes = await applyCloudTextTaskForResult({
    sttResult,
    processingMode: "translate",
    translationTarget: "Tenglish",
    targetScript: "roman",
    language: "te-IN",
    runTask: async () => {
      cleanupCalled = true;
      throw new Error("TEXT_INFERENCE_NOT_CONFIGURED");
    },
    translateTask: async () => {
      throw new Error("Duplicate /v1/translate must not run");
    },
  });

  assert.equal(cleanupCalled, false);
  assert.equal(taskRes.finalText, "Repu office ki veltaanu.");
  assert.equal(taskRes.finalOutputSource, "sarvam_cloud");
  assert.equal(taskRes.diagnostics.finalResult.finalOutputSource, "sarvam_cloud");
  assert.equal(taskRes.diagnostics.frontend.skipReason, "conversion_already_applied");
  assert.equal(taskRes.diagnostics.cloudApi.errorCode, null);
  assert.equal(taskRes.diagnostics.transliteration.executed, true);
  assert.equal(taskRes.diagnostics.transliteration.provider, "sarvam_transliterate");
  assert.equal(taskRes.diagnostics.transliteration.validationStatus, "passed_romanized");
  assert.equal(taskRes.diagnostics.transliteration.rawOutput, "Repu office ki veltaanu.");
});

test("Rust reprocess cannot overwrite cloud Tenglish output and invalid cloud output rejects cleanly", async () => {
  let reprocessCalled = false;
  const sttResult = await transcribeWithCodeMixedCloud({
    filePath: "C:\\recordings\\te-no-rust-overwrite.wav",
    language: "te-IN",
    processingMode: "translate",
    translationTarget: "Tenglish",
    targetScript: "roman",
    preferredLanguages: ["te-IN", "en-US"],
    sarvamOnlyEval: true,
    readWavBytes: async () => new Uint8Array([1, 2, 3]),
    cleanupWav: async () => {},
    transcribeCloud: async () => ({
      transcript: "Repu office ki veltaanu.",
      rawTranscript: "రేపు ఆఫీస్ కి వెళ్తాను.",
      rawTransliteratedTranscript: "Repu office ki veltaanu.",
      validationStatus: "passed_romanized",
      finalOutputSource: "sarvam_cloud",
      conversionApplied: true,
        conversionCompleted: true,
      conversionRule: "RULE_B_TRANSLITERATE",
      operationsExecuted: ["asr", "transliterate"],
      romanizedApplied: true,
        conversionCompleted: true,
      targetScript: "Latn",
      language: "te-IN",
      provider: "sarvam_saaras_v4",
      model: "saaras:v4",
    }),
    reprocess: async () => {
      reprocessCalled = true;
      return { processedText: "Maine repu office Ki jaa ta.", rawText: "రేపు ఆఫీస్ కి వెళ్తాను." };
    },
    transcribeLocal: async () => {
      throw new Error("Local ASR must never run");
    },
  });

  assert.equal(reprocessCalled, false);
  assert.equal(sttResult.text, "Repu office ki veltaanu.");
  assert.equal(sttResult.finalOutputSource, "sarvam_cloud");
  assert.equal(sttResult.rustReprocessApplied, false);

  await assert.rejects(
    () =>
      transcribeWithCodeMixedCloud({
        filePath: "C:\\recordings\\te-invalid-cloud.wav",
        language: "te-IN",
        processingMode: "translate",
        translationTarget: "Tenglish",
        targetScript: "roman",
        preferredLanguages: ["te-IN", "en-US"],
        sarvamOnlyEval: true,
        readWavBytes: async () => new Uint8Array([1, 2, 3]),
        cleanupWav: async () => {},
        transcribeCloud: async () => {
          const err = new Error("Romanized Tenglish output failed validation");
          err.code = "TRANSLATION_OUTPUT_INVALID";
          err.status = 502;
          throw err;
        },
        reprocess: async () => ({ processedText: "should not run" }),
        transcribeLocal: async () => ({ text: "should not run" }),
      }),
    (err) => err.code === "TRANSLATION_OUTPUT_INVALID",
  );
});

test("transliterationProvider indic_romanizer forwards into sttResult and diagnostics", async () => {
  const sttResult = await transcribeWithCodeMixedCloud({
    filePath: "C:\\recordings\\te-indic-romanizer.wav",
    language: "te-IN",
    processingMode: "translate",
    translationTarget: "Tenglish",
    targetScript: "roman",
    preferredLanguages: ["te-IN", "en-US"],
    sarvamOnlyEval: true,
    readWavBytes: async () => new Uint8Array([1, 2, 3]),
    cleanupWav: async () => {},
    transcribeCloud: async () => ({
      transcript: "Nenu repu office ku veltaanu.",
      rawTranscript: "నేను రేపు ఆఫీసుకు వెళ్తాను.",
      rawTransliteratedTranscript: "Nenu repu office ku veltaanu.",
      validationStatus: "passed_romanized",
      finalOutputSource: "sarvam_cloud",
      conversionApplied: true,
        conversionCompleted: true,
      conversionRule: "RULE_B_TRANSLITERATE",
      operationsExecuted: ["asr", "transliterate"],
      transliterationProvider: "indic_romanizer",
      romanizedApplied: true,
        conversionCompleted: true,
      targetScript: "Latn",
      language: "te-IN",
      provider: "sarvam_saaras_v4",
      model: "saaras:v4",
    }),
    reprocess: async () => {
      throw new Error("Rust reprocess must not run");
    },
    transcribeLocal: async () => {
      throw new Error("Local ASR must never run");
    },
  });

  assert.equal(sttResult.transliterationProvider, "indic_romanizer");
  const taskRes = await applyCloudTextTaskForResult({
    sttResult,
    rawText: sttResult.text,
    processingMode: "translate",
    translationTarget: "Tenglish",
    targetScript: "roman",
    language: "te-IN",
    runTask: async () => {
      throw new Error("Cleanup must not run");
    },
    translateTask: async () => {
      throw new Error("Translate must not run");
    },
  });
  assert.equal(taskRes.diagnostics.transliteration.executed, true);
  assert.equal(taskRes.diagnostics.transliteration.provider, "indic_romanizer");
});


test("Translate mode always forces native Saaras transcription even if UI passes translit", async () => {
  const calls = [];
  const result = await transcribeWithCodeMixedCloud({
    filePath: "C:\\recordings\\translate-native.wav",
    language: "te-IN",
    processingMode: "translate",
    translationTarget: "English",
    targetScript: "native",
    outputMode: "translit",
    sarvamOnlyEval: true,
    readWavBytes: async () => new Uint8Array([1, 2, 3]),
    cleanupWav: async () => {},
    transcribeCloud: async (payload) => {
      calls.push(payload);
      return {
        transcript: "I will go to the office tomorrow.",
        rawTranscript: "నేను రేపు ఆఫీసుకు వెళ్తాను.",
        conversionApplied: true,
        conversionCompleted: true,
        conversionRule: "RULE_C_TRANSLATE",
        operationsExecuted: ["asr", "translate"],
        language: "te-IN",
        provider: "sarvam_saaras_v4",
      };
    },
    reprocess: async () => {
      throw new Error("Local reprocessing must not run in Sarvam-only mode");
    },
    transcribeLocal: async () => {
      throw new Error("Local ASR must not run");
    },
  });

  assert.equal(calls.length, 1);
  assert.equal(calls[0].outputMode, "transcribe");
  assert.equal(calls[0].targetLanguage, "English");
  assert.equal(result.text, "I will go to the office tomorrow.");
  assert.equal(result.translationStatus, "translated");
});


test("Tamil codemix output is authoritative and Rust cannot convert it into Hindi", async () => {
  let reprocessCalled = false;
  const expected = "Manager enakku romba tension-aa irukkaru.";
  const result = await transcribeWithCodeMixedCloud({
    filePath: "C:\\\\recordings\\\\tamil-codemix.wav",
    language: "tanglish",
    processingMode: "auto",
    translationTarget: null,
    outputMode: "codemix",
    sarvamOnlyEval: false,
    readWavBytes: async () => new Uint8Array([1, 2, 3]),
    cleanupWav: async () => {},
    transcribeCloud: async () => ({
      transcript: expected,
      rawTranscript: "Manager எனக்கு ரொம்ப tension-ஆ இருக்காரு.",
      outputMode: "codemix",
      operationsExecuted: ["asr", "transliterate"],
      language: "ta-IN",
      provider: "sarvam_saaras_v4",
      model: "saaras:v4",
    }),
    reprocess: async () => {
      reprocessCalled = true;
      return { processedText: "Manager mujhe bahut tension-aa irukkaru." };
    },
    transcribeLocal: async () => {
      throw new Error("Local ASR must not run");
    },
  });

  assert.equal(reprocessCalled, false);
  assert.equal(result.text, expected);
  assert.equal(result.rawSarvamTranscript, "Manager எனக்கு ரொம்ப tension-ஆ இருக்காரு.");
  assert.equal(result.romanizedByAsr, true);
  assert.equal(result.rustReprocessApplied, false);
});

test("Translate mode rejects raw ASR output when backend did not complete conversion", async () => {
  let cleanupCalled = false;
  await assert.rejects(
    () => transcribeWithCodeMixedCloud({
      filePath: "C:\\recordings\\translate-incomplete.wav",
      language: "te-IN",
      processingMode: "translate",
      translationTarget: "English",
      targetScript: "native",
      sarvamOnlyEval: true,
      readWavBytes: async () => new Uint8Array([1, 2, 3]),
      cleanupWav: async () => { cleanupCalled = true; },
      transcribeCloud: async () => ({
        transcript: "నేను రేపు ఆఫీసుకు వెళ్తాను.",
        rawTranscript: "నేను రేపు ఆఫీసుకు వెళ్తాను.",
        conversionApplied: false,
        conversionCompleted: false,
        language: "te-IN",
        provider: "sarvam_saaras_v4",
      }),
      reprocess: async () => null,
      transcribeLocal: async () => { throw new Error("Local ASR must not run"); },
    }),
    (err) => err.code === "CLOUD_CONVERSION_INCOMPLETE" && err.status === 502,
  );
  assert.equal(cleanupCalled, true);
});
