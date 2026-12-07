"""Orthographic normalization for Arabic-script and Latin-script (Arabizi/French) text.

Darija is written without a standard orthography, so the same word shows up with
different alef shapes, with or without diacritics, stretched with tatweel, or with
letters repeated for emphasis ("bzaaaaf"). Normalizing first makes matching,
lookup and evaluation robust to that variation.
"""

from __future__ import annotations

import re
import unicodedata

# Harakat, tanween, shadda, sukun, superscript alef, Quranic marks.
_DIACRITICS = re.compile(r"[\u0610-\u061A\u064B-\u065F\u0670\u06D6-\u06ED]")
_TATWEEL = "\u0640"
_ALEF_VARIANTS = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا"})
_YA_VARIANTS = str.maketrans({"ى": "ي", "ی": "ي", "ئ": "ي"})
_PERSIAN_FORMS = str.maketrans({"ک": "ك", "ڨ": "ق", "گ": "ق", "ڤ": "ف", "پ": "ب"})
_HAMZA_ON_WAW = str.maketrans({"ؤ": "و"})
_TA_MARBUTA = str.maketrans({"ة": "ه"})
_EASTERN_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
_ARABIC_PUNCT = str.maketrans({"،": ",", "؛": ";", "؟": "?"})
_REPEATS = re.compile(r"(\D)\1{2,}")
_SPACES = re.compile(r"\s+")


def strip_diacritics(text: str) -> str:
    """Remove Arabic diacritics (harakat, tanween, shadda, sukun...)."""
    return _DIACRITICS.sub("", text)


def strip_tatweel(text: str) -> str:
    """Remove the kashida/tatweel stretching character."""
    return text.replace(_TATWEEL, "")


def normalize_digits(text: str) -> str:
    """Map Arabic-Indic and Persian digits to ASCII digits."""
    return text.translate(_EASTERN_DIGITS)


def collapse_repeats(text: str) -> str:
    """Collapse runs of 3+ identical non-digit characters ("bzaaaaf" -> "bzaf")."""
    return _REPEATS.sub(r"\1", text)


def normalize_arabic(text: str, *, ta_marbuta: bool = True, hamza: bool = True) -> str:
    """Normalize Arabic-script text for matching.

    * strips diacritics and tatweel
    * unifies alef variants (أ إ آ ٱ -> ا) and ya variants (ى ی ئ -> ي)
    * maps Maghrebi/Persian letters used in Darija (ڨ گ -> ق, ڤ -> ف, پ -> ب)
    * optionally folds ta marbuta (ة -> ه) and hamza on waw (ؤ -> و)
    """
    text = strip_tatweel(strip_diacritics(text))
    text = text.translate(_ALEF_VARIANTS).translate(_YA_VARIANTS).translate(_PERSIAN_FORMS)
    if hamza:
        text = text.translate(_HAMZA_ON_WAW)
    if ta_marbuta:
        text = text.translate(_TA_MARBUTA)
    return text


def normalize(text: str, *, ta_marbuta: bool = True, keep_case: bool = False) -> str:
    """Full normalization used before matching/lookup.

    Arabizi digits (3, 7, 9...) are *letters*, so digits are kept as-is; only
    Arabic-Indic digits are mapped to ASCII.
    """
    text = unicodedata.normalize("NFKC", text)
    text = normalize_digits(text).translate(_ARABIC_PUNCT)
    text = normalize_arabic(text, ta_marbuta=ta_marbuta)
    if not keep_case:
        text = text.lower()
    text = collapse_repeats(text)
    return _SPACES.sub(" ", text).strip()


def fold_latin(text: str) -> str:
    """Lowercase and strip Latin accents (é -> e, ç -> c) for French/Arabizi matching."""
    decomposed = unicodedata.normalize("NFKD", text.lower())
    return "".join(c for c in decomposed if not unicodedata.combining(c) or _is_arabic(c))


def _is_arabic(ch: str) -> bool:
    return "\u0600" <= ch <= "\u06ff"
