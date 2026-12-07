"""Bundled offline datasets (wilayas, FX fallback rates)."""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import cache
from importlib.resources import files
from typing import Any


@dataclass(frozen=True, slots=True)
class Wilaya:
    code: int
    name: str
    name_ar: str
    latitude: float
    longitude: float
    aliases: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "code_str": f"{self.code:02d}",
            "name": self.name,
            "name_ar": self.name_ar,
            "latitude": self.latitude,
            "longitude": self.longitude,
        }


def _load(name: str) -> Any:
    return json.loads(files("darija_agent.data").joinpath(name).read_text(encoding="utf-8"))


@cache
def load_wilayas() -> tuple[Wilaya, ...]:
    raw = _load("wilayas.json")["wilayas"]
    return tuple(
        Wilaya(
            code=w["code"],
            name=w["name"],
            name_ar=w["name_ar"],
            latitude=w["latitude"],
            longitude=w["longitude"],
            aliases=tuple(w["aliases"]),
        )
        for w in raw
    )


@cache
def load_fx_fallback() -> dict[str, Any]:
    data: dict[str, Any] = _load("fx_fallback.json")
    return data
