"""Script detection: Arabic script vs Arabizi (Darija in Latin letters + digits) vs Latin.

Arabizi uses digits for Arabic sounds that have no Latin letter:

    2 = ء (hamza)   3 = ع (ayn)    5 = خ (kha)    6 = ط (ta)
    7 = ح (ha)      8 = غ (ghayn)  9 = ق (qaf)

A Latin-script message is classified as Arabizi when it contains those
"digit-letters" inside words or enough known Darija words; otherwise it is plain
Latin (usually French or English).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import StrEnum

from darija_agent.lang.lexicon import DARIJA_LATIN, ENGLISH, FRENCH
from darija_agent.lang.normalize import fold_latin, normalize

ARABIC_CHAR = re.compile(r"[\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF\uFB50-\uFDFF\uFE70-\uFEFF]")
LATIN_CHAR = re.compile(r"[A-Za-zÀ-ÖØ-öø-ÿ]")
# A Latin word containing an Arabizi digit-letter next to a letter: "3andi", "sa7a", "wa9t".
ARABIZI_TOKEN = re.compile(r"^(?=.*[a-z])(?=.*[235679])[a-z235679']+$")
TOKEN = re.compile(r"[\w'’]+", re.UNICODE)


class Script(StrEnum):
    ARABIC = "arabic"
    ARABIZI = "arabizi"
    LATIN = "latin"
    UNKNOWN = "unknown"


@dataclass(frozen=True, slots=True)
class ScriptInfo:
    """Result of :func:`detect_script`."""

    script: Script
    arabic_ratio: float
    latin_ratio: float
    arabizi_tokens: int
    darija_latin_tokens: int
    mixed: bool

    @property
    def is_rtl(self) -> bool:
        return self.script is Script.ARABIC


def is_arabizi_token(token: str) -> bool:
    """True if a single token looks like Arabizi (letters with digit-letters, or known word)."""
    t = fold_latin(token).strip("'’")
    if not t or not LATIN_CHAR.search(t):
        return False
    if ARABIZI_TOKEN.match(t) and not _looks_like_unit(t):
        return True
    return t in DARIJA_LATIN


# One-letter Darija clitics written as separate words in Arabizi: w (and), f (in), b (with)...
_DARIJA_PARTICLES = frozenset({"w", "f", "b", "l", "fi", "ki", "ida", "ila", "ana"})

_UNIT = re.compile(r"^\d+(h|mn|min|km|kg|g|da|dzd|eur|usd|k|m|am|pm|st|nd|rd|th|e|er|eme)$")


def _looks_like_unit(t: str) -> bool:
    """Exclude things like '10h', '5km', '3g' that contain digits but are not Arabizi."""
    return bool(_UNIT.match(t)) or bool(re.fullmatch(r"[a-z]?\d+[a-z]?", t) and len(t) <= 3)


def detect_script(text: str) -> ScriptInfo:
    """Classify the dominant writing system of ``text``."""
    arabic = len(ARABIC_CHAR.findall(text))
    latin = len(LATIN_CHAR.findall(text))
    total = arabic + latin
    if total == 0:
        return ScriptInfo(Script.UNKNOWN, 0.0, 0.0, 0, 0, False)

    tokens = [t for t in TOKEN.findall(normalize(text)) if LATIN_CHAR.search(t)]
    arabizi_digit = sum(
        1 for t in tokens if ARABIZI_TOKEN.match(fold_latin(t)) and not _looks_like_unit(t)
    )
    darija_words = sum(1 for t in tokens if fold_latin(t) in DARIJA_LATIN)
    foreign_words = sum(1 for t in tokens if fold_latin(t) in FRENCH or fold_latin(t) in ENGLISH)

    particles = sum(1 for t in tokens if fold_latin(t) in _DARIJA_PARTICLES)
    if darija_words == 0 and foreign_words == 0 and particles:
        darija_words = particles  # "w f Annaba?" - bare Darija particles, no French/English

    ar_ratio, la_ratio = arabic / total, latin / total
    mixed = ar_ratio > 0.15 and la_ratio > 0.15

    if ar_ratio >= 0.5:
        script = Script.ARABIC
    elif arabizi_digit > 0 or (darija_words > 0 and darija_words >= foreign_words * 0.5):
        script = Script.ARABIZI
    else:
        script = Script.LATIN
    return ScriptInfo(script, ar_ratio, la_ratio, arabizi_digit, darija_words, mixed)
