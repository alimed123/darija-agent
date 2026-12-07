import pytest

from darija_agent.lang import (
    Lang,
    ReplyStyle,
    Script,
    dominant_language,
    enforce_script,
    is_code_switched,
    language_mix,
    reply_style,
    segment,
    tag,
)
from darija_agent.lang.codeswitch import tag_token


@pytest.mark.parametrize(
    ("token", "lang"),
    [
        ("wesh", Lang.DARIJA),
        ("sa7a", Lang.DARIJA),
        ("واش", Lang.DARIJA),
        ("بزاف", Lang.DARIJA),
        ("ماذا", Lang.MSA),
        ("بيت", Lang.ARABIC),
        ("bonjour", Lang.FRENCH),
        ("information", Lang.FRENCH),
        ("météo", Lang.FRENCH),
        ("weather", Lang.ENGLISH),
        ("2026", Lang.NUMBER),
        ("xyzzy", Lang.OTHER),
        ("مافهمتش", Lang.DARIJA),
    ],
)
def test_tag_token(token: str, lang: Lang) -> None:
    assert tag_token(token) is lang


def test_segment_merges_runs() -> None:
    segs = segment("kifach rak, ça va ?")
    assert [(s.lang, s.text) for s in segs] == [
        (Lang.DARIJA, "kifach rak"),
        (Lang.FRENCH, "ça va"),
    ]


def test_segment_attaches_unknown_tokens() -> None:
    segs = segment("xyzzy wesh khoya")
    assert len(segs) == 1 and segs[0].lang is Lang.DARIJA


def test_tag_and_mix() -> None:
    assert [lang for _, lang in tag("wesh la météo")] == [Lang.DARIJA, Lang.FRENCH, Lang.FRENCH]
    mix = language_mix("wesh la météo")
    assert mix[Lang.FRENCH] == pytest.approx(2 / 3)
    assert language_mix("123 xyzzy") == {}


def test_dominant_language() -> None:
    assert dominant_language("واش راك خويا") is Lang.DARIJA
    assert dominant_language("ما هي مواقيت الصلاة؟") is Lang.MSA
    assert dominant_language("Bonjour, comment ça va ?") is Lang.FRENCH
    assert dominant_language("بيت كبير") is Lang.DARIJA  # ambiguous Arabic defaults to Darija
    assert dominant_language("واش ماذا بيت") is Lang.DARIJA
    assert dominant_language("") is Lang.OTHER


def test_code_switching() -> None:
    assert is_code_switched("3andi rendez-vous ghodwa")
    assert not is_code_switched("wesh rak khoya")
    assert is_code_switched("واش la météo")


@pytest.mark.parametrize(
    ("text", "script", "lang"),
    [
        ("واش راك؟", Script.ARABIC, Lang.DARIJA),
        ("ما هي مواقيت الصلاة؟", Script.ARABIC, Lang.MSA),
        ("بيت", Script.ARABIC, Lang.DARIJA),
        ("chhal sa3a?", Script.ARABIZI, Lang.DARIJA),
        ("Bonjour !", Script.LATIN, Lang.FRENCH),
        ("Hello there", Script.LATIN, Lang.ENGLISH),
        ("Oran", Script.LATIN, Lang.FRENCH),
        ("???", Script.UNKNOWN, Lang.OTHER),
    ],
)
def test_reply_style(text: str, script: Script, lang: Lang) -> None:
    style = reply_style(text)
    assert (style.script, style.language) == (script, lang)


def test_instructions_mention_script() -> None:
    assert "Arabizi" in reply_style("chhal sa3a").instruction
    assert "Arabic script" in reply_style("واش راك").instruction
    assert "French" in reply_style("Bonjour").instruction
    assert "same language" in ReplyStyle(Script.UNKNOWN, Lang.OTHER, False).instruction
    assert "code-switching" in reply_style("3andi rendez-vous ghodwa").instruction


def test_enforce_script_converts_between_arabic_and_arabizi() -> None:
    arabizi_user = reply_style("wesh rak?")
    assert enforce_script("راني بزاف مليح", arabizi_user) == "rani bezaf mlih"
    arabic_user = reply_style("واش راك؟")
    assert enforce_script("rani bezaf mlih", arabic_user) == "راني بزاف مليح"


def test_enforce_script_leaves_matching_or_other_languages() -> None:
    assert enforce_script("rani hna", reply_style("wesh rak")) == "rani hna"
    french = reply_style("Bonjour")
    assert enforce_script("مرحبا", french) == "مرحبا"
