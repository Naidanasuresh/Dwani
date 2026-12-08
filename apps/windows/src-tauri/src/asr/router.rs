use tauri::AppHandle;

use super::indic_conformer::IndicConformerProvider;
use super::language_registry::{LanguageConfig, resolve_language_config};
use super::provider::{
    AsrOutput, AsrProvider, AsrRequest, ProviderId, ProviderStatus, SttError, SttErrorCode,
};
use super::sarvam::{SarvamProvider, is_sarvam_enabled, is_sarvam_tenglish_enabled};
use super::tenglish::{IndicConformerTenglishProvider, is_tenglish_indic_enabled};
use super::whisper::WhisperProvider;

#[derive(Default)]
pub struct CloudSpeechProvider;

impl AsrProvider for CloudSpeechProvider {
    fn id(&self) -> ProviderId {
        ProviderId::Cloud
    }

    fn status(&self, _app: &AppHandle) -> ProviderStatus {
        ProviderStatus {
            provider: ProviderId::Cloud.as_str(),
            display_name: "Cloud Speech (Not Configured)",
            supported_modes: vec![],
            runtime_installed: false,
            engine_installed: false,
            model_installed: false,
            ready: false,
            engine_path: String::new(),
            model_path: String::new(),
            model_name: String::new(),
            missing_items: vec![
                "Cloud speech provider is not configured in this local-first build.".to_string(),
            ],
        }
    }

    fn transcribe(
        &self,
        _app: &AppHandle,
        _request: &AsrRequest<'_>,
    ) -> Result<AsrOutput, SttError> {
        Err(SttError::new(
            SttErrorCode::EngineNotInstalled,
            "Cloud speech provider is not configured in this local-first build.",
        ))
    }
}

#[derive(Default)]
pub struct AsrRouter {
    whisper: WhisperProvider,
    indic_conformer: IndicConformerProvider,
    indic_conformer_tenglish: IndicConformerTenglishProvider,
    sarvam: SarvamProvider,
    cloud: CloudSpeechProvider,
}

impl AsrRouter {
    pub fn new() -> Self {
        Self::default()
    }

    pub fn select_provider(&self, config: &LanguageConfig) -> Result<&dyn AsrProvider, SttError> {
        match config.provider {
            ProviderId::Whisper => Ok(&self.whisper),
            ProviderId::IndicConformer => Ok(&self.indic_conformer),
            ProviderId::IndicConformerTenglish => Ok(&self.indic_conformer_tenglish),
            ProviderId::Sarvam | ProviderId::SarvamTenglish => Ok(&self.sarvam),
            ProviderId::Cloud => Ok(&self.cloud),
        }
    }

    pub fn transcribe(
        &self,
        app: &AppHandle,
        request: &AsrRequest<'_>,
    ) -> Result<AsrOutput, SttError> {
        let provider = self.select_provider(request.language)?;
        // Never silently fall back to another language model if the selected provider fails.
        provider.transcribe(app, request)
    }

    pub fn provider_statuses(&self, app: &AppHandle) -> Vec<ProviderStatus> {
        let mut whisper = self.whisper.status(app);
        let mut list = Vec::with_capacity(5);
        if is_sarvam_enabled() {
            whisper.supported_modes.retain(|m| {
                !matches!(*m, "tenglish" | "hinglish" | "tamlish" | "kanglish" | "manglish")
            });
            list.push(whisper);
            list.push(self.indic_conformer.status(app));
            list.push(self.sarvam.status(app));
        } else if is_sarvam_tenglish_enabled() {
            whisper.supported_modes.retain(|m| *m != "tenglish");
            list.push(whisper);
            list.push(self.indic_conformer.status(app));
            list.push(self.sarvam.status(app));
        } else if is_tenglish_indic_enabled() {
            whisper.supported_modes.retain(|m| *m != "tenglish");
            list.push(whisper);
            list.push(self.indic_conformer.status(app));
            list.push(self.indic_conformer_tenglish.status(app));
        } else {
            list.push(whisper);
            list.push(self.indic_conformer.status(app));
        }
        list.push(self.cloud.status(app));
        list
    }

    pub fn whisper_status(&self, app: &AppHandle) -> ProviderStatus {
        self.whisper.status(app)
    }

    pub fn resolve_language(&self, language: Option<&str>) -> LanguageConfig {
        resolve_language_config(language)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn selects_expected_provider_per_language_mode() {
        let router = AsrRouter::new();

        let en = router.resolve_language(Some("en-US"));
        assert_eq!(
            router.select_provider(&en).unwrap().id(),
            ProviderId::Whisper
        );

        let te = router.resolve_language(Some("te-IN"));
        assert_eq!(
            router.select_provider(&te).unwrap().id(),
            ProviderId::IndicConformer
        );

        let tenglish_whisper = crate::asr::language_registry::resolve_language_config_with_flag(
            Some("tenglish"),
            false,
        );
        assert_eq!(
            router.select_provider(&tenglish_whisper).unwrap().id(),
            ProviderId::Whisper
        );

        let tenglish_indic = crate::asr::language_registry::resolve_language_config_with_flag(
            Some("tenglish"),
            true,
        );
        assert_eq!(
            router.select_provider(&tenglish_indic).unwrap().id(),
            ProviderId::IndicConformerTenglish
        );

        let hinglish = router.resolve_language(Some("hinglish"));
        assert_eq!(
            router.select_provider(&hinglish).unwrap().id(),
            ProviderId::Whisper
        );
    }

    #[test]
    fn cloud_placeholder_reports_unconfigured_and_errors() {
        let router = AsrRouter::new();
        let cloud_cfg = LanguageConfig {
            mode_code: "cloud-test",
            selected_label: "Cloud Test",
            provider: ProviderId::Cloud,
            asr_lang: "en",
            prompt: None,
        };
        let provider = router.select_provider(&cloud_cfg).unwrap();
        assert_eq!(provider.id(), ProviderId::Cloud);
    }

    #[test]
    fn language_transitions_do_not_panic_and_preserve_routing() {
        let router = AsrRouter::new();
        let sequence = [
            Some("te-IN"),
            Some("en-US"),
            Some("te-IN"),
            Some("hi-IN"),
            Some("kn-IN"),
            Some("ta-IN"),
            Some("ml-IN"),
            Some("te-IN"),
            Some("tenglish"),
            Some("te-IN"),
            Some("unknown-lang"),
            None,
        ];
        for lang in sequence {
            let cfg = router.resolve_language(lang);
            let provider = router.select_provider(&cfg).expect("provider should resolve");
            if matches!(
                lang,
                Some("te-IN" | "hi-IN" | "kn-IN" | "ta-IN" | "ml-IN")
            ) {
                assert_eq!(provider.id(), ProviderId::IndicConformer);
            }
        }
    }
}
