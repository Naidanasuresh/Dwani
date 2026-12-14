import React, { useState } from "react";
import {
  LANGUAGE_OPTIONS,
  PROCESSING_MODES,
  ROMAN_SUPPORTED_TARGETS,
  SAMPLE_DICTATIONS,
  TARGET_SCRIPT_OPTIONS,
  TRANSLATION_TARGETS,
} from "../data/sampleDictations";
import { DESKTOP_ONLY_MESSAGE } from "../services/audioService";
import {
  formatAsrProvider,
  formatProcessingDetail,
  formatTimingSummary,
} from "../utils/providerLabels";
import { isCodeMixedMode, isSarvamOnlyEvalEnabled } from "../utils/cloudAsr";
import {
  MicIcon,
  GlobeIcon,
  KeyboardIcon,
  CheckIcon,
  CopyIcon,
} from "./Icons";

function formatCleanupBanner(cleanupStatus, cleanupProvider, cleanupNotice) {
  if (!cleanupStatus) return null;

  const providerLabel =
    cleanupProvider === "local_ai"
      ? "Local AI"
      : cleanupProvider === "rule_based"
        ? "Rule-based"
        : cleanupProvider || "Unknown";

  switch (cleanupStatus) {
    case "applied":
      return {
        label: `Text cleanup applied (${providerLabel})`,
        detail: null,
        tone: "applied",
      };
    case "skipped":
      return {
        label: "Text cleanup skipped",
        detail: cleanupNotice || null,
        tone: "skipped",
      };
    case "fallback":
      return {
        label: "AI cleanup unavailable or failed. Safe fallback applied.",
        detail: cleanupNotice || null,
        tone: "fallback",
      };
    case "unavailable":
      return {
        label:
          "Local AI cleanup is not configured. Using rule-based cleanup where supported.",
        detail: null,
        tone: "unavailable",
      };
    default:
      return null;
  }
}

export default function HomeView({
  isDesktopApp = false,
  dictationState,
  processingPhase = "idle",
  isBusy,
  audioLevel,
  devices,
  selectedDevice,
  onSelectDevice,
  onRefreshDevices,
  recordingMeta,
  transcriptText,
  rawTranscript = "",
  onChangeTranscript,
  onClearTranscript,
  onCopyTranscript,
  copiedBanner,
  transcriptionMeta,
  cleanupStatus = null,
  cleanupProvider = null,
  cleanupNotice = null,
  sttStatus,
  hotkeyStatus,
  insertionNotice,
  recordingError,
  canRetryTranscription = false,
  onRetryTranscription,
  onDismissError,
  onToggleRecording,
  onStopRecording,
  onCancelRecording,
  language,
  onChangeLanguage,
  processingMode = "auto",
  onChangeProcessingMode,
  translationTarget = "Telugu",
  onChangeTranslationTarget,
  translationScript = "native",
  onChangeTranslationScript,
  translationSession,
  onDisableTranslationSession,
  translationNotice,
  vttDiagnostics = null,
  onRetryTranslation,
  onInsertTranscript,
  showWidget,
  onToggleWidget,
}) {
  const [copiedId, setCopiedId] = useState(null);
  const [showRaw, setShowRaw] = useState(false);

  const activeProvider = sttStatus?.providers?.find((p) =>
    p.supportedModes?.includes(language),
  );
  const sttReady = activeProvider
    ? activeProvider.ready
    : Boolean(sttStatus?.engineInstalled && sttStatus?.modelInstalled);

  const statusCopy = {
    idle: {
      label: isDesktopApp ? "Idle" : "Browser Preview",
      title: isDesktopApp ? "Ready to dictate" : "Desktop runtime required",
      detail: isDesktopApp
        ? "Press Ctrl + Space or click the microphone to start voice typing."
        : DESKTOP_ONLY_MESSAGE,
    },
    recording: {
      label: "Listening",
      title: recordingMeta?.deviceName
        ? `Listening on ${recordingMeta.deviceName}`
        : "Listening…",
      detail: "Speak naturally. Press Ctrl + Space again or click Stop to transcribe.",
    },
    processing: {
      label: "Processing",
      title:
        processingPhase === "translating"
          ? "Translating with Sarvam Mayura (Cloud)…"
          : isSarvamOnlyEvalEnabled() || isCodeMixedMode(language)
            ? "Transcribing with Sarvam Saaras v4 (Cloud)…"
            : "Transcribing speech…",
      detail:
        processingPhase === "translating"
          ? "Translating text via Sarvam Mayura (Cloud)..."
          : isSarvamOnlyEvalEnabled() || isCodeMixedMode(language)
            ? "Waiting for Sarvam Saaras v4 (Cloud)..."
            : formatProcessingDetail(activeProvider?.provider),
    },
    completed: {
      label: "Completed",
      title: "Transcription ready",
      detail: "Edit the recognized text below or copy it to your clipboard.",
    },
  }[dictationState] || {
    label: "Idle",
    title: "Ready to dictate",
    detail: "",
  };

  const handleCopySample = async (id, text) => {
    try {
      await navigator.clipboard.writeText(text);
      setCopiedId(id);
      setTimeout(() => setCopiedId(null), 1600);
    } catch {
      // Clipboard unavailable.
    }
  };

  const meterPercent = Math.min(100, Math.round(audioLevel * 280));
  const cleanupInfo = formatCleanupBanner(
    cleanupStatus,
    cleanupProvider,
    cleanupNotice,
  );

  return (
    <div className="home-view">
      <header className="view-header">
        <div>
          <h1 className="view-title">Welcome to Dwani</h1>
          <p className="view-subtitle">
            Local, private voice-to-text on Windows.
          </p>
        </div>

        <button
          type="button"
          className={`widget-toggle-btn ${showWidget ? "is-active" : ""}`}
          onClick={onToggleWidget}
        >
          <span className="widget-toggle-dot" aria-hidden="true" />
          <span>{showWidget ? "Hide Floating Widget" : "Show Floating Widget"}</span>
        </button>
      </header>

      {!isDesktopApp && (
        <div className="info-banner" role="status">
          <span>{DESKTOP_ONLY_MESSAGE}</span>
        </div>
      )}

      {isDesktopApp && sttStatus && !sttReady && (
        <div className="info-banner" role="status">
          <span>
            {activeProvider ? (
              <>
                {activeProvider.displayName} setup needed:{" "}
                {activeProvider.missingItems?.join(" • ")}
              </>
            ) : (
              <>
                Local Whisper setup needed:{" "}
                {!sttStatus.engineInstalled &&
                  `missing whisper-cli.exe (${sttStatus.enginePath})`}
                {!sttStatus.engineInstalled && !sttStatus.modelInstalled && " • "}
                {!sttStatus.modelInstalled &&
                  `missing ${sttStatus.modelName} (${sttStatus.modelPath})`}
              </>
            )}
          </span>
        </div>
      )}

      {isDesktopApp &&
        hotkeyStatus &&
        (!hotkeyStatus.registered || hotkeyStatus.fallbackUsed) &&
        hotkeyStatus.error && (
          <div className="info-banner" role="status">
            <span>{hotkeyStatus.error}</span>
          </div>
        )}

      {isDesktopApp && insertionNotice && (
        <div className="info-banner" role="status">
          <span>
            {insertionNotice.inserted
              ? `Inserted at cursor${insertionNotice.targetApp ? ` (${insertionNotice.targetApp})` : ""}${insertionNotice.clipboardRestored ? " • Clipboard restored" : ""}`
              : insertionNotice.reason || "Transcript ready — use Copy Text."}
          </span>
        </div>
      )}

      {translationSession?.active && (
        <div className="info-banner session-banner" role="status">
          <span>
            Persistent Translation Mode: <strong>{translationSession.targetLanguage}</strong>
          </span>
          <button
            type="button"
            className="action-btn action-btn-secondary"
            onClick={onDisableTranslationSession}
          >
            Stop Translation
          </button>
        </div>
      )}

      {translationNotice && (
        <div className="info-banner" role="status">
          <span>{translationNotice}</span>
          {rawTranscript && onRetryTranslation && (
            <button
              type="button"
              className="action-btn action-btn-secondary"
              disabled={isBusy}
              onClick={onRetryTranslation}
            >
              Retry Translation
            </button>
          )}
        </div>
      )}

      {import.meta.env.DEV && vttDiagnostics && (
        <details className="panel-card" style={{ marginTop: 8 }}>
          <summary className="setting-title" style={{ cursor: "pointer" }}>
            VTT Pipeline Diagnostics (Dev · {vttDiagnostics.correlationId})
          </summary>
          <div style={{ fontSize: 11, marginTop: 8, display: "grid", gap: 4 }}>
            <div>
              <strong>0. Build & Route Identity:</strong>{" "}
              frontend={vttDiagnostics.runtimeIdentity?.frontendBuildId || "unknown"} ·
              backend={vttDiagnostics.runtimeIdentity?.backendBuildId || "unknown"} ·
              router={vttDiagnostics.runtimeIdentity?.conversionRouterVersion || "unknown"} ·
              apiPid={vttDiagnostics.runtimeIdentity?.apiPid ?? "unknown"} ·
              rule={vttDiagnostics.runtimeIdentity?.conversionRule || "none"} ·
              ops={Array.isArray(vttDiagnostics.runtimeIdentity?.operationsExecuted) ? vttDiagnostics.runtimeIdentity.operationsExecuted.join("→") : "none"} ·
              asrMode={vttDiagnostics.runtimeIdentity?.outputMode || "unknown"} ·
              script={vttDiagnostics.runtimeIdentity?.resolvedTargetScript || "unknown"}
            </div>
            <div>
              <strong>1. Audio Input:</strong>{" "}
              {vttDiagnostics.audioInput?.durationMs != null
                ? `${vttDiagnostics.audioInput.durationMs} ms`
                : "Not available"}
            </div>
            <div>
              <strong>2. ASR:</strong> provider={vttDiagnostics.asr?.provider || "Not available"} ·
              model={vttDiagnostics.asr?.model || "Not available"} ·
              latency={vttDiagnostics.asr?.latencyMs != null ? `${vttDiagnostics.asr.latencyMs} ms` : "Not available"} ·
              status={vttDiagnostics.asr?.status || "Not available"}
            </div>
            <div>
              <strong>3. Language Detection:</strong> selected={vttDiagnostics.languageDetection?.selectedLanguage || "auto"} ·
              detected={vttDiagnostics.languageDetection?.detectedLanguage || "Not available"} ·
              script={vttDiagnostics.languageDetection?.detectedScript || "Not available"} ·
              sourceIdentity={vttDiagnostics.languageDetection?.sourceIdentity || "Not available"} ·
              targetIdentity={vttDiagnostics.languageDetection?.requestedTargetIdentity || "None"}
            </div>
            <div>
              <strong>4. Translation Intent:</strong> type={vttDiagnostics.rustIntent?.type || "none"} ·
              target={vttDiagnostics.rustIntent?.targetLanguage || "None"} ·
              session={vttDiagnostics.rustIntent?.sessionActive ? vttDiagnostics.rustIntent.sessionTarget : "inactive"}
            </div>
            <div>
              <strong>5. Source Extraction:</strong>{" "}
              {vttDiagnostics.rustIntent?.sourceTextLength
                ? `${vttDiagnostics.rustIntent.sourceTextLength} chars`
                : "Not extracted"}
            </div>
            <div>
              <strong>6. Translation:</strong>{" "}
              {vttDiagnostics.translation?.executed
                ? `provider=${vttDiagnostics.translation.provider} · model=${vttDiagnostics.translation.model} · route=${vttDiagnostics.translation.routeType}${vttDiagnostics.translation.intermediateLanguage ? ` (via ${vttDiagnostics.translation.intermediateLanguage})` : ""} · latency=${vttDiagnostics.translation.latencyMs ?? "?"} ms · HTTP=${vttDiagnostics.translation.httpStatus ?? "?"}`
                : `Not executed (${vttDiagnostics.frontend?.skipReason || "no_translation_requested"})`}
            </div>
            <div>
              <strong>6b. Transliteration:</strong>{" "}
              {vttDiagnostics.transliteration?.executed
                ? `provider=${vttDiagnostics.transliteration.provider} · ${vttDiagnostics.transliteration.sourceLanguageCode || "?"}→${vttDiagnostics.transliteration.targetLanguageCode || "en-IN"} · latency=${vttDiagnostics.transliteration.latencyMs ?? "?"} ms · raw="${vttDiagnostics.transliteration.rawOutput || ""}"`
                : "Not executed"}
            </div>
            <div>
              <strong>7. Output Validation:</strong>{" "}
              {vttDiagnostics.outputValidation?.status || vttDiagnostics.translation?.validationStatus || "Not executed"}
            </div>
            <div>
              <strong>8. Final Result:</strong>{" "}
              finalOutputSource={vttDiagnostics.finalResult?.finalOutputSource || "unknown"} ·
              rustReprocess={String(Boolean(vttDiagnostics.finalResult?.rustReprocessApplied))} ·
              originalPreserved={String(Boolean(vttDiagnostics.finalResult?.originalPreserved))} ·
              requestId={vttDiagnostics.translation?.requestId || "Not executed"}
            </div>
          </div>
          <pre
            style={{
              fontSize: 11,
              whiteSpace: "pre-wrap",
              wordBreak: "break-word",
              marginTop: 8,
            }}
          >
            {JSON.stringify(vttDiagnostics, null, 2)}
          </pre>
        </details>
      )}

      {recordingError && (
        <div className="error-banner" role="alert">
          <div className="error-banner-body">
            <div className="error-banner-title">{recordingError.message}</div>
            {recordingError.hint && (
              <div className="error-banner-hint">{recordingError.hint}</div>
            )}
            {canRetryTranscription && transcriptText && (
              <div className="error-banner-hint">
                Previous successful transcript is preserved below; retrying only processes the latest failed recording.
              </div>
            )}
          </div>
          <div className="error-actions">
            {canRetryTranscription && onChangeLanguage && (
              <select
                className="control-select"
                aria-label="Language for retry"
                value={language}
                onChange={(e) => onChangeLanguage(e.target.value)}
                disabled={isBusy}
              >
                {LANGUAGE_OPTIONS.map((opt) => (
                  <option key={opt.code} value={opt.code} disabled={!opt.available}>
                    {opt.label}
                  </option>
                ))}
              </select>
            )}
            {canRetryTranscription && onRetryTranscription && (
              <button
                type="button"
                className="action-btn action-btn-secondary"
                onClick={onRetryTranscription}
                disabled={isBusy}
              >
                Retry Transcription
              </button>
            )}
            <button
              type="button"
              className="error-dismiss-btn"
              onClick={onDismissError}
              aria-label="Dismiss error"
            >
              ×
            </button>
          </div>
        </div>
      )}

      {/* Hero Dictation Control Card */}
      <section className={`dictation-hero is-${dictationState}`} aria-label="Dictation controls">
        <div className="dictation-hero-main">
          <div className="mic-stage">
            <div className={`mic-ring mic-ring-outer is-${dictationState}`} aria-hidden="true" />
            <div className={`mic-ring mic-ring-inner is-${dictationState}`} aria-hidden="true" />
            <button
              type="button"
              className={`mic-button is-${dictationState}`}
              onClick={onToggleRecording}
              disabled={!isDesktopApp || isBusy}
              title={!isDesktopApp ? DESKTOP_ONLY_MESSAGE : undefined}
              aria-pressed={dictationState === "recording"}
              aria-label={
                dictationState === "recording"
                  ? "Stop and transcribe"
                  : "Start voice typing"
              }
            >
              {dictationState === "completed" ? (
                <CheckIcon size={26} />
              ) : (
                <MicIcon size={26} />
              )}
            </button>
          </div>

          <div className="status-area" role="status" aria-live="polite">
            <div className="status-pill-row">
              <span className={`status-indicator is-${dictationState}`}>
                <span className="status-dot" aria-hidden="true" />
                <span>{statusCopy.label}</span>
              </span>
              {dictationState === "recording" && (
                <div className="live-meter" aria-label="Live microphone input level">
                  <div
                    className="live-meter-fill"
                    style={{ width: `${meterPercent}%` }}
                  />
                </div>
              )}
            </div>
            <h2 className="status-title">{statusCopy.title}</h2>
            <p className="status-detail">{statusCopy.detail}</p>

            {dictationState === "recording" && (
              <div className="recording-actions">
                <button
                  type="button"
                  className="action-btn action-btn-stop"
                  onClick={onStopRecording}
                  disabled={isBusy}
                >
                  Stop &amp; Transcribe
                </button>
                <button
                  type="button"
                  className="action-btn action-btn-cancel"
                  onClick={onCancelRecording}
                  disabled={isBusy}
                >
                  Cancel (Esc)
                </button>
              </div>
            )}
          </div>
        </div>

        {/* Recognized Text Output */}
        {(dictationState === "completed" || transcriptText.length > 0) && (
          <div className="transcript-card" aria-label="Recognized text">
            <div className="transcript-header">
              <span className="transcript-title">Recognized Text</span>
              {transcriptionMeta && (
                <span className="section-meta">
                  {transcriptionMeta.detectedLanguage &&
                  transcriptionMeta.detectedLanguage !== "unknown"
                    ? `${transcriptionMeta.detectedLanguage} detected`
                    : transcriptionMeta.selectedLanguage}{" "}
                  ({formatAsrProvider(transcriptionMeta.provider)}:{" "}
                  {(transcriptionMeta.whisperLanguage || "unknown").toUpperCase()}) •{" "}
                  {formatTimingSummary(transcriptionMeta)}
                </span>
              )}
            </div>

            <textarea
              className="transcript-textarea"
              rows={4}
              value={transcriptText}
              onChange={(e) => onChangeTranscript(e.target.value)}
              placeholder="No speech detected."
              aria-label="Editable transcription text"
            />

            {cleanupInfo && (
              <div
                className={`cleanup-status-row is-${cleanupInfo.tone}`}
                role="status"
              >
                <span className="cleanup-status-label">{cleanupInfo.label}</span>
                {cleanupInfo.detail && (
                  <span className="cleanup-status-detail">{cleanupInfo.detail}</span>
                )}
              </div>
            )}

            <div className="transcript-footer">
              <span className="transcript-hint">
                Press Enter (outside editor) to copy • Esc cancels recording
              </span>
              <div className="transcript-actions">
                {rawTranscript && (
                  <button
                    type="button"
                    className="action-btn action-btn-secondary"
                    onClick={() => setShowRaw((v) => !v)}
                  >
                    {showRaw ? "Hide Original" : "Original Transcript"}
                  </button>
                )}
                <button
                  type="button"
                  className="action-btn action-btn-secondary"
                  onClick={onClearTranscript}
                >
                  Clear
                </button>
                <button
                  type="button"
                  className="action-btn action-btn-primary"
                  onClick={onCopyTranscript}
                  disabled={!transcriptText.trim()}
                >
                  {copiedBanner ? "Copied" : "Copy Text"}
                </button>
                {isDesktopApp && onInsertTranscript && (
                  <button
                    type="button"
                    className="action-btn action-btn-secondary"
                    onClick={onInsertTranscript}
                    disabled={isBusy || !transcriptText.trim()}
                  >
                    Insert Text
                  </button>
                )}
              </div>
            </div>

            {showRaw && rawTranscript && (
              <div className="raw-transcript-box">
                <span className="result-stat-label">Original ASR Transcript (Preserved)</span>
                <p className="raw-transcript-text">{rawTranscript}</p>
              </div>
            )}
          </div>
        )}

        {/* Controls Bar: Microphone, Language Selector & Shortcut Display */}
        <div className="controls-strip">
          <div className="control-chip">
            <label htmlFor="mic-select" className="control-label">
              Mic
            </label>
            <select
              id="mic-select"
              className="control-select"
              value={selectedDevice}
              disabled={!isDesktopApp || dictationState === "recording" || isBusy}
              onChange={(e) => onSelectDevice(e.target.value)}
              onFocus={onRefreshDevices}
            >
              <option value="">System Default</option>
              {devices.map((dev) => (
                <option key={dev.name} value={dev.name}>
                  {dev.name}
                  {dev.isDefault ? " (Default)" : ""}
                </option>
              ))}
            </select>
          </div>

          <div className="control-chip">
            <GlobeIcon size={15} />
            <label htmlFor="language-select" className="control-label">
              Language
            </label>
            <select
              id="language-select"
              className="control-select"
              value={language}
              disabled={dictationState === "recording" || isBusy}
              onChange={(e) => onChangeLanguage(e.target.value)}
            >
              {LANGUAGE_OPTIONS.map((opt) => (
                <option key={opt.code} value={opt.code} disabled={!opt.available}>
                  {opt.label}
                </option>
              ))}
            </select>
          </div>

          <div className="control-chip">
            <label htmlFor="processing-mode-select" className="control-label">
              Mode
            </label>
            <select
              id="processing-mode-select"
              className="control-select"
              value={processingMode}
              disabled={dictationState === "recording" || isBusy}
              onChange={(e) => onChangeProcessingMode?.(e.target.value)}
            >
              {PROCESSING_MODES.map((m) => (
                <option key={m.id} value={m.id}>
                  {m.label}
                </option>
              ))}
            </select>
          </div>

          {processingMode === "translate" && (
            <>
              <div className="control-chip">
                <label htmlFor="translation-target-select" className="control-label">
                  Target
                </label>
                <select
                  id="translation-target-select"
                  className="control-select"
                  value={translationTarget}
                  disabled={dictationState === "recording" || isBusy}
                  onChange={(e) => onChangeTranslationTarget?.(e.target.value)}
                >
                  {TRANSLATION_TARGETS.map((t) => (
                    <option key={t} value={t}>
                      {t}
                    </option>
                  ))}
                </select>
              </div>
              <div className="control-chip">
                <label htmlFor="translation-script-select" className="control-label">
                  Script
                </label>
                <select
                  id="translation-script-select"
                  className="control-select"
                  value={translationScript}
                  disabled={dictationState === "recording" || isBusy}
                  onChange={(e) => onChangeTranslationScript?.(e.target.value)}
                >
                  {TARGET_SCRIPT_OPTIONS.map((opt) => (
                    <option
                      key={opt.id}
                      value={opt.id}
                      disabled={opt.id === "roman" && !ROMAN_SUPPORTED_TARGETS.has(translationTarget)}
                    >
                      {opt.label}
                    </option>
                  ))}
                </select>
              </div>
            </>
          )}

          <div className="control-chip">
            <KeyboardIcon size={15} />
            <span className="control-label">Global Shortcut</span>
            <div className="kbd-group" aria-label="Control plus Space">
              <kbd className="kbd">Ctrl</kbd>
              <span className="kbd-plus">+</span>
              <kbd className="kbd">Space</kbd>
            </div>
          </div>
        </div>
      </section>

      {/* Recent Dictations Section */}
      <section className="recent-section" aria-label="Recent dictations">
        <div className="section-header">
          <div className="section-title-group">
            <h2 className="section-title">Recent Dictations</h2>
            <span className="sample-badge">Sample Data</span>
          </div>
          <span className="section-meta">{SAMPLE_DICTATIONS.length} examples</span>
        </div>

        <div className="dictation-list">
          {SAMPLE_DICTATIONS.map((item) => (
            <article key={item.id} className="dictation-card">
              <div className="dictation-card-top">
                <div className="dictation-card-meta">
                  <span className="app-pill">{item.app}</span>
                  <span className="meta-sep" aria-hidden="true">•</span>
                  <span>{item.language}</span>
                  <span className="meta-sep" aria-hidden="true">•</span>
                  <span>{item.duration}</span>
                </div>
                <div className="dictation-card-actions">
                  <span className="dictation-time">{item.timestamp}</span>
                  <button
                    type="button"
                    className="icon-action-btn"
                    onClick={() => handleCopySample(item.id, item.text)}
                    title="Copy sample text"
                    aria-label={`Copy sample dictation from ${item.app}`}
                  >
                    {copiedId === item.id ? <CheckIcon size={14} /> : <CopyIcon size={14} />}
                  </button>
                </div>
              </div>
              <p className="dictation-text">{item.text}</p>
            </article>
          ))}
        </div>
      </section>
    </div>
  );
}
