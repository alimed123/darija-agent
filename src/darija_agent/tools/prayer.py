"""Prayer times from the public Aladhan API (method 19 = Algerian Ministry of Religious Affairs)."""

from __future__ import annotations

from datetime import date
from typing import Any, ClassVar

from pydantic import BaseModel, Field, field_validator

from darija_agent.tools.base import Tool, ToolContext, ToolError
from darija_agent.tools.geo import resolve_place

ALADHAN_URL = "https://api.aladhan.com/v1/timings/{date}"
PRAYERS = ("Fajr", "Sunrise", "Dhuhr", "Asr", "Maghrib", "Isha")
ALGERIA_METHOD = 19


class PrayerArgs(BaseModel):
    city: str = Field(
        "Alger",
        description="City or wilaya, in any script (e.g. 'Oran', 'وهران', '9sentina'). "
        "Defaults to Algiers.",
    )
    date: str | None = Field(None, description="Gregorian date YYYY-MM-DD; default today.")

    @field_validator("date")
    @classmethod
    def _iso(cls, v: str | None) -> str | None:
        if v is not None:
            date.fromisoformat(v)
        return v


class PrayerTimesTool(Tool[PrayerArgs]):
    name: ClassVar[str] = "prayer_times"
    description: ClassVar[str] = (
        "Get the five daily prayer times (Fajr, Dhuhr, Asr, Maghrib, Isha, plus sunrise) "
        "for an Algerian city or wilaya on a date, using the official Algerian method."
    )
    Args = PrayerArgs

    async def run(self, args: PrayerArgs, ctx: ToolContext) -> dict[str, Any]:
        place = await resolve_place(args.city, ctx)
        day = date.fromisoformat(args.date) if args.date else ctx.today().date()
        data = await ctx.http.get_json(
            ALADHAN_URL.format(date=day.strftime("%d-%m-%Y")),
            {"latitude": place.latitude, "longitude": place.longitude, "method": ALGERIA_METHOD},
        )
        if data.get("code") != 200:
            raise ToolError(f"Aladhan error: {data.get('status', 'unknown')}")
        timings = data["data"]["timings"]
        hijri = data["data"]["date"]["hijri"]
        return {
            "city": place.name,
            "city_ar": place.name_ar,
            "date": day.isoformat(),
            "hijri_date": f"{hijri['day']} {hijri['month']['ar']} {hijri['year']}",
            "timings": {p: timings[p][:5] for p in PRAYERS},
            "method": "Algeria — Ministry of Religious Affairs (Aladhan method 19)",
            "source": "api.aladhan.com",
        }
