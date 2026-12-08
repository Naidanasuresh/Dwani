#[path = "tenglish_vocab_candidate.rs"]
pub mod tenglish_vocab;

pub mod tenglish {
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
}
