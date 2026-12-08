use std::fs;
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicU64, Ordering};
use std::sync::{Mutex, OnceLock};

use crate::audio_norm::{NormalizationConfig, log_normalization_stats, normalize_segment_samples};
use hound::{SampleFormat, WavReader, WavSpec, WavWriter};
use ort::environment::Environment;
use ort::session::Session;
use ort::value::Tensor;
use tauri::{AppHandle, Manager};

pub const EXPECTED_SAMPLE_RATE: u32 = 16_000;
pub const EXPECTED_CHANNELS: u16 = 1;
pub const EXPECTED_BITS_PER_SAMPLE: u16 = 16;
const SILERO_FRAME_SAMPLES: usize = 512;
const SILERO_CONTEXT_SAMPLES: usize = 64;
const SILERO_STATE_LEN: usize = 2 * 1 * 128;

static TEMP_DIR_COUNTER: AtomicU64 = AtomicU64::new(1);
static ORT_ENV: OnceLock<Environment> = OnceLock::new();
static ORT_ENV_INIT_LOCK: Mutex<()> = Mutex::new(());

pub(crate) fn get_or_init_ort_environment(dylib_path: &Path) -> Result<&'static Environment, VadError> {
    if let Some(env) = ORT_ENV.get() {
        return Ok(env);
    }

    let _guard = ORT_ENV_INIT_LOCK
        .lock()
        .map_err(|_| VadError::new("ONNX Runtime initialization lock poisoned"))?;

    if let Some(env) = ORT_ENV.get() {
        return Ok(env);
    }

    let env = ort::init_from(dylib_path)
        .map_err(|e| VadError::new(format!("Failed to load ONNX Runtime dylib: {e}")))?
        .with_name("dwani_silero_vad")
        .build()
        .map_err(|e| VadError::new(format!("Failed to build ORT environment: {e}")))?;

    let _ = ORT_ENV.set(env);
    ORT_ENV
        .get()
        .ok_or_else(|| VadError::new("Failed to store initialized ORT environment"))
}

#[derive(Debug, Clone)]
pub struct VadError {
    pub message: String,
}

impl VadError {
    pub fn new(message: impl Into<String>) -> Self {
        Self {
            message: message.into(),
        }
    }
}

impl std::fmt::Display for VadError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        write!(f, "{}", self.message)
    }
}

impl std::error::Error for VadError {}

#[derive(Debug, Clone, Copy)]
pub struct VadFrame {
    pub start_sample: usize,
    pub end_sample: usize,
    pub probability: f32,
    pub rms: f32,
}

pub trait VadDetector {
    fn sample_rate(&self) -> u32;
    fn frame_samples(&self) -> usize;
    fn detect_speech_frames(&mut self, samples: &[i16]) -> Result<Vec<VadFrame>, VadError>;
}

pub struct SileroVadDetector {
    session: Session,
}

impl SileroVadDetector {
    pub fn from_paths(dylib_path: &Path, model_path: &Path) -> Result<Self, VadError> {
        if !dylib_path.is_file() {
            return Err(VadError::new(format!(
                "ONNX Runtime library not found at '{}'",
                dylib_path.display()
            )));
        }
        if !model_path.is_file() {
            return Err(VadError::new(format!(
                "Silero VAD model not found at '{}'",
                model_path.display()
            )));
        }

        let env = get_or_init_ort_environment(dylib_path)?;

        let session = Session::builder(env)
            .map_err(|e| VadError::new(format!("Failed to create ORT session builder: {e}")))?
            .with_intra_threads(1)
            .map_err(|e| VadError::new(format!("Failed to set ORT intra threads: {e}")))?
            .commit_from_file(model_path)
            .map_err(|e| VadError::new(format!("Failed to load Silero VAD ONNX model: {e}")))?;

        Ok(Self { session })
    }
}

impl VadDetector for SileroVadDetector {
    fn sample_rate(&self) -> u32 {
        EXPECTED_SAMPLE_RATE
    }

    fn frame_samples(&self) -> usize {
        SILERO_FRAME_SAMPLES
    }

    fn detect_speech_frames(&mut self, samples: &[i16]) -> Result<Vec<VadFrame>, VadError> {
        if samples.is_empty() {
            return Ok(Vec::new());
        }

        let num_frames = (samples.len() + SILERO_FRAME_SAMPLES - 1) / SILERO_FRAME_SAMPLES;
        let mut frames = Vec::with_capacity(num_frames);
        let mut state = vec![0.0_f32; SILERO_STATE_LEN];
        let mut context = vec![0.0_f32; SILERO_CONTEXT_SAMPLES];

        for frame_idx in 0..num_frames {
            let start_sample = frame_idx * SILERO_FRAME_SAMPLES;
            let end_sample = (start_sample + SILERO_FRAME_SAMPLES).min(samples.len());

            let mut input_buf = vec![0.0_f32; SILERO_CONTEXT_SAMPLES + SILERO_FRAME_SAMPLES];
            input_buf[..SILERO_CONTEXT_SAMPLES].copy_from_slice(&context);

            let mut sq_sum = 0.0_f64;
            let slice = &samples[start_sample..end_sample];
            for (i, &s) in slice.iter().enumerate() {
                let f = (s as f32) / 32768.0_f32;
                input_buf[SILERO_CONTEXT_SAMPLES + i] = f;
                sq_sum += (f as f64) * (f as f64);
            }
            let rms = if slice.is_empty() {
                0.0
            } else {
                (sq_sum / slice.len() as f64).sqrt() as f32
            };

            context.copy_from_slice(
                &input_buf
                    [SILERO_CONTEXT_SAMPLES + SILERO_FRAME_SAMPLES - SILERO_CONTEXT_SAMPLES..],
            );

            let input_tensor = Tensor::from_array((
                [1_usize, SILERO_CONTEXT_SAMPLES + SILERO_FRAME_SAMPLES],
                input_buf,
            ))
            .map_err(|e| VadError::new(format!("Failed to build input tensor: {e}")))?;

            let state_tensor = Tensor::from_array(([2_usize, 1, 128], state.clone()))
                .map_err(|e| VadError::new(format!("Failed to build state tensor: {e}")))?;

            let sr_tensor = Tensor::from_array(([1_usize], vec![EXPECTED_SAMPLE_RATE as i64]))
                .map_err(|e| VadError::new(format!("Failed to build sr tensor: {e}")))?;

            let outputs = self
                .session
                .run(ort::inputs![
                    "input" => input_tensor,
                    "state" => state_tensor,
                    "sr" => sr_tensor,
                ])
                .map_err(|e| VadError::new(format!("Silero VAD inference failed: {e}")))?;

            let (_, prob_data) = outputs["output"]
                .try_extract_tensor::<f32>()
                .map_err(|e| VadError::new(format!("Failed to extract VAD probability: {e}")))?;
            let probability = *prob_data.first().unwrap_or(&0.0);

            let (_, next_state) = outputs["stateN"]
                .try_extract_tensor::<f32>()
                .map_err(|e| VadError::new(format!("Failed to extract VAD state: {e}")))?;
            if next_state.len() == SILERO_STATE_LEN {
                state.copy_from_slice(next_state);
            }

            frames.push(VadFrame {
                start_sample,
                end_sample,
                probability,
                rms,
            });
        }

        Ok(frames)
    }
}

#[derive(Debug, Clone)]
pub struct SegmentationConfig {
    pub start_threshold: f32,
    pub end_threshold: f32,
    pub min_silence_ms: u64,
    pub min_segment_ms: u64,
    pub merge_target_ms: u64,
    pub target_segment_ms: u64,
    pub hard_max_segment_ms: u64,
    pub pre_pad_ms: u64,
    pub post_pad_ms: u64,
    pub forced_overlap_ms: u64,
    pub bypass_max_duration_ms: u64,
}

impl Default for SegmentationConfig {
    fn default() -> Self {
        Self {
            start_threshold: 0.50,
            end_threshold: 0.35,
            min_silence_ms: 400,
            min_segment_ms: 3_000,
            merge_target_ms: 4_000,
            target_segment_ms: 12_000,
            hard_max_segment_ms: 15_000,
            pre_pad_ms: 180,
            post_pad_ms: 220,
            forced_overlap_ms: 400,
            bypass_max_duration_ms: 15_000,
        }
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct PlannedSegment {
    pub index: usize,
    pub start_sample: usize,
    pub end_sample: usize,
    pub start_ms: u64,
    pub end_ms: u64,
    pub has_leading_overlap: bool,
    pub forced_split: bool,
}

#[derive(Debug, Clone, Copy)]
struct SpeechRegion {
    start_sample: usize,
    end_sample: usize,
    has_leading_overlap: bool,
    forced_split: bool,
}

pub struct SegmentPlanner {
    pub config: SegmentationConfig,
}

impl Default for SegmentPlanner {
    fn default() -> Self {
        Self {
            config: SegmentationConfig::default(),
        }
    }
}

impl SegmentPlanner {
    pub fn new(config: SegmentationConfig) -> Self {
        Self { config }
    }

    pub fn plan_fixed_segments(
        total_samples: usize,
        sample_rate: u32,
        window_ms: u64,
        overlap_ms: u64,
    ) -> Vec<PlannedSegment> {
        if total_samples == 0 || sample_rate == 0 {
            return Vec::new();
        }
        let window_samples = ms_to_samples(window_ms, sample_rate).max(1);
        let overlap_samples = ms_to_samples(overlap_ms, sample_rate).min(window_samples / 2);
        let step = (window_samples - overlap_samples).max(1);

        let mut out = Vec::new();
        let mut start = 0_usize;
        let mut idx = 0_usize;
        while start < total_samples {
            let end = (start + window_samples).min(total_samples);
            out.push(PlannedSegment {
                index: idx,
                start_sample: start,
                end_sample: end,
                start_ms: samples_to_ms(start, sample_rate),
                end_ms: samples_to_ms(end, sample_rate),
                has_leading_overlap: idx > 0 && overlap_samples > 0,
                forced_split: end < total_samples,
            });
            if end == total_samples {
                break;
            }
            start += step;
            idx += 1;
        }
        out
    }

    pub fn plan_vad_segments(
        &self,
        frames: &[VadFrame],
        total_samples: usize,
        sample_rate: u32,
    ) -> Vec<PlannedSegment> {
        if total_samples == 0 || sample_rate == 0 {
            return Vec::new();
        }

        let total_ms = samples_to_ms(total_samples, sample_rate);
        if total_ms <= self.config.bypass_max_duration_ms || frames.is_empty() {
            return vec![PlannedSegment {
                index: 0,
                start_sample: 0,
                end_sample: total_samples,
                start_ms: 0,
                end_ms: total_ms,
                has_leading_overlap: false,
                forced_split: false,
            }];
        }

        let min_silence_samples = ms_to_samples(self.config.min_silence_ms, sample_rate);
        let min_segment_samples = ms_to_samples(self.config.min_segment_ms, sample_rate);
        let merge_target_samples = ms_to_samples(self.config.merge_target_ms, sample_rate);
        let target_samples = ms_to_samples(self.config.target_segment_ms, sample_rate);
        let hard_max_samples = ms_to_samples(self.config.hard_max_segment_ms, sample_rate);
        let pre_pad_samples = ms_to_samples(self.config.pre_pad_ms, sample_rate);
        let post_pad_samples = ms_to_samples(self.config.post_pad_ms, sample_rate);
        let forced_overlap_samples = ms_to_samples(self.config.forced_overlap_ms, sample_rate);

        // Step 1: Hysteresis speech detection across VAD frames.
        let mut raw_islands: Vec<SpeechRegion> = Vec::new();
        let mut in_speech = false;
        let mut cur_start = 0_usize;
        let mut last_speech_end = 0_usize;

        for frame in frames {
            if !in_speech {
                if frame.probability >= self.config.start_threshold {
                    in_speech = true;
                    cur_start = frame.start_sample;
                    last_speech_end = frame.end_sample;
                }
            } else if frame.probability >= self.config.end_threshold {
                last_speech_end = frame.end_sample;
            } else if frame.end_sample.saturating_sub(last_speech_end) >= min_silence_samples {
                raw_islands.push(SpeechRegion {
                    start_sample: cur_start,
                    end_sample: last_speech_end,
                    has_leading_overlap: false,
                    forced_split: false,
                });
                in_speech = false;
            }
        }
        if in_speech {
            raw_islands.push(SpeechRegion {
                start_sample: cur_start,
                end_sample: last_speech_end.min(total_samples),
                has_leading_overlap: false,
                forced_split: false,
            });
        }

        if raw_islands.is_empty() {
            // Fallback to full audio (or split if > hard_max) so no audio is silently lost.
            raw_islands.push(SpeechRegion {
                start_sample: 0,
                end_sample: total_samples,
                has_leading_overlap: false,
                forced_split: false,
            });
        }

        // Step 2: Merge short speech islands up to target_segment_ms (and at least merge_target_ms where practical).
        let mut merged: Vec<SpeechRegion> = Vec::with_capacity(raw_islands.len());
        for island in raw_islands {
            if let Some(prev) = merged.last_mut() {
                let combined_span = island.end_sample.saturating_sub(prev.start_sample);
                let prev_len = prev.end_sample.saturating_sub(prev.start_sample);
                let cur_len = island.end_sample.saturating_sub(island.start_sample);
                let should_merge = combined_span <= target_samples
                    && (prev_len < merge_target_samples || cur_len < min_segment_samples);
                if should_merge {
                    prev.end_sample = island.end_sample;
                    continue;
                }
            }
            merged.push(island);
        }

        // Merge a trailing short island into the previous segment if it fits within hard_max_samples.
        if merged.len() >= 2 {
            let last_len = merged[merged.len() - 1]
                .end_sample
                .saturating_sub(merged[merged.len() - 1].start_sample);
            if last_len < min_segment_samples {
                let last_end = merged[merged.len() - 1].end_sample;
                let prev_start = merged[merged.len() - 2].start_sample;
                if last_end.saturating_sub(prev_start) <= hard_max_samples {
                    merged.pop();
                    if let Some(prev) = merged.last_mut() {
                        prev.end_sample = last_end;
                    }
                }
            }
        }

        // Step 3: Split any segment exceeding hard_max_samples using energy/VAD valleys or forced overlap.
        let mut bounded: Vec<SpeechRegion> = Vec::with_capacity(merged.len());
        let soft_split_min = ms_to_samples(10_000, sample_rate).min(hard_max_samples * 2 / 3);
        for region in merged {
            let mut cursor = region.start_sample;
            let mut leading_overlap = region.has_leading_overlap;
            while region.end_sample.saturating_sub(cursor) > hard_max_samples {
                let search_start = cursor + soft_split_min;
                let search_end = (cursor + hard_max_samples).min(region.end_sample);

                let best_frame = frames
                    .iter()
                    .filter(|f| f.start_sample >= search_start && f.end_sample <= search_end)
                    .min_by(|a, b| {
                        let score_a = a.probability * 0.5 + a.rms * 10.0;
                        let score_b = b.probability * 0.5 + b.rms * 10.0;
                        score_a.total_cmp(&score_b)
                    });

                let (split_at, is_clean_valley) = match best_frame {
                    Some(f) if f.probability < self.config.end_threshold => {
                        ((f.start_sample + f.end_sample) / 2, true)
                    }
                    Some(f) => ((f.start_sample + f.end_sample) / 2, false),
                    None => (search_end, false),
                };

                bounded.push(SpeechRegion {
                    start_sample: cursor,
                    end_sample: split_at,
                    has_leading_overlap: leading_overlap,
                    forced_split: !is_clean_valley,
                });

                if is_clean_valley {
                    cursor = split_at;
                    leading_overlap = false;
                } else {
                    cursor = split_at.saturating_sub(forced_overlap_samples);
                    leading_overlap = true;
                }
            }

            bounded.push(SpeechRegion {
                start_sample: cursor,
                end_sample: region.end_sample,
                has_leading_overlap: leading_overlap,
                forced_split: false,
            });
        }

        // Step 4: Apply pre/post padding to clean boundaries without creating accidental overlap.
        let mut planned: Vec<PlannedSegment> = Vec::with_capacity(bounded.len());
        for (idx, region) in bounded.iter().enumerate() {
            let mut start = if region.has_leading_overlap {
                region.start_sample
            } else {
                region.start_sample.saturating_sub(pre_pad_samples)
            };
            let mut end = if region.forced_split {
                region.end_sample
            } else {
                (region.end_sample + post_pad_samples).min(total_samples)
            };

            if let Some(prev) = planned.last_mut() {
                if !region.has_leading_overlap && start < prev.end_sample {
                    let midpoint = (prev.end_sample + start) / 2;
                    prev.end_sample = midpoint;
                    prev.end_ms = samples_to_ms(midpoint, sample_rate);
                    start = midpoint;
                }
            }
            if end < start {
                end = start;
            }

            planned.push(PlannedSegment {
                index: idx,
                start_sample: start,
                end_sample: end,
                start_ms: samples_to_ms(start, sample_rate),
                end_ms: samples_to_ms(end, sample_rate),
                has_leading_overlap: region.has_leading_overlap,
                forced_split: region.forced_split,
            });
        }

        planned
    }
}

pub struct TemporarySegmentFile {
    pub segment: PlannedSegment,
    pub path: PathBuf,
}

pub struct TemporarySegmentWriter {
    dir: PathBuf,
}

impl TemporarySegmentWriter {
    pub fn new(cache_root: &Path) -> Result<Self, VadError> {
        let id = TEMP_DIR_COUNTER.fetch_add(1, Ordering::Relaxed);
        let dir = cache_root
            .join("segments")
            .join(format!("seg-{}-{}", std::process::id(), id));
        fs::create_dir_all(&dir).map_err(|e| {
            VadError::new(format!(
                "Failed to create temp segment directory '{}': {e}",
                dir.display()
            ))
        })?;
        Ok(Self { dir })
    }

    pub fn dir(&self) -> &Path {
        &self.dir
    }

    pub fn write_segments(
        &self,
        samples: &[i16],
        sample_rate: u32,
        segments: &[PlannedSegment],
    ) -> Result<Vec<TemporarySegmentFile>, VadError> {
        self.write_segments_with_optional_normalization(samples, sample_rate, segments, false)
    }

    pub fn write_segments_with_optional_normalization(
        &self,
        samples: &[i16],
        sample_rate: u32,
        segments: &[PlannedSegment],
        normalize: bool,
    ) -> Result<Vec<TemporarySegmentFile>, VadError> {
        let spec = WavSpec {
            channels: EXPECTED_CHANNELS,
            sample_rate,
            bits_per_sample: EXPECTED_BITS_PER_SAMPLE,
            sample_format: SampleFormat::Int,
        };
        let norm_cfg = NormalizationConfig::default();

        let mut files = Vec::with_capacity(segments.len());
        for seg in segments {
            let file_path = self.dir.join(format!("seg_{:03}.wav", seg.index));
            let mut writer = WavWriter::create(&file_path, spec).map_err(|e| {
                VadError::new(format!(
                    "Failed to create segment WAV '{}': {e}",
                    file_path.display()
                ))
            })?;

            let end = seg.end_sample.min(samples.len());
            let start = seg.start_sample.min(end);
            let raw_slice = &samples[start..end];
            let slice_to_write = if normalize {
                let (normalized, stats) =
                    normalize_segment_samples(raw_slice, sample_rate, &norm_cfg);
                log_normalization_stats(seg.index, &stats);
                normalized
            } else {
                std::borrow::Cow::Borrowed(raw_slice)
            };

            for &sample in slice_to_write.as_ref() {
                writer.write_sample(sample).map_err(|e| {
                    VadError::new(format!(
                        "Failed to write sample to '{}': {e}",
                        file_path.display()
                    ))
                })?;
            }
            writer.finalize().map_err(|e| {
                VadError::new(format!(
                    "Failed to finalize segment WAV '{}': {e}",
                    file_path.display()
                ))
            })?;

            files.push(TemporarySegmentFile {
                segment: seg.clone(),
                path: file_path,
            });
        }
        Ok(files)
    }
}

impl Drop for TemporarySegmentWriter {
    fn drop(&mut self) {
        if let Err(err) = fs::remove_dir_all(&self.dir) {
            eprintln!(
                "Warning: failed to remove temporary segment directory '{}': {err}",
                self.dir.display()
            );
        }
    }
}

pub fn cleanup_stale_segment_dirs(cache_root: &Path) {
    let segments_dir = cache_root.join("segments");
    let Ok(entries) = fs::read_dir(&segments_dir) else {
        return;
    };
    for entry in entries.flatten() {
        let path = entry.path();
        let is_dwani_seg_dir = path.is_dir()
            && path
                .file_name()
                .and_then(|n| n.to_str())
                .is_some_and(|name| name.starts_with("seg-"));
        if is_dwani_seg_dir {
            if let Err(err) = fs::remove_dir_all(&path) {
                eprintln!(
                    "Warning: failed to clean stale segment directory '{}': {err}",
                    path.display()
                );
            }
        }
    }
}

pub fn resolve_ort_dylib_path(app: &AppHandle) -> PathBuf {
    if let Ok(env_path) = std::env::var("DWANI_ORT_DYLIB") {
        let p = PathBuf::from(env_path);
        if p.is_file() {
            return p;
        }
    }
    if let Ok(res_dir) = app.path().resource_dir() {
        let bundled = res_dir.join("resources").join("onnxruntime.dll");
        if bundled.is_file() {
            return bundled;
        }
        let bundled_root = res_dir.join("onnxruntime.dll");
        if bundled_root.is_file() {
            return bundled_root;
        }
    }
    if let Ok(data_dir) = app.path().app_local_data_dir() {
        let local_bin = data_dir.join("bin").join("onnxruntime.dll");
        if local_bin.is_file() {
            return local_bin;
        }
    }
    if let Ok(exe) = std::env::current_exe() {
        if let Some(parent) = exe.parent() {
            let beside_exe = parent.join("onnxruntime.dll");
            if beside_exe.is_file() {
                return beside_exe;
            }
        }
    }
    PathBuf::from("onnxruntime.dll")
}

pub fn resolve_silero_model_path(app: &AppHandle) -> PathBuf {
    if let Ok(env_path) = std::env::var("DWANI_SILERO_VAD_MODEL") {
        let p = PathBuf::from(env_path);
        if p.is_file() {
            return p;
        }
    }
    if let Ok(res_dir) = app.path().resource_dir() {
        let bundled = res_dir.join("resources").join("silero_vad.onnx");
        if bundled.is_file() {
            return bundled;
        }
        let bundled_root = res_dir.join("silero_vad.onnx");
        if bundled_root.is_file() {
            return bundled_root;
        }
    }
    if let Ok(data_dir) = app.path().app_local_data_dir() {
        let local_model = data_dir.join("models").join("silero_vad.onnx");
        if local_model.is_file() {
            return local_model;
        }
    }
    PathBuf::from("silero_vad.onnx")
}

pub fn read_wav_duration_ms(wav_path: &Path) -> Result<(u64, u32), VadError> {
    let reader = WavReader::open(wav_path)
        .map_err(|e| VadError::new(format!("Failed to open WAV '{}': {e}", wav_path.display())))?;
    let spec = reader.spec();
    if spec.sample_rate == 0 || spec.channels == 0 {
        return Err(VadError::new("Invalid WAV header sample rate or channels"));
    }
    let total_frames = reader.len() / spec.channels as u32;
    let duration_ms = ((total_frames as u128 * 1_000) / spec.sample_rate as u128) as u64;
    Ok((duration_ms, spec.sample_rate))
}

#[derive(Debug, Clone)]
pub struct SegmentTranscript {
    pub index: usize,
    pub start_ms: u64,
    pub end_ms: u64,
    pub has_leading_overlap: bool,
    pub text: String,
}

pub struct TranscriptAssembler;

impl TranscriptAssembler {
    pub fn assemble(mut segments: Vec<SegmentTranscript>) -> String {
        segments.sort_by_key(|s| s.index);

        let mut words: Vec<String> = Vec::new();
        for seg in segments {
            let trimmed = seg.text.trim();
            if trimmed.is_empty() {
                continue;
            }
            let seg_words: Vec<String> = trimmed.split_whitespace().map(str::to_string).collect();
            if seg_words.is_empty() {
                continue;
            }

            if seg.has_leading_overlap && !words.is_empty() {
                let max_k = words.len().min(seg_words.len()).min(2);
                let mut overlap_k = 0;
                for k in (1..=max_k).rev() {
                    if words[words.len() - k..] == seg_words[..k] {
                        overlap_k = k;
                        break;
                    }
                }
                words.extend(seg_words.into_iter().skip(overlap_k));
            } else {
                words.extend(seg_words);
            }
        }
        words.join(" ")
    }
}

pub fn read_pcm16_mono_wav(wav_path: &Path) -> Result<(Vec<i16>, u32), VadError> {
    let mut reader = WavReader::open(wav_path)
        .map_err(|e| VadError::new(format!("Failed to open WAV '{}': {e}", wav_path.display())))?;
    let spec = reader.spec();
    if spec.sample_rate != EXPECTED_SAMPLE_RATE
        || spec.channels != EXPECTED_CHANNELS
        || spec.bits_per_sample != EXPECTED_BITS_PER_SAMPLE
        || spec.sample_format != SampleFormat::Int
    {
        return Err(VadError::new(format!(
            "Expected 16 kHz mono PCM16 WAV, got {} Hz {} ch {}-bit {:?}",
            spec.sample_rate, spec.channels, spec.bits_per_sample, spec.sample_format
        )));
    }
    let samples: Result<Vec<i16>, _> = reader.samples::<i16>().collect();
    let samples =
        samples.map_err(|e| VadError::new(format!("Failed to decode WAV samples: {e}")))?;
    Ok((samples, spec.sample_rate))
}

fn ms_to_samples(ms: u64, sample_rate: u32) -> usize {
    ((ms as u128 * sample_rate as u128) / 1_000) as usize
}

fn samples_to_ms(samples: usize, sample_rate: u32) -> u64 {
    if sample_rate == 0 {
        return 0;
    }
    ((samples as u128 * 1_000) / sample_rate as u128) as u64
}

#[cfg(test)]
mod tests {
    use super::*;

    fn make_frames(pattern: &[(usize, f32, f32)]) -> Vec<VadFrame> {
        let mut out = Vec::new();
        let mut cursor = 0_usize;
        for &(count, prob, rms) in pattern {
            for _ in 0..count {
                out.push(VadFrame {
                    start_sample: cursor,
                    end_sample: cursor + SILERO_FRAME_SAMPLES,
                    probability: prob,
                    rms,
                });
                cursor += SILERO_FRAME_SAMPLES;
            }
        }
        out
    }

    #[test]
    fn bypasses_recordings_at_or_under_15_seconds() {
        let planner = SegmentPlanner::default();
        let total_samples = 12 * EXPECTED_SAMPLE_RATE as usize;
        let frames = make_frames(&[(375, 0.9, 0.1)]);
        let plan = planner.plan_vad_segments(&frames, total_samples, EXPECTED_SAMPLE_RATE);

        assert_eq!(plan.len(), 1);
        assert_eq!(plan[0].start_sample, 0);
        assert_eq!(plan[0].end_sample, total_samples);
        assert!(!plan[0].has_leading_overlap);
    }

    #[test]
    fn merges_short_islands_and_splits_on_real_silence() {
        let planner = SegmentPlanner::default();
        // ~31.25 frames per second at 512 samples / 16kHz.
        // 2s speech + 0.6s silence + 3s speech + 1.0s silence + 12s speech (> 15s total)
        let frames = make_frames(&[
            (64, 0.9, 0.1),   // ~2.05s speech
            (20, 0.1, 0.002), // ~0.64s silence
            (96, 0.9, 0.1),   // ~3.07s speech (merged with first -> ~5.76s)
            (32, 0.1, 0.002), // ~1.02s silence
            (375, 0.9, 0.1),  // ~12.0s speech
        ]);
        let total_samples = frames.last().unwrap().end_sample;
        let plan = planner.plan_vad_segments(&frames, total_samples, EXPECTED_SAMPLE_RATE);

        assert_eq!(plan.len(), 2);
        assert!(!plan[0].has_leading_overlap);
        assert!(!plan[1].has_leading_overlap);
        assert!(plan[1].start_sample >= plan[0].end_sample);
    }

    #[test]
    fn forces_overlap_split_when_continuous_speech_exceeds_hard_max() {
        let planner = SegmentPlanner::default();
        // 20 seconds of continuous high-prob, high-rms speech
        let frames = make_frames(&[(625, 0.95, 0.2)]);
        let total_samples = frames.last().unwrap().end_sample;
        let plan = planner.plan_vad_segments(&frames, total_samples, EXPECTED_SAMPLE_RATE);

        assert_eq!(plan.len(), 2);
        assert!(plan[1].has_leading_overlap);
        assert!(plan[1].start_sample < plan[0].end_sample);
    }

    #[test]
    fn cleans_temporary_segment_directory_on_drop() {
        let temp_root = std::env::temp_dir().join("dwani_vad_test_cleanup");
        let dir_path;
        {
            let writer = TemporarySegmentWriter::new(&temp_root).unwrap();
            dir_path = writer.dir().to_path_buf();
            let samples = vec![100_i16; 16_000];
            let segs = vec![PlannedSegment {
                index: 0,
                start_sample: 0,
                end_sample: 16_000,
                start_ms: 0,
                end_ms: 1_000,
                has_leading_overlap: false,
                forced_split: false,
            }];
            let files = writer.write_segments(&samples, 16_000, &segs).unwrap();
            assert_eq!(files.len(), 1);
            assert!(files[0].path.is_file());
        }
        assert!(!dir_path.exists());
        let _ = fs::remove_dir_all(&temp_root);
    }

    #[test]
    fn assembles_segments_in_order_and_deduplicates_forced_overlap() {
        let assembled = TranscriptAssembler::assemble(vec![
            SegmentTranscript {
                index: 1,
                start_ms: 14_600,
                end_ms: 20_000,
                has_leading_overlap: true,
                text: "ప్రాజెక్ట్ లో వర్క్ చేస్తున్నాను".to_string(),
            },
            SegmentTranscript {
                index: 0,
                start_ms: 0,
                end_ms: 15_000,
                has_leading_overlap: false,
                text: "నేను ఈ ప్రాజెక్ట్ లో".to_string(),
            },
        ]);
        assert_eq!(assembled, "నేను ఈ ప్రాజెక్ట్ లో వర్క్ చేస్తున్నాను");
    }

    #[test]
    fn errors_cleanly_when_onnx_runtime_or_silero_model_is_missing_or_corrupt() {
        let temp_root = std::env::temp_dir().join("dwani_vad_err_test");
        let _ = fs::create_dir_all(&temp_root);
        let missing_dylib = temp_root.join("missing_onnxruntime.dll");
        let missing_model = temp_root.join("missing_silero.onnx");

        let err_dylib = SileroVadDetector::from_paths(&missing_dylib, &missing_model)
            .err()
            .expect("missing dylib must return VadError");
        assert!(err_dylib.message.contains("ONNX Runtime library not found"));

        // Create a dummy dylib file and missing model file
        let dummy_dylib = temp_root.join("dummy_ort.dll");
        fs::write(&dummy_dylib, b"not a dll").unwrap();
        let err_model = SileroVadDetector::from_paths(&dummy_dylib, &missing_model)
            .err()
            .expect("missing model must return VadError");
        assert!(err_model.message.contains("Silero VAD model not found"));

        // Corrupt model file with real onnxruntime if present, or dummy dylib
        let corrupt_model = temp_root.join("corrupt_silero.onnx");
        fs::write(&corrupt_model, b"corrupt onnx bytes").unwrap();
        let err_corrupt = SileroVadDetector::from_paths(&dummy_dylib, &corrupt_model)
            .err()
            .expect("corrupt model/dylib must return VadError");
        assert!(!err_corrupt.message.is_empty());

        let _ = fs::remove_dir_all(&temp_root);
    }

    #[test]
    fn cleans_only_stale_dwani_segment_dirs_on_startup() {
        let temp_root = std::env::temp_dir().join("dwani_vad_stale_cleanup");
        let segs_dir = temp_root.join("segments");
        let stale_dir = segs_dir.join("seg-99999-1");
        let other_dir = segs_dir.join("keep_me");
        let recordings_dir = temp_root.join("recordings");
        fs::create_dir_all(&stale_dir).unwrap();
        fs::create_dir_all(&other_dir).unwrap();
        fs::create_dir_all(&recordings_dir).unwrap();
        fs::write(stale_dir.join("seg_000.wav"), b"temp").unwrap();
        fs::write(recordings_dir.join("rec-1.wav"), b"orig").unwrap();

        cleanup_stale_segment_dirs(&temp_root);

        assert!(!stale_dir.exists());
        assert!(other_dir.exists());
        assert!(recordings_dir.join("rec-1.wav").is_file());
        let _ = fs::remove_dir_all(&temp_root);
    }

    #[test]
    fn fixed_window_fallback_produces_ordered_overlapping_segments() {
        let total_samples = 25 * EXPECTED_SAMPLE_RATE as usize;
        let segs =
            SegmentPlanner::plan_fixed_segments(total_samples, EXPECTED_SAMPLE_RATE, 10_000, 400);
        assert_eq!(segs.len(), 3);
        assert!(!segs[0].has_leading_overlap);
        assert!(segs[1].has_leading_overlap);
        assert!(segs[2].has_leading_overlap);
        assert_eq!(segs[2].end_sample, total_samples);
    }

    #[test]
    fn reads_wav_duration_from_header_without_loading_samples() {
        let temp_root = std::env::temp_dir().join("dwani_vad_dur_test");
        fs::create_dir_all(&temp_root).unwrap();
        let wav_path = temp_root.join("sample_2s.wav");
        let spec = WavSpec {
            channels: 1,
            sample_rate: 16_000,
            bits_per_sample: 16,
            sample_format: SampleFormat::Int,
        };
        let mut writer = WavWriter::create(&wav_path, spec).unwrap();
        for _ in 0..32_000 {
            writer.write_sample(0_i16).unwrap();
        }
        writer.finalize().unwrap();

        let (dur_ms, sr) = read_wav_duration_ms(&wav_path).unwrap();
        assert_eq!(sr, 16_000);
        assert_eq!(dur_ms, 2_000);
        let _ = fs::remove_dir_all(&temp_root);
    }

    #[test]
    fn reuses_ort_environment_across_repeated_and_concurrent_silero_instances() {
        let manifest_dir = Path::new(env!("CARGO_MANIFEST_DIR"));
        let dylib = manifest_dir.join("resources").join("onnxruntime.dll");
        let model = manifest_dir.join("resources").join("silero_vad.onnx");
        assert!(dylib.is_file(), "expected bundled onnxruntime.dll");
        assert!(model.is_file(), "expected bundled silero_vad.onnx");

        let samples = vec![0_i16; 16_000];
        for _ in 0..5 {
            let mut detector = SileroVadDetector::from_paths(&dylib, &model)
                .expect("repeated Silero initialization in same process must succeed");
            let frames = detector
                .detect_speech_frames(&samples)
                .expect("Silero frame detection must succeed");
            assert!(!frames.is_empty());
        }

        let handles: Vec<_> = (0..3)
            .map(|_| {
                let d = dylib.clone();
                let m = model.clone();
                std::thread::spawn(move || {
                    let mut detector = SileroVadDetector::from_paths(&d, &m)
                        .expect("concurrent Silero initialization must reuse ORT env");
                    let frames = detector.detect_speech_frames(&vec![0_i16; 4_096]).unwrap();
                    assert!(!frames.is_empty());
                })
            })
            .collect();
        for h in handles {
            h.join().unwrap();
        }
    }
}
