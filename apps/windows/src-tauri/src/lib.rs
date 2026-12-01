pub mod asr;
mod audio;
pub mod audio_vad;
mod nlp;
mod stt;

use std::sync::Arc;

use serde::Serialize;
use tauri::{Emitter, Manager};
use tauri_plugin_global_shortcut::{Code, GlobalShortcutExt, Modifiers, Shortcut, ShortcutState};

#[derive(Debug, Clone, Serialize)]
#[serde(rename_all = "camelCase")]
struct HotkeyStatus {
    shortcut: String,
    registered: bool,
    error: Option<String>,
}

#[tauri::command]
fn get_hotkey_status(state: tauri::State<'_, HotkeyStatus>) -> HotkeyStatus {
    state.inner().clone()
}

#[tauri::command]
fn greet(name: &str) -> String {
    format!("Hello, {}! You've been greeted from Rust!", name)
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    let ctrl_space = Shortcut::new(Some(Modifiers::CONTROL), Code::Space);

    tauri::Builder::default()
        .plugin(tauri_plugin_opener::init())
        .plugin(
            tauri_plugin_global_shortcut::Builder::new()
                .with_handler(move |app, shortcut, event| {
                    if event.state() == ShortcutState::Pressed && *shortcut == ctrl_space {
                        let _ = app.emit("dwani://hotkey-toggle", ());
                    }
                })
                .build(),
        )
        .setup(move |app| {
            if let Ok(cache_dir) = app.path().app_cache_dir() {
                audio_vad::cleanup_stale_segment_dirs(&cache_dir);
            }
            let status = match app.global_shortcut().register(ctrl_space) {
                Ok(()) => HotkeyStatus {
                    shortcut: "Ctrl+Space".to_string(),
                    registered: true,
                    error: None,
                },
                Err(err) => HotkeyStatus {
                    shortcut: "Ctrl+Space".to_string(),
                    registered: false,
                    error: Some(format!(
                        "Could not register global shortcut Ctrl+Space: {err}"
                    )),
                },
            };
            app.manage(status);
            Ok(())
        })
        .manage(audio::AudioRecorderState::new())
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
        ])
        .run(tauri::generate_context!())
        .expect("error while running tauri application");
}
