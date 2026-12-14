"""Modular Tenglish (Telugu-English code-mixed) Intelligence Engine.

Converts Romanized Telugu tokens into natural Telugu script while preserving
English words, technical terms, product names, numbers, URLs, and punctuation.
Pure-Python, zero paid API dependencies, <1 ms per sentence on CPU.
"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass

# High-frequency colloquial Tenglish -> Telugu script lexicon (lowercased keys).
TELUGU_LEXICON: dict[str, str] = {
    # Pronouns & demonstratives
    "ee": "ఈ",
    "oka": "ఒక",
    "ga": "గా",
    "gaa": "గా",
    "ani": "అని",
    "valla": "వల్ల",
    "madhyalo": "మధ్యలో",
    "bayataki": "బయటకి",
    "roju": "రోజు",
    "sare": "సరే",
    "nidra": "నిద్ర",
    "ekkuva": "ఎక్కువ",
    "thakkuva": "తక్కువ",
    "takkuva": "తక్కువ",
    "nachindi": "నచ్చింది",
    "levali": "లేవాలి",
    "kaluddam": "కలుద్దాం",
    "kalisi": "కలిసి",
    "andaram": "అందరం",
    "baagunnara": "బాగున్నారా",
    "bagunnara": "బాగున్నారా",
    "tinnava": "తిన్నావా",
    "tinnaava": "తిన్నావా",
    "telidu": "తెలీదు",
    "vishayam": "విషయం",
    "alochiddam": "ఆలోచిద్దాం",
    "pattindi": "పట్టింది",
    "raledu": "రాలేదు",
    "raaledu": "రాలేదు",
    "nanna": "నాన్న",
    "nenu": "నేను",
    "naa": "నా",
    "naaku": "నాకు",
    "naku": "నాకు",
    "nannu": "నన్ను",
    "naatho": "నాతో",
    "nuvvu": "నువ్వు",
    "nee": "నీ",
    "neeku": "నీకు",
    "neku": "నీకు",
    "ninnu": "నిన్ను",
    "neetho": "నీతో",
    "meeru": "మీరు",
    "mee": "మీ",
    "meeku": "మీకు",
    "meku": "మీకు",
    "mimmalni": "మిమ్మల్ని",
    "meetho": "మీతో",
    "memu": "మేము",
    "maa": "మా",
    "maaku": "మాకు",
    "manam": "మనం",
    "manaku": "మనకు",
    "vaadu": "వాడు",
    "vadu": "వాడు",
    "vaaru": "వారు",
    "vaallu": "వాళ్ళు",
    "vallu": "వాళ్ళు",
    "aame": "ఆమె",
    "atanu": "అతను",
    "adi": "అది",
    "idi": "ఇది",
    "adhe": "అదే",
    "idhe": "ఇదే",
    "avi": "అవి",
    "ivi": "ఇవి",
    "deeni": "దీని",
    "dheenni": "దీన్ని",
    "deenini": "దీనిని",
    "daani": "దాని",
    "daanini": "దానిని",
    # Question words
    "evaru": "ఎవరు",
    "ekkada": "ఎక్కడ",
    "eppudu": "ఎప్పుడు",
    "enduku": "ఎందుకు",
    "ela": "ఎలా",
    "enti": "ఏంటి",
    "ento": "ఏంటో",
    "emi": "ఏమి",
    "em": "ఏం",
    "emaina": "ఏమైనా",
    "entha": "ఎంత",
    # Time & place adverbs
    "repu": "రేపు",
    "ninna": "నిన్న",
    "eroju": "ఈరోజు",
    "iroju": "ఈరోజు",
    "ivala": "ఇవాళ",
    "ivaala": "ఇవాళ",
    "ippudu": "ఇప్పుడు",
    "ipdu": "ఇప్పుడు",
    "tarvata": "తర్వాత",
    "tarvatha": "తర్వాత",
    "taruvatha": "తర్వాత",
    "tharvatha": "తర్వాత",
    "mundu": "ముందు",
    "mundhu": "ముందు",
    "ikkada": "ఇక్కడ",
    "akkada": "అక్కడ",
    "lopala": "లోపల",
    "bayata": "బయట",
    "podunna": "పొద్దున్న",
    "madhyanam": "మధ్యాహ్నం",
    "sayantram": "సాయంత్రం",
    "ratri": "రాత్రి",
    # Postpositions & connectors
    "ki": "కి",
    "ku": "కు",
    "lo": "లో",
    "tho": "తో",
    "ni": "ని",
    "nu": "ను",
    "nunchi": "నుంచి",
    "nundi": "నుండి",
    "gurinchi": "గురించి",
    "gurunchi": "గురించి",
    "kosam": "కోసం",
    "varaku": "వరకు",
    "kani": "కానీ",
    "kaani": "కానీ",
    "mariyu": "మరియు",
    "lekapothe": "లేకపోతే",
    "ledha": "లేదా",
    "leda": "లేదా",
    "kabatti": "కాబట్టి",
    "anduke": "అందుకే",
    "ante": "అంటే",
    "kuda": "కూడా",
    "kooda": "కూడా",
    "matram": "మాత్రం",
    "chala": "చాలా",
    "chaala": "చాలా",
    "konchem": "కొంచెం",
    "anni": "అన్ని",
    "annitini": "అన్నిటిని",
    "anthaa": "అంతా",
    "antha": "అంతా",
    # Common verbs & auxiliaries
    "ayyaka": "అయ్యాక",
    "ayindi": "అయింది",
    "ayyindi": "అయింది",
    "avuthundi": "అవుతుంది",
    "autundi": "అవుతుంది",
    "avthundi": "అవుతుంది",
    "velthanu": "వెళ్తాను",
    "veltanu": "వెళ్తాను",
    "veldam": "వెళ్దాం",
    "veldaam": "వెళ్దాం",
    "velthunna": "వెళ్తున్నా",
    "velthunnanu": "వెళ్తున్నాను",
    "velta": "వెళ్తా",
    "vellanu": "వెళ్లాను",
    "vellamu": "వెళ్ళాము",
    "vellindi": "వెళ్ళింది",
    "vellali": "వెళ్లాలి",
    "vellu": "వెళ్ళు",
    "vellandi": "వెళ్ళండి",
    "vachanu": "వచ్చాను",
    "vachindi": "వచ్చింది",
    "vasthanu": "వస్తాను",
    "vastanu": "వస్తాను",
    "vasthundi": "వస్తుంది",
    "vastaru": "వస్తారు",
    "vastharu": "వస్తారు",
    "osthanu": "వస్తాను",
    "vasthunna": "వస్తున్నా",
    "raavali": "రావాలి",
    "chesanu": "చేశాను",
    "chesava": "చేశావా",
    "chesara": "చేశారా",
    "chesamu": "చేశాము",
    "chesaru": "చేశారు",
    "chesindi": "చేసింది",
    "chesi": "చేసి",
    "chesthanu": "చేస్తాను",
    "chestanu": "చేస్తాను",
    "chesthunna": "చేస్తున్నా",
    "chesthunnanu": "చేస్తున్నాను",
    "cheyali": "చేయాలి",
    "cheyyali": "చేయాలి",
    "cheyaledu": "చేయలేదు",
    "cheyadaniki": "చేయడానికి",
    "cheyyi": "చేయి",
    "cheyi": "చేయి",
    "cheyandi": "చేయండి",
    "cheyyandi": "చేయండి",
    "cheddam": "చేద్దాం",
    "cheppu": "చెప్పు",
    "cheppandi": "చెప్పండి",
    "cheppanu": "చెప్పాను",
    "chepparu": "చెప్పారు",
    "chepthanu": "చెప్తాను",
    "isthanu": "ఇస్తాను",
    "istanu": "ఇస్తాను",
    "isthunnaru": "ఇస్తున్నారు",
    "ichanu": "ఇచ్చాను",
    "ivvu": "ఇవ్వు",
    "ivvandi": "ఇవ్వండి",
    "avvatledu": "అవ్వట్లేదు",
    "avvadaniki": "అవ్వడానికి",
    "unnavu": "ఉన్నావు",
    "unnayi": "ఉన్నాయి",
    "teesko": "తీసుకో",
    "teesukoni": "తీసుకొని",
    "choodu": "చూడు",
    "chudu": "చూడు",
    "choodandi": "చూడండి",
    "chusthanu": "చూస్తాను",
    "chusanu": "చూశాను",
    "pampinchu": "పంపించు",
    "pampinchanu": "పంపించాను",
    "pampanu": "పంపాను",
    "pamputhanu": "పంపుతాను",
    "pettu": "పెట్టు",
    "pettandi": "పెట్టండి",
    "pettanu": "పెట్టాను",
    "pettamu": "పెట్టాము",
    "koncham": "కొంచెం",
    "matladu": "మాట్లాడు",
    "matladanu": "మాట్లాడాను",
    "matladదాం": "మాట్లాడదాం",
    "matladadam": "మాట్లాడదాం",
    "vinnanu": "విన్నాను",
    "vinu": "విను",
    "vinandi": "వినండి",
    "kavali": "కావాలి",
    "kaavali": "కావాలి",
    "vaddu": "వద్దు",
    "vaddhu": "వద్దు",
    "undi": "ఉంది",
    "undhi": "ఉంది",
    "unna": "ఉన్నా",
    "unnanu": "ఉన్నాను",
    "unnaru": "ఉన్నారు",
    "unnadi": "ఉన్నది",
    "ledu": "లేదు",
    "ledhu": "లేదు",
    "kaadu": "కాదు",
    "kadu": "కాదు",
    "avunu": "అవును",
    "podam": "పోదాం",
    "podama": "పోదామా",
    "ardham": "అర్థం",
    "telusu": "తెలుసు",
    "teliyadu": "తెలియదు",
    "baagundi": "బాగుంది",
    "bagundi": "బాగుంది",
    "baagunnava": "బాగున్నావా",
    "namaskaram": "నమస్కారం",
    "dhanyavadalu": "ధన్యవాదాలు",
    "illu": "ఇల్లు",
    "intiki": "ఇంటికి",
    "inti": "ఇంటి",
    "pani": "పని",
    "samayam": "సమయం",
    "okka": "ఒక్క",
    "okati": "ఒకటి",
    "rendu": "రెండు",
    "moodu": "మూడు",
    "naalugu": "నాలుగు",
    "aidu": "అయిదు",
    "garu": "గారు",
    "amma": "అమ్మ",
    "anna": "అన్న",
    "mama": "మామ",
    # Common loanwords/colloquial inflections in Tenglish
    "meeting": "మీటింగ్",
    "meating": "మీటింగ్",
}

# Loanword + postposition phrase merges (lowercased 2-token sequences).
PHRASE_MERGES: dict[tuple[str, str], str] = {
    ("office", "ki"): "ఆఫీసుకు",
    ("office", "ku"): "ఆఫీసుకు",
    ("office", "lo"): "ఆఫీసులో",
    ("office", "nunchi"): "ఆఫీసు నుంచి",
    ("meeting", "lo"): "మీటింగ్‌లో",
    ("meeting", "ki"): "మీటింగ్‌కు",
    ("meeting", "tarvata"): "మీటింగ్ తర్వాత",
    ("meeting", "ayyaka"): "మీటింగ్ అయ్యాక",
}

# Suffixes attachable to English stems in Tenglish (split & transliterate suffix).
ATTACHED_SUFFIXES: dict[str, str] = {
    "ki": "కి",
    "ku": "కు",
    "lo": "లో",
    "tho": "తో",
    "ni": "ని",
    "nu": "ను",
    "nunchi": "నుంచి",
}

# Strong Telugu markers for code-mix detection (excludes ambiguous short words like "ki", "ni", "em").
STRONG_TELUGU_MARKERS: set[str] = {
    "nenu", "naaku", "naku", "nuvvu", "neeku", "meeru", "meeku", "memu", "maaku",
    "manam", "vaadu", "vaallu", "repu", "ninna", "eroju", "ivala", "ippudu", "ipdu",
    "ayyaka", "ayindi", "avuthundi", "avvatledu", "velthanu", "veltanu", "veldam",
    "velthunna", "vellanu", "vellamu", "vellindi", "vellandi", "vellali",
    "vachanu", "vachindi", "vasthanu", "vastanu", "vasthundi", "vastaru", "osthanu",
    "chesanu", "chesava", "chesara", "chesamu", "chesaru", "chesi", "chesthanu",
    "chestanu", "chesthunna", "cheyali", "cheyyali", "cheyaledu", "cheyyi", "cheyandi",
    "cheddam", "cheppu", "cheppandi", "chepparu", "isthanu", "isthunnaru", "ivvandi",
    "teesko", "choodu", "chusthanu", "pampinchu", "pampanu", "pampinchanu", "pettandi",
    "matladu", "matladanu", "kavali", "kaavali", "vaddu", "undi", "undhi", "unna",
    "unnanu", "unnavu", "unnaru", "unnayi", "ledu", "ledhu", "podam", "podama",
    "baagundi", "bagundi", "baagunnara", "baagunnava", "dheenni", "tarvata",
    "tarvatha", "taruvatha", "gurinchi", "gurunchi", "kosam", "varaku", "kabatti",
    "anduke", "ikkada", "akkada", "konchem", "koncham", "ekkuva", "kaluddam",
    "tinnava", "telidu", "intiki", "podunna", "nachindi", "levali", "raledu",
    "avvadaniki", "pattindi", "pettamu",
}

# Hindi-English (Hinglish) markers to prevent accidental cross-language processing.
HINGLISH_MARKERS: set[str] = {
    "kal", "aaj", "mein", "hain", "hai", "hoon", "karo", "kiya", "karna", "jaakar",
    "bheja", "mera", "tera", "iska", "isko", "aap", "hum", "nahi", "kya", "kyunki",
    "aur", "abhi", "phir", "bahut", "accha", "theek", "chalo", "jaunga", "jayega",
    "raha", "rahi", "rahe", "gaya", "gayi", "bhi", "badal",
}

# Common English words / technical terms preserved verbatim in Tenglish output.
ENGLISH_PRESERVE_WORDS: set[str] = {
    # Pronouns, articles, prepositions, auxiliaries
    "i", "you", "he", "she", "it", "we", "they", "me", "him", "her", "us", "them",
    "my", "your", "his", "our", "their", "a", "an", "the", "in", "on", "at", "to",
    "for", "of", "with", "from", "by", "as", "is", "am", "are", "was", "were",
    "be", "been", "being", "have", "has", "had", "do", "does", "did", "will",
    "would", "can", "could", "should", "may", "might", "must", "and", "or", "but",
    "if", "then", "else", "when", "where", "why", "how", "what", "which", "who",
    "this", "that", "these", "those", "not", "no", "yes", "please", "thank", "thanks",
    # Verbs & adjectives common in Tenglish code-switching
    "call", "complete", "completed", "update", "updated", "send", "sent", "share",
    "shared", "check", "checked", "review", "reviewed", "fix", "fixed", "test",
    "tested", "deploy", "deployed", "push", "pushed", "merge", "merged", "build",
    "built", "open", "opened", "close", "closed", "start", "started", "stop",
    "stopped", "cancel", "cancelled", "join", "joined", "attend", "attended",
    "schedule", "scheduled", "book", "booked", "order", "ordered", "pay", "paid",
    "need", "want", "like", "know", "think", "make", "take", "give", "get", "go",
    "come", "see", "look", "work", "working", "ready", "done", "good", "bad",
    "new", "old", "big", "small", "fast", "slow", "early", "late", "today",
    "tomorrow", "yesterday", "morning", "evening", "night", "very", "beautiful",
    "busy", "traffic", "ready", "fast", "slow", "water", "lunch", "dinner",
    "weekend", "afternoon", "slides", "assign", "planning", "daily", "standup",
    "deadline", "extend", "leave", "apply", "feedback", "discuss", "interview",
    "presentation", "document", "approval", "budget", "sheet", "quarter", "target",
    "achieve", "review", "container", "database", "migration", "unit", "tests",
    "state", "memory", "leak", "production", "deploy", "staging", "expire",
    "refresh", "latency", "reduce", "add", "merge", "release", "tag", "push",
    "usage", "cache", "clear", "payload", "validate", "endpoint", "load", "seconds",
    "query", "index", "connection", "drop", "network", "logs", "run", "charger",
    "connect", "raise", "notification", "grant", "table", "create", "files", "bugs",
    "version", "total", "discount", "rupees", "count", "plan", "port",
    "transcription", "console", "open", "save", "upload", "secure", "notes",
    "train", "flight", "book", "prompt", "am", "pm", "download", "response",
    "slack", "word", "drive",
    "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday",
    "january", "february", "march", "april", "june", "july", "august", "september",
    "october", "november", "december", "dec", "jan",
    # Nouns & workplace / tech vocabulary
    "office", "project", "meeting", "demo", "report", "manager", "team", "client",
    "server", "backend", "frontend", "database", "api", "app", "application",
    "code", "branch", "commit", "pull", "request", "issue", "ticket", "sprint",
    "release", "build", "pipeline", "model", "audio", "voice", "transcript",
    "translation", "file", "folder", "email", "message", "phone", "laptop",
    "mobile", "desktop", "window", "screen", "feature", "bug", "error", "log",
    "test", "tests", "user", "users", "account", "login", "token", "key",
    "config", "settings", "service", "cloud", "local", "data", "time", "date",
    "number", "name", "version", "status", "result", "plan", "task", "work",
    "home", "room", "car", "bus", "train", "flight", "ticket", "hotel", "food",
    "lunch", "dinner", "coffee", "tea", "water", "hospital", "doctor", "school",
    "college", "exam", "class", "movie", "music", "video", "photo", "link",
    # Product & brand names
    "dwani", "python", "react", "rust", "tauri", "vite", "github", "git",
    "windows", "android", "linux", "macos", "chrome", "edge", "firefox",
    "whatsapp", "chatgpt", "openai", "sarvam", "google", "microsoft", "appwrite",
    "docker", "fastapi", "uvicorn", "whisper", "indicconformer", "opus",
    "hyderabad", "bangalore", "bengaluru", "chennai", "vijayawada", "visakhapatnam",
    "telugu", "english", "hindi", "tamil", "kannada", "malayalam",
}

_ENGLISH_SUFFIX_PATTERNS = re.compile(
    r"^(?:[a-z]+(?:ing|ed|tion|sion|ment|ness|able|ible|ous|ful|less|ly|ize|ise))$",
    re.IGNORECASE,
)

# Phonetic Roman-to-Telugu transliteration tables for unseen Telugu words.
_INDEPENDENT_VOWELS: list[tuple[str, str]] = [
    ("aa", "ఆ"), ("ee", "ఈ"), ("ii", "ఈ"), ("oo", "ఊ"), ("uu", "ఊ"),
    ("ai", "ఐ"), ("au", "ఔ"), ("ou", "ఔ"),
    ("a", "అ"), ("i", "ఇ"), ("u", "ఉ"), ("e", "ఎ"), ("o", "ఒ"),
]

_MATRAS: list[tuple[str, str]] = [
    ("aa", "ా"), ("ee", "ీ"), ("ii", "ీ"), ("oo", "ూ"), ("uu", "ూ"),
    ("ai", "ై"), ("au", "ౌ"), ("ou", "ౌ"),
    ("a", ""), ("i", "ి"), ("u", "ు"), ("e", "ె"), ("o", "ొ"),
]

_CONSONANTS: list[tuple[str, str]] = [
    ("ksh", "క్ష"),
    ("kh", "ఖ"), ("gh", "ఘ"), ("chh", "ఛ"), ("ch", "చ"), ("jh", "ఝ"),
    ("th", "త"), ("dh", "ద"), ("ph", "ఫ"), ("bh", "భ"), ("sh", "శ"),
    ("k", "క"), ("g", "గ"), ("c", "చ"), ("j", "జ"),
    ("t", "ట"), ("d", "డ"), ("n", "న"), ("p", "ప"), ("f", "ఫ"), ("b", "బ"),
    ("m", "మ"), ("y", "య"), ("r", "ర"), ("l", "ల"), ("v", "వ"), ("w", "వ"),
    ("s", "స"), ("h", "హ"),
]

_TOKEN_RE = re.compile(r"https?://\S+|[\w'-]+|[^\w\s]+|\s+", re.UNICODE)


def transliterate_phonetic_telugu(word: str) -> str:
    """Fallback phonetic Roman-to-Telugu transliterator for unseen Telugu words."""
    w = word.lower()
    out: list[str] = []
    i = 0
    n = len(w)
    while i < n:
        matched_cons = None
        for rom, tel in _CONSONANTS:
            if w.startswith(rom, i):
                matched_cons = (rom, tel)
                break
        if matched_cons is not None:
            rom_c, tel_c = matched_cons
            i += len(rom_c)
            # Check for trailing vowel matra
            matched_vow = None
            for rom_v, matra in _MATRAS:
                if w.startswith(rom_v, i):
                    matched_vow = (rom_v, matra)
                    break
            if matched_vow is not None:
                rom_v, matra = matched_vow
                out.append(tel_c + matra)
                i += len(rom_v)
            else:
                # Word-final 'm'/'n' after consonant without vowel acts as anusvara or virama
                if i == n:
                    out.append(tel_c + "్")
                else:
                    out.append(tel_c + "్")
            continue

        matched_ind = None
        for rom_v, tel_v in _INDEPENDENT_VOWELS:
            if w.startswith(rom_v, i):
                matched_ind = (rom_v, tel_v)
                break
        if matched_ind is not None:
            rom_v, tel_v = matched_ind
            out.append(tel_v)
            i += len(rom_v)
            continue

        out.append(w[i])
        i += 1

    return "".join(out)


def _is_protected_english_token(token: str) -> bool:
    if not token or not any(c.isalpha() for c in token):
        return True
    if token.startswith(("http://", "https://")):
        return True
    if any(c.isdigit() for c in token):
        return True
    # Acronyms / CamelCase brands like API, GitHub, ChatGPT, iOS
    if len(token) >= 2 and token.isupper():
        return True
    if any(c.isupper() for c in token[1:]):
        return True
    lower = token.lower()
    if lower in TELUGU_LEXICON:
        return False
    # Romanized Telugu virtually never uses q, x, or z.
    if any(ch in lower for ch in ("q", "x", "z")):
        return True
    if lower in ENGLISH_PRESERVE_WORDS:
        return True
    if _ENGLISH_SUFFIX_PATTERNS.match(lower) and lower not in TELUGU_LEXICON:
        return True
    return False


def detect_tenglish(text: str) -> bool:
    """Return True if text is Romanized Telugu-English code-mixed speech."""
    if not text or not text.strip():
        return False
    # If text already contains significant Telugu/Indic script, it's not Romanized Tenglish.
    if any(0x0900 <= ord(c) <= 0x0D7F for c in text):
        return False
    words = [w.lower() for w in re.findall(r"[A-Za-z]+", text)]
    if not words:
        return False
    telugu_hits = sum(1 for w in words if w in STRONG_TELUGU_MARKERS)
    hinglish_hits = sum(1 for w in words if w in HINGLISH_MARKERS)
    if telugu_hits == 0:
        return False
    if hinglish_hits > telugu_hits:
        return False
    return True


@dataclass(frozen=True)
class TenglishResult:
    original_text: str
    telugu_script_text: str
    detected_tenglish: bool
    preserved_english_tokens: list[str]
    transliterated_count: int
    processing_ms: float


def process_tenglish(
    text: str,
    force_tenglish: bool = False,
    custom_terms: list[str] | tuple[str, ...] | None = None,
) -> TenglishResult:
    """Convert Romanized Telugu tokens in Tenglish text to Telugu script,
    preserving English words, technical terms, brands, custom dictionary terms,
    numbers, and punctuation.

    Telugu normalization policy:
    - English stems + attached Telugu suffixes emit `<EnglishStem> <TeluguSuffix>`
      with a single space (e.g. `APIki` -> `API కి`, `projectlo` -> `project లో`).
    - Telugu-script loanwords + suffixes emit natural Telugu compounds
      (e.g. `office ki` -> `ఆఫీసుకు`, `meetinglo` -> `మీటింగ్‌లో`).
    """
    started = time.perf_counter()
    custom_map: dict[str, str] = {}
    if custom_terms:
        for raw_term in custom_terms:
            cleaned_term = raw_term.strip()
            if cleaned_term:
                custom_map[cleaned_term.lower()] = cleaned_term

    detected = detect_tenglish(text)
    if not force_tenglish and not detected:
        return TenglishResult(
            original_text=text,
            telugu_script_text=text,
            detected_tenglish=False,
            preserved_english_tokens=[],
            transliterated_count=0,
            processing_ms=round((time.perf_counter() - started) * 1000, 3),
        )

    parts = _TOKEN_RE.findall(text)
    word_indices = [idx for idx, p in enumerate(parts) if re.fullmatch(r"[\w'-]+", p) and any(c.isalpha() for c in p)]

    out_parts = list(parts)
    preserved_english: list[str] = []
    transliterated_count = 0
    skip_word_pos: set[int] = set()

    for pos, idx in enumerate(word_indices):
        if pos in skip_word_pos:
            continue
        tok = parts[idx]
        low = tok.lower()

        # 0. Explicit personal dictionary / custom_terms match (with optional attached Telugu suffix)
        if low in custom_map:
            canonical = custom_map[low]
            out_parts[idx] = canonical
            preserved_english.append(canonical)
            continue
        custom_suffix_done = False
        for suf, tel_suf in ATTACHED_SUFFIXES.items():
            if len(low) > len(suf) + 2 and low.endswith(suf):
                stem_low = low[: len(low) - len(suf)]
                if stem_low in custom_map:
                    canonical = custom_map[stem_low]
                    out_parts[idx] = f"{canonical} {tel_suf}"
                    preserved_english.append(canonical)
                    transliterated_count += 1
                    custom_suffix_done = True
                    break
        if custom_suffix_done:
            continue

        # Check 2-word loanword+postposition phrase merges (e.g. "office ki" -> "ఆఫీసుకు")
        if pos + 1 < len(word_indices):
            next_idx = word_indices[pos + 1]
            # Only merge if separated solely by single whitespace
            between = "".join(parts[idx + 1 : next_idx])
            if between.strip() == "" and between:
                next_low = parts[next_idx].lower()
                merged = PHRASE_MERGES.get((low, next_low))
                if merged:
                    out_parts[idx] = merged
                    for clear_i in range(idx + 1, next_idx + 1):
                        out_parts[clear_i] = ""
                    skip_word_pos.add(pos + 1)
                    transliterated_count += 1
                    continue

        # 1. Exact Telugu lexicon match
        if low in TELUGU_LEXICON:
            out_parts[idx] = TELUGU_LEXICON[low]
            transliterated_count += 1
            continue

        # 2. English stem + attached Telugu suffix (e.g., "projectlo" -> "project లో", "APIki" -> "API కి")
        split_done = False
        if low not in ENGLISH_PRESERVE_WORDS:
            for suf, tel_suf in ATTACHED_SUFFIXES.items():
                if len(low) > len(suf) + 2 and low.endswith(suf):
                    stem_raw = tok[: len(tok) - len(suf)]
                    stem_low = stem_raw.lower()
                    merged = PHRASE_MERGES.get((stem_low, suf))
                    if merged:
                        out_parts[idx] = merged
                        transliterated_count += 1
                        split_done = True
                        break
                    if stem_low in ENGLISH_PRESERVE_WORDS or _is_protected_english_token(stem_raw):
                        preserved_english.append(stem_raw)
                        out_parts[idx] = f"{stem_raw} {tel_suf}"
                        transliterated_count += 1
                        split_done = True
                        break
        if split_done:
            continue

        # 3. Protected English / brand / acronym / number / URL
        if _is_protected_english_token(tok):
            preserved_english.append(tok)
            continue

        # 4. Unseen Romanized Telugu word -> phonetic transliteration
        out_parts[idx] = transliterate_phonetic_telugu(tok)
        transliterated_count += 1

    reconstructed = re.sub(r" {2,}", " ", "".join(out_parts)).strip()
    return TenglishResult(
        original_text=text,
        telugu_script_text=reconstructed,
        detected_tenglish=True,
        preserved_english_tokens=preserved_english,
        transliterated_count=transliterated_count,
        processing_ms=round((time.perf_counter() - started) * 1000, 3),
    )
