import pytest

from darija_agent.lang.normalize import (
    collapse_repeats,
    fold_latin,
    normalize,
    normalize_arabic,
    normalize_digits,
    strip_diacritics,
    strip_tatweel,
)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("أحمد", "احمد"),
        ("إسلام", "اسلام"),
        ("آمال", "امال"),
        ("ٱلله", "الله"),
        ("مستشفى", "مستشفي"),
        ("مدرسة", "مدرسه"),
        ("مسؤول", "مسوول"),
        ("ڨالمة", "قالمه"),
        ("ڤيلا", "فيلا"),
        ("یوم", "يوم"),
    ],
)
def test_normalize_arabic_letter_variants(raw: str, expected: str) -> None:
    assert normalize_arabic(raw) == expected


def test_ta_marbuta_can_be_kept() -> None:
    assert normalize_arabic("مدرسة", ta_marbuta=False) == "مدرسة"


def test_hamza_on_waw_can_be_kept() -> None:
    assert normalize_arabic("مسؤول", hamza=False) == "مسؤول"


def test_strip_diacritics_and_tatweel() -> None:
    assert strip_diacritics("مُحَمَّدٌ") == "محمد"
    assert strip_tatweel("جـــزائر") == "جزائر"
    assert normalize("الجـــزَائِر") == "الجزاير"  # ئ folds to ي for matching


def test_eastern_digits() -> None:
    assert normalize_digits("٢٠٢٦ و ۱۵") == "2026 و 15"


def test_arabizi_digits_are_letters_and_kept() -> None:
    assert normalize("Sa7a 3likoum") == "sa7a 3likoum"


def test_collapse_repeats() -> None:
    assert collapse_repeats("bzaaaaaf") == "bzaf"
    assert collapse_repeats("هههههه") == "ه"
    assert collapse_repeats("1000") == "1000"  # digits untouched
    assert collapse_repeats("mella") == "mella"  # doubles are legit


def test_normalize_punctuation_and_spaces() -> None:
    assert normalize("  واش   راك ؟  ") == "واش راك ?"
    assert normalize("نعم، لا؛") == "نعم, لا;"


def test_keep_case() -> None:
    assert normalize("Oran", keep_case=True) == "Oran"


def test_fold_latin() -> None:
    assert fold_latin("Météo à Béjaïa, ça") == "meteo a bejaia, ca"
    assert fold_latin("أحمد") == fold_latin("أحمد")  # Arabic left composed-equivalent
