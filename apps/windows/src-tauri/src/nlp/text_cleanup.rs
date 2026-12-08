use serde::Serialize;

use super::language_detection::DetectionCertainty;
use super::script_detection::DetectedScript;

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum CleanupStatus {
    Applied,
    Skipped,
    Fallback,
    Unavailable,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct CleanupOutcome {
    pub status: CleanupStatus,
    pub text: String,
    pub provider: String,
    pub reason: Option<String>,
}

pub struct CleanupContext<'a> {
    pub selected_mode: &'a str,
    pub detected_script: DetectedScript,
    pub certainty: DetectionCertainty,
    pub is_code_mixed: bool,
    pub allow_multilingual_cleanup: bool,
}

pub trait TextCleanupProvider: Send + Sync {
    fn clean(&self, text: &str, ctx: &CleanupContext<'_>) -> CleanupOutcome;
}

fn is_supported_multilingual_cleanup_mode(mode: &str) -> bool {
    matches!(
        mode.trim().to_ascii_lowercase().as_str(),
        "en" | "en-us"
            | "en-gb"
            | "te"
            | "te-in"
            | "hi"
            | "hi-in"
            | "kn"
            | "kn-in"
            | "ta"
            | "ta-in"
            | "ml"
            | "ml-in"
            | "tenglish"
            | "hinglish"
            | "tamlish"
            | "kanglish"
            | "manglish"
    )
}

/// Checks whether a transcript is eligible for cleanup.
pub fn check_cleanup_eligibility(text: &str, ctx: &CleanupContext<'_>) -> Option<&'static str> {
    if text.trim().is_empty() {
        return Some("Empty transcript.");
    }
    if ctx.certainty != DetectionCertainty::Certain {
        return Some("Uncertain language detection; skipped automatic rewriting.");
    }
    if ctx.allow_multilingual_cleanup {
        if !is_supported_multilingual_cleanup_mode(ctx.selected_mode) {
            return Some("Cleanup skipped for unsupported language mode.");
        }
        return None;
    }
    if ctx.is_code_mixed || ctx.detected_script != DetectedScript::Latin {
        return Some("Preserved code-mixed or non-Latin script without English rewriting.");
    }
    if !matches!(ctx.selected_mode, "en" | "en-US" | "en-GB") {
        return Some("Cleanup skipped for non-English mode.");
    }
    None
}

#[derive(Default)]
pub struct RuleBasedCleanupProvider;

impl RuleBasedCleanupProvider {
    pub fn new() -> Self {
        Self
    }
}

impl TextCleanupProvider for RuleBasedCleanupProvider {
    fn clean(&self, text: &str, ctx: &CleanupContext<'_>) -> CleanupOutcome {
        let normalized = collapse_whitespace(text);
        if let Some(reason) = check_cleanup_eligibility(&normalized, ctx) {
            return CleanupOutcome {
                status: CleanupStatus::Skipped,
                text: normalized,
                provider: "rule_based".to_string(),
                reason: Some(reason.to_string()),
            };
        }

        let cleaned = if ctx.detected_script == DetectedScript::Latin {
            polish_english(&normalized)
        } else {
            normalized
        };
        CleanupOutcome {
            status: CleanupStatus::Applied,
            text: cleaned,
            provider: "rule_based".to_string(),
            reason: None,
        }
    }
}

pub fn collapse_whitespace(text: &str) -> String {
    text.split_whitespace().collect::<Vec<_>>().join(" ")
}

fn polish_english(input: &str) -> String {
    let raw_words: Vec<&str> = input.split_whitespace().collect();
    let mut words: Vec<String> = Vec::with_capacity(raw_words.len());

    // Remove only unambiguous hesitation fillers ("um", "uh", "umm", "uhh"),
    // and leading standalone "hmm" when followed by other speech.
    for (idx, raw_word) in raw_words.iter().enumerate() {
        let stripped = raw_word
            .trim_matches(|c: char| !c.is_ascii_alphanumeric())
            .to_ascii_lowercase();

        if matches!(stripped.as_str(), "um" | "uh" | "umm" | "uhh") {
            continue;
        }
        if idx == 0 && matches!(stripped.as_str(), "hmm" | "hm") && raw_words.len() > 1 {
            continue;
        }
        words.push((*raw_word).to_string());
    }

    if words.is_empty() {
        return String::new();
    }

    let mut capitalize_next = true;
    for word in &mut words {
        if word == "i" {
            *word = "I".to_string();
        } else if word == "i'm" {
            *word = "I'm".to_string();
        } else if word == "i've" {
            *word = "I've".to_string();
        } else if word == "i'll" {
            *word = "I'll".to_string();
        } else if word == "i'd" {
            *word = "I'd".to_string();
        } else if capitalize_next {
            *word = capitalize_first(word);
        }

        capitalize_next = word.ends_with('.') || word.ends_with('?') || word.ends_with('!');
    }

    let mut joined = words.join(" ");

    for punct in [",", ".", "?", "!", ";", ":"] {
        let spaced = format!(" {punct}");
        joined = joined.replace(&spaced, punct);
    }

    if !joined.ends_with('.') && !joined.ends_with('?') && !joined.ends_with('!') {
        joined.push('.');
    }

    joined
}

fn capitalize_first(word: &str) -> String {
    let mut chars = word.chars();
    match chars.next() {
        Some(first) => {
            let mut out = String::new();
            for c in first.to_uppercase() {
                out.push(c);
            }
            out.push_str(chars.as_str());
            out
        }
        None => String::new(),
    }
}
