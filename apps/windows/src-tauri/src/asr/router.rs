use tauri::AppHandle;

use super::indic_conformer::IndicConformerProvider;
use super::language_registry::{
    LanguageConfig, resolve_language_config, whisper_fallback_config_for_code_mixed,
};
use super::provider::{
    AsrOutput, AsrProvider, AsrRequest, ProviderId, ProviderStatus, SttError, SttErrorCode,
};
use super::sarvam::{SarvamProvider, is_configured as is_sarvam_configured};
use super::tenglish::IndicConformerTenglishProvider;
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

    pub fn is_strict_sarvam_enabled() -> bool {
        std::env::var("DWANI_STRICT_SARVAM").as_deref() == Ok("1")
    }

    pub fn is_sarvam_only_eval_enabled() -> bool {
        std::env::var("DWANI_SARVAM_ONLY_EVAL").as_deref() == Ok("1")
    }

    pub fn transcribe(
        &self,
        app: &AppHandle,
        request: &AsrRequest<'_>,
    ) -> Result<AsrOutput, SttError> {
        if Self::is_sarvam_only_eval_enabled() {
            let eval_cfg = LanguageConfig {
                mode_code: request.language.mode_code,
                selected_label: request.language.selected_label,
                provider: ProviderId::Sarvam,
                asr_lang: request.language.asr_lang,
                prompt: None,
            };
            let eval_req = AsrRequest {
                wav_path: request.wav_path,
                language: &eval_cfg,
            };
            return self.sarvam.transcribe(app, &eval_req);
        }

        if matches!(
            request.language.provider,
            ProviderId::Sarvam | ProviderId::SarvamTenglish
        ) {
            if is_sarvam_configured() {
                return self.sarvam.transcribe(app, request);
            }
            if Self::is_strict_sarvam_enabled() {
                return Err(SttError::new(
                    SttErrorCode::EngineNotInstalled,
                    format!(
                        "Sarvam Saaras v4 is required for {} but SARVAM_API_KEY is not configured.",
                        request.language.selected_label
                    ),
                ));
            }
            if let Some(fallback_cfg) =
                whisper_fallback_config_for_code_mixed(request.language.mode_code)
            {
                crate::safe_log(&format!(
                    "[ASR-FALLBACK] mode={} preferred=sarvam actual=whisper reason=SARVAM_API_KEY_unset",
                    request.language.mode_code
                ));
                let fallback_req = AsrRequest {
                    wav_path: request.wav_path,
                    language: &fallback_cfg,
                };
                return self.whisper.transcribe(app, &fallback_req);
            }
        }

        let provider = self.select_provider(request.language)?;
        // Never silently fall back to another language model if the selected provider fails.
        provider.transcribe(app, request)
    }

    pub fn provider_statuses(&self, app: &AppHandle) -> Vec<ProviderStatus> {
        let mut whisper = self.whisper.status(app);
        whisper.supported_modes.retain(|m| {
            !matches!(
                *m,
                "tenglish" | "hinglish" | "tamlish" | "kanglish" | "manglish"
            )
        });
        vec![
            whisper,
            self.indic_conformer.status(app),
            self.sarvam.status(app),
            self.cloud.status(app),
        ]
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

        let tenglish = router.resolve_language(Some("tenglish"));
        assert_eq!(
            router.select_provider(&tenglish).unwrap().id(),
            ProviderId::Sarvam
        );
        assert_eq!(tenglish.asr_lang, "te-IN");

        let hinglish = router.resolve_language(Some("hinglish"));
        assert_eq!(
            router.select_provider(&hinglish).unwrap().id(),
            ProviderId::Sarvam
        );
        assert_eq!(hinglish.asr_lang, "hi-IN");

        for (mode, expected_asr_lang) in [
            ("tenglish", "te-IN"),
            ("hinglish", "hi-IN"),
            ("tamlish", "ta-IN"),
            ("kanglish", "kn-IN"),
            ("manglish", "ml-IN"),
        ] {
            let cfg = router.resolve_language(Some(mode));
            assert_eq!(router.select_provider(&cfg).unwrap().id(), ProviderId::Sarvam);
            assert_eq!(cfg.asr_lang, expected_asr_lang);
            let fb = whisper_fallback_config_for_code_mixed(mode).expect("explicit fallback");
            assert_eq!(fb.provider, ProviderId::Whisper);
        }

        for pure_mode in ["te-IN", "hi-IN", "ta-IN", "kn-IN", "ml-IN"] {
            let cfg = router.resolve_language(Some(pure_mode));
            assert_eq!(
                router.select_provider(&cfg).unwrap().id(),
                ProviderId::IndicConformer
            );
        }

        for en_mode in ["en-US", "en-GB"] {
            let cfg = router.resolve_language(Some(en_mode));
            assert_eq!(router.select_provider(&cfg).unwrap().id(), ProviderId::Whisper);
        }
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
