"""Rule-based intent parser used by the deterministic mock provider.

This is *not* the product's intelligence (that's the LLM); it exists so the full
agent loop - tool selection, argument passing, memory, tracing, script-matching -
can be exercised offline and in CI with byte-for-byte reproducible output.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from darija_agent.lang.normalize import fold_latin, normalize
from darija_agent.lang.script import Script, detect_script
from darija_agent.lang.transliterate import transliterate
from darija_agent.tools.geo import find_wilaya

PRAYER_NAMES: dict[str, str] = {
    # Arabic (normalized)
    "الفجر": "Fajr",
    "فجر": "Fajr",
    "الصبح": "Fajr",
    "الشروق": "Sunrise",
    "الظهر": "Dhuhr",
    "ظهر": "Dhuhr",
    "العصر": "Asr",
    "عصر": "Asr",
    "المغرب": "Maghrib",
    "مغرب": "Maghrib",
    "العشاء": "Isha",
    "عشاء": "Isha",
    "لعشا": "Isha",
    "العشا": "Isha",
    # Latin / Arabizi (folded)
    "fajr": "Fajr",
    "fjer": "Fajr",
    "lfjer": "Fajr",
    "sobh": "Fajr",
    "dhuhr": "Dhuhr",
    "dhohr": "Dhuhr",
    "dohr": "Dhuhr",
    "ldhohr": "Dhuhr",
    "zohr": "Dhuhr",
    "asr": "Asr",
    "3asr": "Asr",
    "l3asr": "Asr",
    "maghrib": "Maghrib",
    "maghreb": "Maghrib",
    "mghreb": "Maghrib",
    "lmghreb": "Maghrib",
    "lmaghreb": "Maghrib",
    "isha": "Isha",
    "3cha": "Isha",
    "l3cha": "Isha",
    "icha": "Isha",
}
PRAYER_WORDS = {
    "صلاه",
    "الصلاه",
    "اذان",
    "الاذان",
    "مواقيت",
    "اوقات",
    "وقت",
    "صلاة",
    "priere",
    "prieres",
    "salat",
    "sla",
    "salah",
    "prayer",
    "prayers",
    "adhan",
    "adan",
    "aden",
    "ladan",
    "namaz",
}
WEATHER_WORDS = {
    "طقس",
    "الطقس",
    "الجو",
    "جو",
    "سخانه",
    "برد",
    "البرد",
    "شتا",
    "الشتا",
    "مطر",
    "حراره",
    "الحراره",
    "meteo",
    "weather",
    "temps",
    "chaud",
    "froid",
    "pluie",
    "jaw",
    "ljaw",
    "ta9s",
    "taqs",
    "s5ana",
    "skhana",
    "bard",
    "chta",
    "lchta",
    "temperature",
    "forecast",
    "rain",
    "hot",
    "cold",
    "sunny",
    "raining",
    "ychti",
    "yechti",
    "يشتي",
    "snow",
    "neige",
}
CURRENCY_WORDS = {
    "صرف",
    "الصرف",
    "دينار",
    "اورو",
    "يورو",
    "الاورو",
    "دولار",
    "الدولار",
    "دوفيز",
    "الدوفيز",
    "euro",
    "euros",
    "eur",
    "dollar",
    "dollars",
    "usd",
    "dinar",
    "dinars",
    "dzd",
    "change",
    "taux",
    "sarf",
    "srf",
    "esserf",
    "exchange",
    "convert",
    "convertir",
    "devise",
    "devises",
    "ldoviz",
    "doviz",
    "l2euro",
    "ldollar",
    "gbp",
    "livre",
    "pound",
    "riyal",
    "ريال",
}
WILAYA_WORDS = {
    "ولايه",
    "الولايه",
    "wilaya",
    "wlaya",
    "lwilaya",
    "matricule",
    "province",
    "ماتريكول",
}
DATE_WORDS = {
    "تاريخ",
    "التاريخ",
    "الهجري",
    "هجري",
    "الميلادي",
    "date",
    "hijri",
    "hegire",
    "hegirien",
    "tarikh",
    "tari5",
    "lhijri",
    "calendrier",
    "nhar",
}
DATE_PHRASES = ("quel jour", "what day", "today's date", "من نهار", "men nhar", "chhal fel chhar")
GREETINGS = {
    "salam",
    "slm",
    "سلام",
    "السلام",
    "bonjour",
    "bonsoir",
    "salut",
    "hello",
    "hi",
    "hey",
    "wesh",
    "واش",
    "مرحبا",
    "marhba",
    "mer7ba",
    "ahlan",
    "اهلا",
    "صباح",
    "sbah",
    "sba7",
}
THANKS = {
    "sahit",
    "sa7it",
    "saha",
    "sa7a",
    "merci",
    "thanks",
    "thank",
    "شكرا",
    "يعطيك",
    "y3tik",
    "ya3tik",
    "صحيت",
    "بارك",
}
TOMORROW = {"ghodwa", "ghedwa", "غدوه", "غدا", "demain", "tomorrow"}
CURRENCY_TOKENS: dict[str, str] = {
    "euro": "EUR",
    "euros": "EUR",
    "eur": "EUR",
    "€": "EUR",
    "اورو": "EUR",
    "يورو": "EUR",
    "الاورو": "EUR",
    "l2euro": "EUR",
    "dollar": "USD",
    "dollars": "USD",
    "usd": "USD",
    "$": "USD",
    "دولار": "USD",
    "الدولار": "USD",
    "ldollar": "USD",
    "dinar": "DZD",
    "dinars": "DZD",
    "da": "DZD",
    "dzd": "DZD",
    "دينار": "DZD",
    "دج": "DZD",
    "livre": "GBP",
    "livres": "GBP",
    "pound": "GBP",
    "pounds": "GBP",
    "gbp": "GBP",
    "riyal": "SAR",
    "ريال": "SAR",
    "dirham": "AED",
    "درهم": "AED",
    "tnd": "TND",
    "mad": "MAD",
    "cad": "CAD",
}
_TOKEN = re.compile(r"[\w'’€$]+", re.UNICODE)
_NUMBER = re.compile(r"(?<![\w.])\d+(?:[.,]\d+)?(?![\w.])")
_ISO_DATE = re.compile(r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b")
_DMY_DATE = re.compile(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b")
_WORD_OPS = [
    (r"\b(fois|times|drab|ضرب|في)\b", "*"),
    (r"\b(plus|zid|زايد|و)\b(?=\s*\d)", "+"),
    (r"\b(moins|minus|na9es|ناقص)\b", "-"),
    (r"\b(divise par|divided by|9assem 3la|قسم على)\b", "/"),
]
_EXPR = re.compile(
    r"\(?\s*-?\d+(?:[.,]\d+)?%?\s*\)?(?:\s*[-+*/x×÷^]\s*\(?\s*-?\d+(?:[.,]\d+)?%?\s*\)?)+"
)


@dataclass
class Parsed:
    """Everything the mock extracted from one user message."""

    intent: str | None
    args: dict[str, Any] = field(default_factory=dict)
    prayer: str | None = None
    tomorrow: bool = False
    smalltalk: str | None = None  # "greeting" | "thanks"
    city: str | None = None


def _views(text: str) -> tuple[list[str], str]:
    """Token list over both the original and the Arabic-script view, plus the joined text."""
    norm = normalize(text)
    info = detect_script(text)
    tokens = [_strip_elision(fold_latin(t)) for t in _TOKEN.findall(norm)]
    if info.script is Script.ARABIZI:
        arabic = normalize(transliterate(text, keep_foreign=False))
        tokens += _TOKEN.findall(arabic)
    joined = " ".join(tokens)
    return tokens, joined


def _strip_elision(token: str) -> str:
    """French/Arabizi elision: "l'euro" -> "euro", "d'Oran" -> "oran"."""
    return re.sub(r"^(?:l|d|qu)['’]", "", token)


def find_city(text: str) -> str | None:
    """First wilaya mentioned in any script (n-grams up to 4 tokens, Arabic clitics stripped)."""
    raw = [t for t in _TOKEN.findall(normalize(text)) if not t.isdigit()]
    for size in (4, 3, 2, 1):
        for i in range(len(raw) - size + 1):
            cand = " ".join(raw[i : i + size])
            variants = [cand]
            if size == 1 and len(cand) > 3:
                variants += [cand[1:]] if cand[0] in "فبلو" else []
            for v in variants:
                if len(v) < 3:
                    continue
                w = find_wilaya(v)
                if w is not None:
                    return w.name
    return None


def find_wilaya_code(text: str) -> int | None:
    for m in _NUMBER.finditer(text):
        value = m.group().replace(",", ".")
        if value.isdigit() and 1 <= int(value) <= 58:
            return int(value)
    return None


def find_expression(text: str) -> str | None:
    t = fold_latin(normalize(text))
    for pattern, op in _WORD_OPS:
        t = re.sub(pattern, f" {op} ", t)
    m = _EXPR.search(t)
    if not m:
        return None
    expr = re.sub(r"\s+", "", m.group()).replace("x", "*").replace("×", "*").replace("÷", "/")
    return expr


def find_currency_args(text: str, tokens: list[str]) -> dict[str, Any]:
    raw_tokens = [_strip_elision(fold_latin(t)) for t in _TOKEN.findall(normalize(text))]
    for sym in ("€", "$"):
        if sym in text:
            raw_tokens.append(sym)
    codes: list[str] = []
    for t in raw_tokens + tokens:
        code = CURRENCY_TOKENS.get(t)
        if code and code not in codes:
            codes.append(code)
    amount: float = 1.0
    num = _NUMBER.search(text)
    if num:
        amount = float(num.group().replace(",", "."))
    foreign = [c for c in codes if c != "DZD"]
    if not foreign:
        return {"amount": amount, "from_currency": "EUR", "to_currency": "DZD"}
    if len(foreign) >= 2:
        return {"amount": amount, "from_currency": foreign[0], "to_currency": foreign[1]}
    f = foreign[0]
    if codes and codes[0] == "DZD":
        return {"amount": amount, "from_currency": "DZD", "to_currency": f}
    return {"amount": amount, "from_currency": f, "to_currency": "DZD"}


def find_date_args(text: str) -> dict[str, Any]:
    m = _ISO_DATE.search(text)
    if m:
        y, mo, d = (int(g) for g in m.groups())
    else:
        m2 = _DMY_DATE.search(text)
        if not m2:
            return {}
        d, mo, y = (int(g) for g in m2.groups())
    iso = f"{y:04d}-{mo:02d}-{d:02d}"
    return {"date": iso, "calendar": "hijri" if y < 1700 else "gregorian"}


def parse(text: str) -> Parsed:
    tokens, joined = _views(text)
    words = set(tokens)
    lowered = fold_latin(normalize(text))
    city = find_city(text)
    prayer = next((PRAYER_NAMES[t] for t in tokens if t in PRAYER_NAMES), None)
    tomorrow = bool(words & TOMORROW)

    has_date = bool(_ISO_DATE.search(text) or _DMY_DATE.search(text))
    expr = None if has_date else find_expression(text)
    has_currency = bool(words & CURRENCY_WORDS) or "€" in text or "$" in text
    if expr and not has_currency:
        return Parsed("calculator", {"expression": expr})
    if words & PRAYER_WORDS or (prayer and prayer != "Asr") or (prayer and "وقتاش" in words):
        args: dict[str, Any] = {"city": city or "Alger"}
        return Parsed("prayer_times", args, prayer=prayer, city=city)
    if words & WEATHER_WORDS:
        return Parsed(
            "weather",
            {"city": city or "Alger", "days": 2 if tomorrow else 1},
            tomorrow=tomorrow,
            city=city,
        )
    is_date = bool(words & DATE_WORDS) or any(p in lowered or p in joined for p in DATE_PHRASES)
    if has_date and is_date:
        return Parsed("date_info", find_date_args(text))
    if has_currency:
        return Parsed("convert_currency", find_currency_args(text, tokens))
    if is_date:
        return Parsed("date_info", find_date_args(text))
    if words & WILAYA_WORDS or "code" in words:
        code = find_wilaya_code(text)
        query = str(code) if code is not None else (city or text)
        return Parsed("wilaya_lookup", {"query": query}, city=city)
    if words & THANKS:
        return Parsed(None, smalltalk="thanks", city=city)
    if words & GREETINGS:
        return Parsed(None, smalltalk="greeting", city=city)
    return Parsed(None, city=city, tomorrow=tomorrow)
