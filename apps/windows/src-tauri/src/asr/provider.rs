use std::path::Path;

use serde::Serialize;
use tauri::AppHandle;

use super::language_registry::LanguageConfig;

#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum SttErrorCode {
    EngineNotInstalled,
    ModelNotFound,
    InvalidAudioFile,
    TranscriptionFailed,
    UnsupportedLanguage,
    InternalError,
}

#[derive(Debug, Clone, Serialize)]
pub struct SttError {
    pub code: SttErrorCode,
    pub message: String,
}

impl SttError {
    pub fn new(code: SttErrorCode, message: impl Into<String>) -> Self {
        Self {
            code,
            message: message.into(),
        }
    }
}

impl std::fmt::Display for SttError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        write!(f, "{:?}: {}", self.code, self.message)
    }
}

impl std::error::Error for SttError {}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ProviderId {
    Whisper,
    IndicConformer,
    IndicConformerTenglish,
    Sarvam,
    SarvamTenglish,
    #[allow(dead_code)]
    Cloud,
}

impl ProviderId {
    pub fn as_str(self) -> &'static str {
        match self {
            ProviderId::Whisper => "whisper",
            ProviderId::IndicConformer => "indic_conformer",
            ProviderId::IndicConformerTenglish => "indic_conformer_tenglish",
            ProviderId::Sarvam => "sarvam",
            ProviderId::SarvamTenglish => "sarvam_tenglish",
            ProviderId::Cloud => "cloud",
        }
    }
}

pub struct AsrRequest<'a> {
    pub wav_path: &'a Path,
    pub language: &'a LanguageConfig,
}

#[derive(Debug, Clone)]
pub struct AsrOutput {
    pub text: String,
    pub raw_asr_text: Option<String>,
    pub transliterated_text: Option<String>,
    pub detected_language: String,
    pub provider: ProviderId,
    pub processing_ms: u64,
}

#[derive(Debug, Clone, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct ProviderStatus {
    pub provider: &'static str,
    pub display_name: &'static str,
    pub supported_modes: Vec<&'static str>,
    pub runtime_installed: bool,
    pub engine_installed: bool,
    pub model_installed: bool,
    pub ready: bool,
    pub engine_path: String,
    pub model_path: String,
    pub model_name: String,
    pub missing_items: Vec<String>,
}

/// Common speech recognition provider contract.
///
/// Local providers (`WhisperProvider`, `IndicConformerProvider`) and future
/// remote providers (`CloudSpeechProvider`) implement this trait so Tauri
/// commands remain decoupled from any specific ASR engine.
pub trait AsrProvider: Send + Sync {
    fn id(&self) -> ProviderId;
    fn status(&self, app: &AppHandle) -> ProviderStatus;
    fn transcribe(&self, app: &AppHandle, request: &AsrRequest<'_>) -> Result<AsrOutput, SttError>;
}
