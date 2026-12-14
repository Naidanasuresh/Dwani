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

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct IndicLanguageSpec {
    pub code: &'static str,
    pub mode_code: &'static str,
    pub display_label: &'static str,
    pub model_filename: &'static str,
    pub model_env_var: &'static str,
    pub tokens_filename: &'static str,
    pub tokens_env_var: &'static str,
}

pub const INDIC_LANGUAGES: &[IndicLanguageSpec] = &[
    IndicLanguageSpec {
        code: "te",
        mode_code: "te-IN",
        display_label: "Telugu",
        model_filename: DEFAULT_INDIC_TE_MODEL,
        model_env_var: "DWANI_INDIC_TE_MODEL",
        tokens_filename: DEFAULT_INDIC_TOKENS,
        tokens_env_var: "DWANI_INDIC_TOKENS",
    },
    IndicLanguageSpec {
        code: "hi",
        mode_code: "hi-IN",
        display_label: "Hindi",
        model_filename: "indicconformer-hi.int8.onnx",
        model_env_var: "DWANI_INDIC_HI_MODEL",
        tokens_filename: "indicconformer-multilingual-tokens.txt",
        tokens_env_var: "DWANI_INDIC_HI_TOKENS",
    },
    IndicLanguageSpec {
        code: "kn",
        mode_code: "kn-IN",
        display_label: "Kannada",
        model_filename: "indicconformer-kn.int8.onnx",
        model_env_var: "DWANI_INDIC_KN_MODEL",
        tokens_filename: "indicconformer-multilingual-tokens.txt",
        tokens_env_var: "DWANI_INDIC_KN_TOKENS",
    },
    IndicLanguageSpec {
        code: "ta",
        mode_code: "ta-IN",
        display_label: "Tamil",
        model_filename: "indicconformer-ta.int8.onnx",
        model_env_var: "DWANI_INDIC_TA_MODEL",
        tokens_filename: "indicconformer-multilingual-tokens.txt",
        tokens_env_var: "DWANI_INDIC_TA_TOKENS",
    },
    IndicLanguageSpec {
        code: "ml",
        mode_code: "ml-IN",
        display_label: "Malayalam",
        model_filename: "indicconformer-ml.int8.onnx",
        model_env_var: "DWANI_INDIC_ML_MODEL",
        tokens_filename: "indicconformer-multilingual-tokens.txt",
        tokens_env_var: "DWANI_INDIC_ML_TOKENS",
    },
];

pub fn spec_for_asr_lang(asr_lang: &str) -> Option<&'static IndicLanguageSpec> {
    let normalized = asr_lang.trim().to_ascii_lowercase();
    let short = normalized.split('-').next().unwrap_or("");
    INDIC_LANGUAGES.iter().find(|s| s.code == short)
}

pub fn resolve_indic_threads() -> usize {
    if let Ok(val) = std::env::var("DWANI_INDIC_THREADS") {
        if let Ok(n) = val.trim().parse::<usize>() {
            if (1..=16).contains(&n) {
                return n;
            }
        }
    }
    std::thread::available_parallelism()
        .map(|p| p.get().clamp(2, 8))
        .unwrap_or(4)
}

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
        Self::resolve_model_path_for_lang(app, "te")
    }

    pub fn resolve_tokens_path(app: &AppHandle) -> PathBuf {
        Self::resolve_tokens_path_for_lang(app, "te")
    }

    pub fn resolve_model_path_for_lang(app: &AppHandle, asr_lang: &str) -> PathBuf {
        let Some(spec) = spec_for_asr_lang(asr_lang) else {
            return PathBuf::from(DEFAULT_INDIC_TE_MODEL);
        };
        if let Ok(env_path) = std::env::var(spec.model_env_var) {
            let p = PathBuf::from(env_path);
            if p.is_file() {
                return p;
            }
        }

        if let Ok(data_dir) = app.path().app_local_data_dir() {
            return data_dir.join("models").join(spec.model_filename);
        }

        PathBuf::from(spec.model_filename)
    }

    pub fn resolve_tokens_path_for_lang(app: &AppHandle, asr_lang: &str) -> PathBuf {
        let Some(spec) = spec_for_asr_lang(asr_lang) else {
            return PathBuf::from(DEFAULT_INDIC_TOKENS);
        };
        if let Ok(env_path) = std::env::var(spec.tokens_env_var) {
            let p = PathBuf::from(env_path);
            if p.is_file() {
                return p;
            }
        }

        if let Ok(data_dir) = app.path().app_local_data_dir() {
            return data_dir.join("models").join(spec.tokens_filename);
        }

        PathBuf::from(spec.tokens_filename)
    }

    pub fn resolve_paths_from_data_dir(
        data_dir: &Path,
        asr_lang: &str,
    ) -> Result<(PathBuf, PathBuf, &'static IndicLanguageSpec), SttError> {
        let spec = spec_for_asr_lang(asr_lang).ok_or_else(|| {
            SttError::new(
                SttErrorCode::UnsupportedLanguage,
                format!("IndicConformer does not support language '{}'.", asr_lang),
            )
        })?;
        let model = data_dir.join("models").join(spec.model_filename);
        let tokens = data_dir.join("models").join(spec.tokens_filename);
        Ok((model, tokens, spec))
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
            display_name: "IndicConformer Multilingual (sherpa-onnx)",
            supported_modes: vec!["te-IN", "hi-IN", "kn-IN", "ta-IN", "ml-IN"],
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
        let mut results = Self::run_cli_batch(engine_path, model_path, tokens_path, &[wav_path])?;
        results.pop().ok_or_else(|| {
            SttError::new(
                SttErrorCode::TranscriptionFailed,
                "IndicConformer returned no transcript.",
            )
        })
    }

    pub fn transcribe_with_fallback(
        engine_path: &Path,
        model_path: &Path,
        tokens_path: &Path,
        wav_path: &Path,
    ) -> Result<String, SttError> {
        if crate::asr::indic_worker::is_persistent_worker_enabled() {
            let threads = resolve_indic_threads() as i32;
            match crate::asr::indic_worker::transcribe_with_global_worker(
                model_path,
                tokens_path,
                threads,
                wav_path,
            ) {
                Ok(res) => {
                    crate::safe_log(&format!(
                        "[indic-worker] Decoded '{}' (reused={}, load_ms={}, decode_ms={})",
                        wav_path.display(),
                        res.reused_recognizer,
                        res.model_loaded_ms,
                        res.decode_ms
                    ));
                    return Ok(res.text);
                }
                Err(err) => {
                    crate::safe_log(&format!(
                        "[indic-worker] Persistent worker failed ({}); falling back to sherpa-onnx-offline CLI",
                        err
                    ));
                }
            }
        }
        Self::run_cli(engine_path, model_path, tokens_path, wav_path)
    }

    pub fn run_cli_batch(
        engine_path: &Path,
        model_path: &Path,
        tokens_path: &Path,
        wav_paths: &[&Path],
    ) -> Result<Vec<String>, SttError> {
        if wav_paths.is_empty() {
            return Ok(Vec::new());
        }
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

        let threads = resolve_indic_threads();
        let mut cmd = Command::new(engine_path);
        cmd.arg(format!("--nemo-ctc-model={}", model_path.display()))
            .arg(format!("--tokens={}", tokens_path.display()))
            .arg(format!("--num-threads={threads}"))
            .arg("--decoding-method=greedy_search");
        for wav in wav_paths {
            cmd.arg(wav);
        }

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

        let mut parsed = parse_sherpa_batch_output(&stdout);
        if parsed.len() != wav_paths.len() {
            let stderr_parsed = parse_sherpa_batch_output(&stderr);
            if !stderr_parsed.is_empty() {
                parsed = stderr_parsed;
            }
        }

        if parsed.len() != wav_paths.len() {
            return Err(SttError::new(
                SttErrorCode::TranscriptionFailed,
                format!(
                    "IndicConformer batch returned {} transcript(s) for {} audio segment(s).",
                    parsed.len(),
                    wav_paths.len()
                ),
            ));
        }

        Ok(parsed)
    }
}

fn parse_sherpa_batch_output(raw: &str) -> Vec<String> {
    let mut results = Vec::new();
    for line in raw.lines() {
        let trimmed = line.trim();
        if !trimmed.starts_with('{') || !trimmed.ends_with('}') {
            continue;
        }
        if let Ok(val) = serde_json::from_str::<Value>(trimmed) {
            if let Some(text) = val.get("text").and_then(Value::as_str) {
                results.push(text.trim().to_string());
            }
        }
    }
    results
}

#[allow(dead_code)]
fn parse_sherpa_output(raw: &str) -> Option<String> {
    parse_sherpa_batch_output(raw).into_iter().last()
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
        let spec = spec_for_asr_lang(request.language.asr_lang).ok_or_else(|| {
            SttError::new(
                SttErrorCode::UnsupportedLanguage,
                format!(
                    "IndicConformerProvider does not support '{}' ({}).",
                    request.language.selected_label, request.language.asr_lang
                ),
            )
        })?;

        let engine_path = Self::resolve_engine_path(app);
        let model_path = Self::resolve_model_path_for_lang(app, spec.code);
        let tokens_path = Self::resolve_tokens_path_for_lang(app, spec.code);

        if !model_path.is_file() || !tokens_path.is_file() {
            return Err(SttError::new(
                SttErrorCode::ModelNotFound,
                format!(
                    "Missing IndicConformer {} model/tokens: expected '{}' and '{}' (or set {} / {}).",
                    spec.display_label,
                    model_path.display(),
                    tokens_path.display(),
                    spec.model_env_var,
                    spec.tokens_env_var,
                ),
            ));
        }

        let started = Instant::now();

        let text = Self::transcribe_with_fallback(
            &engine_path,
            &model_path,
            &tokens_path,
            request.wav_path,
        )?;
        validate_indic_conformer_output(&text, spec.code)?;

        Ok(AsrOutput {
            text,
            raw_asr_text: None,
            transliterated_text: None,
            detected_language: spec.code.to_string(),
            provider: ProviderId::IndicConformer,
            processing_ms: started.elapsed().as_millis() as u64,
        })
    }
}

fn validate_indic_conformer_output(text: &str, expected_code: &str) -> Result<(), SttError> {
    let trimmed = text.trim();
    if trimmed.is_empty() {
        return Err(SttError::new(
            SttErrorCode::TranscriptionFailed,
            format!("IndicConformer ({expected_code}) returned an empty transcript."),
        ));
    }
    let target_range = match expected_code {
        "te" => Some('\u{0C00}'..='\u{0C7F}'),
        "hi" => Some('\u{0900}'..='\u{097F}'),
        "kn" => Some('\u{0C80}'..='\u{0CFF}'),
        "ta" => Some('\u{0B80}'..='\u{0BFF}'),
        "ml" => Some('\u{0D00}'..='\u{0D7F}'),
        _ => None,
    };
    if let Some(range) = target_range {
        let mut target_count = 0usize;
        let mut other_indic_count = 0usize;
        for ch in trimmed.chars() {
            if range.contains(&ch) {
                target_count += 1;
            } else if matches!(
                ch,
                '\u{0900}'..='\u{097F}'
                    | '\u{0B80}'..='\u{0BFF}'
                    | '\u{0C00}'..='\u{0C7F}'
                    | '\u{0C80}'..='\u{0CFF}'
                    | '\u{0D00}'..='\u{0D7F}'
            ) {
                other_indic_count += 1;
            }
        }
        if target_count == 0 && other_indic_count > 0 {
            return Err(SttError::new(
                SttErrorCode::TranscriptionFailed,
                format!(
                    "IndicConformer ({expected_code}) returned unexpected non-target Indic script."
                ),
            ));
        }
    }
    Ok(())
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
    fn parses_sherpa_batch_output_in_order_including_empty_segments() {
        let sample = "seg0.wav\nseg1.wav\nseg2.wav\n{\"lang\": \"\", \"text\": \" నేను \"}\n{\"lang\": \"\", \"text\": \"\"}\n{\"lang\": \"\", \"text\": \" ఆఫీసు \"}\n";
        let parsed = parse_sherpa_batch_output(sample);
        assert_eq!(parsed, vec!["నేను", "", "ఆఫీసు"]);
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

    #[test]
    fn maps_all_five_indic_languages_to_distinct_models_and_tokens() {
        let base = Path::new("C:/dwani_test_data");
        let expected = [
            ("te", "indicconformer-te.int8.onnx", "indicconformer-tokens.txt"),
            ("hi", "indicconformer-hi.int8.onnx", "indicconformer-multilingual-tokens.txt"),
            ("kn", "indicconformer-kn.int8.onnx", "indicconformer-multilingual-tokens.txt"),
            ("ta", "indicconformer-ta.int8.onnx", "indicconformer-multilingual-tokens.txt"),
            ("ml", "indicconformer-ml.int8.onnx", "indicconformer-multilingual-tokens.txt"),
        ];
        for (lang, model_name, tokens_name) in expected {
            let (m, t, spec) = IndicConformerProvider::resolve_paths_from_data_dir(base, lang)
                .expect("language must resolve");
            assert_eq!(spec.code, lang);
            assert_eq!(m.file_name().unwrap().to_str().unwrap(), model_name);
            assert_eq!(t.file_name().unwrap().to_str().unwrap(), tokens_name);
        }

        let err = IndicConformerProvider::resolve_paths_from_data_dir(base, "fr")
            .expect_err("unsupported language must fail");
        assert_eq!(err.code, SttErrorCode::UnsupportedLanguage);
    }

    #[test]
    fn validates_malayalam_output_script_and_rejects_empty_or_wrong_script() {
        assert!(super::validate_indic_conformer_output("നമസ്കാരം സുഖമാണോ", "ml").is_ok());
        assert!(super::validate_indic_conformer_output("   ", "ml").is_err());
        assert!(super::validate_indic_conformer_output("నేను రేపు వస్తాను", "ml").is_err());
    }
}
