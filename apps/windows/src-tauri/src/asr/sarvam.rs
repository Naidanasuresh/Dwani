use std::io::Write;
use std::path::Path;
use std::process::{Command, Stdio};
use std::time::Instant;

use serde_json::Value;
use tauri::AppHandle;

#[cfg(windows)]
use std::os::windows::process::CommandExt;

#[cfg(windows)]
const CREATE_NO_WINDOW: u32 = 0x0800_0000;

use crate::audio_vad::read_wav_duration_ms;

use super::provider::{
    AsrOutput, AsrProvider, AsrRequest, ProviderId, ProviderStatus, SttError, SttErrorCode,
};

pub const SARVAM_STT_ENDPOINT: &str = "https://api.sarvam.ai/speech-to-text";
pub const SARVAM_MODEL: &str = "saaras:v4";
pub const SARVAM_MODE: &str = "translit";
pub const SARVAM_MAX_DURATION_MS: u64 = 30_000;

pub fn is_sarvam_enabled() -> bool {
    std::env::var("DWANI_SARVAM_ENABLED").as_deref() == Ok("1")
}

pub fn is_sarvam_tenglish_enabled() -> bool {
    std::env::var("DWANI_SARVAM_TENGLISH_ENABLED").as_deref() == Ok("1")
}

pub fn sarvam_timeout_secs() -> u64 {
    std::env::var("DWANI_SARVAM_TIMEOUT_SECS")
        .ok()
        .and_then(|v| v.trim().parse::<u64>().ok())
        .map(|s| s.clamp(5, 60))
        .unwrap_or(25)
}

pub fn is_configured() -> bool {
    read_sarvam_api_key().is_some()
}

pub fn sarvam_language_code_for_mode(mode_code: &str) -> Option<&'static str> {
    match mode_code.trim().to_ascii_lowercase().as_str() {
        "tenglish" => Some("te-IN"),
        "hinglish" => Some("hi-IN"),
        "tamlish" | "tanglish" | "tamilish" => Some("ta-IN"),
        "kanglish" => Some("kn-IN"),
        "manglish" | "malayamish" => Some("ml-IN"),
        _ => None,
    }
}

pub fn sarvam_eval_language_code_for_mode(mode_code: &str) -> Option<&'static str> {
    if let Some(code) = sarvam_language_code_for_mode(mode_code) {
        return Some(code);
    }
    match mode_code.trim().to_ascii_lowercase().as_str() {
        "en" | "en-us" | "en-gb" | "en-in" => Some("en-IN"),
        "te" | "te-in" => Some("te-IN"),
        "hi" | "hi-in" => Some("hi-IN"),
        "kn" | "kn-in" => Some("kn-IN"),
        "ta" | "ta-in" => Some("ta-IN"),
        "ml" | "ml-in" => Some("ml-IN"),
        "auto" | "unknown" => Some("unknown"),
        _ => None,
    }
}

#[cfg(debug_assertions)]
fn read_sarvam_api_key() -> Option<String> {
    std::env::var("SARVAM_API_KEY")
        .ok()
        .map(|s| s.trim().to_string())
        .filter(|s| !s.is_empty())
}

#[cfg(not(debug_assertions))]
fn read_sarvam_api_key() -> Option<String> {
    // Production Windows builds route Sarvam Saaras v4 through the Dwani backend
    // and must never read or embed a client-side SARVAM_API_KEY.
    None
}

#[derive(Default)]
pub struct SarvamProvider;

#[allow(dead_code)]
pub type SarvamTenglishProvider = SarvamProvider;

impl SarvamProvider {
    pub fn validate_wav_for_sarvam(wav_path: &Path) -> Result<u64, SttError> {
        if !wav_path.is_file() {
            return Err(SttError::new(
                SttErrorCode::InvalidAudioFile,
                format!("Recorded WAV file not found at '{}'.", wav_path.display()),
            ));
        }

        let (duration_ms, _) = read_wav_duration_ms(wav_path).map_err(|err| {
            SttError::new(
                SttErrorCode::InvalidAudioFile,
                format!("Invalid WAV file for Sarvam STT: {err}"),
            )
        })?;

        if duration_ms > SARVAM_MAX_DURATION_MS {
            return Err(SttError::new(
                SttErrorCode::InvalidAudioFile,
                format!(
                    "Recording duration ({:.1}s) exceeds Sarvam REST API's 30-second limit. Please record under 30 seconds; your original recording was preserved.",
                    duration_ms as f64 / 1000.0
                ),
            ));
        }

        Ok(duration_ms)
    }

    pub fn build_curl_config(wav_path: &Path, language_code: &str, api_key: &str) -> String {
        let normalized_path = wav_path.to_string_lossy().replace('\\', "/").replace('"', "");
        format!(
            "url = \"{SARVAM_STT_ENDPOINT}\"\n\
             header = \"api-subscription-key: {api_key}\"\n\
             form = \"model={SARVAM_MODEL}\"\n\
             form = \"language_code={language_code}\"\n\
             form = \"mode={SARVAM_MODE}\"\n\
             form = \"file=@\\\"{normalized_path}\\\";type=audio/wav\"\n"
        )
    }

    pub fn parse_response_body(body: &str) -> Result<(String, Option<String>), SttError> {
        let val: Value = serde_json::from_str(body).map_err(|err| {
            SttError::new(
                SttErrorCode::TranscriptionFailed,
                format!("Invalid JSON response from Sarvam STT: {err}"),
            )
        })?;

        if let Some(err_msg) = val
            .get("error")
            .and_then(|v| v.get("message").or(Some(v)))
            .and_then(Value::as_str)
        {
            return Err(SttError::new(
                SttErrorCode::TranscriptionFailed,
                format!("Sarvam STT error: {err_msg}"),
            ));
        }

        let transcript = val
            .get("transcript")
            .and_then(Value::as_str)
            .map(str::trim)
            .ok_or_else(|| {
                SttError::new(
                    SttErrorCode::TranscriptionFailed,
                    "Sarvam STT response missing 'transcript' field.",
                )
            })?;

        if transcript.is_empty() {
            return Err(SttError::new(
                SttErrorCode::TranscriptionFailed,
                "Sarvam STT returned an empty transcript.",
            ));
        }

        let lang = val
            .get("language_code")
            .and_then(Value::as_str)
            .map(str::to_string);

        Ok((transcript.to_string(), lang))
    }

    pub fn call_sarvam_rest(
        wav_path: &Path,
        language_code: &str,
        api_key: &str,
    ) -> Result<(String, Option<String>), SttError> {
        Self::validate_wav_for_sarvam(wav_path)?;
        let curl_config = Self::build_curl_config(wav_path, language_code, api_key);

        let timeout_arg = sarvam_timeout_secs().to_string();
        let mut cmd = Command::new("curl.exe");
        cmd.args([
            "-sS",
            "--connect-timeout",
            "10",
            "--max-time",
            &timeout_arg,
            "-w",
            "\n%{http_code}",
            "-K",
            "-",
        ])
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::piped());

        #[cfg(windows)]
        cmd.creation_flags(CREATE_NO_WINDOW);

        let mut child = cmd.spawn().map_err(|err| {
            SttError::new(
                SttErrorCode::EngineNotInstalled,
                format!("Failed to launch curl.exe for Sarvam STT: {err}"),
            )
        })?;

        if let Some(mut stdin) = child.stdin.take() {
            stdin.write_all(curl_config.as_bytes()).map_err(|err| {
                SttError::new(
                    SttErrorCode::TranscriptionFailed,
                    format!("Failed to send Sarvam request payload: {err}"),
                )
            })?;
        }

        let output = child.wait_with_output().map_err(|err| {
            SttError::new(
                SttErrorCode::TranscriptionFailed,
                format!("Sarvam STT request failed: {err}"),
            )
        })?;

        if !output.status.success() {
            if output.status.code() == Some(28) {
                return Err(SttError::new(
                    SttErrorCode::TranscriptionFailed,
                    format!(
                        "Sarvam STT request timed out after {}s.",
                        sarvam_timeout_secs()
                    ),
                ));
            }
            let stderr = String::from_utf8_lossy(&output.stderr).trim().to_string();
            let detail = if stderr.is_empty() {
                format!("curl.exe exited with status {}", output.status)
            } else {
                stderr
            };
            return Err(SttError::new(
                SttErrorCode::TranscriptionFailed,
                format!("Sarvam STT network request failed: {detail}"),
            ));
        }

        let raw_stdout = String::from_utf8_lossy(&output.stdout);
        let (body, status_str) = raw_stdout
            .trim_end()
            .rsplit_once('\n')
            .unwrap_or((raw_stdout.trim(), "0"));
        let http_status: u16 = status_str.trim().parse().unwrap_or(0);

        if !(200..300).contains(&http_status) {
            return Err(SttError::new(
                SttErrorCode::TranscriptionFailed,
                format!("Sarvam STT returned HTTP {http_status}: {}", body.trim()),
            ));
        }

        Self::parse_response_body(body)
    }
}

impl AsrProvider for SarvamProvider {
    fn id(&self) -> ProviderId {
        ProviderId::Sarvam
    }

    fn status(&self, _app: &AppHandle) -> ProviderStatus {
        let key_present = read_sarvam_api_key().is_some();
        let missing_items = if key_present {
            vec![]
        } else if cfg!(debug_assertions) {
            vec![
                "Sign in with Cloud Consent to use Sarvam Saaras v4 via Dwani backend (or set SARVAM_API_KEY for local dev).".to_string(),
            ]
        } else {
            vec!["Sign in with Cloud Consent to use Sarvam Saaras v4 via the Dwani backend.".to_string()]
        };

        let supported_modes = vec!["tenglish", "hinglish", "tamlish", "kanglish", "manglish"];

        ProviderStatus {
            provider: self.id().as_str(),
            display_name: "Sarvam Saaras v4 (Cloud Transliteration)",
            supported_modes,
            runtime_installed: true,
            engine_installed: true,
            model_installed: key_present,
            ready: key_present,
            engine_path: SARVAM_STT_ENDPOINT.to_string(),
            model_path: SARVAM_MODEL.to_string(),
            model_name: format!("{SARVAM_MODEL} ({SARVAM_MODE})"),
            missing_items,
        }
    }

    fn transcribe(&self, _app: &AppHandle, request: &AsrRequest<'_>) -> Result<AsrOutput, SttError> {
        let eval_mode = std::env::var("DWANI_SARVAM_ONLY_EVAL").as_deref() == Ok("1");
        let language_code = if eval_mode {
            sarvam_eval_language_code_for_mode(request.language.mode_code)
        } else {
            sarvam_language_code_for_mode(request.language.mode_code)
        }
        .ok_or_else(|| {
                SttError::new(
                    SttErrorCode::UnsupportedLanguage,
                    format!(
                        "SarvamProvider does not support mode '{}'.",
                        request.language.selected_label
                    ),
                )
            })?;

        let api_key = read_sarvam_api_key().ok_or_else(|| {
            SttError::new(
                SttErrorCode::EngineNotInstalled,
                "SARVAM_API_KEY environment variable is not set.",
            )
        })?;

        let started = Instant::now();
        let (raw_transcript, detected_lang) =
            Self::call_sarvam_rest(request.wav_path, language_code, &api_key)?;
        let processing_ms = started.elapsed().as_millis() as u64;

        crate::safe_log(&format!(
            "[SARVAM] model={} lang={} mode={} latency_ms={} wav={}",
            SARVAM_MODEL,
            language_code,
            SARVAM_MODE,
            processing_ms,
            request.wav_path.display()
        ));

        Ok(AsrOutput {
            text: raw_transcript.clone(),
            raw_asr_text: Some(raw_transcript),
            transliterated_text: None,
            detected_language: detected_lang.unwrap_or_else(|| language_code.to_string()),
            provider: request.language.provider,
            processing_ms,
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use hound::{SampleFormat, WavSpec, WavWriter};

    fn write_test_wav(path: &Path, duration_secs: u32) {
        let spec = WavSpec {
            channels: 1,
            sample_rate: 16_000,
            bits_per_sample: 16,
            sample_format: SampleFormat::Int,
        };
        let mut writer = WavWriter::create(path, spec).unwrap();
        for _ in 0..(16_000 * duration_secs) {
            writer.write_sample(0_i16).unwrap();
        }
        writer.finalize().unwrap();
    }

    #[test]
    fn maps_all_five_code_mixed_modes_to_sarvam_language_codes() {
        assert_eq!(sarvam_language_code_for_mode("tenglish"), Some("te-IN"));
        assert_eq!(sarvam_language_code_for_mode("hinglish"), Some("hi-IN"));
        assert_eq!(sarvam_language_code_for_mode("tamlish"), Some("ta-IN"));
        assert_eq!(sarvam_language_code_for_mode("kanglish"), Some("kn-IN"));
        assert_eq!(sarvam_language_code_for_mode("manglish"), Some("ml-IN"));
        assert_eq!(sarvam_language_code_for_mode("en-US"), None);
        assert_eq!(sarvam_language_code_for_mode("te-IN"), None);
    }

    #[test]
    fn curl_config_uses_saaras_v4_translit_and_language_code() {
        let cfg = SarvamProvider::build_curl_config(
            Path::new("C:\\tmp\\sample.wav"),
            "ml-IN",
            "secret_test_key",
        );
        assert!(cfg.contains("model=saaras:v4"));
        assert!(cfg.contains("mode=translit"));
        assert!(cfg.contains("language_code=ml-IN"));
        assert!(cfg.contains("api-subscription-key: secret_test_key"));
    }

    #[test]
    fn parses_valid_sarvam_translit_json_across_languages() {
        let cases = [
            ("te-IN", "Hello mama, repu movieku podama?"),
            ("hi-IN", "Kal morning office meeting hai"),
            ("ta-IN", "Naalai office ku pogalam"),
            ("kn-IN", "Naale office ge hogona"),
            ("ml-IN", "Naale office il pokam"),
        ];
        for (lang, text) in cases {
            let body = format!(
                r#"{{"request_id":"req_1","transcript":"{text}","language_code":"{lang}"}}"#
            );
            let (parsed_text, parsed_lang) = SarvamProvider::parse_response_body(&body).unwrap();
            assert_eq!(parsed_text, text);
            assert_eq!(parsed_lang.as_deref(), Some(lang));
        }
    }

    #[test]
    fn rejects_empty_transcript_and_invalid_json_from_sarvam() {
        let empty_err = SarvamProvider::parse_response_body(r#"{"transcript":"   "}"#).unwrap_err();
        assert_eq!(empty_err.code, SttErrorCode::TranscriptionFailed);
        assert!(empty_err.message.contains("empty transcript"));

        let bad_json = SarvamProvider::parse_response_body("not-json").unwrap_err();
        assert_eq!(bad_json.code, SttErrorCode::TranscriptionFailed);
    }

    #[test]
    fn errors_cleanly_on_sarvam_error_json() {
        let body = r#"{"error":{"message":"Invalid subscription key"}}"#;
        let err = SarvamProvider::parse_response_body(body).unwrap_err();
        assert_eq!(err.code, SttErrorCode::TranscriptionFailed);
        assert!(err.message.contains("Invalid subscription key"));
        assert!(!err.message.contains("SARVAM_API_KEY="));
    }

    #[test]
    fn rejects_missing_wav_without_network_call() {
        let err = SarvamProvider::call_sarvam_rest(
            Path::new("nonexistent_sarvam_test.wav"),
            "te-IN",
            "dummy_key",
        )
        .unwrap_err();
        assert_eq!(err.code, SttErrorCode::InvalidAudioFile);
        assert!(!err.message.contains("dummy_key"));
    }

    #[test]
    fn rejects_recordings_over_30_seconds_and_preserves_file() {
        let tmp = std::env::temp_dir().join("dwani_sarvam_31s_test.wav");
        write_test_wav(&tmp, 31);
        let err = SarvamProvider::call_sarvam_rest(&tmp, "hi-IN", "dummy_key").unwrap_err();
        assert_eq!(err.code, SttErrorCode::InvalidAudioFile);
        assert!(err.message.contains("30-second limit"));
        assert!(!err.message.contains("dummy_key"));
        assert!(tmp.exists());
        let _ = std::fs::remove_file(&tmp);
    }

    #[test]
    fn sarvam_eval_mode_maps_all_canonical_and_codemixed_languages() {
        assert_eq!(sarvam_language_code_for_mode("en-US"), None);
        assert_eq!(sarvam_eval_language_code_for_mode("en-US"), Some("en-IN"));
        assert_eq!(sarvam_eval_language_code_for_mode("te-IN"), Some("te-IN"));
        assert_eq!(sarvam_eval_language_code_for_mode("hi-IN"), Some("hi-IN"));
        assert_eq!(sarvam_eval_language_code_for_mode("kn-IN"), Some("kn-IN"));
        assert_eq!(sarvam_eval_language_code_for_mode("ta-IN"), Some("ta-IN"));
        assert_eq!(sarvam_eval_language_code_for_mode("ml-IN"), Some("ml-IN"));
        assert_eq!(sarvam_eval_language_code_for_mode("tanglish"), Some("ta-IN"));
        assert_eq!(sarvam_eval_language_code_for_mode("malayamish"), Some("ml-IN"));
        assert_eq!(sarvam_eval_language_code_for_mode("auto"), Some("unknown"));
    }
}
