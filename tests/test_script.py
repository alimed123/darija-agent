import pytest

from darija_agent.lang.script import Script, detect_script, is_arabizi_token


@pytest.mark.parametrize(
    ("text", "script"),
    [
        ("واش راك خويا؟", Script.ARABIC),
        ("ما هي مواقيت الصلاة في الجزائر؟", Script.ARABIC),
        ("wesh khoya, chhal sa3a?", Script.ARABIZI),
        ("3andi rendez-vous ghodwa", Script.ARABIZI),
        ("kifach rak, ça va ?", Script.ARABIZI),
        ("rani f dar", Script.ARABIZI),
        ("w f Annaba?", Script.ARABIZI),
        ("Bonjour, quel temps fait-il à Oran ?", Script.LATIN),
        ("What is the weather in Oran?", Script.LATIN),
        ("Wilaya 47 is Ghardaïa (غرداية).", Script.LATIN),
        ("la météo f Tizi, rah ychti wela la?", Script.ARABIZI),
        ("12345 !!", Script.UNKNOWN),
        ("", Script.UNKNOWN),
    ],
)
def test_detect_script(text: str, script: Script) -> None:
    assert detect_script(text).script is script


def test_units_are_not_arabizi() -> None:
    for token in ("10h", "5km", "3g", "2e", "100da", "4G"):
        assert not is_arabizi_token(token), token


@pytest.mark.parametrize("token", ["sa7a", "3andek", "wa9t", "5obz", "ta3", "mra2a", "wesh"])
def test_arabizi_tokens(token: str) -> None:
    assert is_arabizi_token(token)


def test_ratios_and_mixed_flag() -> None:
    info = detect_script("Rani f وهران")
    assert info.mixed
    assert 0 < info.arabic_ratio < 1
    assert not detect_script("salam").is_rtl
    assert detect_script("سلام").is_rtl


def test_counts() -> None:
    info = detect_script("sa7a wesh rak")
    assert info.arabizi_tokens == 1
    assert info.darija_latin_tokens >= 2
