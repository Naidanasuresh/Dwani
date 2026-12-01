use serde::Serialize;

#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
#[serde(tag = "status", rename_all = "snake_case")]
pub enum TranslationOutcome {
    Translated {
        text: String,
        target_language: String,
        provider: String,
    },
    Unavailable {
        target_language: String,
        reason: String,
    },
}

pub trait TranslationProvider: Send + Sync {
    fn translate(&self, source_text: &str, target_language: &str) -> TranslationOutcome;
}

/// Local development translation provider.
///
/// No cloud translation API is called during local development. Until a local
/// translation model is configured, this returns `TranslationOutcome::Unavailable`
/// rather than fabricating translations or injecting error messages into user text.
#[derive(Default)]
pub struct LocalTranslationProvider;

impl LocalTranslationProvider {
    pub fn new() -> Self {
        Self
    }
}

impl TranslationProvider for LocalTranslationProvider {
    fn translate(&self, _source_text: &str, target_language: &str) -> TranslationOutcome {
        TranslationOutcome::Unavailable {
            target_language: target_language.to_string(),
            reason: format!(
                "Translation to {target_language} is unavailable: no local translation model is configured in this development build."
            ),
        }
    }
}
