export const DICTATION_STATES = [
  {
    id: "idle",
    label: "Idle",
    statusTitle: "Ready to dictate",
    statusDetail: "Hold Ctrl + Space or click the microphone to preview recording state.",
    widgetLabel: "Ready",
  },
  {
    id: "recording",
    label: "Recording",
    statusTitle: "Listening… (UI preview)",
    statusDetail: "Visual recording state active. No live audio is being captured in this milestone.",
    widgetLabel: "Listening",
  },
  {
    id: "processing",
    label: "Processing",
    statusTitle: "Formatting speech… (UI preview)",
    statusDetail: "Visual processing state active. Speech recognition is not connected yet.",
    widgetLabel: "Processing",
  },
  {
    id: "completed",
    label: "Completed",
    statusTitle: "Dictation ready (UI preview)",
    statusDetail: "Visual completed state active. No transcription text was generated.",
    widgetLabel: "Done",
  },
];

export const LANGUAGE_OPTIONS = [
  { code: "auto", label: "Auto Detect", available: true },
  { code: "en-US", label: "English (US)", available: true },
  { code: "en-GB", label: "English (UK)", available: true },
  { code: "te-IN", label: "Telugu (తెలుగు)", available: true },
  { code: "hi-IN", label: "Hindi (हिन्दी)", available: true },
  { code: "kn-IN", label: "Kannada (ಕನ್ನಡ)", available: true },
  { code: "ta-IN", label: "Tamil (தமிழ்)", available: true },
  { code: "ml-IN", label: "Malayalam (മലയാളം)", available: true },
  { code: "tenglish", label: "Tenglish (Telugu + English)", available: true },
  { code: "hinglish", label: "Hinglish (Hindi + English)", available: true },
  { code: "tamlish", label: "Tanglish (Tamil + English)", available: true },
  { code: "kanglish", label: "Kanglish (Kannada + English)", available: true },
  { code: "manglish", label: "Manglish (Malayalam + English)", available: true },
];

export const PROCESSING_MODES = [
  { id: "auto", label: "Auto" },
  { id: "raw", label: "Raw" },
  { id: "clean", label: "Clean" },
  { id: "translate", label: "Translate" },
];

export const TRANSLATION_TARGETS = [
  "Telugu",
  "Hindi",
  "English",
  "Kannada",
  "Tamil",
  "Malayalam",
  "Tenglish",
  "Hinglish",
  "Tanglish",
  "Kanglish",
  "Malayamish",
];

export const ROMAN_SUPPORTED_TARGETS = new Set([
  "Telugu",
  "Hindi",
  "Tamil",
  "Kannada",
  "Malayalam",
  "Tenglish",
  "Hinglish",
  "Tanglish",
  "Kanglish",
  "Malayamish",
]);

export const TARGET_SCRIPT_OPTIONS = [
  { id: "native", label: "Native" },
  { id: "roman", label: "Roman" },
];

export const SAMPLE_DICTATIONS = [
  {
    id: "sample-1",
    app: "Slack",
    timestamp: "Today, 2:14 PM",
    duration: "0:12",
    language: "English",
    text: "Hey team, I pushed the updated layout tokens for the desktop client. Let's review the spacing and typography before we wire up the audio pipeline.",
  },
  {
    id: "sample-2",
    app: "Notion",
    timestamp: "Today, 11:40 AM",
    duration: "0:24",
    language: "English",
    text: "Action items from standup: finalize the floating dictation bar states, verify Windows Tauri window sizing, and prepare the microphone permission flow.",
  },
  {
    id: "sample-3",
    app: "VS Code",
    timestamp: "Yesterday, 6:05 PM",
    duration: "0:09",
    language: "English",
    text: "TODO: connect the native hotkey listener to toggle the floating widget without stealing focus from the active editor.",
  },
];

export const SAMPLE_DICTIONARY = [
  { term: "Dwani", note: "Product name — custom capitalization" },
  { term: "Wispr Flow", note: "Reference dictation workflow" },
  { term: "Tauri", note: "Desktop runtime" },
];
