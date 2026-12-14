pub mod asr;
mod audio;
pub mod audio_norm;
pub mod audio_vad;
mod nlp;
mod sound_player;
mod stt;
mod text_insertion;

use std::backtrace::Backtrace;
use std::fs::{self, OpenOptions};
use std::io::Write;
use std::path::PathBuf;
use std::sync::{Arc, Mutex, Once};
use std::time::{SystemTime, UNIX_EPOCH};

use serde::Serialize;
use tauri::{Emitter, Manager};
use tauri_plugin_global_shortcut::{Code, GlobalShortcutExt, Modifiers, Shortcut, ShortcutState};

/// Writes a diagnostic line to stderr without ever panicking (e.g. if stderr
/// is a closed pipe on Windows GUI builds returning os error 232).
pub fn safe_log(msg: &str) {
    let _ = writeln!(std::io::stderr(), "{msg}");
}

static PANIC_HOOK_ONCE: Once = Once::new();

fn panic_log_path() -> Option<PathBuf> {
    #[cfg(windows)]
    {
        if let Ok(local) = std::env::var("LOCALAPPDATA") {
            let trimmed = local.trim();
            if !trimmed.is_empty() {
                return Some(
                    PathBuf::from(trimmed)
                        .join("com.dwani.desktop")
                        .join("logs")
                        .join("panic.log"),
                );
            }
        }
    }
    std::env::current_exe()
        .ok()
        .and_then(|p| p.parent().map(|d| d.join("panic.log")))
}

fn write_panic_log(path: &PathBuf, entry: &str) {
    if let Some(parent) = path.parent() {
        let _ = fs::create_dir_all(parent);
    }
    if let Ok(mut f) = OpenOptions::new().create(true).append(true).open(path) {
        let _ = f.write_all(entry.as_bytes());
        let _ = f.flush();
    }
}

fn startup_log_path() -> Option<PathBuf> {
    #[cfg(windows)]
    {
        if let Ok(local) = std::env::var("LOCALAPPDATA") {
            let trimmed = local.trim();
            if !trimmed.is_empty() {
                return Some(
                    PathBuf::from(trimmed)
                        .join("com.dwani.desktop")
                        .join("logs")
                        .join("startup.log"),
                );
            }
        }
    }
    std::env::current_exe()
        .ok()
        .and_then(|p| p.parent().map(|d| d.join("startup.log")))
}

#[cfg(windows)]
fn win32_window_diagnostics(hwnd_val: isize) -> String {
    use std::ffi::c_void;

    #[repr(C)]
    #[derive(Default)]
    struct Rect {
        left: i32,
        top: i32,
        right: i32,
        bottom: i32,
    }

    #[link(name = "user32")]
    unsafe extern "system" {
        fn IsWindow(hwnd: isize) -> i32;
        fn IsWindowVisible(hwnd: isize) -> i32;
        fn IsIconic(hwnd: isize) -> i32;
        fn GetWindowThreadProcessId(hwnd: isize, lpdw_process_id: *mut u32) -> u32;
        fn GetWindowLongPtrW(hwnd: isize, n_index: i32) -> isize;
        fn GetWindow(hwnd: isize, u_cmd: u32) -> isize;
        fn GetWindowRect(hwnd: isize, lp_rect: *mut Rect) -> i32;
        fn GetProcessWindowStation() -> *mut c_void;
        fn GetThreadDesktop(dw_thread_id: u32) -> *mut c_void;
        fn GetUserObjectInformationW(
            h_obj: *mut c_void,
            n_index: i32,
            pv_info: *mut u16,
            n_length: u32,
            lpn_length_needed: *mut u32,
        ) -> i32;
    }

    #[link(name = "kernel32")]
    unsafe extern "system" {
        fn GetCurrentThreadId() -> u32;
    }

    unsafe {
        let is_win = IsWindow(hwnd_val) != 0;
        let is_vis = IsWindowVisible(hwnd_val) != 0;
        let is_iconic = IsIconic(hwnd_val) != 0;
        let mut pid = 0_u32;
        let tid = GetWindowThreadProcessId(hwnd_val, &mut pid);
        let style = GetWindowLongPtrW(hwnd_val, -16) as usize;
        let ex_style = GetWindowLongPtrW(hwnd_val, -20) as usize;
        let owner = GetWindow(hwnd_val, 4);
        let mut rect = Rect::default();
        let rect_ok = GetWindowRect(hwnd_val, &mut rect) != 0;

        let read_uoi = |handle: *mut c_void| -> String {
            if handle.is_null() {
                return "<null>".to_string();
            }
            let mut buf = [0_u16; 256];
            let mut needed = 0_u32;
            if GetUserObjectInformationW(
                handle,
                2,
                buf.as_mut_ptr(),
                (buf.len() * 2) as u32,
                &mut needed,
            ) != 0
            {
                let len = buf.iter().position(|&c| c == 0).unwrap_or(buf.len());
                String::from_utf16_lossy(&buf[..len])
            } else {
                "<err>".to_string()
            }
        };

        let winsta = read_uoi(GetProcessWindowStation());
        let desktop = read_uoi(GetThreadDesktop(GetCurrentThreadId()));

        format!(
            "hwnd=0x{hwnd_val:X} is_window={is_win} is_visible={is_vis} is_iconic={is_iconic} pid={pid} tid={tid} winsta={winsta} desktop={desktop} style=0x{style:08X}(WS_VISIBLE={}) ex_style=0x{ex_style:08X}(TOOLWINDOW={} APPWINDOW={}) owner=0x{owner:X} rect_ok={rect_ok} rect=({},{},{},{})",
            (style & 0x1000_0000) != 0,
            (ex_style & 0x0000_0080) != 0,
            (ex_style & 0x0004_0000) != 0,
            rect.left,
            rect.top,
            rect.right,
            rect.bottom
        )
    }
}

#[cfg(not(windows))]
fn win32_window_diagnostics(hwnd_val: isize) -> String {
    format!("hwnd=0x{hwnd_val:X} (non-windows)")
}

fn log_startup(msg: &str) {
    let ts = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_millis())
        .unwrap_or(0);
    let pid = std::process::id();
    let line = format!("[{ts}][pid={pid}] {msg}\n");
    if let Some(path) = startup_log_path() {
        write_panic_log(&path, &line);
    }
    safe_log(&format!("[dwani-startup][pid={pid}] {msg}"));
}

pub fn install_panic_hook() {
    PANIC_HOOK_ONCE.call_once(|| {
        // Tauri's Windows GUI process may have no attached stderr pipe.
        // Do not chain to Rust's default hook: it writes to stderr and can
        // panic again with ERROR_NO_DATA / "The pipe is being closed",
        // masking the original startup failure.
        std::panic::set_hook(Box::new(move |info| {
            let ts = SystemTime::now()
                .duration_since(UNIX_EPOCH)
                .map(|d| d.as_millis())
                .unwrap_or(0);
            let thread_name = std::thread::current()
                .name()
                .unwrap_or("<unnamed>")
                .to_string();
            let location = info
                .location()
                .map(|l| format!("{}:{}:{}", l.file(), l.line(), l.column()))
                .unwrap_or_else(|| "<unknown>".to_string());
            let message = if let Some(s) = info.payload().downcast_ref::<&str>() {
                (*s).to_string()
            } else if let Some(s) = info.payload().downcast_ref::<String>() {
                s.clone()
            } else {
                "<non-string panic payload>".to_string()
            };
            let bt = Backtrace::force_capture();
            let entry = format!(
                "=== DWANI PANIC ===\ntimestamp_unix_ms: {ts}\nthread: {thread_name}\nlocation: {location}\nmessage: {message}\nbacktrace:\n{bt}\n\n"
            );
            if let Some(path) = panic_log_path() {
                write_panic_log(&path, &entry);
            }
            safe_log(&format!("[dwani-panic] {location}: {message}"));
        }));
    });
}

#[derive(Debug, Clone, Serialize, PartialEq, Eq)]
#[serde(rename_all = "camelCase")]
pub struct HotkeyStatus {
    pub shortcut: String,
    pub registered: bool,
    pub fallback_used: bool,
    pub error: Option<String>,
}

#[derive(Default)]
struct RegisteredShortcutState {
    active: Mutex<Option<Shortcut>>,
}

impl RegisteredShortcutState {
    fn set(&self, shortcut: Option<Shortcut>) {
        if let Ok(mut guard) = self.active.lock() {
            *guard = shortcut;
        }
    }

    fn matches(&self, shortcut: &Shortcut) -> bool {
        self.active
            .lock()
            .map(|guard| guard.as_ref() == Some(shortcut))
            .unwrap_or(false)
    }

    fn take(&self) -> Option<Shortcut> {
        self.active.lock().ok().and_then(|mut guard| guard.take())
    }
}

fn select_shortcut_registration<F>(
    primary: Shortcut,
    fallback: Shortcut,
    mut try_register: F,
) -> (Option<Shortcut>, HotkeyStatus)
where
    F: FnMut(Shortcut) -> Result<(), String>,
{
    match try_register(primary) {
        Ok(()) => (
            Some(primary),
            HotkeyStatus {
                shortcut: "Ctrl+Space".to_string(),
                registered: true,
                fallback_used: false,
                error: None,
            },
        ),
        Err(primary_err) => match try_register(fallback) {
            Ok(()) => (
                Some(fallback),
                HotkeyStatus {
                    shortcut: "Ctrl+Shift+Space".to_string(),
                    registered: true,
                    fallback_used: true,
                    error: Some(format!(
                        "Ctrl+Space unavailable ({primary_err}); using fallback Ctrl+Shift+Space."
                    )),
                },
            ),
            Err(fallback_err) => (
                None,
                HotkeyStatus {
                    shortcut: "Ctrl+Space".to_string(),
                    registered: false,
                    fallback_used: false,
                    error: Some(format!(
                        "Could not register Ctrl+Space ({primary_err}) or Ctrl+Shift+Space ({fallback_err})."
                    )),
                },
            ),
        },
    }
}

#[tauri::command]
fn get_hotkey_status(state: tauri::State<'_, HotkeyStatus>) -> HotkeyStatus {
    state.inner().clone()
}

#[tauri::command]
fn greet(name: &str) -> String {
    format!("Hello, {}! You've been greeted from Rust!", name)
}

fn position_hud_window(app: &tauri::AppHandle, preset: &str, logical_w: f64, logical_h: f64) {
    let Some(hud) = app.get_webview_window("hud") else {
        return;
    };
    let Ok(Some(monitor)) = app.primary_monitor() else {
        return;
    };
    let scale = monitor.scale_factor();
    let work = monitor.work_area();
    let hud_w = (logical_w * scale).round() as i32;
    let hud_h = (logical_h * scale).round() as i32;
    let margin = (18.0 * scale).round() as i32;

    let (x, y) = match preset {
        "top-center" => (
            work.position.x + (work.size.width as i32 - hud_w) / 2,
            work.position.y + margin,
        ),
        "bottom-right" => (
            work.position.x + work.size.width as i32 - hud_w - margin,
            work.position.y + work.size.height as i32 - hud_h - margin,
        ),
        _ => (
            work.position.x + (work.size.width as i32 - hud_w) / 2,
            work.position.y + work.size.height as i32 - hud_h - margin,
        ),
    };
    let _ = hud.set_position(tauri::Position::Physical(tauri::PhysicalPosition::new(x, y)));
}

#[tauri::command]
fn set_hud_visible(
    app: tauri::AppHandle,
    visible: bool,
    position_preset: Option<String>,
    mode: Option<String>,
) {
    let Some(hud) = app.get_webview_window("hud") else {
        return;
    };
    if visible {
        let (w, h) = match mode.as_deref() {
            Some("error") => (264.0, 56.0),
            Some("active") => (176.0, 56.0),
            _ => (76.0, 24.0),
        };
        let _ = hud.set_size(tauri::Size::Logical(tauri::LogicalSize::new(w, h)));
        position_hud_window(
            &app,
            position_preset.as_deref().unwrap_or("bottom-center"),
            w,
            h,
        );
        let _ = hud.show();
    } else {
        let _ = hud.hide();
    }
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    install_panic_hook();
    log_startup(&format!(
        "run() entered; exe={:?}; args={:?}",
        std::env::current_exe().ok(),
        std::env::args().collect::<Vec<_>>()
    ));

    let ctrl_space = Shortcut::new(Some(Modifiers::CONTROL), Code::Space);
    let ctrl_shift_space =
        Shortcut::new(Some(Modifiers::CONTROL | Modifiers::SHIFT), Code::Space);
    let registered_shortcut_state = Arc::new(RegisteredShortcutState::default());
    let handler_shortcut_state = Arc::clone(&registered_shortcut_state);

    tauri::Builder::default()
        .plugin(tauri_plugin_single_instance::init(|app, args, cwd| {
            log_startup(&format!(
                "single_instance triggered: args={args:?} cwd={cwd:?}"
            ));
            if let Some(window) = app.get_webview_window("main") {
                let u = window.unminimize();
                let s = window.show();
                let f = window.set_focus();
                log_startup(&format!(
                    "single_instance main window show: unminimize={u:?} show={s:?} focus={f:?}"
                ));
            } else {
                // The main window can be destroyed while the hidden HUD keeps
                // the process alive. A later launch is routed here by the
                // single-instance plugin, so restore the missing main window
                // instead of leaving the user with a running invisible app.
                log_startup("single_instance: main window NOT FOUND; recreating it");
                match tauri::WebviewWindowBuilder::new(
                    app,
                    "main",
                    tauri::WebviewUrl::App("index.html".into()),
                )
                .title("Dwani")
                .inner_size(800.0, 600.0)
                .build()
                {
                    Ok(window) => {
                        let s = window.show();
                        let f = window.set_focus();
                        log_startup(&format!(
                            "single_instance main window recreated: show={s:?} focus={f:?}"
                        ));
                    }
                    Err(err) => {
                        log_startup(&format!(
                            "ERROR: single_instance could not recreate main window: {err}"
                        ));
                    }
                }
            }
        }))
        .plugin(tauri_plugin_opener::init())
        .plugin(
            tauri_plugin_global_shortcut::Builder::new()
                .with_handler(move |app, shortcut, event| {
                    if event.state() == ShortcutState::Pressed
                        && handler_shortcut_state.matches(shortcut)
                    {
                        let _ = app.emit("dwani://hotkey-toggle", ());
                    }
                })
                .build(),
        )
        .setup(move |app| {
            log_startup("setup() entered");
            if let Ok(cache_dir) = app.path().app_cache_dir() {
                audio_vad::cleanup_stale_segment_dirs(&cache_dir);
            }
            let gs = app.global_shortcut();
            let (active_shortcut, status) =
                select_shortcut_registration(ctrl_space, ctrl_shift_space, |s| {
                    gs.register(s).map_err(|e| e.to_string())
                });
            log_startup(&format!(
                "shortcut registration: shortcut={} registered={} fallback={} err={:?}",
                status.shortcut, status.registered, status.fallback_used, status.error
            ));
            registered_shortcut_state.set(active_shortcut);
            app.manage(registered_shortcut_state);
            app.manage(status);

            let labels: Vec<String> = app.webview_windows().keys().cloned().collect();
            log_startup(&format!("webview_windows in setup: {labels:?}"));

            if let Some(main_win) = app.get_webview_window("main") {
                let vis_before = main_win.is_visible();
                let min_before = main_win.is_minimized();
                let pos_before = main_win.outer_position();
                let size_before = main_win.outer_size();
                let url_before = main_win.url();
                let u = main_win.unminimize();
                let s = main_win.show();
                let f = main_win.set_focus();
                let vis_after = main_win.is_visible();
                let hwnd_diag = main_win
                    .hwnd()
                    .map(|h| win32_window_diagnostics(h.0 as isize))
                    .unwrap_or_else(|e| format!("hwnd_err={e}"));
                log_startup(&format!(
                    "main window: vis_before={vis_before:?} min_before={min_before:?} pos={pos_before:?} size={size_before:?} url={url_before:?} unminimize={u:?} show={s:?} focus={f:?} vis_after={vis_after:?} | {hwnd_diag}"
                ));
            } else {
                log_startup("ERROR: main webview window NOT FOUND in setup()");
            }

            match tauri::WebviewWindowBuilder::new(
                app,
                "hud",
                tauri::WebviewUrl::App("index.html?hud=1".into()),
            )
            .title("Dwani Recording HUD")
            .inner_size(76.0, 24.0)
            .decorations(false)
            .transparent(true)
            .shadow(false)
            .always_on_top(true)
            .skip_taskbar(true)
            .resizable(false)
            .focusable(false)
            .visible(false)
            .build()
            {
                Ok(_hud) => {
                    position_hud_window(app.handle(), "bottom-center", 76.0, 24.0);
                    log_startup("hud window created and positioned");
                }
                Err(err) => {
                    log_startup(&format!("ERROR creating hud window: {err}"));
                }
            }

            let removed_stale = audio::cleanup_stale_recordings(app.handle());
            log_startup(&format!("stale recordings cleaned: {removed_stale}"));

            log_startup("setup() completed Ok(())");
            Ok(())
        })
        .manage(audio::AudioRecorderState::new())
        .manage(sound_player::SoundPlayerState::new())
        .manage(text_insertion::TextInsertionState::new())
        .manage(Arc::new(asr::router::AsrRouter::new()))
        .manage(Arc::new(
            nlp::processing_pipeline::TranslationSessionState::new(),
        ))
        .invoke_handler(tauri::generate_handler![
            greet,
            get_hotkey_status,
            audio::start_recording,
            audio::stop_recording,
            audio::cancel_recording,
            audio::list_input_devices,
            audio::open_recording_folder,
            audio::open_recording_file,
            stt::get_stt_status,
            stt::transcribe_recording,
            stt::read_recording_wav_bytes,
            stt::cleanup_recording_wav,
            stt::get_translation_session,
            stt::set_translation_session,
            stt::reprocess_transcript,
            text_insertion::capture_insertion_target,
            text_insertion::insert_text_at_focus,
            sound_player::play_feedback_sound,
            set_hud_visible,
        ])
        .on_window_event(|window, event| {
            if window.label() == "main" {
                match event {
                    tauri::WindowEvent::CloseRequested { .. }
                    | tauri::WindowEvent::Destroyed => {
                        log_startup(&format!("main WindowEvent::{event:?}"));
                    }
                    _ => {}
                }
            }
        })
        .build(tauri::generate_context!())
        .expect("error while building tauri application")
        .run(|app_handle, event| {
            match &event {
                tauri::RunEvent::Ready => {
                    let diag = app_handle
                        .get_webview_window("main")
                        .and_then(|w| w.hwnd().ok())
                        .map(|h| win32_window_diagnostics(h.0 as isize))
                        .unwrap_or_else(|| "main_hwnd_unavailable".to_string());
                    log_startup(&format!("RunEvent::Ready | {diag}"));
                }
                tauri::RunEvent::ExitRequested { .. } => log_startup("RunEvent::ExitRequested"),
                tauri::RunEvent::Exit => {
                    log_startup("RunEvent::Exit");
                    if let Some(state) = app_handle.try_state::<Arc<RegisteredShortcutState>>() {
                        if let Some(shortcut) = state.take() {
                            let _ = app_handle.global_shortcut().unregister(shortcut);
                        }
                    }
                    if let Some(sound_state) = app_handle.try_state::<sound_player::SoundPlayerState>() {
                        sound_state.stop_all();
                    }
                    asr::indic_worker::shutdown_global_worker();
                }
                _ => {}
            }
        });
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn safe_log_does_not_panic() {
        safe_log("[test] safe_log ok");
    }

    #[test]
    fn shortcut_registers_primary_when_available() {
        let primary = Shortcut::new(Some(Modifiers::CONTROL), Code::Space);
        let fallback = Shortcut::new(Some(Modifiers::CONTROL | Modifiers::SHIFT), Code::Space);
        let (chosen, status) = select_shortcut_registration(primary, fallback, |_| Ok(()));
        assert_eq!(chosen, Some(primary));
        assert!(status.registered);
        assert!(!status.fallback_used);
        assert_eq!(status.shortcut, "Ctrl+Space");
        assert!(status.error.is_none());
    }

    #[test]
    fn shortcut_falls_back_to_ctrl_shift_space_when_primary_taken() {
        let primary = Shortcut::new(Some(Modifiers::CONTROL), Code::Space);
        let fallback = Shortcut::new(Some(Modifiers::CONTROL | Modifiers::SHIFT), Code::Space);
        let (chosen, status) = select_shortcut_registration(primary, fallback, |s| {
            if s == primary {
                Err("HotKey already registered".to_string())
            } else {
                Ok(())
            }
        });
        assert_eq!(chosen, Some(fallback));
        assert!(status.registered);
        assert!(status.fallback_used);
        assert_eq!(status.shortcut, "Ctrl+Shift+Space");
        assert!(status.error.is_some());
    }

    #[test]
    fn shortcut_handler_matches_registered_primary_or_fallback() {
        let primary = Shortcut::new(Some(Modifiers::CONTROL), Code::Space);
        let fallback = Shortcut::new(Some(Modifiers::CONTROL | Modifiers::SHIFT), Code::Space);
        let state = RegisteredShortcutState::default();
        state.set(Some(fallback));
        assert!(!state.matches(&primary));
        assert!(state.matches(&fallback));
        assert_eq!(state.take(), Some(fallback));
        assert!(!state.matches(&fallback));
    }
}
