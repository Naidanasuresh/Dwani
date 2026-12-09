export const CODE_MIXED_MODES = new Set([
  "tenglish",
  "hinglish",
  "tamlish",
  "kanglish",
  "manglish",
]);

export function isCodeMixedMode(language) {
  return typeof language === "string" && CODE_MIXED_MODES.has(language.trim().toLowerCase());
}

/**
 * Routes the five code-mixed modes through the Dwani backend (`/v1/transcriptions`)
 * when authenticated and consented, falling back to local dev ASR only when
 * cloud ASR is unconfigured/disabled or the user has not enabled cloud auth/consent.
 *
 * Never silently switches providers after a Sarvam API error.
 */
export async function transcribeWithCodeMixedCloud({
  filePath,
  language,
  processingMode,
  translationTarget,
  preferredLanguages,
  readWavBytes,
  cleanupWav,
  transcribeCloud,
  reprocess,
  transcribeLocal,
}) {
  if (!isCodeMixedMode(language)) {
    return transcribeLocal(
      filePath,
      language,
      processingMode,
      translationTarget,
      preferredLanguages,
    );
  }

  let cloudResult = null;
  try {
    const audioBytes = await readWavBytes(filePath);
    cloudResult = await transcribeCloud({
      audioBytes,
      language,
      outputMode: "translit",
    });
  } catch (err) {
    if (err?.code === "CLOUD_ASR_DISABLED") {
      return transcribeLocal(
        filePath,
        language,
        processingMode,
        translationTarget,
        preferredLanguages,
      );
    }
    throw err;
  }

  if (!cloudResult) {
    return transcribeLocal(
      filePath,
      language,
      processingMode,
      translationTarget,
      preferredLanguages,
    );
  }

  await cleanupWav(filePath).catch(() => {});

  const transcript = cloudResult.transcript || "";
  const reprocessed = await reprocess({
    rawText: transcript,
    language,
    processingMode,
    translationTarget,
  });

  return {
    text: reprocessed?.processedText ?? transcript,
    rawText: reprocessed?.rawText ?? transcript,
    transliteratedTranscript: null,
    selectedLanguage: language,
    whisperLanguage: cloudResult.language || language,
    detectedLanguage: cloudResult.language || language,
    codeMixProfile: language,
    provider: cloudResult.provider || "sarvam_saaras_v4",
    processingMs: cloudResult.processingMs ?? 0,
    vadMs: 0,
    postprocessMs: 0,
    endToEndMs: cloudResult.processingMs ?? 0,
    processingMode,
    cleanupStatus: reprocessed?.cleanupStatus ?? "skipped",
    cleanupProvider: reprocessed?.cleanupProvider ?? "none",
    cleanupNotice: reprocessed?.cleanupNotice ?? null,
    translationStatus: reprocessed?.translationStatus ?? "not_requested",
    translationError: reprocessed?.translationError ?? null,
    translationSession: reprocessed?.translationSession ?? null,
    intent: reprocessed?.intent ?? { type: "none" },
  };
}
