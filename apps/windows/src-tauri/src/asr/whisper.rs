use std::path::{Path, PathBuf};
use std::process::Command;
use std::time::Instant;

use tauri::{AppHandle, Manager};

#[cfg(windows)]
use std::os::windows::process::CommandExt;

#[cfg(windows)]
const CREATE_NO_WINDOW: u32 = 0x0800_0000;

pub const DEFAULT_WHISPER_MODEL: &str = "ggml-small-q5_1.bin";
pub const DEFAULT_WHISPER_BIN: &str = "whisper-cli.exe";

use super::provider::{
    AsrOutput, AsrProvider, AsrRequest, ProviderId, ProviderStatus, SttError, SttErrorCode,
};

#[derive(Default)]
pub struct WhisperProvider;

impl WhisperProvider {
    pub fn resolve_engine_path(app: &AppHandle) -> PathBuf {
        if let Ok(env_path) = std::env::var("DWANI_WHISPER_BIN") {
            let p = PathBuf::from(env_path);
            if p.is_file() {
                return p;
            }
        }

        if let Ok(data_dir) = app.path().app_local_data_dir() {
            return data_dir.join("bin").join(DEFAULT_WHISPER_BIN);
        }

        PathBuf::from(DEFAULT_WHISPER_BIN)
    }

    pub fn resolve_model_path(app: &AppHandle) -> PathBuf {
        if let Ok(env_path) = std::env::var("DWANI_WHISPER_MODEL") {
            let p = PathBuf::from(env_path);
            if p.is_file() {
                return p;
            }
        }

        if let Ok(data_dir) = app.path().app_local_data_dir() {
            return data_dir.join("models").join(DEFAULT_WHISPER_MODEL);
        }

        PathBuf::from(DEFAULT_WHISPER_MODEL)
    }

    pub fn build_status_from_paths(engine_path: &Path, model_path: &Path) -> ProviderStatus {
        let runtime_installed = engine_path.is_file();
        let model_installed = model_path.is_file();
        let mut missing_items = Vec::new();
        if !runtime_installed {
            missing_items.push(format!(
                "Missing whisper-cli.exe at '{}' (or set DWANI_WHISPER_BIN)",
                engine_path.display()
            ));
        }
        if !model_installed {
            missing_items.push(format!(
                "Missing model '{}' at '{}' (or set DWANI_WHISPER_MODEL)",
                DEFAULT_WHISPER_MODEL,
                model_path.display()
            ));
        }

        ProviderStatus {
            provider: ProviderId::Whisper.as_str(),
            display_name: "Whisper Small (whisper.cpp)",
            supported_modes: vec!["en-US", "en-GB", "hi-IN", "tenglish", "hinglish"],
            runtime_installed,
            engine_installed: runtime_installed,
            model_installed,
            ready: runtime_installed && model_installed,
            engine_path: engine_path.to_string_lossy().into_owned(),
            model_path: model_path.to_string_lossy().into_owned(),
            model_name: DEFAULT_WHISPER_MODEL.to_string(),
            missing_items,
        }
    }

    pub fn run_cli(
        engine_path: &Path,
        model_path: &Path,
        wav_path: &Path,
        whisper_lang: &str,
        prompt: Option<&str>,
    ) -> Result<String, SttError> {
        if !engine_path.is_file() {
            return Err(SttError::new(
                SttErrorCode::EngineNotInstalled,
                format!(
                    "whisper.cpp CLI not found at '{}'. Place whisper-cli.exe there or set DWANI_WHISPER_BIN.",
                    engine_path.display()
                ),
            ));
        }
        if !model_path.is_file() {
            return Err(SttError::new(
                SttErrorCode::ModelNotFound,
                format!(
                    "Whisper model '{}' not found at '{}'. Download it or set DWANI_WHISPER_MODEL.",
                    DEFAULT_WHISPER_MODEL,
                    model_path.display()
                ),
            ));
        }

        let mut cmd = Command::new(engine_path);
        cmd.arg("-m")
            .arg(model_path)
            .arg("-f")
            .arg(wav_path)
            .arg("-l")
            .arg(whisper_lang)
            .arg("-nt")
            .arg("--no-prints");

        if let Some(prompt_text) = prompt {
            cmd.arg("--prompt").arg(prompt_text);
        }

        #[cfg(windows)]
        cmd.creation_flags(CREATE_NO_WINDOW);

        let output = cmd.output().map_err(|err| {
            SttError::new(
                SttErrorCode::TranscriptionFailed,
                format!("Failed to launch whisper-cli: {err}"),
            )
        })?;

        if !output.status.success() {
            let stderr = String::from_utf8_lossy(&output.stderr).trim().to_string();
            let detail = if stderr.is_empty() {
                format!("whisper-cli exited with status {}", output.status)
            } else {
                stderr
            };
            return Err(SttError::new(
                SttErrorCode::TranscriptionFailed,
                format!("Whisper transcription failed: {detail}"),
            ));
        }

        Ok(String::from_utf8_lossy(&output.stdout).trim().to_string())
    }
}

impl AsrProvider for WhisperProvider {
    fn id(&self) -> ProviderId {
        ProviderId::Whisper
    }

    fn status(&self, app: &AppHandle) -> ProviderStatus {
        let engine_path = Self::resolve_engine_path(app);
        let model_path = Self::resolve_model_path(app);
        Self::build_status_from_paths(&engine_path, &model_path)
    }

    fn transcribe(&self, app: &AppHandle, request: &AsrRequest<'_>) -> Result<AsrOutput, SttError> {
        let engine_path = Self::resolve_engine_path(app);
        let model_path = Self::resolve_model_path(app);
        let started = Instant::now();

        let text = Self::run_cli(
            &engine_path,
            &model_path,
            request.wav_path,
            request.language.asr_lang,
            request.language.prompt,
        )?;

        Ok(AsrOutput {
            text,
            raw_asr_text: None,
            transliterated_text: None,
            detected_language: "unknown".to_string(),
            provider: ProviderId::Whisper,
            processing_ms: started.elapsed().as_millis() as u64,
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::fs::{self, File};

    #[test]
    fn errors_when_whisper_binary_is_missing() {
        let err = WhisperProvider::run_cli(
            Path::new("C:/nonexistent/whisper-cli.exe"),
            Path::new("C:/nonexistent/model.bin"),
            Path::new("C:/nonexistent/audio.wav"),
            "en",
            None,
        )
        .expect_err("must fail when whisper-cli.exe is missing");
        assert_eq!(err.code, SttErrorCode::EngineNotInstalled);
    }

    #[test]
    fn reports_whisper_status_for_installed_and_missing_states() {
        let dir = std::env::temp_dir().join("dwani_whisper_status_test");
        let _ = fs::create_dir_all(&dir);
        let bin = dir.join("whisper-cli.exe");
        let model = dir.join("ggml-small-q5_1.bin");
        let missing = dir.join("missing.bin");

        File::create(&bin).expect("create dummy bin");
        File::create(&model).expect("create dummy model");
        let _ = fs::remove_file(&missing);

        let ok = WhisperProvider::build_status_from_paths(&bin, &model);
        assert!(ok.runtime_installed);
        assert!(ok.model_installed);
        assert!(ok.ready);
        assert!(ok.missing_items.is_empty());

        let no_model = WhisperProvider::build_status_from_paths(&bin, &missing);
        assert!(no_model.runtime_installed);
        assert!(!no_model.model_installed);
        assert!(!no_model.ready);
        assert_eq!(no_model.missing_items.len(), 1);

        let no_bin = WhisperProvider::build_status_from_paths(&missing, &model);
        assert!(!no_bin.runtime_installed);
        assert!(no_bin.model_installed);
        assert!(!no_bin.ready);
        assert_eq!(no_bin.missing_items.len(), 1);

        let _ = fs::remove_file(&bin);
        let _ = fs::remove_file(&model);
        let _ = fs::remove_dir(&dir);
    }
}
