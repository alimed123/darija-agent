"""Current weather and short forecast from Open-Meteo (free, no key)."""

from __future__ import annotations

from typing import Any, ClassVar

from pydantic import BaseModel, Field

from darija_agent.tools.base import Tool, ToolContext
from darija_agent.tools.geo import resolve_place

FORECAST_URL = "https://api.open-meteo.com/v1/forecast"

# WMO weather codes -> (english, french, darija in Arabic script, darija in Arabizi)
WMO: dict[int, tuple[str, str, str, str]] = {
    0: ("clear sky", "ciel dégagé", "صحو", "sa7wa"),
    1: ("mainly clear", "plutôt dégagé", "صحو شوية", "sa7wa chwiya"),
    2: ("partly cloudy", "partiellement nuageux", "شوية سحاب", "chwiya s7ab"),
    3: ("overcast", "couvert", "مغيّم", "mghayma"),
    45: ("fog", "brouillard", "ضباب", "dbab"),
    48: ("rime fog", "brouillard givrant", "ضباب وجليد", "dbab w jlid"),
    51: ("light drizzle", "bruine légère", "رشّة خفيفة", "rach khfif"),
    53: ("drizzle", "bruine", "رشّة", "rach"),
    55: ("dense drizzle", "bruine dense", "رشّة قوية", "rach 9wi"),
    61: ("light rain", "pluie faible", "شتا خفيفة", "chta khfifa"),
    63: ("rain", "pluie", "شتا", "chta"),
    65: ("heavy rain", "forte pluie", "شتا قوية", "chta 9wiya"),
    71: ("light snow", "neige faible", "ثلج خفيف", "thelj khfif"),
    73: ("snow", "neige", "ثلج", "thelj"),
    75: ("heavy snow", "forte neige", "ثلج بزاف", "thelj bezaf"),
    80: ("rain showers", "averses", "زخات شتا", "zakhat chta"),
    81: ("rain showers", "averses", "زخات شتا", "zakhat chta"),
    82: ("violent showers", "fortes averses", "زخات قوية", "zakhat 9wiya"),
    95: ("thunderstorm", "orage", "رعد وبرق", "ra3d w bra9"),
    96: ("thunderstorm with hail", "orage avec grêle", "رعد وتبروري", "ra3d w tbrouri"),
    99: ("thunderstorm with hail", "orage avec grêle", "رعد وتبروري", "ra3d w tbrouri"),
}


def describe(code: int) -> dict[str, str]:
    en, fr, ar, arabizi = WMO.get(code, ("unknown", "inconnu", "ما نعرفش", "ma n3refch"))
    return {"en": en, "fr": fr, "ar": ar, "arabizi": arabizi}


class WeatherArgs(BaseModel):
    city: str = Field("Alger", description="City or wilaya in any script. Defaults to Algiers.")
    days: int = Field(1, ge=1, le=7, description="Number of forecast days (1-7).")


class WeatherTool(Tool[WeatherArgs]):
    name: ClassVar[str] = "weather"
    description: ClassVar[str] = (
        "Current weather and daily forecast (temperature, conditions, rain chance, wind) "
        "for a city or Algerian wilaya."
    )
    Args = WeatherArgs

    async def run(self, args: WeatherArgs, ctx: ToolContext) -> dict[str, Any]:
        place = await resolve_place(args.city, ctx)
        data = await ctx.http.get_json(
            FORECAST_URL,
            {
                "latitude": place.latitude,
                "longitude": place.longitude,
                "current": "temperature_2m,apparent_temperature,relative_humidity_2m,"
                "weather_code,wind_speed_10m",
                "daily": "weather_code,temperature_2m_max,temperature_2m_min,"
                "precipitation_probability_max",
                "timezone": "Africa/Algiers",
                "forecast_days": args.days,
            },
        )
        cur = data["current"]
        daily = data["daily"]
        days = [
            {
                "date": daily["time"][i],
                "min_c": daily["temperature_2m_min"][i],
                "max_c": daily["temperature_2m_max"][i],
                "rain_chance_pct": daily["precipitation_probability_max"][i],
                "conditions": describe(int(daily["weather_code"][i])),
            }
            for i in range(len(daily["time"]))
        ]
        return {
            "city": place.name,
            "city_ar": place.name_ar,
            "current": {
                "time": cur["time"],
                "temperature_c": cur["temperature_2m"],
                "feels_like_c": cur["apparent_temperature"],
                "humidity_pct": cur["relative_humidity_2m"],
                "wind_kmh": cur["wind_speed_10m"],
                "conditions": describe(int(cur["weather_code"])),
            },
            "daily": days,
            "source": "open-meteo.com",
        }
