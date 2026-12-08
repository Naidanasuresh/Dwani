import React, { useEffect, useState } from "react";
import {
  emitHudAction,
  onAudioLevel,
  onHudState,
} from "../services/audioService";
import { CheckIcon } from "./Icons";
import "./RecordingHud.css";

const BAR_WEIGHTS = [0.35, 0.62, 0.88, 1.0, 0.78, 0.96, 0.82, 0.56, 0.34];

export default function RecordingHud() {
  const [hudState, setHudState] = useState({ phase: "idle", message: "" });
  const [audioLevel, setAudioLevel] = useState(0);

  useEffect(() => {
    document.documentElement.style.background = "transparent";
    document.body.style.background = "transparent";
    document.body.style.overflow = "hidden";
  }, []);

  useEffect(() => {
    let disposed = false;
    let unsubState = null;
    let unsubLevel = null;

    (async () => {
      const s = await onHudState((payload) => {
        if (!disposed && payload) {
          setHudState(payload);
          if (payload.phase !== "recording") {
            setAudioLevel(0);
          }
        }
      });
      if (disposed) s();
      else unsubState = s;

      const l = await onAudioLevel((lvl) => {
        if (!disposed) {
          setAudioLevel(lvl);
        }
      });
      if (disposed) l();
      else unsubLevel = l;
    })();

    return () => {
      disposed = true;
      if (unsubState) unsubState();
      if (unsubLevel) unsubLevel();
    };
  }, []);

  const phase = hudState.phase || "idle";
  const isIdle = phase === "idle" || phase === "completed" || phase === "cancelled";
  const isRecording = phase === "recording";
  const isProcessing = phase === "processing";
  const isError = phase === "error";
  const clamped = Math.min(1, Math.max(0, audioLevel * 4.2));

  return (
    <div className="hud-root">
      <div
        className={`hud-pill ${isIdle ? "is-idle" : `is-active is-${phase}`}`}
        role="status"
        aria-live="polite"
        aria-label={isIdle ? "Dwani idle" : `Dwani ${phase}`}
      >
        {!isIdle && (
          <>
            <button
              type="button"
              className="hud-btn hud-btn-cancel"
              disabled={isProcessing}
              onClick={() => emitHudAction(isError ? "dismiss" : "cancel")}
              title={isError ? "Dismiss" : "Cancel recording"}
              aria-label={isError ? "Dismiss" : "Cancel recording"}
            >
              <svg
                width="12"
                height="12"
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                strokeWidth="2.4"
                strokeLinecap="round"
                aria-hidden="true"
              >
                <path d="M18 6L6 18M6 6l12 12" />
              </svg>
            </button>

            <div className="hud-center">
              {isRecording && (
                <div className="hud-waveform" aria-hidden="true">
                  {BAR_WEIGHTS.map((weight, idx) => {
                    const h = Math.round(4 + clamped * weight * 18);
                    return (
                      <span
                        key={idx}
                        className="hud-bar"
                        style={{ height: `${h}px` }}
                      />
                    );
                  })}
                </div>
              )}
              {isProcessing && <div className="hud-spinner" aria-hidden="true" />}
              {isError && (
                <span className="hud-error-label" title={hudState.message || "Recording failed"}>
                  {(() => {
                    const msg = hudState.message || "Error";
                    const m = msg.match(/detected \('([^']+)' at (\d+%)/i);
                    return m ? `Uncertain: ${m[1]} (${m[2]})` : msg;
                  })()}
                </span>
              )}
            </div>

            <button
              type="button"
              className="hud-btn hud-btn-stop"
              disabled={!isRecording || isProcessing}
              onClick={() => emitHudAction("stop")}
              title="Stop and process speech"
              aria-label="Stop and process speech"
            >
              <CheckIcon size={13} />
            </button>
          </>
        )}
      </div>
    </div>
  );
}
