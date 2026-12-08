use std::time::Instant;

use tauri::AppHandle;

use super::indic_conformer::IndicConformerProvider;
use super::provider::{
    AsrOutput, AsrProvider, AsrRequest, ProviderId, ProviderStatus, SttError, SttErrorCode,
};

pub use super::tenglish_vocab::{
    AppliedVocabMapping, ENGLISH_LOANWORDS, PHRASE_LOANWORDS, VocabRestorationResult,
    restore_english_vocabulary,
};

pub fn is_tenglish_indic_enabled() -> bool {
    std::env::var("DWANI_TENGLISH_INDIC_ENABLED").as_deref() == Ok("1")
}

const VIRAMA: char = '\u{0C4D}';
const ANUSVARA: char = '\u{0C02}';
const VISARGA: char = '\u{0C03}';

fn indep_vowel(ch: char) -> Option<&'static str> {
    match ch {
        '\u{0C05}' => Some("a"),
        '\u{0C06}' => Some("aa"),
        '\u{0C07}' => Some("i"),
        '\u{0C08}' => Some("ee"),
        '\u{0C09}' => Some("u"),
        '\u{0C0A}' => Some("oo"),
        '\u{0C0B}' => Some("ru"),
        '\u{0C0E}' => Some("e"),
        '\u{0C0F}' => Some("e"),
        '\u{0C10}' => Some("ai"),
        '\u{0C12}' => Some("o"),
        '\u{0C13}' => Some("o"),
        '\u{0C14}' => Some("au"),
        _ => None,
    }
}

fn consonant(ch: char) -> Option<&'static str> {
    match ch {
        '\u{0C15}' => Some("k"),
        '\u{0C16}' => Some("kh"),
        '\u{0C17}' => Some("g"),
        '\u{0C18}' => Some("gh"),
        '\u{0C19}' => Some("ng"),
        '\u{0C1A}' => Some("ch"),
        '\u{0C1B}' => Some("chh"),
        '\u{0C1C}' => Some("j"),
        '\u{0C1D}' => Some("jh"),
        '\u{0C1E}' => Some("ny"),
        '\u{0C1F}' => Some("t"),
        '\u{0C20}' => Some("th"),
        '\u{0C21}' => Some("d"),
        '\u{0C22}' => Some("dh"),
        '\u{0C23}' => Some("n"),
        '\u{0C24}' => Some("t"),
        '\u{0C25}' => Some("th"),
        '\u{0C26}' => Some("d"),
        '\u{0C27}' => Some("dh"),
        '\u{0C28}' => Some("n"),
        '\u{0C2A}' => Some("p"),
        '\u{0C2B}' => Some("ph"),
        '\u{0C2C}' => Some("b"),
        '\u{0C2D}' => Some("bh"),
        '\u{0C2E}' => Some("m"),
        '\u{0C2F}' => Some("y"),
        '\u{0C30}' | '\u{0C31}' => Some("r"),
        '\u{0C32}' | '\u{0C33}' => Some("l"),
        '\u{0C35}' => Some("v"),
        '\u{0C36}' | '\u{0C37}' => Some("sh"),
        '\u{0C38}' => Some("s"),
        '\u{0C39}' => Some("h"),
        _ => None,
    }
}

fn is_labial_consonant(ch: char) -> bool {
    matches!(
        ch,
        '\u{0C2A}' | '\u{0C2B}' | '\u{0C2C}' | '\u{0C2D}' | '\u{0C2E}'
    )
}

fn matra(ch: char) -> Option<&'static str> {
    match ch {
        '\u{0C3E}' => Some("aa"),
        '\u{0C3F}' => Some("i"),
        '\u{0C40}' => Some("ee"),
        '\u{0C41}' => Some("u"),
        '\u{0C42}' => Some("oo"),
        '\u{0C43}' => Some("ru"),
        '\u{0C46}' => Some("e"),
        '\u{0C47}' => Some("e"),
        '\u{0C48}' => Some("ai"),
        '\u{0C4A}' => Some("o"),
        '\u{0C4B}' => Some("o"),
        '\u{0C4C}' => Some("au"),
        _ => None,
    }
}

fn is_telugu_matra_or_virama(ch: char) -> bool {
    ch == VIRAMA || matra(ch).is_some()
}

/// Normalizes a copy of Telugu ASR text by collapsing consecutive identical
/// dependent vowel signs or viramas emitted by CTC (e.g. `కిి` -> `కి`),
/// without altering valid distinct sequences or modifying the original string.
pub fn sanitize_telugu_sequences(input: &str) -> String {
    let mut out = String::with_capacity(input.len());
    let mut prev: Option<char> = None;

    for ch in input.chars() {
        if is_telugu_matra_or_virama(ch) && prev == Some(ch) {
            continue;
        }
        out.push(ch);
        prev = Some(ch);
    }

    out.split_whitespace().collect::<Vec<_>>().join(" ")
}

/// Context-sensitive Telugu-to-Roman transliteration.
///
/// Convention:
/// - Long vowels: ఆ/ా -> `aa`, ఈ/ీ -> `ee`, ఊ/ూ -> `oo`.
/// - Short/mid vowels: అ -> `a`, ఇ/ి -> `i`, ఉ/ు -> `u`, ఎ/ఏ/ె/ే -> `e`, ఒ/ఓ/ొ/ో -> `o`.
/// - Diphthongs: ఐ/ై -> `ai`, ఔ/ౌ -> `au`.
/// - Consonants use inherent `a` unless followed by virama `్` or a vowel sign.
/// - Anusvara `ం`: `m` before labial consonants (ప, ఫ, బ, భ, మ) or at word end;
///   `n` before all other Telugu consonants (velar, palatal, retroflex, dental, etc.).
/// - Visarga `ః` -> `h`.
/// - Consecutive identical matras are deduplicated before transliteration.
pub fn transliterate_telugu_to_roman(input: &str) -> String {
    let sanitized = sanitize_telugu_sequences(input);
    let chars: Vec<char> = sanitized.chars().collect();
    let mut out = String::with_capacity(sanitized.len() * 2);
    let mut i = 0;

    while i < chars.len() {
        let ch = chars[i];
        if let Some(v) = indep_vowel(ch) {
            out.push_str(v);
            i += 1;
        } else if let Some(c) = consonant(ch) {
            out.push_str(c);
            if i + 1 < chars.len() {
                let next = chars[i + 1];
                if next == VIRAMA {
                    i += 2;
                    continue;
                }
                if let Some(m) = matra(next) {
                    out.push_str(m);
                    i += 2;
                    continue;
                }
            }
            out.push('a');
            i += 1;
        } else if ch == ANUSVARA {
            let next = chars.get(i + 1).copied();
            let nasal = match next {
                Some(n) if consonant(n).is_some() && !is_labial_consonant(n) => 'n',
                _ => 'm',
            };
            out.push(nasal);
            i += 1;
        } else if ch == VISARGA {
            out.push('h');
            i += 1;
        } else if is_telugu_matra_or_virama(ch) {
            i += 1;
        } else {
            out.push(ch);
            i += 1;
        }
    }

    out.split_whitespace().collect::<Vec<_>>().join(" ")
}

/// Phrase-level, suffix-aware, context-aware English vocabulary restoration.
pub fn normalize_english_loanwords(raw_telugu: &str) -> String {
    restore_english_vocabulary(raw_telugu).text
}

#[derive(Default)]
pub struct IndicConformerTenglishProvider;

impl AsrProvider for IndicConformerTenglishProvider {
    fn id(&self) -> ProviderId {
        ProviderId::IndicConformerTenglish
    }

    fn status(&self, app: &AppHandle) -> ProviderStatus {
        let mut base = IndicConformerProvider::default().status(app);
        base.provider = self.id().as_str();
        base.display_name = "IndicConformer Tenglish (sherpa-onnx)";
        base.supported_modes = vec!["tenglish"];
        base
    }

    fn transcribe(&self, app: &AppHandle, request: &AsrRequest<'_>) -> Result<AsrOutput, SttError> {
        if request.language.mode_code != "tenglish" {
            return Err(SttError::new(
                SttErrorCode::UnsupportedLanguage,
                format!(
                    "IndicConformerTenglishProvider only supports 'tenglish', not '{}'.",
                    request.language.selected_label
                ),
            ));
        }

        let engine_path = IndicConformerProvider::resolve_engine_path(app);
        let model_path = IndicConformerProvider::resolve_model_path(app);
        let tokens_path = IndicConformerProvider::resolve_tokens_path(app);
        let started = Instant::now();

        let raw_telugu = IndicConformerProvider::transcribe_with_fallback(
            &engine_path,
            &model_path,
            &tokens_path,
            request.wav_path,
        )?;
        let transliterated = transliterate_telugu_to_roman(&raw_telugu);
        let final_tenglish = normalize_english_loanwords(&raw_telugu);

        Ok(AsrOutput {
            text: final_tenglish,
            raw_asr_text: Some(raw_telugu),
            transliterated_text: Some(transliterated),
            detected_language: "te".to_string(),
            provider: ProviderId::IndicConformerTenglish,
            processing_ms: started.elapsed().as_millis() as u64,
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn transliterates_context_sensitive_anusvara_correctly() {
        assert_eq!(transliterate_telugu_to_roman("ఆండ్రాయిడ్"), "aandraayid");
        assert_eq!(transliterate_telugu_to_roman("విండోస్"), "vindos");
        assert_eq!(transliterate_telugu_to_roman("అండ్"), "and");
        assert_eq!(transliterate_telugu_to_roman("మార్నింగ్"), "maarning");
        assert_eq!(transliterate_telugu_to_roman("మీటింగ్"), "meeting");
        // Labial & word-final anusvara still map to `m`.
        assert_eq!(
            transliterate_telugu_to_roman("ప్రారంభిస్తాను"),
            "praarambhistaanu"
        );
        assert_eq!(transliterate_telugu_to_roman("నమస్కారం"), "namaskaaram");
        assert_eq!(transliterate_telugu_to_roman("చేద్దాం"), "cheddaam");
    }

    #[test]
    fn deduplicates_malformed_identical_matras_without_breaking_valid_sequences() {
        assert_eq!(sanitize_telugu_sequences("మీటింగ్కిి"), "మీటింగ్కి");
        assert_eq!(transliterate_telugu_to_roman("మీటింగ్కిి"), "meetingki");
        // Valid sequences remain unchanged.
        assert_eq!(
            sanitize_telugu_sequences("నేను ఈ రోజు వెళ్తాను"),
            "నేను ఈ రోజు వెళ్తాను"
        );
    }

    #[test]
    fn normalizes_phrases_suffixes_and_expanded_technical_vocabulary() {
        let raw_2 = "ఈ అప్లికేషన్ ఆండ్రాయిడ్ అండ్ విండోస్ లో వర్క్ అవ్వాలి";
        assert_eq!(
            normalize_english_loanwords(raw_2),
            "ee application Android and Windows lo work avvaali"
        );

        let raw_3 = "నేను డేటా బేస్ లో న్యూ రికార్డ్స్ ఇన్సర్ట్ చేశాను రేపు మార్నింగ్ మీటింగ్కిి ప్రిపేర్ అవ్వాలి";
        assert_eq!(
            normalize_english_loanwords(raw_3),
            "nenu database lo new records insert cheshaanu repu morning meeting ki prepare avvaali"
        );

        let raw_4 = "ప్రొఫెషనల్ ఈమెయిల్ ఏపీఐ ప్రాజెక్ట్లో";
        assert_eq!(
            normalize_english_loanwords(raw_4),
            "professional email API project lo"
        );
    }

    #[test]
    fn preserves_unknown_technical_terms_and_unrelated_telugu_words() {
        let raw = "మన కుబర్నెటిస్ సర్వీస్ పని చేస్తుంది";
        let out = normalize_english_loanwords(raw);
        assert_eq!(out, "mana kubarnetis sarvees pani chestundi");
    }

    #[test]
    fn preserves_raw_telugu_output_separately_from_transliterated_and_final() {
        let raw = "నేను ఆఫీస్ కి వెళ్తాను";
        let transliterated = transliterate_telugu_to_roman(raw);
        let final_text = normalize_english_loanwords(raw);
        assert_eq!(raw, "నేను ఆఫీస్ కి వెళ్తాను");
        assert_eq!(transliterated, "nenu aaphees ki veltaanu");
        assert_eq!(final_text, "nenu office ki veltaanu");
    }
}
