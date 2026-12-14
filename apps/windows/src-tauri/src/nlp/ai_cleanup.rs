use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::time::{Duration, Instant};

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
pub const DEFAULT_LLM_TIMEOUT_MS: u64 = 15_000;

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
            .unwrap_or_else(|_| {
                default_local_data_dir()
                    .join("bin")
                    .join("llama-cpp")
                    .join(DEFAULT_LLM_BIN)
            });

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

fn contains_script_range(text: &str, start: u32, end: u32) -> bool {
    text.chars().any(|ch| {
        let cp = ch as u32;
        (start..=end).contains(&cp)
    })
}

fn contains_any_indic_script(text: &str) -> bool {
    contains_script_range(text, 0x0900, 0x0D7F)
}

fn expected_script_for_mode(selected_mode: Option<&str>, input: &str) -> DetectedScript {
    if let Some(mode) = selected_mode {
        match mode.trim().to_ascii_lowercase().as_str() {
            "te" | "te-in" => return DetectedScript::Telugu,
            "hi" | "hi-in" => return DetectedScript::Devanagari,
            "kn" | "kn-in" => return DetectedScript::Kannada,
            "ta" | "ta-in" => return DetectedScript::Tamil,
            "ml" | "ml-in" => return DetectedScript::Malayalam,
            "en" | "en-us" | "en-gb" | "tenglish" | "hinglish" | "tamlish" | "kanglish"
            | "manglish" => {
                if !contains_any_indic_script(input) {
                    return DetectedScript::Latin;
                }
            }
            _ => {}
        }
    }
    analyze_script(input).primary_script
}

fn validate_script_preservation(
    input: &str,
    candidate: &str,
    selected_mode: Option<&str>,
) -> Result<(), String> {
    let expected = expected_script_for_mode(selected_mode, input);
    let cand_analysis = analyze_script(candidate);

    let is_code_mixed_mode = selected_mode.is_some_and(|m| {
        matches!(
            m.trim().to_ascii_lowercase().as_str(),
            "tenglish" | "hinglish" | "tamlish" | "kanglish" | "manglish"
        )
    });

    if is_code_mixed_mode && !contains_any_indic_script(input) && contains_any_indic_script(candidate)
    {
        return Err(
            "AI cleanup converted Roman code-mixed text into Indic script; rejected.".to_string(),
        );
    }

    match expected {
        DetectedScript::Latin => {
            if cand_analysis.primary_script != DetectedScript::Latin {
                return Err("AI cleanup changed script away from Latin; rejected.".to_string());
            }
        }
        DetectedScript::Telugu => {
            if contains_script_range(input, 0x0C00, 0x0C7F)
                && !contains_script_range(candidate, 0x0C00, 0x0C7F)
            {
                return Err("AI cleanup lost Telugu script; rejected.".to_string());
            }
        }
        DetectedScript::Devanagari => {
            if contains_script_range(input, 0x0900, 0x097F)
                && !contains_script_range(candidate, 0x0900, 0x097F)
            {
                return Err("AI cleanup lost Devanagari script; rejected.".to_string());
            }
        }
        DetectedScript::Kannada => {
            if contains_script_range(input, 0x0C80, 0x0CFF)
                && !contains_script_range(candidate, 0x0C80, 0x0CFF)
            {
                return Err("AI cleanup lost Kannada script; rejected.".to_string());
            }
        }
        DetectedScript::Tamil => {
            if contains_script_range(input, 0x0B80, 0x0BFF)
                && !contains_script_range(candidate, 0x0B80, 0x0BFF)
            {
                return Err("AI cleanup lost Tamil script; rejected.".to_string());
            }
        }
        DetectedScript::Malayalam => {
            if contains_script_range(input, 0x0D00, 0x0D7F)
                && !contains_script_range(candidate, 0x0D00, 0x0D7F)
            {
                return Err("AI cleanup lost Malayalam script; rejected.".to_string());
            }
        }
        DetectedScript::Mixed => {
            // Ensure Indic script present in mixed input is not wiped out.
            if contains_any_indic_script(input) && !contains_any_indic_script(candidate) {
                return Err(
                    "AI cleanup dropped Indic script from mixed-script input; rejected."
                        .to_string(),
                );
            }
        }
        DetectedScript::Bengali | DetectedScript::Unknown => {}
    }

    Ok(())
}

/// Validates AI cleanup output for a given language mode to prevent hallucinations,
/// dropped negation, lost numbers, unintended script conversion, or prompt leakage.
pub fn validate_ai_output_for_mode(
    input: &str,
    candidate: &str,
    selected_mode: Option<&str>,
) -> Result<String, String> {
    let mut trimmed = candidate.trim();
    if trimmed.is_empty() {
        return Err("AI cleanup returned empty output.".to_string());
    }

    // Strip accidental wrapping quotes added by the model when input didn't have them.
    if trimmed.len() >= 2
        && ((trimmed.starts_with('"') && trimmed.ends_with('"'))
            || (trimmed.starts_with('\'') && trimmed.ends_with('\'')))
        && !input.trim().starts_with(trimmed.chars().next().unwrap_or(' '))
    {
        trimmed = trimmed[1..trimmed.len() - 1].trim();
        if trimmed.is_empty() {
            return Err("AI cleanup returned empty output.".to_string());
        }
    }

    if trimmed.chars().count() > input.chars().count() * 2 + 40 {
        return Err(
            "AI cleanup output expanded excessively; rejected to prevent hallucination."
                .to_string(),
        );
    }

    if trimmed.chars().count() * 3 < input.chars().count() {
        return Err("AI cleanup output truncated input content; rejected.".to_string());
    }

    let lower = trimmed.to_ascii_lowercase();
    for leak in [
        "system:",
        "user:",
        "assistant:",
        "here is the cleaned",
        "here is the corrected",
        "corrected text:",
        "corrected transcript:",
        "output:",
        "note:",
    ] {
        if lower.starts_with(leak) {
            return Err("AI cleanup output contained prompt leakage; rejected.".to_string());
        }
    }

    validate_script_preservation(input, trimmed, selected_mode)?;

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

/// Validates AI cleanup output to prevent hallucinations, dropped negation,
/// lost numbers, script drift, or prompt leakage.
pub fn validate_ai_output(input: &str, candidate: &str) -> Result<String, String> {
    validate_ai_output_for_mode(input, candidate, None)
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

fn resolve_llm_timeout_ms() -> u64 {
    std::env::var("DWANI_LLM_TIMEOUT_MS")
        .ok()
        .and_then(|v| v.trim().parse::<u64>().ok())
        .filter(|&ms| ms >= 1_000)
        .unwrap_or(DEFAULT_LLM_TIMEOUT_MS)
}

pub fn build_cleanup_prompt(input: &str, selected_mode: Option<&str>) -> String {
    let lang_instruction = match selected_mode
        .map(|s| s.trim().to_ascii_lowercase())
        .as_deref()
    {
        Some("te" | "te-in") => {
            "Clean punctuation and spacing of the following Telugu speech transcript. \
             Keep the output strictly in Telugu script. Do not transliterate to Roman script or translate."
        }
        Some("hi" | "hi-in") => {
            "Clean punctuation and spacing of the following Hindi speech transcript. \
             Keep the output strictly in Devanagari script. Do not transliterate to Roman script or translate."
        }
        Some("kn" | "kn-in") => {
            "Clean punctuation and spacing of the following Kannada speech transcript. \
             Keep the output strictly in Kannada script. Do not transliterate or translate."
        }
        Some("ta" | "ta-in") => {
            "Clean punctuation and spacing of the following Tamil speech transcript. \
             Keep the output strictly in Tamil script. Do not transliterate or translate."
        }
        Some("ml" | "ml-in") => {
            "Clean punctuation and spacing of the following Malayalam speech transcript. \
             Keep the output strictly in Malayalam script. Do not transliterate or translate."
        }
        Some("tenglish") => {
            "Polish this Telugu-English Tenglish speech transcript. Preserve natural Telugu-English code-switching,              the speaker's Roman-script Telugu spellings, English words, names, and intended meaning.              Keep the entire output in Roman script. Fix only clear spelling/spacing issues, punctuation,              and light grammar; never translate or transliterate."
        }
        Some("hinglish") => {
            "Polish this Hindi-English Hinglish speech transcript. Preserve natural Hindi-English code-switching,              Roman-script Hindi spellings, English words, names, and intended meaning.              Keep the entire output in Roman script. Fix only clear spelling/spacing issues, punctuation,              and light grammar; never translate or transliterate."
        }
        Some("tamlish") => {
            "Polish this Tamil-English code-mixed speech transcript. Preserve natural Tamil-English code-switching,              Roman-script Tamil spellings, English words, names, and intended meaning.              Keep the entire output in Roman script. Fix only clear spelling/spacing issues, punctuation,              and light grammar; never translate or transliterate."
        }
        Some("kanglish") => {
            "Polish this Kannada-English code-mixed speech transcript. Preserve natural Kannada-English code-switching,              Roman-script Kannada spellings, English words, names, and intended meaning.              Keep the entire output in Roman script. Fix only clear spelling/spacing issues, punctuation,              and light grammar; never translate or transliterate."
        }
        Some("manglish") => {
            "Polish this Malayalam-English code-mixed speech transcript. Preserve natural Malayalam-English code-switching,              Roman-script Malayalam spellings, English words, names, and intended meaning.              Keep the entire output in Roman script. Fix only clear spelling/spacing issues, punctuation,              and light grammar; never translate or transliterate."
        }
        _ => {
            "Clean grammar, capitalization, and punctuation of the following English speech transcript."
        }
    };

    format!(
        "{lang_instruction} Preserve all names, numbers, dates, technical terms, and negation. \
         Do not summarize, remove information, or add new information.\n\n\
         Transcript: {input}\nCleaned:"
    )
}

impl LocalAiCleanupProvider {
    pub fn new(config: LocalAiConfig) -> Self {
        Self { config }
    }

    pub(crate) fn build_cli_args(model_path: &Path, prompt: &str) -> Vec<String> {
        vec![
            "-m".to_string(),
            model_path.to_string_lossy().to_string(),
            "-p".to_string(),
            prompt.to_string(),
            "--temp".to_string(),
            "0.0".to_string(),
            "-n".to_string(),
            "128".to_string(),
            "--no-display-prompt".to_string(),
            "--single-turn".to_string(),
            "--simple-io".to_string(),
            "--log-disable".to_string(),
            "--no-show-timings".to_string(),
        ]
    }

    pub fn extract_clean_llm_output(raw_stdout: &str) -> Result<String, String> {
        let normalized = raw_stdout.replace("\r\n", "\n");
        let has_banner = normalized.contains("Loading model...")
            || normalized.contains("available commands:")
            || normalized.contains("build      :");

        let mut body = if let Some(idx) = normalized.rfind("\nCleaned:") {
            &normalized[idx + "\nCleaned:".len()..]
        } else if let Some(idx) = normalized.rfind("Cleaned:") {
            &normalized[idx + "Cleaned:".len()..]
        } else if has_banner {
            return Err(
                "Malformed LLM output: banner present without response boundary.".to_string(),
            );
        } else {
            normalized.as_str()
        };

        for marker in ["\n[ Prompt:", "\nExiting...", "[end of text]"] {
            if let Some(pos) = body.find(marker) {
                body = &body[..pos];
            }
        }

        let cleaned = body.trim();
        if cleaned.is_empty() {
            return Err("AI cleanup returned empty output.".to_string());
        }
        if cleaned.contains("Loading model...") || cleaned.contains("available commands:") {
            return Err("Malformed LLM output contained startup banner.".to_string());
        }

        Ok(cleaned.to_string())
    }

    pub fn run_inference(
        bin_path: &Path,
        model_path: &Path,
        input: &str,
    ) -> Result<String, String> {
        Self::run_inference_for_mode(bin_path, model_path, input, None)
    }

    pub fn run_inference_for_mode(
        bin_path: &Path,
        model_path: &Path,
        input: &str,
        selected_mode: Option<&str>,
    ) -> Result<String, String> {
        if input.trim().is_empty() {
            return Err("Empty transcript input.".to_string());
        }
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

        let prompt = build_cleanup_prompt(input, selected_mode);

        let mut cmd = Command::new(bin_path);
        cmd.args(Self::build_cli_args(model_path, &prompt))
            .stdin(Stdio::null())
            .stdout(Stdio::piped())
            .stderr(Stdio::piped());

        #[cfg(windows)]
        cmd.creation_flags(CREATE_NO_WINDOW);

        let mut child = cmd
            .spawn()
            .map_err(|err| format!("Failed to execute local LLM binary: {err}"))?;

        let timeout = Duration::from_millis(resolve_llm_timeout_ms());
        let started = Instant::now();
        loop {
            match child.try_wait() {
                Ok(Some(_)) => break,
                Ok(None) => {
                    if started.elapsed() >= timeout {
                        let _ = child.kill();
                        let _ = child.wait();
                        return Err(format!(
                            "Local LLM timed out after {} ms; falling back.",
                            timeout.as_millis()
                        ));
                    }
                    std::thread::sleep(Duration::from_millis(25));
                }
                Err(err) => {
                    let _ = child.kill();
                    return Err(format!("Failed while waiting for local LLM: {err}"));
                }
            }
        }

        let output = child
            .wait_with_output()
            .map_err(|err| format!("Failed to collect local LLM output: {err}"))?;

        if !output.status.success() {
            let stderr = String::from_utf8_lossy(&output.stderr).trim().to_string();
            return Err(if stderr.is_empty() {
                format!("Local LLM exited with status {}", output.status)
            } else {
                format!("Local LLM failed: {stderr}")
            });
        }

        let raw_out = String::from_utf8_lossy(&output.stdout).to_string();
        let extracted = Self::extract_clean_llm_output(&raw_out)?;
        validate_ai_output_for_mode(input, &extracted, selected_mode)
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

        match Self::run_inference_for_mode(
            &self.config.bin_path,
            &self.config.model_path,
            &normalized,
            Some(ctx.selected_mode),
        ) {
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
        if crate::asr::router::AsrRouter::is_sarvam_only_eval_enabled() {
            return CleanupOutcome {
                status: CleanupStatus::Skipped,
                text: text.to_string(),
                provider: "sarvam_only_no_llm".to_string(),
                reason: Some(
                    "AI text cleanup is unavailable in Sarvam-only mode (Qwen disabled); original transcript preserved.".to_string(),
                ),
            };
        }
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

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn validates_native_indic_scripts_without_rejecting_non_latin() {
        let cases = [
            (
                "te-IN",
                "నేను ఈరోజు సాయంత్రం 5 గంటలకు ఆఫీస్ కి వెళ్తాను",
                "నేను ఈరోజు సాయంత్రం 5 గంటలకు ఆఫీస్ కి వెళ్తాను.",
            ),
            (
                "hi-IN",
                "मैं आज शाम 5 बजे ऑफिस जाऊंगा",
                "मैं आज शाम 5 बजे ऑफिस जाऊंगा।",
            ),
            (
                "kn-IN",
                "ನಾನು ಇಂದು ಸಂಜೆ 5 ಗಂಟೆಗೆ ಕಚೇರಿಗೆ ಹೋಗುತ್ತೇನೆ",
                "ನಾನು ಇಂದು ಸಂಜೆ 5 ಗಂಟೆಗೆ ಕಚೇರಿಗೆ ಹೋಗುತ್ತೇನೆ.",
            ),
            (
                "ta-IN",
                "நான் இன்று மாலை 5 மணிக்கு அலுவலகம் செல்கிறேன்",
                "நான் இன்று மாலை 5 மணிக்கு அலுவலகம் செல்கிறேன்.",
            ),
            (
                "ml-IN",
                "ഞാൻ ഇന്ന് വൈകുന്നേരം 5 മണിക്ക് ഓഫീസിലേക്ക് പോകും",
                "ഞാൻ ഇന്ന് വൈകുന്നേരം 5 മണിക്ക് ഓഫീസിലേക്ക് പോകും.",
            ),
        ];

        for (mode, input, output) in cases {
            let res = validate_ai_output_for_mode(input, output, Some(mode));
            assert!(res.is_ok(), "mode {mode} failed: {res:?}");
        }
    }

    #[test]
    fn rejects_unintended_script_conversion_in_telugu_and_code_mixed_modes() {
        // Telugu mode must not convert Telugu script to Roman.
        let te_in = "నేను ఈరోజు ఆఫీస్ కి వెళ్తాను";
        assert!(validate_ai_output_for_mode(te_in, "nenu eeroju office ki velthanu", Some("te-IN")).is_err());

        // Code-mixed Roman modes must stay Roman and never convert to Indic script.
        assert!(
            validate_ai_output_for_mode(
                "repu nenu office ki veltunnanu",
                "రేపు నేను ఆఫీస్ కి వెళ్తున్నాను",
                Some("tenglish"),
            )
            .is_err()
        );
        assert!(
            validate_ai_output_for_mode(
                "main aaj office ja raha hoon",
                "मैं आज ऑफिस जा रहा हूँ",
                Some("hinglish"),
            )
            .is_err()
        );
        assert!(
            validate_ai_output_for_mode(
                "naan inniku office poren",
                "நான் இன்னைக்கு ஆபீஸ் போறேன்",
                Some("tamlish"),
            )
            .is_err()
        );

        // Valid Roman-script code-mixed cleanup passes.
        assert!(
            validate_ai_output_for_mode(
                "repu nenu office ki veltunnanu",
                "Repu nenu office ki veltunnanu.",
                Some("tenglish"),
            )
            .is_ok()
        );
    }

    #[test]
    fn preserves_numbers_negation_and_rejects_prompt_leakage_multilingual() {
        let te_num = "రేపు 10:30 కి 25 మందితో మీటింగ్ ఉంది";
        assert!(
            validate_ai_output_for_mode(te_num, "రేపు 11:30 కి 25 మందితో మీటింగ్ ఉంది.", Some("te-IN"))
                .is_err()
        );
        assert!(
            validate_ai_output_for_mode(te_num, "రేపు 10:30 కి 25 మందితో మీటింగ్ ఉంది.", Some("te-IN"))
                .is_ok()
        );

        let en_neg = "Do not deploy build 42 before Friday.";
        assert!(validate_ai_output_for_mode(en_neg, "Deploy build 42 before Friday.", Some("en-US")).is_err());
        assert!(
            validate_ai_output_for_mode(en_neg, "Output: Do not deploy build 42 before Friday.", Some("en-US"))
                .is_err()
        );
        assert!(
            validate_ai_output_for_mode(en_neg, "\"Do not deploy build 42 before Friday.\"", Some("en-US"))
                .as_deref()
                == Ok("Do not deploy build 42 before Friday.")
        );
    }

    #[test]
    fn builds_mode_specific_prompts_without_translation() {
        let te_prompt = build_cleanup_prompt("నమస్కారం", Some("te-IN"));
        assert!(te_prompt.contains("Telugu script"));
        assert!(te_prompt.contains("Do not transliterate"));

        let code_mixed_cases = [
            ("tenglish", "Telugu-English", "Roman script"),
            ("hinglish", "Hindi-English", "Roman script"),
            ("tamlish", "Tamil-English", "Roman script"),
            ("kanglish", "Kannada-English", "Roman script"),
            ("manglish", "Malayalam-English", "Roman script"),
        ];
        for (mode, language_pair, script) in code_mixed_cases {
            let prompt = build_cleanup_prompt("sample mixed speech", Some(mode));
            assert!(prompt.contains(language_pair), "missing language pair for {mode}");
            assert!(prompt.contains(script), "missing output script for {mode}");
            assert!(prompt.contains("never translate"), "missing no-translation rule for {mode}");
        }
    }

    #[test]
    fn includes_single_turn_and_preserves_required_cli_args() {
        let args = LocalAiCleanupProvider::build_cli_args(
            Path::new("C:/models/qwen2.5-1.5b-instruct-q4_k_m.gguf"),
            "Transcript: hello\nCleaned:",
        );
        assert!(args.contains(&"--single-turn".to_string()));
        assert!(args.contains(&"--no-display-prompt".to_string()));
        assert!(args.contains(&"--simple-io".to_string()));
        assert!(args.contains(&"--log-disable".to_string()));
        assert!(args.contains(&"--no-show-timings".to_string()));
        assert_eq!(args[0], "-m");
        assert_eq!(args[1], "C:/models/qwen2.5-1.5b-instruct-q4_k_m.gguf");
        assert_eq!(args[2], "-p");
        assert_eq!(args[3], "Transcript: hello\nCleaned:");
        assert_eq!(args[4], "--temp");
        assert_eq!(args[5], "0.0");
        assert_eq!(args[6], "-n");
        assert_eq!(args[7], "128");
    }

    #[test]
    fn extracts_clean_output_from_banner_prompt_and_timing_footers() {
        let en_stdout = "\r\n\r\nLoading model... \r\n\r\nbuild      : b13070-b40e0def7\r\navailable commands:\r\n  /exit or Ctrl+C     stop or exit\r\n\r\n> Clean grammar...\r\n\r\nTranscript: i went to the office\r\nCleaned:\r\nI went to the office.\r\n\r\n[ Prompt: 80.6 t/s | Generation: 13.6 t/s ]\r\n\r\nExiting...\r\n";
        assert_eq!(
            LocalAiCleanupProvider::extract_clean_llm_output(en_stdout).as_deref(),
            Ok("I went to the office.")
        );

        let te_stdout = "\nLoading model...\nbuild      : b13070\n> Transcript: నేను నిన్న ఆఫీసుకు వెళ్ళాను\nCleaned:\nనేను నిన్న ఆఫీసుకు వెళ్లాను.\n\n\nExiting...\n";
        assert_eq!(
            LocalAiCleanupProvider::extract_clean_llm_output(te_stdout).as_deref(),
            Ok("నేను నిన్న ఆఫీసుకు వెళ్లాను.")
        );

        let tenglish_stdout = "\nLoading model...\n> Transcript: Nenu ninna office ki vellanu\nCleaned:\nNenu ninna office ki vellanu.\n\nExiting...\n";
        assert_eq!(
            LocalAiCleanupProvider::extract_clean_llm_output(tenglish_stdout).as_deref(),
            Ok("Nenu ninna office ki vellanu.")
        );

        assert_eq!(
            LocalAiCleanupProvider::extract_clean_llm_output(
                " I went to the office. [end of text]\n\n"
            )
            .as_deref(),
            Ok("I went to the office.")
        );

        assert!(LocalAiCleanupProvider::extract_clean_llm_output("").is_err());
        assert!(LocalAiCleanupProvider::extract_clean_llm_output("   \r\n  ").is_err());
        assert!(
            LocalAiCleanupProvider::extract_clean_llm_output(
                "Loading model...\nbuild      : b13070\nCleaned:\n\nExiting...\n"
            )
            .is_err()
        );
        assert!(
            LocalAiCleanupProvider::extract_clean_llm_output(
                "Loading model...\nbuild      : b13070\navailable commands:\n"
            )
            .is_err()
        );
    }

    #[test]
    fn real_local_qwen_cleanup_if_installed() {
        let cfg = LocalAiConfig::from_env();
        let bin_path = if cfg.bin_path.is_file() {
            cfg.bin_path
        } else {
            let Some(local) = std::env::var("LOCALAPPDATA").ok() else {
                return;
            };
            let alt = PathBuf::from(local)
                .join("com.dwani.desktop")
                .join("bin")
                .join("llama-cpp")
                .join("llama-cli.exe");
            if !alt.is_file() {
                return;
            }
            alt
        };
        if !cfg.model_path.is_file() {
            return;
        }
        // In sandboxed test environments, %LOCALAPPDATA% binaries may be present on disk
        // but blocked from execution with PermissionDenied (Windows os error 5).
        match std::process::Command::new(&bin_path)
            .arg("--version")
            .stdin(std::process::Stdio::null())
            .stdout(std::process::Stdio::null())
            .stderr(std::process::Stdio::null())
            .status()
        {
            Err(err) if err.kind() == std::io::ErrorKind::PermissionDenied => {
                eprintln!(
                    "Skipping real_local_qwen_cleanup_if_installed: '{}' is not executable in this environment ({err})",
                    bin_path.display()
                );
                return;
            }
            Err(err) => {
                panic!(
                    "Unexpected error probing local LLM binary '{}': {err}",
                    bin_path.display()
                );
            }
            Ok(_) => {}
        }
        let res = LocalAiCleanupProvider::run_inference_for_mode(
            &bin_path,
            &cfg.model_path,
            "i went to the office yesterday and i completed the project report",
            Some("en-US"),
        )
        .expect("real llama-cli English cleanup");
        assert!(res.contains("office"));
        assert!(!res.contains("Loading model"));
        assert!(!res.contains("Exiting..."));
    }

    #[test]
    fn sarvam_only_mode_bypasses_local_qwen_cleanup() {
        struct PanicAi;
        impl TextCleanupProvider for PanicAi {
            fn clean(&self, _text: &str, _ctx: &CleanupContext<'_>) -> CleanupOutcome {
                panic!("Local Qwen AI must not be invoked in Sarvam-only mode");
            }
        }
        unsafe {
            std::env::set_var("DWANI_SARVAM_ONLY_EVAL", "1");
        }
        let hybrid = HybridCleanupProvider::with_ai(PanicAi);
        let outcome = hybrid.clean(
            "Nenu repu office ki velthanu",
            &CleanupContext {
                selected_mode: "tenglish",
                detected_script: crate::nlp::script_detection::DetectedScript::Latin,
                certainty: crate::nlp::language_detection::DetectionCertainty::Certain,
                is_code_mixed: true,
                allow_multilingual_cleanup: true,
            },
        );
        unsafe {
            std::env::remove_var("DWANI_SARVAM_ONLY_EVAL");
        }
        assert_eq!(outcome.status, CleanupStatus::Skipped);
        assert_eq!(outcome.provider, "sarvam_only_no_llm");
        assert_eq!(outcome.text, "Nenu repu office ki velthanu");
    }
}
