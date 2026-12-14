"""Deterministic Indic-script to Romanized transliteration for Dwani variants.

Supports Telugu -> Tenglish, Hindi -> Hinglish, Tamil -> Tanglish,
Kannada -> Kanglish, and Malayalam -> Malayamish while preserving
existing Latin tokens, numbers, URLs, and punctuation.
"""
from __future__ import annotations

import re

_TELUGU_INDEP = {
    "\u0c05": "a", "\u0c06": "aa", "\u0c07": "i", "\u0c08": "ee",
    "\u0c09": "u", "\u0c0a": "oo", "\u0c0b": "ru", "\u0c0e": "e",
    "\u0c0f": "e", "\u0c10": "ai", "\u0c12": "o", "\u0c13": "o",
    "\u0c14": "au",
}
_TELUGU_CONS = {
    "\u0c15": "k", "\u0c16": "kh", "\u0c17": "g", "\u0c18": "gh", "\u0c19": "ng",
    "\u0c1a": "ch", "\u0c1b": "chh", "\u0c1c": "j", "\u0c1d": "jh", "\u0c1e": "ny",
    "\u0c1f": "t", "\u0c20": "th", "\u0c21": "d", "\u0c22": "dh", "\u0c23": "n",
    "\u0c24": "t", "\u0c25": "th", "\u0c26": "d", "\u0c27": "dh", "\u0c28": "n",
    "\u0c2a": "p", "\u0c2b": "ph", "\u0c2c": "b", "\u0c2d": "bh", "\u0c2e": "m",
    "\u0c2f": "y", "\u0c30": "r", "\u0c31": "r", "\u0c32": "l", "\u0c33": "l",
    "\u0c35": "v", "\u0c36": "sh", "\u0c37": "sh", "\u0c38": "s", "\u0c39": "h",
}
_TELUGU_MATRAS = {
    "\u0c3e": "aa", "\u0c3f": "i", "\u0c40": "ee", "\u0c41": "u", "\u0c42": "oo",
    "\u0c43": "ru", "\u0c46": "e", "\u0c47": "e", "\u0c48": "ai", "\u0c4a": "o",
    "\u0c4b": "o", "\u0c4c": "au",
}

_SCRIPT_SPECS: dict[str, dict[str, object]] = {
    "Telugu": {
        "indep": _TELUGU_INDEP,
        "cons": _TELUGU_CONS,
        "matras": _TELUGU_MATRAS,
        "virama": "\u0c4d",
        "anusvara": "\u0c02",
        "visarga": "\u0c03",
        "labials": {"\u0c2a", "\u0c2b", "\u0c2c", "\u0c2d", "\u0c2e"},
        "schwa_drop_final": False,
    },
    "Hindi": {
        "indep": {
            "\u0905": "a", "\u0906": "aa", "\u0907": "i", "\u0908": "ee",
            "\u0909": "u", "\u090a": "oo", "\u090b": "ri", "\u090d": "e",
            "\u090e": "e", "\u090f": "e", "\u0910": "ai", "\u0911": "o",
            "\u0912": "o", "\u0913": "o", "\u0914": "au",
        },
        "cons": {
            "\u0915": "k", "\u0916": "kh", "\u0917": "g", "\u0918": "gh", "\u0919": "ng",
            "\u091a": "ch", "\u091b": "chh", "\u091c": "j", "\u091d": "jh", "\u091e": "ny",
            "\u091f": "t", "\u0920": "th", "\u0921": "d", "\u0922": "dh", "\u0923": "n",
            "\u0924": "t", "\u0925": "th", "\u0926": "d", "\u0927": "dh", "\u0928": "n",
            "\u092a": "p", "\u092b": "ph", "\u092c": "b", "\u092d": "bh", "\u092e": "m",
            "\u092f": "y", "\u0930": "r", "\u0932": "l", "\u0935": "v",
            "\u0936": "sh", "\u0937": "sh", "\u0938": "s", "\u0939": "h",
        },
        "matras": {
            "\u093e": "aa", "\u093f": "i", "\u0940": "ee", "\u0941": "u", "\u0942": "oo",
            "\u0943": "ri", "\u0945": "e", "\u0947": "e", "\u0948": "ai", "\u0949": "o",
            "\u094b": "o", "\u094c": "au",
        },
        "virama": "\u094d",
        "anusvara": "\u0902",
        "visarga": "\u0903",
        "labials": {"\u092a", "\u092b", "\u092c", "\u092d", "\u092e"},
        "schwa_drop_final": True,
    },
    "Tamil": {
        "indep": {
            "\u0b85": "a", "\u0b86": "aa", "\u0b87": "i", "\u0b88": "ee",
            "\u0b89": "u", "\u0b8a": "oo", "\u0b8e": "e", "\u0b8f": "e",
            "\u0b90": "ai", "\u0b92": "o", "\u0b93": "o", "\u0b94": "au",
        },
        "cons": {
            "\u0b95": "k", "\u0b99": "ng", "\u0b9a": "ch", "\u0b9c": "j", "\u0b9e": "ny",
            "\u0b9f": "t", "\u0ba3": "n", "\u0ba4": "th", "\u0ba8": "n", "\u0ba9": "n",
            "\u0baa": "p", "\u0bae": "m", "\u0baf": "y", "\u0bb0": "r", "\u0bb1": "r",
            "\u0bb2": "l", "\u0bb3": "l", "\u0bb4": "zh", "\u0bb5": "v",
            "\u0bb6": "sh", "\u0bb7": "sh", "\u0bb8": "s", "\u0bb9": "h",
        },
        "matras": {
            "\u0bbe": "aa", "\u0bbf": "i", "\u0bc0": "ee", "\u0bc1": "u", "\u0bc2": "oo",
            "\u0bc6": "e", "\u0bc7": "e", "\u0bc8": "ai", "\u0bca": "o", "\u0bcb": "o", "\u0bcc": "au",
        },
        "virama": "\u0bcd",
        "anusvara": "\u0b82",
        "visarga": "\u0b83",
        "labials": {"\u0baa", "\u0bae"},
        "schwa_drop_final": False,
    },
    "Kannada": {
        "indep": {
            "\u0c85": "a", "\u0c86": "aa", "\u0c87": "i", "\u0c88": "ee",
            "\u0c89": "u", "\u0c8a": "oo", "\u0c8b": "ru", "\u0c8e": "e",
            "\u0c8f": "e", "\u0c90": "ai", "\u0c92": "o", "\u0c93": "o", "\u0c94": "au",
        },
        "cons": {
            "\u0c95": "k", "\u0c96": "kh", "\u0c97": "g", "\u0c98": "gh", "\u0c99": "ng",
            "\u0c9a": "ch", "\u0c9b": "chh", "\u0c9c": "j", "\u0c9d": "jh", "\u0c9e": "ny",
            "\u0c9f": "t", "\u0ca0": "th", "\u0ca1": "d", "\u0ca2": "dh", "\u0ca3": "n",
            "\u0ca4": "t", "\u0ca5": "th", "\u0ca6": "d", "\u0ca7": "dh", "\u0ca8": "n",
            "\u0caa": "p", "\u0cab": "ph", "\u0cac": "b", "\u0cad": "bh", "\u0cae": "m",
            "\u0caf": "y", "\u0cb0": "r", "\u0cb1": "r", "\u0cb2": "l", "\u0cb3": "l",
            "\u0cb5": "v", "\u0cb6": "sh", "\u0cb7": "sh", "\u0cb8": "s", "\u0cb9": "h",
        },
        "matras": {
            "\u0cbe": "aa", "\u0cbf": "i", "\u0cc0": "ee", "\u0cc1": "u", "\u0cc2": "oo",
            "\u0cc3": "ru", "\u0cc6": "e", "\u0cc7": "e", "\u0cc8": "ai", "\u0cca": "o",
            "\u0ccb": "o", "\u0ccc": "au",
        },
        "virama": "\u0ccd",
        "anusvara": "\u0c82",
        "visarga": "\u0c83",
        "labials": {"\u0caa", "\u0cab", "\u0cac", "\u0cad", "\u0cae"},
        "schwa_drop_final": False,
    },
    "Malayalam": {
        "indep": {
            "\u0d05": "a", "\u0d06": "aa", "\u0d07": "i", "\u0d08": "ee",
            "\u0d09": "u", "\u0d0a": "oo", "\u0d0b": "ru", "\u0d0e": "e",
            "\u0d0f": "e", "\u0d10": "ai", "\u0d12": "o", "\u0d13": "o", "\u0d14": "au",
            "\u0d7a": "n", "\u0d7b": "n", "\u0d7c": "r", "\u0d7d": "l", "\u0d7e": "l", "\u0d7f": "k",
        },
        "cons": {
            "\u0d15": "k", "\u0d16": "kh", "\u0d17": "g", "\u0d18": "gh", "\u0d19": "ng",
            "\u0d1a": "ch", "\u0d1b": "chh", "\u0d1c": "j", "\u0d1d": "jh", "\u0d1e": "ny",
            "\u0d1f": "t", "\u0d20": "th", "\u0d21": "d", "\u0d22": "dh", "\u0d23": "n",
            "\u0d24": "th", "\u0d25": "th", "\u0d26": "d", "\u0d27": "dh", "\u0d28": "n",
            "\u0d2a": "p", "\u0d2b": "ph", "\u0d2c": "b", "\u0d2d": "bh", "\u0d2e": "m",
            "\u0d2f": "y", "\u0d30": "r", "\u0d31": "r", "\u0d32": "l", "\u0d33": "l",
            "\u0d34": "zh", "\u0d35": "v", "\u0d36": "sh", "\u0d37": "sh", "\u0d38": "s", "\u0d39": "h",
        },
        "matras": {
            "\u0d3e": "aa", "\u0d3f": "i", "\u0d40": "ee", "\u0d41": "u", "\u0d42": "oo",
            "\u0d43": "ru", "\u0d46": "e", "\u0d47": "e", "\u0d48": "ai", "\u0d4a": "o",
            "\u0d4b": "o", "\u0d4c": "au",
        },
        "virama": "\u0d4d",
        "anusvara": "\u0d02",
        "visarga": "\u0d03",
        "labials": {"\u0d2a", "\u0d2b", "\u0d2c", "\u0d2d", "\u0d2e"},
        "schwa_drop_final": False,
    },
}

VARIANT_BASE_LANGUAGE: dict[str, str] = {
    "Tenglish": "Telugu",
    "Hinglish": "Hindi",
    "Tanglish": "Tamil",
    "Kanglish": "Kannada",
    "Malayamish": "Malayalam",
}


def transliterate_indic_to_roman(text: str, base_language: str) -> str:
    """Transliterate native Indic script to readable Romanized output."""
    spec = _SCRIPT_SPECS.get(base_language)
    if not spec or not text:
        return text

    indep: dict[str, str] = spec["indep"]  # type: ignore[assignment]
    cons: dict[str, str] = spec["cons"]  # type: ignore[assignment]
    matras: dict[str, str] = spec["matras"]  # type: ignore[assignment]
    virama: str = spec["virama"]  # type: ignore[assignment]
    anusvara: str = spec["anusvara"]  # type: ignore[assignment]
    visarga: str = spec["visarga"]  # type: ignore[assignment]
    labials: set[str] = spec["labials"]  # type: ignore[assignment]
    schwa_drop_final: bool = bool(spec["schwa_drop_final"])

    chars = list(text)
    n = len(chars)
    out: list[str] = []
    i = 0
    while i < n:
        ch = chars[i]
        if ch in indep:
            out.append(indep[ch])
            i += 1
        elif ch in cons:
            out.append(cons[ch])
            nxt = chars[i + 1] if i + 1 < n else ""
            if nxt == virama:
                i += 2
            elif nxt in matras:
                out.append(matras[nxt])
                i += 2
            else:
                at_word_end = not nxt or nxt.isspace() or not nxt.isalpha()
                if not (schwa_drop_final and at_word_end):
                    out.append("a")
                i += 1
        elif ch == anusvara:
            nxt = chars[i + 1] if i + 1 < n else ""
            if not nxt or nxt.isspace() or not nxt.isalpha() or nxt in labials:
                out.append("m")
            else:
                out.append("n")
            i += 1
        elif ch == visarga:
            out.append("ha")
            i += 1
        elif ch in matras:
            out.append(matras[ch])
            i += 1
        elif ch in ("\u0901", "\u0c01", "\u0c81", "\u0d01"):
            out.append("n")
            i += 1
        elif ch in ("\u0964", "\u0965"):
            out.append(".")
            i += 1
        elif ch == "\u093c":
            i += 1
        elif ch in ("\u200c", "\u200d"):
            i += 1
        else:
            out.append(ch)
            i += 1

    return re.sub(r" {2,}", " ", "".join(out)).strip()
