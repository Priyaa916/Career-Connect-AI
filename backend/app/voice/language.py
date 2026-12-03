"""Bilingual language detection and BCP-47 mapping for English, Hindi, and Hinglish."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional

_DEVANAGARI_RE = re.compile(r"[\u0900-\u097F]")
_LATIN_WORD_RE = re.compile(r"[a-zA-Z]+")

# Common Romanized Hindi words frequently spoken in Hinglish
_HINGLISH_MARKERS = {
    "kya", "hai", "hain", "mujhe", "mera", "meri", "mere", "kaise", "kaun",
    "kab", "kahan", "chahiye", "karna", "karo", "karen", "batao", "bataiye",
    "nahi", "haan", "accha", "kitna", "kitni", "ke", "liye", "mein", "aur",
    "kripya", "samjhao", "samjhaiye", "aap", "tum", "hum", "humko", "tayaari",
    "taiyari", "naukri", "sawal", "jawab", "abhi", "bhi", "se", "ko", "par",
}


@dataclass(frozen=True)
class LanguageResolution:
    """Resolved language label, BCP-47 code for Sarvam TTS, and detection source."""

    label: str  # "English" | "Hindi" | "Hinglish"
    bcp47_code: str  # "en-IN" | "hi-IN"
    source: str  # "hint" | "script_detection" | "sarvam_stt" | "default"


def normalize_language_hint(hint: Optional[str]) -> Optional[str]:
    """Normalize user-supplied hint to English, Hindi, Hinglish, or None for auto."""
    if not hint:
        return None
    cleaned = hint.strip().lower()
    if cleaned in {"auto", "unknown", ""}:
        return None
    if cleaned in {"en", "en-in", "english"}:
        return "English"
    if cleaned in {"hi", "hi-in", "hindi"}:
        return "Hindi"
    if cleaned in {"hinglish", "codemix", "hi-en"}:
        return "Hinglish"
    return None


def label_to_bcp47(label: str) -> str:
    """Map CareerConnect language label to Sarvam BCP-47 code."""
    if label.lower() in {"hindi", "hinglish"}:
        return "hi-IN"
    return "en-IN"


def detect_language(
    transcript: str,
    sarvam_language_code: Optional[str] = None,
    language_hint: Optional[str] = None,
) -> LanguageResolution:
    """Detect whether text is English, Hindi, or Hinglish and choose TTS language code."""
    hinted = normalize_language_hint(language_hint)
    if hinted:
        return LanguageResolution(label=hinted, bcp47_code=label_to_bcp47(hinted), source="hint")

    text = (transcript or "").strip()
    has_devanagari = bool(_DEVANAGARI_RE.search(text))
    latin_words = [w.lower() for w in _LATIN_WORD_RE.findall(text)]

    if has_devanagari:
        # Mixed Devanagari + multiple English technical words -> Hinglish
        if len(latin_words) >= 2:
            return LanguageResolution(label="Hinglish", bcp47_code="hi-IN", source="script_detection")
        return LanguageResolution(label="Hindi", bcp47_code="hi-IN", source="script_detection")

    # Pure Latin script: check Romanized Hindi markers for Hinglish
    hinglish_hits = sum(1 for w in latin_words if w in _HINGLISH_MARKERS)
    if hinglish_hits >= 2 or (hinglish_hits >= 1 and len(latin_words) <= 6):
        return LanguageResolution(label="Hinglish", bcp47_code="hi-IN", source="script_detection")

    if sarvam_language_code:
        code_lower = sarvam_language_code.strip().lower()
        if code_lower.startswith("hi"):
            label = "Hinglish" if len(latin_words) >= 3 else "Hindi"
            return LanguageResolution(label=label, bcp47_code="hi-IN", source="sarvam_stt")
        if code_lower.startswith("en"):
            return LanguageResolution(label="English", bcp47_code="en-IN", source="sarvam_stt")

    return LanguageResolution(label="English", bcp47_code="en-IN", source="default")
