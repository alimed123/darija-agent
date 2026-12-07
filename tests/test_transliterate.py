import pytest

from darija_agent.lang.transliterate import to_arabizi, transliterate, transliterate_word


@pytest.mark.parametrize(
    ("arabizi", "arabic"),
    [
        ("wesh", "واش"),
        ("kifach", "كيفاش"),
        ("chhal", "شحال"),
        ("sa7a", "صحة"),
        ("bezaf", "بزاف"),
        ("bzaaaaf", "بزاف"),
        ("3andi", "عندي"),
        ("ghodwa", "غدوة"),
        ("khoya", "خويا"),
        ("inchallah", "إن شاء الله"),
        ("Oran", "وهران"),
        ("Wahran", "وهران"),
        ("9sentina", "قسنطينة"),
        ("lkhir", "الخير"),
    ],
)
def test_lexicon_words(arabizi: str, arabic: str) -> None:
    assert transliterate_word(arabizi) == arabic


@pytest.mark.parametrize(
    ("arabizi", "arabic"),
    [
        ("3am", "عام"),  # lexicon
        ("7out", "حوت"),
        ("5obz", "خبز"),
        ("ta3leb", "تعلب"),
        ("9ahwa", "قهوا"),
        ("mra2a", "مراءا"),
        ("djazair", "الجزائر"),  # known place alias
        ("djbel", "جبل"),
        ("yemma", "يما"),
        ("chorba", "شربا"),
        ("galb", "ڨلب"),
    ],
)
def test_rule_based_words(arabizi: str, arabic: str) -> None:
    assert transliterate_word(arabizi) == arabic


def test_article_prefix_glued_to_lexicon_word() -> None:
    assert transliterate_word("el3cha") == "ال" + transliterate_word("3cha")
    assert transliterate("el jaw") == "الجو"


def test_sentence_keeps_french_words() -> None:
    out = transliterate("3andi rendez-vous ghodwa f Tizi Ouzou")
    assert out == "عندي rendez-vous غدوة في تيزي وزو"


def test_sentence_punctuation_becomes_arabic() -> None:
    assert transliterate("wesh khoya, chhal?") == "واش خويا، شحال؟"


def test_keep_foreign_false_transliterates_everything() -> None:
    assert "rendez" not in transliterate("3andi rendez-vous", keep_foreign=False)


def test_numbers_pass_through() -> None:
    assert transliterate("chhal 100 euro") == "شحال 100 euro"
    assert transliterate_word("2026") == "2026"


def test_multiword_place_names() -> None:
    assert transliterate("sidi bel abbes w bordj bou arreridj") == "سيدي بلعباس و برج بوعريريج"


def test_empty_word() -> None:
    assert transliterate_word("'") == "'"


@pytest.mark.parametrize(
    ("arabic", "arabizi"),
    [
        ("راني", "rani"),
        ("واش", "wesh"),
        ("بزاف", "bezaf"),
        ("وهران", "whran"),
        ("الجو", "jaw"),
    ],
)
def test_to_arabizi(arabic: str, arabizi: str) -> None:
    assert to_arabizi(arabic) == arabizi


def test_to_arabizi_letters() -> None:
    assert to_arabizi("حوت") == "7out"
    assert to_arabizi("عين") == "3in"
    assert to_arabizi("قلب") == "9lb"
    assert to_arabizi("الشمس") == "elchms"
    assert to_arabizi("يوم و ليلة") == "youm w lila"


def test_to_arabizi_keeps_latin_and_numbers() -> None:
    assert to_arabizi("الساعة 19:15 OK").endswith("19:15 OK")
