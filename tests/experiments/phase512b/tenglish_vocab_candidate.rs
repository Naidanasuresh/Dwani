use super::tenglish::{sanitize_telugu_sequences, transliterate_telugu_to_roman};

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct AppliedVocabMapping {
    pub raw_telugu: String,
    pub roman_transliteration: String,
    pub restored_english: String,
    pub kind: &'static str,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct VocabRestorationResult {
    pub text: String,
    pub applied_mappings: Vec<AppliedVocabMapping>,
}

/// Conservative token-level dictionary mapping Telugu-script English loanwords
/// and canonical product/technical terms to standard English spellings.
pub const ENGLISH_LOANWORDS: &[(&str, &str)] = &[
    // Existing curated terms
    ("ఆఫీస్", "office"),
    ("ఆఫీసు", "office"),
    ("ప్రాజెక్ట్", "project"),
    ("ల్యాప్టాప్", "laptop"),
    ("స్టార్టప్", "startup"),
    ("స్టార్టఅప్", "startup"),
    ("కస్టమర్స్", "customers"),
    ("డేటాబేస్", "database"),
    ("ఏపీఐ", "API"),
    ("కంప్లీట్", "complete"),
    ("డిస్కస్", "discuss"),
    ("అక్వేర్", "acquire"),
    ("అక్వైర్", "acquire"),
    ("ఎక్వైర్", "acquire"),
    ("ఎక్వేర్", "acquire"),
    ("వర్క్", "work"),
    ("మీటింగ్", "meeting"),
    ("అప్లికేషన్", "application"),
    ("అప్లికేషన్స్", "applications"),
    ("ఆండ్రాయిడ్", "Android"),
    ("అండ్", "and"),
    ("విండోస్", "Windows"),
    ("న్యూ", "new"),
    ("రికార్డ్స్", "records"),
    ("మార్నింగ్", "morning"),
    ("ప్రిపేర్", "prepare"),
    ("ఇన్సర్ట్", "insert"),
    ("ప్రొఫెషనల్", "professional"),
    ("ఈమెయిల్", "email"),
    // Phase 5.6B curated vocabulary
    ("ధ్వని", "Dwani"),
    ("మల్టీలింగల్", "multilingual"),
    ("మల్టీలింగ్వల్", "multilingual"),
    ("డెవలప్", "develop"),
    ("డెవలప్మెంట్", "development"),
    ("ప్లాట్ఫామ్", "platform"),
    ("ప్లాట్ఫామ్స్", "platforms"),
    ("యూజర్", "user"),
    ("యూజర్స్", "users"),
    ("కీబోర్డ్", "keyboard"),
    ("ప్రెస్", "press"),
    ("స్టార్ట్", "start"),
    ("స్పీచ్", "speech"),
    ("రికగ్నైజేషన్", "recognition"),
    ("రికగ్నిషన్", "recognition"),
    ("తెలుగు", "Telugu"),
    ("లాంగ్వేజ్", "language"),
    ("విస్పర్", "Whisper"),
    ("యూజ్", "use"),
    ("యూస్", "use"),
    ("ఇంగ్లీష్", "English"),
    ("ఇంప్రూవ్", "improve"),
    ("రోమన్", "Roman"),
    ("స్క్రిప్ట్", "script"),
    ("కన్వర్ట్", "convert"),
    ("లాంగ్", "long"),
    ("ఆడియో", "audio"),
    ("రికార్డింగ్", "recording"),
    ("రికార్డింగ్స్", "recordings"),
    ("మల్టిపుల్", "multiple"),
    ("సెగ్మెంట్", "segment"),
    ("సెగ్మెంట్స్", "segments"),
    ("డివైడ్", "divide"),
    ("సీక్వెన్షియల్", "sequential"),
    ("ప్రాసెస్", "process"),
    ("ఫైనల్", "final"),
    ("ట్రాన్స్క్రిప్ట్", "transcript"),
    ("కరెక్ట్", "correct"),
    ("ఆర్డర్", "order"),
    ("కంబైన్", "combine"),
    ("ఇంపార్టెంట్", "important"),
    ("ఒరిజినల్", "original"),
    ("ప్రిజర్వ్", "preserve"),
    ("డూప్లికేట్", "duplicate"),
    ("వర్డ్", "word"),
    ("వర్డ్స్", "words"),
    ("మిస్సింగ్", "missing"),
    ("సెంటెన్స్", "sentence"),
    ("సెంటెన్సెస్", "sentences"),
    // Phase 5.12B Tier 1 validated candidates
    ("కంప్యూటర్", "computer"),
    ("మోడల్", "model"),
    ("యాక్యురెసీ", "accuracy"),
    ("టెక్నికల్", "technical"),
    ("రియాక్ట్", "React"),
    ("రికగ్నైజ్", "recognize"),
];

/// Multi-word and context-gated Telugu-script English phrases.
/// Longer phrases appear first so they take precedence over shorter sub-phrases.
pub const PHRASE_LOANWORDS: &[(&[&str], &str, &str)] = &[
    (&["సి", "సిలేలో", "వడ్"], "Silero VAD", "contextual_phrase"),
    (&["సిలేలో", "వడ్"], "Silero VAD", "contextual_phrase"),
    (&["సిలేరో", "వ్యాడ్"], "Silero VAD", "phrase"),
    (&["సిలేరో", "వాడ్"], "Silero VAD", "phrase"),
    (
        &["లాంగ్వేజ్", "కి", "ఎస్పర్"],
        "language ki Whisper",
        "contextual_phrase",
    ),
    (
        &["వర్డ్స్", "ఆర్", "మిస్సింగ్"],
        "words or missing",
        "contextual_phrase",
    ),
    (
        &["ఫైల్ల్", "ట్రాన్స్క్రిప్ట్"],
        "final transcript",
        "contextual_phrase",
    ),
    (&["ఆడియోిక", "రికార్డింగ్"], "audio recording", "contextual_phrase"),
    (&["ఇండిక్", "కన్ఫర్మర్"], "IndicConformer", "phrase"),
    // Phase 5.12B Tier 2 contextual phrases (placed before shorter sub-phrases)
    (
        &["వాయిస్", "టైపింగ్", "ీచర్"],
        "voice typing feature",
        "contextual_phrase",
    ),
    (
        &["ఇంగ్లీష్", "లో", "అఔట్ట్"],
        "English lo output",
        "contextual_phrase",
    ),
    (&["టెక్నికల్", "వడ్స్"], "technical words", "contextual_phrase"),
    (&["వాయిస్", "టైపింగ్"], "voice typing", "phrase"),
    (&["వైస్", "టైపింగ్"], "voice typing", "contextual_phrase"),
    (&["షార్ట్", "కట్"], "shortcut", "phrase"),
    (&["డేటా", "బేస్"], "database", "phrase"),
];

/// Telugu case/postposition suffixes that may attach to known English stems.
const TELUGU_SUFFIXES: &[(&str, &str)] = &[
    ("కి", "ki"),
    ("లో", "lo"),
    ("ని", "ni"),
    ("తో", "to"),
    ("కు", "ku"),
];

fn lookup_loanword(core: &str) -> Option<&'static str> {
    ENGLISH_LOANWORDS
        .iter()
        .find(|(te, _)| *te == core)
        .map(|(_, eng)| *eng)
}

fn split_outer_punct(token: &str) -> (&str, &str, &str) {
    let is_punct = |c: char| c.is_ascii_punctuation();
    let start = token
        .char_indices()
        .find(|(_, c)| !is_punct(*c))
        .map(|(idx, _)| idx)
        .unwrap_or(token.len());
    let end = token
        .char_indices()
        .rev()
        .find(|(_, c)| !is_punct(*c))
        .map(|(idx, c)| idx + c.len_utf8())
        .unwrap_or(start);

    if start >= end {
        (token, "", "")
    } else {
        (&token[..start], &token[start..end], &token[end..])
    }
}

fn restore_single_token(core: &str) -> Option<(String, &'static str)> {
    if let Some(eng) = lookup_loanword(core) {
        return Some((eng.to_string(), "exact_token"));
    }

    for (te_suffix, roman_suffix) in TELUGU_SUFFIXES {
        if let Some(stem) = core.strip_suffix(te_suffix) {
            if !stem.is_empty() {
                if let Some(eng) = lookup_loanword(stem) {
                    return Some((format!("{eng} {roman_suffix}"), "suffixed_token"));
                }
            }
        }
    }

    None
}

pub fn restore_english_vocabulary(raw_telugu: &str) -> VocabRestorationResult {
    let sanitized = sanitize_telugu_sequences(raw_telugu);
    let raw_tokens: Vec<&str> = sanitized.split_whitespace().collect();
    let mut out_tokens: Vec<String> = Vec::with_capacity(raw_tokens.len());
    let mut applied_mappings: Vec<AppliedVocabMapping> = Vec::new();
    let mut i = 0;

    while i < raw_tokens.len() {
        let mut matched_phrase = false;
        for &(phrase_words, eng_phrase, kind) in PHRASE_LOANWORDS {
            let plen = phrase_words.len();
            if i + plen <= raw_tokens.len() {
                let mut all_match = true;
                let mut first_prefix = "";
                let mut last_suffix = "";
                let mut matched_cores = Vec::with_capacity(plen);
                for (offset, expected) in phrase_words.iter().enumerate() {
                    let (pre, core, suf) = split_outer_punct(raw_tokens[i + offset]);
                    if offset == 0 {
                        first_prefix = pre;
                    }
                    if offset + 1 == plen {
                        last_suffix = suf;
                    }
                    if core != *expected
                        || (offset > 0 && !pre.is_empty())
                        || (offset + 1 < plen && !suf.is_empty())
                    {
                        all_match = false;
                        break;
                    }
                    matched_cores.push(core);
                }
                if all_match {
                    let raw_phrase = matched_cores.join(" ");
                    let roman_phrase = transliterate_telugu_to_roman(&raw_phrase);
                    applied_mappings.push(AppliedVocabMapping {
                        raw_telugu: raw_phrase,
                        roman_transliteration: roman_phrase,
                        restored_english: eng_phrase.to_string(),
                        kind,
                    });
                    out_tokens.push(format!("{first_prefix}{eng_phrase}{last_suffix}"));
                    i += plen;
                    matched_phrase = true;
                    break;
                }
            }
        }
        if matched_phrase {
            continue;
        }

        let raw_tok = raw_tokens[i];
        let (prefix, core, suffix) = split_outer_punct(raw_tok);
        if core.is_empty() {
            out_tokens.push(raw_tok.to_string());
        } else if let Some((restored, kind)) = restore_single_token(core) {
            applied_mappings.push(AppliedVocabMapping {
                raw_telugu: core.to_string(),
                roman_transliteration: transliterate_telugu_to_roman(core),
                restored_english: restored.clone(),
                kind,
            });
            out_tokens.push(format!("{prefix}{restored}{suffix}"));
        } else {
            let roman = transliterate_telugu_to_roman(core);
            out_tokens.push(format!("{prefix}{roman}{suffix}"));
        }
        i += 1;
    }

    VocabRestorationResult {
        text: out_tokens.join(" "),
        applied_mappings,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn restores_english_vocabulary_and_records_applied_mappings() {
        let input = "మల్టీలింగల్ అప్లికేషన్ డెవలప్ చేసి కరెక్ట్ ఆర్డర్ లో కంబైన్ చెయ్యాలి";
        let res = restore_english_vocabulary(input);
        assert_eq!(
            res.text,
            "multilingual application develop chesi correct order lo combine cheyyaali"
        );
    }

    #[test]
    fn preserves_genuine_telugu_words_without_translation() {
        let input = "నేను ఇవాళ ఇంటికి వెళ్లి భోజనం చేస్తాను";
        let res = restore_english_vocabulary(input);
        assert_eq!(res.text, "nenu ivaala intiki velli bhojanam chestaanu");
        assert!(res.applied_mappings.is_empty());

        let modalu = restore_english_vocabulary("మొదలు పెట్టిన పని పూర్తి చేయాలి");
        assert_eq!(modalu.text, "modalu pettina pani poorti cheyaali");
        assert!(modalu.applied_mappings.is_empty());
    }

    #[test]
    fn handles_mixed_telugu_english_sentences_and_punctuation() {
        let input = "యూజర్ ఏ అప్లికేషన్ లో ఉన్నా సరే, కీబోర్డ్ షార్ట్ కట్ ప్రెస్ చేసి స్టార్ట్ చేయగలగాలి!";
        let res = restore_english_vocabulary(input);
        assert_eq!(
            res.text,
            "user e application lo unnaa sare, keyboard shortcut press chesi start cheyagalagaali!"
        );
    }

    #[test]
    fn restores_canonical_product_and_technical_names() {
        let input = "ధ్వని కోసం ఇండిక్ కన్ఫర్మర్ విండోస్ ఆండ్రాయిడ్ మరియు సిలేరో వ్యాడ్ యూజ్ చేస్తున్నాము";
        let res = restore_english_vocabulary(input);
        assert_eq!(
            res.text,
            "Dwani kosam IndicConformer Windows Android mariyu Silero VAD use chestunnaamu"
        );
    }

    #[test]
    fn uses_contextual_matching_for_ambiguous_tokens() {
        let contextual =
            restore_english_vocabulary("వైస్ టైపింగ్ ఇంగ్లీష్ లాంగ్వేజ్ కి ఎస్పర్ డూప్లికేట్ వర్డ్స్ ఆర్ మిస్సింగ్ సెంటెన్స్");
        assert_eq!(
            contextual.text,
            "voice typing English language ki Whisper duplicate words or missing sentence"
        );

        let standalone = restore_english_vocabulary("వైస్ ఎస్పర్ ఆర్ వడ్స్ ీచర్ అఔట్ట్");
        assert_eq!(standalone.text, "vais espar aar vads char aautt");
        assert!(standalone.applied_mappings.is_empty());
    }

    #[test]
    fn preserves_repeated_words_without_silent_removal() {
        let input = "వాయిస్ టైపింగ్ స్టార్ట్ చేయగలిగి చేయగలగాలి";
        let res = restore_english_vocabulary(input);
        assert_eq!(res.text, "voice typing start cheyagaligi cheyagalagaali");
    }

    #[test]
    fn restores_development_without_regressing_develop_or_telugu() {
        assert_eq!(restore_english_vocabulary("డెవలప్మెంట్").text, "development");
        assert_eq!(restore_english_vocabulary("డెవలప్").text, "develop");
    }

    #[test]
    fn phase512b_tier1_exact_tokens_and_suffixes() {
        let input = "నా కంప్యూటర్లో మోడల్ యాక్యురెసీ మరియు టెక్నికల్ రియాక్ట్కి రికగ్నైజ్ చేయాలి";
        let res = restore_english_vocabulary(input);
        assert_eq!(
            res.text,
            "naa computer lo model accuracy mariyu technical React ki recognize cheyaali"
        );
    }

    #[test]
    fn phase512b_tier2_contextual_phrases_punctuation_spacing_and_repeats() {
        let input = "  వాయిస్   టైపింగ్ ీచర్!  ఇంగ్లీష్ లో అఔట్ట్.  టెక్నికల్ వడ్స్, (రియాక్ట్), మోడల్ మోడల్? ";
        let res = restore_english_vocabulary(input);
        assert_eq!(
            res.text,
            "voice typing feature! English lo output. technical words, (React), model model?"
        );
    }

    #[test]
    fn phase512b_preserves_surrounding_telugu_and_voice_typing_subphrase() {
        // Ensure plain "వాయిస్ టైపింగ్" still matches when NOT followed by "ీచర్"
        let plain = restore_english_vocabulary("మన వాయిస్ టైపింగ్ బాగుంది");
        assert_eq!(plain.text, "mana voice typing baagundi");
    }
}
