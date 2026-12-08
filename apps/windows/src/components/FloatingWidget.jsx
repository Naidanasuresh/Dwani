import React, { useEffect, useRef, useState } from "react";
import { DESKTOP_ONLY_MESSAGE } from "../services/audioService";
import { MicIcon, CheckIcon } from "./Icons";

const STATE_LABELS = {
  idle: "Ready",
  recording: "Listening",
  processing: "Saving",
  completed: "Saved",
};

const BAR_WEIGHTS = [0.45, 0.85, 1.0, 0.75, 0.5];
const EDGE_MARGIN = 12;
const DRAG_THRESHOLD_PX = 5;

function clampPosition(x, y, width, height) {
  const maxX = Math.max(EDGE_MARGIN, window.innerWidth - width - EDGE_MARGIN);
  const maxY = Math.max(EDGE_MARGIN, window.innerHeight - height - EDGE_MARGIN);
  return {
    x: Math.min(Math.max(EDGE_MARGIN, x), maxX),
    y: Math.min(Math.max(EDGE_MARGIN, y), maxY),
  };
}

export default function FloatingWidget({
  isDesktopApp = false,
  dictationState = "idle",
  audioLevel = 0,
  isBusy = false,
  language = "en-US",
  hotkeyStatus = null,
  position = null,
  onPositionChange,
  onToggleRecording,
  onCancelRecording,
  onClose,
}) {
  const widgetRef = useRef(null);
  const dragSessionRef = useRef(null);
  const suppressClickRef = useRef(false);
  const [isDragging, setIsDragging] = useState(false);

  const widgetLabel = !isDesktopApp
    ? "Desktop Only"
    : STATE_LABELS[dictationState] || "Ready";
  const shortLang = language.split("-")[0].toUpperCase();
  const clampedLevel = Math.min(1, Math.max(0, audioLevel * 3.5));

  useEffect(() => {
    if (!position || !onPositionChange) return;
    const handleResize = () => {
      const el = widgetRef.current;
      if (!el) return;
      const rect = el.getBoundingClientRect();
      const clamped = clampPosition(position.x, position.y, rect.width, rect.height);
      if (clamped.x !== position.x || clamped.y !== position.y) {
        onPositionChange(clamped);
      }
    };
    window.addEventListener("resize", handleResize);
    return () => window.removeEventListener("resize", handleResize);
  }, [position, onPositionChange]);

  useEffect(() => {
    const handlePointerMove = (e) => {
      const session = dragSessionRef.current;
      if (!session) return;

      const dx = e.clientX - session.startX;
      const dy = e.clientY - session.startY;
      if (!session.moved && Math.hypot(dx, dy) < DRAG_THRESHOLD_PX) {
        return;
      }

      if (!session.moved) {
        session.moved = true;
        suppressClickRef.current = true;
        setIsDragging(true);
      }

      const next = clampPosition(
        session.originX + dx,
        session.originY + dy,
        session.width,
        session.height,
      );
      onPositionChange?.(next);
    };

    const handlePointerUp = () => {
      if (!dragSessionRef.current) return;
      dragSessionRef.current = null;
      setIsDragging(false);
      // Clear click suppression on next tick after click event dispatch.
      setTimeout(() => {
        suppressClickRef.current = false;
      }, 0);
    };

    window.addEventListener("pointermove", handlePointerMove);
    window.addEventListener("pointerup", handlePointerUp);
    window.addEventListener("pointercancel", handlePointerUp);
    return () => {
      window.removeEventListener("pointermove", handlePointerMove);
      window.removeEventListener("pointerup", handlePointerUp);
      window.removeEventListener("pointercancel", handlePointerUp);
    };
  }, [onPositionChange]);

  const handlePointerDown = (e) => {
    if (e.button !== 0) return;
    if (e.target.closest(".fw-close")) return;
    const el = widgetRef.current;
    if (!el) return;

    const rect = el.getBoundingClientRect();
    dragSessionRef.current = {
      startX: e.clientX,
      startY: e.clientY,
      originX: rect.left,
      originY: rect.top,
      width: rect.width,
      height: rect.height,
      moved: false,
    };
  };

  const handleClickCapture = (e) => {
    if (suppressClickRef.current) {
      e.preventDefault();
      e.stopPropagation();
      suppressClickRef.current = false;
    }
  };

  const dockStyle = position
    ? {
        left: `${position.x}px`,
        top: `${position.y}px`,
        bottom: "auto",
        transform: "none",
      }
    : undefined;

  return (
    <div
      ref={widgetRef}
      style={dockStyle}
      className={`floating-widget-dock ${isDragging ? "is-dragging" : ""}`}
      onPointerDown={handlePointerDown}
      onClickCapture={handleClickCapture}
    >
      <div
        className={`floating-widget is-${dictationState} ${isDragging ? "is-dragging" : ""}`}
        role="region"
        aria-label="Floating dictation widget"
      >
        <span className="fw-grip" aria-hidden="true" title="Drag floating widget">
          ⋮⋮
        </span>

        <button
          type="button"
          className={`fw-mic-btn is-${dictationState}`}
          onClick={onToggleRecording}
          disabled={!isDesktopApp || isBusy}
          title={
            !isDesktopApp
              ? DESKTOP_ONLY_MESSAGE
              : dictationState === "recording"
                ? "Stop and save recording"
                : "Start recording"
          }
          aria-label={
            dictationState === "recording"
              ? "Stop and save recording"
              : "Start recording"
          }
        >
          {dictationState === "completed" ? (
            <CheckIcon size={14} />
          ) : (
            <MicIcon size={14} />
          )}
        </button>

        <div className="fw-waveform" aria-hidden="true">
          {BAR_WEIGHTS.map((weight, idx) => {
            const heightPx =
              dictationState === "recording"
                ? Math.round(4 + clampedLevel * weight * 12)
                : undefined;
            return (
              <span
                key={idx}
                className="fw-bar"
                style={heightPx ? { height: `${heightPx}px` } : undefined}
              />
            );
          })}
        </div>

        <div className="fw-status">
          <span className="fw-label">{widgetLabel}</span>
        </div>

        {dictationState === "recording" && onCancelRecording && (
          <button
            type="button"
            className="fw-cancel-btn"
            onClick={onCancelRecording}
            disabled={isBusy}
            title="Cancel recording and discard audio"
          >
            Cancel
          </button>
        )}

        <span className="fw-divider" aria-hidden="true" />

        <span className="fw-lang" title={`Selected language: ${language}`}>
          {shortLang}
        </span>

        <kbd className="fw-kbd">{hotkeyStatus?.shortcut || "Ctrl+Space"}</kbd>

        {onClose && (
          <button
            type="button"
            className="fw-close"
            onClick={onClose}
            aria-label="Hide floating widget"
            title="Hide floating widget (keeps recording active if running)"
          >
            ×
          </button>
        )}
      </div>
    </div>
  );
}
