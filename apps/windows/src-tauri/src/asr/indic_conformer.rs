use std::path::{Path, PathBuf};
use std::process::Command;
use std::time::Instant;

use serde_json::Value;
use tauri::{AppHandle, Manager};

#[cfg(windows)]
use std::os::windows::process::CommandExt;

#[cfg(windows)]
const CREATE_NO_WINDOW: u32 = 0x0800_0000;

pub const DEFAULT_SHERPA_BIN: &str = "sherpa-onnx-offline.exe";
pub const DEFAULT_INDIC_TE_MODEL: &str = "indicconformer-te.int8.onnx";
pub const DEFAULT_INDIC_TOKENS: &str = "indicconformer-tokens.txt";

use super::provider::{
    AsrOutput, AsrProvider, AsrRequest, ProviderId, ProviderStatus, SttError, SttErrorCode,
};

#[derive(Default)]
pub struct IndicConformerProvider;

impl IndicConformerProvider {
    pub fn resolve_engine_path(app: &AppHandle) -> PathBuf {
        if let Ok(env_path) = std::env::var("DWANI_SHERPA_BIN") {
            let p = PathBuf::from(env_path);
            if p.is_file() {
                return p;
            }
        }

        if let Ok(data_dir) = app.path().app_local_data_dir() {
            return data_dir.join("bin").join(DEFAULT_SHERPA_BIN);
        }

        PathBuf::from(DEFAULT_SHERPA_BIN)
    }

    pub fn resolve_model_path(app: &AppHandle) -> PathBuf {
        if let Ok(env_path) = std::env::var("DWANI_INDIC_TE_MODEL") {
            let p = PathBuf::from(env_path);
            if p.is_file() {
                return p;
            }
        }

        if let Ok(data_dir) = app.path().app_local_data_dir() {
            return data_dir.join("models").join(DEFAULT_INDIC_TE_MODEL);
        }

        PathBuf::from(DEFAULT_INDIC_TE_MODEL)
    }

    pub fn resolve_tokens_path(app: &AppHandle) -> PathBuf {
        if let Ok(env_path) = std::env::var("DWANI_INDIC_TOKENS") {
            let p = PathBuf::from(env_path);
            if p.is_file() {
                return p;
            }
        }

        if let Ok(data_dir) = app.path().app_local_data_dir() {
            return data_dir.join("models").join(DEFAULT_INDIC_TOKENS);
        }

        PathBuf::from(DEFAULT_INDIC_TOKENS)
    }

    pub fn build_status_from_paths(
        engine_path: &Path,
        model_path: &Path,
        tokens_path: &Path,
    ) -> ProviderStatus {
        let runtime_installed = engine_path.is_file();
        let model_file_ok = model_path.is_file();
        let tokens_file_ok = tokens_path.is_file();
        let model_installed = model_file_ok && tokens_file_ok;

        let mut missing_items = Vec::new();
        if !runtime_installed {
            missing_items.push(format!(
                "Missing sherpa-onnx-offline.exe at '{}' (or set DWANI_SHERPA_BIN)",
                engine_path.display()
            ));
        }
        if !model_file_ok {
            missing_items.push(format!(
                "Missing '{}' at '{}' (or set DWANI_INDIC_TE_MODEL)",
                DEFAULT_INDIC_TE_MODEL,
                model_path.display()
            ));
        }
        if !tokens_file_ok {
            missing_items.push(format!(
                "Missing '{}' at '{}' (or set DWANI_INDIC_TOKENS)",
                DEFAULT_INDIC_TOKENS,
                tokens_path.display()
            ));
        }

        ProviderStatus {
            provider: ProviderId::IndicConformer.as_str(),
            display_name: "IndicConformer Telugu (sherpa-onnx)",
            supported_modes: vec!["te-IN"],
            runtime_installed,
            engine_installed: runtime_installed,
            model_installed,
            ready: runtime_installed && model_installed,
            engine_path: engine_path.to_string_lossy().into_owned(),
            model_path: model_path.to_string_lossy().into_owned(),
            model_name: DEFAULT_INDIC_TE_MODEL.to_string(),
            missing_items,
        }
    }

    pub fn run_cli(
        engine_path: &Path,
        model_path: &Path,
        tokens_path: &Path,
        wav_path: &Path,
    ) -> Result<String, SttError> {
        if !engine_path.is_file() {
            return Err(SttError::new(
                SttErrorCode::EngineNotInstalled,
                format!(
                    "sherpa-onnx CLI not found at '{}'. Place sherpa-onnx-offline.exe there or set DWANI_SHERPA_BIN.",
                    engine_path.display()
                ),
            ));
        }

        if !model_path.is_file() {
            return Err(SttError::new(
                SttErrorCode::ModelNotFound,
                format!(
                    "Telugu IndicConformer model '{}' not found at '{}'. Place it there or set DWANI_INDIC_TE_MODEL.",
                    DEFAULT_INDIC_TE_MODEL,
                    model_path.display()
                ),
            ));
        }

        if !tokens_path.is_file() {
            return Err(SttError::new(
                SttErrorCode::ModelNotFound,
                format!(
                    "IndicConformer tokens file '{}' not found at '{}'. Place it there or set DWANI_INDIC_TOKENS.",
                    DEFAULT_INDIC_TOKENS,
                    tokens_path.display()
                ),
            ));
        }

        let mut cmd = Command::new(engine_path);
        cmd.arg(format!("--nemo-ctc-model={}", model_path.display()))
            .arg(format!("--tokens={}", tokens_path.display()))
            .arg("--num-threads=4")
            .arg("--decoding-method=greedy_search")
            .arg(wav_path);

        #[cfg(windows)]
        cmd.creation_flags(CREATE_NO_WINDOW);

        let output = cmd.output().map_err(|err| {
            SttError::new(
                SttErrorCode::TranscriptionFailed,
                format!("Failed to launch sherpa-onnx-offline.exe: {err}"),
            )
        })?;

        if !output.status.success() {
            let stderr = String::from_utf8_lossy(&output.stderr).trim().to_string();
            let detail = if stderr.is_empty() {
                format!("sherpa-onnx-offline exited with status {}", output.status)
            } else {
                stderr
            };
            return Err(SttError::new(
                SttErrorCode::TranscriptionFailed,
                format!("IndicConformer transcription failed: {detail}"),
            ));
        }

        let stdout = String::from_utf8_lossy(&output.stdout);
        let stderr = String::from_utf8_lossy(&output.stderr);

        parse_sherpa_output(&stdout)
            .or_else(|| parse_sherpa_output(&stderr))
            .ok_or_else(|| {
                SttError::new(
                    SttErrorCode::TranscriptionFailed,
                    "IndicConformer returned no parseable transcript.",
                )
            })
    }
}

fn parse_sherpa_output(raw: &str) -> Option<String> {
    // sherpa-onnx-offline prints JSON lines like {"lang": "", ..., "text": "..."} to stderr.
    for line in raw.lines().rev() {
        let trimmed = line.trim();
        if !trimmed.starts_with('{') || !trimmed.ends_with('}') {
            continue;
        }
        if let Ok(val) = serde_json::from_str::<Value>(trimmed) {
            if let Some(text) = val.get("text").and_then(Value::as_str) {
                return Some(text.trim().to_string());
            }
        }
    }
    None
}

impl AsrProvider for IndicConformerProvider {
    fn id(&self) -> ProviderId {
        ProviderId::IndicConformer
    }

    fn status(&self, app: &AppHandle) -> ProviderStatus {
        let engine_path = Self::resolve_engine_path(app);
        let model_path = Self::resolve_model_path(app);
        let tokens_path = Self::resolve_tokens_path(app);
        Self::build_status_from_paths(&engine_path, &model_path, &tokens_path)
    }

    fn transcribe(&self, app: &AppHandle, request: &AsrRequest<'_>) -> Result<AsrOutput, SttError> {
        if request.language.asr_lang != "te" {
            return Err(SttError::new(
                SttErrorCode::UnsupportedLanguage,
                format!(
                    "IndicConformerProvider currently supports Telugu ('te') only, not '{}'.",
                    request.language.selected_label
                ),
            ));
        }

        let engine_path = Self::resolve_engine_path(app);
        let model_path = Self::resolve_model_path(app);
        let tokens_path = Self::resolve_tokens_path(app);
        let started = Instant::now();

        let text = Self::run_cli(&engine_path, &model_path, &tokens_path, request.wav_path)?;

        Ok(AsrOutput {
            text,
            raw_asr_text: None,
            transliterated_text: None,
            detected_language: "te".to_string(),
            provider: ProviderId::IndicConformer,
            processing_ms: started.elapsed().as_millis() as u64,
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::fs::{self, File};

    #[test]
    fn parses_sherpa_json_output_line() {
        let sample = "Creating recognizer ...\n{\"lang\": \"\", \"text\": \" నమస్కారం \", \"tokens\": []}\nElapsed seconds: 1.2 s";
        let parsed = parse_sherpa_output(sample).expect("should parse JSON text");
        assert_eq!(parsed, "నమస్కారం");
    }

    #[test]
    fn errors_when_sherpa_binary_is_missing() {
        let err = IndicConformerProvider::run_cli(
            Path::new("C:/nonexistent/sherpa-onnx-offline.exe"),
            Path::new("C:/nonexistent/indicconformer-te.int8.onnx"),
            Path::new("C:/nonexistent/indicconformer-tokens.txt"),
            Path::new("C:/nonexistent/audio.wav"),
        )
        .expect_err("must fail when sherpa-onnx-offline.exe is missing");
        assert_eq!(err.code, SttErrorCode::EngineNotInstalled);
    }

    #[test]
    fn reports_indic_conformer_status_for_installed_and_missing_states() {
        let dir = std::env::temp_dir().join("dwani_indic_status_test");
        let _ = fs::create_dir_all(&dir);
        let bin = dir.join("sherpa-onnx-offline.exe");
        let model = dir.join("indicconformer-te.int8.onnx");
        let tokens = dir.join("indicconformer-tokens.txt");
        let missing = dir.join("missing");

        File::create(&bin).expect("create dummy bin");
        File::create(&model).expect("create dummy model");
        File::create(&tokens).expect("create dummy tokens");
        let _ = fs::remove_file(&missing);

        let ok = IndicConformerProvider::build_status_from_paths(&bin, &model, &tokens);
        assert!(ok.runtime_installed);
        assert!(ok.model_installed);
        assert!(ok.ready);
        assert!(ok.missing_items.is_empty());

        let no_model = IndicConformerProvider::build_status_from_paths(&bin, &missing, &tokens);
        assert!(no_model.runtime_installed);
        assert!(!no_model.model_installed);
        assert!(!no_model.ready);
        assert_eq!(no_model.missing_items.len(), 1);

        let no_bin = IndicConformerProvider::build_status_from_paths(&missing, &model, &tokens);
        assert!(!no_bin.runtime_installed);
        assert!(no_bin.model_installed);
        assert!(!no_bin.ready);
        assert_eq!(no_bin.missing_items.len(), 1);

        let _ = fs::remove_file(&bin);
        let _ = fs::remove_file(&model);
        let _ = fs::remove_file(&tokens);
        let _ = fs::remove_dir(&dir);
    }
}
