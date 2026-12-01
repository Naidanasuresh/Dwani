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
  { code: "en-US", label: "English (US)", available: true },
  { code: "en-GB", label: "English (UK)", available: true },
  { code: "te-IN", label: "Telugu (తెలుగు)", available: true },
  { code: "hi-IN", label: "Hindi (हिन्दी) — Preview", available: true },
  { code: "tenglish", label: "Tenglish (Mixed) — Experimental", available: true },
  { code: "hinglish", label: "Hinglish (Mixed) — Experimental", available: true },
  { code: "tamlish", label: "Tamlish (Mixed) — Experimental", available: true },
  { code: "kanglish", label: "Kanglish (Mixed) — Experimental", available: true },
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
  "Marathi",
  "Bengali",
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
