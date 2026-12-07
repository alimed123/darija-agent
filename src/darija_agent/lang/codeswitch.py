"""Token-level language tagging and segmentation for code-switched Algerian speech.

A typical message mixes three or four codes in one sentence::

    "wesh khoya, la météo ta3 Oran demain c'est comment?"
     darija      french    darija      french

We tag every token as darija / msa / french / english / number / other and merge
runs into segments. The agent uses the mix to pick a reply register.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass
from enum import StrEnum

from darija_agent.lang.lexicon import DARIJA_ARABIC, DARIJA_LATIN, ENGLISH, FRENCH, MSA_ARABIC
from darija_agent.lang.normalize import fold_latin, normalize
from darija_agent.lang.script import ARABIC_CHAR, is_arabizi_token

_TOKEN = re.compile(r"[\w'’-]+", re.UNICODE)
_FRENCH_SHAPE = re.compile(r"[éèêàâçùûôîœ]|(tion|ment|eux|aux|oir|eur|ais|ait|ez)$")
_ARABIC_DARIJA_AFFIX = re.compile(r"^(ما.+ش|ن.+و|راه.+)$")


class Lang(StrEnum):
    DARIJA = "darija"
    MSA = "msa"
    ARABIC = "arabic"  # Arabic script, not attributable to Darija or MSA
    FRENCH = "french"
    ENGLISH = "english"
    NUMBER = "number"
    OTHER = "other"


@dataclass(frozen=True, slots=True)
class Segment:
    lang: Lang
    text: str


def tag_token(token: str) -> Lang:
    """Tag one token with its most likely language."""
    if token.isdigit():
        return Lang.NUMBER
    if ARABIC_CHAR.search(token):
        key = normalize(token)
        if key in DARIJA_ARABIC or (_ARABIC_DARIJA_AFFIX.match(key) and len(key) > 3):
            return Lang.DARIJA
        if key in MSA_ARABIC:
            return Lang.MSA
        return Lang.ARABIC
    folded = fold_latin(token)
    if is_arabizi_token(token) and folded not in FRENCH:
        return Lang.DARIJA
    if folded in FRENCH or _FRENCH_SHAPE.search(token.lower()):
        return Lang.FRENCH
    if folded in ENGLISH:
        return Lang.ENGLISH
    if folded in DARIJA_LATIN:
        return Lang.DARIJA
    return Lang.OTHER


def tag(text: str) -> list[tuple[str, Lang]]:
    """Tag every token of ``text``."""
    return [(tok, tag_token(tok)) for tok in _TOKEN.findall(text)]


def segment(text: str) -> list[Segment]:
    """Group consecutive tokens of the same language; OTHER/NUMBER join the neighbouring run."""
    filler = (Lang.OTHER, Lang.NUMBER)
    runs: list[tuple[Lang, list[str]]] = []
    for tok, lang in tag(text):
        if runs and (lang in filler or runs[-1][0] == lang):
            runs[-1][1].append(tok)
        elif runs and runs[-1][0] in filler:
            runs[-1] = (lang, [*runs[-1][1], tok])
        else:
            runs.append((lang, [tok]))
    return [Segment(lang, " ".join(toks)) for lang, toks in runs]


def language_mix(text: str) -> dict[Lang, float]:
    """Share of each language among language-bearing tokens (numbers/other excluded)."""
    counts = Counter(lang for _, lang in tag(text) if lang not in (Lang.OTHER, Lang.NUMBER))
    total = sum(counts.values())
    return {lang: n / total for lang, n in counts.most_common()} if total else {}


def dominant_language(text: str) -> Lang:
    """Most frequent language; ambiguous Arabic script resolves to Darija unless MSA dominates."""
    mix = language_mix(text)
    if not mix:
        return Lang.OTHER
    if Lang.MSA in mix and Lang.DARIJA not in mix and Lang.ARABIC in mix:
        return Lang.MSA  # Arabic script with MSA markers and no Darija markers
    if Lang.DARIJA in mix and (Lang.ARABIC in mix or Lang.MSA in mix):
        darija_like = mix.get(Lang.DARIJA, 0) + mix.get(Lang.ARABIC, 0)
        if darija_like >= mix.get(Lang.MSA, 0):
            return Lang.DARIJA
    best = max(mix, key=lambda k: mix[k])
    return Lang.DARIJA if best is Lang.ARABIC and Lang.MSA not in mix else best


def is_code_switched(text: str) -> bool:
    """True when at least two of {Darija/Arabic, MSA, French, English} appear."""
    families = {
        "ar_dialect" if lang in (Lang.DARIJA, Lang.ARABIC) else lang.value
        for lang in language_mix(text)
    }
    return len(families) >= 2
