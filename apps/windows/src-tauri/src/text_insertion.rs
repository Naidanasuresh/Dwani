use serde::{Deserialize, Serialize};
use std::collections::HashSet;
use std::sync::Mutex;
use std::time::Duration;

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum InsertionStatus {
    Inserted,
    ClipboardFallback,
    Skipped,
    DuplicatePrevented,
    FocusChanged,
    Failed,
}

#[derive(Debug, Clone, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct InsertionOutcome {
    pub status: InsertionStatus,
    pub inserted: bool,
    pub clipboard_copied: bool,
    pub clipboard_restored: bool,
    pub target_app: Option<String>,
    pub reason: Option<String>,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct FocusTarget {
    pub hwnd: isize,
    pub pid: u32,
    pub class_name: String,
    pub window_title: String,
    pub is_self: bool,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum TargetCheck {
    Ready,
    NoTarget,
    SelfWindow,
    ShellWindow,
    WindowClosedOrHidden,
    FocusChanged,
}

#[derive(Default)]
pub struct TextInsertionState {
    inner: Mutex<InsertionInner>,
}

#[derive(Default)]
struct InsertionInner {
    captured_target: Option<FocusTarget>,
    inserted_sessions: HashSet<String>,
}

impl TextInsertionState {
    pub fn new() -> Self {
        Self::default()
    }

    pub fn capture_foreground_target(&self) -> Option<FocusTarget> {
        let target = platform::capture_foreground_target();
        if let Ok(mut guard) = self.inner.lock() {
            guard.captured_target = target.clone();
        }
        target
    }

    pub fn clear_captured_target(&self) {
        if let Ok(mut guard) = self.inner.lock() {
            guard.captured_target = None;
        }
    }

    #[cfg(test)]
    fn set_captured_target_for_test(&self, target: Option<FocusTarget>) {
        if let Ok(mut guard) = self.inner.lock() {
            guard.captured_target = target;
        }
    }

    pub fn insert_text(
        &self,
        text: &str,
        session_key: Option<&str>,
        auto_insert: bool,
        clipboard_fallback: bool,
    ) -> InsertionOutcome {
        insert_with_backend(
            self,
            text,
            session_key,
            auto_insert,
            clipboard_fallback,
            &PlatformBackend,
        )
    }
}

pub trait InsertionBackend {
    fn current_foreground_hwnd(&self) -> Option<isize>;
    fn is_window_usable(&self, hwnd: isize) -> bool;
    fn read_clipboard_text(&self) -> Result<Option<String>, String>;
    fn write_clipboard_text(&self, text: &str) -> Result<(), String>;
    fn send_ctrl_v(&self) -> Result<(), String>;
    fn wait_after_paste(&self);
}

struct PlatformBackend;

impl InsertionBackend for PlatformBackend {
    fn current_foreground_hwnd(&self) -> Option<isize> {
        platform::current_foreground_hwnd()
    }

    fn is_window_usable(&self, hwnd: isize) -> bool {
        platform::is_window_usable(hwnd)
    }

    fn read_clipboard_text(&self) -> Result<Option<String>, String> {
        platform::read_clipboard_text()
    }

    fn write_clipboard_text(&self, text: &str) -> Result<(), String> {
        platform::write_clipboard_text(text)
    }

    fn send_ctrl_v(&self) -> Result<(), String> {
        platform::send_ctrl_v()
    }

    fn wait_after_paste(&self) {
        std::thread::sleep(Duration::from_millis(150));
    }
}

pub fn normalize_windows_newlines(text: &str) -> String {
    let mut out = String::with_capacity(text.len());
    let mut chars = text.chars().peekable();
    while let Some(ch) = chars.next() {
        if ch == '\r' {
            out.push('\r');
            if chars.peek() == Some(&'\n') {
                out.push('\n');
                chars.next();
            } else {
                out.push('\n');
            }
        } else if ch == '\n' {
            out.push_str("\r\n");
        } else {
            out.push(ch);
        }
    }
    out
}

pub fn evaluate_target(
    captured: Option<&FocusTarget>,
    current_fg_hwnd: Option<isize>,
    is_usable: impl FnOnce(isize) -> bool,
) -> TargetCheck {
    let Some(target) = captured else {
        return TargetCheck::NoTarget;
    };
    if target.is_self {
        return TargetCheck::SelfWindow;
    }
    if matches!(
        target.class_name.as_str(),
        "Progman" | "WorkerW" | "Shell_TrayWnd" | "Shell_SecondaryTrayWnd"
    ) {
        return TargetCheck::ShellWindow;
    }
    if !is_usable(target.hwnd) {
        return TargetCheck::WindowClosedOrHidden;
    }
    if current_fg_hwnd != Some(target.hwnd) {
        return TargetCheck::FocusChanged;
    }
    TargetCheck::Ready
}

fn insert_with_backend(
    state: &TextInsertionState,
    text: &str,
    session_key: Option<&str>,
    auto_insert: bool,
    clipboard_fallback: bool,
    backend: &dyn InsertionBackend,
) -> InsertionOutcome {
    if text.trim().is_empty() {
        return InsertionOutcome {
            status: InsertionStatus::Skipped,
            inserted: false,
            clipboard_copied: false,
            clipboard_restored: false,
            target_app: None,
            reason: Some("Empty transcript; nothing to insert.".to_string()),
        };
    }

    let normalized_key = session_key.map(str::trim).filter(|s| !s.is_empty());

    let captured = {
        let guard = match state.inner.lock() {
            Ok(g) => g,
            Err(_) => {
                return InsertionOutcome {
                    status: InsertionStatus::Failed,
                    inserted: false,
                    clipboard_copied: false,
                    clipboard_restored: false,
                    target_app: None,
                    reason: Some("Insertion state lock poisoned.".to_string()),
                };
            }
        };
        if let Some(key) = normalized_key {
            if guard.inserted_sessions.contains(key) {
                return InsertionOutcome {
                    status: InsertionStatus::DuplicatePrevented,
                    inserted: false,
                    clipboard_copied: false,
                    clipboard_restored: false,
                    target_app: guard
                        .captured_target
                        .as_ref()
                        .map(|t| t.window_title.clone()),
                    reason: Some("Duplicate insertion prevented for this recording.".to_string()),
                };
            }
        }
        guard.captured_target.clone()
    };

    let target_label = captured
        .as_ref()
        .map(|t| t.window_title.clone())
        .filter(|s| !s.is_empty());

    if !auto_insert {
        let copied = if clipboard_fallback {
            backend.write_clipboard_text(&normalize_windows_newlines(text)).is_ok()
        } else {
            false
        };
        return InsertionOutcome {
            status: if copied {
                InsertionStatus::ClipboardFallback
            } else {
                InsertionStatus::Skipped
            },
            inserted: false,
            clipboard_copied: copied,
            clipboard_restored: false,
            target_app: target_label,
            reason: Some(if copied {
                "Auto-insert is off; transcript copied to clipboard.".to_string()
            } else {
                "Auto-insert is off; use Copy Text to copy the transcript.".to_string()
            }),
        };
    }

    let check = evaluate_target(
        captured.as_ref(),
        backend.current_foreground_hwnd(),
        |hwnd| backend.is_window_usable(hwnd),
    );

    if check != TargetCheck::Ready {
        let fallback_reason = match check {
            TargetCheck::NoTarget => "No external target window was captured before recording.",
            TargetCheck::SelfWindow => "Dwani window was focused when recording started; keeping transcript in Dwani.",
            TargetCheck::ShellWindow => "Windows desktop/taskbar is not an editable text target.",
            TargetCheck::WindowClosedOrHidden => "Target window was closed or minimized before transcription finished.",
            TargetCheck::FocusChanged => "Active window changed during recording; skipped pasting into unintended app.",
            TargetCheck::Ready => unreachable!(),
        };

        let copied = if clipboard_fallback && check != TargetCheck::SelfWindow {
            backend.write_clipboard_text(&normalize_windows_newlines(text)).is_ok()
        } else {
            false
        };

        return InsertionOutcome {
            status: if check == TargetCheck::FocusChanged {
                InsertionStatus::FocusChanged
            } else if copied {
                InsertionStatus::ClipboardFallback
            } else {
                InsertionStatus::Skipped
            },
            inserted: false,
            clipboard_copied: copied,
            clipboard_restored: false,
            target_app: target_label,
            reason: Some(if copied {
                format!("{fallback_reason} Transcript copied to clipboard.")
            } else {
                fallback_reason.to_string()
            }),
        };
    }

    let previous_clipboard = backend.read_clipboard_text().ok().flatten();
    let windows_text = normalize_windows_newlines(text);

    if let Err(err) = backend.write_clipboard_text(&windows_text) {
        return InsertionOutcome {
            status: InsertionStatus::Failed,
            inserted: false,
            clipboard_copied: false,
            clipboard_restored: false,
            target_app: target_label,
            reason: Some(format!("Clipboard write failed: {err}")),
        };
    }

    if let Err(err) = backend.send_ctrl_v() {
        return InsertionOutcome {
            status: if clipboard_fallback {
                InsertionStatus::ClipboardFallback
            } else {
                InsertionStatus::Failed
            },
            inserted: false,
            clipboard_copied: true,
            clipboard_restored: false,
            target_app: target_label,
            reason: Some(format!(
                "Paste simulation failed ({err}); transcript left on clipboard."
            )),
        };
    }

    if let Some(key) = normalized_key {
        if let Ok(mut guard) = state.inner.lock() {
            guard.inserted_sessions.insert(key.to_string());
        }
    }

    backend.wait_after_paste();

    let restored = match previous_clipboard {
        Some(prev) => backend.write_clipboard_text(&prev).is_ok(),
        None => false,
    };

    InsertionOutcome {
        status: InsertionStatus::Inserted,
        inserted: true,
        clipboard_copied: !restored,
        clipboard_restored: restored,
        target_app: target_label,
        reason: None,
    }
}

#[tauri::command]
pub fn capture_insertion_target(state: tauri::State<'_, TextInsertionState>) -> Option<String> {
    state
        .capture_foreground_target()
        .filter(|t| !t.is_self)
        .map(|t| t.window_title)
}

#[tauri::command]
pub fn insert_text_at_focus(
    state: tauri::State<'_, TextInsertionState>,
    text: String,
    session_key: Option<String>,
    auto_insert: Option<bool>,
    clipboard_fallback: Option<bool>,
) -> InsertionOutcome {
    state.insert_text(
        &text,
        session_key.as_deref(),
        auto_insert.unwrap_or(true),
        clipboard_fallback.unwrap_or(true),
    )
}

#[cfg(windows)]
mod platform {
    use super::FocusTarget;
    use std::ffi::c_void;
    use std::thread;
    use std::time::Duration;

    const CF_UNICODETEXT: u32 = 13;
    const GMEM_MOVEABLE: u32 = 0x0002;
    const INPUT_KEYBOARD: u32 = 1;
    const KEYEVENTF_KEYUP: u32 = 0x0002;
    const VK_CONTROL: u16 = 0x11;
    const VK_V: u16 = 0x56;

    #[repr(C)]
    #[derive(Copy, Clone)]
    struct KEYBDINPUT {
        w_vk: u16,
        w_scan: u16,
        dw_flags: u32,
        time: u32,
        dw_extra_info: usize,
    }

    #[repr(C)]
    #[derive(Copy, Clone)]
    struct MOUSEINPUT {
        dx: i32,
        dy: i32,
        mouse_data: u32,
        dw_flags: u32,
        time: u32,
        dw_extra_info: usize,
    }

    #[repr(C)]
    #[derive(Copy, Clone)]
    union InputUnion {
        mi: MOUSEINPUT,
        ki: KEYBDINPUT,
    }

    #[repr(C)]
    #[derive(Copy, Clone)]
    struct INPUT {
        r#type: u32,
        u: InputUnion,
    }

    const _: () = assert!(std::mem::size_of::<INPUT>() == 40);

    #[link(name = "user32")]
    unsafe extern "system" {
        fn GetForegroundWindow() -> isize;
        fn GetWindowThreadProcessId(hwnd: isize, lpdw_process_id: *mut u32) -> u32;
        fn GetClassNameW(hwnd: isize, lp_class_name: *mut u16, n_max_count: i32) -> i32;
        fn GetWindowTextW(hwnd: isize, lp_string: *mut u16, n_max_count: i32) -> i32;
        fn IsWindow(hwnd: isize) -> i32;
        fn IsWindowVisible(hwnd: isize) -> i32;
        fn IsIconic(hwnd: isize) -> i32;
        fn OpenClipboard(hwnd_new_owner: isize) -> i32;
        fn CloseClipboard() -> i32;
        fn EmptyClipboard() -> i32;
        fn GetClipboardData(u_format: u32) -> *mut c_void;
        fn SetClipboardData(u_format: u32, h_mem: *mut c_void) -> *mut c_void;
        fn IsClipboardFormatAvailable(format: u32) -> i32;
        fn SendInput(c_inputs: u32, p_inputs: *const INPUT, cb_size: i32) -> u32;
    }

    #[link(name = "kernel32")]
    unsafe extern "system" {
        fn GlobalAlloc(u_flags: u32, dw_bytes: usize) -> *mut c_void;
        fn GlobalLock(h_mem: *mut c_void) -> *mut c_void;
        fn GlobalUnlock(h_mem: *mut c_void) -> i32;
        fn GlobalFree(h_mem: *mut c_void) -> *mut c_void;
        fn GetLastError() -> u32;
    }

    pub fn current_foreground_hwnd() -> Option<isize> {
        let hwnd = unsafe { GetForegroundWindow() };
        if hwnd == 0 { None } else { Some(hwnd) }
    }

    pub fn is_window_usable(hwnd: isize) -> bool {
        if hwnd == 0 {
            return false;
        }
        unsafe { IsWindow(hwnd) != 0 && IsWindowVisible(hwnd) != 0 && IsIconic(hwnd) == 0 }
    }

    pub fn capture_foreground_target() -> Option<FocusTarget> {
        let hwnd = current_foreground_hwnd()?;
        let mut pid: u32 = 0;
        unsafe {
            GetWindowThreadProcessId(hwnd, &mut pid);
        }
        let mut class_buf = [0u16; 256];
        let class_len = unsafe { GetClassNameW(hwnd, class_buf.as_mut_ptr(), 256) }.max(0) as usize;
        let class_name = String::from_utf16_lossy(&class_buf[..class_len]);

        let mut title_buf = [0u16; 512];
        let title_len = unsafe { GetWindowTextW(hwnd, title_buf.as_mut_ptr(), 512) }.max(0) as usize;
        let window_title = String::from_utf16_lossy(&title_buf[..title_len]);

        let is_self = pid == std::process::id();
        Some(FocusTarget {
            hwnd,
            pid,
            class_name,
            window_title,
            is_self,
        })
    }

    fn open_clipboard_with_retry() -> Result<(), String> {
        for attempt in 0..6 {
            if unsafe { OpenClipboard(0) } != 0 {
                return Ok(());
            }
            if attempt < 5 {
                thread::sleep(Duration::from_millis(10));
            }
        }
        let err = unsafe { GetLastError() };
        Err(format!("OpenClipboard failed (Win32 error {err})"))
    }

    pub fn read_clipboard_text() -> Result<Option<String>, String> {
        if unsafe { IsClipboardFormatAvailable(CF_UNICODETEXT) } == 0 {
            return Ok(None);
        }
        open_clipboard_with_retry()?;
        let result = unsafe {
            let handle = GetClipboardData(CF_UNICODETEXT);
            if handle.is_null() {
                Ok(None)
            } else {
                let ptr = GlobalLock(handle) as *const u16;
                if ptr.is_null() {
                    Ok(None)
                } else {
                    let mut len = 0usize;
                    while *ptr.add(len) != 0 {
                        len += 1;
                    }
                    let slice = std::slice::from_raw_parts(ptr, len);
                    let text = String::from_utf16_lossy(slice);
                    GlobalUnlock(handle);
                    Ok(Some(text))
                }
            }
        };
        unsafe {
            CloseClipboard();
        }
        result
    }

    pub fn write_clipboard_text(text: &str) -> Result<(), String> {
        let utf16: Vec<u16> = text.encode_utf16().chain(std::iter::once(0)).collect();
        let bytes = utf16.len() * std::mem::size_of::<u16>();

        open_clipboard_with_retry()?;
        unsafe {
            if EmptyClipboard() == 0 {
                let err = GetLastError();
                CloseClipboard();
                return Err(format!("EmptyClipboard failed (Win32 error {err})"));
            }

            let hmem = GlobalAlloc(GMEM_MOVEABLE, bytes);
            if hmem.is_null() {
                let err = GetLastError();
                CloseClipboard();
                return Err(format!("GlobalAlloc failed (Win32 error {err})"));
            }

            let ptr = GlobalLock(hmem) as *mut u16;
            if ptr.is_null() {
                let err = GetLastError();
                GlobalFree(hmem);
                CloseClipboard();
                return Err(format!("GlobalLock failed (Win32 error {err})"));
            }

            std::ptr::copy_nonoverlapping(utf16.as_ptr(), ptr, utf16.len());
            GlobalUnlock(hmem);

            if SetClipboardData(CF_UNICODETEXT, hmem).is_null() {
                let err = GetLastError();
                GlobalFree(hmem);
                CloseClipboard();
                return Err(format!("SetClipboardData failed (Win32 error {err})"));
            }
            CloseClipboard();
        }
        Ok(())
    }

    fn key_input(vk: u16, flags: u32) -> INPUT {
        INPUT {
            r#type: INPUT_KEYBOARD,
            u: InputUnion {
                ki: KEYBDINPUT {
                    w_vk: vk,
                    w_scan: 0,
                    dw_flags: flags,
                    time: 0,
                    dw_extra_info: 0,
                },
            },
        }
    }

    pub fn send_ctrl_v() -> Result<(), String> {
        let inputs = [
            key_input(VK_CONTROL, 0),
            key_input(VK_V, 0),
            key_input(VK_V, KEYEVENTF_KEYUP),
            key_input(VK_CONTROL, KEYEVENTF_KEYUP),
        ];
        let sent = unsafe {
            SendInput(
                inputs.len() as u32,
                inputs.as_ptr(),
                std::mem::size_of::<INPUT>() as i32,
            )
        };
        if sent != inputs.len() as u32 {
            let err = unsafe { GetLastError() };
            return Err(format!(
                "SendInput sent {sent}/{} events (Win32 error {err})",
                inputs.len()
            ));
        }
        Ok(())
    }
}

#[cfg(not(windows))]
mod platform {
    use super::FocusTarget;
    pub fn current_foreground_hwnd() -> Option<isize> { None }
    pub fn is_window_usable(_hwnd: isize) -> bool { false }
    pub fn capture_foreground_target() -> Option<FocusTarget> { None }
    pub fn read_clipboard_text() -> Result<Option<String>, String> { Err("Unsupported OS".into()) }
    pub fn write_clipboard_text(_text: &str) -> Result<(), String> { Err("Unsupported OS".into()) }
    pub fn send_ctrl_v() -> Result<(), String> { Err("Unsupported OS".into()) }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::cell::RefCell;

    struct MockBackend {
        fg_hwnd: Option<isize>,
        usable: bool,
        clipboard: RefCell<Option<String>>,
        pasted: RefCell<Vec<String>>,
        fail_send: bool,
    }

    impl MockBackend {
        fn new(fg_hwnd: Option<isize>, initial_clip: Option<&str>) -> Self {
            Self {
                fg_hwnd,
                usable: true,
                clipboard: RefCell::new(initial_clip.map(str::to_string)),
                pasted: RefCell::new(Vec::new()),
                fail_send: false,
            }
        }
    }

    impl InsertionBackend for MockBackend {
        fn current_foreground_hwnd(&self) -> Option<isize> {
            self.fg_hwnd
        }
        fn is_window_usable(&self, _hwnd: isize) -> bool {
            self.usable
        }
        fn read_clipboard_text(&self) -> Result<Option<String>, String> {
            Ok(self.clipboard.borrow().clone())
        }
        fn write_clipboard_text(&self, text: &str) -> Result<(), String> {
            *self.clipboard.borrow_mut() = Some(text.to_string());
            Ok(())
        }
        fn send_ctrl_v(&self) -> Result<(), String> {
            if self.fail_send {
                return Err("SendInput blocked".to_string());
            }
            if let Some(cur) = self.clipboard.borrow().clone() {
                self.pasted.borrow_mut().push(cur);
            }
            Ok(())
        }
        fn wait_after_paste(&self) {}
    }

    fn ext_target(hwnd: isize, title: &str) -> FocusTarget {
        FocusTarget {
            hwnd,
            pid: 9999,
            class_name: "Chrome_WidgetWin_1".to_string(),
            window_title: title.to_string(),
            is_self: false,
        }
    }

    #[test]
    fn inserts_unicode_telugu_hindi_english_multiline_and_restores_clipboard() {
        let state = TextInsertionState::new();
        state.set_captured_target_for_test(Some(ext_target(101, "ChatGPT - Google Chrome")));
        let backend = MockBackend::new(Some(101), Some("previous clip"));

        let text = "Hello team,\nనమస్కారం తెలుగు\nनमस्ते हिंदी";
        let out = insert_with_backend(&state, text, Some("rec-1.wav"), true, true, &backend);

        assert_eq!(out.status, InsertionStatus::Inserted);
        assert!(out.inserted);
        assert!(out.clipboard_restored);
        assert_eq!(out.target_app.as_deref(), Some("ChatGPT - Google Chrome"));
        assert_eq!(
            backend.pasted.borrow().as_slice(),
            &["Hello team,\r\nనమస్కారం తెలుగు\r\nनमस्ते हिंदी"]
        );
        assert_eq!(
            backend.clipboard.borrow().as_deref(),
            Some("previous clip")
        );
    }

    #[test]
    fn skips_empty_transcript_without_touching_clipboard() {
        let state = TextInsertionState::new();
        state.set_captured_target_for_test(Some(ext_target(101, "Notepad")));
        let backend = MockBackend::new(Some(101), Some("keep me"));

        let out = insert_with_backend(&state, "   \n ", Some("rec-2.wav"), true, true, &backend);
        assert_eq!(out.status, InsertionStatus::Skipped);
        assert!(!out.inserted);
        assert!(backend.pasted.borrow().is_empty());
        assert_eq!(backend.clipboard.borrow().as_deref(), Some("keep me"));
    }

    #[test]
    fn prevents_duplicate_insertion_for_same_session_key() {
        let state = TextInsertionState::new();
        state.set_captured_target_for_test(Some(ext_target(101, "Notepad")));
        let backend = MockBackend::new(Some(101), None);

        let first = insert_with_backend(&state, "First pass", Some("rec-dup.wav"), true, true, &backend);
        assert_eq!(first.status, InsertionStatus::Inserted);

        let second = insert_with_backend(&state, "First pass", Some("rec-dup.wav"), true, true, &backend);
        assert_eq!(second.status, InsertionStatus::DuplicatePrevented);
        assert!(!second.inserted);
        assert_eq!(backend.pasted.borrow().len(), 1);
    }

    #[test]
    fn does_not_paste_when_user_switches_focus_and_uses_clipboard_fallback() {
        let state = TextInsertionState::new();
        state.set_captured_target_for_test(Some(ext_target(101, "Chrome")));
        let backend = MockBackend::new(Some(202), Some("old"));

        let out = insert_with_backend(&state, "Important text", Some("rec-3.wav"), true, true, &backend);
        assert_eq!(out.status, InsertionStatus::FocusChanged);
        assert!(!out.inserted);
        assert!(out.clipboard_copied);
        assert!(backend.pasted.borrow().is_empty());
        assert_eq!(backend.clipboard.borrow().as_deref(), Some("Important text"));
    }

    #[test]
    fn respects_auto_insert_off_setting() {
        let state = TextInsertionState::new();
        state.set_captured_target_for_test(Some(ext_target(101, "VS Code")));
        let backend = MockBackend::new(Some(101), Some("old"));

        let out = insert_with_backend(&state, "Hello", Some("rec-4.wav"), false, false, &backend);
        assert_eq!(out.status, InsertionStatus::Skipped);
        assert!(!out.inserted);
        assert!(!out.clipboard_copied);
        assert!(backend.pasted.borrow().is_empty());
        assert_eq!(backend.clipboard.borrow().as_deref(), Some("old"));
    }

    #[test]
    fn falls_back_to_clipboard_when_send_input_fails() {
        let state = TextInsertionState::new();
        state.set_captured_target_for_test(Some(ext_target(101, "Elevated App")));
        let mut backend = MockBackend::new(Some(101), Some("old"));
        backend.fail_send = true;

        let out = insert_with_backend(&state, "Fallback text", Some("rec-5.wav"), true, true, &backend);
        assert_eq!(out.status, InsertionStatus::ClipboardFallback);
        assert!(!out.inserted);
        assert!(out.clipboard_copied);
        assert_eq!(backend.clipboard.borrow().as_deref(), Some("Fallback text"));
    }
}
