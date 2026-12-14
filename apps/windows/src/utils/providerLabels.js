export function formatAsrProvider(provider) {
  switch (provider) {
    case "indic_conformer":
      return "IndicConformer";
    case "indic_conformer_tenglish":
      return "IndicConformer Tenglish";
    case "sarvam":
    case "sarvam_tenglish":
    case "sarvam_saaras_v4":
      return "Sarvam Saaras v4 (Cloud)";
    case "whisper":
      return "Whisper";
    case "cloud":
      return "Cloud";
    default:
      return provider ? String(provider) : "Unknown";
  }
}

export function formatProcessingDetail(provider) {
  switch (provider) {
    case "whisper":
      return "Running Whisper on CPU...";
    case "indic_conformer":
      return "Running IndicConformer on CPU...";
    case "indic_conformer_tenglish":
      return "Recognizing Tenglish with IndicConformer...";
    case "sarvam":
    case "sarvam_tenglish":
    case "sarvam_saaras_v4":
      return "Transcribing with Sarvam Saaras v4 (Cloud)...";
    default:
      return "Running local speech recognition on CPU...";
  }
}

export function formatTimingSummary(meta) {
  if (!meta) return "Audio: N/A | Total: N/A";
  const audioMs = meta.audioDurationMs ?? meta.durationMs ?? null;
  const audioLabel = audioMs != null ? `${(audioMs / 1000).toFixed(1)}s` : "N/A";
  const isCloud = Boolean(
    meta.isCloudProvider ||
      ["sarvam", "sarvam_tenglish", "sarvam_saaras_v4", "sarvam_mayura"].includes(meta.provider)
  );
  const procMs = isCloud
    ? (meta.sarvamApiLatencyMs ?? meta.backendProcessingMs ?? meta.processingMs ?? null)
    : (meta.processingMs ?? null);
  const procLabel = procMs != null ? `${(procMs / 1000).toFixed(2)}s` : "N/A";
  const totalMs = meta.totalElapsedMs ?? meta.uiEndToEndMs ?? meta.endToEndMs ?? null;
  const totalLabel = totalMs != null ? `${(totalMs / 1000).toFixed(2)}s` : "N/A";
  return isCloud
    ? `Audio: ${audioLabel} | Sarvam API: ${procLabel} | Total: ${totalLabel}`
    : `Audio: ${audioLabel} | CPU: ${procLabel} | Total: ${totalLabel}`;
}
