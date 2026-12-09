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
