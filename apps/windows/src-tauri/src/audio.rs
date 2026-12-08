use std::fs::{self, File};
use std::io::{BufWriter, Read};
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicBool, AtomicU64, Ordering};
use std::sync::{Arc, Mutex, mpsc};
use std::thread::{self, JoinHandle};
use std::time::{Duration, Instant, SystemTime, UNIX_EPOCH};

use cpal::traits::{DeviceTrait, HostTrait, StreamTrait};
use cpal::{BuildStreamError, DefaultStreamConfigError, SampleFormat, Stream, StreamError};
use hound::{WavSpec, WavWriter};
use rubato::{FftFixedIn, Resampler};
use serde::Serialize;
use tauri::{AppHandle, Emitter, Manager};
use tauri_plugin_opener::OpenerExt;

const TARGET_SAMPLE_RATE: u32 = 16_000;
const TARGET_CHANNELS: u16 = 1;
const RESAMPLER_CHUNK_SIZE: usize = 1024;
const AUDIO_CHANNEL_CAPACITY: usize = 256;
const LEVEL_EMIT_INTERVAL: Duration = Duration::from_millis(40);

static RECORDING_COUNTER: AtomicU64 = AtomicU64::new(1);

/// Failed transcriptions remain available for an in-session retry. The retry
/// state is not persisted, so remove orphaned recordings from previous sessions
/// after a bounded retention window.
pub const FAILED_RECORDING_RETENTION: Duration = Duration::from_secs(24 * 60 * 60);

pub fn cleanup_stale_recordings(cache_root: &Path, now: SystemTime) {
    let recordings_dir = cache_root.join("recordings");
    let Ok(entries) = fs::read_dir(&recordings_dir) else {
        return;
    };

    for entry in entries.flatten() {
        let path = entry.path();
        let name = path.file_name().and_then(|n| n.to_str()).unwrap_or_default();
        if !name.starts_with("rec-") || path.extension().and_then(|e| e.to_str()) != Some("wav") {
            continue;
        }

        let Ok(file_type) = entry.file_type() else {
            continue;
        };
        if !file_type.is_file() {
            continue;
        }

        let Ok(metadata) = entry.metadata() else {
            continue;
        };
        let Ok(modified) = metadata.modified() else {
            continue;
        };
        let age = now.duration_since(modified).unwrap_or_default();
        if age < FAILED_RECORDING_RETENTION {
            continue;
        }

        if let Err(err) = fs::remove_file(&path) {
            eprintln!(
                "Warning: failed to remove expired recording '{}': {err}",
                path.display()
            );
        }
    }
}

#[derive(Debug, Clone, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum AudioErrorCode {
    NoMicrophoneFound,
    MicrophoneAccessDenied,
    DeviceDisconnected,
    UnsupportedSampleFormat,
    RecordingAlreadyActive,
    RecordingNotActive,
    AudioBufferOverrun,
    AudioStreamFailure,
    FileWriteFailure,
    InternalError,
}

#[derive(Debug, Clone, Serialize)]
pub struct AudioError {
    pub code: AudioErrorCode,
    pub message: String,
}

impl AudioError {
    fn new(code: AudioErrorCode, message: impl Into<String>) -> Self {
        Self {
            code,
            message: message.into(),
        }
    }
}

impl std::fmt::Display for AudioError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        write!(f, "{:?}: {}", self.code, self.message)
    }
}

impl std::error::Error for AudioError {}

#[derive(Debug, Clone, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct InputDeviceInfo {
    pub name: String,
    pub is_default: bool,
    pub sample_rate: Option<u32>,
    pub channels: Option<u16>,
}

#[derive(Debug, Clone, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct RecordingStarted {
    pub file_path: String,
    pub device_name: String,
    pub input_sample_rate: u32,
    pub input_channels: u16,
    pub target_sample_rate: u32,
    pub target_channels: u16,
}

#[derive(Debug, Clone, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct RecordingResult {
    pub file_path: String,
    pub duration_ms: u64,
    pub sample_rate: u32,
    pub channels: u16,
    pub size_bytes: u64,
}

#[derive(Debug, Clone, Serialize)]
#[serde(rename_all = "camelCase")]
struct AudioLevelPayload {
    level: f32,
}

enum WorkerCommand {
    Start {
        device_name: Option<String>,
        recordings_dir: PathBuf,
        app_handle: AppHandle,
        reply: mpsc::Sender<Result<RecordingStarted, AudioError>>,
    },
    Stop {
        reply: mpsc::Sender<Result<RecordingResult, AudioError>>,
    },
    Cancel {
        reply: mpsc::Sender<Result<(), AudioError>>,
    },
    ListDevices {
        reply: mpsc::Sender<Result<Vec<InputDeviceInfo>, AudioError>>,
    },
}

struct WriterSummary {
    sample_count: u64,
    size_bytes: u64,
}

struct ActiveSession {
    stream: Stream,
    file_path: PathBuf,
    cancel_flag: Arc<AtomicBool>,
    overrun_flag: Arc<AtomicBool>,
    stream_error: Arc<Mutex<Option<AudioError>>>,
    writer_handle: JoinHandle<Result<WriterSummary, AudioError>>,
}

struct WorkerHandle {
    cmd_tx: Mutex<mpsc::Sender<WorkerCommand>>,
    worker_join: Mutex<Option<JoinHandle<()>>>,
}

impl Drop for WorkerHandle {
    fn drop(&mut self) {
        // Closing cmd_tx signals audio_worker_loop to exit and clean up any active session.
        if let Ok(mut guard) = self.worker_join.lock() {
            if let Some(handle) = guard.take() {
                let (dummy_tx, _) = mpsc::channel();
                if let Ok(mut tx) = self.cmd_tx.lock() {
                    *tx = dummy_tx;
                }
                let _ = handle.join();
            }
        }
    }
}

/// Thread-safe handle stored in Tauri managed state.
///
/// The non-`Send` `cpal::Stream` is owned exclusively by the dedicated
/// `dwani-audio-worker` thread and is never stored inside Tauri state.
#[derive(Clone)]
pub struct AudioRecorderState {
    inner: Arc<WorkerHandle>,
}

impl AudioRecorderState {
    pub fn new() -> Self {
        let (cmd_tx, cmd_rx) = mpsc::channel::<WorkerCommand>();

        let join = thread::Builder::new()
            .name("dwani-audio-worker".to_string())
            .spawn(move || audio_worker_loop(cmd_rx))
            .expect("failed to spawn dwani-audio-worker thread");

        Self {
            inner: Arc::new(WorkerHandle {
                cmd_tx: Mutex::new(cmd_tx),
                worker_join: Mutex::new(Some(join)),
            }),
        }
    }

    async fn send_command<T: Send + 'static>(
        &self,
        make_cmd: impl FnOnce(mpsc::Sender<Result<T, AudioError>>) -> WorkerCommand + Send + 'static,
    ) -> Result<T, AudioError> {
        let state = self.clone();
        tauri::async_runtime::spawn_blocking(move || {
            let (reply_tx, reply_rx) = mpsc::channel();
            let tx = state
                .inner
                .cmd_tx
                .lock()
                .map_err(|_| {
                    AudioError::new(AudioErrorCode::InternalError, "Audio state lock poisoned")
                })?
                .clone();

            tx.send(make_cmd(reply_tx)).map_err(|_| {
                AudioError::new(
                    AudioErrorCode::InternalError,
                    "Audio worker thread is unavailable",
                )
            })?;

            reply_rx.recv().map_err(|_| {
                AudioError::new(
                    AudioErrorCode::InternalError,
                    "Audio worker failed to respond",
                )
            })?
        })
        .await
        .map_err(|err| {
            AudioError::new(
                AudioErrorCode::InternalError,
                format!("Audio command task failed: {err}"),
            )
        })?
    }
}

fn audio_worker_loop(cmd_rx: mpsc::Receiver<WorkerCommand>) {
    let mut active_session: Option<ActiveSession> = None;

    while let Ok(cmd) = cmd_rx.recv() {
        match cmd {
            WorkerCommand::Start {
                device_name,
                recordings_dir,
                app_handle,
                reply,
            } => {
                if active_session.is_some() {
                    let _ = reply.send(Err(AudioError::new(
                        AudioErrorCode::RecordingAlreadyActive,
                        "A recording session is already active.",
                    )));
                    continue;
                }

                match start_session(device_name, &recordings_dir, app_handle) {
                    Ok((session, started)) => {
                        active_session = Some(session);
                        let _ = reply.send(Ok(started));
                    }
                    Err(err) => {
                        let _ = reply.send(Err(err));
                    }
                }
            }
            WorkerCommand::Stop { reply } => {
                let Some(session) = active_session.take() else {
                    let _ = reply.send(Err(AudioError::new(
                        AudioErrorCode::RecordingNotActive,
                        "No recording session is currently active.",
                    )));
                    continue;
                };
                let _ = reply.send(stop_session(session));
            }
            WorkerCommand::Cancel { reply } => {
                let Some(session) = active_session.take() else {
                    let _ = reply.send(Err(AudioError::new(
                        AudioErrorCode::RecordingNotActive,
                        "No recording session is currently active.",
                    )));
                    continue;
                };
                let _ = reply.send(cancel_session(session));
            }
            WorkerCommand::ListDevices { reply } => {
                let _ = reply.send(enumerate_input_devices());
            }
        }
    }

    if let Some(session) = active_session.take() {
        let _ = cancel_session(session);
    }
}

fn enumerate_input_devices() -> Result<Vec<InputDeviceInfo>, AudioError> {
    let host = cpal::default_host();
    let default_name = host.default_input_device().and_then(|dev| dev.name().ok());

    let devices = host.input_devices().map_err(|err| {
        AudioError::new(
            AudioErrorCode::AudioStreamFailure,
            format!("Failed to enumerate input devices: {err}"),
        )
    })?;

    let mut list = Vec::new();
    for device in devices {
        let Ok(name) = device.name() else {
            continue;
        };
        let is_default = default_name.as_deref() == Some(name.as_str());
        let cfg = device.default_input_config().ok();
        list.push(InputDeviceInfo {
            name,
            is_default,
            sample_rate: cfg.as_ref().map(|c| c.sample_rate().0),
            channels: cfg.as_ref().map(|c| c.channels()),
        });
    }

    Ok(list)
}

fn select_input_device(device_name: Option<&str>) -> Result<cpal::Device, AudioError> {
    let host = cpal::default_host();
    if let Some(requested) = device_name {
        let mut devices = host.input_devices().map_err(|err| {
            AudioError::new(
                AudioErrorCode::AudioStreamFailure,
                format!("Failed to enumerate input devices: {err}"),
            )
        })?;
        devices
            .find(|d| d.name().ok().as_deref() == Some(requested))
            .ok_or_else(|| {
                AudioError::new(
                    AudioErrorCode::NoMicrophoneFound,
                    format!("Microphone '{requested}' was not found."),
                )
            })
    } else {
        host.default_input_device().ok_or_else(|| {
            AudioError::new(
                AudioErrorCode::NoMicrophoneFound,
                "No default microphone found. Connect a microphone and try again.",
            )
        })
    }
}

fn map_default_config_error(err: DefaultStreamConfigError) -> AudioError {
    match err {
        DefaultStreamConfigError::DeviceNotAvailable => AudioError::new(
            AudioErrorCode::MicrophoneAccessDenied,
            "Microphone is unavailable or access was denied in Windows privacy settings.",
        ),
        DefaultStreamConfigError::StreamTypeNotSupported => AudioError::new(
            AudioErrorCode::UnsupportedSampleFormat,
            "Selected device does not support audio input.",
        ),
        DefaultStreamConfigError::BackendSpecific { err } => {
            classify_backend_error(&err.to_string())
        }
    }
}

fn map_build_stream_error(err: BuildStreamError) -> AudioError {
    match err {
        BuildStreamError::DeviceNotAvailable => AudioError::new(
            AudioErrorCode::MicrophoneAccessDenied,
            "Microphone is unavailable or blocked by Windows privacy settings.",
        ),
        BuildStreamError::StreamConfigNotSupported => AudioError::new(
            AudioErrorCode::UnsupportedSampleFormat,
            "The microphone's input configuration is not supported.",
        ),
        BuildStreamError::InvalidArgument => AudioError::new(
            AudioErrorCode::UnsupportedSampleFormat,
            "Invalid audio stream configuration.",
        ),
        BuildStreamError::StreamIdOverflow => AudioError::new(
            AudioErrorCode::AudioStreamFailure,
            "Audio stream ID overflow while opening microphone.",
        ),
        BuildStreamError::BackendSpecific { err } => classify_backend_error(&err.to_string()),
    }
}

fn classify_backend_error(msg: &str) -> AudioError {
    let lower = msg.to_lowercase();
    if lower.contains("access") || lower.contains("denied") || lower.contains("0x80070005") {
        AudioError::new(
            AudioErrorCode::MicrophoneAccessDenied,
            format!("Microphone access denied: {msg}"),
        )
    } else if lower.contains("invalidated")
        || lower.contains("disconnected")
        || lower.contains("not available")
        || lower.contains("0x88890004")
    {
        AudioError::new(
            AudioErrorCode::DeviceDisconnected,
            format!("Microphone disconnected: {msg}"),
        )
    } else {
        AudioError::new(
            AudioErrorCode::AudioStreamFailure,
            format!("Audio stream failure: {msg}"),
        )
    }
}

fn unique_recording_path(recordings_dir: &Path) -> Result<PathBuf, AudioError> {
    fs::create_dir_all(recordings_dir).map_err(|err| {
        AudioError::new(
            AudioErrorCode::FileWriteFailure,
            format!("Failed to create recordings directory: {err}"),
        )
    })?;

    let millis = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .unwrap_or_default()
        .as_millis();
    let seq = RECORDING_COUNTER.fetch_add(1, Ordering::Relaxed);
    Ok(recordings_dir.join(format!("rec-{millis}-{seq}.wav")))
}

fn start_session(
    device_name: Option<String>,
    recordings_dir: &Path,
    app_handle: AppHandle,
) -> Result<(ActiveSession, RecordingStarted), AudioError> {
    let device = select_input_device(device_name.as_deref())?;
    let resolved_name = device
        .name()
        .unwrap_or_else(|_| "Default Microphone".to_string());

    let supported_config = device
        .default_input_config()
        .map_err(map_default_config_error)?;

    let sample_format = supported_config.sample_format();
    let stream_config: cpal::StreamConfig = supported_config.into();
    let input_sample_rate = stream_config.sample_rate.0;
    let input_channels = stream_config.channels;

    if input_channels == 0 || input_sample_rate == 0 {
        return Err(AudioError::new(
            AudioErrorCode::UnsupportedSampleFormat,
            "Invalid microphone sample rate or channel count.",
        ));
    }

    // Initialize Rubato resampler before creating any files or starting the stream.
    let resampler = if input_sample_rate != TARGET_SAMPLE_RATE {
        Some(
            FftFixedIn::<f32>::new(
                input_sample_rate as usize,
                TARGET_SAMPLE_RATE as usize,
                RESAMPLER_CHUNK_SIZE,
                2,
                1,
            )
            .map_err(|err| {
                AudioError::new(
                    AudioErrorCode::UnsupportedSampleFormat,
                    format!("Failed to initialize audio resampler: {err}"),
                )
            })?,
        )
    } else {
        None
    };

    let file_path = unique_recording_path(recordings_dir)?;
    let wav_file = File::create(&file_path).map_err(|err| {
        AudioError::new(
            AudioErrorCode::FileWriteFailure,
            format!("Failed to create WAV file: {err}"),
        )
    })?;

    let wav_spec = WavSpec {
        channels: TARGET_CHANNELS,
        sample_rate: TARGET_SAMPLE_RATE,
        bits_per_sample: 16,
        sample_format: hound::SampleFormat::Int,
    };

    let wav_writer = WavWriter::new(BufWriter::new(wav_file), wav_spec).map_err(|err| {
        let _ = fs::remove_file(&file_path);
        AudioError::new(
            AudioErrorCode::FileWriteFailure,
            format!("Failed to initialize WAV writer: {err}"),
        )
    })?;

    let (sample_tx, sample_rx) = mpsc::sync_channel::<Vec<f32>>(AUDIO_CHANNEL_CAPACITY);
    let cancel_flag = Arc::new(AtomicBool::new(false));
    let overrun_flag = Arc::new(AtomicBool::new(false));
    let writer_cancel = Arc::clone(&cancel_flag);
    let writer_overrun = Arc::clone(&overrun_flag);
    let writer_path = file_path.clone();
    let writer_app = app_handle.clone();

    let writer_handle = thread::Builder::new()
        .name("dwani-audio-writer".to_string())
        .spawn(move || {
            run_writer_loop(
                sample_rx,
                wav_writer,
                writer_path,
                resampler,
                writer_cancel,
                writer_overrun,
                writer_app,
            )
        })
        .map_err(|err| {
            let _ = fs::remove_file(&file_path);
            AudioError::new(
                AudioErrorCode::InternalError,
                format!("Failed to spawn audio writer thread: {err}"),
            )
        })?;

    let stream_error = Arc::new(Mutex::new(None));
    let err_slot = Arc::clone(&stream_error);
    let err_app = app_handle.clone();
    let err_callback = move |err: StreamError| {
        let mapped = match err {
            StreamError::DeviceNotAvailable => AudioError::new(
                AudioErrorCode::DeviceDisconnected,
                "Microphone was disconnected or became unavailable.",
            ),
            StreamError::BackendSpecific { err } => classify_backend_error(&err.to_string()),
        };
        let _ = err_app.emit("dwani://recording-error", &mapped);
        if let Ok(mut guard) = err_slot.lock() {
            if guard.is_none() {
                *guard = Some(mapped);
            }
        }
    };

    let channels = input_channels as usize;
    let stream_result = match sample_format {
        SampleFormat::F32 => build_typed_input_stream::<f32, _>(
            &device,
            &stream_config,
            channels,
            sample_tx,
            Arc::clone(&overrun_flag),
            app_handle.clone(),
            err_callback,
            |s| *s,
        ),
        SampleFormat::I16 => build_typed_input_stream::<i16, _>(
            &device,
            &stream_config,
            channels,
            sample_tx,
            Arc::clone(&overrun_flag),
            app_handle.clone(),
            err_callback,
            |s| *s as f32 / 32768.0,
        ),
        SampleFormat::U16 => build_typed_input_stream::<u16, _>(
            &device,
            &stream_config,
            channels,
            sample_tx,
            Arc::clone(&overrun_flag),
            app_handle.clone(),
            err_callback,
            |s| (*s as f32 - 32768.0) / 32768.0,
        ),
        SampleFormat::I32 => build_typed_input_stream::<i32, _>(
            &device,
            &stream_config,
            channels,
            sample_tx,
            Arc::clone(&overrun_flag),
            app_handle.clone(),
            err_callback,
            |s| *s as f32 / 2_147_483_648.0,
        ),
        SampleFormat::F64 => build_typed_input_stream::<f64, _>(
            &device,
            &stream_config,
            channels,
            sample_tx,
            Arc::clone(&overrun_flag),
            app_handle.clone(),
            err_callback,
            |s| *s as f32,
        ),
        other => {
            cancel_flag.store(true, Ordering::Release);
            drop(sample_tx);
            let _ = writer_handle.join();
            let _ = fs::remove_file(&file_path);
            return Err(AudioError::new(
                AudioErrorCode::UnsupportedSampleFormat,
                format!("Unsupported microphone sample format: {other:?}"),
            ));
        }
    };

    let stream = match stream_result {
        Ok(s) => s,
        Err(err) => {
            cancel_flag.store(true, Ordering::Release);
            let _ = writer_handle.join();
            let _ = fs::remove_file(&file_path);
            return Err(map_build_stream_error(err));
        }
    };

    if let Err(err) = stream.play() {
        cancel_flag.store(true, Ordering::Release);
        drop(stream);
        let _ = writer_handle.join();
        let _ = fs::remove_file(&file_path);
        return Err(AudioError::new(
            AudioErrorCode::AudioStreamFailure,
            format!("Failed to start audio stream: {err}"),
        ));
    }

    let started = RecordingStarted {
        file_path: file_path.to_string_lossy().into_owned(),
        device_name: resolved_name,
        input_sample_rate,
        input_channels,
        target_sample_rate: TARGET_SAMPLE_RATE,
        target_channels: TARGET_CHANNELS,
    };

    let session = ActiveSession {
        stream,
        file_path,
        cancel_flag,
        overrun_flag,
        stream_error,
        writer_handle,
    };

    Ok((session, started))
}

#[allow(clippy::too_many_arguments)]
fn build_typed_input_stream<T, F>(
    device: &cpal::Device,
    stream_config: &cpal::StreamConfig,
    channels: usize,
    sample_tx: mpsc::SyncSender<Vec<f32>>,
    overrun_flag: Arc<AtomicBool>,
    app_handle: AppHandle,
    err_callback: impl FnMut(StreamError) + Send + 'static,
    to_f32: F,
) -> Result<Stream, BuildStreamError>
where
    T: cpal::SizedSample,
    F: Fn(&T) -> f32 + Send + 'static,
{
    device.build_input_stream(
        stream_config,
        move |data: &[T], _| {
            if overrun_flag.load(Ordering::Relaxed) {
                return;
            }
            let mono = downmix_to_mono(data, channels, &to_f32);
            if let Err(mpsc::TrySendError::Full(_)) = sample_tx.try_send(mono) {
                if !overrun_flag.swap(true, Ordering::AcqRel) {
                    let err = AudioError::new(
                        AudioErrorCode::AudioBufferOverrun,
                        "Audio buffer overrun: recording could not keep up with microphone input.",
                    );
                    let _ = app_handle.emit("dwani://recording-error", &err);
                }
            }
        },
        err_callback,
        None,
    )
}

fn downmix_to_mono<T>(data: &[T], channels: usize, to_f32: impl Fn(&T) -> f32) -> Vec<f32> {
    if channels <= 1 {
        return data.iter().map(to_f32).collect();
    }
    let frame_count = data.len() / channels;
    let mut mono = Vec::with_capacity(frame_count);
    let inv = 1.0 / channels as f32;
    for frame in data.chunks_exact(channels) {
        let sum: f32 = frame.iter().map(&to_f32).sum();
        mono.push(sum * inv);
    }
    mono
}

fn run_writer_loop(
    sample_rx: mpsc::Receiver<Vec<f32>>,
    mut wav_writer: WavWriter<BufWriter<File>>,
    file_path: PathBuf,
    mut resampler: Option<FftFixedIn<f32>>,
    cancel_flag: Arc<AtomicBool>,
    overrun_flag: Arc<AtomicBool>,
    app_handle: AppHandle,
) -> Result<WriterSummary, AudioError> {
    let mut in_buf = resampler
        .as_ref()
        .map(|r| r.input_buffer_allocate(true))
        .unwrap_or_default();
    let mut out_buf = resampler
        .as_ref()
        .map(|r| r.output_buffer_allocate(true))
        .unwrap_or_default();

    let mut pending_in: Vec<f32> = Vec::with_capacity(RESAMPLER_CHUNK_SIZE * 2);
    let mut total_written_samples: u64 = 0;
    let mut last_level_emit = Instant::now();

    while let Ok(chunk) = sample_rx.recv() {
        if cancel_flag.load(Ordering::Acquire) || overrun_flag.load(Ordering::Acquire) {
            break;
        }
        if chunk.is_empty() {
            continue;
        }

        if last_level_emit.elapsed() >= LEVEL_EMIT_INTERVAL {
            let rms = compute_rms(&chunk);
            let _ = app_handle.emit("dwani://audio-level", AudioLevelPayload { level: rms });
            last_level_emit = Instant::now();
        }

        if let Some(ref mut r) = resampler {
            pending_in.extend_from_slice(&chunk);
            let needed = r.input_frames_next();
            while pending_in.len() >= needed {
                in_buf[0][..needed].copy_from_slice(&pending_in[..needed]);
                pending_in.drain(..needed);
                let (_in_used, out_written) = r
                    .process_into_buffer(&in_buf, &mut out_buf, None)
                    .map_err(|err| {
                        let _ = app_handle
                            .emit("dwani://audio-level", AudioLevelPayload { level: 0.0 });
                        AudioError::new(
                            AudioErrorCode::AudioStreamFailure,
                            format!("Resampling failed: {err}"),
                        )
                    })?;
                if out_written > 0 {
                    total_written_samples +=
                        write_f32_samples(&mut wav_writer, &out_buf[0][..out_written])?;
                }
            }
        } else {
            total_written_samples += write_f32_samples(&mut wav_writer, &chunk)?;
        }
    }

    let _ = app_handle.emit("dwani://audio-level", AudioLevelPayload { level: 0.0 });

    if cancel_flag.load(Ordering::Acquire) {
        drop(wav_writer);
        return Ok(WriterSummary {
            sample_count: 0,
            size_bytes: 0,
        });
    }

    if overrun_flag.load(Ordering::Acquire) {
        drop(wav_writer);
        return Err(AudioError::new(
            AudioErrorCode::AudioBufferOverrun,
            "Audio buffer overrun: recording could not keep up with microphone input.",
        ));
    }

    // Flush remaining buffered input frames through Rubato before finalizing WAV header.
    if let Some(ref mut r) = resampler {
        if !pending_in.is_empty() {
            let out = r
                .process_partial(Some(&[pending_in]), None)
                .map_err(|err| {
                    AudioError::new(
                        AudioErrorCode::AudioStreamFailure,
                        format!("Final resampling flush failed: {err}"),
                    )
                })?;
            if let Some(channel_out) = out.first() {
                total_written_samples += write_f32_samples(&mut wav_writer, channel_out)?;
            }
        }
    }

    wav_writer.finalize().map_err(|err| {
        AudioError::new(
            AudioErrorCode::FileWriteFailure,
            format!("Failed to finalize WAV header: {err}"),
        )
    })?;

    verify_wav_header(&file_path)?;

    let size_bytes = fs::metadata(&file_path).map(|m| m.len()).unwrap_or(0);

    Ok(WriterSummary {
        sample_count: total_written_samples,
        size_bytes,
    })
}

fn verify_wav_header(file_path: &Path) -> Result<(), AudioError> {
    let mut file = File::open(file_path).map_err(|err| {
        AudioError::new(
            AudioErrorCode::FileWriteFailure,
            format!("Failed to verify finalized WAV file: {err}"),
        )
    })?;

    let file_len = file
        .metadata()
        .map_err(|err| {
            AudioError::new(
                AudioErrorCode::FileWriteFailure,
                format!("Failed to read WAV file metadata: {err}"),
            )
        })?
        .len();

    if file_len <= 44 {
        return Err(AudioError::new(
            AudioErrorCode::FileWriteFailure,
            "Finalized WAV file contains no audio data.",
        ));
    }

    let mut header = [0u8; 44];
    file.read_exact(&mut header).map_err(|err| {
        AudioError::new(
            AudioErrorCode::FileWriteFailure,
            format!("Failed to read finalized WAV header: {err}"),
        )
    })?;

    if &header[0..4] != b"RIFF" || &header[8..12] != b"WAVE" || &header[36..40] != b"data" {
        return Err(AudioError::new(
            AudioErrorCode::FileWriteFailure,
            "Invalid WAV RIFF/WAVE/data header.",
        ));
    }

    let riff_size = u32::from_le_bytes([header[4], header[5], header[6], header[7]]) as u64;
    let data_size = u32::from_le_bytes([header[40], header[41], header[42], header[43]]) as u64;

    if riff_size == 0 || data_size == 0 || riff_size != file_len - 8 || data_size != file_len - 44 {
        return Err(AudioError::new(
            AudioErrorCode::FileWriteFailure,
            format!(
                "WAV header sizes were not finalized (riff={riff_size}, data={data_size}, file_len={file_len})."
            ),
        ));
    }

    Ok(())
}

fn write_f32_samples(
    writer: &mut WavWriter<BufWriter<File>>,
    samples: &[f32],
) -> Result<u64, AudioError> {
    for &sample in samples {
        let clamped = sample.clamp(-1.0, 1.0);
        let pcm = (clamped * i16::MAX as f32).round() as i16;
        writer.write_sample(pcm).map_err(|err| {
            AudioError::new(
                AudioErrorCode::FileWriteFailure,
                format!("Failed to write PCM sample to WAV file: {err}"),
            )
        })?;
    }
    Ok(samples.len() as u64)
}

fn compute_rms(samples: &[f32]) -> f32 {
    if samples.is_empty() {
        return 0.0;
    }
    let sum_sq: f32 = samples.iter().map(|s| s * s).sum();
    (sum_sq / samples.len() as f32).sqrt().clamp(0.0, 1.0)
}

fn stop_session(session: ActiveSession) -> Result<RecordingResult, AudioError> {
    let ActiveSession {
        stream,
        file_path,
        cancel_flag: _,
        overrun_flag,
        stream_error,
        writer_handle,
    } = session;

    // Dropping the CPAL stream stops audio callbacks and closes the sample channel.
    drop(stream);

    let join_res = writer_handle.join();

    let summary = match join_res {
        Ok(Ok(summary)) => summary,
        Ok(Err(err)) => {
            let _ = fs::remove_file(&file_path);
            return Err(err);
        }
        Err(_) => {
            let _ = fs::remove_file(&file_path);
            return Err(AudioError::new(
                AudioErrorCode::InternalError,
                "Audio writer thread panicked while finalizing recording.",
            ));
        }
    };

    if overrun_flag.load(Ordering::Acquire) {
        let _ = fs::remove_file(&file_path);
        return Err(AudioError::new(
            AudioErrorCode::AudioBufferOverrun,
            "Audio buffer overrun: recording could not keep up with microphone input.",
        ));
    }

    if let Ok(mut guard) = stream_error.lock() {
        if let Some(err) = guard.take() {
            let _ = fs::remove_file(&file_path);
            return Err(err);
        }
    }

    if !file_path.is_file() || summary.size_bytes <= 44 {
        let _ = fs::remove_file(&file_path);
        return Err(AudioError::new(
            AudioErrorCode::FileWriteFailure,
            "Saved WAV file is missing or incomplete.",
        ));
    }

    let duration_ms = (summary.sample_count * 1000) / TARGET_SAMPLE_RATE as u64;

    Ok(RecordingResult {
        file_path: file_path.to_string_lossy().into_owned(),
        duration_ms,
        sample_rate: TARGET_SAMPLE_RATE,
        channels: TARGET_CHANNELS,
        size_bytes: summary.size_bytes,
    })
}

fn cancel_session(session: ActiveSession) -> Result<(), AudioError> {
    let ActiveSession {
        stream,
        file_path,
        cancel_flag,
        overrun_flag: _,
        stream_error: _,
        writer_handle,
    } = session;

    cancel_flag.store(true, Ordering::Release);
    drop(stream);

    let _ = writer_handle.join();
    if file_path.exists() {
        fs::remove_file(&file_path).map_err(|err| {
            AudioError::new(
                AudioErrorCode::FileWriteFailure,
                format!("Failed to delete cancelled recording: {err}"),
            )
        })?;
    }

    Ok(())
}

fn resolve_recordings_dir(app: &AppHandle) -> Result<PathBuf, AudioError> {
    let cache_dir = app.path().app_cache_dir().map_err(|err| {
        AudioError::new(
            AudioErrorCode::FileWriteFailure,
            format!("Failed to resolve application cache directory: {err}"),
        )
    })?;
    Ok(cache_dir.join("recordings"))
}

#[tauri::command]
pub async fn start_recording(
    app: AppHandle,
    state: tauri::State<'_, AudioRecorderState>,
    insertion_state: tauri::State<'_, crate::text_insertion::TextInsertionState>,
    device_name: Option<String>,
) -> Result<RecordingStarted, AudioError> {
    insertion_state.capture_foreground_target();
    let recordings_dir = resolve_recordings_dir(&app)?;
    state
        .send_command(move |reply| WorkerCommand::Start {
            device_name,
            recordings_dir,
            app_handle: app,
            reply,
        })
        .await
}

#[tauri::command]
pub async fn stop_recording(
    state: tauri::State<'_, AudioRecorderState>,
) -> Result<RecordingResult, AudioError> {
    state
        .send_command(|reply| WorkerCommand::Stop { reply })
        .await
}

#[tauri::command]
pub async fn cancel_recording(
    state: tauri::State<'_, AudioRecorderState>,
) -> Result<(), AudioError> {
    state
        .send_command(|reply| WorkerCommand::Cancel { reply })
        .await
}

#[tauri::command]
pub async fn list_input_devices(
    state: tauri::State<'_, AudioRecorderState>,
) -> Result<Vec<InputDeviceInfo>, AudioError> {
    state
        .send_command(|reply| WorkerCommand::ListDevices { reply })
        .await
}

#[tauri::command]
pub async fn open_recording_folder(app: AppHandle) -> Result<(), AudioError> {
    let recordings_dir = resolve_recordings_dir(&app)?;
    if !recordings_dir.exists() {
        fs::create_dir_all(&recordings_dir).map_err(|err| {
            AudioError::new(
                AudioErrorCode::FileWriteFailure,
                format!("Failed to create recordings directory: {err}"),
            )
        })?;
    }

    app.opener()
        .open_path(recordings_dir.to_string_lossy().as_ref(), None::<&str>)
        .map_err(|err| {
            AudioError::new(
                AudioErrorCode::FileWriteFailure,
                format!("Failed to open recordings folder: {err}"),
            )
        })
}

#[tauri::command]
pub async fn open_recording_file(app: AppHandle, file_path: String) -> Result<(), AudioError> {
    let recordings_dir = resolve_recordings_dir(&app)?;
    let canonical_dir = fs::canonicalize(&recordings_dir).map_err(|err| {
        AudioError::new(
            AudioErrorCode::FileWriteFailure,
            format!("Recordings folder is unavailable: {err}"),
        )
    })?;
    let canonical_file = fs::canonicalize(&file_path).map_err(|err| {
        AudioError::new(
            AudioErrorCode::FileWriteFailure,
            format!("Recording file not found: {err}"),
        )
    })?;

    if !canonical_file.starts_with(&canonical_dir)
        || !canonical_file.is_file()
        || canonical_file.extension().and_then(|e| e.to_str()) != Some("wav")
    {
        return Err(AudioError::new(
            AudioErrorCode::FileWriteFailure,
            "Requested file is not a valid WAV recording in Dwani's recordings directory.",
        ));
    }

    app.opener()
        .open_path(canonical_file.to_string_lossy().as_ref(), None::<&str>)
        .map_err(|err| {
            AudioError::new(
                AudioErrorCode::FileWriteFailure,
                format!("Failed to open recording file: {err}"),
            )
        })
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::io::Write;

    #[test]
    fn finalized_wav_has_accurate_riff_and_data_sizes_and_decodes() {
        let dir = std::env::temp_dir().join("dwani_audio_test_ok");
        let _ = fs::create_dir_all(&dir);
        let path = dir.join("test-finalized.wav");
        let _ = fs::remove_file(&path);

        let wav_file = File::create(&path).expect("create test wav");
        let spec = WavSpec {
            channels: TARGET_CHANNELS,
            sample_rate: TARGET_SAMPLE_RATE,
            bits_per_sample: 16,
            sample_format: hound::SampleFormat::Int,
        };
        let mut writer = WavWriter::new(BufWriter::new(wav_file), spec).expect("wav writer");

        // Resample 48 kHz -> 16 kHz synthetic 440 Hz tone (0.25s = 12,000 input frames)
        let mut resampler = FftFixedIn::<f32>::new(
            48_000,
            TARGET_SAMPLE_RATE as usize,
            RESAMPLER_CHUNK_SIZE,
            2,
            1,
        )
        .expect("resampler");
        let mut in_buf = resampler.input_buffer_allocate(true);
        let mut out_buf = resampler.output_buffer_allocate(true);
        let mut pending: Vec<f32> = (0..12_000)
            .map(|i| (2.0 * std::f32::consts::PI * 440.0 * (i as f32 / 48_000.0)).sin() * 0.25)
            .collect();

        let needed = resampler.input_frames_next();
        while pending.len() >= needed {
            in_buf[0][..needed].copy_from_slice(&pending[..needed]);
            pending.drain(..needed);
            let (_, out_written) = resampler
                .process_into_buffer(&in_buf, &mut out_buf, None)
                .expect("resample");
            write_f32_samples(&mut writer, &out_buf[0][..out_written]).expect("write samples");
        }
        if !pending.is_empty() {
            let out = resampler
                .process_partial(Some(&[pending]), None)
                .expect("flush partial");
            if let Some(ch) = out.first() {
                write_f32_samples(&mut writer, ch).expect("write flushed samples");
            }
        }

        writer.finalize().expect("finalize wav");
        verify_wav_header(&path).expect("verify wav header");

        let bytes = fs::read(&path).expect("read wav bytes");
        let file_len = bytes.len() as u32;
        let riff_size = u32::from_le_bytes([bytes[4], bytes[5], bytes[6], bytes[7]]);
        let data_size = u32::from_le_bytes([bytes[40], bytes[41], bytes[42], bytes[43]]);
        assert_eq!(riff_size, file_len - 8);
        assert_eq!(data_size, file_len - 44);
        assert!(data_size > 0);

        let mut reader = hound::WavReader::open(&path).expect("decode wav");
        let rspec = reader.spec();
        assert_eq!(rspec.sample_rate, 16_000);
        assert_eq!(rspec.channels, 1);
        assert_eq!(rspec.bits_per_sample, 16);
        let decoded_count = reader.samples::<i16>().count();
        assert_eq!(decoded_count as u32 * 2, data_size);

        let _ = fs::remove_file(&path);
        let _ = fs::remove_dir(&dir);
    }

    #[test]
    fn stale_recording_cleanup_removes_only_expired_dwani_wavs() {
        use std::fs::FileTimes;

        let root = std::env::temp_dir().join(format!(
            "dwani_recording_cleanup_{}",
            RECORDING_COUNTER.fetch_add(1, Ordering::Relaxed)
        ));
        let dir = root.join("recordings");
        fs::create_dir_all(&dir).expect("create recordings dir");

        let stale = dir.join("rec-stale.wav");
        let fresh = dir.join("rec-fresh.wav");
        let unrelated = dir.join("user-audio.wav");
        fs::write(&stale, b"stale").expect("write stale recording");
        fs::write(&fresh, b"fresh").expect("write fresh recording");
        fs::write(&unrelated, b"unrelated").expect("write unrelated file");

        let old_time = SystemTime::now() - FAILED_RECORDING_RETENTION - Duration::from_secs(60);
        File::options()
            .write(true)
            .open(&stale)
            .expect("open stale recording")
            .set_times(FileTimes::new().set_modified(old_time))
            .expect("age stale recording");

        cleanup_stale_recordings(&root, SystemTime::now());

        assert!(!stale.exists(), "expired Dwani recording should be deleted");
        assert!(fresh.exists(), "recent retry recording should be preserved");
        assert!(unrelated.exists(), "unrelated audio must not be deleted");

        let _ = fs::remove_dir_all(&root);
    }

    #[test]
    fn stale_recording_cleanup_is_safe_when_directory_is_missing() {
        let root = std::env::temp_dir().join("dwani_recording_cleanup_missing");
        let _ = fs::remove_dir_all(&root);
        cleanup_stale_recordings(&root, SystemTime::now());
        assert!(!root.join("recordings").exists());
    }

    #[test]
    fn verify_wav_header_rejects_unfinalized_zero_sizes() {
        let dir = std::env::temp_dir().join("dwani_audio_test_bad");
        let _ = fs::create_dir_all(&dir);
        let path = dir.join("test-unfinalized.wav");
        let _ = fs::remove_file(&path);

        // Minimal 44-byte WAV header with 0 RIFF/data sizes + 16 bytes of PCM data
        let mut raw = Vec::new();
        raw.extend_from_slice(b"RIFF");
        raw.extend_from_slice(&0u32.to_le_bytes());
        raw.extend_from_slice(b"WAVE");
        raw.extend_from_slice(b"fmt ");
        raw.extend_from_slice(&16u32.to_le_bytes());
        raw.extend_from_slice(&1u16.to_le_bytes());
        raw.extend_from_slice(&1u16.to_le_bytes());
        raw.extend_from_slice(&16_000u32.to_le_bytes());
        raw.extend_from_slice(&32_000u32.to_le_bytes());
        raw.extend_from_slice(&2u16.to_le_bytes());
        raw.extend_from_slice(&16u16.to_le_bytes());
        raw.extend_from_slice(b"data");
        raw.extend_from_slice(&0u32.to_le_bytes());
        raw.extend_from_slice(&[0u8; 16]);

        let mut f = File::create(&path).expect("create bad wav");
        f.write_all(&raw).expect("write bad wav");
        drop(f);

        let err = verify_wav_header(&path).expect_err("must reject zero-size header");
        assert!(matches!(err.code, AudioErrorCode::FileWriteFailure));

        let _ = fs::remove_file(&path);
        let _ = fs::remove_dir(&dir);
    }
}
