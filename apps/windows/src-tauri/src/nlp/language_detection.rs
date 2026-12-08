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
        ("en-US" | "en-GB", DetectedScript::Latin) => {
            ("English".to_string(), DetectionCertainty::Certain)
        }
        ("te-IN", DetectedScript::Telugu) => ("Telugu".to_string(), DetectionCertainty::Certain),
        ("hi-IN", DetectedScript::Devanagari) => ("Hindi".to_string(), DetectionCertainty::Certain),
        ("kn-IN", DetectedScript::Kannada) => ("Kannada".to_string(), DetectionCertainty::Certain),
        ("ta-IN", DetectedScript::Tamil) => ("Tamil".to_string(), DetectionCertainty::Certain),
        ("ml-IN", DetectedScript::Malayalam) => ("Malayalam".to_string(), DetectionCertainty::Certain),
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
