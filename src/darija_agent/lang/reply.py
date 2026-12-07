"""Decide how the agent should answer: same script and register as the user."""

from __future__ import annotations

from dataclasses import dataclass

from darija_agent.lang.codeswitch import Lang, dominant_language, is_code_switched
from darija_agent.lang.script import Script, detect_script
from darija_agent.lang.transliterate import to_arabizi, transliterate

_INSTRUCTIONS: dict[tuple[Script, Lang], str] = {
    (Script.ARABIC, Lang.DARIJA): (
        "The user writes Algerian Darija in Arabic script. Reply in Algerian Darija, "
        "in Arabic script (e.g. «راني», «واش», «بزاف»). Do not switch to Latin letters."
    ),
    (Script.ARABIC, Lang.MSA): (
        "The user writes Modern Standard Arabic. Reply in clear, simple MSA in Arabic script."
    ),
    (Script.ARABIZI, Lang.DARIJA): (
        "The user writes Algerian Darija in Arabizi (Latin letters with digits: 3=ع, 7=ح, "
        "9=ق, 5=خ, 2=ء). Reply in Darija using Arabizi too, e.g. 'rani hna', 'chhal', "
        "'wa9t'. Never answer in Arabic script."
    ),
    (Script.LATIN, Lang.FRENCH): "The user writes French. Reply in French.",
    (Script.LATIN, Lang.ENGLISH): "The user writes English. Reply in English.",
}


@dataclass(frozen=True, slots=True)
class ReplyStyle:
    """Target script and language for the agent's answer."""

    script: Script
    language: Lang
    code_switched: bool

    @property
    def instruction(self) -> str:
        base = _INSTRUCTIONS.get((self.script, self.language))
        if base is None:
            base = (
                "Reply in the same language and the same script (Arabic letters or Latin "
                "letters) that the user used."
            )
        if self.code_switched:
            base += (
                " The user mixes languages (code-switching); it is fine to keep French "
                "technical words as they wrote them."
            )
        return base


def reply_style(user_text: str) -> ReplyStyle:
    """Infer the reply style from the user's message."""
    info = detect_script(user_text)
    lang = dominant_language(user_text)
    script = info.script
    if script is Script.ARABIZI or (
        script is Script.ARABIC and lang not in (Lang.DARIJA, Lang.MSA)
    ):
        lang = Lang.DARIJA
    elif script is Script.LATIN and lang not in (Lang.FRENCH, Lang.ENGLISH):
        lang = Lang.FRENCH
    elif script is Script.UNKNOWN:
        lang = Lang.OTHER
    return ReplyStyle(script=script, language=lang, code_switched=is_code_switched(user_text))


def enforce_script(reply: str, style: ReplyStyle) -> str:
    """Convert a reply that came back in the wrong script for Darija users.

    Only Arabic <-> Arabizi conversions are attempted; translation between
    languages is the model's job, not this function's.
    """
    got = detect_script(reply).script
    if style.script is Script.ARABIZI and got is Script.ARABIC:
        return to_arabizi(reply)
    if style.script is Script.ARABIC and style.language is Lang.DARIJA and got is Script.ARABIZI:
        return transliterate(reply)
    return reply
