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
use crate::audio_vad::{
    SegmentPlanner, SegmentTranscript, SileroVadDetector, TemporarySegmentWriter,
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
    pub provider: String,
    pub processing_ms: u64,
    pub processing_mode: ProcessingMode,
    pub detected_script: DetectedScript,
    pub cleanup_status: CleanupStatus,
    pub cleanup_provider: String,
    pub cleanup_notice: Option<String>,
    pub segmentation_warning: Option<String>,
    pub translation_status: String,
    pub translation_error: Option<String>,
    pub translation_session: TranslationSession,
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

fn transcribe_with_optional_segmentation(
    app: &AppHandle,
    router: &AsrRouter,
    wav_path: &Path,
    lang_cfg: &crate::asr::language_registry::LanguageConfig,
) -> Result<(AsrOutput, Option<String>), SttError> {
    let single_pass_req = AsrRequest {
        wav_path,
        language: lang_cfg,
    };

    if !should_segment_provider(lang_cfg.provider) {
        return router
            .transcribe(app, &single_pass_req)
            .map(|out| (out, None));
    }

    let (duration_ms, _) = match read_wav_duration_ms(wav_path) {
        Ok(meta) => meta,
        Err(err) => {
            let warn = format!(
                "Long-audio segmentation header check failed ({err}); used single-pass ASR."
            );
            eprintln!("Warning: {warn}");
            return router
                .transcribe(app, &single_pass_req)
                .map(|out| (out, Some(warn)));
        }
    };

    if duration_ms <= VAD_BYPASS_MAX_DURATION_MS {
        eprintln!(
            "[VAD] mode=bypass duration_ms={} provider={}",
            duration_ms,
            lang_cfg.provider.as_str()
        );
        return router
            .transcribe(app, &single_pass_req)
            .map(|out| (out, None));
    }

    let (samples, sample_rate) = match read_pcm16_mono_wav(wav_path) {
        Ok(decoded) => decoded,
        Err(err) => {
            let warn =
                format!("Long-audio segmentation decode failed ({err}); used single-pass ASR.");
            eprintln!("Warning: {warn}");
            return router
                .transcribe(app, &single_pass_req)
                .map(|out| (out, Some(warn)));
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
        return router
            .transcribe(app, &single_pass_req)
            .map(|out| (out, None));
    }

    let cache_dir = match app.path().app_cache_dir() {
        Ok(dir) => dir,
        Err(err) => {
            let warn = format!(
                "Cache directory unavailable for audio segmentation ({err}); used single-pass ASR."
            );
            eprintln!("Warning: {warn}");
            return router
                .transcribe(app, &single_pass_req)
                .map(|out| (out, Some(warn)));
        }
    };

    let writer = match TemporarySegmentWriter::new(&cache_dir) {
        Ok(w) => w,
        Err(err) => {
            let warn = format!(
                "Failed to prepare temporary segment storage ({err}); used single-pass ASR."
            );
            eprintln!("Warning: {warn}");
            return router
                .transcribe(app, &single_pass_req)
                .map(|out| (out, Some(warn)));
        }
    };

    let segment_files = match writer.write_segments(&samples, sample_rate, &planned) {
        Ok(files) => files,
        Err(err) => {
            drop(writer);
            let warn =
                format!("Failed to write temporary audio segments ({err}); used single-pass ASR.");
            eprintln!("Warning: {warn}");
            return router
                .transcribe(app, &single_pass_req)
                .map(|out| (out, Some(warn)));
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
) -> Result<TranscriptionResult, SttError> {
    let validated_wav = validate_recording_wav(&app, &file_path)?;
    let lang_cfg = router.resolve_language(language.as_deref());
    let router_arc = Arc::clone(router.inner());
    let wav_for_worker = validated_wav.clone();
    let lang_for_worker = lang_cfg.clone();
    let app_for_worker = app.clone();

    let (output, segmentation_warning) = tauri::async_runtime::spawn_blocking(move || {
        transcribe_with_optional_segmentation(
            &app_for_worker,
            &router_arc,
            &wav_for_worker,
            &lang_for_worker,
        )
    })
    .await
    .map_err(|err| {
        SttError::new(
            SttErrorCode::InternalError,
            format!("Transcription task failed: {err}"),
        )
    })??;

    // Clean up temporary WAV file after successful transcription unless DWANI_KEEP_RECORDINGS=1.
    let keep_recordings = std::env::var("DWANI_KEEP_RECORDINGS").as_deref() == Ok("1");
    if !keep_recordings {
        let _ = fs::remove_file(&validated_wav);
    }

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

    let raw_text = output.raw_asr_text.unwrap_or(processed.raw_text);
    let cleanup_notice = match (processed.cleanup_notice, &segmentation_warning) {
        (Some(notice), Some(warn)) => Some(format!("{warn} {notice}")),
        (None, Some(warn)) => Some(warn.clone()),
        (other, None) => other,
    };

    Ok(TranscriptionResult {
        text: processed.processed_text,
        raw_text,
        transliterated_transcript: output.transliterated_text,
        selected_language: lang_cfg.selected_label.to_string(),
        whisper_language: lang_cfg.asr_lang.to_string(),
        detected_language: processed.language_detection.detected_language,
        provider: output.provider.as_str().to_string(),
        processing_ms: output.processing_ms,
        processing_mode: processed.processing_mode,
        detected_script: processed.script_analysis.primary_script,
        cleanup_status: processed.cleanup_status,
        cleanup_provider: processed.cleanup_provider,
        cleanup_notice,
        segmentation_warning,
        translation_status: processed.translation_status,
        translation_error: processed.translation_error,
        translation_session: processed.translation_session,
    })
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

    // Initial Tenglish transcription normalizes Telugu-script English loanwords
    // before processing. Reapply the same deterministic transform when the user
    // changes processing mode so reprocessing matches the initial transcript.
    let processing_text = match lang_cfg.provider {
        ProviderId::IndicConformerTenglish => normalize_english_loanwords(&raw_text),
        _ => raw_text,
    };

    let mut processed = pipeline.process(
        &processing_text,
        lang_cfg.mode_code,
        "unknown",
        mode,
        translation_target.as_deref(),
        session_state.inner(),
    );

    // Keep the original ASR transcript in the response; only the processing
    // input receives the deterministic Tenglish normalization.
    processed.raw_text = raw_text;
    processed
}
