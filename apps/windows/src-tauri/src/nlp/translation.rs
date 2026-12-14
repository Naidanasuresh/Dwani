use std::io::Write;
use std::process::{Command, Stdio};

#[cfg(windows)]
use std::os::windows::process::CommandExt;

#[cfg(windows)]
const CREATE_NO_WINDOW: u32 = 0x0800_0000;

use serde::Serialize;
use serde_json::{Value, json};

#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
#[serde(tag = "status", rename_all = "snake_case")]
pub enum TranslationOutcome {
    Translated {
        text: String,
        target_language: String,
        provider: String,
    },
    Unavailable {
        target_language: String,
        reason: String,
    },
}

pub trait TranslationProvider: Send + Sync {
    fn translate(&self, source_text: &str, target_language: &str) -> TranslationOutcome;
}

/// Local development translation provider.
///
/// No cloud translation API is called during local development. Until a local
/// translation model is configured, this returns `TranslationOutcome::Unavailable`
/// rather than fabricating translations or injecting error messages into user text.
#[derive(Default)]
pub struct LocalTranslationProvider;

impl LocalTranslationProvider {
    pub fn new() -> Self {
        Self
    }
}

impl TranslationProvider for LocalTranslationProvider {
    fn translate(&self, _source_text: &str, target_language: &str) -> TranslationOutcome {
        TranslationOutcome::Unavailable {
            target_language: target_language.to_string(),
            reason: format!(
                "Translation to {target_language} is unavailable: no translation provider is configured in this build."
            ),
        }
    }
}

/// Cloud task-gateway translation provider using Dwani's `/v1/text/task` endpoint.
/// Requires `DWANI_API_URL`, `DWANI_API_TOKEN`, and `DWANI_CLOUD_CONSENT=1`.
#[derive(Default)]
pub struct GatewayTranslationProvider;

impl GatewayTranslationProvider {
    pub fn new() -> Self {
        Self
    }

    pub fn is_configured_with_consent() -> bool {
        let url_ok = std::env::var("DWANI_API_URL")
            .ok()
            .is_some_and(|v| !v.trim().is_empty());
        let token_ok = std::env::var("DWANI_API_TOKEN")
            .ok()
            .is_some_and(|v| !v.trim().is_empty());
        let consent_ok = std::env::var("DWANI_CLOUD_CONSENT").as_deref() == Ok("1");
        url_ok && token_ok && consent_ok
    }

    pub fn timeout_secs() -> u64 {
        std::env::var("DWANI_TRANSLATION_TIMEOUT_SECS")
            .ok()
            .and_then(|v| v.trim().parse::<u64>().ok())
            .map(|s| s.clamp(3, 60))
            .unwrap_or(20)
    }

    pub fn parse_gateway_response(body: &str, target_language: &str) -> Result<String, String> {
        let val: Value = serde_json::from_str(body)
            .map_err(|err| format!("Invalid JSON response from translation gateway: {err}"))?;
        if let Some(detail) = val.get("detail").and_then(Value::as_str) {
            return Err(format!("Translation gateway error: {detail}"));
        }
        let text = val
            .get("text")
            .and_then(Value::as_str)
            .map(str::trim)
            .filter(|s| !s.is_empty())
            .ok_or_else(|| {
                format!("Translation to {target_language} returned empty text.")
            })?;
        Ok(text.to_string())
    }
}

impl TranslationProvider for GatewayTranslationProvider {
    fn translate(&self, source_text: &str, target_language: &str) -> TranslationOutcome {
        if !Self::is_configured_with_consent() {
            return LocalTranslationProvider::new().translate(source_text, target_language);
        }

        let base_url = std::env::var("DWANI_API_URL").unwrap_or_default();
        let token = std::env::var("DWANI_API_TOKEN").unwrap_or_default();
        let endpoint = format!("{}/v1/text/task", base_url.trim().trim_end_matches('/'));
        let payload = json!({
            "task": "translate",
            "text": source_text,
            "targetLanguage": target_language,
        });
        let timeout_arg = Self::timeout_secs().to_string();

        let curl_cfg = format!(
            "url = \"{endpoint}\"\n\
             header = \"Authorization: Bearer {}\"\n\
             header = \"Content-Type: application/json\"\n",
            token.trim()
        );

        let mut cmd = Command::new("curl.exe");
        cmd.args([
            "-sS",
            "--connect-timeout",
            "10",
            "--max-time",
            &timeout_arg,
            "-X",
            "POST",
            "--data-binary",
            &payload.to_string(),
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

        let mut child = match cmd.spawn() {
            Ok(c) => c,
            Err(err) => {
                return TranslationOutcome::Unavailable {
                    target_language: target_language.to_string(),
                    reason: format!("Failed to launch curl.exe for translation: {err}"),
                };
            }
        };

        if let Some(mut stdin) = child.stdin.take() {
            let _ = stdin.write_all(curl_cfg.as_bytes());
        }

        let output = match child.wait_with_output() {
            Ok(o) => o,
            Err(err) => {
                return TranslationOutcome::Unavailable {
                    target_language: target_language.to_string(),
                    reason: format!("Translation request failed: {err}"),
                };
            }
        };

        if !output.status.success() {
            let reason = if output.status.code() == Some(28) {
                format!("Translation request timed out after {}s.", Self::timeout_secs())
            } else {
                "Translation network request failed.".to_string()
            };
            return TranslationOutcome::Unavailable {
                target_language: target_language.to_string(),
                reason,
            };
        }

        let raw_stdout = String::from_utf8_lossy(&output.stdout);
        let (body, status_str) = raw_stdout
            .trim_end()
            .rsplit_once('\n')
            .unwrap_or((raw_stdout.trim(), "0"));
        let http_status: u16 = status_str.trim().parse().unwrap_or(0);
        if !(200..300).contains(&http_status) {
            return TranslationOutcome::Unavailable {
                target_language: target_language.to_string(),
                reason: format!("Translation gateway returned HTTP {http_status}."),
            };
        }

        match Self::parse_gateway_response(body, target_language) {
            Ok(text) => TranslationOutcome::Translated {
                text,
                target_language: target_language.to_string(),
                provider: "dwani_api".to_string(),
            },
            Err(reason) => TranslationOutcome::Unavailable {
                target_language: target_language.to_string(),
                reason,
            },
        }
    }
}
