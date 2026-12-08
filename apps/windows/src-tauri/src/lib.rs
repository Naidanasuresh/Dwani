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

pub fn install_panic_hook() {
    PANIC_HOOK_ONCE.call_once(|| {
        let prev = std::panic::take_hook();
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
            prev(info);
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

    let ctrl_space = Shortcut::new(Some(Modifiers::CONTROL), Code::Space);
    let ctrl_shift_space =
        Shortcut::new(Some(Modifiers::CONTROL | Modifiers::SHIFT), Code::Space);
    let registered_shortcut_state = Arc::new(RegisteredShortcutState::default());
    let handler_shortcut_state = Arc::clone(&registered_shortcut_state);

    tauri::Builder::default()
        .plugin(tauri_plugin_single_instance::init(|app, _args, _cwd| {
            if let Some(window) = app.get_webview_window("main") {
                let _ = window.unminimize();
                let _ = window.show();
                let _ = window.set_focus();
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
            if let Ok(cache_dir) = app.path().app_cache_dir() {
                audio_vad::cleanup_stale_segment_dirs(&cache_dir);
                // Failed recordings can be retried only while the current UI session
                // is alive. Respect the explicit developer opt-in for keeping audio.
                if std::env::var("DWANI_KEEP_RECORDINGS").as_deref() != Ok("1") {
                    audio::cleanup_stale_recordings(&cache_dir, SystemTime::now());
                }
            }
            let gs = app.global_shortcut();
            let (active_shortcut, status) =
                select_shortcut_registration(ctrl_space, ctrl_shift_space, |s| {
                    gs.register(s).map_err(|e| e.to_string())
                });
            registered_shortcut_state.set(active_shortcut);
            app.manage(registered_shortcut_state);
            app.manage(status);

            if let Ok(_hud) = tauri::WebviewWindowBuilder::new(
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
                position_hud_window(app.handle(), "bottom-center", 76.0, 24.0);
            }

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
            stt::get_translation_session,
            stt::set_translation_session,
            stt::reprocess_transcript,
            text_insertion::capture_insertion_target,
            text_insertion::insert_text_at_focus,
            sound_player::play_feedback_sound,
            set_hud_visible,
        ])
        .build(tauri::generate_context!())
        .expect("error while building tauri application")
        .run(|app_handle, event| {
            if let tauri::RunEvent::Exit = event {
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
