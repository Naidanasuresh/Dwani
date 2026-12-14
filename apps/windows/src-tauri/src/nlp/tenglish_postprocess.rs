/// Deterministic, offline Roman-script Tenglish post-processing.
///
/// Normalizes attached Telugu case/postposition suffixes on allowlisted English
/// stems (e.g. `movieku` -> `movie ku`, `cinemaki` -> `cinema ki`) and
/// canonicalizes protected technical terms without translating Telugu, mutating
/// native Telugu/English words, or altering `th`/`ki`/`ku` spellings.

const TELUGU_ROMAN_SUFFIXES: &[&str] = &["tho", "ki", "ku", "lo", "ni", "nu", "to"];

/// English stems that may take an attached Telugu postposition in Romanized Tenglish.
/// Values hold the canonical casing to emit when split or matched standalone.
const ENGLISH_STEM_ALLOWLIST: &[(&str, &str)] = &[
    ("account", "account"),
    ("android", "Android"),
    ("api", "API"),
    ("application", "application"),
    ("audio", "audio"),
    ("backend", "backend"),
    ("branch", "branch"),
    ("cache", "cache"),
    ("cinema", "cinema"),
    ("client", "client"),
    ("college", "college"),
    ("company", "company"),
    ("computer", "computer"),
    ("container", "container"),
    ("database", "database"),
    ("demo", "demo"),
    ("developer", "developer"),
    ("docker", "Docker"),
    ("document", "document"),
    ("dwani", "Dwani"),
    ("email", "email"),
    ("endpoint", "endpoint"),
    ("engineer", "engineer"),
    ("english", "English"),
    ("exam", "exam"),
    ("feature", "feature"),
    ("file", "file"),
    ("folder", "folder"),
    ("frontend", "frontend"),
    ("indicconformer", "IndicConformer"),
    ("interview", "interview"),
    ("keyboard", "keyboard"),
    ("laptop", "laptop"),
    ("manager", "manager"),
    ("meeting", "meeting"),
    ("mobile", "mobile"),
    ("model", "model"),
    ("morning", "morning"),
    ("movie", "movie"),
    ("office", "office"),
    ("payment", "payment"),
    ("phone", "phone"),
    ("pipeline", "pipeline"),
    ("platform", "platform"),
    ("project", "project"),
    ("react", "React"),
    ("recording", "recording"),
    ("report", "report"),
    ("rust", "Rust"),
    ("school", "school"),
    ("script", "script"),
    ("segment", "segment"),
    ("server", "server"),
    ("shortcut", "shortcut"),
    ("silero", "Silero"),
    ("slides", "slides"),
    ("software", "software"),
    ("sprint", "sprint"),
    ("staging", "staging"),
    ("startup", "startup"),
    ("tauri", "Tauri"),
    ("team", "team"),
    ("telugu", "Telugu"),
    ("testing", "testing"),
    ("ticket", "ticket"),
    ("today", "today"),
    ("token", "token"),
    ("tomorrow", "tomorrow"),
    ("transcript", "transcript"),
    ("user", "user"),
    ("vad", "VAD"),
    ("voice", "voice"),
    ("weekend", "weekend"),
    ("whisper", "Whisper"),
    ("windows", "Windows"),
    ("work", "work"),
    ("yesterday", "yesterday"),
];

/// Native English words ending in `-ki`, `-ku`, `-lo`, `-ni`, `-nu`, `-to`, `-tho`
/// that must never be split.
const PROTECTED_ENGLISH_WORDS: &[&str] = &[
    "apollo", "auto", "bikini", "cello", "crypto", "haiku", "halo", "hello", "into",
    "khaki", "kilo", "martini", "mini", "mosquito", "omni", "onto", "photo", "potato",
    "ski", "solo", "sudoku", "tomato", "video", "wiki", "zucchini",
];

/// Native Telugu Roman words that must never be split or altered.
const PROTECTED_TELUGU_WORDS: &[&str] = &[
    "bhojanam", "chestaanu", "chestunnaanu", "cheyyaali", "gantalaku", "intiki",
    "ippudu", "ivaala", "madhyahnam", "madhyaahnam", "mama", "mana", "nenu",
    "paniki", "podama", "repu", "roju", "snehitulato", "tarvaata", "thini",
    "tini", "veldam", "veldama", "veldhama", "veltaanu", "velthaanu",
];

fn lookup_canonical_stem(stem_lower: &str) -> Option<&'static str> {
    ENGLISH_STEM_ALLOWLIST
        .iter()
        .find(|(k, _)| *k == stem_lower)
        .map(|(_, canonical)| *canonical)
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

fn transform_core(core: &str) -> Option<String> {
    if core.len() < 3 || !core.is_ascii() || !core.chars().all(|c| c.is_ascii_alphabetic()) {
        return None;
    }

    let lower = core.to_ascii_lowercase();

    if PROTECTED_ENGLISH_WORDS.contains(&lower.as_str())
        || PROTECTED_TELUGU_WORDS.contains(&lower.as_str())
    {
        return None;
    }

    // Normalize unambiguous phonetic ASR loanwords without altering genuine Telugu words.
    const PHONETIC_LOANWORD_MAP: &[(&str, &str)] = &[
        ("aaphees", "office"),
        ("aapheesu", "office"),
        ("aapheesuki", "office ki"),
        ("aaphis", "office"),
        ("kaalej", "college"),
        ("kaalejee", "college"),
        ("kaalejeeki", "college ki"),
        ("egjaam", "exam"),
        ("egzam", "exam"),
        ("meeteeng", "meeting"),
        ("lyaaptaap", "laptop"),
        ("praajekt", "project"),
        ("riport", "report"),
        ("skool", "school"),
    ];
    if let Some((_, fixed)) = PHONETIC_LOANWORD_MAP.iter().find(|(src, _)| *src == lower.as_str()) {
        return Some((*fixed).to_string());
    }

    // Canonicalize exact allowlisted technical/product words when standalone.
    if let Some(canonical) = lookup_canonical_stem(&lower) {
        if core != canonical {
            return Some(canonical.to_string());
        }
        return None;
    }

    // Attempt allowlist-gated suffix split only on words >= 4 chars.
    if lower.len() < 4 {
        return None;
    }

    for &suffix in TELUGU_ROMAN_SUFFIXES {
        if let Some(stem) = lower.strip_suffix(suffix) {
            if !stem.is_empty() {
                if let Some(canonical_stem) = lookup_canonical_stem(stem) {
                    return Some(format!("{canonical_stem} {suffix}"));
                }
            }
        }
    }

    None
}

/// Normalizes attached Telugu suffixes on allowlisted English stems and
/// canonicalizes technical terms in Romanized Tenglish while preserving
/// original punctuation, whitespace, already-separated suffixes, and native words.
pub fn normalize_tenglish_roman(input: &str) -> String {
    if input.is_empty() {
        return String::new();
    }

    let mut out = String::with_capacity(input.len() + 8);
    let mut chars = input.char_indices().peekable();

    while let Some(&(start_idx, ch)) = chars.peek() {
        if ch.is_whitespace() {
            let mut end_idx = start_idx + ch.len_utf8();
            chars.next();
            while let Some(&(idx, next_ch)) = chars.peek() {
                if !next_ch.is_whitespace() {
                    break;
                }
                end_idx = idx + next_ch.len_utf8();
                chars.next();
            }
            out.push_str(&input[start_idx..end_idx]);
        } else {
            let mut end_idx = start_idx + ch.len_utf8();
            chars.next();
            while let Some(&(idx, next_ch)) = chars.peek() {
                if next_ch.is_whitespace() {
                    break;
                }
                end_idx = idx + next_ch.len_utf8();
                chars.next();
            }
            let token = &input[start_idx..end_idx];
            let (pre, core, suf) = split_outer_punct(token);
            if let Some(replaced) = transform_core(core) {
                out.push_str(pre);
                out.push_str(&replaced);
                out.push_str(suf);
            } else {
                out.push_str(token);
            }
        }
    }

    out
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn splits_allowlisted_english_stems_with_telugu_suffixes() {
        assert_eq!(
            normalize_tenglish_roman("Hello mama, repu movieku podama?"),
            "Hello mama, repu movie ku podama?"
        );
        assert_eq!(
            normalize_tenglish_roman("Repu madhyahnam biryani thini cinemaki veldhama?"),
            "Repu madhyahnam biryani thini cinema ki veldhama?"
        );
        assert_eq!(
            normalize_tenglish_roman("officelo meetingki vellanu"),
            "office lo meeting ki vellanu"
        );
    }

    #[test]
    fn prevents_english_false_positives() {
        let input = "wiki ski bikini martini zucchini khaki haiku halo hello solo cello kilo apollo auto photo video crypto into onto tomato potato mosquito mini omni";
        assert_eq!(normalize_tenglish_roman(input), input);
    }

    #[test]
    fn prevents_telugu_false_positives_and_preserves_th_ki_ku() {
        let input = "intiki paniki gantalaku snehitulato madhyahnam biryani thini tini veldam veldhama";
        assert_eq!(normalize_tenglish_roman(input), input);
    }

    #[test]
    fn canonicalizes_technical_vocabulary_and_splits_suffixes() {
        assert_eq!(
            normalize_tenglish_roman("react rust tauri api computer model"),
            "React Rust Tauri API computer model"
        );
        assert_eq!(
            normalize_tenglish_roman("reactlo rustki taurilo apiki computerlo modello"),
            "React lo Rust ki Tauri lo API ki computer lo model lo"
        );
    }

    #[test]
    fn preserves_punctuation_whitespace_and_already_separated_suffixes() {
        let input = "  office lo   (movieku),  \"cinemaki\"?  ";
        assert_eq!(
            normalize_tenglish_roman(input),
            "  office lo   (movie ku),  \"cinema ki\"?  "
        );
    }

    #[test]
    fn is_deterministic_and_idempotent() {
        let samples = [
            "Hello mama, repu movieku podama?",
            "Repu madhyahnam biryani thini cinemaki veldhama?",
            "office lo reactlo apiki",
        ];
        for s in samples {
            let once = normalize_tenglish_roman(s);
            let twice = normalize_tenglish_roman(&once);
            assert_eq!(once, twice);
        }
    }

    #[test]
    fn normalizes_unambiguous_phonetic_loanwords_without_dropping_words() {
        assert_eq!(
            normalize_tenglish_roman("nenu repu kaalejeeki veltaanu."),
            "nenu repu college ki veltaanu."
        );
        assert_eq!(
            normalize_tenglish_roman("nenu repu aaphees ki veltaanu."),
            "nenu repu office ki veltaanu."
        );
        assert_eq!(
            normalize_tenglish_roman("naaku repu egjaam undi."),
            "naaku repu exam undi."
        );
        assert_eq!(
            normalize_tenglish_roman("nenu tumaaro aaphees ki veltaanu."),
            "nenu tumaaro office ki veltaanu."
        );
        assert_eq!(
            normalize_tenglish_roman("collegeki schoollo examki"),
            "college ki school lo exam ki"
        );
    }
}
