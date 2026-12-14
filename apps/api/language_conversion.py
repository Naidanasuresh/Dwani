"""Centralized 6-Language Registry and Universal Conversion Router.

Strict launch scope:
- Telugu (te-IN)
- Hindi (hi-IN)
- Tamil (ta-IN)
- Kannada (kn-IN)
- Malayalam (ml-IN)
- English (en-IN)

Separates language identity (meaning & grammar) from script identity (writing system)
and enforces Sarvam-only routing across four metadata-driven rules:
- Rule A (RULE_A_IDENTITY): Same language, same script -> ["asr"]
- Rule B (RULE_B_TRANSLITERATE): Same language, Roman script -> ["asr", "transliterate"]
- Rule C (RULE_C_TRANSLATE): Different language, native script -> ["asr", "translate"]
- Rule D (RULE_D_TRANSLATE_AND_TRANSLITERATE): Different language, Roman script -> ["asr", "translate", "transliterate"]
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class LanguageMetadata:
    canonical_code: str
    display_name: str
    sarvam_code: str
    native_script: str
    roman_script: str
    roman_label: str
    aliases: tuple[str, ...]
    asr_supported: bool
    mayura_supported: bool
    sarvam_translate_supported: bool
    transliteration_supported: bool

    @property
    def translation_supported(self) -> bool:
        return self.mayura_supported or self.sarvam_translate_supported

    @property
    def supported_target_scripts(self) -> frozenset[str]:
        if self.native_script == "Latn":
            return frozenset({"Latn"})
        scripts = {self.native_script}
        if self.transliteration_supported:
            scripts.add(self.roman_script)
        return frozenset(scripts)


LANGUAGE_REGISTRY: dict[str, LanguageMetadata] = {
    "te-IN": LanguageMetadata(
        canonical_code="te-IN",
        display_name="Telugu",
        sarvam_code="te-IN",
        native_script="Telu",
        roman_script="Latn",
        roman_label="Tenglish",
        aliases=("te", "te-in", "telugu", "tenglish"),
        asr_supported=True,
        mayura_supported=True,
        sarvam_translate_supported=True,
        transliteration_supported=True,
    ),
    "hi-IN": LanguageMetadata(
        canonical_code="hi-IN",
        display_name="Hindi",
        sarvam_code="hi-IN",
        native_script="Deva",
        roman_script="Latn",
        roman_label="Hinglish",
        aliases=("hi", "hi-in", "hindi", "hinglish"),
        asr_supported=True,
        mayura_supported=True,
        sarvam_translate_supported=True,
        transliteration_supported=True,
    ),
    "ta-IN": LanguageMetadata(
        canonical_code="ta-IN",
        display_name="Tamil",
        sarvam_code="ta-IN",
        native_script="Taml",
        roman_script="Latn",
        roman_label="Tanglish",
        aliases=("ta", "ta-in", "tamil", "tanglish", "tamilish", "tamlish"),
        asr_supported=True,
        mayura_supported=True,
        sarvam_translate_supported=True,
        transliteration_supported=True,
    ),
    "kn-IN": LanguageMetadata(
        canonical_code="kn-IN",
        display_name="Kannada",
        sarvam_code="kn-IN",
        native_script="Knda",
        roman_script="Latn",
        roman_label="Kanglish",
        aliases=("kn", "kn-in", "kannada", "kanglish"),
        asr_supported=True,
        mayura_supported=True,
        sarvam_translate_supported=True,
        transliteration_supported=True,
    ),
    "ml-IN": LanguageMetadata(
        canonical_code="ml-IN",
        display_name="Malayalam",
        sarvam_code="ml-IN",
        native_script="Mlym",
        roman_script="Latn",
        roman_label="Malayamish",
        aliases=("ml", "ml-in", "malayalam", "malayamish", "manglish"),
        asr_supported=True,
        mayura_supported=True,
        sarvam_translate_supported=True,
        transliteration_supported=True,
    ),
    "en-IN": LanguageMetadata(
        canonical_code="en-IN",
        display_name="English",
        sarvam_code="en-IN",
        native_script="Latn",
        roman_script="Latn",
        roman_label="English",
        aliases=("en", "en-in", "en-us", "en-gb", "english"),
        asr_supported=True,
        mayura_supported=True,
        sarvam_translate_supported=True,
        transliteration_supported=False,
    ),
}

_ALIAS_TO_CODE: dict[str, str] = {}
_ROMAN_ALIAS_SET: set[str] = set()
for _code, _meta in LANGUAGE_REGISTRY.items():
    for _alias in _meta.aliases:
        _ALIAS_TO_CODE[_alias] = _code
    if _meta.roman_label.lower() != _meta.display_name.lower() and _meta.transliteration_supported:
        _ROMAN_ALIAS_SET.add(_meta.roman_label.lower())
_ROMAN_ALIAS_SET.update({"tamlish", "tamilish", "manglish"})

_SCRIPT_ALIASES: dict[str, str] = {
    "native": "Native",
    "roman": "Latn",
    "latn": "Latn",
    "latin": "Latn",
    "telu": "Telu",
    "telugu": "Telu",
    "deva": "Deva",
    "devanagari": "Deva",
    "taml": "Taml",
    "tamil": "Taml",
    "knda": "Knda",
    "kannada": "Knda",
    "mlym": "Mlym",
    "malayalam": "Mlym",
}


class ConversionRouteError(ValueError):
    def __init__(self, code: str, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


@dataclass(frozen=True)
class ConversionRoute:
    source_language: str
    target_language: str
    source_name: str
    target_name: str
    source_script: str
    target_script: str
    target_is_roman: bool
    requires_translation: bool
    requires_transliteration: bool
    translation_target_language: str | None
    transliteration_language: str | None
    translation_provider: str | None
    translation_model: str | None
    translation_mode: str | None
    operations: tuple[str, ...]
    rule: str
    provider_capable: bool
    estimated_api_operations: int
    unsupported_reason: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "source_language": self.source_language,
            "target_language": self.target_language,
            "source_name": self.source_name,
            "target_name": self.target_name,
            "source_script": self.source_script,
            "target_script": self.target_script,
            "target_is_roman": self.target_is_roman,
            "requires_translation": self.requires_translation,
            "requires_transliteration": self.requires_transliteration,
            "translation_target_language": self.translation_target_language,
            "transliteration_language": self.transliteration_language,
            "translation_provider": self.translation_provider,
            "translation_model": self.translation_model,
            "translation_mode": self.translation_mode,
            "operations": list(self.operations),
            "rule": self.rule,
            "provider_capable": self.provider_capable,
            "estimated_api_operations": self.estimated_api_operations,
            "unsupported_reason": self.unsupported_reason,
        }


def resolve_language_metadata(raw: str | None) -> LanguageMetadata | None:
    if raw is None:
        return None
    key = raw.strip().lower()
    if not key:
        return None
    code = _ALIAS_TO_CODE.get(key)
    return LANGUAGE_REGISTRY.get(code) if code else None


def select_translation_provider(
    src_meta: LanguageMetadata | None,
    tgt_meta: LanguageMetadata,
    *,
    text_length: int = 0,
) -> tuple[str, str, str]:
    src_ok_mayura = src_meta is None or src_meta.mayura_supported
    if src_ok_mayura and tgt_meta.mayura_supported:
        return ("sarvam_mayura", "mayura:v1", "modern-colloquial")
    if (src_meta is None or src_meta.sarvam_translate_supported) and tgt_meta.sarvam_translate_supported:
        return ("sarvam_translate", "sarvam-translate:v1", "formal")
    raise ConversionRouteError(
        "UNSUPPORTED_LANGUAGE_PAIR",
        f"No Sarvam translation model supports {src_meta.display_name if src_meta else 'auto'} -> {tgt_meta.display_name}.",
        400,
    )


def resolve_conversion_route(
    source_language: str | None,
    target_language: str | None,
    target_script: str | None = None,
    processing_mode: str = "translate",
    *,
    include_asr: bool = True,
    text_length: int = 0,
) -> ConversionRoute:
    """Resolve and validate the canonical conversion route without hardcoded pair branches."""
    raw_src = (source_language or "auto").strip()
    if raw_src.lower() in {"auto", "auto detect", "unknown"}:
        src_meta: LanguageMetadata | None = None
        norm_src = "auto"
        src_name = "Auto Detect"
        src_script = "auto"
    else:
        src_meta = resolve_language_metadata(raw_src)
        if src_meta is None:
            raise ConversionRouteError(
                "UNSUPPORTED_LANGUAGE",
                f"Unsupported source language '{raw_src}'. Supported languages: Telugu, Hindi, Tamil, Kannada, Malayalam, English.",
                400,
            )
        if include_asr and not src_meta.asr_supported:
            raise ConversionRouteError(
                "UNSUPPORTED_LANGUAGE",
                f"Sarvam Saaras v4 does not support ASR for {src_meta.display_name}.",
                400,
            )
        norm_src = src_meta.canonical_code
        src_name = src_meta.display_name
        src_script = (
            src_meta.roman_script
            if raw_src.lower() in _ROMAN_ALIAS_SET
            else src_meta.native_script
        )

    raw_tgt = (target_language or "").strip()
    if not raw_tgt:
        if src_meta is None:
            raise ConversionRouteError(
                "TARGET_LANGUAGE_REQUIRED",
                "target_language is required when source_language is auto.",
                400,
            )
        tgt_meta = src_meta
    else:
        tgt_meta = resolve_language_metadata(raw_tgt)
        if tgt_meta is None:
            raise ConversionRouteError(
                "UNSUPPORTED_LANGUAGE",
                f"Unsupported target language '{raw_tgt}'. Supported languages: Telugu, Hindi, Tamil, Kannada, Malayalam, English.",
                400,
            )

    raw_script = (target_script or "").strip()
    if raw_script:
        mapped_script = _SCRIPT_ALIASES.get(raw_script.lower())
        if mapped_script is None:
            raise ConversionRouteError(
                "UNSUPPORTED_SCRIPT",
                f"Unsupported target script '{raw_script}'. Use Native or Roman (Latn).",
                400,
            )
        if mapped_script == "Native":
            resolved_script = (
                tgt_meta.roman_script
                if raw_tgt.lower() in _ROMAN_ALIAS_SET
                else tgt_meta.native_script
            )
        else:
            resolved_script = mapped_script
    else:
        resolved_script = (
            tgt_meta.roman_script
            if raw_tgt.lower() in _ROMAN_ALIAS_SET
            else tgt_meta.native_script
        )

    if resolved_script not in tgt_meta.supported_target_scripts:
        raise ConversionRouteError(
            "UNSUPPORTED_SCRIPT",
            f"Target script '{resolved_script}' is not supported for {tgt_meta.display_name} "
            f"(supported: {', '.join(sorted(tgt_meta.supported_target_scripts))}).",
            400,
        )

    target_is_roman = resolved_script == "Latn" and tgt_meta.native_script != "Latn"

    if processing_mode != "translate" and not target_is_roman:
        ops = ("asr",) if include_asr else ()
        return ConversionRoute(
            source_language=norm_src,
            target_language=tgt_meta.canonical_code,
            source_name=src_name,
            target_name=tgt_meta.display_name,
            source_script=src_script,
            target_script=resolved_script,
            target_is_roman=False,
            requires_translation=False,
            requires_transliteration=False,
            translation_target_language=None,
            transliteration_language=None,
            translation_provider=None,
            translation_model=None,
            translation_mode=None,
            operations=ops,
            rule="RULE_A_IDENTITY",
            provider_capable=True,
            estimated_api_operations=len(ops),
        )

    if norm_src == "auto":
        requires_translation = True
    else:
        cross_script_roman_to_native = (
            not include_asr
            and norm_src == tgt_meta.canonical_code
            and src_script == "Latn"
            and resolved_script == tgt_meta.native_script
            and tgt_meta.native_script != "Latn"
        )
        requires_translation = (norm_src != tgt_meta.canonical_code) or cross_script_roman_to_native

    already_in_target_roman = (
        not include_asr
        and norm_src == tgt_meta.canonical_code
        and src_script == "Latn"
        and target_is_roman
    )
    requires_transliteration = target_is_roman and not already_in_target_roman

    tx_provider: str | None = None
    tx_model: str | None = None
    tx_mode: str | None = None
    if requires_translation:
        tx_provider, tx_model, tx_mode = select_translation_provider(
            src_meta, tgt_meta, text_length=text_length
        )

    ops_list: list[str] = ["asr"] if include_asr else []
    if requires_translation:
        ops_list.append("translate")
    if requires_transliteration:
        ops_list.append("transliterate")

    if not requires_translation and not requires_transliteration:
        rule = "RULE_A_IDENTITY"
    elif not requires_translation and requires_transliteration:
        rule = "RULE_B_TRANSLITERATE"
    elif requires_translation and not requires_transliteration:
        rule = "RULE_C_TRANSLATE"
    else:
        rule = "RULE_D_TRANSLATE_AND_TRANSLITERATE"

    return ConversionRoute(
        source_language=norm_src,
        target_language=tgt_meta.canonical_code,
        source_name=src_name,
        target_name=tgt_meta.display_name,
        source_script=src_script,
        target_script=resolved_script,
        target_is_roman=target_is_roman,
        requires_translation=requires_translation,
        requires_transliteration=requires_transliteration,
        translation_target_language=tgt_meta.display_name if requires_translation else None,
        transliteration_language=tgt_meta.sarvam_code if requires_transliteration else None,
        translation_provider=tx_provider,
        translation_model=tx_model,
        translation_mode=tx_mode,
        operations=tuple(ops_list),
        rule=rule,
        provider_capable=True,
        estimated_api_operations=len(ops_list),
    )
