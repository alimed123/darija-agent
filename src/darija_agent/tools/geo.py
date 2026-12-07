"""Resolve a place name (Latin, Arabizi or Arabic script) to a wilaya or coordinates."""

from __future__ import annotations

import difflib
import re
from dataclasses import dataclass
from functools import cache

from darija_agent.data import Wilaya, load_wilayas
from darija_agent.lang.normalize import fold_latin, normalize
from darija_agent.tools.base import ToolContext, ToolError

GEOCODING_URL = "https://geocoding-api.open-meteo.com/v1/search"


@dataclass(frozen=True, slots=True)
class Place:
    name: str
    name_ar: str | None
    latitude: float
    longitude: float
    wilaya_code: int | None
    country: str = "Algeria"


def _key(text: str) -> str:
    text = normalize(text)
    text = re.sub(r"^(wilaya|wilayat|ولايه|ولاية)\s+(de\s+|d'|ta3\s+)?", "", text)
    text = fold_latin(text).replace("'", "").replace("-", " ")
    return re.sub(r"\s+", " ", text).strip()


@cache
def _index() -> dict[str, Wilaya]:
    table: dict[str, Wilaya] = {}
    for w in load_wilayas():
        names = {w.name, *w.aliases, w.name_ar}
        # Arabic names with and without the article: "الشلف" / "شلف"
        if w.name_ar.startswith("ال"):
            names.add(w.name_ar[2:])
        for n in names:
            table[_key(n)] = w
    return table


def find_wilaya(query: str | int) -> Wilaya | None:
    """Exact lookup by code ("16", 16, "07") or by name/alias in any script."""
    q = str(query).strip()
    if q.isdigit():
        code = int(q)
        return next((w for w in load_wilayas() if w.code == code), None)
    return _index().get(_key(q))


def fuzzy_wilayas(query: str, n: int = 3, cutoff: float = 0.72) -> list[Wilaya]:
    """Close matches for misspellings ("Tlemsene", "Costantine")."""
    keys = difflib.get_close_matches(_key(query), list(_index()), n=n * 3, cutoff=cutoff)
    seen: list[Wilaya] = []
    for k in keys:
        w = _index()[k]
        if w not in seen:
            seen.append(w)
    return seen[:n]


def from_wilaya(w: Wilaya) -> Place:
    return Place(w.name, w.name_ar, w.latitude, w.longitude, w.code)


async def resolve_place(query: str, ctx: ToolContext) -> Place:
    """Wilaya dataset first (offline), then fuzzy match, then Open-Meteo geocoding."""
    if not query.strip():
        raise ToolError("empty place name")
    w = find_wilaya(query)
    if w is None:
        close = fuzzy_wilayas(query, n=1)
        w = close[0] if close else None
    if w is not None:
        return from_wilaya(w)
    data = await ctx.http.get_json(
        GEOCODING_URL, {"name": query, "count": 1, "language": "fr", "format": "json"}
    )
    results = data.get("results") or []
    if not results:
        raise ToolError(f"unknown place: {query!r}")
    r = results[0]
    return Place(
        name=r.get("name", query),
        name_ar=None,
        latitude=float(r["latitude"]),
        longitude=float(r["longitude"]),
        wilaya_code=None,
        country=r.get("country", ""),
    )
