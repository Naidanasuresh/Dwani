import React, { useEffect, useState } from "react";
import { CloudAccountSettings } from "./CloudAccountSettings";
import {
  LANGUAGE_OPTIONS,
  SAMPLE_DICTIONARY,
  SAMPLE_DICTATIONS,
} from "../data/sampleDictations";
import {
  MY_LANGUAGES_OPTIONS,
  validateMyLanguagesSelection,
} from "../utils/languagePreferences";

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

export function SettingsView({
  language,
  onChangeLanguage,
  autoDetectEnabled = true,
  manualLanguage = "en-US",
  myLanguages = ["en-US", "te-IN", "hi-IN"],
  onSaveLanguagePreferences,
  autoInsert = true,
  onToggleAutoInsert,
  clipboardFallback = true,
  onToggleClipboardFallback,
  floatingHudEnabled = true,
  onToggleFloatingHud,
  hudPosition = "bottom-center",
  onChangeHudPosition,
  soundEnabled = true,
  onToggleSoundEnabled,
  soundVolume = 0.8,
  onChangeSoundVolume,
  cloudAiEnabled = false,
  onCloudConsentChange,
}) {
  const [draftAutoDetect, setDraftAutoDetect] = useState(autoDetectEnabled);
  const [draftManualLanguage, setDraftManualLanguage] = useState(manualLanguage);
  const [draftSelected, setDraftSelected] = useState(myLanguages);
  const [validationError, setValidationError] = useState(null);
  const [saveNotice, setSaveNotice] = useState(null);

  useEffect(() => {
    setDraftAutoDetect(autoDetectEnabled);
    setDraftManualLanguage(manualLanguage);
    setDraftSelected(myLanguages);
  }, [autoDetectEnabled, manualLanguage, myLanguages]);

  const toggleLanguage = (code) => {
    setSaveNotice(null);
    setDraftSelected((prev) => {
      const next = prev.includes(code)
        ? prev.filter((item) => item !== code)
        : [...prev, code];
      const check = validateMyLanguagesSelection(next);
      setValidationError(check.valid ? null : check.error);
      return next;
    });
  };

  const handleSave = () => {
    const check = validateMyLanguagesSelection(draftSelected);
    if (!check.valid) {
      setValidationError(check.error);
      setSaveNotice(null);
      return;
    }
    const result = onSaveLanguagePreferences?.({
      autoDetectEnabled: draftAutoDetect,
      manualLanguage: draftManualLanguage,
      myLanguages: check.languages,
    });
    if (result && !result.ok) {
      setValidationError(result.error || "Unable to save language preferences.");
      setSaveNotice(null);
      return;
    }
    setValidationError(null);
    setSaveNotice("Preferences saved");
  };

  const selectedOptions = MY_LANGUAGES_OPTIONS.filter((opt) =>
    draftSelected.includes(opt.code),
  );
  const availableOptions = MY_LANGUAGES_OPTIONS.filter(
    (opt) => !draftSelected.includes(opt.code),
  );

  return (
    <div className="secondary-view">
      <header className="view-header">
        <div>
          <h1 className="view-title">Settings</h1>
          <p className="view-subtitle">
            Language preferences, dictation shortcut, and desktop behavior.
          </p>
        </div>
      </header>

      <CloudAccountSettings
        cloudAiEnabled={cloudAiEnabled}
        onConsentChange={onCloudConsentChange}
      />

      <div className="panel-card my-languages-card">
        <div className="my-languages-header">
          <div>
            <div className="setting-title">My Languages</div>
            <div className="setting-desc">
              Select the languages you speak. This helps Dwani identify your speech more accurately.
            </div>
          </div>
          <label className="my-languages-toggle">
            <input
              type="checkbox"
              checked={draftAutoDetect}
              onChange={(e) => {
                setDraftAutoDetect(e.target.checked);
                setSaveNotice(null);
              }}
              aria-label="Auto Detect spoken language"
            />
            <span>Auto Detect</span>
          </label>
        </div>

        <div className="my-languages-group">
          <div className="my-languages-group-label">
            Selected Languages ({selectedOptions.length})
          </div>
          {selectedOptions.length > 0 ? (
            <div className="my-languages-chips">
              {selectedOptions.map((opt) => (
                <button
                  key={opt.code}
                  type="button"
                  className="lang-chip is-selected"
                  onClick={() => toggleLanguage(opt.code)}
                  aria-pressed="true"
                  title={`Remove ${opt.label}`}
                >
                  <span>{opt.label}</span>
                  <span className="lang-chip-mark" aria-hidden="true">×</span>
                </button>
              ))}
            </div>
          ) : (
            <div className="setting-desc">No languages selected.</div>
          )}
        </div>

        <div className="my-languages-group">
          <div className="my-languages-group-label">Available Languages</div>
          {availableOptions.length > 0 ? (
            <div className="my-languages-chips">
              {availableOptions.map((opt) => (
                <button
                  key={opt.code}
                  type="button"
                  className="lang-chip"
                  onClick={() => toggleLanguage(opt.code)}
                  aria-pressed="false"
                  title={`Add ${opt.label}`}
                >
                  <span>{opt.label}</span>
                  <span className="lang-chip-mark" aria-hidden="true">+</span>
                </button>
              ))}
            </div>
          ) : (
            <div className="setting-desc">All supported languages are selected.</div>
          )}
        </div>

        {!draftAutoDetect && (
          <div className="setting-row my-languages-manual-row">
            <div>
              <div className="setting-title">Manual Language</div>
              <div className="setting-desc">
                Used directly when Auto Detect is OFF.
              </div>
            </div>
            <select
              className="control-select"
              value={draftManualLanguage}
              onChange={(e) => {
                setDraftManualLanguage(e.target.value);
                setSaveNotice(null);
              }}
              aria-label="Manual dictation language"
            >
              {LANGUAGE_OPTIONS.filter((opt) => opt.code !== "auto").map((opt) => (
                <option key={opt.code} value={opt.code} disabled={!opt.available}>
                  {opt.label}
                </option>
              ))}
            </select>
          </div>
        )}

        {validationError && (
          <div className="my-languages-error" role="alert">
            {validationError}
          </div>
        )}

        <div className="my-languages-footer">
          <button
            type="button"
            className="action-btn"
            onClick={handleSave}
            disabled={Boolean(validationError)}
          >
            Save Preferences
          </button>
          {saveNotice && (
            <span className="my-languages-saved" role="status">
              {saveNotice}
            </span>
          )}
        </div>
      </div>

      <div className="panel-card settings-list">
        <div className="setting-row">
          <div>
            <div className="setting-title">Active Dictation Mode</div>
            <div className="setting-desc">
              Use Auto Detect for automatic routing among My Languages, or pick a manual language override.
            </div>
          </div>
          <select
            className="control-select"
            value={language}
            onChange={(e) => onChangeLanguage(e.target.value)}
            aria-label="Primary dictation language"
          >
            {LANGUAGE_OPTIONS.map((opt) => (
              <option key={opt.code} value={opt.code} disabled={!opt.available}>
                {opt.label}
              </option>
            ))}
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
            <div className="setting-title">Automatic Text Insertion</div>
            <div className="setting-desc">
              Automatically paste the final transcript into the focused Windows application after dictation.
            </div>
          </div>
          <input
            type="checkbox"
            checked={autoInsert}
            onChange={(e) => onToggleAutoInsert?.(e.target.checked)}
            aria-label="Automatic text insertion"
          />
        </div>

        <div className="setting-row">
          <div>
            <div className="setting-title">Clipboard Fallback</div>
            <div className="setting-desc">
              Copy the transcript to the clipboard if the target window changed or insertion failed.
            </div>
          </div>
          <input
            type="checkbox"
            checked={clipboardFallback}
            onChange={(e) => onToggleClipboardFallback?.(e.target.checked)}
            aria-label="Clipboard fallback"
          />
        </div>

        <div className="setting-row">
          <div>
            <div className="setting-title">Floating Recording Indicator</div>
            <div className="setting-desc">
              Show a compact always-on-top recording pill while dictating (disabling does not affect shortcuts or recording).
            </div>
          </div>
          <input
            type="checkbox"
            checked={floatingHudEnabled}
            onChange={(e) => onToggleFloatingHud?.(e.target.checked)}
            aria-label="Floating recording indicator"
          />
        </div>

        <div className="setting-row">
          <div>
            <div className="setting-title">Indicator Position</div>
            <div className="setting-desc">
              Screen position for the floating recording HUD.
            </div>
          </div>
          <select
            className="control-select"
            value={hudPosition}
            onChange={(e) => onChangeHudPosition?.(e.target.value)}
            aria-label="Floating indicator position"
          >
            <option value="bottom-center">Bottom Center</option>
            <option value="top-center">Top Center</option>
            <option value="bottom-right">Bottom Right</option>
          </select>
        </div>

        <div className="setting-row">
          <div>
            <div className="setting-title">Recording Sound Effects</div>
            <div className="setting-desc">
              Play soft activation and deactivation chimes when recording starts and stops.
            </div>
          </div>
          <input
            type="checkbox"
            checked={soundEnabled}
            onChange={(e) => onToggleSoundEnabled?.(e.target.checked)}
            aria-label="Recording sound effects"
          />
        </div>

        <div className="setting-row">
          <div>
            <div className="setting-title">Sound Volume</div>
            <div className="setting-desc">
              Volume for activation, deactivation, and completion chimes ({Math.round(soundVolume * 100)}%).
            </div>
          </div>
          <input
            type="range"
            min="0"
            max="1"
            step="0.05"
            value={soundVolume}
            onChange={(e) => onChangeSoundVolume?.(e.target.value)}
            aria-label="Sound effects volume"
          />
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
