use std::path::{Path, PathBuf};
use std::process::Command;

#[cfg(windows)]
use std::os::windows::process::CommandExt;

#[cfg(windows)]
const CREATE_NO_WINDOW: u32 = 0x0800_0000;

use super::script_detection::{DetectedScript, analyze_script};
use super::text_cleanup::{
    CleanupContext, CleanupOutcome, CleanupStatus, RuleBasedCleanupProvider, TextCleanupProvider,
    check_cleanup_eligibility, collapse_whitespace,
};

pub const DEFAULT_LLM_BIN: &str = "llama-cli.exe";
pub const DEFAULT_LLM_MODEL: &str = "qwen2.5-1.5b-instruct-q4_k_m.gguf";

const NEGATION_MARKERS: &[&str] = &[
    "not",
    "never",
    "no",
    "none",
    "don't",
    "doesn't",
    "didn't",
    "can't",
    "cannot",
    "won't",
    "wouldn't",
    "shouldn't",
    "isn't",
    "aren't",
    "wasn't",
    "weren't",
];

#[derive(Debug, Clone)]
pub struct LocalAiConfig {
    pub bin_path: PathBuf,
    pub model_path: PathBuf,
}

impl LocalAiConfig {
    pub fn from_env() -> Self {
        let bin_path = std::env::var("DWANI_LLM_BIN")
            .map(PathBuf::from)
            .unwrap_or_else(|_| default_local_data_dir().join("bin").join(DEFAULT_LLM_BIN));

        let model_path = std::env::var("DWANI_LLM_MODEL")
            .map(PathBuf::from)
            .unwrap_or_else(|_| {
                default_local_data_dir()
                    .join("models")
                    .join(DEFAULT_LLM_MODEL)
            });

        Self {
            bin_path,
            model_path,
        }
    }
}

fn default_local_data_dir() -> PathBuf {
    #[cfg(windows)]
    if let Ok(local_app_data) = std::env::var("LOCALAPPDATA") {
        return PathBuf::from(local_app_data).join("com.dwani.desktop");
    }
    std::env::temp_dir().join("com.dwani.desktop")
}

/// Validates AI cleanup output to prevent hallucinations, dropped negation,
/// lost numbers, script drift, or prompt leakage.
pub fn validate_ai_output(input: &str, candidate: &str) -> Result<String, String> {
    let trimmed = candidate.trim();
    if trimmed.is_empty() {
        return Err("AI cleanup returned empty output.".to_string());
    }

    if trimmed.len() > input.len() * 2 + 40 {
        return Err(
            "AI cleanup output expanded excessively; rejected to prevent hallucination."
                .to_string(),
        );
    }

    if trimmed.len() * 3 < input.len() {
        return Err("AI cleanup output truncated input content; rejected.".to_string());
    }

    let lower = trimmed.to_ascii_lowercase();
    for leak in [
        "system:",
        "user:",
        "assistant:",
        "here is the cleaned",
        "corrected text:",
    ] {
        if lower.starts_with(leak) {
            return Err("AI cleanup output contained prompt leakage; rejected.".to_string());
        }
    }

    let script = analyze_script(trimmed);
    if script.primary_script != DetectedScript::Latin {
        return Err("AI cleanup changed script away from Latin; rejected.".to_string());
    }

    // Preserve negation: if input contained a negation marker, output must still contain one.
    let input_has_neg = contains_negation(input);
    let output_has_neg = contains_negation(trimmed);
    if input_has_neg && !output_has_neg {
        return Err("AI cleanup dropped negation from input; rejected.".to_string());
    }

    // Preserve numeric tokens from input.
    let input_digits: Vec<String> = extract_number_tokens(input);
    for num in input_digits {
        if !trimmed.contains(&num) {
            return Err(format!(
                "AI cleanup altered or dropped number '{num}'; rejected."
            ));
        }
    }

    Ok(trimmed.to_string())
}

fn contains_negation(text: &str) -> bool {
    text.split_whitespace().any(|w| {
        let clean = w
            .trim_matches(|c: char| !c.is_ascii_alphanumeric() && c != '\'')
            .to_ascii_lowercase();
        NEGATION_MARKERS.contains(&clean.as_str())
    })
}

fn extract_number_tokens(text: &str) -> Vec<String> {
    text.split_whitespace()
        .filter_map(|w| {
            let trimmed = w.trim_matches(|c: char| !c.is_ascii_digit());
            if trimmed.is_empty() {
                None
            } else {
                Some(trimmed.to_string())
            }
        })
        .collect()
}

pub struct LocalAiCleanupProvider {
    config: LocalAiConfig,
}

impl Default for LocalAiCleanupProvider {
    fn default() -> Self {
        Self::new(LocalAiConfig::from_env())
    }
}

impl LocalAiCleanupProvider {
    pub fn new(config: LocalAiConfig) -> Self {
        Self { config }
    }

    pub fn run_inference(
        bin_path: &Path,
        model_path: &Path,
        input: &str,
    ) -> Result<String, String> {
        if !bin_path.is_file() {
            return Err(format!(
                "Local LLM runtime not found at '{}' (or set DWANI_LLM_BIN).",
                bin_path.display()
            ));
        }
        if !model_path.is_file() {
            return Err(format!(
                "Local LLM model not found at '{}' (or set DWANI_LLM_MODEL).",
                model_path.display()
            ));
        }

        let prompt = format!(
            "Clean grammar, capitalization, and punctuation of the following English speech transcript. \
             Preserve all names, numbers, dates, technical terms, and negation. Do not add new information or translate.\n\n\
             Transcript: {input}\nCleaned:"
        );

        let mut cmd = Command::new(bin_path);
        cmd.arg("-m")
            .arg(model_path)
            .arg("-p")
            .arg(prompt)
            .arg("--temp")
            .arg("0.0")
            .arg("-n")
            .arg("128")
            .arg("--no-display-prompt");

        #[cfg(windows)]
        cmd.creation_flags(CREATE_NO_WINDOW);

        let output = cmd
            .output()
            .map_err(|err| format!("Failed to execute local LLM binary: {err}"))?;

        if !output.status.success() {
            let stderr = String::from_utf8_lossy(&output.stderr).trim().to_string();
            return Err(if stderr.is_empty() {
                format!("Local LLM exited with status {}", output.status)
            } else {
                format!("Local LLM failed: {stderr}")
            });
        }

        let raw_out = String::from_utf8_lossy(&output.stdout).to_string();
        validate_ai_output(input, &raw_out)
    }
}

impl TextCleanupProvider for LocalAiCleanupProvider {
    fn clean(&self, text: &str, ctx: &CleanupContext<'_>) -> CleanupOutcome {
        let normalized = collapse_whitespace(text);
        if let Some(reason) = check_cleanup_eligibility(&normalized, ctx) {
            return CleanupOutcome {
                status: CleanupStatus::Skipped,
                text: normalized,
                provider: "local_ai".to_string(),
                reason: Some(reason.to_string()),
            };
        }

        if !self.config.bin_path.is_file() || !self.config.model_path.is_file() {
            return CleanupOutcome {
                status: CleanupStatus::Unavailable,
                text: normalized,
                provider: "local_ai".to_string(),
                reason: Some(format!(
                    "Local AI cleanup model unavailable (bin: '{}', model: '{}').",
                    self.config.bin_path.display(),
                    self.config.model_path.display()
                )),
            };
        }

        match Self::run_inference(&self.config.bin_path, &self.config.model_path, &normalized) {
            Ok(cleaned) => CleanupOutcome {
                status: CleanupStatus::Applied,
                text: cleaned,
                provider: "local_ai".to_string(),
                reason: None,
            },
            Err(err) => CleanupOutcome {
                status: CleanupStatus::Fallback,
                text: normalized,
                provider: "local_ai".to_string(),
                reason: Some(err),
            },
        }
    }
}

/// Future cloud AI cleanup provider placeholder.
#[derive(Default)]
#[allow(dead_code)]
pub struct CloudAiCleanupProvider;

impl TextCleanupProvider for CloudAiCleanupProvider {
    fn clean(&self, text: &str, _ctx: &CleanupContext<'_>) -> CleanupOutcome {
        CleanupOutcome {
            status: CleanupStatus::Unavailable,
            text: collapse_whitespace(text),
            provider: "cloud_ai".to_string(),
            reason: Some(
                "Cloud AI cleanup is not configured in this local-first build.".to_string(),
            ),
        }
    }
}

/// Wraps an AI cleanup provider with deterministic rule-based fallback.
pub struct HybridCleanupProvider<A = LocalAiCleanupProvider> {
    ai: A,
    fallback: RuleBasedCleanupProvider,
}

impl Default for HybridCleanupProvider<LocalAiCleanupProvider> {
    fn default() -> Self {
        Self {
            ai: LocalAiCleanupProvider::default(),
            fallback: RuleBasedCleanupProvider::new(),
        }
    }
}

impl<A: TextCleanupProvider> HybridCleanupProvider<A> {
    #[allow(dead_code)]
    pub fn with_ai(ai: A) -> Self {
        Self {
            ai,
            fallback: RuleBasedCleanupProvider::new(),
        }
    }
}

impl<A: TextCleanupProvider> TextCleanupProvider for HybridCleanupProvider<A> {
    fn clean(&self, text: &str, ctx: &CleanupContext<'_>) -> CleanupOutcome {
        let ai_outcome = self.ai.clean(text, ctx);
        match ai_outcome.status {
            CleanupStatus::Applied | CleanupStatus::Skipped => ai_outcome,
            CleanupStatus::Unavailable => {
                let fb = self.fallback.clean(text, ctx);
                CleanupOutcome {
                    status: CleanupStatus::Unavailable,
                    text: fb.text,
                    provider: format!("{} (rule_based_fallback)", ai_outcome.provider),
                    reason: ai_outcome.reason,
                }
            }
            CleanupStatus::Fallback => {
                let fb = self.fallback.clean(text, ctx);
                CleanupOutcome {
                    status: CleanupStatus::Fallback,
                    text: fb.text,
                    provider: format!("{} (rule_based_fallback)", ai_outcome.provider),
                    reason: ai_outcome.reason,
                }
            }
        }
    }
}
