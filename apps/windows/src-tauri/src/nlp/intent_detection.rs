use serde::Serialize;

#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
#[serde(tag = "type", rename_all = "snake_case")]
pub enum TranslationIntent {
    None,
    StartTranslation {
        target_language: String,
        source_text: String,
    },
    StopTranslation {
        remaining_text: String,
    },
}

const TARGET_LANGUAGES: &[(&str, &str)] = &[
    ("telugu", "Telugu"),
    ("hindi", "Hindi"),
    ("english", "English"),
    ("kannada", "Kannada"),
    ("tamil", "Tamil"),
    ("malayalam", "Malayalam"),
    ("marathi", "Marathi"),
    ("bengali", "Bengali"),
];

const STOP_PHRASES: &[&str] = &[
    "stop translation",
    "stop translating",
    "disable translation",
    "exit translation mode",
    "turn off translation",
];

const START_PREFIXES: &[&str] = &[
    "translate into ",
    "translate to ",
    "switch translation to ",
    "change translation to ",
];

fn normalize_target_language(token: &str) -> Option<&'static str> {
    let cleaned = token
        .trim_matches(|c: char| !c.is_ascii_alphabetic())
        .to_ascii_lowercase();
    TARGET_LANGUAGES
        .iter()
        .find(|(k, _)| *k == cleaned.as_str())
        .map(|(_, canonical)| *canonical)
}

fn trim_command_delimiters(text: &str) -> String {
    text.trim()
        .trim_matches(|c: char| matches!(c, '.' | ',' | ':' | ';' | '-' | '!' | '?'))
        .trim()
        .to_string()
}

pub fn detect_translation_intent(raw_text: &str) -> TranslationIntent {
    let trimmed = raw_text.trim();
    if trimmed.is_empty() {
        return TranslationIntent::None;
    }

    let lower = trimmed.to_ascii_lowercase();

    // 1. Check stop-translation commands (exact, at start, or at end).
    for phrase in STOP_PHRASES {
        let stripped_end = lower.trim_end_matches(|c: char| c.is_ascii_punctuation() || c == ' ');
        if stripped_end == *phrase {
            return TranslationIntent::StopTranslation {
                remaining_text: String::new(),
            };
        }
        if lower.starts_with(phrase) {
            let rest = &trimmed[phrase.len()..];
            let next_ok = rest
                .chars()
                .next()
                .map(|c| !c.is_ascii_alphanumeric())
                .unwrap_or(true);
            if next_ok {
                return TranslationIntent::StopTranslation {
                    remaining_text: trim_command_delimiters(rest),
                };
            }
        }
        if stripped_end.ends_with(phrase) {
            let cut = stripped_end.len() - phrase.len();
            let prev_ok = cut == 0
                || !stripped_end[..cut]
                    .chars()
                    .last()
                    .map(|c| c.is_ascii_alphanumeric())
                    .unwrap_or(false);
            if prev_ok {
                return TranslationIntent::StopTranslation {
                    remaining_text: trim_command_delimiters(&trimmed[..cut]),
                };
            }
        }
    }

    // 2. Check start-translation commands at the beginning of the utterance.
    for prefix in START_PREFIXES {
        if lower.starts_with(prefix) {
            let after_prefix = &trimmed[prefix.len()..];
            let mut parts = after_prefix.splitn(2, char::is_whitespace);
            if let Some(lang_token) = parts.next() {
                if let Some(target) = normalize_target_language(lang_token) {
                    let rest = parts.next().unwrap_or("");
                    return TranslationIntent::StartTranslation {
                        target_language: target.to_string(),
                        source_text: trim_command_delimiters(rest),
                    };
                }
            }
        }
    }

    // 3. Check start-translation commands at the end of the utterance.
    let no_trail_punct = trimmed.trim_end_matches(|c: char| c.is_ascii_punctuation() || c == ' ');
    let no_trail_lower = no_trail_punct.to_ascii_lowercase();
    for prefix in START_PREFIXES {
        for (lang_key, canonical) in TARGET_LANGUAGES {
            let suffix = format!("{prefix}{lang_key}");
            if no_trail_lower.ends_with(&suffix) {
                let cut = no_trail_lower.len() - suffix.len();
                let boundary_ok = cut == 0
                    || !no_trail_lower[..cut]
                        .chars()
                        .last()
                        .map(|c| c.is_ascii_alphanumeric())
                        .unwrap_or(false);
                if boundary_ok {
                    return TranslationIntent::StartTranslation {
                        target_language: (*canonical).to_string(),
                        source_text: trim_command_delimiters(&no_trail_punct[..cut]),
                    };
                }
            }
        }
    }

    TranslationIntent::None
}
