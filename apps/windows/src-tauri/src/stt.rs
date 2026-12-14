use std::fs;
use std::path::{Path, PathBuf};
use std::sync::Arc;
use std::time::Instant;

use serde::Serialize;
use tauri::{AppHandle, Manager};

use crate::asr::provider::{
    AsrOutput, AsrRequest, ProviderId, ProviderStatus, SttError, SttErrorCode,
};
use crate::asr::router::AsrRouter;
use crate::asr::tenglish::{normalize_english_loanwords, transliterate_telugu_to_roman};
use crate::audio_norm::{
    NormalizationConfig, is_audio_normalization_enabled, log_normalization_stats,
    normalize_segment_samples,
};
use crate::audio_vad::{
    PlannedSegment, SegmentPlanner, SegmentTranscript, SileroVadDetector, TemporarySegmentWriter,
    TranscriptAssembler, VadDetector, read_pcm16_mono_wav, read_wav_duration_ms,
    resolve_ort_dylib_path, resolve_silero_model_path,
};
use crate::nlp::processing_pipeline::{
    ProcessedTranscript, ProcessingMode, ProcessingPipeline, TranslationSession,
    TranslationSessionState,
};
use crate::nlp::script_detection::DetectedScript;
use crate::nlp::text_cleanup::CleanupStatus;

#[derive(Debug, Clone, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct SttStatus {
    pub engine_installed: bool,
    pub model_installed: bool,
    pub engine_path: String,
    pub model_path: String,
    pub model_name: String,
    pub providers: Vec<ProviderStatus>,
}

#[derive(Debug, Clone, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct TranscriptionResult {
    pub text: String,
    pub raw_text: String,
    pub transliterated_transcript: Option<String>,
    pub selected_language: String,
    pub whisper_language: String,
    pub detected_language: String,
    pub code_mix_profile: Option<String>,
    pub provider: String,
    pub asr_model: Option<String>,
    pub processing_ms: u64,
    pub vad_ms: u64,
    pub postprocess_ms: u64,
    pub end_to_end_ms: u64,
    pub processing_mode: ProcessingMode,
    pub detected_script: DetectedScript,
    pub cleanup_status: CleanupStatus,
    pub cleanup_provider: String,
    pub cleanup_notice: Option<String>,
    pub segmentation_warning: Option<String>,
    pub translation_status: String,
    pub translation_error: Option<String>,
    pub translation_session: TranslationSession,
    pub intent: crate::nlp::intent_detection::TranslationIntent,
}

fn validate_recording_wav(app: &AppHandle, wav_path: &str) -> Result<PathBuf, SttError> {
    let cache_dir = app.path().app_cache_dir().map_err(|err| {
        SttError::new(
            SttErrorCode::InternalError,
            format!("Failed to resolve cache directory: {err}"),
        )
    })?;
    let recordings_dir = cache_dir.join("recordings");
    let canonical_dir = fs::canonicalize(&recordings_dir).map_err(|err| {
        SttError::new(
            SttErrorCode::InvalidAudioFile,
            format!("Recordings directory is unavailable: {err}"),
        )
    })?;
    let canonical_wav = fs::canonicalize(wav_path).map_err(|err| {
        SttError::new(
            SttErrorCode::InvalidAudioFile,
            format!("Recorded WAV file not found: {err}"),
        )
    })?;

    if !canonical_wav.starts_with(&canonical_dir)
        || !canonical_wav.is_file()
        || canonical_wav.extension().and_then(|e| e.to_str()) != Some("wav")
    {
        return Err(SttError::new(
            SttErrorCode::InvalidAudioFile,
            "Invalid WAV file path for transcription.",
        ));
    }

    Ok(canonical_wav)
}

#[tauri::command]
pub async fn get_stt_status(
    app: AppHandle,
    router: tauri::State<'_, Arc<AsrRouter>>,
) -> Result<SttStatus, SttError> {
    let whisper = router.whisper_status(&app);
    let providers = router.provider_statuses(&app);

    Ok(SttStatus {
        engine_installed: whisper.engine_installed,
        model_installed: whisper.model_installed,
        engine_path: whisper.engine_path,
        model_path: whisper.model_path,
        model_name: whisper.model_name,
        providers,
    })
}

const VAD_BYPASS_MAX_DURATION_MS: u64 = 15_000;
const FIXED_FALLBACK_WINDOW_MS: u64 = 10_000;
const FIXED_FALLBACK_OVERLAP_MS: u64 = 400;

fn should_segment_provider(provider: ProviderId) -> bool {
    matches!(
        provider,
        ProviderId::IndicConformer | ProviderId::IndicConformerTenglish
    )
}

fn transcribe_single_pass_maybe_normalized(
    app: &AppHandle,
    router: &AsrRouter,
    wav_path: &Path,
    lang_cfg: &crate::asr::language_registry::LanguageConfig,
) -> Result<AsrOutput, SttError> {
    let orig_req = AsrRequest {
        wav_path,
        language: lang_cfg,
    };
    if !is_audio_normalization_enabled() {
        return router.transcribe(app, &orig_req);
    }

    let Ok((samples, sample_rate)) = read_pcm16_mono_wav(wav_path) else {
        return router.transcribe(app, &orig_req);
    };
    let (normalized, stats) =
        normalize_segment_samples(&samples, sample_rate, &NormalizationConfig::default());
    log_normalization_stats(0, &stats);
    if !stats.activated {
        return router.transcribe(app, &orig_req);
    }

    let Ok(cache_dir) = app.path().app_cache_dir() else {
        return router.transcribe(app, &orig_req);
    };
    let Ok(writer) = TemporarySegmentWriter::new(&cache_dir) else {
        return router.transcribe(app, &orig_req);
    };
    let seg = [PlannedSegment {
        index: 0,
        start_sample: 0,
        end_sample: normalized.len(),
        start_ms: 0,
        end_ms: (normalized.len() as u128 * 1_000 / sample_rate.max(1) as u128) as u64,
        has_leading_overlap: false,
        forced_split: false,
    }];
    let Ok(files) = writer.write_segments(normalized.as_ref(), sample_rate, &seg) else {
        drop(writer);
        return router.transcribe(app, &orig_req);
    };
    let norm_req = AsrRequest {
        wav_path: &files[0].path,
        language: lang_cfg,
    };
    router.transcribe(app, &norm_req)
}

fn transcribe_with_optional_segmentation(
    app: &AppHandle,
    router: &AsrRouter,
    wav_path: &Path,
    lang_cfg: &crate::asr::language_registry::LanguageConfig,
) -> Result<(AsrOutput, u64, Option<String>), SttError> {
    if !should_segment_provider(lang_cfg.provider) {
        return transcribe_single_pass_maybe_normalized(app, router, wav_path, lang_cfg)
            .map(|out| (out, 0, None));
    }

    let (duration_ms, _) = match read_wav_duration_ms(wav_path) {
        Ok(meta) => meta,
        Err(err) => {
            let warn = format!(
                "Long-audio segmentation header check failed ({err}); used single-pass ASR."
            );
            eprintln!("Warning: {warn}");
            return transcribe_single_pass_maybe_normalized(app, router, wav_path, lang_cfg)
                .map(|out| (out, 0, Some(warn)));
        }
    };

    if duration_ms <= VAD_BYPASS_MAX_DURATION_MS {
        eprintln!(
            "[VAD] mode=bypass duration_ms={} provider={}",
            duration_ms,
            lang_cfg.provider.as_str()
        );
        return transcribe_single_pass_maybe_normalized(app, router, wav_path, lang_cfg)
            .map(|out| (out, 0, None));
    }

    let (samples, sample_rate) = match read_pcm16_mono_wav(wav_path) {
        Ok(decoded) => decoded,
        Err(err) => {
            let warn =
                format!("Long-audio segmentation decode failed ({err}); used single-pass ASR.");
            eprintln!("Warning: {warn}");
            return transcribe_single_pass_maybe_normalized(app, router, wav_path, lang_cfg)
                .map(|out| (out, 0, Some(warn)));
        }
    };

    // Primary: Silero VAD segmentation. Secondary: fixed-window 10s with 400ms overlap.
    let ort_dylib = resolve_ort_dylib_path(app);
    let silero_model = resolve_silero_model_path(app);
    let mut fallback_warning: Option<String> = None;
    let vad_started = Instant::now();
    let (vad_mode_label, planned) = match SileroVadDetector::from_paths(&ort_dylib, &silero_model)
        .and_then(|mut detector| detector.detect_speech_frames(&samples))
    {
        Ok(frames) => (
            "silero",
            SegmentPlanner::default().plan_vad_segments(&frames, samples.len(), sample_rate),
        ),
        Err(err) => {
            let warn =
                format!("Silero VAD unavailable ({err}); used fixed-window segmentation fallback.");
            eprintln!("Warning: {warn}");
            fallback_warning = Some(warn);
            (
                "fixed_window_fallback",
                SegmentPlanner::plan_fixed_segments(
                    samples.len(),
                    sample_rate,
                    FIXED_FALLBACK_WINDOW_MS,
                    FIXED_FALLBACK_OVERLAP_MS,
                ),
            )
        }
    };
    let vad_ms = vad_started.elapsed().as_millis() as u64;
    let seg_durs_ms: Vec<u64> = planned
        .iter()
        .map(|s| s.end_ms.saturating_sub(s.start_ms))
        .collect();
    eprintln!(
        "[VAD] mode={} duration_ms={} vad_ms={} segments={} durations_ms={:?} provider={}",
        vad_mode_label,
        duration_ms,
        vad_ms,
        planned.len(),
        seg_durs_ms,
        lang_cfg.provider.as_str()
    );

    if planned.len() == 1 && planned[0].start_sample == 0 && planned[0].end_sample == samples.len()
    {
        return transcribe_single_pass_maybe_normalized(app, router, wav_path, lang_cfg)
            .map(|out| (out, vad_ms, None));
    }

    let cache_dir = match app.path().app_cache_dir() {
        Ok(dir) => dir,
        Err(err) => {
            let warn = format!(
                "Cache directory unavailable for audio segmentation ({err}); used single-pass ASR."
            );
            eprintln!("Warning: {warn}");
            return transcribe_single_pass_maybe_normalized(app, router, wav_path, lang_cfg)
                .map(|out| (out, vad_ms, Some(warn)));
        }
    };

    let writer = match TemporarySegmentWriter::new(&cache_dir) {
        Ok(w) => w,
        Err(err) => {
            let warn = format!(
                "Failed to prepare temporary segment storage ({err}); used single-pass ASR."
            );
            eprintln!("Warning: {warn}");
            return transcribe_single_pass_maybe_normalized(app, router, wav_path, lang_cfg)
                .map(|out| (out, vad_ms, Some(warn)));
        }
    };

    let segment_files = match writer.write_segments_with_optional_normalization(
        &samples,
        sample_rate,
        &planned,
        is_audio_normalization_enabled(),
    ) {
        Ok(files) => files,
        Err(err) => {
            drop(writer);
            let warn =
                format!("Failed to write temporary audio segments ({err}); used single-pass ASR.");
            eprintln!("Warning: {warn}");
            return transcribe_single_pass_maybe_normalized(app, router, wav_path, lang_cfg)
                .map(|out| (out, vad_ms, Some(warn)));
        }
    };

    let started = Instant::now();
    let mut seg_transcripts = Vec::with_capacity(segment_files.len());
    let mut detected_language = lang_cfg.asr_lang.to_string();

    for seg_file in &segment_files {
        let seg_req = AsrRequest {
            wav_path: &seg_file.path,
            language: lang_cfg,
        };
        let seg_out = router.transcribe(app, &seg_req)?;
        detected_language = seg_out.detected_language;
        let raw_seg_text = seg_out.raw_asr_text.unwrap_or(seg_out.text);
        seg_transcripts.push(SegmentTranscript {
            index: seg_file.segment.index,
            start_ms: seg_file.segment.start_ms,
            end_ms: seg_file.segment.end_ms,
            has_leading_overlap: seg_file.segment.has_leading_overlap,
            text: raw_seg_text,
        });
    }
    drop(writer);

    let raw_telugu = TranscriptAssembler::assemble(seg_transcripts);
    let (text, transliterated_text) = match lang_cfg.provider {
        ProviderId::IndicConformerTenglish => (
            normalize_english_loanwords(&raw_telugu),
            Some(transliterate_telugu_to_roman(&raw_telugu)),
        ),
        _ => (raw_telugu.clone(), None),
    };

    Ok((
        AsrOutput {
            text,
            raw_asr_text: Some(raw_telugu),
            transliterated_text,
            detected_language,
            provider: lang_cfg.provider,
            processing_ms: started.elapsed().as_millis() as u64,
        },
        vad_ms,
        fallback_warning,
    ))
}

#[tauri::command]
pub async fn transcribe_recording(
    app: AppHandle,
    router: tauri::State<'_, Arc<AsrRouter>>,
    session_state: tauri::State<'_, Arc<TranslationSessionState>>,
    file_path: String,
    language: Option<String>,
    processing_mode: Option<ProcessingMode>,
    translation_target: Option<String>,
    preferred_languages: Option<Vec<String>>,
) -> Result<TranscriptionResult, SttError> {
    let e2e_started = Instant::now();
    let validated_wav = validate_recording_wav(&app, &file_path)?;
    let is_auto = crate::asr::language_registry::is_auto_detect_mode(language.as_deref());
    let validated_preferred: Option<Vec<&'static str>> = if is_auto {
        match preferred_languages.as_ref() {
            Some(list) => Some(crate::asr::language_registry::normalize_preferred_languages(list)?),
            None => None,
        }
    } else {
        None
    };
    let router_arc = Arc::clone(router.inner());
    let wav_for_worker = validated_wav.clone();
    let app_for_worker = app.clone();
    let explicit_lang = language.clone();

    if is_auto {
        use tauri::Emitter;
        let _ = app.emit(
            "dwani://hud-state",
            serde_json::json!({ "phase": "processing", "message": "Detecting language..." }),
        );
    }

    let (lang_cfg, output, vad_ms, segmentation_warning) =
        tauri::async_runtime::spawn_blocking(move || {
            let resolved_cfg = if is_auto {
                if AsrRouter::is_sarvam_only_eval_enabled() {
                    crate::asr::language_registry::LanguageConfig {
                        mode_code: "auto",
                        selected_label: "Auto Detect",
                        provider: ProviderId::Sarvam,
                        asr_lang: "unknown",
                        prompt: None,
                    }
                } else {
                    let det = crate::asr::lid::detect_language_auto(
                        &app_for_worker,
                        &wav_for_worker,
                    )?;
                    let min_prob = crate::asr::language_registry::resolve_auto_detect_min_prob();
                    crate::safe_log(&format!(
                        "[AUTO-DETECT] code={} prob={:.3} min_prob={:.2} preferred={:?}",
                        det.code, det.probability, min_prob, validated_preferred
                    ));
                    crate::asr::language_registry::resolve_language_config_from_detected_with_preferences(
                        &det.code,
                        det.probability,
                        min_prob,
                        validated_preferred.as_deref(),
                    )?
                }
            } else {
                router_arc.resolve_language(explicit_lang.as_deref())
            };
            let (out, v_ms, seg_warn) = transcribe_with_optional_segmentation(
                &app_for_worker,
                &router_arc,
                &wav_for_worker,
                &resolved_cfg,
            )?;
            Ok::<_, SttError>((resolved_cfg, out, v_ms, seg_warn))
        })
        .await
        .map_err(|err| {
            SttError::new(
                SttErrorCode::InternalError,
                format!("Transcription task failed: {err}"),
            )
        })??;

    // Clean up temporary WAV file after successful transcription unless DWANI_KEEP_RECORDINGS=1
    // in a debug build. Release builds always delete temporary recordings.
    if !should_keep_recordings() {
        let _ = fs::remove_file(&validated_wav);
    }

    let post_started = Instant::now();
    let mode = processing_mode.unwrap_or(ProcessingMode::Auto);
    let pipeline = ProcessingPipeline::default();
    let processed = pipeline.process(
        &output.text,
        lang_cfg.mode_code,
        &output.detected_language,
        mode,
        translation_target.as_deref(),
        session_state.inner(),
    );
    let postprocess_ms = post_started.elapsed().as_millis() as u64;
    let end_to_end_ms = e2e_started.elapsed().as_millis() as u64;
    crate::safe_log(&format!(
        "[TIMING] provider={} vad_ms={} asr_ms={} postprocess_ms={} end_to_end_ms={}",
        output.provider.as_str(),
        vad_ms,
        output.processing_ms,
        postprocess_ms,
        end_to_end_ms
    ));

    let raw_text = output.raw_asr_text.unwrap_or(processed.raw_text);
    let provider_fallback_notice = if matches!(
        lang_cfg.provider,
        crate::asr::provider::ProviderId::Sarvam
            | crate::asr::provider::ProviderId::SarvamTenglish
    ) && output.provider != lang_cfg.provider
    {
        Some(format!(
            "Sarvam Saaras v4 is not configured; used local {} development fallback.",
            output.provider.as_str()
        ))
    } else {
        None
    };
    let effective_warning = match (provider_fallback_notice, segmentation_warning) {
        (Some(fb), Some(seg)) => Some(format!("{fb} {seg}")),
        (Some(fb), None) => Some(fb),
        (None, Some(seg)) => Some(seg),
        (None, None) => None,
    };
    let cleanup_notice = match (processed.cleanup_notice, &effective_warning) {
        (Some(notice), Some(warn)) => Some(format!("{warn} {notice}")),
        (None, Some(warn)) => Some(warn.clone()),
        (other, None) => other,
    };

    Ok(TranscriptionResult {
        text: processed.processed_text,
        raw_text,
        transliterated_transcript: output.transliterated_text,
        selected_language: if is_auto {
            format!("Auto Detect ({})", lang_cfg.selected_label)
        } else {
            lang_cfg.selected_label.to_string()
        },
        whisper_language: lang_cfg.asr_lang.to_string(),
        detected_language: processed.language_detection.detected_language,
        code_mix_profile: processed.code_mix_profile,
        provider: output.provider.as_str().to_string(),
        asr_model: if matches!(output.provider, ProviderId::Sarvam | ProviderId::SarvamTenglish) {
            Some("saaras:v4".to_string())
        } else {
            crate::asr::indic_conformer::spec_for_asr_lang(lang_cfg.asr_lang)
                .filter(|_| output.provider == ProviderId::IndicConformer)
                .map(|s| s.model_filename.to_string())
        },
        processing_ms: output.processing_ms,
        vad_ms,
        postprocess_ms,
        end_to_end_ms,
        processing_mode: processed.processing_mode,
        detected_script: processed.script_analysis.primary_script,
        cleanup_status: processed.cleanup_status,
        cleanup_provider: processed.cleanup_provider,
        cleanup_notice,
        segmentation_warning: effective_warning,
        translation_status: processed.translation_status,
        translation_error: processed.translation_error,
        translation_session: processed.translation_session,
        intent: processed.intent,
    })
}

#[tauri::command]
pub fn read_recording_wav_bytes(app: AppHandle, file_path: String) -> Result<Vec<u8>, SttError> {
    let validated_wav = validate_recording_wav(&app, &file_path)?;
    fs::read(&validated_wav).map_err(|err| {
        SttError::new(
            SttErrorCode::InvalidAudioFile,
            format!("Failed to read recording WAV: {err}"),
        )
    })
}

pub fn should_keep_recordings_for_build(is_debug: bool, env_val: Option<&str>) -> bool {
    is_debug && env_val == Some("1")
}

pub fn should_keep_recordings() -> bool {
    let val = std::env::var("DWANI_KEEP_RECORDINGS").ok();
    should_keep_recordings_for_build(cfg!(debug_assertions), val.as_deref())
}

#[tauri::command]
pub fn cleanup_recording_wav(app: AppHandle, file_path: String) -> Result<(), SttError> {
    if should_keep_recordings() {
        return Ok(());
    }
    let validated_wav = validate_recording_wav(&app, &file_path)?;
    let _ = fs::remove_file(&validated_wav);
    Ok(())
}

#[tauri::command]
pub fn get_translation_session(
    session_state: tauri::State<'_, Arc<TranslationSessionState>>,
) -> TranslationSession {
    session_state.snapshot()
}

#[tauri::command]
pub fn set_translation_session(
    session_state: tauri::State<'_, Arc<TranslationSessionState>>,
    active: bool,
    target_language: Option<String>,
    reset: Option<bool>,
) -> TranslationSession {
    if reset.unwrap_or(false) {
        return session_state.reset();
    }
    if active {
        if let Some(target) = target_language {
            return session_state.activate(target);
        }
    }
    session_state.disable()
}

#[tauri::command]
pub fn reprocess_transcript(
    router: tauri::State<'_, Arc<AsrRouter>>,
    session_state: tauri::State<'_, Arc<TranslationSessionState>>,
    raw_text: String,
    language: Option<String>,
    processing_mode: Option<ProcessingMode>,
    translation_target: Option<String>,
) -> ProcessedTranscript {
    let lang_cfg = router.resolve_language(language.as_deref());
    let mode = processing_mode.unwrap_or(ProcessingMode::Auto);
    let pipeline = ProcessingPipeline::default();
    pipeline.process(
        &raw_text,
        lang_cfg.mode_code,
        "unknown",
        mode,
        translation_target.as_deref(),
        session_state.inner(),
    )
}

#[cfg(test)]
mod tests {
    use super::should_keep_recordings_for_build;

    #[test]
    fn release_builds_never_retain_recordings_even_when_env_is_set() {
        assert!(!should_keep_recordings_for_build(false, Some("1")));
        assert!(!should_keep_recordings_for_build(false, None));
    }

    #[test]
    fn debug_builds_retain_recordings_only_when_env_is_one() {
        assert!(should_keep_recordings_for_build(true, Some("1")));
        assert!(!should_keep_recordings_for_build(true, None));
        assert!(!should_keep_recordings_for_build(true, Some("0")));
    }
}
