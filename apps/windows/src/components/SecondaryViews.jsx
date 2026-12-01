import React from "react";
import { SAMPLE_DICTIONARY, SAMPLE_DICTATIONS } from "../data/sampleDictations";

export function DictionaryView() {
  return (
    <div className="secondary-view">
      <header className="view-header">
        <div>
          <h1 className="view-title">Dictionary</h1>
          <p className="view-subtitle">
            Custom terms, names, and product vocabulary for accurate dictation.
          </p>
        </div>
        <span className="sample-badge">UI Preview</span>
      </header>

      <div className="panel-card">
        <div className="section-header">
          <h2 className="section-title">Sample Vocabulary</h2>
          <span className="section-meta">{SAMPLE_DICTIONARY.length} entries</span>
        </div>
        <div className="dictionary-list">
          {SAMPLE_DICTIONARY.map((entry) => (
            <div key={entry.term} className="dictionary-row">
              <span className="dictionary-term">{entry.term}</span>
              <span className="dictionary-note">{entry.note}</span>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

export function HistoryView() {
  return (
    <div className="secondary-view">
      <header className="view-header">
        <div>
          <h1 className="view-title">History</h1>
          <p className="view-subtitle">
            Past dictations across your desktop apps.
          </p>
        </div>
        <span className="sample-badge">Sample Data</span>
      </header>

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
              <span className="dictation-time">{item.timestamp}</span>
            </div>
            <p className="dictation-text">{item.text}</p>
          </article>
        ))}
      </div>
    </div>
  );
}

export function SettingsView({ language, onChangeLanguage }) {
  return (
    <div className="secondary-view">
      <header className="view-header">
        <div>
          <h1 className="view-title">Settings</h1>
          <p className="view-subtitle">
            Desktop preferences and dictation shortcut layout.
          </p>
        </div>
        <span className="sample-badge">UI Preview</span>
      </header>

      <div className="panel-card settings-list">
        <div className="setting-row">
          <div>
            <div className="setting-title">Primary Dictation Language</div>
            <div className="setting-desc">
              English is active for the initial prototype. Additional languages will be added later.
            </div>
          </div>
          <select
            className="control-select"
            value={language}
            onChange={(e) => onChangeLanguage(e.target.value)}
            aria-label="Primary dictation language"
          >
            <option value="en-US">English (US)</option>
            <option value="en-GB">English (UK)</option>
          </select>
        </div>

        <div className="setting-row">
          <div>
            <div className="setting-title">Global Shortcut</div>
            <div className="setting-desc">
              Hold or press to summon the floating dictation bar (display only in this milestone).
            </div>
          </div>
          <div className="kbd-group">
            <kbd className="kbd">Ctrl</kbd>
            <span className="kbd-plus">+</span>
            <kbd className="kbd">Space</kbd>
          </div>
        </div>

        <div className="setting-row">
          <div>
            <div className="setting-title">Microphone &amp; Speech Engine</div>
            <div className="setting-desc">
              Local audio capture and AI transcription are not connected in this UI-only build.
            </div>
          </div>
          <span className="status-chip-muted">Not connected</span>
        </div>
      </div>
    </div>
  );
}
