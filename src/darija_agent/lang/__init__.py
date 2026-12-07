"""Darija language layer: script detection, normalization, transliteration, code-switching."""

from darija_agent.lang.codeswitch import (
    Lang,
    Segment,
    dominant_language,
    is_code_switched,
    language_mix,
    segment,
    tag,
)
from darija_agent.lang.normalize import normalize, normalize_arabic, strip_diacritics
from darija_agent.lang.reply import ReplyStyle, enforce_script, reply_style
from darija_agent.lang.script import Script, ScriptInfo, detect_script, is_arabizi_token
from darija_agent.lang.transliterate import to_arabizi, transliterate, transliterate_word

__all__ = [
    "Lang",
    "ReplyStyle",
    "Script",
    "ScriptInfo",
    "Segment",
    "detect_script",
    "dominant_language",
    "enforce_script",
    "is_arabizi_token",
    "is_code_switched",
    "language_mix",
    "normalize",
    "normalize_arabic",
    "reply_style",
    "segment",
    "strip_diacritics",
    "tag",
    "to_arabizi",
    "transliterate",
    "transliterate_word",
]
