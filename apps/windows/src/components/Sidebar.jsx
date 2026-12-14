import React from "react";
import { isSarvamOnlyEvalEnabled } from "../utils/cloudAsr.js";
import {
  DwaniLogo,
  HomeIcon,
  DictionaryIcon,
  HistoryIcon,
  SettingsIcon,
} from "./Icons";

const NAV_ITEMS = [
  { id: "home", label: "Home", Icon: HomeIcon },
  { id: "dictionary", label: "Dictionary", Icon: DictionaryIcon },
  { id: "history", label: "History", Icon: HistoryIcon },
  { id: "settings", label: "Settings", Icon: SettingsIcon },
];

export default function Sidebar({
  activeNav,
  onSelectNav,
  dictationState = "idle",
  showWidget = true,
  isBusy = false,
  onShowWidget,
  onStopRecording,
}) {
  return (
    <aside className="sidebar" aria-label="Primary navigation">
      <div className="sidebar-brand">
        <DwaniLogo size={26} />
        <div className="sidebar-brand-text">
          <span className="sidebar-brand-name">Dwani</span>
          <span className="sidebar-brand-tag">Desktop</span>
        </div>
      </div>

      <nav className="sidebar-nav">
        {NAV_ITEMS.map(({ id, label, Icon }) => {
          const isActive = activeNav === id;
          return (
            <button
              key={id}
              type="button"
              className={`sidebar-nav-item ${isActive ? "is-active" : ""}`}
              onClick={() => onSelectNav(id)}
              aria-current={isActive ? "page" : undefined}
            >
              <Icon size={16} />
              <span>{label}</span>
            </button>
          );
        })}
      </nav>

      {dictationState === "recording" && (
        <div className="sidebar-recording-alert" role="status">
          <div className="sidebar-recording-head">
            <span className="sidebar-recording-dot" aria-hidden="true" />
            <span>Recording active</span>
          </div>
          <div className="sidebar-recording-actions">
            {onStopRecording && (
              <button
                type="button"
                className="sidebar-mini-btn is-stop"
                onClick={onStopRecording}
                disabled={isBusy}
              >
                Stop &amp; Save
              </button>
            )}
            {!showWidget && onShowWidget && (
              <button
                type="button"
                className="sidebar-mini-btn"
                onClick={onShowWidget}
              >
                Show Widget
              </button>
            )}
          </div>
        </div>
      )}

      <div className="sidebar-footer">
        {!showWidget && onShowWidget && (
          <button
            type="button"
            className="sidebar-show-widget-btn"
            onClick={onShowWidget}
          >
            Show Floating Widget
          </button>
        )}
        <div className="prototype-badge">
          <span className="prototype-dot" aria-hidden="true" />
          <span>{isSarvamOnlyEvalEnabled() ? "Sarvam AI Only" : "Local Voice-to-Text"}</span>
        </div>
        <p className="sidebar-footer-note">
          {isSarvamOnlyEvalEnabled()
            ? "CPAL audio capture + Sarvam AI backend routing."
            : "CPAL audio capture + local whisper.cpp CPU transcription."}
        </p>
      </div>
    </aside>
  );
}
