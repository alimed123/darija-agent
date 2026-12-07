"""Reply templates for the mock provider, one per (tool, register)."""

from __future__ import annotations

from typing import Any

from darija_agent.lang.codeswitch import Lang
from darija_agent.lang.reply import ReplyStyle
from darija_agent.lang.script import Script

# Register keys: ar = Darija in Arabic script, msa, arabizi, fr, en
PRAYER_LABELS: dict[str, dict[str, str]] = {
    "ar": {
        "Fajr": "الفجر",
        "Sunrise": "الشروق",
        "Dhuhr": "الظهر",
        "Asr": "العصر",
        "Maghrib": "المغرب",
        "Isha": "العشاء",
    },
    "arabizi": {
        "Fajr": "lfjer",
        "Sunrise": "chourou9",
        "Dhuhr": "dhohr",
        "Asr": "l3asr",
        "Maghrib": "lmaghreb",
        "Isha": "l3cha",
    },
    "fr": {
        "Fajr": "Fajr",
        "Sunrise": "lever du soleil",
        "Dhuhr": "Dhuhr",
        "Asr": "Asr",
        "Maghrib": "Maghrib",
        "Isha": "Isha",
    },
}
PRAYER_LABELS["msa"] = PRAYER_LABELS["ar"]
PRAYER_LABELS["en"] = PRAYER_LABELS["fr"] | {"Sunrise": "sunrise"}

CURRENCY_AR = {
    "EUR": "أورو",
    "USD": "دولار",
    "DZD": "دينار",
    "GBP": "جنيه إسترليني",
    "SAR": "ريال سعودي",
    "AED": "درهم إماراتي",
    "TND": "دينار تونسي",
    "MAD": "درهم مغربي",
    "CAD": "دولار كندي",
    "TRY": "ليرة تركية",
    "CHF": "فرنك سويسري",
    "CNY": "يوان",
}
WEEKDAY_ARABIZI = ["letnin", "tlata", "larb3a", "lakhmis", "ljem3a", "sebt", "l7ad"]
WEEKDAY_INDEX = {
    "Monday": 0,
    "Tuesday": 1,
    "Wednesday": 2,
    "Thursday": 3,
    "Friday": 4,
    "Saturday": 5,
    "Sunday": 6,
}


def register(style: ReplyStyle) -> str:
    if style.script is Script.ARABIC:
        return "msa" if style.language is Lang.MSA else "ar"
    if style.script is Script.ARABIZI:
        return "arabizi"
    return "en" if style.language is Lang.ENGLISH else "fr"


def _num(x: float) -> str:
    return f"{x:,.2f}".rstrip("0").rstrip(".") if isinstance(x, float) else f"{x:,}"


def _city(out: dict[str, Any], reg: str) -> str:
    if reg in ("ar", "msa") and out.get("city_ar"):
        return str(out["city_ar"])
    return str(out.get("city", ""))


def prayer(out: dict[str, Any], reg: str, which: str | None) -> str:
    city, t, day = _city(out, reg), out["timings"], out["date"]
    lab = PRAYER_LABELS[reg]
    if which:
        time = t[which]
        return {
            "ar": f"أذان {lab[which]} في {city} نهار {day} على {time} إن شاء الله.",
            "msa": f"موعد صلاة {lab[which]} في {city} يوم {day} هو {time}.",
            "arabizi": f"Adan {lab[which]} f {city} nhar {day} 3la {time} inchallah.",
            "fr": f"La prière de {lab[which]} à {city} le {day} est à {time}.",
            "en": f"{lab[which]} prayer in {city} on {day} is at {time}.",
        }[reg]
    five = ("Fajr", "Dhuhr", "Asr", "Maghrib", "Isha")
    sep = "، " if reg in ("ar", "msa") else ", "
    listing = sep.join(f"{lab[p]} {t[p]}" for p in five)
    return {
        "ar": f"أوقات الصلاة في {city} نهار {day}: {listing}.",
        "msa": f"مواقيت الصلاة في {city} بتاريخ {day}: {listing}.",
        "arabizi": f"Aw9at sla f {city} nhar {day}: {listing}.",
        "fr": f"Horaires de prière à {city} le {day} : {listing}.",
        "en": f"Prayer times in {city} on {day}: {listing}.",
    }[reg]


def weather(out: dict[str, Any], reg: str, tomorrow: bool) -> str:
    city = _city(out, reg)
    ckey = {"ar": "ar", "msa": "ar", "arabizi": "arabizi", "fr": "fr", "en": "en"}[reg]
    if tomorrow and len(out["daily"]) > 1:
        d = out["daily"][1]
        c, lo, hi, rain = d["conditions"][ckey], d["min_c"], d["max_c"], d["rain_chance_pct"]
        return {
            "ar": f"غدوة في {city}: {c}، بين {lo} و {hi} درجة، واحتمال الشتا {rain} بالمية.",
            "msa": f"غدًا في {city}: {c}، بين {lo} و{hi} درجة، واحتمال الأمطار {rain} بالمئة.",
            "arabizi": f"Ghodwa f {city}: {c}, bin {lo}° w {hi}°, chance ta3 chta {rain}%.",
            "fr": f"Demain à {city} : {c}, entre {lo}° et {hi}°, risque de pluie {rain} %.",
            "en": f"Tomorrow in {city}: {c}, {lo}°–{hi}°C, {rain}% chance of rain.",
        }[reg]
    cur, d = out["current"], out["daily"][0]
    c, temp, feels = cur["conditions"][ckey], cur["temperature_c"], cur["feels_like_c"]
    lo, hi, rain = d["min_c"], d["max_c"], d["rain_chance_pct"]
    return {
        "ar": f"الجو في {city} دركا: {c}، {temp} درجة (تحس بـ {feels}). ليوم بين {lo} و {hi} "
        f"درجة، واحتمال الشتا {rain} بالمية.",
        "msa": f"الطقس في {city} الآن: {c}، ودرجة الحرارة {temp}. الصغرى {lo} والكبرى {hi}، "
        f"واحتمال الأمطار {rain} بالمئة.",
        "arabizi": f"Ljaw f {city} dorka: {c}, {temp}°C (t7ess b {feels}°). Lyoum bin {lo}° w "
        f"{hi}°, chance ta3 chta {rain}%.",
        "fr": f"À {city} en ce moment : {c}, {temp} °C (ressenti {feels} °C). Aujourd'hui entre "
        f"{lo}° et {hi}°, risque de pluie {rain} %.",
        "en": f"In {city} right now: {c}, {temp}°C (feels like {feels}°C). Today {lo}°–{hi}°C, "
        f"{rain}% chance of rain.",
    }[reg]


def currency(out: dict[str, Any], reg: str) -> str:
    a, r, src, dst = _num(out["amount"]), _num(out["result"]), out["from"], out["to"]
    as_of = str(out.get("as_of", ""))
    day = _short_date(as_of)
    if reg in ("ar", "msa"):
        s_ar, d_ar = CURRENCY_AR.get(src, src), CURRENCY_AR.get(dst, dst)
        if reg == "ar":
            return f"{a} {s_ar} = {r} {d_ar} (السعر الرسمي، {day}). رد بالك: سعر السكوار يختلف."
        return f"{a} {s_ar} تساوي {r} {d_ar} حسب السعر الرسمي ({day})."
    return {
        "arabizi": f"{a} {src} = {r} {dst} (prix officiel, {day}). Rod balek, sarf ta3 "
        "square ykhtalef.",
        "fr": f"{a} {src} = {r} {dst} (taux officiel, {day}). Le taux du marché parallèle "
        "(square) est différent.",
        "en": f"{a} {src} = {r} {dst} (official rate, {day}). The parallel 'square' market "
        "rate is different.",
    }[reg]


def _short_date(value: str) -> str:
    months = {
        "Jan": 1,
        "Feb": 2,
        "Mar": 3,
        "Apr": 4,
        "May": 5,
        "Jun": 6,
        "Jul": 7,
        "Aug": 8,
        "Sep": 9,
        "Oct": 10,
        "Nov": 11,
        "Dec": 12,
    }
    parts = value.replace(",", "").split()
    if len(parts) >= 4 and parts[2] in months:
        return f"{parts[3]}-{months[parts[2]]:02d}-{int(parts[1]):02d}"
    return value


def wilaya(out: dict[str, Any], reg: str) -> str:
    if not out["found"]:
        names = ", ".join(s["name"] for s in out.get("suggestions", []))
        names_ar = "، ".join(s["name_ar"] for s in out.get("suggestions", []))
        return {
            "ar": f"ما لقيتش هاد الولاية. يمكن تقصد: {names_ar}؟"
            if names_ar
            else "ما لقيتش هاد الولاية.",
            "msa": f"لم أجد هذه الولاية. هل تقصد: {names_ar}؟"
            if names_ar
            else "لم أجد هذه الولاية.",
            "arabizi": f"Mal9itch had lwilaya. Yemken t9sed: {names}?"
            if names
            else "Mal9itch had lwilaya.",
            "fr": f"Je ne trouve pas cette wilaya. Vouliez-vous dire : {names} ?"
            if names
            else "Je ne trouve pas cette wilaya.",
            "en": f"I couldn't find that wilaya. Did you mean: {names}?"
            if names
            else "I couldn't find that wilaya.",
        }[reg]
    w = out["wilaya"]
    code, name, name_ar = w["code_str"], w["name"], w["name_ar"]
    return {
        "ar": f"ولاية {name_ar} رقمها {code}.",
        "msa": f"ولاية {name_ar} رمزها {code}.",
        "arabizi": f"Wilaya {code} hiya {name}.",
        "fr": f"La wilaya {code} est {name} ({name_ar}).",
        "en": f"Wilaya {code} is {name} ({name_ar}).",
    }[reg]


def date_info(out: dict[str, Any], reg: str) -> str:
    g, wd = out["gregorian"], out["weekday"]
    h_ar, h_en = out["hijri_readable_ar"], out["hijri_readable_en"]
    wd_arabizi = WEEKDAY_ARABIZI[WEEKDAY_INDEX[wd["en"]]]
    if out["is_today"]:
        return {
            "ar": f"ليوم {wd['ar']} {g}، ويوافق {h_ar} هجري.",
            "msa": f"اليوم هو {wd['ar']} {g}، الموافق {h_ar} هـ.",
            "arabizi": f"Lyoum {wd_arabizi} {g}, w f lhijri {h_en}.",
            "fr": f"Nous sommes le {wd['fr']} {g}, soit le {h_en} (calendrier hégirien).",
            "en": f"Today is {wd['en']} {g}, which is {h_en}.",
        }[reg]
    return {
        "ar": f"{g} ({wd['ar']}) يوافق {h_ar} هجري.",
        "msa": f"يوافق {g} ({wd['ar']}) تاريخ {h_ar} هـ.",
        "arabizi": f"{g} ({wd_arabizi}) = {h_en} f lhijri.",
        "fr": f"Le {g} ({wd['fr']}) correspond au {h_en}.",
        "en": f"{g} ({wd['en']}) is {h_en}.",
    }[reg]


def calculator(out: dict[str, Any], reg: str) -> str:
    e, r = out["expression"], _num(out["result"])
    return {
        "ar": f"الحساب: {e} = {r}",
        "msa": f"النتيجة: {e} = {r}",
        "arabizi": f"L7sab: {e} = {r}",
        "fr": f"Résultat : {e} = {r}",
        "en": f"Result: {e} = {r}",
    }[reg]


def error(reg: str, message: str) -> str:
    return {
        "ar": "سمحلي، ما قدرتش نجيب هاد المعلومة دركا. عاود من بعد.",
        "msa": "عذرًا، تعذّر الحصول على هذه المعلومة الآن. حاول لاحقًا.",
        "arabizi": f"Sme7li, ma9dertch njib had l'information dorka ({message}).",
        "fr": f"Désolé, je n'ai pas pu obtenir cette information ({message}).",
        "en": f"Sorry, I couldn't get that information ({message}).",
    }[reg]


def smalltalk(kind: str | None, reg: str) -> str:
    if kind == "greeting":
        return {
            "ar": "وعليكم السلام! راني هنا نعاونك: أوقات الصلاة، الجو، الصرف، الولايات، "
            "التاريخ والحساب. واش تحب؟",
            "msa": "وعليكم السلام! يمكنني مساعدتك في مواقيت الصلاة والطقس وأسعار الصرف "
            "والولايات والتاريخ والحساب.",
            "arabizi": "Salam! Rani hna n3awnek: aw9at sla, ljaw, sarf, lwilayat, tarikh w "
            "l7sab. Wesh t7eb?",
            "fr": "Bonjour ! Je peux vous aider : horaires de prière, météo, change, wilayas, "
            "dates et calculs.",
            "en": "Hi! I can help with prayer times, weather, exchange rates, wilayas, dates "
            "and calculations.",
        }[reg]
    if kind == "thanks":
        return {
            "ar": "بلا مزية! كاين حاجة أخرى؟",
            "msa": "عفوًا! هل هناك شيء آخر؟",
            "arabizi": "Bla mzia khoya! Kayen 7aja okhra?",
            "fr": "Avec plaisir ! Autre chose ?",
            "en": "You're welcome! Anything else?",
        }[reg]
    return {
        "ar": "ما فهمتش مليح. نقدر نعاونك في أوقات الصلاة، الجو، الصرف، الولايات، التاريخ والحساب.",
        "msa": "لم أفهم طلبك جيدًا. يمكنني المساعدة في مواقيت الصلاة والطقس والصرف والولايات "
        "والتاريخ والحساب.",
        "arabizi": "Ma fhamtch mli7. N9der n3awnek f aw9at sla, ljaw, sarf, lwilayat, tarikh "
        "w l7sab.",
        "fr": "Je n'ai pas bien compris. Je peux aider pour les prières, la météo, le change, "
        "les wilayas, les dates et les calculs.",
        "en": "I didn't quite get that. I can help with prayer times, weather, exchange rates, "
        "wilayas, dates and calculations.",
    }[reg]
