import { useCallback, useEffect, useRef, useState } from "react";
import Sidebar from "./components/Sidebar";
import HomeView from "./components/HomeView";
import FloatingWidget from "./components/FloatingWidget";
import {
  DictionaryView,
  HistoryView,
  SettingsView,
} from "./components/SecondaryViews";
import {
  cancelRecording,
  formatAudioError,
  getHotkeyStatus,
  getSttStatus,
  getTranslationSession,
  isTauriRuntime,
  listInputDevices,
  onAudioLevel,
  onHotkeyToggle,
  onRecordingError,
  reprocessTranscript,
  setTranslationSession as updateTranslationSession,
  startRecording,
  stopRecording,
  transcribeRecording,
} from "./services/audioService";
import "./App.css";

function App() {
  const isDesktopApp = isTauriRuntime();
  const [activeNav, setActiveNav] = useState("home");
  const [dictationState, setDictationState] = useState("idle");
  const [language, setLanguage] = useState("en-US");
  const [processingMode, setProcessingMode] = useState("auto");
  const [translationTarget, setTranslationTarget] = useState("Telugu");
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

  const inFlightRef = useRef(false);
  const toggleRef = useRef(() => {});
  const cancelRef = useRef(() => {});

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
    setAudioLevel(0);

    try {
      const started = await startRecording(selectedDevice || null);
      setRecordingMeta(started);
      setDictationState("recording");
    } catch (err) {
      setRecordingError(formatAudioError(err));
      setRecordingMeta(null);
      setDictationState("idle");
    } finally {
      inFlightRef.current = false;
      setIsBusy(false);
    }
  }, [isDesktopApp, selectedDevice]);

  const handleStopRecording = useCallback(async () => {
    if (!isDesktopApp || inFlightRef.current) return;
    inFlightRef.current = true;
    setIsBusy(true);
    setDictationState("processing");

    try {
      const audioResult = await stopRecording();
      setRecordingMeta(null);
      setAudioLevel(0);

      const sttResult = await transcribeRecording(
        audioResult.filePath,
        language,
        processingMode,
        processingMode === "translate" ? translationTarget : null,
      );
      setRawTranscript(sttResult.rawText ?? sttResult.text ?? "");
      setTranscriptText(sttResult.text || "");
      setCleanupStatus(sttResult.cleanupStatus || null);
      setCleanupProvider(sttResult.cleanupProvider || null);
      setCleanupNotice(sttResult.cleanupNotice || null);
      if (sttResult.translationSession) {
        setTranslationSession(sttResult.translationSession);
      }
      setTranslationNotice(
        sttResult.translationStatus === "unavailable"
          ? sttResult.translationError
          : null,
      );
      setTranscriptionMeta({
        selectedLanguage: sttResult.selectedLanguage,
        whisperLanguage: sttResult.whisperLanguage,
        detectedLanguage: sttResult.detectedLanguage,
        provider: sttResult.provider,
        processingMs: sttResult.processingMs,
        durationMs: audioResult.durationMs,
      });
      setDictationState("completed");
    } catch (err) {
      setRecordingError(formatAudioError(err));
      setRecordingMeta(null);
      setAudioLevel(0);
      setDictationState("idle");
    } finally {
      inFlightRef.current = false;
      setIsBusy(false);
    }
  }, [isDesktopApp, language, processingMode, translationTarget]);

  const handleCancelRecording = useCallback(async () => {
    if (!isDesktopApp || inFlightRef.current) return;
    inFlightRef.current = true;
    setIsBusy(true);

    try {
      await cancelRecording();
      setRecordingMeta(null);
      setAudioLevel(0);
      setDictationState("idle");
    } catch (err) {
      setRecordingError(formatAudioError(err));
      setAudioLevel(0);
      setDictationState("idle");
    } finally {
      inFlightRef.current = false;
      setIsBusy(false);
    }
  }, [isDesktopApp]);

  const handleChangeProcessingMode = useCallback(
    async (nextMode) => {
      setProcessingMode(nextMode);
      if (!isDesktopApp || !rawTranscript) return;
      try {
        const res = await reprocessTranscript({
          rawText: rawTranscript,
          language,
          processingMode: nextMode,
          translationTarget: nextMode === "translate" ? translationTarget : null,
        });
        if (res) {
          setTranscriptText(res.processedText || "");
          setCleanupStatus(res.cleanupStatus || null);
          setCleanupProvider(res.cleanupProvider || null);
          setCleanupNotice(res.cleanupNotice || null);
          setTranslationSession(res.translationSession);
          setTranslationNotice(
            res.translationStatus === "unavailable" ? res.translationError : null,
          );
        }
      } catch {
        // Ignore transient reprocess errors.
      }
    },
    [isDesktopApp, rawTranscript, language, translationTarget],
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
    cancelRef.current = handleCancelRecording;
  }, [handleToggleRecording, handleCancelRecording]);

  useEffect(() => {
    const handleKeyDown = (e) => {
      const tag = e.target?.tagName?.toLowerCase();
      const isEditing = tag === "textarea" || tag === "input" || tag === "select";

      if (e.key === "Escape" && dictationState === "recording") {
        e.preventDefault();
        cancelRef.current();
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
  }, [dictationState, transcriptText, handleCopyTranscript]);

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
              recordingError={recordingError}
              onDismissError={() => setRecordingError(null)}
              onToggleRecording={handleToggleRecording}
              onStopRecording={handleStopRecording}
              onCancelRecording={handleCancelRecording}
              language={language}
              onChangeLanguage={setLanguage}
              processingMode={processingMode}
              onChangeProcessingMode={handleChangeProcessingMode}
              translationTarget={translationTarget}
              onChangeTranslationTarget={setTranslationTarget}
              translationSession={translationSession}
              onDisableTranslationSession={handleDisableTranslationSession}
              translationNotice={translationNotice}
              showWidget={showWidget}
              onToggleWidget={() => setShowWidget((v) => !v)}
            />
          )}
          {activeNav === "dictionary" && <DictionaryView />}
          {activeNav === "history" && <HistoryView />}
          {activeNav === "settings" && (
            <SettingsView language={language} onChangeLanguage={setLanguage} />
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
