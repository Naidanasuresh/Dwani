use std::borrow::Cow;

pub const DEFAULT_TARGET_PEAK_DBFS: f32 = -3.0;
pub const DEFAULT_MAX_GAIN_DB: f32 = 24.0;
pub const DEFAULT_SPEECH_RMS_ACTIVATE_DBFS: f32 = -45.0;
pub const DEFAULT_PEAK_ACTIVATE_DBFS: f32 = -15.0;
pub const DEFAULT_MIN_SNR_DB: f32 = 6.0;
pub const DEFAULT_MIN_SPEECH_PEAK_DBFS: f32 = -60.0;

pub fn is_audio_normalization_enabled() -> bool {
    std::env::var("DWANI_AUDIO_NORMALIZATION").as_deref() == Ok("1")
}

#[derive(Debug, Clone)]
pub struct NormalizationConfig {
    pub target_peak_dbfs: f32,
    pub max_gain_db: f32,
    pub speech_rms_activate_dbfs: f32,
    pub peak_activate_dbfs: f32,
    pub min_snr_db: f32,
    pub min_speech_peak_dbfs: f32,
}

impl Default for NormalizationConfig {
    fn default() -> Self {
        Self {
            target_peak_dbfs: DEFAULT_TARGET_PEAK_DBFS,
            max_gain_db: DEFAULT_MAX_GAIN_DB,
            speech_rms_activate_dbfs: DEFAULT_SPEECH_RMS_ACTIVATE_DBFS,
            peak_activate_dbfs: DEFAULT_PEAK_ACTIVATE_DBFS,
            min_snr_db: DEFAULT_MIN_SNR_DB,
            min_speech_peak_dbfs: DEFAULT_MIN_SPEECH_PEAK_DBFS,
        }
    }
}

#[derive(Debug, Clone)]
pub struct NormalizationStats {
    pub activated: bool,
    pub gain_db: f32,
    pub input_rms_db: f32,
    pub output_rms_db: f32,
    pub input_peak_db: f32,
    pub output_peak_db: f32,
    pub clipped_samples: usize,
    pub reason: String,
}

pub fn log_normalization_stats(segment_index: usize, stats: &NormalizationStats) {
    eprintln!(
        "[AUDIO-NORM] segment={} activated={} gain_db={:.2} input_rms={:.1} output_rms={:.1} input_peak={:.1} output_peak={:.1} reason={}",
        segment_index,
        stats.activated,
        stats.gain_db,
        stats.input_rms_db,
        stats.output_rms_db,
        stats.input_peak_db,
        stats.output_peak_db,
        stats.reason
    );
}

fn compute_rms_and_peak_db(samples: &[i16]) -> (f32, f32, u16) {
    if samples.is_empty() {
        return (-99.0, -99.0, 0);
    }
    let mut sq_sum = 0.0_f64;
    let mut max_abs = 0_u16;
    for &s in samples {
        let abs_s = s.unsigned_abs();
        if abs_s > max_abs {
            max_abs = abs_s;
        }
        let norm = (s as f64) / 32768.0;
        sq_sum += norm * norm;
    }
    let rms = (sq_sum / samples.len() as f64).sqrt().max(1e-9);
    let peak = (max_abs as f64 / 32768.0).max(1e-9);
    (
        (20.0 * rms.log10()) as f32,
        (20.0 * peak.log10()) as f32,
        max_abs,
    )
}

fn estimate_noise_floor_db(samples: &[i16], sample_rate: u32) -> f32 {
    let frame_len = ((sample_rate as usize) / 50).max(1); // 20 ms
    if samples.len() < frame_len {
        return compute_rms_and_peak_db(samples).0;
    }
    let mut frame_dbs: Vec<f32> = samples
        .chunks_exact(frame_len)
        .map(|chunk| compute_rms_and_peak_db(chunk).0)
        .collect();
    if frame_dbs.is_empty() {
        return -99.0;
    }
    frame_dbs.sort_by(|a, b| a.total_cmp(b));
    let p10_idx = (frame_dbs.len() / 10).min(frame_dbs.len() - 1);
    frame_dbs[p10_idx]
}

/// Applies bounded peak-targeted gain normalization to `samples` only when
/// speech RMS < -45 dBFS, peak < -15 dBFS, peak > -60 dBFS, and speech is
/// reliably above the estimated noise floor (SNR >= 6 dB).
pub fn normalize_segment_samples<'a>(
    samples: &'a [i16],
    sample_rate: u32,
    config: &NormalizationConfig,
) -> (Cow<'a, [i16]>, NormalizationStats) {
    let (input_rms_db, input_peak_db, max_abs) = compute_rms_and_peak_db(samples);

    if samples.is_empty() || input_peak_db <= config.min_speech_peak_dbfs || max_abs == 0 {
        return (
            Cow::Borrowed(samples),
            NormalizationStats {
                activated: false,
                gain_db: 0.0,
                input_rms_db,
                output_rms_db: input_rms_db,
                input_peak_db,
                output_peak_db: input_peak_db,
                clipped_samples: 0,
                reason: "skipped_pure_silence_or_ultra_low_peak".to_string(),
            },
        );
    }

    let noise_db = estimate_noise_floor_db(samples, sample_rate);
    let snr_db = input_rms_db - noise_db;
    if snr_db < config.min_snr_db {
        return (
            Cow::Borrowed(samples),
            NormalizationStats {
                activated: false,
                gain_db: 0.0,
                input_rms_db,
                output_rms_db: input_rms_db,
                input_peak_db,
                output_peak_db: input_peak_db,
                clipped_samples: 0,
                reason: format!("skipped_low_snr({snr_db:.1}dB)"),
            },
        );
    }

    if !(input_rms_db < config.speech_rms_activate_dbfs
        && input_peak_db < config.peak_activate_dbfs)
    {
        return (
            Cow::Borrowed(samples),
            NormalizationStats {
                activated: false,
                gain_db: 0.0,
                input_rms_db,
                output_rms_db: input_rms_db,
                input_peak_db,
                output_peak_db: input_peak_db,
                clipped_samples: 0,
                reason: "skipped_normal_volume".to_string(),
            },
        );
    }

    let target_amp = 32767.0_f64 * 10.0_f64.powf((config.target_peak_dbfs as f64) / 20.0);
    let required_gain_db = 20.0_f64 * (target_amp / (max_abs as f64)).log10();
    let applied_gain_db = required_gain_db.clamp(0.0, config.max_gain_db as f64);
    let gain_linear = 10.0_f64.powf(applied_gain_db / 20.0);

    let mut out = Vec::with_capacity(samples.len());
    let mut clipped_samples = 0_usize;
    for &s in samples {
        let scaled = (s as f64 * gain_linear).round();
        if scaled > 32767.0 || scaled < -32768.0 {
            clipped_samples += 1;
        }
        let clamped = scaled.clamp(-32768.0, 32767.0) as i16;
        out.push(clamped);
    }

    let (output_rms_db, output_peak_db, _) = compute_rms_and_peak_db(&out);
    (
        Cow::Owned(out),
        NormalizationStats {
            activated: true,
            gain_db: applied_gain_db as f32,
            input_rms_db,
            output_rms_db,
            input_peak_db,
            output_peak_db,
            clipped_samples,
            reason: "activated_quiet_speech".to_string(),
        },
    )
}

#[cfg(test)]
mod tests {
    use super::*;

    fn make_quiet_speech_with_silence(speech_amp: i16) -> Vec<i16> {
        let mut samples = vec![0_i16; 16_000]; // 1s silence for noise floor
        for i in 0..32_000 {
            // 2s tone burst simulating speech
            let val = if i % 40 < 20 { speech_amp } else { -speech_amp };
            samples.push(val);
        }
        samples
    }

    #[test]
    fn skips_pure_silence_without_amplification() {
        let silence = vec![0_i16; 16_000];
        let (out, stats) =
            normalize_segment_samples(&silence, 16_000, &NormalizationConfig::default());
        assert!(!stats.activated);
        assert_eq!(stats.gain_db, 0.0);
        assert_eq!(out.as_ref(), silence.as_slice());
    }

    #[test]
    fn skips_constant_low_level_background_noise_by_snr_gate() {
        // Uniform low-level noise (~ -52 dBFS) across all frames -> SNR ~ 0 dB
        let noise: Vec<i16> = (0..32_000)
            .map(|i| if i % 2 == 0 { 80 } else { -80 })
            .collect();
        let (out, stats) =
            normalize_segment_samples(&noise, 16_000, &NormalizationConfig::default());
        assert!(!stats.activated);
        assert!(stats.reason.starts_with("skipped_low_snr"));
        assert_eq!(out.as_ref(), noise.as_slice());
    }

    #[test]
    fn skips_normal_volume_speech() {
        // ~ -12 dBFS peak, ~ -14 dBFS RMS
        let normal = make_quiet_speech_with_silence(8_000);
        let (_, stats) =
            normalize_segment_samples(&normal, 16_000, &NormalizationConfig::default());
        assert!(!stats.activated);
        assert_eq!(stats.reason, "skipped_normal_volume");
        assert_eq!(stats.gain_db, 0.0);
    }

    #[test]
    fn activates_on_quiet_speech_and_caps_at_24_db_without_clipping() {
        // Very quiet speech (amp=120 -> ~ -48.7 dBFS peak, ~ -50 dBFS RMS)
        let quiet = make_quiet_speech_with_silence(120);
        let (out, stats) =
            normalize_segment_samples(&quiet, 16_000, &NormalizationConfig::default());
        assert!(stats.activated);
        assert!((stats.gain_db - 24.0).abs() < 0.05);
        assert_eq!(stats.clipped_samples, 0);
        assert!(stats.output_peak_db <= -2.9);
        assert_eq!(out.len(), quiet.len());
    }

    #[test]
    fn prevents_clipping_when_peak_targets_minus_3_dbfs() {
        // 4s silence + brief 1500-amp burst (~ -26.8 dBFS peak, ~ -50.1 dBFS RMS -> ~23.8 dB gain < 24 dB)
        let mut samples = vec![0_i16; 64_000];
        for i in 0..300 {
            samples.push(if i % 20 < 10 { 1500 } else { -1500 });
        }
        let (_, stats) =
            normalize_segment_samples(&samples, 16_000, &NormalizationConfig::default());
        assert!(
            stats.activated,
            "expected activation, got: {}",
            stats.reason
        );
        assert!(stats.gain_db < 24.0);
        assert_eq!(stats.clipped_samples, 0);
        assert!((stats.output_peak_db - (-3.0)).abs() < 0.2);
    }
}
