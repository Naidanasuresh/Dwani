export const CODE_MIXED_MODES = new Set([
  "tenglish",
  "hinglish",
  "tamlish",
  "tanglish",
  "tamilish",
  "kanglish",
  "manglish",
  "malayamish",
]);

export function isCodeMixedMode(language) {
  return typeof language === "string" && CODE_MIXED_MODES.has(language.trim().toLowerCase());
}

const CANONICAL_BASE_LANGUAGES = {
  "te-in": "te",
  telugu: "te",
  tenglish: "te",
  "hi-in": "hi",
  hindi: "hi",
  hinglish: "hi",
  "ta-in": "ta",
  tamil: "ta",
  tanglish: "ta",
  tamilish: "ta",
  tamlish: "ta",
  "kn-in": "kn",
  kannada: "kn",
  kanglish: "kn",
  "ml-in": "ml",
  malayalam: "ml",
  malayamish: "ml",
  manglish: "ml",
  "en-us": "en",
  "en-gb": "en",
  "en-in": "en",
  english: "en",
};

function canonicalBaseLanguage(value) {
  if (typeof value !== "string") return null;
  return CANONICAL_BASE_LANGUAGES[value.trim().toLowerCase()] || null;
}

export function isSarvamOnlyEvalEnabled() {
  return Boolean(
    typeof import.meta !== "undefined" &&
      import.meta.env &&
      import.meta.env.VITE_DWANI_SARVAM_ONLY_EVAL === "true"
  );
}

/**
 * Routes the five code-mixed modes (or all modes when sarvamOnlyEval is enabled)
 * through the Dwani backend (`/v1/transcriptions`, saaras:v4).
 *
 * Never silently switches providers after a Sarvam API error.
 */
export async function transcribeWithCodeMixedCloud({
  filePath,
  language,
  processingMode,
  translationTarget,
  targetScript = "native",
  preferredLanguages,
  outputMode = null,
  sarvamOnlyEval = isSarvamOnlyEvalEnabled(),
  readWavBytes,
  cleanupWav,
  transcribeCloud,
  reprocess,
  transcribeLocal,
}) {
  const useSarvam = sarvamOnlyEval || isCodeMixedMode(language);
  if (!useSarvam) {
    return transcribeLocal(
      filePath,
      language,
      processingMode,
      translationTarget,
      preferredLanguages,
    );
  }

  let cloudResult = null;
  const isRomanTargetScript =
    processingMode === "translate" &&
    String(targetScript || "").trim().toLowerCase() === "roman";
  const isRomanizedTarget =
    processingMode === "translate" &&
    (isCodeMixedMode(translationTarget) || isRomanTargetScript);
  const srcBase = canonicalBaseLanguage(language);
  const tgtBase = canonicalBaseLanguage(translationTarget);
  const isSameKnownLanguage = Boolean(srcBase && tgtBase && srcBase === tgtBase);
  const isCrossLanguageTranslation =
    processingMode === "translate" && Boolean(translationTarget) && !isSameKnownLanguage;
  try {
    const audioBytes = await readWavBytes(filePath);
    // Translate mode (both same-language Roman like Telugu -> Tenglish and
    // cross-language like Telugu -> Hinglish) must use native "transcribe" ASR
    // output so backend conversion (Transliterate or Mayura -> Transliterate)
    // operates on clean native text, never Saaras "codemix" as a substitute.
    // Translation must start from a native-script ASR transcript. Never let
    // a stale UI outputMode (for example "translit" or "codemix") override it.
    // This keeps Saaras transcription and Mayura translation as separate stages.
    const resolvedOutputMode =
      processingMode === "translate"
        ? "transcribe"
        : outputMode || (isCodeMixedMode(language) ? "codemix" : "transcribe");
    cloudResult = await transcribeCloud({
      audioBytes,
      language,
      outputMode: resolvedOutputMode,
      ...(processingMode === "translate" && translationTarget
        ? { targetLanguage: translationTarget }
        : {}),
      ...(processingMode ? { processingMode } : {}),
      ...(targetScript ? { targetScript } : {}),
    });
  } catch (err) {
    if (err?.code === "CLOUD_ASR_DISABLED" && !sarvamOnlyEval) {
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
    if (sarvamOnlyEval) {
      const evalErr = new Error(
        "Sarvam AI is currently unavailable. Please try again. (Cloud auth/consent or Sarvam API is unavailable; local fallback is disabled.)"
      );
      evalErr.code = "SARVAM_EVAL_UNAVAILABLE";
      throw evalErr;
    }
    return transcribeLocal(
      filePath,
      language,
      processingMode,
      translationTarget,
      preferredLanguages,
    );
  }

  // A Translate request is not successful unless the backend confirms that
  // the requested conversion route completed. Do not present raw ASR text as
  // a successful translation when the backend silently skipped conversion.
  if (
    processingMode === "translate" &&
    translationTarget &&
    cloudResult.conversionCompleted !== true
  ) {
    // Audio is no longer needed once the cloud request has returned. Delete it
    // before failing closed so incomplete conversions never leave recordings behind.
    await cleanupWav(filePath).catch(() => {});
    const conversionErr = new Error(
      "Translation did not complete. The speech transcript was not converted to the selected target language. Please retry."
    );
    conversionErr.code = "CLOUD_CONVERSION_INCOMPLETE";
    conversionErr.status = 502;
    throw conversionErr;
  }

  await cleanupWav(filePath).catch(() => {});

  const transcript = cloudResult.transcript || "";
  const cloudOperations = Array.isArray(cloudResult.operationsExecuted)
    ? cloudResult.operationsExecuted
    : [];
  const cloudPerformedTransliteration = cloudOperations.includes("transliterate");
  const cloudCodeMixedOutput =
    String(cloudResult.outputMode || "").trim().toLowerCase() === "codemix" &&
    cloudPerformedTransliteration;
  const cloudConversionFinalized = Boolean(
    cloudResult.conversionApplied ||
      (cloudResult.romanizedApplied && isRomanizedTarget) ||
      cloudCodeMixedOutput
  );
  // In Sarvam-only / finalized cloud conversion mode, Rust reprocess must NEVER
  // overwrite the validated cloud output with local phonetic post-processing.
  const reprocessed =
    cloudConversionFinalized || sarvamOnlyEval
      ? null
      : await reprocess({
          rawText: transcript,
          language,
          processingMode,
          translationTarget,
        });

  const authoritativeText =
    cloudConversionFinalized || sarvamOnlyEval
      ? transcript
      : reprocessed?.processedText ?? transcript;
  const finalOutputSource = "sarvam_cloud";

  const backendProcessingMs = cloudResult.backendProcessingMs ?? cloudResult.processingMs ?? null;
  const sarvamApiLatencyMs = cloudResult.sarvamApiLatencyMs ?? null;

  return {
    text: authoritativeText,
    rawText: cloudResult.rawTranscript ?? reprocessed?.rawText ?? transcript,
    rawSarvamTranscript: cloudResult.rawTranscript ?? transcript,
    finalOutputSource,
    rustReprocessApplied: Boolean(reprocessed),
    stageTimingsMs: cloudResult.stageTimingsMs ?? null,
    transliteratedTranscript: null,
    selectedLanguage: language,
    whisperLanguage: cloudResult.language || language,
    detectedLanguage: cloudResult.language || language,
    codeMixProfile: isCodeMixedMode(language) ? language : null,
    provider: cloudResult.provider || "sarvam_saaras_v4",
    asrModel: cloudResult.model || "saaras:v4",
    isCloudProvider: true,
    processingMs: sarvamApiLatencyMs ?? backendProcessingMs ?? 0,
    sarvamApiLatencyMs,
    backendProcessingMs,
    audioUploadMs: cloudResult.audioUploadMs ?? null,
    audioDurationMs: cloudResult.audioDurationMs ?? null,
    clientRoundTripMs: cloudResult.clientRoundTripMs ?? null,
    vadMs: 0,
    postprocessMs: 0,
    endToEndMs: cloudResult.clientRoundTripMs ?? backendProcessingMs ?? 0,
    processingMode,
    cleanupStatus: reprocessed?.cleanupStatus ?? "skipped",
    cleanupProvider: reprocessed?.cleanupProvider ?? "none",
    cleanupNotice: reprocessed?.cleanupNotice ?? null,
    romanizedByAsr: Boolean(
      ((cloudResult.romanizedApplied || cloudResult.conversionApplied) && isRomanizedTarget) ||
        cloudCodeMixedOutput
    ),
    conversionApplied: Boolean(cloudResult.conversionApplied),
    conversionCompleted: Boolean(cloudResult.conversionCompleted),
    conversionRule: cloudResult.conversionRule ?? null,
    operationsExecuted: cloudResult.operationsExecuted ?? null,
    intermediateTranslatedText: cloudResult.intermediateTranslatedText ?? null,
    rawTransliteratedTranscript: cloudResult.rawTransliteratedTranscript ?? null,
    validationStatus: cloudResult.validationStatus ?? null,
    targetScript: cloudResult.targetScript ?? targetScript ?? null,
    translationProvider: cloudResult.translationProvider ?? null,
    translationModel: cloudResult.translationModel ?? null,
    transliterationProvider: cloudResult.transliterationProvider ?? null,
    conversion: cloudResult.conversion ?? null,
    backendBuildId: cloudResult.backendBuildId ?? null,
    conversionRouterVersion: cloudResult.conversionRouterVersion ?? null,
    apiPid: cloudResult.apiPid ?? null,
    outputMode: cloudResult.outputMode ?? null,
    translationStatus:
      cloudResult.conversionCompleted || cloudResult.conversionApplied || (cloudResult.romanizedApplied && isRomanizedTarget)
        ? "translated"
        : reprocessed?.translationStatus ?? "not_requested",
    translationError: reprocessed?.translationError ?? null,
    translationSession: reprocessed?.translationSession ?? null,
    intent: reprocessed?.intent ?? { type: "none" },
  };
}
