use std::fs;
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicU64, Ordering};
use std::sync::{Mutex, OnceLock};
use std::time::Instant;

use hound::{SampleFormat, WavReader, WavSpec, WavWriter};
use ort::session::Session;
use ort::value::TensorRef;
use serde::Deserialize;
use tauri::{AppHandle, Manager};

use crate::asr::language_registry::resolve_auto_detect_min_prob;
use crate::asr::whisper::{DetectedAudioLanguage, WhisperProvider};
use crate::audio_norm::{NormalizationConfig, normalize_segment_samples};
use crate::audio_vad::{
    EXPECTED_SAMPLE_RATE, SegmentPlanner, SileroVadDetector, VadDetector, get_or_init_ort_environment,
    resolve_ort_dylib_path, resolve_silero_model_path,
};
use crate::asr::provider::{SttError, SttErrorCode};

const AMBERNET_MODEL_FILENAME: &str = "ambernet.onnx";
const AMBERNET_CONFIG_FILENAME: &str = "ambernet-config.json";
const MAX_LID_SAMPLES: usize = 15 * EXPECTED_SAMPLE_RATE as usize;
const MIN_AUDIO_PEAK_NORMALIZED: f32 = 0.001;

static TEMP_WAV_COUNTER: AtomicU64 = AtomicU64::new(1);
static AMBERNET_CACHE: OnceLock<Mutex<Option<CachedAmberNet>>> = OnceLock::new();

struct CachedAmberNet {
    model_path: PathBuf,
    session: Session,
    labels: Vec<String>,
}

#[derive(Debug, Deserialize)]
struct AmberNetConfig {
    labels: Vec<String>,
}

struct TempWavGuard(PathBuf);

impl Drop for TempWavGuard {
    fn drop(&mut self) {
        let _ = fs::remove_file(&self.0);
    }
}

pub fn is_supported_auto_detect_code(code: &str) -> bool {
    matches!(
        code.trim().to_ascii_lowercase().as_str(),
        "te" | "hi" | "ta" | "kn" | "ml" | "en"
    )
}

pub fn resolve_ambernet_paths(app: &AppHandle) -> (PathBuf, PathBuf) {
    let model_override = std::env::var("DWANI_LID_MODEL_PATH")
        .ok()
        .map(|s| s.trim().to_string())
        .filter(|s| !s.is_empty())
        .map(PathBuf::from);
    let config_override = std::env::var("DWANI_LID_CONFIG_PATH")
        .ok()
        .map(|s| s.trim().to_string())
        .filter(|s| !s.is_empty())
        .map(PathBuf::from);

    let default_dir = app
        .path()
        .app_local_data_dir()
        .unwrap_or_else(|_| PathBuf::from("."))
        .join("models");

    let model_path = model_override.unwrap_or_else(|| default_dir.join(AMBERNET_MODEL_FILENAME));
    let config_path = config_override.unwrap_or_else(|| default_dir.join(AMBERNET_CONFIG_FILENAME));
    (model_path, config_path)
}

fn read_wav_i16_16k_mono(wav_path: &Path) -> Result<Vec<i16>, SttError> {
    let mut reader = WavReader::open(wav_path).map_err(|err| {
        SttError::new(
            SttErrorCode::InvalidAudioFile,
            format!("Failed to open WAV '{}': {err}", wav_path.display()),
        )
    })?;
    let spec = reader.spec();
    if spec.sample_rate != EXPECTED_SAMPLE_RATE
        || spec.channels != 1
        || spec.bits_per_sample != 16
        || spec.sample_format != SampleFormat::Int
    {
        return Err(SttError::new(
            SttErrorCode::InvalidAudioFile,
            format!(
                "Unsupported WAV format ({} Hz, {} ch, {}-bit)",
                spec.sample_rate, spec.channels, spec.bits_per_sample
            ),
        ));
    }
    let samples: Vec<i16> = reader
        .samples::<i16>()
        .collect::<Result<Vec<_>, _>>()
        .map_err(|err| {
            SttError::new(
                SttErrorCode::InvalidAudioFile,
                format!("Failed to decode WAV samples: {err}"),
            )
        })?;
    Ok(samples)
}

fn trim_silence_energy(samples: &[i16]) -> Vec<i16> {
    if samples.is_empty() {
        return Vec::new();
    }
    let peak = samples
        .iter()
        .fold(0_i32, |acc, &s| acc.max((s as i32).abs()));
    if peak == 0 {
        return Vec::new();
    }
    let thresh = ((peak as f32 * 0.08) as i32).max(30);
    let frame_len = (EXPECTED_SAMPLE_RATE as usize) / 50; // 20ms
    let pad = (EXPECTED_SAMPLE_RATE as usize) / 10; // 100ms

    let mut first_active = None;
    let mut last_active = 0_usize;
    for (idx, chunk) in samples.chunks(frame_len).enumerate() {
        let frame_peak = chunk
            .iter()
            .fold(0_i32, |acc, &s| acc.max((s as i32).abs()));
        if frame_peak >= thresh {
            if first_active.is_none() {
                first_active = Some(idx * frame_len);
            }
            last_active = ((idx + 1) * frame_len).min(samples.len());
        }
    }

    match first_active {
        Some(start) => {
            let s = start.saturating_sub(pad);
            let e = (last_active + pad).min(samples.len());
            samples[s..e].to_vec()
        }
        None => Vec::new(),
    }
}

pub fn prepare_speech_samples_for_lid(
    app: &AppHandle,
    wav_path: &Path,
) -> Result<Vec<i16>, SttError> {
    let raw = read_wav_i16_16k_mono(wav_path)?;
    if raw.is_empty() {
        return Err(SttError::new(
            SttErrorCode::InvalidAudioFile,
            "No speech detected (recording is empty).",
        ));
    }

    let max_abs = raw.iter().fold(0_i32, |acc, &s| acc.max((s as i32).abs()));
    let peak = (max_abs as f32) / 32768.0;
    if peak < MIN_AUDIO_PEAK_NORMALIZED {
        return Err(SttError::new(
            SttErrorCode::InvalidAudioFile,
            "No speech detected (recording is silent or too quiet).",
        ));
    }

    // Normalize first so Silero VAD and LID see clean levels even on quiet laptop mics.
    let (norm_cow, _stats) =
        normalize_segment_samples(&raw, EXPECTED_SAMPLE_RATE, &NormalizationConfig::default());
    let norm = norm_cow.as_ref();

    let dylib_path = resolve_ort_dylib_path(app);
    let silero_path = resolve_silero_model_path(app);
    let mut speech = if dylib_path.is_file() && silero_path.is_file() {
        if let Ok(mut detector) = SileroVadDetector::from_paths(&dylib_path, &silero_path) {
            if let Ok(frames) = detector.detect_speech_frames(norm) {
                let segments =
                    SegmentPlanner::default().plan_vad_segments(&frames, norm.len(), EXPECTED_SAMPLE_RATE);
                if segments.is_empty() {
                    trim_silence_energy(norm)
                } else {
                    let mut collected = Vec::new();
                    for seg in segments {
                        if collected.len() >= MAX_LID_SAMPLES {
                            break;
                        }
                        let end = seg.end_sample.min(norm.len());
                        let start = seg.start_sample.min(end);
                        let take = (end - start).min(MAX_LID_SAMPLES - collected.len());
                        collected.extend_from_slice(&norm[start..start + take]);
                    }
                    collected
                }
            } else {
                trim_silence_energy(norm)
            }
        } else {
            trim_silence_energy(norm)
        }
    } else {
        trim_silence_energy(norm)
    };

    if speech.is_empty() {
        return Err(SttError::new(
            SttErrorCode::InvalidAudioFile,
            "No speech detected (recording is silent or too quiet).",
        ));
    }
    if speech.len() > MAX_LID_SAMPLES {
        speech.truncate(MAX_LID_SAMPLES);
    }
    Ok(speech)
}

fn parse_ambernet_labels(config_path: &Path) -> Result<Vec<String>, SttError> {
    let raw = fs::read_to_string(config_path).map_err(|err| {
        SttError::new(
            SttErrorCode::ModelNotFound,
            format!("Failed to read AmberNet config '{}': {err}", config_path.display()),
        )
    })?;
    let parsed: AmberNetConfig = serde_json::from_str(&raw).map_err(|err| {
        SttError::new(
            SttErrorCode::InternalError,
            format!("Invalid AmberNet config JSON: {err}"),
        )
    })?;
    if parsed.labels.is_empty() {
        return Err(SttError::new(
            SttErrorCode::InternalError,
            "AmberNet config contains no labels.",
        ));
    }
    Ok(parsed.labels)
}

fn softmax_top_label(logits: &[f32], labels: &[String]) -> Option<DetectedAudioLanguage> {
    if logits.is_empty() || labels.is_empty() {
        return None;
    }
    let count = logits.len().min(labels.len());
    let max_v = logits[..count]
        .iter()
        .copied()
        .fold(f32::NEG_INFINITY, f32::max);
    let mut exps = Vec::with_capacity(count);
    let mut sum = 0.0_f32;
    for &v in &logits[..count] {
        let e = (v - max_v).exp();
        sum += e;
        exps.push(e);
    }
    if sum <= 0.0 || !sum.is_finite() {
        return None;
    }
    let (best_idx, best_exp) = exps
        .iter()
        .copied()
        .enumerate()
        .max_by(|a, b| a.1.total_cmp(&b.1))?;
    Some(DetectedAudioLanguage {
        code: labels[best_idx].clone(),
        probability: best_exp / sum,
    })
}

pub fn detect_language_ambernet(
    dylib_path: &Path,
    model_path: &Path,
    config_path: &Path,
    speech_i16: &[i16],
) -> Result<DetectedAudioLanguage, SttError> {
    if !dylib_path.is_file() || !model_path.is_file() || !config_path.is_file() {
        return Err(SttError::new(
            SttErrorCode::ModelNotFound,
            "AmberNet LID model or ONNX Runtime not available.",
        ));
    }

    let env = get_or_init_ort_environment(dylib_path)
        .map_err(|err| SttError::new(SttErrorCode::InternalError, err.message))?;

    let cache = AMBERNET_CACHE.get_or_init(|| Mutex::new(None));
    let mut guard = cache.lock().map_err(|_| {
        SttError::new(SttErrorCode::InternalError, "AmberNet cache lock poisoned.")
    })?;

    let needs_reload = match guard.as_ref() {
        Some(cached) => cached.model_path != model_path,
        None => true,
    };
    if needs_reload {
        let labels = parse_ambernet_labels(config_path)?;
        let session = Session::builder(env)
            .map_err(|e| SttError::new(SttErrorCode::InternalError, format!("ORT builder error: {e}")))?
            .with_intra_threads(4)
            .map_err(|e| SttError::new(SttErrorCode::InternalError, format!("ORT threads error: {e}")))?
            .commit_from_file(model_path)
            .map_err(|e| {
                SttError::new(
                    SttErrorCode::InternalError,
                    format!("Failed to load AmberNet ONNX: {e}"),
                )
            })?;
        *guard = Some(CachedAmberNet {
            model_path: model_path.to_path_buf(),
            session,
            labels,
        });
    }

    let cached = guard.as_mut().ok_or_else(|| {
        SttError::new(SttErrorCode::InternalError, "AmberNet session missing.")
    })?;

    let audio_f32: Vec<f32> = speech_i16.iter().map(|&s| s as f32 / 32768.0).collect();
    let len_arr = [audio_f32.len() as i64];

    let audio_tensor = TensorRef::from_array_view(([1usize, audio_f32.len()], audio_f32.as_slice()))
        .map_err(|e| SttError::new(SttErrorCode::InternalError, format!("ORT tensor error: {e}")))?;
    let len_tensor = TensorRef::from_array_view(([1usize], len_arr.as_slice()))
        .map_err(|e| SttError::new(SttErrorCode::InternalError, format!("ORT len tensor error: {e}")))?;

    let outputs = cached
        .session
        .run(ort::inputs!["audio" => audio_tensor, "audio_len" => len_tensor])
        .map_err(|e| SttError::new(SttErrorCode::InternalError, format!("AmberNet run error: {e}")))?;

    let (_, logits) = outputs[0]
        .try_extract_tensor::<f32>()
        .map_err(|e| SttError::new(SttErrorCode::InternalError, format!("AmberNet logits error: {e}")))?;

    softmax_top_label(logits, &cached.labels).ok_or_else(|| {
        SttError::new(
            SttErrorCode::TranscriptionFailed,
            "AmberNet produced empty or invalid logits.",
        )
    })
}

fn write_temp_wav(samples: &[i16]) -> Result<TempWavGuard, SttError> {
    let id = TEMP_WAV_COUNTER.fetch_add(1, Ordering::Relaxed);
    let path = std::env::temp_dir().join(format!("dwani-lid-{}-{}.wav", std::process::id(), id));
    let spec = WavSpec {
        channels: 1,
        sample_rate: EXPECTED_SAMPLE_RATE,
        bits_per_sample: 16,
        sample_format: SampleFormat::Int,
    };
    let mut writer = WavWriter::create(&path, spec).map_err(|err| {
        SttError::new(
            SttErrorCode::InternalError,
            format!("Failed to create temp LID WAV: {err}"),
        )
    })?;
    for &s in samples {
        writer.write_sample(s).map_err(|err| {
            SttError::new(
                SttErrorCode::InternalError,
                format!("Failed to write temp LID WAV: {err}"),
            )
        })?;
    }
    writer.finalize().map_err(|err| {
        SttError::new(
            SttErrorCode::InternalError,
            format!("Failed to finalize temp LID WAV: {err}"),
        )
    })?;
    Ok(TempWavGuard(path))
}

pub fn detect_language_auto(
    app: &AppHandle,
    wav_path: &Path,
) -> Result<DetectedAudioLanguage, SttError> {
    let started = Instant::now();
    let speech = prepare_speech_samples_for_lid(app, wav_path)?;
    let min_prob = resolve_auto_detect_min_prob();

    let dylib_path = resolve_ort_dylib_path(app);
    let (amber_model, amber_cfg) = resolve_ambernet_paths(app);

    let mut amber_candidate: Option<DetectedAudioLanguage> = None;
    if dylib_path.is_file() && amber_model.is_file() && amber_cfg.is_file() {
        match detect_language_ambernet(&dylib_path, &amber_model, &amber_cfg, &speech) {
            Ok(det) => {
                crate::safe_log(&format!(
                    "[AUTO-DETECT:AMBERNET] code={} prob={:.3} min_prob={:.2} elapsed_ms={}",
                    det.code,
                    det.probability,
                    min_prob,
                    started.elapsed().as_millis()
                ));
                if is_supported_auto_detect_code(&det.code) && det.probability >= min_prob {
                    return Ok(det);
                }
                amber_candidate = Some(det);
            }
            Err(err) => {
                crate::safe_log(&format!(
                    "[AUTO-DETECT:AMBERNET] fallback to whisper ({})",
                    err.message
                ));
            }
        }
    }

    let temp_wav = write_temp_wav(&speech)?;
    let engine_path = WhisperProvider::resolve_engine_path(app);
    let model_path = WhisperProvider::resolve_model_path(app);
    let whisper_res = WhisperProvider::detect_language_from_wav(&engine_path, &model_path, &temp_wav.0);
    match whisper_res {
        Ok(det) => {
            crate::safe_log(&format!(
                "[AUTO-DETECT:WHISPER] code={} prob={:.3} min_prob={:.2} elapsed_ms={}",
                det.code,
                det.probability,
                min_prob,
                started.elapsed().as_millis()
            ));
            Ok(det)
        }
        Err(err) => {
            if let Some(det) = amber_candidate {
                Ok(det)
            } else {
                Err(err)
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn softmax_selects_highest_probability_label() {
        let labels = vec!["en".to_string(), "te".to_string(), "hi".to_string()];
        let logits = vec![1.0_f32, 4.5, 0.5];
        let res = softmax_top_label(&logits, &labels).expect("valid softmax");
        assert_eq!(res.code, "te");
        assert!(res.probability > 0.90);
    }

    #[test]
    fn trims_leading_and_trailing_silence() {
        let mut samples = vec![0_i16; 16_000];
        samples.extend(vec![4_000_i16; 8_000]);
        samples.extend(vec![0_i16; 16_000]);
        let trimmed = trim_silence_energy(&samples);
        assert!(trimmed.len() >= 8_000);
        assert!(trimmed.len() < 16_000);
    }

    #[test]
    fn ambernet_detects_short_telugu_if_model_installed() {
        let Ok(local_app_data) = std::env::var("LOCALAPPDATA") else {
            return;
        };
        let models_dir = PathBuf::from(&local_app_data).join("com.dwani.desktop").join("models");
        let model_path = models_dir.join(AMBERNET_MODEL_FILENAME);
        let cfg_path = models_dir.join(AMBERNET_CONFIG_FILENAME);
        let dylib_path = PathBuf::from(env!("CARGO_MANIFEST_DIR"))
            .join("bin")
            .join("sherpa-capi")
            .join("onnxruntime.dll");
        let wav_path = PathBuf::from(&local_app_data)
            .join("com.dwani.desktop")
            .join("recordings")
            .join("rec-1796106495453-6.wav"); // TG-BM-03 (4.07s Telugu)
        if !model_path.is_file() || !cfg_path.is_file() || !dylib_path.is_file() || !wav_path.is_file() {
            return;
        }
        let raw = read_wav_i16_16k_mono(&wav_path).expect("read TG-BM-03");
        let (norm, _) = normalize_segment_samples(&raw, EXPECTED_SAMPLE_RATE, &NormalizationConfig::default());
        let det = detect_language_ambernet(&dylib_path, &model_path, &cfg_path, norm.as_ref())
            .expect("ambernet detection");
        assert_eq!(det.code, "te");
        assert!(det.probability >= 0.90);
    }
}
