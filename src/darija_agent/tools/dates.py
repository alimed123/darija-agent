"""Gregorian <-> Hijri (Umm al-Qura) dates, weekdays in Arabic/French/English."""

from __future__ import annotations

from datetime import date
from typing import Any, ClassVar, Literal

from hijridate import Gregorian, Hijri
from pydantic import BaseModel, Field

from darija_agent.tools.base import Tool, ToolContext, ToolError

WEEKDAYS = {
    "en": ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"],
    "fr": ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"],
    "ar": ["الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت", "الأحد"],
}
HIJRI_MONTHS_AR = [
    "محرم",
    "صفر",
    "ربيع الأول",
    "ربيع الثاني",
    "جمادى الأولى",
    "جمادى الآخرة",
    "رجب",
    "شعبان",
    "رمضان",
    "شوال",
    "ذو القعدة",
    "ذو الحجة",
]
HIJRI_MONTHS_EN = [
    "Muharram",
    "Safar",
    "Rabi al-Awwal",
    "Rabi al-Thani",
    "Jumada al-Ula",
    "Jumada al-Akhirah",
    "Rajab",
    "Shaban",
    "Ramadan",
    "Shawwal",
    "Dhu al-Qadah",
    "Dhu al-Hijjah",
]


class DateArgs(BaseModel):
    date: str | None = Field(None, description="Date as YYYY-MM-DD. Omit for today (Algeria time).")
    calendar: Literal["gregorian", "hijri"] = Field(
        "gregorian", description="Calendar of the given date: 'gregorian' or 'hijri'."
    )


class DateTool(Tool[DateArgs]):
    name: ClassVar[str] = "date_info"
    description: ClassVar[str] = (
        "Today's date in Algeria, or convert a date between the Gregorian and Hijri "
        "(Islamic, Umm al-Qura) calendars, with the weekday."
    )
    Args = DateArgs

    async def run(self, args: DateArgs, ctx: ToolContext) -> dict[str, Any]:
        try:
            if args.date is None:
                g = ctx.today().date()
            elif args.calendar == "hijri":
                y, m, d = (int(p) for p in args.date.split("-"))
                g = Hijri(y, m, d).to_gregorian()
                g = date(g.year, g.month, g.day)
            else:
                g = date.fromisoformat(args.date)
            h = Gregorian(g.year, g.month, g.day).to_hijri()
        except (ValueError, OverflowError) as exc:
            raise ToolError(f"invalid or out-of-range date {args.date!r}: {exc}") from exc
        wd = g.weekday()
        return {
            "is_today": args.date is None,
            "gregorian": g.isoformat(),
            "hijri": f"{h.year:04d}-{h.month:02d}-{h.day:02d}",
            "hijri_readable_ar": f"{h.day} {HIJRI_MONTHS_AR[h.month - 1]} {h.year}",
            "hijri_readable_en": f"{h.day} {HIJRI_MONTHS_EN[h.month - 1]} {h.year} AH",
            "weekday": {lang: names[wd] for lang, names in WEEKDAYS.items()},
            "calendar": "Umm al-Qura (Algeria's official dates may differ by a day)",
        }
