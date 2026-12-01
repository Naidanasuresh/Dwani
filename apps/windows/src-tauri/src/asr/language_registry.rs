use super::provider::ProviderId;
use super::tenglish::is_tenglish_indic_enabled;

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

pub fn resolve_language_config(language: Option<&str>) -> LanguageConfig {
    resolve_language_config_with_flag(language, is_tenglish_indic_enabled())
}

pub fn resolve_language_config_with_flag(
    language: Option<&str>,
    tenglish_indic_enabled: bool,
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
            provider: ProviderId::Whisper,
            asr_lang: "hi",
            prompt: None,
        },
        "tenglish" => {
            if tenglish_indic_enabled {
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
        "hinglish" => LanguageConfig {
            mode_code: "hinglish",
            selected_label: "Hinglish",
            provider: ProviderId::Whisper,
            asr_lang: "en",
            prompt: Some(HINGLISH_PROMPT),
        },
        "tamlish" => LanguageConfig {
            mode_code: "tamlish",
            selected_label: "Tamlish",
            provider: ProviderId::Whisper,
            asr_lang: "en",
            prompt: Some(TAMLISH_PROMPT),
        },
        "kanglish" => LanguageConfig {
            mode_code: "kanglish",
            selected_label: "Kanglish",
            provider: ProviderId::Whisper,
            asr_lang: "en",
            prompt: Some(KANGLISH_PROMPT),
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
    fn does_not_route_hindi_to_telugu_indic_conformer() {
        let hi = resolve_language_config(Some("hi-IN"));
        assert_eq!(hi.provider, ProviderId::Whisper);
        assert_eq!(hi.asr_lang, "hi");
    }
}
