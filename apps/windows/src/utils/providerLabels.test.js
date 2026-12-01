import test from "node:test";
import assert from "node:assert/strict";
import { formatAsrProvider, formatProcessingDetail } from "./providerLabels.js";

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
  assert.equal(formatAsrProvider(null), "Unknown");
});
