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
    ("ఇంగ్లిష్", "English"),
    ("ఇంగ్లిషు", "English"),
    ("ఆంగ్లం", "English"),
    ("ఆంగ్లంలో", "English"),
    ("ఆంగ్లంలోకి", "English"),
    ("अंग्रेजी", "English"),
    ("अंग्रेज़ी", "English"),
    ("இங்கிலீஷ்", "English"),
    ("ஆங்கிலம்", "English"),
    ("ஆங்கிலத்தில்", "English"),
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
    ("తమిళ్", "Tamil"),
    ("తమిల్", "Tamil"),
    ("టామిల్", "Tamil"),
    ("तमिल", "Tamil"),
    ("தமிழ்", "Tamil"),
    ("ತಮಿಳು", "Tamil"),
    ("തമിഴ്", "Tamil"),
    ("malayalam", "Malayalam"),
    ("మలయాళం", "Malayalam"),
    ("మలయాళ్", "Malayalam"),
    ("मलयालम", "Malayalam"),
    ("மலையாளம்", "Malayalam"),
    ("മലയാളം", "Malayalam"),
    ("മലയാളത്തിൽ", "Malayalam"),
    ("മലയാളത്തിലേക്ക്", "Malayalam"),
    ("ഇംഗ്ലീഷിലേക്ക്", "English"),
    ("tenglish", "Tenglish"),
    ("తెంగ్లిష్", "Tenglish"),
    ("hinglish", "Hinglish"),
    ("హింగ్లిష్", "Hinglish"),
    ("tanglish", "Tanglish"),
    ("tamilish", "Tanglish"),
    ("tamlish", "Tanglish"),
    ("kanglish", "Kanglish"),
    ("malayamish", "Malayamish"),
    ("manglish", "Malayamish"),
];

const STOP_PHRASES: &[&str] = &[
    "stop translation",
    "stop translating",
    "disable translation",
    "exit translation mode",
    "turn off translation",
];

const START_PREFIXES: &[&str] = &[
    "start translating everything into ",
    "start translating everything to ",
    "start translating into ",
    "start translating to ",
    "start translation into ",
    "start translation to ",
    "begin translating everything into ",
    "begin translating everything to ",
    "begin translating into ",
    "begin translating to ",
    "enable translation into ",
    "enable translation to ",
    "from now on, translate into ",
    "from now on translate into ",
    "from now on, translate to ",
    "from now on translate to ",
    "switch translation to ",
    "change translation to ",
];

const ONE_SHOT_PREFIXES: &[&str] = &[
    "translate the above into ",
    "translate the above to ",
    "translate everything into ",
    "translate everything to ",
    "translate this into ",
    "translate this to ",
    "convert this into ",
    "convert this to ",
    "change this into ",
    "change this to ",
    "translate into ",
    "translate to ",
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
    "cheppu",
    "చెప్పు",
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
    "ట్రాన్స్‌లేట్",
    "ట్రాన్స్లెట్",
    "చెయ్యి",
    "చేయి",
    "చేయండి",
    "अनुवाद",
    "बदल",
    "மொழிபெயர்",
    "மொழிபெயர்க்கவும்",
    "மாற்று",
    "ಅನುವಾದಿಸಿ",
    "ಬದಲಾಯಿಸಿ",
    "വിവർത്തനം",
    "ട്രാൻസ്ലേറ്റ്",
    "ചെയ്യുക",
    "മാറ്റുക",
    "ആക്കുക",
];

const LANG_SUFFIXES: &[&str] = &[
    "లోకి", "లో", "కి", "में", "मे", "க்கு", "இல்", "ಕ್ಕೆ", "ಗೆ", "ലേക്ക്", "ഇലേക്ക്", "ിൽ",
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
    let mut cleaned = trim_word_punct(token)
        .replace(['\u{200c}', '\u{200d}'], "")
        .to_lowercase();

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

    let has_explicit_lang = words.iter().any(|w| normalize_target_language(w).is_some());
    let has_deictic_obj = words.iter().any(|w| {
        matches!(
            *w,
            "this"
                | "that"
                | "it"
                | "above"
                | "everything"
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
                | "ith"
                | "ithine"
                | "దీన్ని"
                | "ఇది"
                | "దిస్"
                | "इसे"
                | "इसको"
                | "இதை"
                | "ಇದನ್ನು"
                | "ഇത്"
        )
    });

    let only_generic_verb = words.iter().all(|w| {
        !TRAILING_ACTION_VERBS.contains(w)
            || matches!(*w, "change" | "convert" | "marchu" | "badal" | "cheppu" | "చెప్పు")
    });
    if only_generic_verb && !has_explicit_lang {
        if words.iter().any(|w| matches!(*w, "cheppu" | "చెప్పు")) || !has_deictic_obj {
            return false;
        }
    }

    let has_cue = has_explicit_lang
        || has_deictic_obj
        || words.iter().any(|w| {
            matches!(
                *w,
                "into"
                    | "to"
                    | "ఇంటు"
                    | "టు"
                    | "lo"
                    | "loki"
                    | "mein"
                    | "la"
                    | "ge"
                    | "ilekku"
            ) || w.ends_with("లోకి")
                || w.ends_with("లో")
                || w.ends_with("में")
                || w.ends_with("ಕ್ಕೆ")
                || w.ends_with("ലേക്ക്")
        });

    has_cue
}

fn is_embedded_command_starter(word: &str, next_word: Option<&str>) -> bool {
    if matches!(
        word,
        "translate"
            | "convert"
            | "change"
            | "ట్రాన్స్లేట్"
            | "ట్రాన్స్లెట్"
            | "కన్వర్ట్"
            | "అనువదించు"
            | "అనువదించండి"
            | "మార్చు"
            | "మార్చండి"
            | "idi"
            | "dheenni"
            | "deenni"
            | "isko"
            | "ise"
            | "ithai"
            | "idhai"
            | "idannu"
            | "ithu"
            | "ith"
            | "ithine"
            | "దీన్ని"
            | "ఇది"
            | "దిస్"
            | "इसे"
            | "इसको"
            | "இதை"
            | "ಇದನ್ನು"
            | "ഇത്"
    ) {
        return true;
    }
    if normalize_target_language(word).is_some() {
        if let Some(nxt) = next_word {
            return matches!(
                nxt,
                "lo" | "loki" | "ki" | "లో" | "లోకి" | "కి" | "mein" | "me" | "la" | "ku" | "ge" | "il" | "ilekku"
            );
        }
    }
    false
}

/// Split an unpunctuated utterance into `(source_text, command_tail)` when an explicit
/// translation command appears at the end (e.g. "Good morning everyone translate this into Telugu").
fn split_embedded_command(trimmed: &str) -> Option<(&str, &str)> {
    let mut token_spans: Vec<(usize, usize, String)> = Vec::new();
    let mut in_tok = false;
    let mut tok_start = 0;
    for (idx, ch) in trimmed.char_indices() {
        if ch.is_whitespace() {
            if in_tok {
                let raw = &trimmed[tok_start..idx];
                token_spans.push((
                    tok_start,
                    idx,
                    trim_word_punct(raw)
                        .replace(['\u{200c}', '\u{200d}'], "")
                        .to_lowercase(),
                ));
                in_tok = false;
            }
        } else if !in_tok {
            tok_start = idx;
            in_tok = true;
        }
    }
    if in_tok {
        let raw = &trimmed[tok_start..];
        token_spans.push((
            tok_start,
            trimmed.len(),
            trim_word_punct(raw)
                .replace(['\u{200c}', '\u{200d}'], "")
                .to_lowercase(),
        ));
    }

    if token_spans.len() < 3 {
        return None;
    }

    let min_start = token_spans.len().saturating_sub(8).max(1);
    for k in min_start..token_spans.len() {
        let first_w = token_spans[k].2.as_str();
        let next_w = token_spans.get(k + 1).map(|t| t.2.as_str());
        if !is_embedded_command_starter(first_w, next_w) {
            continue;
        }
        let byte_start = token_spans[k].0;
        let tail = trimmed[byte_start..].trim_end_matches(|c: char| matches!(c, '.' | '!' | '?' | '।' | ' '));
        let tail_lower = tail.to_lowercase();
        if clause_looks_like_translation_command(&tail_lower) && extract_target_from_clause(tail).is_some() {
            return Some((trimmed[..byte_start].trim(), tail));
        }
    }
    None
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

    // 1b. One-shot command-before-source prefixes ("Translate this into Telugu: Good morning.").
    for prefix in ONE_SHOT_PREFIXES {
        if lower.starts_with(prefix) {
            let after_prefix = &trimmed[prefix.len()..];
            let mut parts = after_prefix.splitn(2, char::is_whitespace);
            if let Some(lang_token) = parts.next() {
                if let Some(target) = normalize_target_language(lang_token) {
                    let rest = trim_command_delimiters(parts.next().unwrap_or(""));
                    let cmd_phrase = format!("{prefix}{lang_token}").trim().trim_end_matches(':').to_string();
                    if rest.is_empty() {
                        let reason = "Translation command detected, but no source text was provided to translate.".to_string();
                        return TranslationIntentAnalysis {
                            requested: true,
                            target_language: None,
                            source_text: String::new(),
                            command_phrase: Some(cmd_phrase.clone()),
                            confidence: 0.70,
                            clarification_required: true,
                            clarification_reason: Some(reason.clone()),
                            intent: TranslationIntent::NeedsClarification {
                                source_text: String::new(),
                                command_phrase: cmd_phrase,
                                reason,
                            },
                        };
                    }
                    return TranslationIntentAnalysis {
                        requested: true,
                        target_language: Some(target.to_string()),
                        source_text: rest.clone(),
                        command_phrase: Some(cmd_phrase.clone()),
                        confidence: 0.96,
                        clarification_required: false,
                        clarification_reason: None,
                        intent: TranslationIntent::TranslateOnce {
                            target_language: target.to_string(),
                            source_text: rest,
                            command_phrase: cmd_phrase,
                        },
                    };
                }
            }
        }
    }

    // 2. Persistent session start-translation prefixes ("Start translating into Telugu. ...").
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

    // 2b. Generic multilingual "<command>: <source>" splitting (e.g. "ఈ వాక్యాన్ని ఇంగ్లీష్‌లోకి అనువదించు: నేను రేపు వస్తాను.").
    if let Some((before_colon, after_colon)) = trimmed.split_once(':') {
        let before_trim = before_colon.trim();
        let before_lower = before_trim.to_lowercase();
        if !before_lower.ends_with("http")
            && !before_lower.ends_with("https")
            && clause_looks_like_translation_command(&before_lower)
        {
            let source_text = trim_command_delimiters(after_colon);
            let cmd_phrase = before_trim.to_string();
            if source_text.is_empty() {
                let reason = "Translation command detected, but no source text was provided to translate.".to_string();
                return TranslationIntentAnalysis {
                    requested: true,
                    target_language: None,
                    source_text: String::new(),
                    command_phrase: Some(cmd_phrase.clone()),
                    confidence: 0.70,
                    clarification_required: true,
                    clarification_reason: Some(reason.clone()),
                    intent: TranslationIntent::NeedsClarification {
                        source_text: String::new(),
                        command_phrase: cmd_phrase,
                        reason,
                    },
                };
            }
            if let Some(target) = extract_target_from_clause(before_trim) {
                return TranslationIntentAnalysis {
                    requested: true,
                    target_language: Some(target.to_string()),
                    source_text: source_text.clone(),
                    command_phrase: Some(cmd_phrase.clone()),
                    confidence: 0.95,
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
    }

    // 3. Natural Voice-Triggered Translation (VTT) one-shot command in the final clause
    // or embedded at the end without punctuation.
    let (prefix_text, last_clause) = split_last_clause(trimmed);
    let (resolved_prefix, resolved_clause) = if prefix_text.is_empty() {
        if let Some((emb_prefix, emb_clause)) = split_embedded_command(trimmed) {
            (emb_prefix, emb_clause)
        } else {
            (prefix_text, last_clause)
        }
    } else {
        (prefix_text, last_clause)
    };
    let resolved_clause_lower = resolved_clause.to_lowercase();
    if clause_looks_like_translation_command(&resolved_clause_lower) {
        let source_text = trim_command_delimiters(resolved_prefix);
        let cmd_phrase = resolved_clause.to_string();
        if let Some(target) = extract_target_from_clause(resolved_clause) {
            if source_text.is_empty() {
                let reason = "Translation command detected, but no source text was provided to translate.".to_string();
                return TranslationIntentAnalysis {
                    requested: true,
                    target_language: None,
                    source_text: String::new(),
                    command_phrase: Some(cmd_phrase.clone()),
                    confidence: 0.70,
                    clarification_required: true,
                    clarification_reason: Some(reason.clone()),
                    intent: TranslationIntent::NeedsClarification {
                        source_text: String::new(),
                        command_phrase: cmd_phrase,
                        reason,
                    },
                };
            }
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

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn extracts_source_before_command_with_and_without_punctuation() {
        let a = analyze_translation_intent("Good morning everyone. Translate this into Telugu.");
        assert_eq!(a.target_language.as_deref(), Some("Telugu"));
        assert_eq!(a.source_text, "Good morning everyone");
        assert!(matches!(a.intent, TranslationIntent::TranslateOnce { .. }));

        let b1 = analyze_translation_intent("Good morning everyone translate this into Telugu");
        assert_eq!(b1.target_language.as_deref(), Some("Telugu"));
        assert_eq!(b1.source_text, "Good morning everyone");
        assert!(matches!(b1.intent, TranslationIntent::TranslateOnce { .. }));

        let b2 = analyze_translation_intent("Nenu office ki vellanu idi English lo translate cheyyi");
        assert_eq!(b2.target_language.as_deref(), Some("English"));
        assert_eq!(b2.source_text, "Nenu office ki vellanu");
        assert!(matches!(b2.intent, TranslationIntent::TranslateOnce { .. }));

        let b3 = analyze_translation_intent("Meeting ayyaka call cheyyi translate this to Hindi");
        assert_eq!(b3.target_language.as_deref(), Some("Hindi"));
        assert_eq!(b3.source_text, "Meeting ayyaka call cheyyi");
        assert!(matches!(b3.intent, TranslationIntent::TranslateOnce { .. }));
    }

    #[test]
    fn extracts_command_before_source_as_one_shot() {
        let c1 = analyze_translation_intent("Translate this into Telugu: Good morning everyone.");
        assert_eq!(c1.target_language.as_deref(), Some("Telugu"));
        assert_eq!(c1.source_text, "Good morning everyone");
        assert!(matches!(c1.intent, TranslationIntent::TranslateOnce { .. }));
    }

    #[test]
    fn missing_target_and_missing_source_require_clarification() {
        let missing_tgt = analyze_translation_intent("Good morning everyone. Translate this.");
        assert!(missing_tgt.clarification_required);
        assert_eq!(missing_tgt.source_text, "Good morning everyone");
        assert!(matches!(missing_tgt.intent, TranslationIntent::NeedsClarification { .. }));

        let missing_src = analyze_translation_intent("Translate this into Telugu.");
        assert!(missing_src.clarification_required);
        assert!(missing_src.source_text.is_empty());
        assert!(matches!(missing_src.intent, TranslationIntent::NeedsClarification { .. }));

        let multi_tgt = analyze_translation_intent("Good morning. Translate this into Telugu or Hindi.");
        assert!(multi_tgt.clarification_required);
        assert!(matches!(multi_tgt.intent, TranslationIntent::NeedsClarification { .. }));
    }

    #[test]
    fn supports_multilingual_commands_and_unicode_punctuation() {
        let cases = [
            ("నేను ఇంటికి వెళ్తున్నాను. దీన్ని హిందీలోకి అనువదించు.", "Hindi"),
            ("मैं घर जा रहा हूँ। इसे अंग्रेजी में अनुवाद करो।", "English"),
            ("Naan veetukku poren. Idhai English la translate pannu.", "English"),
            ("Naanu manege hogthini. Idannu Hindi ge maadi.", "Hindi"),
            ("Njaan veetil pokunnu. Ithu English ilekku maattu.", "English"),
        ];
        for (input, expected) in cases {
            let res = analyze_translation_intent(input);
            assert_eq!(res.target_language.as_deref(), Some(expected), "failed for {input}");
            assert!(!res.source_text.is_empty(), "empty source for {input}");
            assert!(matches!(res.intent, TranslationIntent::TranslateOnce { .. }));
        }
    }

    #[test]
    fn prevents_false_positives_on_normal_dictation() {
        let benign = [
            "I speak Telugu and English.",
            "We are adding Hindi support.",
            "I will change my schedule tomorrow.",
            "I will change my schedule to Friday.",
            "Please translate the application architecture discussion later.",
            "Nenu repu office ki velthanu.",
        ];
        for text in benign {
            let res = analyze_translation_intent(text);
            assert_eq!(res.intent, TranslationIntent::None, "false positive for {text}");
            assert!(!res.requested);
        }
    }

    #[test]
    fn persistent_session_start_and_stop_commands() {
        let start = analyze_translation_intent("Start translating into Telugu.");
        assert_eq!(
            start.intent,
            TranslationIntent::StartTranslation {
                target_language: "Telugu".to_string(),
                source_text: String::new(),
            }
        );

        let stop = analyze_translation_intent("Stop translation.");
        assert_eq!(
            stop.intent,
            TranslationIntent::StopTranslation {
                remaining_text: String::new(),
            }
        );
    }

    #[test]
    fn auto_mode_vtt_required_utterances_and_ordinary_telugu() {
        let te_en = analyze_translation_intent("నేను రేపు ఆఫీసుకు వెళ్తాను. Translate this into English.");
        assert_eq!(te_en.target_language.as_deref(), Some("English"));
        assert_eq!(te_en.source_text, "నేను రేపు ఆఫీసుకు వెళ్తాను");
        assert!(matches!(te_en.intent, TranslationIntent::TranslateOnce { .. }));

        let te_teng = analyze_translation_intent("నేను రేపు ఆఫీసుకు వెళ్తాను. English lo translate cheyyi.");
        assert_eq!(te_teng.target_language.as_deref(), Some("English"));
        assert_eq!(te_teng.source_text, "నేను రేపు ఆఫీసుకు వెళ్తాను");
        assert!(matches!(te_teng.intent, TranslationIntent::TranslateOnce { .. }));

        let te_script_cmd = analyze_translation_intent("నేను రేపు ఆఫీసుకు వెళ్తాను. ఇంగ్లీష్ లో ట్రాన్స్‌లేట్ చెయ్యి.");
        assert_eq!(te_script_cmd.target_language.as_deref(), Some("English"));
        assert_eq!(te_script_cmd.source_text, "నేను రేపు ఆఫీసుకు వెళ్తాను");
        assert!(matches!(te_script_cmd.intent, TranslationIntent::TranslateOnce { .. }));

        let teng_en = analyze_translation_intent("Nenu repu office ki velthanu. Translate into English.");
        assert_eq!(teng_en.target_language.as_deref(), Some("English"));
        assert_eq!(teng_en.source_text, "Nenu repu office ki velthanu");
        assert!(matches!(teng_en.intent, TranslationIntent::TranslateOnce { .. }));

        let en_te = analyze_translation_intent("I will go to the office tomorrow. Translate this into Telugu.");
        assert_eq!(en_te.target_language.as_deref(), Some("Telugu"));
        assert_eq!(en_te.source_text, "I will go to the office tomorrow");
        assert!(matches!(en_te.intent, TranslationIntent::TranslateOnce { .. }));

        let ordinary_te = analyze_translation_intent("నేను రేపు ఆఫీసుకు వెళ్తాను.");
        assert_eq!(ordinary_te.intent, TranslationIntent::None);
        assert!(!ordinary_te.requested);
    }

    #[test]
    fn handles_telugu_asr_transliterated_commands_without_punctuation() {
        let asr_cases = [
            "నేను రేపు ఆఫీస్ కి వెళ్తాను ట్రాన్స్లేట్ ఇంగ్లీష్",
            "నేను రేపు ఆఫీస్ కి వెళ్తాను ట్రాన్స్లేట్ ఇంగ్లీష్ లో",
            "నేను రేపు ఆఫీస్ కి వెళ్తాను ట్రాన్స్‌లేట్ దిస్ ఇంటు ఇంగ్లీష్",
            "నేను రేపు ఆఫీస్ కి వెళ్తాను ఇంగ్లీష్ లో ట్రాన్స్‌లేట్ చెయ్యి",
            "నేను రేపు ఆఫీస్ కి వెళ్తాను ఇంగ్లీష్ లోకి మార్చు",
            "నేను రేపు ఆఫీస్ కి వెళ్తాను ఇంగ్లిష్ లోకి ట్రాన్స్లెట్ చేయి",
            "నేను రేపు ఆఫీస్ కి వెళ్తాను ట్రాన్స్లేట్ ఇంగ్లీషులోకి",
            "నేను రేపు ఆఫీస్ కి వెళ్తాను ట్రాన్స్లేట్ ఆంగ్లం",
            "నేను రేపు ఆఫీస్ కి వెళ్తాను translate into English",
        ];
        for text in asr_cases {
            let res = analyze_translation_intent(text);
            assert_eq!(res.target_language.as_deref(), Some("English"), "failed for {text}");
            assert_eq!(res.source_text, "నేను రేపు ఆఫీస్ కి వెళ్తాను", "source mismatch for {text}");
            assert!(
                matches!(
                    res.intent,
                    TranslationIntent::TranslateOnce { .. } | TranslationIntent::StartTranslation { .. }
                ),
                "intent mismatch for {text}"
            );
        }

        let ordinary_mentions = [
            "నేను ఇంగ్లీష్ మరియు తెలుగు మాట్లాడతాను.",
            "ఇంగ్లీష్ లో మాట్లాడటం నాకు ఇష్టం.",
            "I like Telugu movies.",
            "Tomorrow I will visit Hyderabad.",
        ];
        for text in ordinary_mentions {
            let res = analyze_translation_intent(text);
            assert_eq!(res.intent, TranslationIntent::None, "false positive for {text}");
            assert!(!res.requested);
        }
    }

    #[test]
    fn handles_telugu_to_tamil_colloquial_asr_variants() {
        for text in [
            "నేను రేపు ఆఫీస్ కి వెళ్తాను తమిళ్ లోకి మార్చు",
            "నేను రేపు ఆఫీస్ కి వెళ్తాను తమిళం లోకి అనువదించు",
            "నేను రేపు ఆఫీస్ కి వెళ్తాను టామిల్ లో ట్రాన్స్లేట్ చెయ్యి",
            "నేను రేపు ఆఫీస్ కి వెళ్తాను తమిల్ లోకి మార్చు",
        ] {
            let res = analyze_translation_intent(text);
            assert_eq!(res.target_language.as_deref(), Some("Tamil"), "failed for {text}");
            assert_eq!(res.source_text, "నేను రేపు ఆఫీస్ కి వెళ్తాను", "source mismatch for {text}");
            assert!(res.requested, "expected translation request for {text}");
        }
    }

    #[test]
    fn phase25_all_multilingual_examples_and_diagnostic_regression() {
        // Diagnostic regression: one-time "Good morning. Translate into Telugu." must NOT start a session.
        let diag = analyze_translation_intent("Good morning. Translate into Telugu.");
        assert_eq!(diag.target_language.as_deref(), Some("Telugu"));
        assert_eq!(diag.source_text, "Good morning");
        assert!(matches!(diag.intent, TranslationIntent::TranslateOnce { .. }));

        // Explicit persistent start phrases
        let s1 = analyze_translation_intent("Start translating everything into Telugu.");
        assert_eq!(
            s1.intent,
            TranslationIntent::StartTranslation {
                target_language: "Telugu".to_string(),
                source_text: String::new(),
            }
        );
        let s2 = analyze_translation_intent("From now on, translate into Hindi.");
        assert_eq!(
            s2.intent,
            TranslationIntent::StartTranslation {
                target_language: "Hindi".to_string(),
                source_text: String::new(),
            }
        );

        // Multilingual TranslateOnce examples with source extraction
        let one_shot_cases = [
            ("Translate into Telugu. I will go to the office tomorrow.", "Telugu", "I will go to the office tomorrow"),
            ("Nenu repu Hyderabad ki velthanu Telugu lo cheppu.", "Telugu", "Nenu repu Hyderabad ki velthanu"),
            ("ఈ వాక్యాన్ని ఇంగ్లీష్‌లోకి అనువదించు: నేను రేపు వస్తాను.", "English", "నేను రేపు వస్తాను"),
            ("Mujhe kal office jaana hai, ise Telugu mein translate karo.", "Telugu", "Mujhe kal office jaana hai"),
            ("इसे अंग्रेज़ी में अनुवाद करो: मैं कल आऊँगा।", "English", "मैं कल आऊँगा"),
            ("Isko Telugu mein translate karo: main ghar ja raha hoon.", "Telugu", "main ghar ja raha hoon"),
            ("Idhai Telugu la translate pannunga: naan naalai varuven.", "Telugu", "naan naalai varuven"),
            ("இதை ஆங்கிலத்தில் மொழிபெயர்க்கவும்: நான் நாளை வருவேன்.", "English", "நான் நாளை வருவேன்"),
            ("Idannu Telugu ge translate maadi: naanu naale baruttene.", "Telugu", "naanu naale baruttene"),
            ("Ith Telugu ilekku translate cheyyu: njan nale varum.", "Telugu", "njan nale varum"),
        ];
        for (input, exp_tgt, exp_src) in one_shot_cases {
            let res = analyze_translation_intent(input);
            assert_eq!(res.target_language.as_deref(), Some(exp_tgt), "target mismatch for {input}");
            assert_eq!(res.source_text, exp_src, "source mismatch for {input}");
            assert!(matches!(res.intent, TranslationIntent::TranslateOnce { .. }), "expected TranslateOnce for {input}");
        }

        // Command-only / missing-source examples must require clarification, not translate command
        for missing_src in [
            "దీన్ని హిందీలోకి అనువదించు.",
            "ಇದನ್ನು ಇಂಗ್ಲಿಷ್‌ಗೆ ಅನುವಾದಿಸಿ.",
            "ഇത് ഇംഗ്ലീഷിലേക്ക് വിവർത്തനം ചെയ്യുക.",
        ] {
            let res = analyze_translation_intent(missing_src);
            assert!(res.clarification_required, "expected clarification for {missing_src}");
            assert!(matches!(res.intent, TranslationIntent::NeedsClarification { .. }));
        }

        // Phase 2.7: Malayalam colloquial commands & Tenglish target style
        let ml_to_en = analyze_translation_intent("ഞാൻ നാളെ ഓഫീസിൽ പോകും ഇത് ഇംഗ്ലീഷിലേക്ക് മാറ്റുക");
        assert_eq!(ml_to_en.target_language.as_deref(), Some("English"));
        assert!(ml_to_en.requested);

        let te_to_tenglish = analyze_translation_intent("నేను రేపు ఆఫీసుకు వెళ్తాను. Convert this into Tenglish.");
        assert_eq!(te_to_tenglish.target_language.as_deref(), Some("Tenglish"));
        assert_eq!(te_to_tenglish.source_text, "నేను రేపు ఆఫీసుకు వెళ్తాను");
        assert!(te_to_tenglish.requested);
    }
}
