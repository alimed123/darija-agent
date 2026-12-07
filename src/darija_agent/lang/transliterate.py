"""Arabizi <-> Arabic-script transliteration for Algerian Darija.

Arabizi has no standard spelling, so this is a pragmatic two-tier approach:

1. **Lexicon** – frequent Darija words map to their conventional Arabic spelling
   (``kifach`` -> ``كيفاش``, ``chhal`` -> ``شحال``).
2. **Rules** – everything else goes through greedy digraph/letter rules with a few
   vowel heuristics (short vowels in closed syllables are dropped, as Darija
   writers do).

French words inside an Arabizi sentence are kept in Latin script by default,
because that is how code-switched Darija is actually written.
"""

from __future__ import annotations

import re
from functools import cache

from darija_agent.data import load_wilayas
from darija_agent.lang.codeswitch import Lang, tag_token
from darija_agent.lang.lexicon import ARABIZI_TO_ARABIC
from darija_agent.lang.normalize import collapse_repeats, fold_latin, normalize_arabic

_DIGRAPHS: dict[str, str] = {
    "ch": "ش",
    "sh": "ش",
    "kh": "خ",
    "gh": "غ",
    "dj": "ج",
    "th": "ث",
    "dh": "ذ",
    "ou": "و",
    "oo": "و",
    "ee": "ي",
    "aa": "ا",
    "ii": "ي",
}
_LETTERS: dict[str, str] = {
    "b": "ب",
    "t": "ت",
    "j": "ج",
    "d": "د",
    "r": "ر",
    "z": "ز",
    "s": "س",
    "f": "ف",
    "q": "ق",
    "k": "ك",
    "l": "ل",
    "m": "م",
    "n": "ن",
    "h": "ه",
    "w": "و",
    "y": "ي",
    "g": "ڨ",
    "v": "ڤ",
    "p": "ب",
    "x": "كس",
    "c": "ك",
    "2": "ء",
    "3": "ع",
    "5": "خ",
    "6": "ط",
    "7": "ح",
    "8": "غ",
    "9": "ق",
    "i": "ي",
    "o": "و",
    "u": "و",
}
_CONSONANTS = set("bcdfghjklmnpqrstvwxyz235679")
_WORD = re.compile(r"[A-Za-zÀ-ÿ0-9'’]+(?:-[A-Za-zÀ-ÿ]+)*|[^A-Za-zÀ-ÿ0-9'’]+")

# Arabic -> Arabizi (for replying in the user's script).
_AR_TO_LATIN: dict[str, str] = {
    "ا": "a",
    "أ": "a",
    "إ": "i",
    "آ": "a",
    "ٱ": "a",
    "ب": "b",
    "ت": "t",
    "ث": "th",
    "ج": "j",
    "ح": "7",
    "خ": "kh",
    "د": "d",
    "ذ": "dh",
    "ر": "r",
    "ز": "z",
    "س": "s",
    "ش": "ch",
    "ص": "s",
    "ض": "d",
    "ط": "t",
    "ظ": "dh",
    "ع": "3",
    "غ": "gh",
    "ف": "f",
    "ق": "9",
    "ڨ": "g",
    "ك": "k",
    "ل": "l",
    "م": "m",
    "ن": "n",
    "ه": "h",
    "ة": "a",
    "و": "ou",
    "ي": "i",
    "ى": "a",
    "ء": "2",
    "ؤ": "2",
    "ئ": "2",
    "ڤ": "v",
    "پ": "p",
    "،": ",",
    "؟": "?",
    "؛": ";",
}
_ARABIC_TO_ARABIZI: dict[str, str] = {}
for _latin, _arabic in ARABIZI_TO_ARABIC.items():
    _ARABIC_TO_ARABIZI.setdefault(normalize_arabic(_arabic), _latin)


@cache
def _places() -> dict[str, str]:
    """Latin place names and aliases (folded) -> Arabic spelling, from the wilaya dataset."""
    table: dict[str, str] = {}
    for w in load_wilayas():
        for name in (w.name, *w.aliases):
            table[fold_latin(name).replace("'", "")] = w.name_ar
    return table


@cache
def _multiword_places() -> tuple[tuple[re.Pattern[str], str], ...]:
    names: dict[str, str] = {}
    for w in load_wilayas():
        for name in (w.name, *w.aliases):
            if " " in name:
                names[name] = w.name_ar
    ordered = sorted(names.items(), key=lambda kv: -len(kv[0]))
    return tuple(
        (re.compile(r"\b" + r"\s+".join(map(re.escape, n.split())) + r"\b", re.I), ar)
        for n, ar in ordered
    )


_ARTICLE = re.compile(r"\b[eE]l\s+(?=[A-Za-z0-9])")


def _is_foreign(word: str) -> bool:
    """French/English word (or hyphenated compound like 'rendez-vous', 'fait-il')."""
    if fold_latin(word) in _places():
        return False
    parts = [p for p in word.split("-") if p]
    return bool(parts) and all(tag_token(p) in (Lang.FRENCH, Lang.ENGLISH) for p in parts)


def transliterate_word(word: str) -> str:
    """Transliterate a single Arabizi word to Arabic script."""
    w = collapse_repeats(fold_latin(word)).replace("’", "'").strip("'")
    if not w:
        return word
    if w in ARABIZI_TO_ARABIC:
        return ARABIZI_TO_ARABIC[w]
    if w.replace("'", "") in _places():
        return _places()[w.replace("'", "")]
    # Definite article glued to a lexicon word: "lkhir", "el3id"
    for prefix in ("el", "l"):
        rest = w[len(prefix) :]
        if w.startswith(prefix) and len(rest) >= 2 and rest in ARABIZI_TO_ARABIC:
            return "ال" + ARABIZI_TO_ARABIC[rest]
    if w.isdigit():
        return w
    return _rules(w)


def _rules(w: str) -> str:
    out: list[str] = []
    i, n = 0, len(w)
    while i < n:
        pair = w[i : i + 2]
        if pair in _DIGRAPHS:
            out.append(_DIGRAPHS[pair])
            i += 2
            continue
        ch = w[i]
        if ch in ("a", "e"):
            # Word-initial vowels become alef; 'e' and 'a' in closed syllables are
            # short vowels and are dropped, as Darija writers do.
            if i == 0 or (ch == "a" and not _closed_syllable(w, i)):
                out.append("ا")
        elif ch in ("o", "u") and 0 < i < n - 1 and _closed_syllable(w, i):
            pass  # short /u/ in a closed syllable: "5obz" -> خبز
        elif ch in _LETTERS:
            out.append(_LETTERS[ch])
        elif ch == "'":
            pass
        else:
            out.append(ch)
        i += 1
    # Collapse doubled letters produced by gemination ("yemma" -> "يما").
    result: list[str] = []
    for letter in out:
        if result and result[-1] == letter and letter not in "وي":
            continue
        result.append(letter)
    return "".join(result)


def _closed_syllable(w: str, i: int) -> bool:
    """True when the vowel at ``i`` is followed by two consonants (or a digraph + consonant)."""
    rest = w[i + 1 :]
    if len(rest) >= 2 and rest[:2] in _DIGRAPHS and rest[:2][0] in _CONSONANTS:
        rest = "x" + rest[2:]
    return len(rest) >= 2 and rest[0] in _CONSONANTS and rest[1] in _CONSONANTS


def transliterate(text: str, *, keep_foreign: bool = True) -> str:
    """Convert Arabizi text to Arabic script.

    ``keep_foreign`` keeps recognised French/English words in Latin script
    (code-switching), which is how Algerians actually write mixed sentences.
    """
    for pattern, arabic in _multiword_places():
        text = pattern.sub(arabic, text)
    text = _ARTICLE.sub("l", text)  # "el jaw" -> "ljaw" -> الجو
    parts: list[str] = []
    last_arabic = False
    for piece in _WORD.findall(text):
        if not re.match(r"[A-Za-zÀ-ÿ0-9]", piece):
            if re.search(r"[\u0600-\u06FF]", piece):
                last_arabic = True
            if last_arabic:
                piece = piece.replace("?", "؟").replace(",", "،").replace(";", "؛")
            parts.append(piece)
        elif keep_foreign and _is_foreign(piece):
            parts.append(piece)
            last_arabic = False
        else:
            parts.append(transliterate_word(piece))
            last_arabic = not piece.isdigit()
    return "".join(parts)


def to_arabizi(text: str) -> str:
    """Best-effort Arabic-script -> Arabizi conversion (used to answer in the user's script)."""
    parts: list[str] = []
    for piece in re.findall(r"[\u0600-\u06FF]+|[^\u0600-\u06FF]+", text):
        if not re.match(r"[\u0600-\u06FF]", piece):
            parts.append(piece)
            continue
        key = normalize_arabic(piece)
        if key in _ARABIC_TO_ARABIZI:
            parts.append(_ARABIC_TO_ARABIZI[key])
            continue
        parts.append(_letters_to_latin(piece))
    return "".join(parts)


def _letters_to_latin(word: str) -> str:
    out: list[str] = []
    stripped = normalize_arabic(word, ta_marbuta=False, hamza=False)
    for idx, ch in enumerate(stripped):
        latin = _AR_TO_LATIN.get(ch, ch)
        if ch == "و" and (idx == 0 or (idx + 1 < len(stripped) and stripped[idx + 1] in "اوي")):
            latin = "w"
        elif ch == "ي" and (idx == 0 or (idx + 1 < len(stripped) and stripped[idx + 1] in "اوي")):
            latin = "y"
        elif ch == "ا" and idx == 0 and stripped.startswith("ال"):
            latin = "e"
        out.append(latin)
    return "".join(out)
