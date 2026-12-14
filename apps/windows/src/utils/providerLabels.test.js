import test from "node:test";
import assert from "node:assert/strict";
import { formatAsrProvider, formatProcessingDetail, formatTimingSummary } from "./providerLabels.js";

test("formatProcessingDetail returns provider-aware messages", () => {
  assert.equal(formatProcessingDetail("whisper"), "Running Whisper on CPU...");
  assert.equal(
    formatProcessingDetail("indic_conformer"),
    "Running IndicConformer on CPU...",
  );
  assert.equal(
    formatProcessingDetail("indic_conformer_tenglish"),
    "Recognizing Tenglish with IndicConformer...",
  );
  assert.equal(
    formatProcessingDetail("sarvam"),
    "Transcribing with Sarvam Saaras v4 (Cloud)...",
  );
  assert.equal(
    formatProcessingDetail(undefined),
    "Running local speech recognition on CPU...",
  );
});

test("formatAsrProvider maps known and unknown providers safely", () => {
  assert.equal(formatAsrProvider("whisper"), "Whisper");
  assert.equal(formatAsrProvider("indic_conformer"), "IndicConformer");
  assert.equal(
    formatAsrProvider("indic_conformer_tenglish"),
    "IndicConformer Tenglish",
  );
  assert.equal(formatAsrProvider("sarvam"), "Sarvam Saaras v4 (Cloud)");
  assert.equal(
    formatAsrProvider("sarvam_tenglish"),
    "Sarvam Saaras v4 (Cloud)",
  );
  assert.equal(formatAsrProvider(null), "Unknown");
});

test("formatTimingSummary separates audio duration, Sarvam API latency, and total without CPU label", () => {
  const cloudSummary = formatTimingSummary({
    provider: "sarvam_saaras_v4",
    isCloudProvider: true,
    audioDurationMs: 8000,
    sarvamApiLatencyMs: 2700,
    totalElapsedMs: 3100,
  });
  assert.equal(cloudSummary, "Audio: 8.0s | Sarvam API: 2.70s | Total: 3.10s");
  assert.doesNotMatch(cloudSummary, /CPU/);

  const missingSummary = formatTimingSummary({
    provider: "sarvam_saaras_v4",
    audioDurationMs: null,
    sarvamApiLatencyMs: null,
    totalElapsedMs: null,
  });
  assert.equal(missingSummary, "Audio: N/A | Sarvam API: N/A | Total: N/A");
});
