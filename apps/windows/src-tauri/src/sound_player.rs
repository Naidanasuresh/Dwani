use serde::{Deserialize, Serialize};
use std::sync::Mutex;

const START_WAV: &[u8] = include_bytes!("../resources/sounds/start.wav");
const STOP_WAV: &[u8] = include_bytes!("../resources/sounds/stop.wav");
const CANCEL_WAV: &[u8] = include_bytes!("../resources/sounds/cancel.wav");
const COMPLETE_WAV: &[u8] = include_bytes!("../resources/sounds/complete.wav");
const ERROR_WAV: &[u8] = include_bytes!("../resources/sounds/error.wav");

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum SoundEffect {
    Start,
    Stop,
    Cancel,
    Complete,
    Error,
}

impl SoundEffect {
    fn raw_wav(self) -> &'static [u8] {
        match self {
            SoundEffect::Start => START_WAV,
            SoundEffect::Stop => STOP_WAV,
            SoundEffect::Cancel => CANCEL_WAV,
            SoundEffect::Complete => COMPLETE_WAV,
            SoundEffect::Error => ERROR_WAV,
        }
    }
}

/// Scales a canonical 44-byte-header 16-bit PCM WAV buffer by `volume` in `[0.0, 1.0]`.
pub fn scale_pcm16_wav(raw: &[u8], volume: f32) -> Vec<u8> {
    let clamped = volume.clamp(0.0, 1.0);
    let mut out = raw.to_vec();
    if out.len() <= 44 || (clamped - 1.0).abs() < f32::EPSILON {
        return out;
    }
    for chunk in out[44..].chunks_exact_mut(2) {
        let sample = i16::from_le_bytes([chunk[0], chunk[1]]);
        let scaled = ((sample as f32) * clamped).round().clamp(-32768.0, 32767.0) as i16;
        let bytes = scaled.to_le_bytes();
        chunk[0] = bytes[0];
        chunk[1] = bytes[1];
    }
    out
}

#[derive(Default)]
pub struct SoundPlayerState {
    active_buffer: Mutex<Option<Vec<u8>>>,
}

impl SoundPlayerState {
    pub fn new() -> Self {
        Self::default()
    }

    pub fn play(&self, effect: SoundEffect, enabled: bool, volume: f32) -> bool {
        if !enabled || volume <= 0.0 {
            return false;
        }
        let wav = scale_pcm16_wav(effect.raw_wav(), volume);
        let Ok(mut guard) = self.active_buffer.lock() else {
            return false;
        };
        platform::stop_sound();
        *guard = Some(wav);
        if let Some(buf) = guard.as_ref() {
            platform::play_memory_wav(buf)
        } else {
            false
        }
    }

    pub fn stop_all(&self) {
        platform::stop_sound();
        if let Ok(mut guard) = self.active_buffer.lock() {
            *guard = None;
        }
    }
}

#[tauri::command]
pub fn play_feedback_sound(
    state: tauri::State<'_, SoundPlayerState>,
    effect: SoundEffect,
    enabled: Option<bool>,
    volume: Option<f32>,
) -> bool {
    state.play(effect, enabled.unwrap_or(true), volume.unwrap_or(0.8))
}

#[cfg(windows)]
mod platform {
    const SND_ASYNC: u32 = 0x0001;
    const SND_NODEFAULT: u32 = 0x0002;
    const SND_MEMORY: u32 = 0x0004;

    #[link(name = "winmm")]
    unsafe extern "system" {
        fn PlaySoundW(psz_sound: *const u8, hmod: isize, fdw_sound: u32) -> i32;
    }

    pub fn play_memory_wav(wav_bytes: &[u8]) -> bool {
        unsafe {
            PlaySoundW(
                wav_bytes.as_ptr(),
                0,
                SND_MEMORY | SND_ASYNC | SND_NODEFAULT,
            ) != 0
        }
    }

    pub fn stop_sound() {
        unsafe {
            PlaySoundW(std::ptr::null(), 0, 0);
        }
    }
}

#[cfg(not(windows))]
mod platform {
    pub fn play_memory_wav(_wav_bytes: &[u8]) -> bool {
        false
    }
    pub fn stop_sound() {}
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn bundled_wav_assets_have_valid_riff_headers() {
        for eff in [
            SoundEffect::Start,
            SoundEffect::Stop,
            SoundEffect::Cancel,
            SoundEffect::Complete,
            SoundEffect::Error,
        ] {
            let wav = eff.raw_wav();
            assert!(wav.len() > 44);
            assert_eq!(&wav[0..4], b"RIFF");
            assert_eq!(&wav[8..12], b"WAVE");
        }
    }

    #[test]
    fn scale_pcm16_wav_scales_samples_and_handles_zero_volume() {
        let zero = scale_pcm16_wav(SoundEffect::Start.raw_wav(), 0.0);
        assert!(zero[44..].iter().all(|&b| b == 0));

        let half = scale_pcm16_wav(SoundEffect::Start.raw_wav(), 0.5);
        assert_eq!(half.len(), SoundEffect::Start.raw_wav().len());
        assert_eq!(&half[0..4], b"RIFF");
    }

    #[test]
    fn disabled_sound_player_is_noop() {
        let state = SoundPlayerState::new();
        assert!(!state.play(SoundEffect::Start, false, 0.8));
        assert!(!state.play(SoundEffect::Start, true, 0.0));
        state.stop_all();
    }
}
