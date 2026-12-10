import { useCallback, useEffect, useRef, useState } from "react";
import Sidebar from "./components/Sidebar";
import HomeView from "./components/HomeView";
import FloatingWidget from "./components/FloatingWidget";
import {
  loadLanguagePreferences,
  saveLanguagePreferences,
} from "./utils/languagePreferences";
import {
  DictionaryView,
  HistoryView,
  SettingsView,
} from "./components/SecondaryViews";
import {
  cancelRecording,
  cleanupRecordingWav,
  emitHudState,
  formatAudioError,
  getHotkeyStatus,
  getSttStatus,
  getTranslationSession,
  insertTextAtFocus,
  isTauriRuntime,
  listInputDevices,
  onAudioLevel,
  onHotkeyToggle,
  onHudAction,
  onRecordingError,
  playFeedbackSound,
  readRecordingWavBytes,
  reprocessTranscript,
  setHudVisible,
  setTranslationSession as updateTranslationSession,
  startRecording,
  stopRecording,
  transcribeRecording,
} from "./services/audioService";
import { runCloudTextTask, transcribeCloudAudio, translateCloudText } from "./services/cloudApi";
import { transcribeWithCodeMixedCloud } from "./utils/cloudAsr";
import { applyCloudTextTaskForResult } from "./utils/cloudTextTask";
import {
  loadCloudPreferences,
  saveCloudAiEnabled,
  saveProcessingMode,
  saveTranslationTarget,
} from "./utils/cloudPreferences";
import "./App.css";

function App() {
  const isDesktopApp = isTauriRuntime();
  const [activeNav, setActiveNav] = useState("home");
  const [dictationState, setDictationState] = useState("idle");
  const [languagePrefs, setLanguagePrefs] = useState(() => {
    try {
      return loadLanguagePreferences(window.localStorage);
    } catch {
      return loadLanguagePreferences(null);
    }
  });
  const language = languagePrefs.effectiveLanguage;
  const { autoDetectEnabled, manualLanguage, myLanguages } = languagePrefs;
  const [cloudAiEnabled, setCloudAiEnabled] = useState(() => {
    try {
      return loadCloudPreferences(window.localStorage).cloudAiEnabled;
    } catch {
      return false;
    }
  });
  const [processingMode, setProcessingMode] = useState(() => {
    try {
      return loadCloudPreferences(window.localStorage).processingMode;
    } catch {
      return "auto";
    }
  });
  const [translationTarget, setTranslationTarget] = useState(() => {
    try {
      return loadCloudPreferences(window.localStorage).translationTarget;
    } catch {
      return "Telugu";
    }
  });
  const [translationSession, setTranslationSession] = useState({
    active: false,
    targetLanguage: null,
  });
  const [translationNotice, setTranslationNotice] = useState(null);

  const [showWidget, setShowWidget] = useState(true);
  const [widgetPosition, setWidgetPosition] = useState(null);

  const [audioLevel, setAudioLevel] = useState(0);
  const [isBusy, setIsBusy] = useState(false);
  const [devices, setDevices] = useState([]);
  const [selectedDevice, setSelectedDevice] = useState("");
  const [recordingMeta, setRecordingMeta] = useState(null);
  const [transcriptText, setTranscriptText] = useState("");
  const [rawTranscript, setRawTranscript] = useState("");
  const [transcriptionMeta, setTranscriptionMeta] = useState(null);
  const [cleanupStatus, setCleanupStatus] = useState(null);
  const [cleanupProvider, setCleanupProvider] = useState(null);
  const [cleanupNotice, setCleanupNotice] = useState(null);
  const [copiedBanner, setCopiedBanner] = useState(false);
  const [sttStatus, setSttStatus] = useState(null);
  const [hotkeyStatus, setHotkeyStatus] = useState(null);
  const [recordingError, setRecordingError] = useState(null);
  const [lastFailedAudio, setLastFailedAudio] = useState(null);
  const [insertionNotice, setInsertionNotice] = useState(null);
  const [autoInsert, setAutoInsert] = useState(() => {
    try {
      const saved = window.localStorage.getItem("dwani.autoInsert");
      return saved === null ? true : saved === "true";
    } catch {
      return true;
    }
  });
  const [clipboardFallback, setClipboardFallback] = useState(() => {
    try {
      const saved = window.localStorage.getItem("dwani.clipboardFallback");
      return saved === null ? true : saved === "true";
    } catch {
      return true;
    }
  });
  const [floatingHudEnabled, setFloatingHudEnabled] = useState(() => {
    try {
      const saved = window.localStorage.getItem("dwani.floatingHudEnabled");
      return saved === null ? true : saved === "true";
    } catch {
      return true;
    }
  });
  const [hudPosition, setHudPosition] = useState(() => {
    try {
      return window.localStorage.getItem("dwani.hudPosition") || "bottom-center";
    } catch {
      return "bottom-center";
    }
  });
  const [soundEnabled, setSoundEnabled] = useState(() => {
    try {
      const saved = window.localStorage.getItem("dwani.soundEnabled");
      return saved === null ? true : saved === "true";
    } catch {
      return true;
    }
  });
  const [soundVolume, setSoundVolume] = useState(() => {
    try {
      const saved = parseFloat(window.localStorage.getItem("dwani.soundVolume"));
      return Number.isFinite(saved) ? Math.min(1, Math.max(0, saved)) : 0.8;
    } catch {
      return 0.8;
    }
  });

  const inFlightRef = useRef(false);
  const toggleRef = useRef(() => {});
  const stopRef = useRef(() => {});
  const cancelRef = useRef(() => {});
  const hudHideTimerRef = useRef(null);

  const syncHud = useCallback(
    (payload, { autoHideMs = 0 } = {}) => {
      if (!isDesktopApp) return;
      if (hudHideTimerRef.current) {
        clearTimeout(hudHideTimerRef.current);
        hudHideTimerRef.current = null;
      }
      emitHudState(payload).catch(() => {});
      if (!floatingHudEnabled) {
        setHudVisible(false, hudPosition, "idle").catch(() => {});
        return;
      }

      const isErrorPhase = payload.phase === "error";
      const isActivePhase =
        payload.phase === "recording" ||
        payload.phase === "processing" ||
        isErrorPhase;

      if (isActivePhase) {
        setHudVisible(
          true,
          hudPosition,
          isErrorPhase ? "error" : "active",
        ).catch(() => {});
        if (autoHideMs > 0) {
          hudHideTimerRef.current = setTimeout(() => {
            emitHudState({ phase: "idle" }).catch(() => {});
            setTimeout(() => {
              setHudVisible(true, hudPosition, "idle").catch(() => {});
            }, 200);
            hudHideTimerRef.current = null;
          }, autoHideMs);
        }
      } else {
        // Contract smoothly to the 60x12 idle pill, then shrink the Tauri window.
        hudHideTimerRef.current = setTimeout(() => {
          setHudVisible(true, hudPosition, "idle").catch(() => {});
          hudHideTimerRef.current = null;
        }, 200);
      }
    },
    [isDesktopApp, floatingHudEnabled, hudPosition],
  );

  const refreshDevices = useCallback(async () => {
    if (!isDesktopApp) return;
    try {
      const list = await listInputDevices();
      setDevices(Array.isArray(list) ? list : []);
    } catch {
      // Device enumeration failure will be surfaced when starting recording.
    }
  }, [isDesktopApp]);

  useEffect(() => {
    if (!isDesktopApp) return;
    refreshDevices();
    setHudVisible(floatingHudEnabled, hudPosition, "idle").catch(() => {});
    emitHudState({ phase: "idle" }).catch(() => {});
    getSttStatus()
      .then((status) => setSttStatus(status))
      .catch(() => {});
    getHotkeyStatus()
      .then((status) => setHotkeyStatus(status))
      .catch(() => {});
    getTranslationSession()
      .then((session) => {
        if (session) setTranslationSession(session);
      })
      .catch(() => {});
  }, [isDesktopApp, refreshDevices]);

  useEffect(() => {
    if (!isDesktopApp) return;
    let disposed = false;
    let unlistenLevel = null;
    let unlistenError = null;
    let unlistenHotkey = null;

    (async () => {
      try {
        const unsubLevel = await onAudioLevel((level) => {
          if (!disposed) {
            setAudioLevel(level);
          }
        });
        if (disposed) {
          unsubLevel();
        } else {
          unlistenLevel = unsubLevel;
        }

        const unsubError = await onRecordingError((err) => {
          if (!disposed) {
            setRecordingError(err);
            setAudioLevel(0);
            setRecordingMeta(null);
            setDictationState("idle");
            cancelRecording().catch(() => {});
          }
        });
        if (disposed) {
          unsubError();
        } else {
          unlistenError = unsubError;
        }

        const unsubHotkey = await onHotkeyToggle(() => {
          if (!disposed) {
            toggleRef.current();
          }
        });
        if (disposed) {
          unsubHotkey();
        } else {
          unlistenHotkey = unsubHotkey;
        }

        const unsubHudAction = await onHudAction((action) => {
          if (disposed) return;
          if (action === "stop") {
            stopRef.current();
          } else if (action === "cancel") {
            cancelRef.current();
          } else if (action === "dismiss") {
            emitHudState({ phase: "idle" }).catch(() => {});
            setTimeout(() => {
              setHudVisible(floatingHudEnabled, hudPosition, "idle").catch(() => {});
            }, 200);
          }
        });
        if (disposed) {
          unsubHudAction();
        } else {
          const prevCleanup = unlistenHotkey;
          unlistenHotkey = () => {
            prevCleanup?.();
            unsubHudAction();
          };
        }
      } catch {
        // Running outside Tauri webview.
      }
    })();

    return () => {
      disposed = true;
      if (unlistenLevel) unlistenLevel();
      if (unlistenError) unlistenError();
      if (unlistenHotkey) unlistenHotkey();
    };
  }, [isDesktopApp]);

  const handleStartRecording = useCallback(async () => {
    if (!isDesktopApp || inFlightRef.current) return;
    inFlightRef.current = true;
    setIsBusy(true);
    setRecordingError(null);
    setTranslationNotice(null);
    setCleanupStatus(null);
    setCleanupProvider(null);
    setCleanupNotice(null);
    setCopiedBanner(false);
    setInsertionNotice(null);
    setLastFailedAudio(null);
    setAudioLevel(0);

    try {
      const started = await startRecording(selectedDevice || null);
      setRecordingMeta(started);
      setDictationState("recording");
      playFeedbackSound("start", { enabled: soundEnabled, volume: soundVolume }).catch(() => {});
      syncHud({ phase: "recording", language });
    } catch (err) {
      const formatted = formatAudioError(err);
      setRecordingError(formatted);
      setRecordingMeta(null);
      setDictationState("idle");
      playFeedbackSound("error", { enabled: soundEnabled, volume: soundVolume }).catch(() => {});
      syncHud({ phase: "error", message: formatted.message }, { autoHideMs: 3500 });
    } finally {
      inFlightRef.current = false;
      setIsBusy(false);
    }
  }, [isDesktopApp, selectedDevice, soundEnabled, soundVolume, syncHud, language]);

  const handleStopRecording = useCallback(async () => {
    if (!isDesktopApp || inFlightRef.current) return;
    inFlightRef.current = true;
    setIsBusy(true);
    setDictationState("processing");

    let stoppedAudio = null;
    try {
      const uiStarted = performance.now();
      const audioResult = await stopRecording();
      stoppedAudio = audioResult;
      setRecordingMeta(null);
      setAudioLevel(0);
      playFeedbackSound("stop", { enabled: soundEnabled, volume: soundVolume }).catch(() => {});
      syncHud({ phase: "processing", message: "Processing your speech…" });

      const sttResult = await transcribeWithCodeMixedCloud({
        filePath: audioResult.filePath,
        language,
        processingMode,
        translationTarget: processingMode === "translate" ? translationTarget : null,
        preferredLanguages: myLanguages,
        readWavBytes: readRecordingWavBytes,
        cleanupWav: cleanupRecordingWav,
        transcribeCloud: transcribeCloudAudio,
        reprocess: reprocessTranscript,
        transcribeLocal: transcribeRecording,
      });
      let { finalText, cloudTaskNotice, cloudTaskApplied, vttClarification } =
        await applyCloudTextTaskForResult({
          sttResult,
          processingMode,
          translationTarget,
          language,
          idempotencyKey: audioResult.filePath,
          runTask: runCloudTextTask,
          translateTask: translateCloudText,
        });
      setLastFailedAudio(null);
      const uiEndToEndMs = Math.round(performance.now() - uiStarted);
      setRawTranscript(sttResult.rawText ?? finalText ?? "");
      setTranscriptText(finalText || "");
      setTranslationNotice(
        vttClarification && !cloudTaskApplied
          ? sttResult.translationError
          : processingMode === "translate" && !cloudTaskApplied && !cloudTaskNotice
            ? "Sign in and enable Cloud AI processing consent in Settings to translate."
            : null,
      );
      setCleanupStatus(sttResult.cleanupStatus || null);
      setCleanupProvider(sttResult.cleanupProvider || null);
      setCleanupNotice(cloudTaskNotice || sttResult.cleanupNotice || null);
      if (sttResult.translationSession) {
        setTranslationSession(sttResult.translationSession);
      }

      setTranscriptionMeta({
        selectedLanguage: sttResult.selectedLanguage,
        whisperLanguage: sttResult.whisperLanguage,
        detectedLanguage: sttResult.detectedLanguage,
        provider: sttResult.provider,
        processingMs: sttResult.processingMs,
        vadMs: sttResult.vadMs ?? 0,
        postprocessMs: sttResult.postprocessMs ?? 0,
        endToEndMs: sttResult.endToEndMs ?? uiEndToEndMs,
        uiEndToEndMs,
        durationMs: audioResult.durationMs,
      });
      setDictationState("completed");
      let ins = null;
      if (finalText && finalText.trim()) {
        try {
          ins = await insertTextAtFocus({
            text: finalText,
            sessionKey: audioResult.filePath,
            autoInsert,
            clipboardFallback,
          });
          setInsertionNotice(ins);
        } catch {
          // Keep transcript available for manual Copy Text.
        }
      }
      const hudMsg = ins?.inserted
        ? "Text inserted"
        : ins?.clipboardCopied
          ? "Copied to clipboard"
          : "Transcript ready";
      playFeedbackSound("complete", { enabled: soundEnabled, volume: soundVolume }).catch(() => {});
      syncHud({ phase: "completed", message: hudMsg }, { autoHideMs: 1800 });
    } catch (err) {
      const formatted = formatAudioError(err);
      if (stoppedAudio?.filePath) {
        setLastFailedAudio(stoppedAudio);
      }
      setRecordingError(formatted);
      setInsertionNotice(null);
      setRecordingMeta(null);
      setAudioLevel(0);
      setDictationState("idle");
      playFeedbackSound("error", { enabled: soundEnabled, volume: soundVolume }).catch(() => {});
      const uncertainMatch = formatted.message.match(/detected \('([^']+)' at (\d+%)/i);
      const hudErrMsg = uncertainMatch
        ? `Uncertain: ${uncertainMatch[1]} (${uncertainMatch[2]})`
        : formatted.message;
      syncHud({ phase: "error", message: hudErrMsg }, { autoHideMs: 4500 });
    } finally {
      inFlightRef.current = false;
      setIsBusy(false);
    }
  }, [
    isDesktopApp,
    language,
    myLanguages,
    processingMode,
    translationTarget,
    autoInsert,
    clipboardFallback,
    soundEnabled,
    soundVolume,
    syncHud,
  ]);

  const handleRetryTranscription = useCallback(async () => {
    if (!isDesktopApp || !lastFailedAudio?.filePath || inFlightRef.current) return;
    inFlightRef.current = true;
    setIsBusy(true);
    setRecordingError(null);
    setDictationState("processing");
    syncHud({ phase: "processing", message: "Retrying..." });

    try {
      const uiStarted = performance.now();
      const sttResult = await transcribeWithCodeMixedCloud({
        filePath: lastFailedAudio.filePath,
        language,
        processingMode,
        translationTarget: processingMode === "translate" ? translationTarget : null,
        preferredLanguages: myLanguages,
        readWavBytes: readRecordingWavBytes,
        cleanupWav: cleanupRecordingWav,
        transcribeCloud: transcribeCloudAudio,
        reprocess: reprocessTranscript,
        transcribeLocal: transcribeRecording,
      });
      const { finalText, cloudTaskNotice, cloudTaskApplied, vttClarification } =
        await applyCloudTextTaskForResult({
          sttResult,
          processingMode,
          translationTarget,
          language,
          idempotencyKey: lastFailedAudio.filePath,
          runTask: runCloudTextTask,
          translateTask: translateCloudText,
        });
      const uiEndToEndMs = Math.round(performance.now() - uiStarted);
      setRawTranscript(sttResult.rawText ?? finalText ?? "");
      setTranscriptText(finalText || "");
      setTranslationNotice(
        vttClarification && !cloudTaskApplied
          ? sttResult.translationError
          : processingMode === "translate" && !cloudTaskApplied && !cloudTaskNotice
            ? "Sign in and enable Cloud AI processing consent in Settings to translate."
            : null,
      );
      setCleanupNotice(cloudTaskNotice || sttResult.cleanupNotice || null);
      setTranscriptionMeta({
        selectedLanguage: sttResult.selectedLanguage,
        whisperLanguage: sttResult.whisperLanguage,
        detectedLanguage: sttResult.detectedLanguage,
        provider: sttResult.provider,
        processingMs: sttResult.processingMs,
        vadMs: sttResult.vadMs ?? 0,
        postprocessMs: sttResult.postprocessMs ?? 0,
        endToEndMs: sttResult.endToEndMs ?? uiEndToEndMs,
        uiEndToEndMs,
        durationMs: lastFailedAudio.durationMs,
      });
      setDictationState("completed");
      const failedPath = lastFailedAudio.filePath;
      setLastFailedAudio(null);
      let ins = null;
      if (finalText && finalText.trim()) {
        try {
          ins = await insertTextAtFocus({
            text: finalText,
            sessionKey: failedPath,
            autoInsert,
            clipboardFallback,
          });
          setInsertionNotice(ins);
        } catch {
          // Keep transcript available.
        }
      }
      playFeedbackSound("complete", { enabled: soundEnabled, volume: soundVolume }).catch(() => {});
      syncHud(
        {
          phase: "completed",
          message: ins?.inserted
            ? "Text inserted"
            : ins?.clipboardCopied
              ? "Copied to clipboard"
              : "Transcript ready",
        },
        { autoHideMs: 1800 },
      );
    } catch (err) {
      const formatted = formatAudioError(err);
      setRecordingError(formatted);
      setDictationState("idle");
      playFeedbackSound("error", { enabled: soundEnabled, volume: soundVolume }).catch(() => {});
      syncHud({ phase: "error", message: formatted.message }, { autoHideMs: 4500 });
    } finally {
      inFlightRef.current = false;
      setIsBusy(false);
    }
  }, [
    isDesktopApp,
    lastFailedAudio,
    language,
    myLanguages,
    processingMode,
    translationTarget,
    autoInsert,
    clipboardFallback,
    soundEnabled,
    soundVolume,
    syncHud,
  ]);

  const handleCancelRecording = useCallback(async () => {
    if (!isDesktopApp || inFlightRef.current) return;
    inFlightRef.current = true;
    setIsBusy(true);

    try {
      await cancelRecording();
      setRecordingMeta(null);
      setAudioLevel(0);
      setDictationState("idle");
      playFeedbackSound("cancel", { enabled: soundEnabled, volume: soundVolume }).catch(() => {});
      syncHud({ phase: "cancelled", message: "Cancelled" }, { autoHideMs: 900 });
    } catch (err) {
      const formatted = formatAudioError(err);
      setRecordingError(formatted);
      setAudioLevel(0);
      setDictationState("idle");
      playFeedbackSound("error", { enabled: soundEnabled, volume: soundVolume }).catch(() => {});
      syncHud({ phase: "error", message: formatted.message }, { autoHideMs: 3000 });
    } finally {
      inFlightRef.current = false;
      setIsBusy(false);
    }
  }, [isDesktopApp, soundEnabled, soundVolume, syncHud]);

  const handleToggleAutoInsert = useCallback((nextVal) => {
    setAutoInsert(nextVal);
    try {
      window.localStorage.setItem("dwani.autoInsert", String(nextVal));
    } catch {
      // Ignore storage error.
    }
  }, []);

  const handleToggleClipboardFallback = useCallback((nextVal) => {
    setClipboardFallback(nextVal);
    try {
      window.localStorage.setItem("dwani.clipboardFallback", String(nextVal));
    } catch {
      // Ignore storage error.
    }
  }, []);

  const handleToggleFloatingHud = useCallback(
    (nextVal) => {
      setFloatingHudEnabled(nextVal);
      try {
        window.localStorage.setItem("dwani.floatingHudEnabled", String(nextVal));
      } catch {
        // Ignore.
      }
      if (isDesktopApp) {
        setHudVisible(nextVal, hudPosition, "idle").catch(() => {});
      }
    },
    [isDesktopApp, hudPosition],
  );

  const handleChangeHudPosition = useCallback(
    (nextPos) => {
      setHudPosition(nextPos);
      try {
        window.localStorage.setItem("dwani.hudPosition", nextPos);
      } catch {
        // Ignore.
      }
      if (isDesktopApp && floatingHudEnabled) {
        setHudVisible(true, nextPos, "idle").catch(() => {});
      }
    },
    [isDesktopApp, floatingHudEnabled],
  );

  const handleToggleSoundEnabled = useCallback((nextVal) => {
    setSoundEnabled(nextVal);
    try {
      window.localStorage.setItem("dwani.soundEnabled", String(nextVal));
    } catch {
      // Ignore.
    }
  }, []);

  const handleChangeSoundVolume = useCallback((nextVol) => {
    const clamped = Math.min(1, Math.max(0, Number(nextVol) || 0));
    setSoundVolume(clamped);
    try {
      window.localStorage.setItem("dwani.soundVolume", String(clamped));
    } catch {
      // Ignore.
    }
  }, []);

  const handleSaveLanguagePreferences = useCallback(
    (nextPrefs) => {
      if (dictationState === "recording" || isBusy || inFlightRef.current) {
        return { ok: false, error: "Finish recording before changing language preferences." };
      }
      let storage = null;
      try {
        storage = window.localStorage;
      } catch {
        storage = null;
      }
      const res = saveLanguagePreferences(storage, nextPrefs);
      if (res.ok) {
        setLanguagePrefs(res.preferences);
        setRecordingError(null);
      }
      return res;
    },
    [dictationState, isBusy],
  );

  const handleChangeLanguage = useCallback(
    (nextLanguage) => {
      if (dictationState === "recording" || isBusy || inFlightRef.current) return;
      const isAuto = nextLanguage === "auto";
      handleSaveLanguagePreferences({
        autoDetectEnabled: isAuto,
        manualLanguage: isAuto ? manualLanguage : nextLanguage,
        myLanguages,
      });
    },
    [dictationState, isBusy, handleSaveLanguagePreferences, manualLanguage, myLanguages],
  );

  const handleCloudConsentChange = useCallback((accepted) => {
    const normalized = Boolean(accepted);
    setCloudAiEnabled(normalized);
    try {
      saveCloudAiEnabled(window.localStorage, normalized);
    } catch {
      // Ignore storage errors.
    }
  }, []);

  const handleChangeTranslationTarget = useCallback(
    async (nextTarget) => {
      const saved = saveTranslationTarget(
        typeof window !== "undefined" ? window.localStorage : null,
        nextTarget,
      );
      setTranslationTarget(saved);
      if (!isDesktopApp || !rawTranscript || processingMode !== "translate") return;
      try {
        const cloudRes = await translateCloudText({
          text: rawTranscript,
          sourceLanguage: transcriptionMeta?.detectedLanguage || language || "auto",
          targetLanguage: saved,
        });
        if (cloudRes?.text) {
          setTranscriptText(cloudRes.text);
          setTranslationNotice(null);
          setCleanupNotice(null);
        } else {
          setTranslationNotice(
            cloudAiEnabled
              ? "Cloud AI is enabled, but your cloud session or consent is inactive. Sign in and verify consent in Settings."
              : "Sign in and enable Cloud AI processing consent in Settings to translate.",
          );
        }
      } catch (err) {
        setTranslationNotice(
          "Cloud translation unavailable; kept the original transcript. " + (err.message || ""),
        );
      }
    },
    [isDesktopApp, rawTranscript, processingMode, transcriptionMeta, language, cloudAiEnabled],
  );

  const handleChangeProcessingMode = useCallback(
    async (nextMode) => {
      const savedMode = saveProcessingMode(
        typeof window !== "undefined" ? window.localStorage : null,
        nextMode,
      );
      setProcessingMode(savedMode);
      if (!isDesktopApp || !rawTranscript) return;
      if (savedMode === "translate") {
        try {
          const cloudRes = await translateCloudText({
            text: rawTranscript,
            sourceLanguage: transcriptionMeta?.detectedLanguage || language || "auto",
            targetLanguage: translationTarget,
          });
          if (cloudRes?.text) {
            setTranscriptText(cloudRes.text);
            setTranslationNotice(null);
            setCleanupNotice(null);
          } else {
            setTranslationNotice(
              cloudAiEnabled
                ? "Cloud AI is enabled, but your cloud session or consent is inactive. Sign in and verify consent in Settings."
                : "Sign in and enable Cloud AI processing consent in Settings to translate.",
            );
          }
        } catch (err) {
          setTranslationNotice("Cloud translation unavailable; kept the original transcript. " + (err.message || ""));
        }
        return;
      }
      try {
        const res = await reprocessTranscript({
          rawText: rawTranscript,
          language,
          processingMode: nextMode,
          translationTarget: null,
        });
        if (res) {
          setTranscriptText(res.processedText || "");
          setCleanupStatus(res.cleanupStatus || null);
          setCleanupProvider(res.cleanupProvider || null);
          setCleanupNotice(res.cleanupNotice || null);
          setTranslationSession(res.translationSession);
          setTranslationNotice(null);
        }
      } catch {
        // Ignore transient reprocess errors.
      }
    },
    [isDesktopApp, rawTranscript, language, translationTarget, transcriptionMeta],
  );

  const handleDisableTranslationSession = useCallback(async () => {
    if (!isDesktopApp) return;
    try {
      const updated = await updateTranslationSession({ active: false });
      if (updated) setTranslationSession(updated);
      setTranslationNotice(null);
    } catch {
      // Ignore.
    }
  }, [isDesktopApp]);

  const handleRetryTranslation = useCallback(async () => {
    if (!rawTranscript.trim() || inFlightRef.current) return;
    inFlightRef.current = true;
    setIsBusy(true);
    try {
      const target = translationSession?.active && translationSession?.targetLanguage
        ? translationSession.targetLanguage
        : translationTarget;
      const res = await translateCloudText({
        text: rawTranscript,
        sourceLanguage: transcriptionMeta?.detectedLanguage || language || "auto",
        targetLanguage: target,
      });
      if (res?.text) {
        setTranscriptText(res.text);
        setTranslationNotice(null);
        setCleanupNotice(null);
      } else {
        setTranslationNotice("Sign in and enable Cloud AI processing consent in Settings to translate.");
      }
    } catch (err) {
      setTranslationNotice("Cloud translation unavailable; kept the original transcript. " + (err.message || ""));
    } finally {
      inFlightRef.current = false;
      setIsBusy(false);
    }
  }, [rawTranscript, translationSession, translationTarget, transcriptionMeta, language]);

  const handleInsertTranscript = useCallback(async () => {
    if (!isDesktopApp || !transcriptText.trim() || inFlightRef.current) return;
    try {
      const ins = await insertTextAtFocus({
        text: transcriptText,
        sessionKey: `manual-${Date.now()}`,
        autoInsert: true,
        clipboardFallback,
      });
      setInsertionNotice(ins);
    } catch {
      // Keep transcript available for Copy Text.
    }
  }, [isDesktopApp, transcriptText, clipboardFallback]);

  const handleCopyTranscript = useCallback(async () => {
    if (!transcriptText.trim()) return;
    try {
      await navigator.clipboard.writeText(transcriptText);
      setCopiedBanner(true);
      setTimeout(() => setCopiedBanner(false), 1800);
    } catch {
      // Clipboard write unavailable.
    }
  }, [transcriptText]);

  const handleToggleRecording = useCallback(() => {
    if (!isDesktopApp || inFlightRef.current) return;
    if (dictationState === "recording") {
      handleStopRecording();
    } else if (dictationState === "idle" || dictationState === "completed") {
      handleStartRecording();
    }
  }, [isDesktopApp, dictationState, handleStartRecording, handleStopRecording]);

  useEffect(() => {
    toggleRef.current = handleToggleRecording;
    stopRef.current = handleStopRecording;
    cancelRef.current = handleCancelRecording;
  }, [handleToggleRecording, handleStopRecording, handleCancelRecording]);

  useEffect(() => {
    const handleKeyDown = (e) => {
      const tag = e.target?.tagName?.toLowerCase();
      const isEditing = tag === "textarea" || tag === "input" || tag === "select";

      if (e.key === "Escape" && dictationState === "recording") {
        e.preventDefault();
        cancelRef.current();
      } else if (
        isDesktopApp &&
        !hotkeyStatus?.registered &&
        e.ctrlKey &&
        !e.altKey &&
        e.code === "Space"
      ) {
        e.preventDefault();
        toggleRef.current();
      } else if (
        e.key === "Enter" &&
        !isEditing &&
        dictationState === "completed" &&
        transcriptText.trim()
      ) {
        e.preventDefault();
        handleCopyTranscript();
      }
    };

    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [isDesktopApp, hotkeyStatus, dictationState, transcriptText, handleCopyTranscript]);

  return (
    <div className="app-shell">
      <Sidebar
        activeNav={activeNav}
        onSelectNav={setActiveNav}
        dictationState={dictationState}
        showWidget={showWidget}
        isBusy={isBusy}
        onShowWidget={() => setShowWidget(true)}
        onStopRecording={handleStopRecording}
      />

      <main className="main-content">
        <div className="main-scroll">
          {activeNav === "home" && (
            <HomeView
              isDesktopApp={isDesktopApp}
              dictationState={dictationState}
              isBusy={isBusy}
              audioLevel={audioLevel}
              devices={devices}
              selectedDevice={selectedDevice}
              onSelectDevice={setSelectedDevice}
              onRefreshDevices={refreshDevices}
              recordingMeta={recordingMeta}
              transcriptText={transcriptText}
              rawTranscript={rawTranscript}
              onChangeTranscript={setTranscriptText}
              onClearTranscript={() => {
                setTranscriptText("");
                setRawTranscript("");
                setTranscriptionMeta(null);
                setCleanupStatus(null);
                setCleanupProvider(null);
                setCleanupNotice(null);
                setTranslationNotice(null);
                setDictationState("idle");
              }}
              onCopyTranscript={handleCopyTranscript}
              copiedBanner={copiedBanner}
              transcriptionMeta={transcriptionMeta}
              cleanupStatus={cleanupStatus}
              cleanupProvider={cleanupProvider}
              cleanupNotice={cleanupNotice}
              sttStatus={sttStatus}
              hotkeyStatus={hotkeyStatus}
              insertionNotice={insertionNotice}
              recordingError={recordingError}
              canRetryTranscription={Boolean(lastFailedAudio?.filePath)}
              onRetryTranscription={handleRetryTranscription}
              onDismissError={() => setRecordingError(null)}
              onToggleRecording={handleToggleRecording}
              onStopRecording={handleStopRecording}
              onCancelRecording={handleCancelRecording}
              language={language}
              onChangeLanguage={handleChangeLanguage}
              processingMode={processingMode}
              onChangeProcessingMode={handleChangeProcessingMode}
              translationTarget={translationTarget}
              onChangeTranslationTarget={handleChangeTranslationTarget}
              translationSession={translationSession}
              onDisableTranslationSession={handleDisableTranslationSession}
              translationNotice={translationNotice}
              onRetryTranslation={handleRetryTranslation}
              onInsertTranscript={handleInsertTranscript}
              showWidget={showWidget}
              onToggleWidget={() => setShowWidget((v) => !v)}
            />
          )}
          {activeNav === "dictionary" && <DictionaryView />}
          {activeNav === "history" && <HistoryView />}
          {activeNav === "settings" && (
            <SettingsView
              language={language}
              onChangeLanguage={handleChangeLanguage}
              autoDetectEnabled={autoDetectEnabled}
              manualLanguage={manualLanguage}
              myLanguages={myLanguages}
              onSaveLanguagePreferences={handleSaveLanguagePreferences}
              cloudAiEnabled={cloudAiEnabled}
              onCloudConsentChange={handleCloudConsentChange}
              autoInsert={autoInsert}
              onToggleAutoInsert={handleToggleAutoInsert}
              clipboardFallback={clipboardFallback}
              onToggleClipboardFallback={handleToggleClipboardFallback}
              floatingHudEnabled={floatingHudEnabled}
              onToggleFloatingHud={handleToggleFloatingHud}
              hudPosition={hudPosition}
              onChangeHudPosition={handleChangeHudPosition}
              soundEnabled={soundEnabled}
              onToggleSoundEnabled={handleToggleSoundEnabled}
              soundVolume={soundVolume}
              onChangeSoundVolume={handleChangeSoundVolume}
            />
          )}
        </div>
      </main>

      {showWidget && (
        <FloatingWidget
          isDesktopApp={isDesktopApp}
          dictationState={dictationState}
          audioLevel={audioLevel}
          isBusy={isBusy}
          language={language}
          hotkeyStatus={hotkeyStatus}
          position={widgetPosition}
          onPositionChange={setWidgetPosition}
          onToggleRecording={handleToggleRecording}
          onCancelRecording={handleCancelRecording}
          onClose={() => setShowWidget(false)}
        />
      )}
    </div>
  );
}

export default App;
