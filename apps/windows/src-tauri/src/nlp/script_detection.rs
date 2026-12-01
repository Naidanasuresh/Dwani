use serde::Serialize;

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum DetectedScript {
    Latin,
    Telugu,
    Devanagari,
    Tamil,
    Kannada,
    Malayalam,
    Bengali,
    Mixed,
    Unknown,
}

#[derive(Debug, Clone, PartialEq, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct ScriptAnalysis {
    pub primary_script: DetectedScript,
    pub confidence_ratio: f32,
    pub has_mixed_scripts: bool,
}

pub fn analyze_script(text: &str) -> ScriptAnalysis {
    let mut latin = 0usize;
    let mut telugu = 0usize;
    let mut devanagari = 0usize;
    let mut tamil = 0usize;
    let mut kannada = 0usize;
    let mut malayalam = 0usize;
    let mut bengali = 0usize;

    for ch in text.chars() {
        let cp = ch as u32;
        if ch.is_ascii_alphabetic() || (0x00C0..=0x024F).contains(&cp) {
            latin += 1;
        } else if (0x0C00..=0x0C7F).contains(&cp) {
            telugu += 1;
        } else if (0x0900..=0x097F).contains(&cp) {
            devanagari += 1;
        } else if (0x0B80..=0x0BFF).contains(&cp) {
            tamil += 1;
        } else if (0x0C80..=0x0CFF).contains(&cp) {
            kannada += 1;
        } else if (0x0D00..=0x0D7F).contains(&cp) {
            malayalam += 1;
        } else if (0x0980..=0x09FF).contains(&cp) {
            bengali += 1;
        }
    }

    let counts = [
        (DetectedScript::Latin, latin),
        (DetectedScript::Telugu, telugu),
        (DetectedScript::Devanagari, devanagari),
        (DetectedScript::Tamil, tamil),
        (DetectedScript::Kannada, kannada),
        (DetectedScript::Malayalam, malayalam),
        (DetectedScript::Bengali, bengali),
    ];

    let total: usize = counts.iter().map(|(_, c)| *c).sum();
    if total == 0 {
        return ScriptAnalysis {
            primary_script: DetectedScript::Unknown,
            confidence_ratio: 0.0,
            has_mixed_scripts: false,
        };
    }

    let non_zero_scripts = counts.iter().filter(|(_, c)| *c > 0).count();
    let (top_script, top_count) = counts
        .iter()
        .max_by_key(|(_, c)| *c)
        .copied()
        .unwrap_or((DetectedScript::Unknown, 0));

    let ratio = top_count as f32 / total as f32;
    let has_mixed_scripts = non_zero_scripts > 1 && ratio < 0.90;

    ScriptAnalysis {
        primary_script: if has_mixed_scripts {
            DetectedScript::Mixed
        } else {
            top_script
        },
        confidence_ratio: ratio,
        has_mixed_scripts,
    }
}
