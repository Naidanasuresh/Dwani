use serde::{Deserialize, Serialize};
use std::ffi::{CStr, CString, c_char, c_void};
use std::io::{self, BufRead, BufReader, Write};
use std::path::{Path, PathBuf};
use std::sync::mpsc;
use std::thread;
use std::time::{Duration, Instant};

// ============================================================================
// Windows dynamic loader for sherpa-onnx-c-api.dll
// ============================================================================

#[cfg(windows)]
mod win_loader {
    use std::ffi::c_void;
    use std::os::windows::ffi::OsStrExt;
    use std::path::Path;

    const LOAD_WITH_ALTERED_SEARCH_PATH: u32 = 0x00000008;

    #[link(name = "kernel32")]
    unsafe extern "system" {
        fn LoadLibraryExW(
            lp_lib_file_name: *const u16,
            h_file: *mut c_void,
            dw_flags: u32,
        ) -> *mut c_void;
        fn GetProcAddress(h_module: *mut c_void, lp_proc_name: *const u8) -> *const c_void;
        fn FreeLibrary(h_lib_module: *mut c_void) -> i32;
        fn GetLastError() -> u32;
    }

    pub struct SharedLib {
        handle: *mut c_void,
    }

    impl SharedLib {
        pub fn load(path: &Path) -> Result<Self, String> {
            let wide: Vec<u16> = path
                .as_os_str()
                .encode_wide()
                .chain(std::iter::once(0))
                .collect();
            let handle =
                unsafe { LoadLibraryExW(wide.as_ptr(), std::ptr::null_mut(), LOAD_WITH_ALTERED_SEARCH_PATH) };
            if handle.is_null() {
                let err = unsafe { GetLastError() };
                return Err(format!(
                    "LoadLibraryExW failed for '{}' (Win32 error {})",
                    path.display(),
                    err
                ));
            }
            Ok(Self { handle })
        }

        pub unsafe fn symbol<T>(&self, name_with_nul: &[u8]) -> Result<T, String> {
            let ptr = unsafe { GetProcAddress(self.handle, name_with_nul.as_ptr()) };
            if ptr.is_null() {
                let err = unsafe { GetLastError() };
                let name = String::from_utf8_lossy(
                    &name_with_nul[..name_with_nul.len().saturating_sub(1)],
                );
                return Err(format!(
                    "GetProcAddress failed for '{}' (Win32 error {})",
                    name, err
                ));
            }
            Ok(unsafe { std::mem::transmute_copy(&ptr) })
        }
    }

    impl Drop for SharedLib {
        fn drop(&mut self) {
            if !self.handle.is_null() {
                unsafe {
                    FreeLibrary(self.handle);
                }
            }
        }
    }
}

// ============================================================================
// Sherpa-ONNX C-API v2.0.3 FFI bindings (verified against c-api.h)
// ============================================================================

#[repr(C)]
#[derive(Copy, Clone)]
struct SherpaOnnxFeatureConfig {
    sample_rate: i32,
    feature_dim: i32,
}

#[repr(C)]
#[derive(Copy, Clone)]
struct SherpaOnnxOfflineCtcFstDecoderConfig {
    graph: *const c_char,
    max_active: i32,
}

#[repr(C)]
#[derive(Copy, Clone)]
struct SherpaOnnxHomophoneReplacerConfig {
    dict_dir: *const c_char,
    lexicon: *const c_char,
    rule_fsts: *const c_char,
}

#[repr(C)]
#[derive(Copy, Clone)]
struct SherpaOnnxOfflineTransducerModelConfig {
    encoder: *const c_char,
    decoder: *const c_char,
    joiner: *const c_char,
}

#[repr(C)]
#[derive(Copy, Clone)]
struct SherpaOnnxOfflineParaformerModelConfig {
    model: *const c_char,
}

#[repr(C)]
#[derive(Copy, Clone)]
struct SherpaOnnxOfflineNemoEncDecCtcModelConfig {
    model: *const c_char,
}

#[repr(C)]
#[derive(Copy, Clone)]
struct SherpaOnnxOfflineWhisperModelConfig {
    encoder: *const c_char,
    decoder: *const c_char,
    language: *const c_char,
    task: *const c_char,
    tail_paddings: i32,
    enable_token_timestamps: i32,
    enable_segment_timestamps: i32,
}

#[repr(C)]
#[derive(Copy, Clone)]
struct SherpaOnnxOfflineCanaryModelConfig {
    encoder: *const c_char,
    decoder: *const c_char,
    src_lang: *const c_char,
    tgt_lang: *const c_char,
    use_pnc: i32,
}

#[repr(C)]
#[derive(Copy, Clone)]
struct SherpaOnnxOfflineCohereTranscribeModelConfig {
    encoder: *const c_char,
    decoder: *const c_char,
    language: *const c_char,
    use_punct: i32,
    use_itn: i32,
}

#[repr(C)]
#[derive(Copy, Clone)]
struct SherpaOnnxOfflineFireRedAsrModelConfig {
    encoder: *const c_char,
    decoder: *const c_char,
}

#[repr(C)]
#[derive(Copy, Clone)]
struct SherpaOnnxOfflineFireRedAsrCtcModelConfig {
    model: *const c_char,
}

#[repr(C)]
#[derive(Copy, Clone)]
struct SherpaOnnxOfflineMoonshineModelConfig {
    preprocessor: *const c_char,
    encoder: *const c_char,
    uncached_decoder: *const c_char,
    cached_decoder: *const c_char,
    merged_decoder: *const c_char,
}

#[repr(C)]
#[derive(Copy, Clone)]
struct SherpaOnnxOfflineTdnnModelConfig {
    model: *const c_char,
}

#[repr(C)]
#[derive(Copy, Clone)]
struct SherpaOnnxOfflineLMConfig {
    model: *const c_char,
    scale: f32,
}

#[repr(C)]
#[derive(Copy, Clone)]
struct SherpaOnnxOfflineSenseVoiceModelConfig {
    model: *const c_char,
    language: *const c_char,
    use_itn: i32,
}

#[repr(C)]
#[derive(Copy, Clone)]
struct SherpaOnnxOfflineDolphinModelConfig {
    model: *const c_char,
}

#[repr(C)]
#[derive(Copy, Clone)]
struct SherpaOnnxOfflineZipformerCtcModelConfig {
    model: *const c_char,
}

#[repr(C)]
#[derive(Copy, Clone)]
struct SherpaOnnxOfflineWenetCtcModelConfig {
    model: *const c_char,
}

#[repr(C)]
#[derive(Copy, Clone)]
struct SherpaOnnxOfflineOmnilingualAsrCtcModelConfig {
    model: *const c_char,
}

#[repr(C)]
#[derive(Copy, Clone)]
struct SherpaOnnxOfflineFunASRNanoModelConfig {
    encoder_adaptor: *const c_char,
    llm: *const c_char,
    embedding: *const c_char,
    tokenizer: *const c_char,
    system_prompt: *const c_char,
    user_prompt: *const c_char,
    max_new_tokens: i32,
    temperature: f32,
    top_p: f32,
    seed: i32,
    language: *const c_char,
    itn: i32,
    hotwords: *const c_char,
}

#[repr(C)]
#[derive(Copy, Clone)]
struct SherpaOnnxOfflineQwen3ASRModelConfig {
    conv_frontend: *const c_char,
    encoder: *const c_char,
    decoder: *const c_char,
    tokenizer: *const c_char,
    max_total_len: i32,
    max_new_tokens: i32,
    temperature: f32,
    top_p: f32,
    seed: i32,
    hotwords: *const c_char,
}

#[repr(C)]
#[derive(Copy, Clone)]
struct SherpaOnnxOfflineMedAsrCtcModelConfig {
    model: *const c_char,
}

#[repr(C)]
#[derive(Copy, Clone)]
struct SherpaOnnxOfflineModelConfig {
    transducer: SherpaOnnxOfflineTransducerModelConfig,
    paraformer: SherpaOnnxOfflineParaformerModelConfig,
    nemo_ctc: SherpaOnnxOfflineNemoEncDecCtcModelConfig,
    whisper: SherpaOnnxOfflineWhisperModelConfig,
    tdnn: SherpaOnnxOfflineTdnnModelConfig,
    tokens: *const c_char,
    num_threads: i32,
    debug: i32,
    provider: *const c_char,
    model_type: *const c_char,
    modeling_unit: *const c_char,
    bpe_vocab: *const c_char,
    telespeech_ctc: *const c_char,
    sense_voice: SherpaOnnxOfflineSenseVoiceModelConfig,
    moonshine: SherpaOnnxOfflineMoonshineModelConfig,
    fire_red_asr: SherpaOnnxOfflineFireRedAsrModelConfig,
    dolphin: SherpaOnnxOfflineDolphinModelConfig,
    zipformer_ctc: SherpaOnnxOfflineZipformerCtcModelConfig,
    canary: SherpaOnnxOfflineCanaryModelConfig,
    wenet_ctc: SherpaOnnxOfflineWenetCtcModelConfig,
    omnilingual: SherpaOnnxOfflineOmnilingualAsrCtcModelConfig,
    medasr: SherpaOnnxOfflineMedAsrCtcModelConfig,
    funasr_nano: SherpaOnnxOfflineFunASRNanoModelConfig,
    fire_red_asr_ctc: SherpaOnnxOfflineFireRedAsrCtcModelConfig,
    qwen3_asr: SherpaOnnxOfflineQwen3ASRModelConfig,
    cohere_transcribe: SherpaOnnxOfflineCohereTranscribeModelConfig,
}

#[repr(C)]
#[derive(Copy, Clone)]
struct SherpaOnnxOfflineRecognizerConfig {
    feat_config: SherpaOnnxFeatureConfig,
    model_config: SherpaOnnxOfflineModelConfig,
    lm_config: SherpaOnnxOfflineLMConfig,
    decoding_method: *const c_char,
    max_active_paths: i32,
    hotwords_file: *const c_char,
    hotwords_score: f32,
    rule_fsts: *const c_char,
    rule_fars: *const c_char,
    blank_penalty: f32,
    hr: SherpaOnnxHomophoneReplacerConfig,
    ctc_fst_decoder_config: SherpaOnnxOfflineCtcFstDecoderConfig,
}

#[repr(C)]
struct SherpaOnnxOfflineRecognizerResult {
    text: *const c_char,
    timestamps: *mut f32,
    count: i32,
    tokens: *const c_char,
    tokens_arr: *const *const c_char,
    json: *const c_char,
    lang: *const c_char,
    emotion: *const c_char,
    event: *const c_char,
    durations: *mut f32,
    ys_log_probs: *mut f32,
    segment_timestamps: *const f32,
    segment_durations: *const f32,
    segment_texts: *const c_char,
    segment_texts_arr: *const *const c_char,
    segment_count: i32,
}

type OpaqueRecognizer = *const c_void;
type OpaqueStream = *const c_void;

struct SherpaApi {
    _lib: win_loader::SharedLib,
    get_version_str: unsafe extern "C" fn() -> *const c_char,
    create_offline_recognizer:
        unsafe extern "C" fn(*const SherpaOnnxOfflineRecognizerConfig) -> OpaqueRecognizer,
    destroy_offline_recognizer: unsafe extern "C" fn(OpaqueRecognizer),
    create_offline_stream: unsafe extern "C" fn(OpaqueRecognizer) -> OpaqueStream,
    destroy_offline_stream: unsafe extern "C" fn(OpaqueStream),
    accept_waveform_offline: unsafe extern "C" fn(OpaqueStream, i32, *const f32, i32),
    decode_offline_stream: unsafe extern "C" fn(OpaqueRecognizer, OpaqueStream),
    get_offline_stream_result:
        unsafe extern "C" fn(OpaqueStream) -> *const SherpaOnnxOfflineRecognizerResult,
    destroy_offline_recognizer_result:
        unsafe extern "C" fn(*const SherpaOnnxOfflineRecognizerResult),
}

impl SherpaApi {
    fn load(dll_path: &Path) -> Result<Self, String> {
        let lib = win_loader::SharedLib::load(dll_path)?;
        unsafe {
            Ok(Self {
                get_version_str: lib.symbol(b"SherpaOnnxGetVersionStr\0")?,
                create_offline_recognizer: lib.symbol(b"SherpaOnnxCreateOfflineRecognizer\0")?,
                destroy_offline_recognizer: lib
                    .symbol(b"SherpaOnnxDestroyOfflineRecognizer\0")?,
                create_offline_stream: lib.symbol(b"SherpaOnnxCreateOfflineStream\0")?,
                destroy_offline_stream: lib.symbol(b"SherpaOnnxDestroyOfflineStream\0")?,
                accept_waveform_offline: lib.symbol(b"SherpaOnnxAcceptWaveformOffline\0")?,
                decode_offline_stream: lib.symbol(b"SherpaOnnxDecodeOfflineStream\0")?,
                get_offline_stream_result: lib.symbol(b"SherpaOnnxGetOfflineStreamResult\0")?,
                destroy_offline_recognizer_result: lib
                    .symbol(b"SherpaOnnxDestroyOfflineRecognizerResult\0")?,
                _lib: lib,
            })
        }
    }

    fn version(&self) -> String {
        unsafe {
            let ptr = (self.get_version_str)();
            if ptr.is_null() {
                "unknown".to_string()
            } else {
                CStr::from_ptr(ptr).to_string_lossy().into_owned()
            }
        }
    }
}

// ============================================================================
// Recognizer lifecycle & WAV decoding
// ============================================================================

struct LoadedRecognizer {
    model: String,
    tokens: String,
    threads: i32,
    handle: OpaqueRecognizer,
}

fn destroy_loaded(api: &SherpaApi, loaded: &mut Option<LoadedRecognizer>) {
    if let Some(rec) = loaded.take() {
        if !rec.handle.is_null() {
            unsafe { (api.destroy_offline_recognizer)(rec.handle) };
        }
    }
}

fn create_nemo_ctc_recognizer(
    api: &SherpaApi,
    model: &str,
    tokens: &str,
    threads: i32,
) -> Result<LoadedRecognizer, String> {
    if !Path::new(model).is_file() {
        return Err(format!("Model file not found: {}", model));
    }
    if !Path::new(tokens).is_file() {
        return Err(format!("Tokens file not found: {}", tokens));
    }

    let c_model =
        CString::new(model).map_err(|_| "Model path contains interior NUL byte".to_string())?;
    let c_tokens =
        CString::new(tokens).map_err(|_| "Tokens path contains interior NUL byte".to_string())?;
    let c_provider = CString::new("cpu").unwrap();
    let c_decoding = CString::new("greedy_search").unwrap();

    let mut config: SherpaOnnxOfflineRecognizerConfig = unsafe { std::mem::zeroed() };
    config.feat_config.sample_rate = 16000;
    config.feat_config.feature_dim = 80;
    config.model_config.nemo_ctc.model = c_model.as_ptr();
    config.model_config.tokens = c_tokens.as_ptr();
    config.model_config.num_threads = threads.max(1);
    config.model_config.debug = 0;
    config.model_config.provider = c_provider.as_ptr();
    config.decoding_method = c_decoding.as_ptr();
    config.max_active_paths = 4;

    let handle = unsafe { (api.create_offline_recognizer)(&config) };
    if handle.is_null() {
        return Err(format!(
            "SherpaOnnxCreateOfflineRecognizer returned NULL for model '{}'",
            model
        ));
    }

    Ok(LoadedRecognizer {
        model: model.to_string(),
        tokens: tokens.to_string(),
        threads: threads.max(1),
        handle,
    })
}

fn read_wav_mono_16khz(wav_path: &Path) -> Result<(i32, Vec<f32>), String> {
    if !wav_path.is_file() {
        return Err(format!("WAV file not found: {}", wav_path.display()));
    }
    let mut reader = hound::WavReader::open(wav_path)
        .map_err(|e| format!("Failed to open WAV '{}': {}", wav_path.display(), e))?;
    let spec = reader.spec();
    if spec.channels != 1 {
        return Err(format!(
            "Expected mono WAV (1 channel), got {} channels in '{}'",
            spec.channels,
            wav_path.display()
        ));
    }
    if spec.sample_rate != 16000 {
        return Err(format!(
            "Expected 16000 Hz WAV, got {} Hz in '{}'",
            spec.sample_rate,
            wav_path.display()
        ));
    }

    let samples: Vec<f32> = match spec.sample_format {
        hound::SampleFormat::Int => {
            let max_val = (1_i64 << (spec.bits_per_sample.saturating_sub(1))) as f32;
            if spec.bits_per_sample <= 16 {
                reader
                    .samples::<i16>()
                    .map(|s| s.map(|v| (v as f32) / max_val))
                    .collect::<Result<Vec<_>, _>>()
                    .map_err(|e| format!("Failed reading i16 WAV samples: {}", e))?
            } else {
                reader
                    .samples::<i32>()
                    .map(|s| s.map(|v| (v as f32) / max_val))
                    .collect::<Result<Vec<_>, _>>()
                    .map_err(|e| format!("Failed reading i32 WAV samples: {}", e))?
            }
        }
        hound::SampleFormat::Float => reader
            .samples::<f32>()
            .collect::<Result<Vec<_>, _>>()
            .map_err(|e| format!("Failed reading f32 WAV samples: {}", e))?,
    };

    Ok((spec.sample_rate as i32, samples))
}

fn decode_wav(
    api: &SherpaApi,
    rec: &LoadedRecognizer,
    wav_path: &Path,
) -> Result<String, String> {
    let (sample_rate, samples) = read_wav_mono_16khz(wav_path)?;
    if samples.is_empty() {
        return Ok(String::new());
    }

    let stream = unsafe { (api.create_offline_stream)(rec.handle) };
    if stream.is_null() {
        return Err("SherpaOnnxCreateOfflineStream returned NULL".to_string());
    }

    let text = unsafe {
        (api.accept_waveform_offline)(stream, sample_rate, samples.as_ptr(), samples.len() as i32);
        (api.decode_offline_stream)(rec.handle, stream);
        let result_ptr = (api.get_offline_stream_result)(stream);
        let out = if result_ptr.is_null() {
            String::new()
        } else {
            let txt = if (*result_ptr).text.is_null() {
                String::new()
            } else {
                CStr::from_ptr((*result_ptr).text)
                    .to_string_lossy()
                    .trim()
                    .to_string()
            };
            (api.destroy_offline_recognizer_result)(result_ptr);
            txt
        };
        (api.destroy_offline_stream)(stream);
        out
    };

    Ok(text)
}

// ============================================================================
// JSON-lines IPC
// ============================================================================

#[derive(Deserialize)]
struct WorkerRequest {
    #[serde(default)]
    id: u64,
    #[serde(default)]
    cmd: Option<String>,
    #[serde(default)]
    model: Option<String>,
    #[serde(default)]
    tokens: Option<String>,
    #[serde(default)]
    threads: Option<i32>,
    #[serde(default)]
    wav: Option<String>,
}

#[derive(Serialize)]
struct WorkerResponse {
    id: u64,
    ok: bool,
    #[serde(skip_serializing_if = "Option::is_none")]
    text: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    error: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    model_loaded_ms: Option<u64>,
    #[serde(skip_serializing_if = "Option::is_none")]
    decode_ms: Option<u64>,
    #[serde(skip_serializing_if = "Option::is_none")]
    reused_recognizer: Option<bool>,
    #[serde(skip_serializing_if = "Option::is_none")]
    shutdown: Option<bool>,
}

impl WorkerResponse {
    fn error(id: u64, msg: impl Into<String>) -> Self {
        Self {
            id,
            ok: false,
            text: None,
            error: Some(msg.into()),
            model_loaded_ms: None,
            decode_ms: None,
            reused_recognizer: None,
            shutdown: None,
        }
    }
}

fn write_response(resp: &WorkerResponse) {
    let mut stdout = io::stdout().lock();
    if let Ok(line) = serde_json::to_string(resp) {
        let _ = writeln!(stdout, "{}", line);
        let _ = stdout.flush();
    }
}

fn resolve_capi_dll_path() -> Result<PathBuf, String> {
    if let Ok(explicit) = std::env::var("DWANI_SHERPA_CAPI_DLL") {
        let trimmed = explicit.trim();
        if !trimmed.is_empty() {
            let p = PathBuf::from(trimmed);
            if p.is_file() {
                return Ok(p);
            }
            return Err(format!(
                "DWANI_SHERPA_CAPI_DLL points to missing file: {}",
                p.display()
            ));
        }
    }

    let mut candidates = Vec::new();
    if let Ok(exe) = std::env::current_exe() {
        if let Some(exe_dir) = exe.parent() {
            // Production Tauri bundle paths (resources & side-by-side)
            candidates.push(exe_dir.join("bin").join("sherpa-capi").join("sherpa-onnx-c-api.dll"));
            candidates.push(exe_dir.join("sherpa-capi").join("sherpa-onnx-c-api.dll"));
            candidates.push(exe_dir.join("resources").join("bin").join("sherpa-capi").join("sherpa-onnx-c-api.dll"));
            candidates.push(exe_dir.join("resources").join("sherpa-capi").join("sherpa-onnx-c-api.dll"));
            candidates.push(exe_dir.join("sherpa-onnx-c-api.dll"));
            #[cfg(debug_assertions)]
            if let Some(p1) = exe_dir.parent() {
                if let Some(p2) = p1.parent() {
                    candidates.push(p2.join("bin").join("sherpa-capi").join("sherpa-onnx-c-api.dll"));
                }
            }
        }
    }
    #[cfg(debug_assertions)]
    if let Ok(cwd) = std::env::current_dir() {
        candidates.push(
            cwd.join("apps")
                .join("windows")
                .join("src-tauri")
                .join("bin")
                .join("sherpa-capi")
                .join("sherpa-onnx-c-api.dll"),
        );
        candidates.push(cwd.join("bin").join("sherpa-capi").join("sherpa-onnx-c-api.dll"));
    }

    for c in &candidates {
        if c.is_file() {
            return Ok(c.clone());
        }
    }

    Err(format!(
        "sherpa-onnx-c-api.dll not found. Checked: {}",
        candidates
            .iter()
            .map(|p| p.display().to_string())
            .collect::<Vec<_>>()
            .join(", ")
    ))
}

fn resolve_idle_unload_duration() -> Option<Duration> {
    let raw = std::env::var("DWANI_INDIC_IDLE_UNLOAD_SECS").ok();
    let secs = raw
        .as_deref()
        .map(str::trim)
        .filter(|s| !s.is_empty())
        .and_then(|s| s.parse::<u64>().ok())
        .unwrap_or(300);
    if secs == 0 {
        None
    } else {
        Some(Duration::from_secs(secs))
    }
}

enum StdinMsg {
    Line(String),
    Eof,
}

fn worker_log(msg: &str) {
    let _ = writeln!(io::stderr(), "{msg}");
}

fn main() {
    let dll_path = match resolve_capi_dll_path() {
        Ok(p) => p,
        Err(e) => {
            worker_log(&format!("[dwani-indic-worker] {}", e));
            std::process::exit(2);
        }
    };

    let api = match SherpaApi::load(&dll_path) {
        Ok(a) => a,
        Err(e) => {
            worker_log(&format!("[dwani-indic-worker] Failed loading C-API DLL: {}", e));
            std::process::exit(3);
        }
    };

    let idle_unload = resolve_idle_unload_duration();
    worker_log(&format!(
        "[dwani-indic-worker] Ready (sherpa-onnx C-API v{}, dll='{}', idle_unload={:?})",
        api.version(),
        dll_path.display(),
        idle_unload
    ));

    let (tx, rx) = mpsc::channel::<StdinMsg>();
    thread::spawn(move || {
        let stdin = io::stdin();
        let mut reader = BufReader::new(stdin.lock());
        loop {
            let mut line = String::new();
            match reader.read_line(&mut line) {
                Ok(0) => {
                    let _ = tx.send(StdinMsg::Eof);
                    break;
                }
                Ok(_) => {
                    if tx.send(StdinMsg::Line(line)).is_err() {
                        break;
                    }
                }
                Err(e) => {
                    worker_log(&format!("[dwani-indic-worker] stdin read error: {}", e));
                    let _ = tx.send(StdinMsg::Eof);
                    break;
                }
            }
        }
    });

    let mut loaded: Option<LoadedRecognizer> = None;
    let mut last_used = Instant::now();

    loop {
        match rx.recv_timeout(Duration::from_secs(1)) {
            Ok(StdinMsg::Eof) => {
                destroy_loaded(&api, &mut loaded);
                break;
            }
            Ok(StdinMsg::Line(raw_line)) => {
                let trimmed = raw_line.trim();
                if trimmed.is_empty() {
                    continue;
                }
                let req: WorkerRequest = match serde_json::from_str(trimmed) {
                    Ok(r) => r,
                    Err(e) => {
                        write_response(&WorkerResponse::error(0, format!("Invalid JSON: {}", e)));
                        continue;
                    }
                };

                if req.cmd.as_deref() == Some("shutdown") {
                    destroy_loaded(&api, &mut loaded);
                    write_response(&WorkerResponse {
                        id: req.id,
                        ok: true,
                        text: None,
                        error: None,
                        model_loaded_ms: None,
                        decode_ms: None,
                        reused_recognizer: None,
                        shutdown: Some(true),
                    });
                    break;
                }

                let model = match req.model.as_deref().map(str::trim).filter(|s| !s.is_empty()) {
                    Some(m) => m.to_string(),
                    None => {
                        write_response(&WorkerResponse::error(req.id, "Missing 'model' field"));
                        continue;
                    }
                };
                let tokens = match req.tokens.as_deref().map(str::trim).filter(|s| !s.is_empty()) {
                    Some(t) => t.to_string(),
                    None => {
                        write_response(&WorkerResponse::error(req.id, "Missing 'tokens' field"));
                        continue;
                    }
                };
                let wav = match req.wav.as_deref().map(str::trim).filter(|s| !s.is_empty()) {
                    Some(w) => w.to_string(),
                    None => {
                        write_response(&WorkerResponse::error(req.id, "Missing 'wav' field"));
                        continue;
                    }
                };
                let threads = req.threads.unwrap_or(8).clamp(1, 32);

                let needs_reload = match &loaded {
                    Some(cur) => cur.model != model || cur.tokens != tokens || cur.threads != threads,
                    None => true,
                };

                let mut model_loaded_ms = 0u64;
                let reused = !needs_reload;

                if needs_reload {
                    destroy_loaded(&api, &mut loaded);
                    let load_t0 = Instant::now();
                    match create_nemo_ctc_recognizer(&api, &model, &tokens, threads) {
                        Ok(rec) => {
                            model_loaded_ms = load_t0.elapsed().as_millis() as u64;
                            loaded = Some(rec);
                        }
                        Err(e) => {
                            write_response(&WorkerResponse::error(req.id, e));
                            continue;
                        }
                    }
                }

                let decode_t0 = Instant::now();
                let result = match loaded.as_ref() {
                    Some(rec) => decode_wav(&api, rec, Path::new(&wav)),
                    None => Err("Internal error: recognizer missing after load".to_string()),
                };
                let decode_ms = decode_t0.elapsed().as_millis() as u64;
                last_used = Instant::now();

                match result {
                    Ok(text) => {
                        write_response(&WorkerResponse {
                            id: req.id,
                            ok: true,
                            text: Some(text),
                            error: None,
                            model_loaded_ms: Some(model_loaded_ms),
                            decode_ms: Some(decode_ms),
                            reused_recognizer: Some(reused),
                            shutdown: None,
                        });
                    }
                    Err(e) => {
                        write_response(&WorkerResponse::error(req.id, e));
                    }
                }
            }
            Err(mpsc::RecvTimeoutError::Timeout) => {
                if let Some(limit) = idle_unload {
                    if loaded.is_some() && last_used.elapsed() >= limit {
                        destroy_loaded(&api, &mut loaded);
                        worker_log(&format!(
                            "[dwani-indic-worker] Unloaded idle recognizer after {}s",
                            limit.as_secs()
                        ));
                    }
                }
            }
            Err(mpsc::RecvTimeoutError::Disconnected) => {
                destroy_loaded(&api, &mut loaded);
                break;
            }
        }
    }
}
