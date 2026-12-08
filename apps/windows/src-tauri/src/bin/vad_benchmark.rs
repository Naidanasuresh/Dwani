use std::env;
use std::path::{Path, PathBuf};
use std::time::Instant;

use serde::Serialize;
use windows_lib::asr::indic_conformer::IndicConformerProvider;
use windows_lib::asr::tenglish::{
    normalize_english_loanwords, restore_english_vocabulary, transliterate_telugu_to_roman,
};
use windows_lib::audio_norm::is_audio_normalization_enabled;
use windows_lib::audio_vad::{
    EXPECTED_SAMPLE_RATE, SegmentPlanner, SegmentTranscript, SileroVadDetector,
    TemporarySegmentWriter, TranscriptAssembler, VadDetector, read_pcm16_mono_wav,
};

#[derive(Serialize)]
struct VocabularyChange {
    raw_token: String,
    roman_token: String,
    normalized_token: String,
    kind: &'static str,
}

#[derive(Serialize)]
struct SegmentReport {
    index: usize,
    segment_number: usize,
    start_ms: u64,
    end_ms: u64,
    duration_ms: u64,
    has_leading_overlap: bool,
    forced_split: bool,
    raw_text: String,
    roman_transliteration: String,
    vocabulary_changes: Vec<VocabularyChange>,
    final_tenglish: String,
    asr_ms: u64,
}

fn compute_vocabulary_changes(raw_telugu: &str) -> Vec<VocabularyChange> {
    restore_english_vocabulary(raw_telugu)
        .applied_mappings
        .into_iter()
        .map(|m| VocabularyChange {
            raw_token: m.raw_telugu,
            roman_token: m.roman_transliteration,
            normalized_token: m.restored_english,
            kind: m.kind,
        })
        .collect()
}

#[derive(Serialize)]
struct BenchmarkReport {
    mode: String,
    wav_path: String,
    audio_duration_ms: u64,
    vad_ms: u64,
    total_ms: u64,
    segment_count: usize,
    temp_dir_cleaned: bool,
    raw_telugu: String,
    roman_transliteration: String,
    final_tenglish: String,
    segments: Vec<SegmentReport>,
}

fn local_dwani_dir() -> PathBuf {
    let local_app_data = env::var("LOCALAPPDATA").expect("LOCALAPPDATA must be set");
    PathBuf::from(local_app_data).join("com.dwani.desktop")
}

fn run_mode(mode: &str, wav_path: &Path) -> Result<BenchmarkReport, String> {
    let base = local_dwani_dir();
    let sherpa_bin = base.join("bin").join("sherpa-onnx-offline.exe");
    let model_path = base.join("models").join("indicconformer-te.int8.onnx");
    let tokens_path = base.join("models").join("indicconformer-tokens.txt");
    let ort_dylib = base.join("bin").join("onnxruntime.dll");
    let silero_model = base.join("models").join("silero_vad.onnx");
    let cache_root = base.join("vad_prototype_cache");

    let (samples, sample_rate) =
        read_pcm16_mono_wav(wav_path).map_err(|e| format!("WAV read failed: {e}"))?;
    let audio_duration_ms = (samples.len() as u128 * 1_000 / sample_rate as u128) as u64;

    let total_start = Instant::now();
    let mut vad_ms = 0_u64;

    let planned = match mode {
        "single" => vec![windows_lib::audio_vad::PlannedSegment {
            index: 0,
            start_sample: 0,
            end_sample: samples.len(),
            start_ms: 0,
            end_ms: audio_duration_ms,
            has_leading_overlap: false,
            forced_split: false,
        }],
        "fixed10" => {
            SegmentPlanner::plan_fixed_segments(samples.len(), EXPECTED_SAMPLE_RATE, 10_000, 0)
        }
        "silero" => {
            let vad_start = Instant::now();
            let mut detector = SileroVadDetector::from_paths(&ort_dylib, &silero_model)
                .map_err(|e| format!("Silero init failed: {e}"))?;
            let frames = detector
                .detect_speech_frames(&samples)
                .map_err(|e| format!("Silero detect failed: {e}"))?;
            let planner = SegmentPlanner::default();
            let segs = planner.plan_vad_segments(&frames, samples.len(), sample_rate);
            vad_ms = vad_start.elapsed().as_millis() as u64;
            segs
        }
        other => {
            return Err(format!(
                "Unknown mode '{other}' (expected single|fixed10|silero)"
            ));
        }
    };

    let mut seg_reports = Vec::with_capacity(planned.len());
    let mut seg_transcripts = Vec::with_capacity(planned.len());
    let mut temp_dir_path = None;

    if planned.len() == 1 && planned[0].start_sample == 0 && planned[0].end_sample == samples.len()
    {
        let asr_start = Instant::now();
        let raw_text = IndicConformerProvider::transcribe_with_fallback(
            &sherpa_bin,
            &model_path,
            &tokens_path,
            wav_path,
        )
        .map_err(|e| format!("IndicConformer failed: {e}"))?;
        let asr_ms = asr_start.elapsed().as_millis() as u64;

        seg_reports.push(SegmentReport {
            index: 0,
            segment_number: 1,
            start_ms: 0,
            end_ms: audio_duration_ms,
            duration_ms: audio_duration_ms,
            has_leading_overlap: false,
            forced_split: false,
            raw_text: raw_text.clone(),
            roman_transliteration: transliterate_telugu_to_roman(&raw_text),
            vocabulary_changes: compute_vocabulary_changes(&raw_text),
            final_tenglish: normalize_english_loanwords(&raw_text),
            asr_ms,
        });
        seg_transcripts.push(SegmentTranscript {
            index: 0,
            start_ms: 0,
            end_ms: audio_duration_ms,
            has_leading_overlap: false,
            text: raw_text,
        });
    } else {
        let writer = TemporarySegmentWriter::new(&cache_root)
            .map_err(|e| format!("Temp writer init failed: {e}"))?;
        temp_dir_path = Some(writer.dir().to_path_buf());
        let files = writer
            .write_segments_with_optional_normalization(
                &samples,
                sample_rate,
                &planned,
                is_audio_normalization_enabled(),
            )
            .map_err(|e| format!("Temp segment write failed: {e}"))?;

        for file in files {
            let asr_start = Instant::now();
            let raw_text = IndicConformerProvider::transcribe_with_fallback(
                &sherpa_bin,
                &model_path,
                &tokens_path,
                &file.path,
            )
            .map_err(|e| {
                format!("IndicConformer failed on seg {}: {e}", file.segment.index)
            })?;
            let asr_ms = asr_start.elapsed().as_millis() as u64;

            seg_reports.push(SegmentReport {
                index: file.segment.index,
                segment_number: file.segment.index + 1,
                start_ms: file.segment.start_ms,
                end_ms: file.segment.end_ms,
                duration_ms: file.segment.end_ms.saturating_sub(file.segment.start_ms),
                has_leading_overlap: file.segment.has_leading_overlap,
                forced_split: file.segment.forced_split,
                raw_text: raw_text.clone(),
                roman_transliteration: transliterate_telugu_to_roman(&raw_text),
                vocabulary_changes: compute_vocabulary_changes(&raw_text),
                final_tenglish: normalize_english_loanwords(&raw_text),
                asr_ms,
            });
            seg_transcripts.push(SegmentTranscript {
                index: file.segment.index,
                start_ms: file.segment.start_ms,
                end_ms: file.segment.end_ms,
                has_leading_overlap: file.segment.has_leading_overlap,
                text: raw_text,
            });
        }
    }

    let temp_dir_cleaned = temp_dir_path.map(|p| !p.exists()).unwrap_or(true);
    let total_ms = total_start.elapsed().as_millis() as u64;
    let raw_telugu = TranscriptAssembler::assemble(seg_transcripts);
    let roman_transliteration = transliterate_telugu_to_roman(&raw_telugu);
    let final_tenglish = normalize_english_loanwords(&raw_telugu);

    Ok(BenchmarkReport {
        mode: mode.to_string(),
        wav_path: wav_path.to_string_lossy().into_owned(),
        audio_duration_ms,
        vad_ms,
        total_ms,
        segment_count: seg_reports.len(),
        temp_dir_cleaned,
        raw_telugu,
        roman_transliteration,
        final_tenglish,
        segments: seg_reports,
    })
}

fn main() {
    let args: Vec<String> = env::args().collect();
    if args.len() < 3 {
        eprintln!("Usage: vad_benchmark <single|fixed10|silero> <wav_path> [wav_path...]");
        std::process::exit(2);
    }
    let mode = &args[1];
    for arg in &args[2..] {
        let wav_path = Path::new(arg);
        match run_mode(mode, wav_path) {
            Ok(report) => {
                println!("{}", serde_json::to_string(&report).unwrap());
            }
            Err(err) => {
                windows_lib::asr::indic_worker::shutdown_global_worker();
                eprintln!("ERROR: {err}");
                std::process::exit(1);
            }
        }
    }
    windows_lib::asr::indic_worker::shutdown_global_worker();
}
