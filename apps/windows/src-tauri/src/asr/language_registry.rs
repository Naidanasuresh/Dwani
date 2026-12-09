use super::provider::{ProviderId, SttError, SttErrorCode};

pub const DEFAULT_AUTO_DETECT_MIN_PROB: f32 = 0.60;

pub const MY_LANGUAGES_SUPPORTED_CODES: [&str; 6] = [
    "en-US", "te-IN", "hi-IN", "kn-IN", "ta-IN", "ml-IN",
];

pub const DEFAULT_MY_LANGUAGES: [&str; 3] = ["en-US", "te-IN", "hi-IN"];

pub fn canonical_my_language_code(raw: &str) -> Option<&'static str> {
    let trimmed = raw.trim();
    match trimmed.to_ascii_lowercase().as_str() {
        "en" | "en-us" => Some("en-US"),
        "te" | "te-in" => Some("te-IN"),
        "hi" | "hi-in" => Some("hi-IN"),
        "kn" | "kn-in" => Some("kn-IN"),
        "ta" | "ta-in" => Some("ta-IN"),
        "ml" | "ml-in" => Some("ml-IN"),
        _ => None,
    }
}

pub fn normalize_preferred_languages(codes: &[String]) -> Result<Vec<&'static str>, SttError> {
    if codes.is_empty() {
        return Err(SttError::new(
            SttErrorCode::UnsupportedLanguage,
            "Select at least one language in My Languages.",
        ));
    }
    let mut normalized = Vec::new();
    for raw in codes {
        let Some(canonical) = canonical_my_language_code(raw) else {
            return Err(SttError::new(
                SttErrorCode::UnsupportedLanguage,
                format!("Unsupported language code '{}' in My Languages.", raw.trim()),
            ));
        };
        if !normalized.contains(&canonical) {
            normalized.push(canonical);
        }
    }
    Ok(normalized)
}

pub fn is_auto_detect_mode(language: Option<&str>) -> bool {
    matches!(
        language.map(str::trim),
        Some(val) if val.eq_ignore_ascii_case("auto")
    )
}

pub fn resolve_auto_detect_min_prob() -> f32 {
    std::env::var("DWANI_AUTO_DETECT_MIN_PROB")
        .ok()
        .and_then(|v| v.trim().parse::<f32>().ok())
        .filter(|p| (0.05..=0.99).contains(p))
        .unwrap_or(DEFAULT_AUTO_DETECT_MIN_PROB)
}

pub fn resolve_language_config_from_detected(
    detected_code: &str,
    probability: f32,
    min_probability: f32,
) -> Result<LanguageConfig, SttError> {
    let code = detected_code.trim().to_ascii_lowercase();
    if probability < min_probability {
        return Err(SttError::new(
            SttErrorCode::UnsupportedLanguage,
            format!(
                "Uncertain spoken language detected ('{}' at {:.0}% confidence). Please select a language manually or speak longer.",
                code,
                probability * 100.0
            ),
        ));
    }

    match code.as_str() {
        "en" => Ok(resolve_language_config(Some("en-US"))),
        "te" => Ok(resolve_language_config(Some("te-IN"))),
        "hi" => Ok(resolve_language_config(Some("hi-IN"))),
        "kn" => Ok(resolve_language_config(Some("kn-IN"))),
        "ta" => Ok(resolve_language_config(Some("ta-IN"))),
        "ml" => Ok(resolve_language_config(Some("ml-IN"))),
        other => Err(SttError::new(
            SttErrorCode::UnsupportedLanguage,
            format!(
                "Detected language '{}' ({:.0}% confidence) is not supported for automatic routing. Please select a language manually.",
                other,
                probability * 100.0
            ),
        )),
    }
}

pub fn resolve_language_config_from_detected_with_preferences(
    detected_code: &str,
    probability: f32,
    min_probability: f32,
    preferred_languages: Option<&[&'static str]>,
) -> Result<LanguageConfig, SttError> {
    let cfg = resolve_language_config_from_detected(detected_code, probability, min_probability)?;
    if let Some(allowed) = preferred_languages {
        if !allowed.is_empty() && !allowed.contains(&cfg.mode_code) {
            return Err(SttError::new(
                SttErrorCode::UnsupportedLanguage,
                format!(
                    "Detected {} ({:.0}% confidence), which is not in your My Languages selection. Enable it in Settings or select a language manually.",
                    cfg.selected_label,
                    probability * 100.0
                ),
            ));
        }
    }
    Ok(cfg)
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct LanguageConfig {
    pub mode_code: &'static str,
    pub selected_label: &'static str,
    pub provider: ProviderId,
    pub asr_lang: &'static str,
    pub prompt: Option<&'static str>,
}

pub const TENGLISH_PROMPT: &str = "Nenu Dwani application build chestunnanu. Telugu and English support kavali. Eroju meeting undi, repu demo cheddam.";

pub const HINGLISH_PROMPT: &str =
    "Main Dwani app test kar raha hoon. Aaj meeting hai, kal demo karenge.";

pub const TAMLISH_PROMPT: &str =
    "Naan Dwani app use pannuren. Tamil and English support venum. Inniku meeting irukku.";

pub const KANGLISH_PROMPT: &str =
    "Naanu Dwani app test maadtiddini. Kannada and English support beku. Ivattu meeting ide.";

pub const MANGLISH_PROMPT: &str =
    "Njan Dwani app test cheyyukayaanu. Malayalam and English support venam. Innu meeting undu.";

pub fn resolve_language_config(language: Option<&str>) -> LanguageConfig {
    match language.unwrap_or("en-US") {
        "en" | "en-US" => LanguageConfig {
            mode_code: "en-US",
            selected_label: "English (US)",
            provider: ProviderId::Whisper,
            asr_lang: "en",
            prompt: None,
        },
        "en-GB" => LanguageConfig {
            mode_code: "en-GB",
            selected_label: "English (UK)",
            provider: ProviderId::Whisper,
            asr_lang: "en",
            prompt: None,
        },
        "te" | "te-IN" => LanguageConfig {
            mode_code: "te-IN",
            selected_label: "Telugu",
            provider: ProviderId::IndicConformer,
            asr_lang: "te",
            prompt: None,
        },
        "hi" | "hi-IN" => LanguageConfig {
            mode_code: "hi-IN",
            selected_label: "Hindi",
            provider: ProviderId::IndicConformer,
            asr_lang: "hi",
            prompt: None,
        },
        "kn" | "kn-IN" => LanguageConfig {
            mode_code: "kn-IN",
            selected_label: "Kannada",
            provider: ProviderId::IndicConformer,
            asr_lang: "kn",
            prompt: None,
        },
        "ta" | "ta-IN" => LanguageConfig {
            mode_code: "ta-IN",
            selected_label: "Tamil",
            provider: ProviderId::IndicConformer,
            asr_lang: "ta",
            prompt: None,
        },
        "ml" | "ml-IN" => LanguageConfig {
            mode_code: "ml-IN",
            selected_label: "Malayalam",
            provider: ProviderId::IndicConformer,
            asr_lang: "ml",
            prompt: None,
        },
        "tenglish" => LanguageConfig {
            mode_code: "tenglish",
            selected_label: "Tenglish",
            provider: ProviderId::Sarvam,
            asr_lang: "te-IN",
            prompt: None,
        },
        "hinglish" => LanguageConfig {
            mode_code: "hinglish",
            selected_label: "Hinglish",
            provider: ProviderId::Sarvam,
            asr_lang: "hi-IN",
            prompt: None,
        },
        "tamlish" => LanguageConfig {
            mode_code: "tamlish",
            selected_label: "Tanglish",
            provider: ProviderId::Sarvam,
            asr_lang: "ta-IN",
            prompt: None,
        },
        "kanglish" => LanguageConfig {
            mode_code: "kanglish",
            selected_label: "Kanglish",
            provider: ProviderId::Sarvam,
            asr_lang: "kn-IN",
            prompt: None,
        },
        "manglish" => LanguageConfig {
            mode_code: "manglish",
            selected_label: "Manglish",
            provider: ProviderId::Sarvam,
            asr_lang: "ml-IN",
            prompt: None,
        },
        _ => LanguageConfig {
            mode_code: "en-US",
            selected_label: "English (US)",
            provider: ProviderId::Whisper,
            asr_lang: "en",
            prompt: None,
        },
    }
}

pub fn whisper_fallback_config_for_code_mixed(mode_code: &str) -> Option<LanguageConfig> {
    match mode_code.trim().to_ascii_lowercase().as_str() {
        "tenglish" => Some(LanguageConfig {
            mode_code: "tenglish",
            selected_label: "Tenglish",
            provider: ProviderId::Whisper,
            asr_lang: "en",
            prompt: Some(TENGLISH_PROMPT),
        }),
        "hinglish" => Some(LanguageConfig {
            mode_code: "hinglish",
            selected_label: "Hinglish",
            provider: ProviderId::Whisper,
            asr_lang: "en",
            prompt: Some(HINGLISH_PROMPT),
        }),
        "tamlish" => Some(LanguageConfig {
            mode_code: "tamlish",
            selected_label: "Tanglish",
            provider: ProviderId::Whisper,
            asr_lang: "en",
            prompt: Some(TAMLISH_PROMPT),
        }),
        "kanglish" => Some(LanguageConfig {
            mode_code: "kanglish",
            selected_label: "Kanglish",
            provider: ProviderId::Whisper,
            asr_lang: "en",
            prompt: Some(KANGLISH_PROMPT),
        }),
        "manglish" => Some(LanguageConfig {
            mode_code: "manglish",
            selected_label: "Manglish",
            provider: ProviderId::Whisper,
            asr_lang: "en",
            prompt: Some(MANGLISH_PROMPT),
        }),
        _ => None,
    }
}

pub fn resolve_language_config_with_flag(
    language: Option<&str>,
    tenglish_indic_enabled: bool,
) -> LanguageConfig {
    resolve_language_config_with_all_flags(language, tenglish_indic_enabled, false, false)
}

pub fn resolve_language_config_with_flags(
    language: Option<&str>,
    tenglish_indic_enabled: bool,
    sarvam_tenglish_enabled: bool,
) -> LanguageConfig {
    resolve_language_config_with_all_flags(
        language,
        tenglish_indic_enabled,
        sarvam_tenglish_enabled,
        false,
    )
}

pub fn resolve_language_config_with_all_flags(
    language: Option<&str>,
    tenglish_indic_enabled: bool,
    sarvam_tenglish_enabled: bool,
    sarvam_enabled: bool,
) -> LanguageConfig {
    match language.unwrap_or("en-US") {
        "en" | "en-US" => LanguageConfig {
            mode_code: "en-US",
            selected_label: "English (US)",
            provider: ProviderId::Whisper,
            asr_lang: "en",
            prompt: None,
        },
        "en-GB" => LanguageConfig {
            mode_code: "en-GB",
            selected_label: "English (UK)",
            provider: ProviderId::Whisper,
            asr_lang: "en",
            prompt: None,
        },
        "te" | "te-IN" => LanguageConfig {
            mode_code: "te-IN",
            selected_label: "Telugu",
            provider: ProviderId::IndicConformer,
            asr_lang: "te",
            prompt: None,
        },
        "hi" | "hi-IN" => LanguageConfig {
            mode_code: "hi-IN",
            selected_label: "Hindi",
            provider: ProviderId::IndicConformer,
            asr_lang: "hi",
            prompt: None,
        },
        "kn" | "kn-IN" => LanguageConfig {
            mode_code: "kn-IN",
            selected_label: "Kannada",
            provider: ProviderId::IndicConformer,
            asr_lang: "kn",
            prompt: None,
        },
        "ta" | "ta-IN" => LanguageConfig {
            mode_code: "ta-IN",
            selected_label: "Tamil",
            provider: ProviderId::IndicConformer,
            asr_lang: "ta",
            prompt: None,
        },
        "ml" | "ml-IN" => LanguageConfig {
            mode_code: "ml-IN",
            selected_label: "Malayalam",
            provider: ProviderId::IndicConformer,
            asr_lang: "ml",
            prompt: None,
        },
        "tenglish" => {
            if sarvam_enabled {
                LanguageConfig {
                    mode_code: "tenglish",
                    selected_label: "Tenglish",
                    provider: ProviderId::Sarvam,
                    asr_lang: "te-IN",
                    prompt: None,
                }
            } else if sarvam_tenglish_enabled {
                LanguageConfig {
                    mode_code: "tenglish",
                    selected_label: "Tenglish",
                    provider: ProviderId::SarvamTenglish,
                    asr_lang: "te-IN",
                    prompt: None,
                }
            } else if tenglish_indic_enabled {
                LanguageConfig {
                    mode_code: "tenglish",
                    selected_label: "Tenglish",
                    provider: ProviderId::IndicConformerTenglish,
                    asr_lang: "te",
                    prompt: None,
                }
            } else {
                LanguageConfig {
                    mode_code: "tenglish",
                    selected_label: "Tenglish",
                    provider: ProviderId::Whisper,
                    asr_lang: "en",
                    prompt: Some(TENGLISH_PROMPT),
                }
            }
        }
        "hinglish" => {
            if sarvam_enabled {
                LanguageConfig {
                    mode_code: "hinglish",
                    selected_label: "Hinglish",
                    provider: ProviderId::Sarvam,
                    asr_lang: "hi-IN",
                    prompt: None,
                }
            } else {
                LanguageConfig {
                    mode_code: "hinglish",
                    selected_label: "Hinglish",
                    provider: ProviderId::Whisper,
                    asr_lang: "en",
                    prompt: Some(HINGLISH_PROMPT),
                }
            }
        }
        "tamlish" => {
            if sarvam_enabled {
                LanguageConfig {
                    mode_code: "tamlish",
                    selected_label: "Tanglish",
                    provider: ProviderId::Sarvam,
                    asr_lang: "ta-IN",
                    prompt: None,
                }
            } else {
                LanguageConfig {
                    mode_code: "tamlish",
                    selected_label: "Tanglish",
                    provider: ProviderId::Whisper,
                    asr_lang: "en",
                    prompt: Some(TAMLISH_PROMPT),
                }
            }
        }
        "kanglish" => {
            if sarvam_enabled {
                LanguageConfig {
                    mode_code: "kanglish",
                    selected_label: "Kanglish",
                    provider: ProviderId::Sarvam,
                    asr_lang: "kn-IN",
                    prompt: None,
                }
            } else {
                LanguageConfig {
                    mode_code: "kanglish",
                    selected_label: "Kanglish",
                    provider: ProviderId::Whisper,
                    asr_lang: "en",
                    prompt: Some(KANGLISH_PROMPT),
                }
            }
        }
        "manglish" => {
            if sarvam_enabled {
                LanguageConfig {
                    mode_code: "manglish",
                    selected_label: "Manglish",
                    provider: ProviderId::Sarvam,
                    asr_lang: "ml-IN",
                    prompt: None,
                }
            } else {
                LanguageConfig {
                    mode_code: "manglish",
                    selected_label: "Manglish",
                    provider: ProviderId::Whisper,
                    asr_lang: "en",
                    prompt: Some(MANGLISH_PROMPT),
                }
            }
        }
        _ => LanguageConfig {
            mode_code: "en-US",
            selected_label: "English (US)",
            provider: ProviderId::Whisper,
            asr_lang: "en",
            prompt: None,
        },
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn routes_english_to_whisper_without_prompt() {
        let us = resolve_language_config(Some("en-US"));
        assert_eq!(us.provider, ProviderId::Whisper);
        assert_eq!(us.asr_lang, "en");
        assert_eq!(us.prompt, None);
        assert_eq!(us.selected_label, "English (US)");

        let uk = resolve_language_config(Some("en-GB"));
        assert_eq!(uk.provider, ProviderId::Whisper);
        assert_eq!(uk.asr_lang, "en");
        assert_eq!(uk.prompt, None);
        assert_eq!(uk.selected_label, "English (UK)");
    }

    #[test]
    fn routes_telugu_to_indic_conformer() {
        let te = resolve_language_config(Some("te-IN"));
        assert_eq!(te.provider, ProviderId::IndicConformer);
        assert_eq!(te.asr_lang, "te");
        assert_eq!(te.prompt, None);
        assert_eq!(te.selected_label, "Telugu");
    }

    #[test]
    fn routes_tenglish_and_hinglish_to_whisper_with_roman_prompts() {
        let tenglish = resolve_language_config_with_flag(Some("tenglish"), false);
        assert_eq!(tenglish.provider, ProviderId::Whisper);
        assert_eq!(tenglish.asr_lang, "en");
        assert_eq!(tenglish.prompt, Some(TENGLISH_PROMPT));
        assert_eq!(tenglish.selected_label, "Tenglish");

        let hinglish = resolve_language_config_with_flag(Some("hinglish"), true);
        assert_eq!(hinglish.provider, ProviderId::Whisper);
        assert_eq!(hinglish.asr_lang, "en");
        assert_eq!(hinglish.prompt, Some(HINGLISH_PROMPT));
        assert_eq!(hinglish.selected_label, "Hinglish");
    }

    #[test]
    fn routes_tenglish_to_indic_conformer_when_feature_flag_enabled() {
        let tenglish = resolve_language_config_with_flag(Some("tenglish"), true);
        assert_eq!(tenglish.provider, ProviderId::IndicConformerTenglish);
        assert_eq!(tenglish.asr_lang, "te");
        assert_eq!(tenglish.prompt, None);
        assert_eq!(tenglish.selected_label, "Tenglish");

        // Ensure Telugu, English, and Hinglish remain unchanged when flag is enabled.
        assert_eq!(
            resolve_language_config_with_flag(Some("te-IN"), true).provider,
            ProviderId::IndicConformer
        );
        assert_eq!(
            resolve_language_config_with_flag(Some("en-US"), true).provider,
            ProviderId::Whisper
        );
        assert_eq!(
            resolve_language_config_with_flag(Some("hinglish"), true).provider,
            ProviderId::Whisper
        );
    }

    #[test]
    fn auto_detect_routes_confident_languages_and_rejects_low_confidence() {
        assert!(is_auto_detect_mode(Some("auto")));
        assert!(!is_auto_detect_mode(Some("te-IN")));

        for (code, expected_provider, expected_label) in [
            ("te", ProviderId::IndicConformer, "Telugu"),
            ("hi", ProviderId::IndicConformer, "Hindi"),
            ("kn", ProviderId::IndicConformer, "Kannada"),
            ("ta", ProviderId::IndicConformer, "Tamil"),
            ("ml", ProviderId::IndicConformer, "Malayalam"),
            ("en", ProviderId::Whisper, "English (US)"),
        ] {
            let cfg = resolve_language_config_from_detected(code, 0.90, 0.60)
                .expect("confident detection must route");
            assert_eq!(cfg.provider, expected_provider);
            assert_eq!(cfg.selected_label, expected_label);
        }

        let low = resolve_language_config_from_detected("hi", 0.48, 0.60)
            .expect_err("low confidence must not silently pick a language");
        assert_eq!(low.code, SttErrorCode::UnsupportedLanguage);

        let unsupported = resolve_language_config_from_detected("fr", 0.95, 0.60)
            .expect_err("unsupported language must fail clearly");
        assert_eq!(unsupported.code, SttErrorCode::UnsupportedLanguage);
    }

    #[test]
    fn routes_all_five_indic_languages_to_indic_conformer_without_whisper_fallback() {
        for (mode, expected_lang, expected_label) in [
            ("te-IN", "te", "Telugu"),
            ("hi-IN", "hi", "Hindi"),
            ("kn-IN", "kn", "Kannada"),
            ("ta-IN", "ta", "Tamil"),
            ("ml-IN", "ml", "Malayalam"),
        ] {
            let cfg = resolve_language_config(Some(mode));
            assert_eq!(cfg.provider, ProviderId::IndicConformer, "mode={mode}");
            assert_eq!(cfg.asr_lang, expected_lang, "mode={mode}");
            assert_eq!(cfg.selected_label, expected_label, "mode={mode}");
            assert_eq!(cfg.prompt, None, "mode={mode}");
        }
    }

    #[test]
    fn routes_tenglish_to_sarvam_only_when_sarvam_flag_enabled() {
        let sarvam = resolve_language_config_with_flags(Some("tenglish"), true, true);
        assert_eq!(sarvam.provider, ProviderId::SarvamTenglish);
        assert_eq!(sarvam.asr_lang, "te-IN");
        assert_eq!(sarvam.prompt, None);

        // Non-tenglish modes must not route to Sarvam even when flag is set.
        assert_eq!(
            resolve_language_config_with_flags(Some("te-IN"), true, true).provider,
            ProviderId::IndicConformer
        );
        assert_eq!(
            resolve_language_config_with_flags(Some("en-US"), true, true).provider,
            ProviderId::Whisper
        );
    }

    #[test]
    fn routes_all_five_code_mixed_modes_to_sarvam_when_general_flag_enabled() {
        let cases = [
            ("tenglish", "te-IN", "Tenglish"),
            ("hinglish", "hi-IN", "Hinglish"),
            ("tamlish", "ta-IN", "Tanglish"),
            ("kanglish", "kn-IN", "Kanglish"),
            ("manglish", "ml-IN", "Manglish"),
        ];
        for (mode, expected_lang, expected_label) in cases {
            let cfg = resolve_language_config_with_all_flags(Some(mode), true, false, true);
            assert_eq!(cfg.provider, ProviderId::Sarvam);
            assert_eq!(cfg.asr_lang, expected_lang);
            assert_eq!(cfg.selected_label, expected_label);
            assert_eq!(cfg.prompt, None);
        }

        // English and native Telugu must remain unaffected when Sarvam is enabled.
        assert_eq!(
            resolve_language_config_with_all_flags(Some("en-US"), true, false, true).provider,
            ProviderId::Whisper
        );
        assert_eq!(
            resolve_language_config_with_all_flags(Some("te-IN"), true, false, true).provider,
            ProviderId::IndicConformer
        );

        // Offline fallback when Sarvam is disabled:
        assert_eq!(
            resolve_language_config_with_all_flags(Some("tenglish"), true, false, false).provider,
            ProviderId::IndicConformerTenglish
        );
        assert_eq!(
            resolve_language_config_with_all_flags(Some("manglish"), true, false, false).provider,
            ProviderId::Whisper
        );
    }

    #[test]
    fn validates_my_languages_and_rejects_empty_or_invalid_codes() {
        let empty = normalize_preferred_languages(&[]);
        assert!(empty.is_err());

        let invalid = normalize_preferred_languages(&["tenglish".to_string()]);
        assert!(invalid.is_err());

        let valid = normalize_preferred_languages(&[
            "en".to_string(),
            "te-IN".to_string(),
            "te-IN".to_string(),
            "hi-in".to_string(),
        ])
        .expect("valid preferred languages");
        assert_eq!(valid, vec!["en-US", "te-IN", "hi-IN"]);
    }

    #[test]
    fn auto_detect_respects_my_languages_selection_and_rejects_mismatch() {
        let allowed = vec!["en-US", "te-IN"];
        let te = resolve_language_config_from_detected_with_preferences(
            "te",
            0.92,
            0.60,
            Some(&allowed),
        )
        .expect("Telugu in My Languages should route");
        assert_eq!(te.provider, ProviderId::IndicConformer);
        assert_eq!(te.asr_lang, "te");

        let en = resolve_language_config_from_detected_with_preferences(
            "en",
            0.88,
            0.60,
            Some(&allowed),
        )
        .expect("English in My Languages should route");
        assert_eq!(en.provider, ProviderId::Whisper);

        let mismatch = resolve_language_config_from_detected_with_preferences(
            "hi",
            0.85,
            0.60,
            Some(&allowed),
        );
        assert!(mismatch.is_err());
        assert!(mismatch.unwrap_err().message.contains("not in your My Languages"));
    }
}
