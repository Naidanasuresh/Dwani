use serde::Serialize;

#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
#[serde(tag = "type", rename_all = "snake_case")]
pub enum TranslationIntent {
    None,
    StartTranslation {
        target_language: String,
        source_text: String,
    },
    TranslateOnce {
        target_language: String,
        source_text: String,
        command_phrase: String,
    },
    NeedsClarification {
        source_text: String,
        command_phrase: String,
        reason: String,
    },
    StopTranslation {
        remaining_text: String,
    },
}

#[derive(Debug, Clone, PartialEq, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct TranslationIntentAnalysis {
    pub requested: bool,
    pub target_language: Option<String>,
    pub source_text: String,
    pub command_phrase: Option<String>,
    pub confidence: f32,
    pub clarification_required: bool,
    pub clarification_reason: Option<String>,
    pub intent: TranslationIntent,
}

const TARGET_LANGUAGES: &[(&str, &str)] = &[
    ("english", "English"),
    ("eng", "English"),
    ("ఇంగ్లీష్", "English"),
    ("ఇంగ్లీషు", "English"),
    ("ఆంగ్లం", "English"),
    ("अंग्रेजी", "English"),
    ("अंग्रेज़ी", "English"),
    ("இங்கிலீஷ்", "English"),
    ("ஆங்கிலம்", "English"),
    ("ಇಂಗ್ಲಿಷ್", "English"),
    ("ഇംഗ്ലീഷ്", "English"),
    ("telugu", "Telugu"),
    ("తెలుగు", "Telugu"),
    ("तेलुगु", "Telugu"),
    ("तेलुगू", "Telugu"),
    ("தெலுங்கு", "Telugu"),
    ("ತೆಲುಗು", "Telugu"),
    ("തെലുങ്ക്", "Telugu"),
    ("hindi", "Hindi"),
    ("హిందీ", "Hindi"),
    ("हिंदी", "Hindi"),
    ("हिन्दी", "Hindi"),
    ("இந்தி", "Hindi"),
    ("ಹಿಂದಿ", "Hindi"),
    ("ഹിന്ദി", "Hindi"),
    ("kannada", "Kannada"),
    ("కన్నడ", "Kannada"),
    ("कन्नड़", "Kannada"),
    ("கன்னடம்", "Kannada"),
    ("ಕನ್ನಡ", "Kannada"),
    ("കന്നഡ", "Kannada"),
    ("tamil", "Tamil"),
    ("తమిళం", "Tamil"),
    ("तमिल", "Tamil"),
    ("தமிழ்", "Tamil"),
    ("ತಮಿಳು", "Tamil"),
    ("തമിഴ്", "Tamil"),
    ("malayalam", "Malayalam"),
    ("మలయాళం", "Malayalam"),
    ("मलयालम", "Malayalam"),
    ("மலையாளம்", "Malayalam"),
    ("മലയാളം", "Malayalam"),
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

const TRAILING_ACTION_VERBS: &[&str] = &[
    "translate",
    "convert",
    "change",
    "cheyyi",
    "cheyandi",
    "cheyi",
    "cheyyu",
    "cheyyuka",
    "marchu",
    "karo",
    "kardo",
    "badal",
    "maathu",
    "pannu",
    "pannunga",
    "maadi",
    "madi",
    "badalaayisi",
    "maattu",
    "అనువదించు",
    "అనువదించండి",
    "మార్చు",
    "మార్చండి",
    "కన్వర్ట్",
    "ట్రాన్స్లేట్",
    "अनुवाद",
    "बदल",
    "மொழிபெயர்",
    "மாற்று",
    "ಅನುವಾದಿಸಿ",
    "ಬದಲಾಯಿಸಿ",
    "വിവർത്തനം",
    "മാറ്റുക",
];

const LANG_SUFFIXES: &[&str] = &[
    "లోకి", "లో", "కి", "में", "मे", "க்கு", "இல்", "ಕ್ಕೆ", "ಗೆ", "ലേക്ക്", "ഇലേക്ക്",
    "loki", "lo", "ki", "mein", "me", "la", "il", "ku", "ge", "alli", "ilekku", "ekku",
];

fn trim_word_punct(token: &str) -> &str {
    token.trim_matches(|c: char| {
        c.is_ascii_punctuation()
            || c.is_whitespace()
            || matches!(c, '।' | '॥' | '“' | '”' | '‘' | '’')
    })
}

fn normalize_target_language(token: &str) -> Option<&'static str> {
    let mut cleaned = trim_word_punct(token).to_lowercase();

    for (alias, canonical) in TARGET_LANGUAGES {
        if cleaned == *alias {
            return Some(*canonical);
        }
    }

    // Strip case/postposition suffixes attached to Indic or Roman language names (e.g. తెలుగులోకి, इంగ్లీషులోకి, malayalathilekku).
    for suffix in LANG_SUFFIXES {
        if let Some(stem) = cleaned.strip_suffix(suffix) {
            for (alias, canonical) in TARGET_LANGUAGES {
                if stem == *alias {
                    return Some(*canonical);
                }
            }
            if stem == "malayalath" {
                return Some("Malayalam");
            }
        }
    }
    if cleaned.starts_with("malayalath") {
        return Some("Malayalam");
    }

    cleaned.clear();
    None
}

fn trim_command_delimiters(text: &str) -> String {
    text.trim()
        .trim_matches(|c: char| matches!(c, '.' | ',' | ':' | ';' | '-' | '!' | '?' | '।'))
        .trim()
        .to_string()
}

fn split_last_clause(trimmed: &str) -> (&str, &str) {
    let no_trail = trimmed.trim_end_matches(|c: char| matches!(c, '.' | '!' | '?' | '।' | ' '));
    let mut split_idx = 0;
    for (idx, ch) in no_trail.char_indices() {
        if matches!(ch, '.' | '!' | '?' | '।' | ';' | '\n') {
            let next = idx + ch.len_utf8();
            if next < no_trail.len() {
                split_idx = next;
            }
        }
    }
    if split_idx > 0 {
        (&no_trail[..split_idx], no_trail[split_idx..].trim())
    } else {
        ("", no_trail)
    }
}

fn clause_looks_like_translation_command(clause_lower: &str) -> bool {
    let words: Vec<&str> = clause_lower
        .split_whitespace()
        .map(trim_word_punct)
        .filter(|w| !w.is_empty())
        .collect();
    if words.is_empty() || words.len() > 10 {
        return false;
    }

    // Require an explicit translation/conversion verb AND a deictic/directional cue
    // so ordinary sentences like "I will change my schedule" are not treated as commands.
    let has_verb = words.iter().any(|w| TRAILING_ACTION_VERBS.contains(w));
    if !has_verb {
        return false;
    }

    let has_cue = words.iter().any(|w| {
        matches!(
            *w,
            "this"
                | "that"
                | "it"
                | "above"
                | "everything"
                | "into"
                | "to"
                | "dheenni"
                | "deenni"
                | "idi"
                | "idhe"
                | "isko"
                | "ise"
                | "ithai"
                | "idhai"
                | "idannu"
                | "ithu"
                | "ithine"
                | "lo"
                | "loki"
                | "mein"
                | "la"
                | "ge"
                | "ilekku"
                | "దీన్ని"
                | "ఇది"
                | "इसे"
                | "इसको"
                | "இதை"
                | "ಇದನ್ನು"
                | "ഇത്"
        ) || normalize_target_language(w).is_some()
            || w.ends_with("లోకి")
            || w.ends_with("లో")
            || w.ends_with("में")
            || w.ends_with("ಕ್ಕೆ")
            || w.ends_with("ലേക്ക്")
    });

    has_cue
}

fn extract_target_from_clause(clause: &str) -> Option<&'static str> {
    let mut found: Vec<&'static str> = Vec::new();
    for raw_tok in clause.split_whitespace() {
        if let Some(lang) = normalize_target_language(raw_tok) {
            if !found.contains(&lang) {
                found.push(lang);
            }
        }
    }
    if found.len() == 1 {
        Some(found[0])
    } else {
        None
    }
}

pub fn analyze_translation_intent(raw_text: &str) -> TranslationIntentAnalysis {
    let trimmed = raw_text.trim();
    if trimmed.is_empty() {
        return TranslationIntentAnalysis {
            requested: false,
            target_language: None,
            source_text: String::new(),
            command_phrase: None,
            confidence: 0.0,
            clarification_required: false,
            clarification_reason: None,
            intent: TranslationIntent::None,
        };
    }

    let lower = trimmed.to_lowercase();

    // 1. Stop-translation commands (exact, at start, or at end).
    for phrase in STOP_PHRASES {
        let stripped_end = lower.trim_end_matches(|c: char| c.is_ascii_punctuation() || c == ' ');
        if stripped_end == *phrase {
            return TranslationIntentAnalysis {
                requested: false,
                target_language: None,
                source_text: String::new(),
                command_phrase: Some((*phrase).to_string()),
                confidence: 0.98,
                clarification_required: false,
                clarification_reason: None,
                intent: TranslationIntent::StopTranslation {
                    remaining_text: String::new(),
                },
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
                let rem = trim_command_delimiters(rest);
                return TranslationIntentAnalysis {
                    requested: false,
                    target_language: None,
                    source_text: rem.clone(),
                    command_phrase: Some((*phrase).to_string()),
                    confidence: 0.95,
                    clarification_required: false,
                    clarification_reason: None,
                    intent: TranslationIntent::StopTranslation {
                        remaining_text: rem,
                    },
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
                let rem = trim_command_delimiters(&trimmed[..cut]);
                return TranslationIntentAnalysis {
                    requested: false,
                    target_language: None,
                    source_text: rem.clone(),
                    command_phrase: Some((*phrase).to_string()),
                    confidence: 0.95,
                    clarification_required: false,
                    clarification_reason: None,
                    intent: TranslationIntent::StopTranslation {
                        remaining_text: rem,
                    },
                };
            }
        }
    }

    // 2. Persistent session start-translation prefixes ("Translate into Telugu. ...").
    for prefix in START_PREFIXES {
        if lower.starts_with(prefix) {
            let after_prefix = &trimmed[prefix.len()..];
            let mut parts = after_prefix.splitn(2, char::is_whitespace);
            if let Some(lang_token) = parts.next() {
                if let Some(target) = normalize_target_language(lang_token) {
                    let rest = trim_command_delimiters(parts.next().unwrap_or(""));
                    return TranslationIntentAnalysis {
                        requested: true,
                        target_language: Some(target.to_string()),
                        source_text: rest.clone(),
                        command_phrase: Some(format!("{prefix}{lang_token}").trim().to_string()),
                        confidence: 0.96,
                        clarification_required: false,
                        clarification_reason: None,
                        intent: TranslationIntent::StartTranslation {
                            target_language: target.to_string(),
                            source_text: rest,
                        },
                    };
                }
            }
        }
    }

    let no_trail_punct = trimmed.trim_end_matches(|c: char| c.is_ascii_punctuation() || c == ' ');
    let no_trail_lower = no_trail_punct.to_lowercase();
    for prefix in START_PREFIXES {
        for (lang_key, canonical) in TARGET_LANGUAGES {
            let suffix = format!("{prefix}{lang_key}");
            if no_trail_lower.ends_with(&suffix) {
                let cut = no_trail_lower.len() - suffix.len();
                let boundary_ok = cut == 0
                    || !no_trail_lower[..cut]
                        .chars()
                        .last()
                        .map(|c| c.is_alphanumeric())
                        .unwrap_or(false);
                if boundary_ok {
                    let src = trim_command_delimiters(&no_trail_punct[..cut]);
                    return TranslationIntentAnalysis {
                        requested: true,
                        target_language: Some((*canonical).to_string()),
                        source_text: src.clone(),
                        command_phrase: Some(no_trail_punct[cut..].trim().to_string()),
                        confidence: 0.95,
                        clarification_required: false,
                        clarification_reason: None,
                        intent: TranslationIntent::StartTranslation {
                            target_language: (*canonical).to_string(),
                            source_text: src,
                        },
                    };
                }
            }
        }
    }

    // 3. Natural Voice-Triggered Translation (VTT) one-shot command in the final clause.
    let (prefix_text, last_clause) = split_last_clause(trimmed);
    let last_clause_lower = last_clause.to_lowercase();
    if clause_looks_like_translation_command(&last_clause_lower) {
        let source_text = trim_command_delimiters(prefix_text);
        let cmd_phrase = last_clause.to_string();
        if let Some(target) = extract_target_from_clause(last_clause) {
            return TranslationIntentAnalysis {
                requested: true,
                target_language: Some(target.to_string()),
                source_text: source_text.clone(),
                command_phrase: Some(cmd_phrase.clone()),
                confidence: 0.94,
                clarification_required: false,
                clarification_reason: None,
                intent: TranslationIntent::TranslateOnce {
                    target_language: target.to_string(),
                    source_text,
                    command_phrase: cmd_phrase,
                },
            };
        }

        let reason = "Translation command detected, but the target language was missing or ambiguous. Please specify a target language.".to_string();
        return TranslationIntentAnalysis {
            requested: true,
            target_language: None,
            source_text: source_text.clone(),
            command_phrase: Some(cmd_phrase.clone()),
            confidence: 0.65,
            clarification_required: true,
            clarification_reason: Some(reason.clone()),
            intent: TranslationIntent::NeedsClarification {
                source_text,
                command_phrase: cmd_phrase,
                reason,
            },
        };
    }

    TranslationIntentAnalysis {
        requested: false,
        target_language: None,
        source_text: trimmed.to_string(),
        command_phrase: None,
        confidence: 0.0,
        clarification_required: false,
        clarification_reason: None,
        intent: TranslationIntent::None,
    }
}

pub fn detect_translation_intent(raw_text: &str) -> TranslationIntent {
    analyze_translation_intent(raw_text).intent
}
