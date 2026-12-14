"""Language-specific Romanized code-mixed normalization engines for Dwani.

Provides deterministic, pure-Python Roman-to-native-script normalization for:
- Hinglish (Romanized Hindi-English -> Devanagari)
- Tanglish / Tamlish (Romanized Tamil-English -> Tamil script)
- Kanglish (Romanized Kannada-English -> Kannada script)
- Malayamish / Manglish (Romanized Malayalam-English -> Malayalam script)

Preserves English words, technical terms, personal/company names, URLs, emails,
numbers, dates, acronyms, and custom dictionary terms. Never reuses Telugu
rules across non-Telugu languages.
"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass

from tenglish_engine import ENGLISH_PRESERVE_WORDS, _ENGLISH_SUFFIX_PATTERNS

_TOKEN_RE = re.compile(
    r"[^\s@]+@[^\s@]+\.[^\s@]+|https?://\S+|[\w'-]+|[^\w\s]+|\s+",
    re.UNICODE,
)

# ---------------------------------------------------------------------------
# Language-specific lexicons & attached suffixes
# ---------------------------------------------------------------------------

HINGLISH_LEXICON: dict[str, str] = {
    "main": "मैं", "hum": "हम", "tum": "तुम", "aap": "आप", "woh": "वह", "yeh": "यह",
    "mera": "मेरा", "meri": "मेरी", "mere": "मेरे", "tera": "तेरा", "hamara": "हमारा",
    "apna": "अपना", "apni": "अपनी", "apne": "अपने", "isko": "इसको", "iska": "इसका",
    "usko": "उसको", "uska": "उसका", "unke": "उनके", "kya": "क्या", "kyun": "क्यों",
    "kyunki": "क्योंकि", "kaise": "कैसे", "kab": "कब", "kahan": "कहाँ", "kaun": "कौन",
    "kal": "कल", "aaj": "आज", "abhi": "अभी", "yahan": "यहाँ", "wahan": "वहाँ",
    "phir": "फिर", "baad": "बाद", "pehle": "पहले", "saath": "साथ", "aur": "और",
    "bhi": "भी", "nahi": "नहीं", "nahin": "नहीं", "mat": "मत", "haan": "हाँ",
    "ji": "जी", "theek": "ठीक", "accha": "अच्छा", "bahut": "बहुत", "thoda": "थोड़ा",
    "sab": "सब", "kuch": "कुछ", "chalo": "चलो", "bolna": "बोलना", "bolo": "बोलो",
    "bhejo": "भेजो", "bhejna": "भेजना", "bheja": "भेजा",
    "bhejunga": "भेजूँगा", "bhejungi": "भेजूँगी", "bhejoonga": "भेजूँगा",
    "karo": "करो", "kiya": "किया",
    "karna": "करना", "karta": "करता", "karti": "करती", "karunga": "करूँगा",
    "karoonga": "करूँगा", "karungi": "करूँगी", "karenge": "करेंगे",
    "jaunga": "जाऊँगा", "jaoonga": "जाऊँगा", "jaungi": "जाऊँगी",
    "jayega": "जायेगा", "jaakar": "जाकर", "gaya": "गया", "gayi": "गयी",
    "aaya": "आया", "aayi": "आयी", "aaunga": "आऊँगा", "aaungi": "आऊँगी",
    "bolunga": "बोलूँगा", "dekhunga": "देखूँगा", "likhunga": "लिखूँगा",
    "padhunga": "पढ़ूँगा", "khaunga": "खाऊँगा", "sochunga": "सोचूँगा",
    "bataunga": "बताऊँगा", "puchunga": "पूछूँगा", "milunga": "मिलूँगा",
    "milna": "मिलना", "samajh": "समझ", "zaroor": "ज़रूर", "shayad": "शायद", "raha": "रहा", "rahi": "रही",
    "rahe": "रहे", "hai": "है", "hain": "हैं", "hoon": "हूँ", "ho": "हो",
    "tha": "था", "thi": "थी", "the": "थे", "hoga": "होगा", "hogi": "होगी",
    "mein": "में", "ko": "को", "ka": "का", "ki": "की", "ke": "के", "se": "से",
    "par": "पर", "tak": "तक", "liye": "लिए", "badal": "बदल", "kaam": "काम",
    "ghar": "घर", "paani": "पानी", "khana": "खाना", "samay": "समय", "baat": "बात",
    "din": "दिन", "raat": "रात", "subah": "सुबह", "shaam": "शाम",
}

HINGLISH_MARKERS: set[str] = {
    "mein", "hain", "hai", "hoon", "karo", "kiya", "karna", "jaakar", "bheja",
    "bhejo", "mera", "meri", "iska", "isko", "aap", "hum", "nahi", "nahin",
    "kyunki", "kya", "kyun", "kaise", "abhi", "phir", "bahut", "accha",
    "theek", "chalo", "jaunga", "jayega", "karunga", "raha", "rahi", "rahe",
    "gaya", "gayi", "kal", "aaj", "badal",
}

HINGLISH_SUFFIXES: dict[str, str] = {
    "mein": "में", "wale": "वाले", "wali": "वाली", "wala": "वाला",
    "tak": "तक", "par": "पर", "ko": "को", "ka": "का", "ki": "की",
    "ke": "के", "se": "से",
}

TANGLISH_LEXICON: dict[str, str] = {
    "naan": "நான்", "naanga": "நாங்கள்", "nee": "நீ", "neenga": "நீங்கள்",
    "avan": "அவன்", "aval": "அவள்", "avanga": "அவர்கள்", "idhu": "இது", "adhu": "அது",
    "enna": "என்ன", "eppo": "எப்போது", "enga": "எங்கே", "yen": "ஏன்", "eppadi": "எப்படி",
    "naalai": "நாளை", "innaiku": "இன்று", "netru": "நேற்று", "ippo": "இப்போது",
    "inga": "இங்கே", "anga": "அங்கே", "poren": "போகிறேன்", "poven": "போவேன்",
    "vandhen": "வந்தேன்", "varuven": "வருவேன்", "sollu": "சொல்லு", "sonnen": "சொன்னேன்",
    "anuppu": "அனுப்பு", "anuppinen": "அனுப்பினேன்", "mudichen": "முடித்தேன்",
    "mudikkanum": "முடிக்கணும்", "pannu": "பண்ணு", "pannen": "பண்ணினேன்",
    "pannanum": "பண்ணணும்", "venum": "வேண்டும்", "vendaam": "வேண்டாம்",
    "irukku": "இருக்கு", "irukken": "இருக்கிறேன்", "illa": "இல்லை", "illai": "இல்லை",
    "aama": "ஆமாம்", "sari": "சரி", "romba": "ரொம்ப", "konjam": "கொஞ்சம்",
    "ellaam": "எல்லாம்", "kooda": "கூட", "nalla": "நல்ல", "veedu": "வீடு",
    "velai": "வேலை", "neram": "நேரம்", "kaalai": "காலை", "maalai": "மாலை",
    "naal": "நாள்", "pathi": "பற்றி", "moolama": "மூலமாக",
}

TANGLISH_MARKERS: set[str] = {
    "naan", "naanga", "neenga", "enna", "eppo", "eppadi", "naalai", "innaiku",
    "poren", "poven", "vandhen", "varuven", "sollu", "sonnen", "mudichen",
    "pannu", "pannen", "pannanum", "venum", "vendaam", "irukku", "romba",
    "konjam", "ellaam", "sari", "aama",
}

TANGLISH_SUFFIXES: dict[str, str] = {
    "lerndhu": "லிருந்து", "kku": "க்கு", "oda": "ஓட", "ku": "கு", "la": "ல",
}

KANGLISH_LEXICON: dict[str, str] = {
    "naanu": "ನಾನು", "naavu": "ನಾವು", "neenu": "ನೀನು", "neevu": "ನೀವು",
    "avanu": "ಅವನು", "avalu": "ಅವಳು", "avaru": "ಅವರು", "idu": "ಇದು", "adu": "ಅದು",
    "yenu": "ಏನು", "yaavaga": "ಯಾವಾಗ", "elli": "ಎಲ್ಲಿ", "yaake": "ಯಾಕೆ", "hege": "ಹೇಗೆ",
    "naale": "ನಾಳೆ", "ivattu": "ಇವತ್ತು", "ninne": "ನಿನ್ನೆ", "eega": "ಈಗ",
    "illi": "ಇಲ್ಲಿ", "alli": "ಅಲ್ಲಿ", "hogthini": "ಹೋಗುತ್ತೇನೆ", "hoguttene": "ಹೋಗುತ್ತೇನೆ",
    "bande": "ಬಂದೆ", "bartini": "ಬರುತ್ತೇನೆ", "helu": "ಹೇಳು", "helide": "ಹೇಳಿದೆ",
    "kalisi": "ಕಳುಹಿಸಿ", "kalisu": "ಕಳುಹಿಸು", "mugiside": "ಮುಗಿಸಿದೆ",
    "maadu": "ಮಾಡು", "maadide": "ಮಾಡಿದೆ", "maadbeku": "ಮಾಡಬೇಕು",
    "beku": "ಬೇಕು", "beda": "ಬೇಡ", "ide": "ಇದೆ", "illa": "ಇಲ್ಲ",
    "houdu": "ಹೌದು", "sari": "ಸರಿ", "tumba": "ತುಂಬಾ", "swalpa": "ಸ್ವಲ್ಪ",
    "ella": "ಎಲ್ಲಾ", "jote": "ಜೊತೆ", "kelasa": "ಕೆಲಸ", "mane": "ಮನೆ",
    "samaya": "ಸಮಯ", "beligge": "ಬೆಳಿಗ್ಗೆ", "sanje": "ಸಂಜೆ", "bagge": "ಬಗ್ಗೆ",
}

KANGLISH_MARKERS: set[str] = {
    "naanu", "naavu", "neevu", "yenu", "yaavaga", "yaake", "hege", "ivattu",
    "hogthini", "hoguttene", "bartini", "helide", "mugiside", "maadu", "maadide",
    "maadbeku", "beku", "beda", "houdu", "tumba", "swalpa",
}

KANGLISH_SUFFIXES: dict[str, str] = {
    "alli": "ಅಲ್ಲಿ", "inda": "ಇಂದ", "ge": "ಗೆ", "ke": "ಕೆ",
}

MALAYAMISH_LEXICON: dict[str, str] = {
    "njaan": "ഞാൻ", "njan": "ഞാൻ", "njangal": "ഞങ്ങൾ", "nammal": "നമ്മൾ",
    "nee": "നീ", "ningal": "നിങ്ങൾ", "avan": "അവൻ", "aval": "അവൾ", "avar": "അവർ",
    "ithu": "ഇത്", "athu": "അത്", "enthu": "എന്ത്", "eppol": "എപ്പോൾ",
    "evide": "എവിടെ", "enthina": "എന്തിനാ", "engane": "എങ്ങനെ",
    "naale": "നാളെ", "innu": "ഇന്ന്", "innale": "ഇന്നലെ", "ippol": "ഇപ്പോൾ",
    "ivide": "ഇവിടെ", "avide": "അവിടെ", "pokum": "പോകും", "pokunnu": "പോകുന്നു",
    "vannu": "വന്നു", "varum": "വരും", "parayu": "പറയൂ", "paranju": "പറഞ്ഞു",
    "ayachu": "അയച്ചു", "ayakkam": "അയക്കാം", "theerthu": "തീർത്തു",
    "cheyyu": "ചെയ്യൂ", "cheythu": "ചെയ്തു", "cheyyanam": "ചെയ്യണം",
    "venam": "വേണം", "venda": "വേണ്ട", "undu": "ഉണ്ട്", "illa": "ഇല്ല",
    "athe": "അതെ", "sheri": "ശരി", "valare": "വളരെ", "kurachu": "കുറച്ച്",
    "ellaam": "എല്ലാം", "koode": "കൂടെ", "joli": "ജോലി", "veedu": "വീട്",
    "samayam": "സമയം", "ravile": "രാവിലെ", "kurichu": "കുറിച്ച്",
}

MALAYAMISH_MARKERS: set[str] = {
    "njaan", "njan", "njangal", "ningal", "enthu", "eppol", "evide", "engane",
    "innale", "ippol", "pokum", "pokunnu", "parayu", "paranju", "ayachu",
    "theerthu", "cheythu", "cheyyanam", "venam", "venda", "undu", "sheri",
    "valare", "kurachu",
}

MALAYAMISH_SUFFIXES: dict[str, str] = {
    "ninnu": "നിന്ന്", "kku": "ക്കു", "ude": "ഉടെ", "kk": "ക്ക്", "il": "ഇൽ",
}

# ---------------------------------------------------------------------------
# Language-specific phonetic Roman -> native script fallback tables
# ---------------------------------------------------------------------------

_SCRIPT_PHONETICS: dict[str, dict[str, object]] = {
    "Hindi": {
        "indep": [
            ("aa", "आ"), ("ee", "ई"), ("ii", "ई"), ("oo", "ऊ"), ("uu", "ऊ"),
            ("ai", "ऐ"), ("au", "औ"), ("ou", "औ"),
            ("a", "अ"), ("i", "इ"), ("u", "उ"), ("e", "ए"), ("o", "ओ"),
        ],
        "matras": [
            ("aa", "ा"), ("ee", "ी"), ("ii", "ी"), ("oo", "ू"), ("uu", "ू"),
            ("ai", "ै"), ("au", "ौ"), ("ou", "ौ"),
            ("a", ""), ("i", "ि"), ("u", "ु"), ("e", "े"), ("o", "ो"),
        ],
        "cons": [
            ("ksh", "क्ष"), ("kh", "ख"), ("gh", "घ"), ("chh", "छ"), ("ch", "च"),
            ("jh", "झ"), ("th", "थ"), ("dh", "ध"), ("ph", "फ"), ("bh", "भ"), ("sh", "श"),
            ("k", "क"), ("g", "ग"), ("c", "च"), ("j", "ज"), ("t", "त"), ("d", "द"),
            ("n", "न"), ("p", "प"), ("f", "फ"), ("b", "ब"), ("m", "म"), ("y", "य"),
            ("r", "र"), ("l", "ल"), ("v", "व"), ("w", "व"), ("s", "स"), ("h", "ह"),
            ("z", "ज़"),
        ],
        "virama": "्",
    },
    "Tamil": {
        "indep": [
            ("aa", "ஆ"), ("ee", "ஈ"), ("ii", "ஈ"), ("oo", "ஊ"), ("uu", "ஊ"),
            ("ai", "ஐ"), ("au", "ஔ"), ("ou", "ஔ"),
            ("a", "அ"), ("i", "இ"), ("u", "உ"), ("e", "எ"), ("o", "ஒ"),
        ],
        "matras": [
            ("aa", "ா"), ("ee", "ீ"), ("ii", "ீ"), ("oo", "ூ"), ("uu", "ூ"),
            ("ai", "ை"), ("au", "ௌ"), ("ou", "ௌ"),
            ("a", ""), ("i", "ி"), ("u", "ு"), ("e", "ெ"), ("o", "ொ"),
        ],
        "cons": [
            ("ng", "ங"), ("ny", "ஞ"), ("ch", "ச"), ("sh", "ஷ"), ("zh", "ழ"),
            ("th", "த"), ("dh", "த"), ("kh", "க"), ("gh", "க"), ("ph", "ப"), ("bh", "ப"),
            ("k", "க"), ("g", "க"), ("c", "ச"), ("j", "ஜ"), ("t", "ட"), ("d", "ட"),
            ("n", "ந"), ("p", "ப"), ("b", "ப"), ("m", "ம"), ("y", "ய"), ("r", "ர"),
            ("l", "ல"), ("v", "வ"), ("w", "வ"), ("s", "ச"), ("h", "ஹ"),
        ],
        "virama": "்",
    },
    "Kannada": {
        "indep": [
            ("aa", "ಆ"), ("ee", "ಈ"), ("ii", "ಈ"), ("oo", "ಊ"), ("uu", "ಊ"),
            ("ai", "ಐ"), ("au", "ಔ"), ("ou", "ಔ"),
            ("a", "ಅ"), ("i", "ಇ"), ("u", "ಉ"), ("e", "ಎ"), ("o", "ಒ"),
        ],
        "matras": [
            ("aa", "ಾ"), ("ee", "ೀ"), ("ii", "ೀ"), ("oo", "ೂ"), ("uu", "ೂ"),
            ("ai", "ೈ"), ("au", "ೌ"), ("ou", "ೌ"),
            ("a", ""), ("i", "ಿ"), ("u", "ು"), ("e", "ೆ"), ("o", "ೊ"),
        ],
        "cons": [
            ("ksh", "ಕ್ಷ"), ("kh", "ಖ"), ("gh", "ಘ"), ("chh", "ಛ"), ("ch", "ಚ"),
            ("jh", "ಝ"), ("th", "ಥ"), ("dh", "ಧ"), ("ph", "ಫ"), ("bh", "ಭ"), ("sh", "ಶ"),
            ("k", "ಕ"), ("g", "ಗ"), ("c", "ಚ"), ("j", "ಜ"), ("t", "ತ"), ("d", "ದ"),
            ("n", "ನ"), ("p", "ಪ"), ("f", "ಫ"), ("b", "ಬ"), ("m", "ಮ"), ("y", "ಯ"),
            ("r", "ರ"), ("l", "ಲ"), ("v", "ವ"), ("w", "ವ"), ("s", "ಸ"), ("h", "ಹ"),
        ],
        "virama": "್",
    },
    "Malayalam": {
        "indep": [
            ("aa", "ആ"), ("ee", "ഈ"), ("ii", "ഈ"), ("oo", "ഊ"), ("uu", "ഊ"),
            ("ai", "ഐ"), ("au", "ഔ"), ("ou", "ഔ"),
            ("a", "അ"), ("i", "ഇ"), ("u", "ഉ"), ("e", "എ"), ("o", "ഒ"),
        ],
        "matras": [
            ("aa", "ാ"), ("ee", "ീ"), ("ii", "ീ"), ("oo", "ൂ"), ("uu", "ൂ"),
            ("ai", "ൈ"), ("au", "ൗ"), ("ou", "ൗ"),
            ("a", ""), ("i", "ി"), ("u", "ു"), ("e", "െ"), ("o", "ൊ"),
        ],
        "cons": [
            ("ksh", "ക്ഷ"), ("kh", "ഖ"), ("gh", "ഘ"), ("chh", "ഛ"), ("ch", "ച"),
            ("jh", "ഝ"), ("th", "ത"), ("dh", "ധ"), ("ph", "ഫ"), ("bh", "ഭ"),
            ("sh", "ശ"), ("zh", "ഴ"), ("ny", "ഞ"), ("ng", "ങ"),
            ("k", "ക"), ("g", "ഗ"), ("c", "ച"), ("j", "ജ"), ("t", "ട"), ("d", "ഡ"),
            ("n", "ന"), ("p", "പ"), ("f", "ഫ"), ("b", "ബ"), ("m", "മ"), ("y", "യ"),
            ("r", "ര"), ("l", "ല"), ("v", "വ"), ("w", "വ"), ("s", "സ"), ("h", "ഹ"),
        ],
        "virama": "്",
    },
}

_VARIANT_SPECS: dict[str, dict[str, object]] = {
    "hinglish": {
        "base": "Hindi",
        "lexicon": HINGLISH_LEXICON,
        "markers": HINGLISH_MARKERS,
        "suffixes": HINGLISH_SUFFIXES,
    },
    "tanglish": {
        "base": "Tamil",
        "lexicon": TANGLISH_LEXICON,
        "markers": TANGLISH_MARKERS,
        "suffixes": TANGLISH_SUFFIXES,
    },
    "tamlish": {
        "base": "Tamil",
        "lexicon": TANGLISH_LEXICON,
        "markers": TANGLISH_MARKERS,
        "suffixes": TANGLISH_SUFFIXES,
    },
    "kanglish": {
        "base": "Kannada",
        "lexicon": KANGLISH_LEXICON,
        "markers": KANGLISH_MARKERS,
        "suffixes": KANGLISH_SUFFIXES,
    },
    "malayamish": {
        "base": "Malayalam",
        "lexicon": MALAYAMISH_LEXICON,
        "markers": MALAYAMISH_MARKERS,
        "suffixes": MALAYAMISH_SUFFIXES,
    },
    "manglish": {
        "base": "Malayalam",
        "lexicon": MALAYAMISH_LEXICON,
        "markers": MALAYAMISH_MARKERS,
        "suffixes": MALAYAMISH_SUFFIXES,
    },
}


def _transliterate_phonetic(word: str, base_language: str) -> str:
    spec = _SCRIPT_PHONETICS[base_language]
    cons: list[tuple[str, str]] = spec["cons"]  # type: ignore[assignment]
    matras: list[tuple[str, str]] = spec["matras"]  # type: ignore[assignment]
    indep: list[tuple[str, str]] = spec["indep"]  # type: ignore[assignment]
    virama: str = spec["virama"]  # type: ignore[assignment]

    w = word.lower()
    out: list[str] = []
    i = 0
    n = len(w)
    while i < n:
        matched_cons = None
        for rom, nat in cons:
            if w.startswith(rom, i):
                matched_cons = (rom, nat)
                break
        if matched_cons is not None:
            rom_c, nat_c = matched_cons
            i += len(rom_c)
            matched_vow = None
            for rom_v, matra in matras:
                if w.startswith(rom_v, i):
                    matched_vow = (rom_v, matra)
                    break
            if matched_vow is not None:
                rom_v, matra = matched_vow
                out.append(nat_c + matra)
                i += len(rom_v)
            else:
                out.append(nat_c + virama)
            continue

        matched_ind = None
        for rom_v, nat_v in indep:
            if w.startswith(rom_v, i):
                matched_ind = (rom_v, nat_v)
                break
        if matched_ind is not None:
            rom_v, nat_v = matched_ind
            out.append(nat_v)
            i += len(rom_v)
            continue

        out.append(w[i])
        i += 1
    return "".join(out)


def _is_protected_token(token: str, lexicon: dict[str, str], allow_z: bool) -> bool:
    if not token or not any(c.isalpha() for c in token):
        return True
    if "@" in token or token.startswith(("http://", "https://")):
        return True
    if any(c.isdigit() for c in token):
        return True
    if len(token) >= 2 and token.isupper():
        return True
    if any(c.isupper() for c in token[1:]):
        return True
    lower = token.lower()
    if lower in lexicon:
        return False
    blocked_letters = ("q", "x") if allow_z else ("q", "x", "z")
    if any(ch in lower for ch in blocked_letters):
        return True
    if lower in ENGLISH_PRESERVE_WORDS:
        return True
    if _ENGLISH_SUFFIX_PATTERNS.match(lower):
        return True
    return False


def detect_romanized_variant(text: str) -> str | None:
    """Detect non-Telugu Romanized Indic variant when strong markers appear."""
    if not text or not text.strip():
        return None
    if any(0x0900 <= ord(c) <= 0x0D7F for c in text):
        return None
    words = [w.lower() for w in re.findall(r"[A-Za-z]+", text)]
    if not words:
        return None
    scores = {
        "hinglish": sum(1 for w in words if w in HINGLISH_MARKERS),
        "tanglish": sum(1 for w in words if w in TANGLISH_MARKERS),
        "kanglish": sum(1 for w in words if w in KANGLISH_MARKERS),
        "malayamish": sum(1 for w in words if w in MALAYAMISH_MARKERS),
    }
    best_variant, best_score = max(scores.items(), key=lambda item: item[1])
    if best_score >= 2:
        return best_variant
    return None


@dataclass(frozen=True)
class RomanizedNormalizationResult:
    variant: str
    base_language: str
    original_text: str
    native_script_text: str
    preserved_tokens: list[str]
    transliterated_count: int
    processing_ms: float


def normalize_romanized_to_native(
    text: str,
    variant: str,
    custom_terms: list[str] | tuple[str, ...] | None = None,
) -> RomanizedNormalizationResult:
    """Normalize Hinglish/Tanglish/Kanglish/Malayamish into its native Indic script."""
    key = variant.strip().lower()
    if key not in _VARIANT_SPECS:
        raise ValueError(f"Unsupported Romanized variant: {variant}")
    spec = _VARIANT_SPECS[key]
    base_language: str = spec["base"]  # type: ignore[assignment]
    lexicon: dict[str, str] = spec["lexicon"]  # type: ignore[assignment]
    suffixes: dict[str, str] = spec["suffixes"]  # type: ignore[assignment]
    allow_z = base_language in {"Hindi", "Tamil", "Malayalam"}

    started = time.perf_counter()
    custom_map: dict[str, str] = {}
    if custom_terms:
        for raw in custom_terms:
            cleaned = raw.strip()
            if cleaned:
                custom_map[cleaned.lower()] = cleaned

    parts = _TOKEN_RE.findall(text)
    out_parts = list(parts)
    preserved: list[str] = []
    transliterated_count = 0

    for idx, tok in enumerate(parts):
        if not re.fullmatch(r"[\w'-]+", tok) or not any(c.isalpha() for c in tok):
            if "@" in tok or tok.startswith(("http://", "https://")):
                preserved.append(tok)
            continue

        low = tok.lower()
        if low in custom_map:
            canonical = custom_map[low]
            out_parts[idx] = canonical
            preserved.append(canonical)
            continue

        custom_suf_done = False
        for suf, nat_suf in suffixes.items():
            if len(low) > len(suf) + 2 and low.endswith(suf):
                stem_low = low[: len(low) - len(suf)]
                if stem_low in custom_map:
                    canonical = custom_map[stem_low]
                    out_parts[idx] = f"{canonical} {nat_suf}"
                    preserved.append(canonical)
                    transliterated_count += 1
                    custom_suf_done = True
                    break
        if custom_suf_done:
            continue

        if low in lexicon:
            out_parts[idx] = lexicon[low]
            transliterated_count += 1
            continue

        split_done = False
        if low not in ENGLISH_PRESERVE_WORDS:
            for suf, nat_suf in suffixes.items():
                if len(low) > len(suf) + 2 and low.endswith(suf):
                    stem_raw = tok[: len(tok) - len(suf)]
                    stem_low = stem_raw.lower()
                    if stem_low in lexicon:
                        out_parts[idx] = f"{lexicon[stem_low]} {nat_suf}"
                        transliterated_count += 1
                        split_done = True
                        break
                    if stem_low in ENGLISH_PRESERVE_WORDS or _is_protected_token(
                        stem_raw, lexicon, allow_z
                    ):
                        preserved.append(stem_raw)
                        out_parts[idx] = f"{stem_raw} {nat_suf}"
                        transliterated_count += 1
                        split_done = True
                        break
        if split_done:
            continue

        if _is_protected_token(tok, lexicon, allow_z):
            preserved.append(tok)
            continue

        # Preserve sentence-internal capitalized proper nouns (personal/company names)
        if idx > 0 and tok[0].isupper() and tok[1:].islower():
            preserved.append(tok)
            continue

        out_parts[idx] = _transliterate_phonetic(tok, base_language)
        transliterated_count += 1

    reconstructed = re.sub(r" {2,}", " ", "".join(out_parts)).strip()
    return RomanizedNormalizationResult(
        variant=key,
        base_language=base_language,
        original_text=text,
        native_script_text=reconstructed,
        preserved_tokens=preserved,
        transliterated_count=transliterated_count,
        processing_ms=round((time.perf_counter() - started) * 1000, 3),
    )
