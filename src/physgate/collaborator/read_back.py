"""What a person's words read as, shown to them before the words are recorded or sent.

The brief's check holds a brief to the figures it reads in the person's message
(:func:`~physgate.briefs.check.figures`). :func:`shown_back` shows each of those figures inside
the words it was read in, and names what a person can say that the check does not read: a minus,
a decimal comma, a space inside a number, a number that begins with a point or is written in
words, all but the first word of a unit, and a limit in other words than the check knows.

**What it does not say.** That a number is right, or that nothing else was lost: the warnings
know the forms listed here and no other, and number words in English only. A warning may also
name words that were read as meant. It stops nothing: the person decides what is sent.
"""

from __future__ import annotations

import re

from physgate.briefs.check import figure_places, figures, unit_word

#: How far around a number its words are shown, and before it an unread limit is looked for.
REACH = 24
_NUMBER_WORD = (
    r"(?:zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|"
    r"fifteen|sixteen|seventeen|eighteen|nineteen|twenty|thirty|forty|fifty|sixty|seventy|"
    r"eighty|ninety|hundred|thousand|half)"
)
_COMMA = re.compile(r"\d,\d")
_SPACED = re.compile(r"(?<![\w.,])\d{1,3}(?:\s\d{3})+(?!\d)")
_BARE_POINT = re.compile(r"(?<![\w.])\.\d")
_MINUS = re.compile(r"(?<![^\s(])[-−–]\s?(?=[.\d])|\b(?:minus|negative|below zero)\b", re.I)
#: Two number words, "point" and a number, or "half a": a number in words whatever follows.
_IN_WORDS = re.compile(
    rf"\b{_NUMBER_WORD}[\s-]+(?:{_NUMBER_WORD}\b|point\s+(?:\d|{_NUMBER_WORD}\b))|\bhalf\s+an?\b",
    re.I,
)
#: A number word and the word after it, which may be a unit.
_WORDED = re.compile(rf"\b{_NUMBER_WORD}[\s-]+(?P<next>[^\s,;:()\[\]]+)", re.I)
#: Units to the registry that a person who counts in words means as things ("one hand").
_THINGS = frozenset(
    {"count", "counts", "hand", "hands", "pin", "pins", "point", "points", "turn", "turns"}
)
_SECOND_UNIT = re.compile(
    r"\s(?:hours?|h|(?:milli|centi|kilo|micro)?met(?:re|er)s?|m|(?:milli|micro)?seconds?|s|"
    r"Celsius|Fahrenheit|C|F|A|V|W|per|squared|cubed)\b"
)
_LIMIT_BEFORE = re.compile(
    r"\b(?:at most|at least|max|maximum|maks|maksimalt|min|minimum|minst|høyst|under|below|"
    r"above|over|between|mellom|fewer|less|no \w+ than)\b|[<>≤≥]",
    re.I,
)
_LIMIT_AFTER = re.compile(
    r"\s(?:at most|at least|at the most|at the least|max|maximum|min|minimum|"
    r"or (?:less|more|fewer|lower|higher|under|over|below|above|smaller|larger|greater))\b",
    re.I,
)


def _worded(text: str) -> bool:
    """Whether a number is written in words in ``text``."""
    if _IN_WORDS.search(text):
        return True
    after = (match["next"].rstrip(".!?") for match in _WORDED.finditer(text))
    return any(word.casefold() not in _THINGS and unit_word(word) for word in after)


def _around(text: str, start: int, end: int) -> str:
    """The number at ``start`` to ``end`` marked in the whole words that stand around it."""
    left = text[max(0, start - REACH) : start]
    if start > REACH and " " in left:
        left = left.partition(" ")[2]
    right = text[end : end + REACH]
    if end + REACH < len(text) and " " in right:
        right = right.rpartition(" ")[0]
    return f"{left}>{text[start:end]}<{right}"


def shown_back(text: str) -> tuple[str, ...]:
    """The lines that show ``text`` and what the brief's check will read in it."""
    lines = [f"[you said] {text}"]
    second_unit = unread_limit = False
    last = 0
    for at, (one, (start, end)) in enumerate(
        zip(figures(text), figure_places(text), strict=True), start=1
    ):
        lines.append(
            f'[value {at}] "{_around(text, start, end)}" is read as: limit '
            f"{one.bound or 'none'}, number {one.number}, unit {one.unit or 'none'}"
        )
        # The unit of the left side of a pair stands after the pair, not after this number.
        after = text.index(one.unit, end) + len(one.unit) if one.unit else end
        if one.unit and _SECOND_UNIT.match(text, after):
            second_unit = True
        if not one.bound and (
            _LIMIT_BEFORE.search(text, max(last, start - REACH), start)
            or _LIMIT_AFTER.match(text, after)
        ):
            unread_limit = True
        last = end
    if len(lines) == 1:
        lines.append("[no value] no number is read in these words")
    warnings = (
        (_COMMA.search(text), "a comma stands between digits: write 0.5 or 1200, no comma"),
        (_SPACED.search(text), "a space stands inside a number: write 1500, not 1 500"),
        (_BARE_POINT.search(text), "a number begins with a point: write 0.5, not .5"),
        (_worded(text), "a number is written in words: write it in digits"),
        (_MINUS.search(text), "a minus is not read: check the sign in the proposed brief yourself"),
        (second_unit, "only the first word of a unit is read: write mAh, N*m, m/s or °C"),
        (unread_limit, "a limit is not read: write at most or at least before the number"),
    )
    lines += [f"[look again] {said}" for seen, said in warnings if seen]
    return tuple(lines)
