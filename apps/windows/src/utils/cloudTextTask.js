/**
 * Resolves and executes at most one cloud text task (translate or cleanup)
 * for a completed STT result, preserving original text on clarification or failure.
 */
function createOpaqueCorrelationId() {
  return `vtt-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 8)}`;
}

export async function applyCloudTextTaskForResult({
  sttResult,
  processingMode,
  translationTarget,
  targetScript = "native",
  language,
  audioDurationMs = null,
  idempotencyKey,
  runTask,
  translateTask,
}) {
  let finalText = sttResult.text || "";
  let cloudTaskNotice = null;
  let cloudTaskApplied = false;

  const vttType = sttResult.intent?.type;
  const vttRequested =
    (vttType === "translate_once" || vttType === "start_translation") &&
    sttResult.translationStatus !== "translated";
  const vttClarification = sttResult.translationStatus === "clarification_required";

  const sessionTranslateActive =
    processingMode !== "clean" &&
    Boolean(sttResult.translationSession?.active && sttResult.translationSession?.targetLanguage) &&
    sttResult.translationStatus !== "translated" &&
    sttResult.translationStatus !== "stopped" &&
    sttResult.translationStatus !== "session_activated";

  const isCloudTranslate =
    (processingMode === "translate" && sttResult.translationStatus !== "translated") ||
    vttRequested ||
    sessionTranslateActive;

  const resolvedTargetLanguage = vttRequested
    ? sttResult.intent?.target_language
    : processingMode === "translate"
      ? translationTarget
      : sttResult.translationSession?.targetLanguage;

  const correlationId = createOpaqueCorrelationId();
  const hasVttSource = Boolean((sttResult.intent?.source_text || "").trim());
  const backendOperations = Array.isArray(sttResult.operationsExecuted)
    ? sttResult.operationsExecuted
    : [];
  const backendConversionCompleted = Boolean(
    sttResult.conversionCompleted ||
    sttResult.conversionApplied ||
    sttResult.translationStatus === "translated"
  );
  const backendTranslationExecuted = backendOperations.includes("translate") ||
    Boolean(sttResult.intermediateTranslatedText);
  const backendTransliterationExecuted = backendOperations.includes("transliterate") ||
    Boolean(sttResult.romanizedByAsr);
  const conversionAlreadyApplied =
    processingMode === "translate" && backendConversionCompleted;
  const shouldRun =
    processingMode !== "raw" &&
    !vttClarification &&
    !conversionAlreadyApplied &&
    (vttRequested ? hasVttSource : finalText.trim().length > 0);

  const CODE_MIXED_IDENTITIES = new Set([
    "tenglish",
    "hinglish",
    "tanglish",
    "tamilish",
    "tamlish",
    "kanglish",
    "malayamish",
    "manglish",
  ]);
  const detectedLower = (sttResult.detectedLanguage || "").trim().toLowerCase();
  const resolvedSourceLanguage =
    sttResult.codeMixProfile ||
    (CODE_MIXED_IDENTITIES.has(detectedLower) ? sttResult.detectedLanguage : null) ||
    (language && language !== "auto" ? language : null) ||
    sttResult.detectedLanguage ||
    "auto";

  const diagnostics = {
    correlationId,
    asr: {
      provider: sttResult.provider || "Not available",
      model: sttResult.asrModel || sttResult.model || sttResult.modelName || "Not available",
      task: sttResult.provider === "sarvam_saaras_v4" ? "translit/asr" : "asr",
      detectedLanguage: sttResult.detectedLanguage || null,
      sourceCode: sttResult.whisperLanguage || null,
      audioDurationMs: audioDurationMs ?? null,
      latencyMs: sttResult.processingMs ?? null,
      vadMs: sttResult.vadMs ?? null,
      status: (sttResult.rawText ?? sttResult.text ?? "").trim() ? "completed" : "empty",
      errorCode: null,
      rawLength: (sttResult.rawText ?? sttResult.text ?? "").length,
      isEmpty: !(sttResult.rawText ?? sttResult.text ?? "").trim(),
    },
    languageDetection: {
      selectedLanguage: language || "auto",
      detectedLanguage: sttResult.detectedLanguage || null,
      detectedScript: sttResult.detectedScript || null,
      sourceIdentity: resolvedSourceLanguage,
      requestedTargetIdentity: resolvedTargetLanguage || null,
      targetScript: targetScript || "native",
    },
    rustIntent: {
      type: sttResult.intent?.type || "none",
      sourceTextLength: (sttResult.intent?.source_text || "").length,
      targetLanguage: sttResult.intent?.target_language || null,
      sessionActive: Boolean(sttResult.translationSession?.active),
      sessionTarget: sttResult.translationSession?.targetLanguage || null,
      localTranslatorStatus: sttResult.translationStatus || null,
    },
    frontend: {
      processingMode,
      vttRequested,
      sessionTranslateActive,
      isCloudTranslate,
      resolvedTargetLanguage: resolvedTargetLanguage || null,
      skipReason: shouldRun
        ? null
        : processingMode === "raw"
          ? "raw_mode"
          : conversionAlreadyApplied
            ? "conversion_already_applied"
            : vttClarification
              ? "clarification_required"
              : vttRequested && !hasVttSource
                ? "empty_vtt_source"
                : "empty_text",
    },
    transliteration: {
      requested: Boolean(
        sttResult.conversionRule === "RULE_B_TRANSLITERATE" ||
          sttResult.conversionRule === "RULE_D_TRANSLATE_AND_TRANSLITERATE" ||
          sttResult.romanizedByAsr
      ),
      executed: backendTransliterationExecuted,
      provider:
        sttResult.transliterationProvider ||
        (sttResult.romanizedByAsr ? "sarvam_transliterate" : "Not executed"),
      sourceLanguageCode: sttResult.detectedLanguage || null,
      targetLanguageCode: sttResult.romanizedByAsr ? "en-IN" : null,
      rawOutput: sttResult.rawTransliteratedTranscript ?? null,
      finalOutput: sttResult.romanizedByAsr ? sttResult.text : null,
      validationStatus:
        sttResult.validationStatus ||
        (sttResult.romanizedByAsr ? "passed" : "Not executed"),
      latencyMs: sttResult.stageTimingsMs?.transliteration_ms ?? null,
    },
    translation: {
      executed: backendTranslationExecuted,
      provider: backendTranslationExecuted
        ? sttResult.translationProvider || "Sarvam (backend)"
        : "Not executed",
      model: backendTranslationExecuted
        ? sttResult.translationModel || "Not available"
        : "Not executed",
      routeType: backendTranslationExecuted
        ? sttResult.conversion?.conversionRule || sttResult.conversionRule || "backend"
        : "Not executed",
      intermediateLanguage: sttResult.conversion?.targetLanguage || null,
      stageModels: backendTranslationExecuted && sttResult.translationModel
        ? [sttResult.translationModel]
        : null,
      stageLatenciesMs: sttResult.stageTimingsMs || null,
      sourceLanguage: resolvedSourceLanguage,
      targetLanguage: resolvedTargetLanguage || null,
      targetScript: sttResult.targetScript || targetScript || "native",
      latencyMs: sttResult.stageTimingsMs?.translation_ms ?? null,
      httpStatus: null,
      requestId: sttResult.correlationId || null,
      errorCode: null,
      validationStatus: backendTranslationExecuted
        ? sttResult.validationStatus || "completed_by_backend"
        : sttResult.validationStatus || "Not executed",
    },
    cloudApi: {
      called: false,
      correlationId,
      sourceLanguage: resolvedSourceLanguage,
      targetLanguage: resolvedTargetLanguage || null,
      httpStatus: null,
      errorCode: null,
      requestId: null,
      translatedReturned: false,
    },
  };

  if (shouldRun) {
    try {
      const sourceText = vttRequested
        ? sttResult.intent.source_text.trim()
        : isCloudTranslate
          ? finalText || sttResult.rawText
          : sttResult.rawText || finalText;

      let cloudResult = null;
      if (isCloudTranslate && typeof translateTask === "function") {
        diagnostics.cloudApi.called = true;
        cloudResult = await translateTask({
          text: sourceText,
          sourceLanguage: resolvedSourceLanguage,
          targetLanguage: resolvedTargetLanguage,
          ...(targetScript ? { targetScript } : {}),
          idempotencyKey,
        });
      } else {
        diagnostics.cloudApi.called = isCloudTranslate;
        cloudResult = await runTask({
          task: isCloudTranslate ? "translate" : "cleanup",
          text: sourceText,
          sourceLanguage: resolvedSourceLanguage,
          ...(isCloudTranslate && resolvedTargetLanguage
            ? { targetLanguage: resolvedTargetLanguage }
            : {}),
        });
      }

      if (cloudResult?.text) {
        finalText = cloudResult.text;
        cloudTaskApplied = true;
        diagnostics.cloudApi.httpStatus = cloudResult.httpStatus ?? 200;
        diagnostics.cloudApi.requestId = cloudResult.requestId || null;
        diagnostics.cloudApi.translatedReturned = true;
        if (isCloudTranslate) {
          diagnostics.translation.executed = true;
          diagnostics.translation.provider = cloudResult.provider || "Not available";
          diagnostics.translation.model = cloudResult.model || "Not available";
          diagnostics.translation.routeType = cloudResult.routeType || "direct";
          diagnostics.translation.intermediateLanguage = cloudResult.intermediateLanguage || null;
          diagnostics.translation.stageModels = cloudResult.stageModels || null;
          diagnostics.translation.stageLatenciesMs = cloudResult.stageLatenciesMs || null;
          diagnostics.translation.sourceLanguage = cloudResult.sourceLanguage || resolvedSourceLanguage;
          diagnostics.translation.targetLanguage = cloudResult.targetLanguage || resolvedTargetLanguage || null;
          diagnostics.translation.latencyMs = cloudResult.processingMs ?? null;
          diagnostics.translation.httpStatus = cloudResult.httpStatus ?? 200;
          diagnostics.translation.requestId = cloudResult.requestId || null;
          diagnostics.translation.validationStatus = cloudResult.validationStatus || "passed";
        }
      } else if (diagnostics.cloudApi.called) {
        diagnostics.cloudApi.errorCode = "AUTH_OR_CONSENT_INACTIVE";
        diagnostics.frontend.skipReason = "auth_or_consent_inactive";
        if (isCloudTranslate) {
          diagnostics.translation.errorCode = "AUTH_OR_CONSENT_INACTIVE";
          diagnostics.translation.validationStatus = "skipped";
        }
      }
    } catch (err) {
      diagnostics.cloudApi.httpStatus = err?.status ?? null;
      diagnostics.cloudApi.errorCode = err?.code || "CLOUD_ERROR";
      if (isCloudTranslate) {
        diagnostics.translation.executed = true;
        diagnostics.translation.httpStatus = err?.status ?? null;
        diagnostics.translation.errorCode = err?.code || "CLOUD_ERROR";
        diagnostics.translation.validationStatus =
          err?.code === "TRANSLATION_OUTPUT_INVALID" ? "rejected" : "failed";
      }
      cloudTaskNotice = isCloudTranslate
        ? "Cloud translation unavailable; kept the original transcript. " + (err.message || "")
        : "Cloud AI unavailable; kept the local result. " + (err.message || "");
    }
  }

  const finalOutputSource = cloudTaskApplied
    ? "sarvam_cloud"
    : sttResult.finalOutputSource || (sttResult.isCloudProvider ? "sarvam_cloud" : "local_rust");

  diagnostics.finalResult = {
    finalOutputSource,
    cloudTaskApplied,
    originalPreserved: (finalText || "") === (sttResult.rawText ?? sttResult.text ?? ""),
  };

  return {
    finalText,
    finalOutputSource,
    cloudTaskNotice,
    cloudTaskApplied,
    vttClarification,
    isTranslation: isCloudTranslate,
    targetLanguage: resolvedTargetLanguage || null,
    diagnostics,
  };
}

/**
 * Separates translation notices from cleanup notices so Auto-mode VTT errors
 * or missing auth/consent are never mislabeled under "Text cleanup skipped".
 */
export function resolvePostTaskNotices({ sttResult, cloudTaskResult }) {
  const { cloudTaskNotice, cloudTaskApplied, vttClarification, isTranslation } = cloudTaskResult;
  if (vttClarification && !cloudTaskApplied) {
    return {
      translationNotice: sttResult.translationError || "Translation command needs clarification.",
      cleanupNotice: sttResult.cleanupNotice || null,
    };
  }
  if (isTranslation && !cloudTaskApplied) {
    return {
      translationNotice:
        cloudTaskNotice || "Sign in and enable Cloud AI processing consent in Settings to translate.",
      cleanupNotice: sttResult.cleanupNotice || null,
    };
  }
  return {
    translationNotice: null,
    cleanupNotice: cloudTaskNotice || sttResult.cleanupNotice || null,
  };
}
