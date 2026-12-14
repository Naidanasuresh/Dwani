use std::sync::Mutex;

use serde::{Deserialize, Serialize};

use super::ai_cleanup::HybridCleanupProvider;
use super::code_mixing::find_code_mix_profile;
use super::intent_detection::{TranslationIntent, detect_translation_intent};
use super::language_detection::{DetectionCertainty, LanguageDetection, detect_language};
use super::script_detection::ScriptAnalysis;
use super::tenglish_postprocess::normalize_tenglish_roman;
use super::text_cleanup::{CleanupContext, CleanupOutcome, CleanupStatus, TextCleanupProvider};
use super::translation::{LocalTranslationProvider, TranslationOutcome, TranslationProvider};

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize, Default)]
#[serde(rename_all = "snake_case")]
pub enum ProcessingMode {
    #[default]
    Auto,
    Raw,
    Clean,
    Translate,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Default)]
#[serde(rename_all = "camelCase")]
pub struct TranslationSession {
    pub active: bool,
    pub target_language: Option<String>,
}

/// Thread-safe persistent translation session state shared across Tauri commands.
#[derive(Default)]
pub struct TranslationSessionState {
    inner: Mutex<TranslationSession>,
}

impl TranslationSessionState {
    pub fn new() -> Self {
        Self::default()
    }

    pub fn snapshot(&self) -> TranslationSession {
        self.inner.lock().map(|g| g.clone()).unwrap_or_default()
    }

    pub fn activate(&self, target_language: impl Into<String>) -> TranslationSession {
        let target = target_language.into();
        if let Ok(mut guard) = self.inner.lock() {
            guard.active = true;
            guard.target_language = Some(target);
            return guard.clone();
        }
        TranslationSession::default()
    }

    pub fn disable(&self) -> TranslationSession {
        if let Ok(mut guard) = self.inner.lock() {
            guard.active = false;
            guard.target_language = None;
            return guard.clone();
        }
        TranslationSession::default()
    }

    pub fn reset(&self) -> TranslationSession {
        if let Ok(mut guard) = self.inner.lock() {
            guard.active = false;
            guard.target_language = None;
            return guard.clone();
        }
        TranslationSession::default()
    }
}

#[derive(Debug, Clone, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct ProcessedTranscript {
    pub raw_text: String,
    pub processed_text: String,
    pub processing_mode: ProcessingMode,
    pub script_analysis: ScriptAnalysis,
    pub language_detection: LanguageDetection,
    pub code_mix_profile: Option<String>,
    pub intent: TranslationIntent,
    pub cleanup_status: CleanupStatus,
    pub cleanup_provider: String,
    pub cleanup_notice: Option<String>,
    pub translation_status: String,
    pub translation_error: Option<String>,
    pub translation_session: TranslationSession,
}

pub struct ProcessingPipeline<C = HybridCleanupProvider, T = LocalTranslationProvider> {
    cleanup: C,
    translator: T,
}

impl Default for ProcessingPipeline<HybridCleanupProvider, LocalTranslationProvider> {
    fn default() -> Self {
        Self {
            cleanup: HybridCleanupProvider::default(),
            translator: LocalTranslationProvider::new(),
        }
    }
}

impl<C: TextCleanupProvider, T: TranslationProvider> ProcessingPipeline<C, T> {
    #[allow(dead_code)]
    pub fn with_providers(cleanup: C, translator: T) -> Self {
        Self {
            cleanup,
            translator,
        }
    }

    pub fn process(
        &self,
        raw_text: &str,
        selected_mode: &str,
        asr_detected_language: &str,
        mode: ProcessingMode,
        explicit_target: Option<&str>,
        session_state: &TranslationSessionState,
    ) -> ProcessedTranscript {
        // Always preserve original ASR transcript permanently.
        let preserved_raw = raw_text.to_string();
        let detection = detect_language(&preserved_raw, selected_mode, asr_detected_language);
        let code_mix = find_code_mix_profile(selected_mode)
            .or_else(|| find_code_mix_profile(&detection.detected_language));
        let is_code_mixed = code_mix.is_some();

        // Raw mode skips cleanup and translation entirely (and does not mutate session).
        if mode == ProcessingMode::Raw {
            return ProcessedTranscript {
                raw_text: preserved_raw.clone(),
                processed_text: preserved_raw,
                processing_mode: mode,
                script_analysis: detection.script_analysis.clone(),
                language_detection: detection,
                code_mix_profile: code_mix.map(|p| p.id.to_string()),
                intent: TranslationIntent::None,
                cleanup_status: CleanupStatus::Skipped,
                cleanup_provider: "none".to_string(),
                cleanup_notice: Some(
                    "Raw mode selected; original transcript preserved.".to_string(),
                ),
                translation_status: "not_requested".to_string(),
                translation_error: None,
                translation_session: session_state.snapshot(),
            };
        }

        // Detect spoken translation intent (only in Auto, Clean, or Translate modes).
        let intent = detect_translation_intent(&preserved_raw);
        let (effective_source, session_snapshot, requested_target) = match &intent {
            TranslationIntent::StopTranslation { remaining_text } => {
                let updated = session_state.disable();
                (remaining_text.as_str(), updated, None)
            }
            TranslationIntent::StartTranslation {
                target_language,
                source_text,
            } => {
                let updated = session_state.activate(target_language.clone());
                (source_text.as_str(), updated, Some(target_language.clone()))
            }
            TranslationIntent::TranslateOnce {
                target_language,
                source_text,
                ..
            } => (
                source_text.as_str(),
                session_state.snapshot(),
                Some(target_language.clone()),
            ),
            TranslationIntent::NeedsClarification { source_text, .. } => {
                let src = if source_text.trim().is_empty() {
                    preserved_raw.as_str()
                } else {
                    source_text.as_str()
                };
                (src, session_state.snapshot(), None)
            }
            TranslationIntent::None => {
                let snap = session_state.snapshot();
                let target = if mode == ProcessingMode::Translate {
                    explicit_target
                        .map(str::to_string)
                        .or_else(|| snap.target_language.clone())
                } else if snap.active {
                    snap.target_language.clone()
                } else {
                    None
                };
                (preserved_raw.as_str(), snap, target)
            }
        };

        // Clean a copy of the effective source text according to language & certainty rules.
        let CleanupOutcome {
            status: cleanup_status,
            text: cleaned,
            provider: cleanup_provider,
            reason: cleanup_notice,
        } = self.cleanup.clean(
            effective_source,
            &CleanupContext {
                selected_mode,
                detected_script: detection.script_analysis.primary_script,
                certainty: detection.certainty,
                is_code_mixed,
                allow_multilingual_cleanup: mode == ProcessingMode::Clean,
            },
        );
        let cleaned = if selected_mode.trim().eq_ignore_ascii_case("tenglish") {
            normalize_tenglish_roman(&cleaned)
        } else {
            cleaned
        };

        // Clean mode never translates even if a session is active.
        if mode == ProcessingMode::Clean {
            return ProcessedTranscript {
                raw_text: preserved_raw,
                processed_text: cleaned,
                processing_mode: mode,
                script_analysis: detection.script_analysis.clone(),
                language_detection: detection,
                code_mix_profile: code_mix.map(|p| p.id.to_string()),
                intent,
                cleanup_status,
                cleanup_provider,
                cleanup_notice,
                translation_status: "not_requested".to_string(),
                translation_error: None,
                translation_session: session_snapshot,
            };
        }

        // If translation command lacked an unambiguous target language, preserve source text and ask for clarification.
        if let TranslationIntent::NeedsClarification { reason, .. } = &intent {
            return ProcessedTranscript {
                raw_text: preserved_raw,
                processed_text: cleaned,
                processing_mode: mode,
                script_analysis: detection.script_analysis.clone(),
                language_detection: detection,
                code_mix_profile: code_mix.map(|p| p.id.to_string()),
                intent: intent.clone(),
                cleanup_status,
                cleanup_provider,
                cleanup_notice,
                translation_status: "clarification_required".to_string(),
                translation_error: Some(reason.clone()),
                translation_session: session_snapshot,
            };
        }

        // If StopTranslation was spoken, return cleaned remaining text (if any) without translating.
        if matches!(intent, TranslationIntent::StopTranslation { .. }) {
            return ProcessedTranscript {
                raw_text: preserved_raw,
                processed_text: cleaned,
                processing_mode: mode,
                script_analysis: detection.script_analysis.clone(),
                language_detection: detection,
                code_mix_profile: code_mix.map(|p| p.id.to_string()),
                intent,
                cleanup_status,
                cleanup_provider,
                cleanup_notice,
                translation_status: "stopped".to_string(),
                translation_error: None,
                translation_session: session_snapshot,
            };
        }

        // Translate only when explicitly requested (command, active session, or Translate mode).
        if let Some(target_lang) = requested_target {
            if cleaned.trim().is_empty() {
                return ProcessedTranscript {
                    raw_text: preserved_raw,
                    processed_text: String::new(),
                    processing_mode: mode,
                    script_analysis: detection.script_analysis.clone(),
                    language_detection: detection,
                    code_mix_profile: code_mix.map(|p| p.id.to_string()),
                    intent,
                    cleanup_status,
                    cleanup_provider,
                    cleanup_notice,
                    translation_status: "session_activated".to_string(),
                    translation_error: None,
                    translation_session: session_snapshot,
                };
            }

            if mode == ProcessingMode::Auto
                && matches!(intent, TranslationIntent::None)
                && detection.certainty == DetectionCertainty::Uncertain
                && !session_snapshot.active
            {
                return ProcessedTranscript {
                    raw_text: preserved_raw,
                    processed_text: cleaned,
                    processing_mode: mode,
                    script_analysis: detection.script_analysis.clone(),
                    language_detection: detection,
                    code_mix_profile: code_mix.map(|p| p.id.to_string()),
                    intent,
                    cleanup_status,
                    cleanup_provider,
                    cleanup_notice,
                    translation_status: "not_requested".to_string(),
                    translation_error: None,
                    translation_session: session_snapshot,
                };
            }

            match self.translator.translate(&cleaned, &target_lang) {
                TranslationOutcome::Translated { text, .. } => ProcessedTranscript {
                    raw_text: preserved_raw,
                    processed_text: text,
                    processing_mode: mode,
                    script_analysis: detection.script_analysis.clone(),
                    language_detection: detection,
                    code_mix_profile: code_mix.map(|p| p.id.to_string()),
                    intent,
                    cleanup_status,
                    cleanup_provider,
                    cleanup_notice,
                    translation_status: "translated".to_string(),
                    translation_error: None,
                    translation_session: session_snapshot,
                },
                TranslationOutcome::Unavailable { reason, .. } => ProcessedTranscript {
                    raw_text: preserved_raw,
                    processed_text: cleaned,
                    processing_mode: mode,
                    script_analysis: detection.script_analysis.clone(),
                    language_detection: detection,
                    code_mix_profile: code_mix.map(|p| p.id.to_string()),
                    intent,
                    cleanup_status,
                    cleanup_provider,
                    cleanup_notice,
                    translation_status: "unavailable".to_string(),
                    translation_error: Some(reason),
                    translation_session: session_snapshot,
                },
            }
        } else {
            ProcessedTranscript {
                raw_text: preserved_raw,
                processed_text: cleaned,
                processing_mode: mode,
                script_analysis: detection.script_analysis.clone(),
                language_detection: detection,
                code_mix_profile: code_mix.map(|p| p.id.to_string()),
                intent,
                cleanup_status,
                cleanup_provider,
                cleanup_notice,
                translation_status: "not_requested".to_string(),
                translation_error: None,
                translation_session: session_snapshot,
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use std::path::Path;

    use super::*;
    use crate::nlp::ai_cleanup::{
        CloudAiCleanupProvider, LocalAiCleanupProvider, LocalAiConfig, validate_ai_output,
    };
    use crate::nlp::intent_detection::analyze_translation_intent;
    use crate::nlp::text_cleanup::RuleBasedCleanupProvider;
    use crate::nlp::translation::{GatewayTranslationProvider, LocalTranslationProvider};

    struct MockTranslator;
    impl TranslationProvider for MockTranslator {
        fn translate(&self, source_text: &str, target_language: &str) -> TranslationOutcome {
            TranslationOutcome::Translated {
                text: format!("[{target_language}] {source_text}"),
                target_language: target_language.to_string(),
                provider: "mock".to_string(),
            }
        }
    }

    struct FailingAiCleanup;
    impl TextCleanupProvider for FailingAiCleanup {
        fn clean(&self, text: &str, _ctx: &CleanupContext<'_>) -> CleanupOutcome {
            CleanupOutcome {
                status: CleanupStatus::Fallback,
                text: text.to_string(),
                provider: "local_ai".to_string(),
                reason: Some("Simulated local LLM timeout".to_string()),
            }
        }
    }

    #[test]
    fn polishes_english_and_preserves_technical_terms_names_numbers_dates_and_negation() {
        let pipeline = ProcessingPipeline::with_providers(
            RuleBasedCleanupProvider::new(),
            LocalTranslationProvider::new(),
        );
        let session = TranslationSessionState::new();
        let raw = "um i do not want Tauri 2 or CPAL at 16 kHz changed before November 30 2026";
        let out = pipeline.process(raw, "en-US", "en", ProcessingMode::Auto, None, &session);

        assert_eq!(out.raw_text, raw);
        assert_eq!(
            out.processed_text,
            "I do not want Tauri 2 or CPAL at 16 kHz changed before November 30 2026."
        );
        assert_eq!(out.cleanup_status, CleanupStatus::Applied);
        assert_eq!(out.cleanup_provider, "rule_based");
    }

    #[test]
    fn handles_fillers_contextually_without_stripping_meaningful_words() {
        let pipeline = ProcessingPipeline::with_providers(
            RuleBasedCleanupProvider::new(),
            LocalTranslationProvider::new(),
        );
        let session = TranslationSessionState::new();

        let raw = "hmm it works well like a Wispr Flow-like app";
        let out = pipeline.process(raw, "en-US", "en", ProcessingMode::Clean, None, &session);
        assert_eq!(out.raw_text, raw);
        assert_eq!(
            out.processed_text,
            "It works well like a Wispr Flow-like app."
        );
    }

    #[test]
    fn preserves_tenglish_hinglish_tamlish_and_kanglish_in_roman_script() {
        let pipeline = ProcessingPipeline::default();
        let session = TranslationSessionState::new();

        for (mode, sample) in [
            (
                "tenglish",
                "Nenu Dwani application build chestunnanu, um Telugu and English kavali",
            ),
            ("hinglish", "Main Dwani app test kar raha hoon"),
            ("tamlish", "Naan Dwani app use pannuren"),
            ("kanglish", "Naanu Dwani app test maadtiddini"),
        ] {
            let out = pipeline.process(sample, mode, "en", ProcessingMode::Auto, None, &session);
            assert_eq!(out.raw_text, sample);
            assert_eq!(out.processed_text, sample);
            assert_eq!(out.cleanup_status, CleanupStatus::Skipped);
            assert_eq!(out.code_mix_profile.as_deref(), Some(mode));
        }
    }

    #[test]
    fn preserves_native_telugu_script() {
        let pipeline = ProcessingPipeline::default();
        let session = TranslationSessionState::new();
        let raw = "నేను ఈరోజు సాయంత్రం సినిమా చూడటానికి వెళ్తాను";
        let out = pipeline.process(raw, "te-IN", "te", ProcessingMode::Auto, None, &session);

        assert_eq!(out.raw_text, raw);
        assert_eq!(out.processed_text, raw);
        assert_eq!(out.cleanup_status, CleanupStatus::Skipped);
        assert_eq!(out.translation_status, "not_requested");
    }

    #[test]
    fn missing_local_ai_model_returns_unavailable_and_uses_rule_based_fallback() {
        let missing_ai = LocalAiCleanupProvider::new(LocalAiConfig {
            bin_path: Path::new("C:/nonexistent/llama-cli.exe").to_path_buf(),
            model_path: Path::new("C:/nonexistent/qwen2.5-1.5b.gguf").to_path_buf(),
        });
        let hybrid = HybridCleanupProvider::with_ai(missing_ai);
        let pipeline = ProcessingPipeline::with_providers(hybrid, LocalTranslationProvider::new());
        let session = TranslationSessionState::new();

        let raw = "um hello world";
        let out = pipeline.process(raw, "en-US", "en", ProcessingMode::Auto, None, &session);

        assert_eq!(out.raw_text, raw);
        assert_eq!(out.processed_text, "Hello world.");
        assert_eq!(out.cleanup_status, CleanupStatus::Unavailable);
        assert!(out.cleanup_provider.contains("rule_based_fallback"));
        assert!(out.cleanup_notice.is_some());
    }

    #[test]
    fn inference_failure_falls_back_safely_and_preserves_raw_text() {
        let hybrid = HybridCleanupProvider::with_ai(FailingAiCleanup);
        let pipeline = ProcessingPipeline::with_providers(hybrid, LocalTranslationProvider::new());
        let session = TranslationSessionState::new();

        let raw = "um i need this fixed";
        let out = pipeline.process(raw, "en-US", "en", ProcessingMode::Clean, None, &session);

        assert_eq!(out.raw_text, raw);
        assert_eq!(out.processed_text, "I need this fixed.");
        assert_eq!(out.cleanup_status, CleanupStatus::Fallback);
        assert!(out.cleanup_notice.is_some());
    }

    #[test]
    fn rejects_suspicious_ai_output_hallucinations_dropped_negation_and_altered_numbers() {
        let input = "I do not want 16 kHz changed.";
        assert!(validate_ai_output(input, "I want 16 kHz changed.").is_err());
        assert!(validate_ai_output(input, "I do not want 48 kHz changed.").is_err());
        assert!(validate_ai_output(input, "").is_err());
        assert!(validate_ai_output(input, &"extra ".repeat(40)).is_err());
        assert!(validate_ai_output(input, "System: I do not want 16 kHz changed.").is_err());
        assert!(validate_ai_output(input, "I do not want 16 kHz changed.").is_ok());
    }

    #[test]
    fn cloud_ai_cleanup_placeholder_returns_unavailable() {
        let cloud = CloudAiCleanupProvider;
        let ctx = CleanupContext {
            selected_mode: "en-US",
            detected_script: crate::nlp::script_detection::DetectedScript::Latin,
            certainty: DetectionCertainty::Certain,
            is_code_mixed: false,
            allow_multilingual_cleanup: false,
        };
        let res = cloud.clean("hello world", &ctx);
        assert_eq!(res.status, CleanupStatus::Unavailable);
        assert_eq!(res.provider, "cloud_ai");
    }

    #[test]
    fn detects_explicit_translation_commands_and_ignores_ordinary_mentions() {
        let pipeline =
            ProcessingPipeline::with_providers(RuleBasedCleanupProvider::new(), MockTranslator);
        let session = TranslationSessionState::new();

        let mention = "We are adding Telugu support to Dwani today";
        let out_mention =
            pipeline.process(mention, "en-US", "en", ProcessingMode::Auto, None, &session);
        assert_eq!(out_mention.intent, TranslationIntent::None);
        assert_eq!(out_mention.translation_status, "not_requested");
        assert!(!session.snapshot().active);

        let one_shot = "Good morning. Translate into Telugu.";
        let out_one_shot = pipeline.process(
            one_shot,
            "en-US",
            "en",
            ProcessingMode::Auto,
            None,
            &session,
        );
        assert_eq!(out_one_shot.raw_text, one_shot);
        assert_eq!(out_one_shot.processed_text, "[Telugu] Good morning.");
        assert_eq!(out_one_shot.translation_status, "translated");
        assert!(!session.snapshot().active);

        let start_cmd = "Start translating everything into Telugu. Good morning everyone.";
        let out_start = pipeline.process(
            start_cmd,
            "en-US",
            "en",
            ProcessingMode::Auto,
            None,
            &session,
        );
        assert_eq!(out_start.raw_text, start_cmd);
        assert_eq!(out_start.processed_text, "[Telugu] Good morning everyone.");
        assert_eq!(out_start.translation_status, "translated");
        assert!(session.snapshot().active);

        let end_cmd = "How are you doing today, start translating into Hindi.";
        let out_end =
            pipeline.process(end_cmd, "en-US", "en", ProcessingMode::Auto, None, &session);
        assert_eq!(out_end.processed_text, "[Hindi] How are you doing today.");

        let stop_cmd = "Stop translation.";
        let out_stop = pipeline.process(
            stop_cmd,
            "en-US",
            "en",
            ProcessingMode::Auto,
            None,
            &session,
        );
        assert_eq!(out_stop.translation_status, "stopped");
        assert!(!session.snapshot().active);
        assert_eq!(session.snapshot().target_language, None);
    }

    #[test]
    fn supports_all_four_processing_modes_and_unavailable_translation() {
        let pipeline = ProcessingPipeline::with_providers(
            RuleBasedCleanupProvider::new(),
            LocalTranslationProvider::new(),
        );
        let session = TranslationSessionState::new();
        let raw = "um hello world";

        let r_raw = pipeline.process(raw, "en-US", "en", ProcessingMode::Raw, None, &session);
        assert_eq!(r_raw.processed_text, raw);
        assert_eq!(r_raw.cleanup_status, CleanupStatus::Skipped);

        let r_clean = pipeline.process(raw, "en-US", "en", ProcessingMode::Clean, None, &session);
        assert_eq!(r_clean.processed_text, "Hello world.");
        assert_eq!(r_clean.cleanup_status, CleanupStatus::Applied);

        let r_tr = pipeline.process(
            raw,
            "en-US",
            "en",
            ProcessingMode::Translate,
            Some("Telugu"),
            &session,
        );
        assert_eq!(r_tr.raw_text, raw);
        assert_eq!(r_tr.processed_text, "Hello world.");
        assert_eq!(r_tr.translation_status, "unavailable");
        assert!(r_tr.translation_error.is_some());
    }

    #[test]
    fn uncertain_language_detection_does_not_rewrite_text() {
        let pipeline = ProcessingPipeline::default();
        let session = TranslationSessionState::new();
        let mixed_raw = "hello నమస్కారం";
        let out = pipeline.process(
            mixed_raw,
            "en-US",
            "unknown",
            ProcessingMode::Auto,
            None,
            &session,
        );
        assert_eq!(
            out.language_detection.certainty,
            DetectionCertainty::Uncertain
        );
        assert_eq!(out.processed_text, mixed_raw);
        assert_eq!(out.cleanup_status, CleanupStatus::Skipped);
    }

    #[test]
    fn tenglish_postprocessing_normalizes_suffixes_while_preserving_raw_text() {
        let pipeline = ProcessingPipeline::default();
        let session = TranslationSessionState::new();
        let raw = "Hello mama, repu movieku podama? cinemaki veldhama?";
        let out = pipeline.process(
            raw,
            "tenglish",
            "te",
            ProcessingMode::Auto,
            None,
            &session,
        );
        assert_eq!(out.raw_text, raw);
        assert_eq!(
            out.processed_text,
            "Hello mama, repu movie ku podama? cinema ki veldhama?"
        );

        // Non-tenglish modes must not apply Tenglish suffix splitting.
        let en_out = pipeline.process(
            raw,
            "en-US",
            "en",
            ProcessingMode::Auto,
            None,
            &session,
        );
        assert_eq!(en_out.raw_text, raw);
        assert!(!en_out.processed_text.contains("movie ku"));

        for other_mode in ["hinglish", "tamlish", "kanglish", "manglish"] {
            let other_out = pipeline.process(
                raw,
                other_mode,
                other_mode,
                ProcessingMode::Auto,
                None,
                &session,
            );
            assert_eq!(other_out.raw_text, raw);
            assert!(!other_out.processed_text.contains("movie ku"));
            assert!(!other_out.processed_text.contains("cinema ki"));
        }
    }

    #[test]
    fn raw_mode_bypasses_tenglish_postprocessing() {
        let pipeline = ProcessingPipeline::default();
        let session = TranslationSessionState::new();
        let raw = "Hello mama, repu movieku podama?";
        let out = pipeline.process(
            raw,
            "tenglish",
            "te",
            ProcessingMode::Raw,
            None,
            &session,
        );
        assert_eq!(out.raw_text, raw);
        assert_eq!(out.processed_text, raw);
        assert_eq!(out.cleanup_status, CleanupStatus::Skipped);
    }

    struct MockMultilingualAiCleanup;

    impl TextCleanupProvider for MockMultilingualAiCleanup {
        fn clean(&self, text: &str, ctx: &CleanupContext<'_>) -> CleanupOutcome {
            if let Some(reason) = super::super::text_cleanup::check_cleanup_eligibility(text, ctx) {
                return CleanupOutcome {
                    status: CleanupStatus::Skipped,
                    text: text.to_string(),
                    provider: "local_ai".to_string(),
                    reason: Some(reason.to_string()),
                };
            }
            let candidate = match ctx.selected_mode {
                "te-IN" => format!("{text}."),
                "hi-IN" => format!("{text}।"),
                "kn-IN" | "ta-IN" | "ml-IN" => format!("{text}."),
                "tenglish" | "hinglish" | "tamlish" | "en-US" => {
                    let mut chars = text.chars();
                    match chars.next() {
                        Some(c) => format!("{}{}.", c.to_uppercase(), chars.as_str()),
                        None => String::new(),
                    }
                }
                _ => text.to_string(),
            };
            match super::super::ai_cleanup::validate_ai_output_for_mode(
                text,
                &candidate,
                Some(ctx.selected_mode),
            ) {
                Ok(validated) => CleanupOutcome {
                    status: CleanupStatus::Applied,
                    text: validated,
                    provider: "local_ai".to_string(),
                    reason: None,
                },
                Err(err) => CleanupOutcome {
                    status: CleanupStatus::Fallback,
                    text: text.to_string(),
                    provider: "local_ai".to_string(),
                    reason: Some(err),
                },
            }
        }
    }

    #[test]
    fn explicit_clean_mode_permits_multilingual_cleanup_while_auto_and_raw_preserve_behavior() {
        let hybrid = HybridCleanupProvider::with_ai(MockMultilingualAiCleanup);
        let pipeline = ProcessingPipeline::with_providers(hybrid, MockTranslator);
        let session = TranslationSessionState::new();

        let te_raw = "నేను ఈరోజు 5 గంటలకు ఆఫీస్ కి వెళ్తాను";
        let te_auto = pipeline.process(te_raw, "te-IN", "te", ProcessingMode::Auto, None, &session);
        assert_eq!(te_auto.cleanup_status, CleanupStatus::Skipped);
        assert_eq!(te_auto.processed_text, te_raw);

        let te_raw_mode =
            pipeline.process(te_raw, "te-IN", "te", ProcessingMode::Raw, None, &session);
        assert_eq!(te_raw_mode.cleanup_status, CleanupStatus::Skipped);
        assert_eq!(te_raw_mode.processed_text, te_raw);

        let te_clean =
            pipeline.process(te_raw, "te-IN", "te", ProcessingMode::Clean, None, &session);
        assert_eq!(te_clean.raw_text, te_raw);
        assert_eq!(te_clean.cleanup_status, CleanupStatus::Applied);
        assert_eq!(te_clean.cleanup_provider, "local_ai");
        assert!(te_clean.processed_text.ends_with('.'));

        for (mode, asr_lang, sample) in [
            ("hi-IN", "hi", "मैं आज 5 बजे ऑफिस जाऊंगा"),
            ("kn-IN", "kn", "ನಾನು ಇಂದು 5 ಗಂಟೆಗೆ ಕಚೇರಿಗೆ ಹೋಗುತ್ತೇನೆ"),
            ("ta-IN", "ta", "நான் இன்று 5 மணிக்கு அலுவலகம் செல்கிறேன்"),
            ("ml-IN", "ml", "ഞാൻ ഇന്ന് 5 മണിക്ക് ഓഫീസിലേക്ക് പോകും"),
            ("tenglish", "en", "repu nenu 5 ki office ki veltunnanu"),
            ("hinglish", "en", "main aaj 5 baje office ja raha hoon"),
            ("tamlish", "en", "naan inniku 5 manikku office poren"),
            ("en-US", "en", "do not change 16 kHz"),
        ] {
            let out =
                pipeline.process(sample, mode, asr_lang, ProcessingMode::Clean, None, &session);
            assert_eq!(out.raw_text, sample);
            assert_eq!(out.cleanup_status, CleanupStatus::Applied, "mode={mode}");
            assert_eq!(out.cleanup_provider, "local_ai");
        }

        // Translate mode remains unaffected (does not enable multilingual cleanup).
        let tr = pipeline.process(
            te_raw,
            "te-IN",
            "te",
            ProcessingMode::Translate,
            Some("English"),
            &session,
        );
        assert_eq!(tr.cleanup_status, CleanupStatus::Skipped);
        assert_eq!(tr.translation_status, "translated");
    }

    #[test]
    fn clean_mode_falls_back_safely_on_ai_failure_and_preserves_raw_text() {
        let hybrid = HybridCleanupProvider::with_ai(FailingAiCleanup);
        let pipeline = ProcessingPipeline::with_providers(hybrid, LocalTranslationProvider::new());
        let session = TranslationSessionState::new();

        let te_raw = "నేను  ఈరోజు  ఆఫీస్ కి వెళ్తాను";
        let out = pipeline.process(te_raw, "te-IN", "te", ProcessingMode::Clean, None, &session);
        assert_eq!(out.raw_text, te_raw);
        assert_eq!(out.cleanup_status, CleanupStatus::Fallback);
        assert!(out.cleanup_provider.contains("rule_based_fallback"));
        assert_eq!(out.processed_text, "నేను ఈరోజు ఆఫీస్ కి వెళ్తాను");
    }

    #[test]
    fn vtt_detects_english_telugu_tenglish_hindi_and_indic_commands_and_separates_source() {
        let cases = [
            (
                "Good morning. I will attend the meeting. Translate this into Telugu.",
                "Good morning. I will attend the meeting",
                "Telugu",
            ),
            (
                "Nenu office ki vellanu. I completed my meeting. Convert this into Telugu.",
                "Nenu office ki vellanu. I completed my meeting",
                "Telugu",
            ),
            (
                "I finished the build. Convert this to Hindi.",
                "I finished the build",
                "Hindi",
            ),
            (
                "Please review this draft. Change this into English.",
                "Please review this draft",
                "English",
            ),
            (
                "We will meet at 5 PM. Translate the above into Tamil.",
                "We will meet at 5 PM",
                "Tamil",
            ),
            (
                "Meeting is at 10 AM. Convert everything into Kannada.",
                "Meeting is at 10 AM",
                "Kannada",
            ),
            (
                "నేను ఆఫీసుకు వెళ్లాను. దీన్ని తెలుగులోకి అనువదించు.",
                "నేను ఆఫీసుకు వెళ్లాను",
                "Telugu",
            ),
            (
                "నేను ఇంటికి వెళ్తున్నాను. దీన్ని హిందీలోకి మార్చు.",
                "నేను ఇంటికి వెళ్తున్నాను",
                "Hindi",
            ),
            (
                "నా పేరు సురేష్. ఇంగ్లీషులోకి కన్వర్ట్ చెయ్యి.",
                "నా పేరు సురేష్",
                "English",
            ),
            (
                "Nenu office ki vellanu. Dheenni Telugu lo translate cheyyi.",
                "Nenu office ki vellanu",
                "Telugu",
            ),
            (
                "Meeting aipoindi. Hindi loki convert cheyyi.",
                "Meeting aipoindi",
                "Hindi",
            ),
            (
                "Nenu repu vastaanu. English lo marchu.",
                "Nenu repu vastaanu",
                "English",
            ),
            (
                "Main kal office jaunga. Isko Telugu mein translate karo.",
                "Main kal office jaunga",
                "Telugu",
            ),
            (
                "Kal meeting hai. Hindi mein convert karo.",
                "Kal meeting hai",
                "Hindi",
            ),
            (
                "Aaj kaam ho gaya. English mein badal do.",
                "Aaj kaam ho gaya",
                "English",
            ),
            (
                "Naan office poren. Ithai Tamil la translate pannu.",
                "Naan office poren",
                "Tamil",
            ),
            (
                "Naanu office ge hogtini. Idannu Kannada ge translate maadi.",
                "Naanu office ge hogtini",
                "Kannada",
            ),
            (
                "Njan office il pokunnu. Ithu Malayalathilekku translate cheyyu.",
                "Njan office il pokunnu",
                "Malayalam",
            ),
        ];

        for (utterance, expected_source, expected_target) in cases {
            let analysis = analyze_translation_intent(utterance);
            assert!(analysis.requested, "expected VTT request for: {utterance}");
            assert!(!analysis.clarification_required, "unexpected clarification for: {utterance}");
            assert_eq!(analysis.target_language.as_deref(), Some(expected_target), "target mismatch for: {utterance}");
            assert_eq!(analysis.source_text, expected_source, "source mismatch for: {utterance}");
            assert!(analysis.command_phrase.is_some());
            assert!(analysis.confidence >= 0.90);
        }
    }

    #[test]
    fn vtt_ignores_ordinary_speech_with_language_names_and_flags_ambiguous_targets() {
        for normal in [
            "We are adding Telugu support to Dwani today.",
            "I speak Telugu, Hindi, and English at home.",
            "I will change my schedule for tomorrow.",
        ] {
            let analysis = analyze_translation_intent(normal);
            assert!(!analysis.requested, "false positive VTT on: {normal}");
            assert_eq!(analysis.intent, TranslationIntent::None);
        }

        let ambiguous = analyze_translation_intent("Good morning everyone. Translate this.");
        assert!(ambiguous.requested);
        assert!(ambiguous.clarification_required);
        assert_eq!(ambiguous.target_language, None);
        assert_eq!(ambiguous.source_text, "Good morning everyone");

        let pipeline = ProcessingPipeline::with_providers(RuleBasedCleanupProvider::new(), MockTranslator);
        let session = TranslationSessionState::new();
        let out = pipeline.process("Good morning everyone. Translate this.", "en-US", "en", ProcessingMode::Auto, None, &session);
        assert_eq!(out.translation_status, "clarification_required");
        assert!(out.translation_error.is_some());
        assert_eq!(out.processed_text, "Good morning everyone.");
    }

    #[test]
    fn vtt_executes_one_shot_translation_and_falls_back_cleanly_on_unavailable_or_error() {
        let session = TranslationSessionState::new();
        let pipeline = ProcessingPipeline::with_providers(RuleBasedCleanupProvider::new(), MockTranslator);
        let raw = "Nenu office ki vellanu. Convert this into Telugu.";
        let out = pipeline.process(raw, "tenglish", "te", ProcessingMode::Auto, None, &session);
        assert_eq!(out.raw_text, raw);
        assert_eq!(out.processed_text, "[Telugu] Nenu office ki vellanu");
        assert_eq!(out.translation_status, "translated");
        // One-shot VTT must not leave persistent translation mode active.
        assert!(!session.snapshot().active);

        // Unavailable / timeout / failure preserves source text (command removed) and reports unavailable.
        let unavail_pipeline = ProcessingPipeline::with_providers(
            RuleBasedCleanupProvider::new(),
            LocalTranslationProvider::new(),
        );
        let fallback_out = unavail_pipeline.process(raw, "tenglish", "te", ProcessingMode::Auto, None, &session);
        assert_eq!(fallback_out.raw_text, raw);
        assert_eq!(fallback_out.processed_text, "Nenu office ki vellanu");
        assert_eq!(fallback_out.translation_status, "unavailable");
        assert!(fallback_out.translation_error.is_some());

        // Gateway response parsing checks (timeout/error/empty).
        assert!(GatewayTranslationProvider::parse_gateway_response(r#"{"text":""}"#, "Telugu").is_err());
        assert!(GatewayTranslationProvider::parse_gateway_response(r#"{"detail":"timeout"}"#, "Telugu").is_err());
        assert_eq!(
            GatewayTranslationProvider::parse_gateway_response(r#"{"text":"నమస్కారం"}"#, "Telugu").as_deref(),
            Ok("నమస్కారం")
        );
    }
}
