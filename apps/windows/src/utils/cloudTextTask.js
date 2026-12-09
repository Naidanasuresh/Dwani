/**
 * Resolves and executes at most one cloud text task (translate or cleanup)
 * for a completed STT result, preserving original text on clarification or failure.
 */
export async function applyCloudTextTaskForResult({
  sttResult,
  processingMode,
  translationTarget,
  language,
  runTask,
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
    processingMode === "translate" || vttRequested || sessionTranslateActive;

  const shouldRun =
    processingMode !== "raw" &&
    !vttClarification &&
    (finalText.trim().length > 0 || (vttRequested && (sttResult.intent?.source_text || "").trim().length > 0));

  if (shouldRun) {
    try {
      const sourceText = vttRequested
        ? sttResult.intent?.source_text || finalText
        : isCloudTranslate
          ? finalText || sttResult.rawText
          : sttResult.rawText || finalText;

      const resolvedSourceLanguage =
        sttResult.codeMixProfile ||
        (language && language !== "auto" ? language : null) ||
        sttResult.detectedLanguage ||
        "auto";

      const resolvedTargetLanguage = vttRequested
        ? sttResult.intent?.target_language
        : processingMode === "translate"
          ? translationTarget
          : sttResult.translationSession?.targetLanguage;

      const cloudResult = await runTask({
        task: isCloudTranslate ? "translate" : "cleanup",
        text: sourceText,
        sourceLanguage: resolvedSourceLanguage,
        ...(isCloudTranslate && resolvedTargetLanguage
          ? { targetLanguage: resolvedTargetLanguage }
          : {}),
      });

      if (cloudResult?.text) {
        finalText = cloudResult.text;
        cloudTaskApplied = true;
      }
    } catch (err) {
      cloudTaskNotice = "Cloud AI unavailable; kept the local result. " + (err.message || "");
    }
  }

  return { finalText, cloudTaskNotice, cloudTaskApplied, vttClarification };
}
