use serde::{Deserialize, Serialize};
use std::io::{BufRead, BufReader, Write};
use std::path::{Path, PathBuf};
use std::process::{Child, ChildStdin, Command, Stdio};
use std::sync::{Mutex, OnceLock, mpsc};
use std::thread;
use std::time::{Duration, Instant};

#[cfg(windows)]
use std::os::windows::process::CommandExt;

#[cfg(windows)]
const CREATE_NO_WINDOW: u32 = 0x0800_0000;

const DEFAULT_WORKER_TIMEOUT_MS: u64 = 60_000;
const SHUTDOWN_ACK_TIMEOUT_MS: u64 = 1_500;

#[derive(Debug, Clone)]
pub struct WorkerTranscribeResult {
    pub text: String,
    pub model_loaded_ms: u64,
    pub decode_ms: u64,
    pub reused_recognizer: bool,
}

#[derive(Serialize)]
struct WorkerRequest<'a> {
    id: u64,
    #[serde(skip_serializing_if = "Option::is_none")]
    cmd: Option<&'a str>,
    #[serde(skip_serializing_if = "Option::is_none")]
    model: Option<&'a str>,
    #[serde(skip_serializing_if = "Option::is_none")]
    tokens: Option<&'a str>,
    #[serde(skip_serializing_if = "Option::is_none")]
    threads: Option<i32>,
    #[serde(skip_serializing_if = "Option::is_none")]
    wav: Option<&'a str>,
}

#[derive(Deserialize, Debug)]
struct WorkerResponse {
    id: u64,
    ok: bool,
    #[serde(default)]
    text: Option<String>,
    #[serde(default)]
    error: Option<String>,
    #[serde(default)]
    model_loaded_ms: Option<u64>,
    #[serde(default)]
    decode_ms: Option<u64>,
    #[serde(default)]
    reused_recognizer: Option<bool>,
    #[serde(default)]
    shutdown: Option<bool>,
}

struct SpawnedWorker {
    child: Child,
    stdin: ChildStdin,
    stdout_rx: mpsc::Receiver<Result<String, String>>,
}

impl SpawnedWorker {
    fn terminate(&mut self) {
        if let Ok(None) = self.child.try_wait() {
            let _ = self.child.kill();
            let _ = self.child.wait();
        }
    }
}

pub struct IndicWorkerClient {
    worker: Option<SpawnedWorker>,
    next_id: u64,
    timeout: Duration,
    worker_exe_override: Option<PathBuf>,
    capi_dll_override: Option<PathBuf>,
    idle_unload_secs_override: Option<u64>,
}

impl IndicWorkerClient {
    pub fn new() -> Self {
        Self {
            worker: None,
            next_id: 0,
            timeout: resolve_worker_timeout(),
            worker_exe_override: None,
            capi_dll_override: None,
            idle_unload_secs_override: None,
        }
    }

    pub fn with_overrides(
        worker_exe_override: Option<PathBuf>,
        capi_dll_override: Option<PathBuf>,
        idle_unload_secs_override: Option<u64>,
        timeout: Duration,
    ) -> Self {
        Self {
            worker: None,
            next_id: 0,
            timeout,
            worker_exe_override,
            capi_dll_override,
            idle_unload_secs_override,
        }
    }

    fn resolve_exe(&self) -> Result<PathBuf, String> {
        if let Some(p) = &self.worker_exe_override {
            if p.is_file() {
                return Ok(p.clone());
            }
            return Err(format!("Worker executable not found: {}", p.display()));
        }
        resolve_worker_exe_path()
    }

    fn ensure_running(&mut self) -> Result<(), String> {
        if let Some(ref mut w) = self.worker {
            match w.child.try_wait() {
                Ok(None) => return Ok(()),
                Ok(Some(status)) => {
                    crate::safe_log(&format!(
                        "[indic-worker] Persistent worker exited unexpectedly ({}); restarting",
                        status
                    ));
                    self.worker = None;
                }
                Err(e) => {
                    crate::safe_log(&format!(
                        "[indic-worker] Failed polling worker status ({}); restarting",
                        e
                    ));
                    w.terminate();
                    self.worker = None;
                }
            }
        }

        let exe_path = self.resolve_exe()?;
        let mut cmd = Command::new(&exe_path);
        cmd.stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::piped());

        if let Some(dll) = &self.capi_dll_override {
            cmd.env("DWANI_SHERPA_CAPI_DLL", dll);
        }
        if let Some(idle_secs) = self.idle_unload_secs_override {
            cmd.env("DWANI_INDIC_IDLE_UNLOAD_SECS", idle_secs.to_string());
        }

        #[cfg(windows)]
        {
            cmd.creation_flags(CREATE_NO_WINDOW);
        }

        let mut child = cmd.spawn().map_err(|e| {
            format!(
                "Failed to spawn persistent worker '{}': {}",
                exe_path.display(),
                e
            )
        })?;

        let stdin = child
            .stdin
            .take()
            .ok_or_else(|| "Worker stdin pipe unavailable".to_string())?;
        let stdout = child
            .stdout
            .take()
            .ok_or_else(|| "Worker stdout pipe unavailable".to_string())?;
        let stderr = child.stderr.take();

        if let Some(err_pipe) = stderr {
            thread::spawn(move || {
                let reader = BufReader::new(err_pipe);
                for line in reader.lines().map_while(Result::ok) {
                    crate::safe_log(&line);
                }
            });
        }

        let (tx, rx) = mpsc::channel::<Result<String, String>>();
        thread::spawn(move || {
            let mut reader = BufReader::new(stdout);
            loop {
                let mut line = String::new();
                match reader.read_line(&mut line) {
                    Ok(0) => {
                        let _ = tx.send(Err("Worker stdout closed (EOF)".to_string()));
                        break;
                    }
                    Ok(_) => {
                        if tx.send(Ok(line)).is_err() {
                            break;
                        }
                    }
                    Err(e) => {
                        let _ = tx.send(Err(format!("Worker stdout read error: {}", e)));
                        break;
                    }
                }
            }
        });

        self.worker = Some(SpawnedWorker {
            child,
            stdin,
            stdout_rx: rx,
        });
        Ok(())
    }

    pub fn transcribe(
        &mut self,
        model_path: &Path,
        tokens_path: &Path,
        threads: i32,
        wav_path: &Path,
    ) -> Result<WorkerTranscribeResult, String> {
        self.ensure_running()?;
        self.next_id = self.next_id.wrapping_add(1).max(1);
        let req_id = self.next_id;

        let model_str = model_path.to_string_lossy();
        let tokens_str = tokens_path.to_string_lossy();
        let wav_str = wav_path.to_string_lossy();

        let req = WorkerRequest {
            id: req_id,
            cmd: None,
            model: Some(model_str.as_ref()),
            tokens: Some(tokens_str.as_ref()),
            threads: Some(threads.max(1)),
            wav: Some(wav_str.as_ref()),
        };

        let line = serde_json::to_string(&req)
            .map_err(|e| format!("Failed to serialize worker request: {}", e))?;

        let write_res = {
            let w = self.worker.as_mut().expect("worker present");
            writeln!(w.stdin, "{}", line).and_then(|_| w.stdin.flush())
        };

        if let Err(e) = write_res {
            self.kill_and_clear();
            return Err(format!("Failed writing to persistent worker stdin: {}", e));
        }

        let deadline = Instant::now() + self.timeout;
        loop {
            let remaining = deadline.saturating_duration_since(Instant::now());
            if remaining.is_zero() {
                self.kill_and_clear();
                return Err(format!(
                    "Persistent worker timed out after {} ms",
                    self.timeout.as_millis()
                ));
            }

            let recv_res = {
                let w = self.worker.as_ref().expect("worker present");
                w.stdout_rx.recv_timeout(remaining)
            };

            match recv_res {
                Ok(Ok(raw_line)) => {
                    let trimmed = raw_line.trim();
                    if trimmed.is_empty() {
                        continue;
                    }
                    let resp: WorkerResponse = match serde_json::from_str(trimmed) {
                        Ok(r) => r,
                        Err(e) => {
                            self.kill_and_clear();
                            return Err(format!(
                                "Malformed JSON from persistent worker: {} (line='{}')",
                                e, trimmed
                            ));
                        }
                    };
                    if resp.id != req_id {
                        continue;
                    }
                    if !resp.ok {
                        return Err(resp
                            .error
                            .unwrap_or_else(|| "Persistent worker returned unknown error".into()));
                    }
                    return Ok(WorkerTranscribeResult {
                        text: resp.text.unwrap_or_default(),
                        model_loaded_ms: resp.model_loaded_ms.unwrap_or(0),
                        decode_ms: resp.decode_ms.unwrap_or(0),
                        reused_recognizer: resp.reused_recognizer.unwrap_or(false),
                    });
                }
                Ok(Err(pipe_err)) => {
                    self.kill_and_clear();
                    return Err(pipe_err);
                }
                Err(mpsc::RecvTimeoutError::Timeout) => {
                    self.kill_and_clear();
                    return Err(format!(
                        "Persistent worker timed out after {} ms",
                        self.timeout.as_millis()
                    ));
                }
                Err(mpsc::RecvTimeoutError::Disconnected) => {
                    self.kill_and_clear();
                    return Err("Persistent worker stdout channel disconnected".to_string());
                }
            }
        }
    }

    pub fn shutdown(&mut self) {
        let Some(mut w) = self.worker.take() else {
            return;
        };

        self.next_id = self.next_id.wrapping_add(1).max(1);
        let req = WorkerRequest {
            id: self.next_id,
            cmd: Some("shutdown"),
            model: None,
            tokens: None,
            threads: None,
            wav: None,
        };
        if let Ok(line) = serde_json::to_string(&req) {
            if writeln!(w.stdin, "{}", line).is_ok() {
                let _ = w.stdin.flush();
                let deadline = Instant::now() + Duration::from_millis(SHUTDOWN_ACK_TIMEOUT_MS);
                while Instant::now() < deadline {
                    let rem = deadline.saturating_duration_since(Instant::now());
                    match w.stdout_rx.recv_timeout(rem) {
                        Ok(Ok(raw)) => {
                            if let Ok(resp) = serde_json::from_str::<WorkerResponse>(raw.trim()) {
                                if resp.id == req.id && resp.shutdown == Some(true) {
                                    break;
                                }
                            }
                        }
                        _ => break,
                    }
                }
            }
        }

        let wait_deadline = Instant::now() + Duration::from_millis(500);
        loop {
            match w.child.try_wait() {
                Ok(Some(_)) => return,
                Ok(None) if Instant::now() < wait_deadline => {
                    thread::sleep(Duration::from_millis(25));
                }
                _ => {
                    w.terminate();
                    return;
                }
            }
        }
    }

    fn kill_and_clear(&mut self) {
        if let Some(mut w) = self.worker.take() {
            w.terminate();
        }
    }

    #[cfg(test)]
    fn is_running(&mut self) -> bool {
        if let Some(ref mut w) = self.worker {
            matches!(w.child.try_wait(), Ok(None))
        } else {
            false
        }
    }

    #[cfg(test)]
    fn force_kill_child_for_test(&mut self) {
        if let Some(ref mut w) = self.worker {
            let _ = w.child.kill();
            let _ = w.child.wait();
        }
    }
}

impl Drop for IndicWorkerClient {
    fn drop(&mut self) {
        self.shutdown();
    }
}

static GLOBAL_WORKER: OnceLock<Mutex<IndicWorkerClient>> = OnceLock::new();

fn global_worker() -> &'static Mutex<IndicWorkerClient> {
    GLOBAL_WORKER.get_or_init(|| Mutex::new(IndicWorkerClient::new()))
}

pub fn is_persistent_worker_enabled() -> bool {
    std::env::var("DWANI_INDIC_PERSISTENT")
        .ok()
        .map(|v| {
            let t = v.trim();
            t == "1" || t.eq_ignore_ascii_case("true")
        })
        .unwrap_or(false)
}

pub fn resolve_worker_timeout() -> Duration {
    let ms = std::env::var("DWANI_INDIC_WORKER_TIMEOUT_MS")
        .ok()
        .and_then(|v| v.trim().parse::<u64>().ok())
        .filter(|&ms| ms >= 100)
        .unwrap_or(DEFAULT_WORKER_TIMEOUT_MS);
    Duration::from_millis(ms)
}

pub fn resolve_worker_exe_path() -> Result<PathBuf, String> {
    if let Ok(explicit) = std::env::var("DWANI_INDIC_WORKER_EXE") {
        let trimmed = explicit.trim();
        if !trimmed.is_empty() {
            let p = PathBuf::from(trimmed);
            if p.is_file() {
                return Ok(p);
            }
            return Err(format!(
                "DWANI_INDIC_WORKER_EXE points to missing file: {}",
                p.display()
            ));
        }
    }

    let exe_name = if cfg!(windows) {
        "dwani_indic_worker.exe"
    } else {
        "dwani_indic_worker"
    };

    let mut candidates = Vec::new();
    if let Ok(cur) = std::env::current_exe() {
        if let Some(dir) = cur.parent() {
            // Production Tauri bundle (externalBin places worker next to main exe)
            candidates.push(dir.join(exe_name));
            candidates.push(dir.join("bin").join(exe_name));
            candidates.push(dir.join("resources").join(exe_name));
            candidates.push(dir.join("resources").join("bin").join(exe_name));
            #[cfg(any(debug_assertions, test))]
            if let Some(parent) = dir.parent() {
                candidates.push(parent.join(exe_name));
            }
        }
    }
    #[cfg(any(debug_assertions, test))]
    if let Ok(cwd) = std::env::current_dir() {
        candidates.push(
            cwd.join("apps")
                .join("windows")
                .join("src-tauri")
                .join("target")
                .join("debug")
                .join(exe_name),
        );
        candidates.push(cwd.join("target").join("debug").join(exe_name));
    }

    for c in &candidates {
        if c.is_file() {
            return Ok(c.clone());
        }
    }

    Err(format!(
        "Persistent worker executable '{}' not found. Checked: {}",
        exe_name,
        candidates
            .iter()
            .map(|p| p.display().to_string())
            .collect::<Vec<_>>()
            .join(", ")
    ))
}

pub fn transcribe_with_global_worker(
    model_path: &Path,
    tokens_path: &Path,
    threads: i32,
    wav_path: &Path,
) -> Result<WorkerTranscribeResult, String> {
    let mut guard = global_worker()
        .lock()
        .map_err(|_| "Persistent worker mutex poisoned".to_string())?;
    guard.transcribe(model_path, tokens_path, threads, wav_path)
}

pub fn shutdown_global_worker() {
    if let Some(lock) = GLOBAL_WORKER.get() {
        if let Ok(mut guard) = lock.lock() {
            guard.shutdown();
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn workspace_capi_dll() -> PathBuf {
        PathBuf::from(env!("CARGO_MANIFEST_DIR"))
            .join("bin")
            .join("sherpa-capi")
            .join("sherpa-onnx-c-api.dll")
    }

    fn find_real_worker_exe() -> Option<PathBuf> {
        resolve_worker_exe_path().ok()
    }

    #[test]
    fn startup_failure_when_exe_missing() {
        let mut client = IndicWorkerClient::with_overrides(
            Some(PathBuf::from("C:\\nonexistent\\dwani_indic_worker_missing.exe")),
            None,
            None,
            Duration::from_secs(2),
        );
        let err = client
            .transcribe(
                Path::new("m.onnx"),
                Path::new("t.txt"),
                4,
                Path::new("w.wav"),
            )
            .expect_err("expected missing worker exe error");
        assert!(err.contains("not found"), "unexpected err: {err}");
        assert!(!client.is_running());
    }

    #[test]
    fn missing_capi_dll_fails_cleanly_on_worker_startup() {
        let Some(worker_exe) = find_real_worker_exe() else {
            eprintln!("Skipping test: dwani_indic_worker.exe not built yet");
            return;
        };
        let mut client = IndicWorkerClient::with_overrides(
            Some(worker_exe),
            Some(PathBuf::from("C:\\nonexistent\\missing-sherpa-onnx-c-api.dll")),
            None,
            Duration::from_secs(5),
        );
        let err = client
            .transcribe(
                Path::new("m.onnx"),
                Path::new("t.txt"),
                4,
                Path::new("w.wav"),
            )
            .expect_err("expected missing DLL failure");
        assert!(!err.is_empty());
        assert!(!client.is_running());
    }

    #[test]
    fn invalid_model_and_wav_return_structured_error_without_killing_worker() {
        let Some(worker_exe) = find_real_worker_exe() else {
            eprintln!("Skipping test: dwani_indic_worker.exe not built yet");
            return;
        };
        let dll = workspace_capi_dll();
        if !dll.is_file() {
            eprintln!("Skipping test: sherpa-onnx-c-api.dll missing");
            return;
        }
        let mut client = IndicWorkerClient::with_overrides(
            Some(worker_exe),
            Some(dll),
            None,
            Duration::from_secs(5),
        );

        let err1 = client
            .transcribe(
                Path::new("C:\\nonexistent\\model.onnx"),
                Path::new("C:\\nonexistent\\tokens.txt"),
                4,
                Path::new("C:\\nonexistent\\audio.wav"),
            )
            .expect_err("expected error for missing model");
        assert!(err1.contains("Model file not found"), "got: {err1}");
        assert!(client.is_running(), "worker should stay alive on bad request");

        client.shutdown();
        assert!(!client.is_running());
    }

    #[test]
    fn crash_and_restart_recovers_cleanly() {
        let Some(worker_exe) = find_real_worker_exe() else {
            eprintln!("Skipping test: dwani_indic_worker.exe not built yet");
            return;
        };
        let dll = workspace_capi_dll();
        if !dll.is_file() {
            return;
        }
        let mut client = IndicWorkerClient::with_overrides(
            Some(worker_exe),
            Some(dll),
            None,
            Duration::from_secs(5),
        );

        let _ = client.transcribe(
            Path::new("C:\\nonexistent\\model.onnx"),
            Path::new("C:\\nonexistent\\tokens.txt"),
            4,
            Path::new("C:\\nonexistent\\audio.wav"),
        );
        assert!(client.is_running());

        // Simulate worker crash
        client.force_kill_child_for_test();
        assert!(!client.is_running());

        // Next request must detect exit, respawn, and handle request cleanly
        let err2 = client
            .transcribe(
                Path::new("C:\\nonexistent\\model2.onnx"),
                Path::new("C:\\nonexistent\\tokens2.txt"),
                4,
                Path::new("C:\\nonexistent\\audio2.wav"),
            )
            .expect_err("expected structured error after respawn");
        assert!(err2.contains("Model file not found"), "got: {err2}");
        assert!(client.is_running(), "worker should be running after respawn");
        client.shutdown();
    }

    #[test]
    fn timeout_kills_hung_worker() {
        let mut client = IndicWorkerClient::with_overrides(
            Some(PathBuf::from("C:\\Windows\\System32\\cmd.exe")),
            None,
            None,
            Duration::from_millis(250),
        );
        // cmd.exe without /c waits interactively on stdin and never prints JSON response
        let err = client
            .transcribe(
                Path::new("m.onnx"),
                Path::new("t.txt"),
                4,
                Path::new("w.wav"),
            )
            .expect_err("expected timeout");
        assert!(
            err.contains("timed out") || err.contains("Malformed JSON"),
            "unexpected err: {err}"
        );
        assert!(!client.is_running());
    }

    #[test]
    fn real_model_reuse_and_idle_unload_if_present() {
        let Some(worker_exe) = find_real_worker_exe() else {
            return;
        };
        let dll = workspace_capi_dll();
        let Ok(local_app_data) = std::env::var("LOCALAPPDATA") else {
            return;
        };
        let base = PathBuf::from(local_app_data).join("com.dwani.desktop");
        let model = base.join("models").join("indicconformer-te.int8.onnx");
        let tokens = base.join("models").join("indicconformer-tokens.txt");
        let wav = base.join("recordings").join("rec-1796106495453-6.wav");
        if !dll.is_file() || !model.is_file() || !tokens.is_file() || !wav.is_file() {
            eprintln!("Skipping real model test: model or TG-BM-03 wav not present");
            return;
        }

        let mut client = IndicWorkerClient::with_overrides(
            Some(worker_exe),
            Some(dll),
            Some(2), // 2 second idle unload
            Duration::from_secs(60),
        );

        let r1 = client
            .transcribe(&model, &tokens, 8, &wav)
            .expect("first transcribe failed");
        assert!(!r1.reused_recognizer, "first request must load model");
        assert!(!r1.text.trim().is_empty());

        let r2 = client
            .transcribe(&model, &tokens, 8, &wav)
            .expect("second transcribe failed");
        assert!(r2.reused_recognizer, "second request must reuse recognizer");
        assert_eq!(r2.model_loaded_ms, 0);
        assert_eq!(r1.text, r2.text, "reused recognizer output must match");

        // Wait > 2s for idle unload to fire while stdin is idle
        thread::sleep(Duration::from_secs(3));
        assert!(client.is_running(), "worker process should still be alive");

        let r3 = client
            .transcribe(&model, &tokens, 8, &wav)
            .expect("third transcribe after idle unload failed");
        assert!(
            !r3.reused_recognizer,
            "recognizer should have been unloaded after idle timeout and reloaded"
        );
        assert_eq!(r1.text, r3.text);

        client.shutdown();
    }
}
