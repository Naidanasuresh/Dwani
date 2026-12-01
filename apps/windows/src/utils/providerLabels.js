export function formatAsrProvider(provider) {
  switch (provider) {
    case "indic_conformer":
      return "IndicConformer";
    case "indic_conformer_tenglish":
      return "IndicConformer Tenglish";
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
    default:
      return "Running local speech recognition on CPU...";
  }
}
