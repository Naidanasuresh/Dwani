use serde::Serialize;

/// Code-mixed product profiles kept separate from native ASR provider routing.
#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct CodeMixProfile {
    pub id: &'static str,
    pub display_name: &'static str,
    pub base_indic_language: &'static str,
    pub output_script: &'static str,
    pub preserve_indic_words: bool,
    pub prevent_native_script_conversion: bool,
}

pub const CODE_MIX_PROFILES: &[CodeMixProfile] = &[
    CodeMixProfile {
        id: "tenglish",
        display_name: "Tenglish",
        base_indic_language: "Telugu",
        output_script: "Roman",
        preserve_indic_words: true,
        prevent_native_script_conversion: true,
    },
    CodeMixProfile {
        id: "hinglish",
        display_name: "Hinglish",
        base_indic_language: "Hindi",
        output_script: "Roman",
        preserve_indic_words: true,
        prevent_native_script_conversion: true,
    },
    CodeMixProfile {
        id: "tamlish",
        display_name: "Tamlish",
        base_indic_language: "Tamil",
        output_script: "Roman",
        preserve_indic_words: true,
        prevent_native_script_conversion: true,
    },
    CodeMixProfile {
        id: "kanglish",
        display_name: "Kanglish",
        base_indic_language: "Kannada",
        output_script: "Roman",
        preserve_indic_words: true,
        prevent_native_script_conversion: true,
    },
    CodeMixProfile {
        id: "manglish",
        display_name: "Manglish",
        base_indic_language: "Malayalam",
        output_script: "Roman",
        preserve_indic_words: true,
        prevent_native_script_conversion: true,
    },
];

pub fn find_code_mix_profile(mode_code: &str) -> Option<&'static CodeMixProfile> {
    let normalized = mode_code.trim().to_ascii_lowercase();
    CODE_MIX_PROFILES
        .iter()
        .find(|p| p.id == normalized.as_str())
}
