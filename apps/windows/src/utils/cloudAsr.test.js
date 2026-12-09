import test from "node:test";
import assert from "node:assert/strict";
import { isCodeMixedMode, transcribeWithCodeMixedCloud } from "./cloudAsr.js";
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
