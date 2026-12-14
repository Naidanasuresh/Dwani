use serde::Serialize;

use super::script_detection::{DetectedScript, ScriptAnalysis, analyze_script};

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum DetectionCertainty {
    Certain,
    Uncertain,
}

#[derive(Debug, Clone, PartialEq, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct LanguageDetection {
    pub detected_language: String,
    pub certainty: DetectionCertainty,
    pub script_analysis: ScriptAnalysis,
}

/// Detect Romanized Indian code-mixed speech using multiple distinct linguistic markers
/// (pronouns, postpositions, verbs, and question words) rather than Latin script alone.
pub fn detect_romanized_code_mix(text: &str) -> Option<&'static str> {
    let tokens: Vec<String> = text
        .split(|c: char| !c.is_alphanumeric())
        .filter(|t| !t.is_empty())
        .map(|t| t.to_ascii_lowercase())
        .collect();
    if tokens.is_empty() {
        return None;
    }

    const TENGLISH_STRONG: &[&str] = &[
        "nenu", "nuvvu", "memu", "meeku", "naaku", "naku", "repu", "ivala", "ninna",
        "velthanu", "velthunnanu", "vellanu", "vellali", "chesthanu", "chesanu", "cheyyali",
        "cheppu", "ayyaka", "ayindi", "undi", "ledhu", "ledu", "kadha", "kadu",
        "enduku", "ekkada", "ippudu", "appudu", "tarvata", "kosam", "gurinchi", "nundi",
    ];
    const TENGLISH_SUPPORT: &[&str] = &["ki", "lo", "ni", "tho", "ela", "kani", "ga"];

    const HINGLISH_STRONG: &[&str] = &[
        "kal", "aaj", "subah", "karunga", "jaunga", "bhejo", "karo", "nahi",
        "hain", "raha", "rahi", "kya", "kyun", "kaise", "jaakar", "aap", "hum",
    ];
    const HINGLISH_SUPPORT: &[&str] = &["main", "mein", "hai", "ko", "ka", "ke", "ki", "se"];

    const TANGLISH_STRONG: &[&str] = &[
        "naan", "naalai", "epdi", "irukku", "illa", "poven", "pannu", "sollu", "konjam", "romba",
    ];
    const KANGLISH_STRONG: &[&str] = &[
        "naanu", "naale", "hegiddiya", "hoguttene", "maadu", "heli", "tumba", "beligge",
    ];
    const MALAYAMISH_STRONG: &[&str] = &[
        "njan", "naale", "sughamano", "pokum", "cheyyum", "parayu", "valare", "ravile",
    ];

    let count_hits = |list: &[&str]| -> usize {
        let mut seen = std::collections::HashSet::new();
        for tok in &tokens {
            if list.contains(&tok.as_str()) {
                seen.insert(tok.as_str());
            }
        }
        seen.len()
    };

    let te_strong = count_hits(TENGLISH_STRONG);
    let te_support = count_hits(TENGLISH_SUPPORT);
    if te_strong >= 2 || (te_strong >= 1 && te_support >= 1) {
        return Some("Tenglish");
    }

    let hi_strong = count_hits(HINGLISH_STRONG);
    let hi_support = count_hits(HINGLISH_SUPPORT);
    if hi_strong >= 2 || (hi_strong >= 1 && hi_support >= 1) {
        return Some("Hinglish");
    }

    if count_hits(TANGLISH_STRONG) >= 2 {
        return Some("Tanglish");
    }
    if count_hits(KANGLISH_STRONG) >= 2 {
        return Some("Kanglish");
    }
    if count_hits(MALAYAMISH_STRONG) >= 2 {
        return Some("Malayamish");
    }

    None
}

pub fn detect_language(
    text: &str,
    selected_mode: &str,
    asr_detected_language: &str,
) -> LanguageDetection {
    let script = analyze_script(text);

    if script.primary_script == DetectedScript::Unknown || script.has_mixed_scripts {
        return LanguageDetection {
            detected_language: if asr_detected_language != "unknown" {
                asr_detected_language.to_string()
            } else {
                selected_mode.to_string()
            },
            certainty: DetectionCertainty::Uncertain,
            script_analysis: script,
        };
    }

    let (detected, certainty) = match (selected_mode, script.primary_script) {
        ("tenglish", DetectedScript::Latin) => {
            ("Tenglish".to_string(), DetectionCertainty::Certain)
        }
        ("hinglish", DetectedScript::Latin) => {
            ("Hinglish".to_string(), DetectionCertainty::Certain)
        }
        ("tamlish", DetectedScript::Latin) => ("Tamlish".to_string(), DetectionCertainty::Certain),
        ("kanglish", DetectedScript::Latin) => {
            ("Kanglish".to_string(), DetectionCertainty::Certain)
        }
        ("manglish", DetectedScript::Latin) => {
            ("Manglish".to_string(), DetectionCertainty::Certain)
        }
        ("en-US" | "en-GB" | "auto", DetectedScript::Latin) => {
            if let Some(code_mix) = detect_romanized_code_mix(text) {
                (code_mix.to_string(), DetectionCertainty::Certain)
            } else if selected_mode != "auto" || asr_detected_language.eq_ignore_ascii_case("en") {
                ("English".to_string(), DetectionCertainty::Certain)
            } else {
                (
                    if asr_detected_language != "unknown" {
                        asr_detected_language.to_string()
                    } else {
                        "English".to_string()
                    },
                    DetectionCertainty::Uncertain,
                )
            }
        }
        ("te-IN", DetectedScript::Telugu) => ("Telugu".to_string(), DetectionCertainty::Certain),
        ("hi-IN", DetectedScript::Devanagari) => ("Hindi".to_string(), DetectionCertainty::Certain),
        ("kn-IN", DetectedScript::Kannada) => ("Kannada".to_string(), DetectionCertainty::Certain),
        ("ta-IN", DetectedScript::Tamil) => ("Tamil".to_string(), DetectionCertainty::Certain),
        ("ml-IN", DetectedScript::Malayalam) => ("Malayalam".to_string(), DetectionCertainty::Certain),
        _ => (
            if asr_detected_language != "unknown" {
                asr_detected_language.to_string()
            } else {
                "unknown".to_string()
            },
            DetectionCertainty::Uncertain,
        ),
    };

    LanguageDetection {
        detected_language: detected,
        certainty,
        script_analysis: script,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn tenglish_is_not_classified_as_english_under_auto_or_english_mode() {
        let auto_det = detect_language("Nenu repu college ki velthanu", "auto", "en");
        assert_eq!(auto_det.detected_language, "Tenglish");
        assert_eq!(auto_det.certainty, DetectionCertainty::Certain);

        let en_det = detect_language("Meeting ayyaka call chesthanu", "en-US", "en");
        assert_eq!(en_det.detected_language, "Tenglish");

        let ordinary_en = detect_language("I will go to college tomorrow", "auto", "en");
        assert_eq!(ordinary_en.detected_language, "English");

        let ml_det = detect_language("ഞാൻ നാളെ ഓഫീസിൽ പോകും", "ml-IN", "ml");
        assert_eq!(ml_det.detected_language, "Malayalam");
        assert_eq!(ml_det.certainty, DetectionCertainty::Certain);
    }
}
