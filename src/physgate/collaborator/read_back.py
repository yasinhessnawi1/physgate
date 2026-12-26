"""What a person's words read as, shown to them before the words are recorded or sent.

The brief's check holds a brief to the figures it reads in the person's message
(:func:`~physgate.briefs.check.figures`). :func:`shown_back` shows each of those figures inside
the words it was read in, and names common things a person can say that the check does not read:
a minus, a decimal comma, a space inside a number, a fraction, a number that begins with a point
or is written in words, a unit it reads in part or not at all, a limit in other words than the
check knows, and a limit that a "not" before it turns round.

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
    r"eighty|ninety|hundred|thousand|half|quarters?|dozen)"
)
_COMMA = re.compile(r"\d,\d")
_SPACED = re.compile(r"(?<![\w.,])\d{1,3}(?:[\s'’]\d{3})+(?!\d)")
_BARE_POINT = re.compile(r"(?<![\w.])\.\d")
#: Two whole numbers with a stroke between them, or a sign that is a fraction; not "24/7".
_FRACTION = re.compile(r"\b(?!24/7\b)\d+\s?/\s?\d|[¼-¾⅐-⅞]")
#: A sign that joins two numbers or words ("5-10 V", "10%-20%") is no minus.
_MINUS = re.compile(
    r"(?<![\w%°])[-−–]\s?(?=[.\d])|\b(?:minus|negative|(?:below|under|sub)[\s-]?zero)\b", re.I
)
#: Two number words, "point" and a number, or a part "of a": in words whatever follows.
_IN_WORDS = re.compile(
    rf"\b{_NUMBER_WORD}[\s-]+{_NUMBER_WORD}\b|"
    rf"(?:\d|\b{_NUMBER_WORD})\s+point\s+(?:\d|{_NUMBER_WORD}\b)|"
    r"\bhalf\s+an?\b|\b(?:quarter|third|tenth)s?\s+of\s+an?\b",
    re.I,
)
#: A number word and the word after it, which may be a unit.
_WORDED = re.compile(rf"\b{_NUMBER_WORD}[\s-]+(?P<next>[^\s,;:()\[\]]+)", re.I)
#: Units to the registry that a person means as things ("one hand", "a 4-pin plug", "6 AA").
_THINGS = frozenset(
    {
        "aa", "bit", "count", "counts", "d", "hand", "hands", "pin", "pins", "point", "points",
        "turn", "turns",
    }
)  # fmt: skip
_SECOND_UNIT = re.compile(
    r"\s(?:hours?|h|(?:milli|centi|kilo|micro)?met(?:re|er)s?|[cmk]?m|(?:milli|micro)?seconds?|s|"
    r"Celsius|Fahrenheit|C|F|A|V|W|per|squared|cubed)\b"
)
#: Second words that make a torque or a force of a weight, and are things after another unit.
_AFTER_WEIGHT = re.compile(r"\s(?:inch(?:es)?|feet|foot|ft|force)\b", re.I)
_WEIGHTS = frozenset(
    {
        "g", "gram", "grams", "kg", "kilogram", "kilograms", "lb", "lbs", "ounce", "ounces",
        "oz", "pound", "pounds",
    }
)  # fmt: skip
#: The word right after a number, as far as the brief's check reads one.
_NEXT_WORD = re.compile(r"\s?(?P<word>[^\s\d,;:()\[\]±]+)")
#: A power written after a unit in a way that is not read: "mm2".
_POWER = re.compile(r"\^?\d")
#: Units the registry does not read as people write them.
_UNREAD_UNIT = re.compile(r"[mk]?N[cm]?m|kgf?[cm]?m|m?Ah|[mk]?Wh", re.I)
#: Words that say something of the unit after them.
_BEFORE_UNIT = re.compile(
    r"\s?(?:milli|micro|centi|kilo|mega|square|sq\.?|cubic|cu\.?)\s(?P<word>[^\s\d,;:()\[\]±]+)",
    re.I,
)
#: What may stand between an unread limit and its number.
_FILLER = (
    r"(?:\s+(?:about|around|roughly|approximately|approx\.?|only|just|nearly|exactly|the|an?|"
    r"and including|or equal to|equal to))*[\s(=:]*[±+−-]?$"
)
_LIMIT_BEFORE = re.compile(
    r"(?:\b(?:at most|at least|up to|within|under|below|above|over|beyond|between|mellom|"
    r"minst|høyst|exceed(?:s|ed|ing)?|no \w+ than|(?!rather\b|other\b)\w+er than|"
    rf"(?:more|less|worse) than)\b|[<>≤≥]){_FILLER}|"
    # These name a limit with words between too: "the maximum current is 5 A". "5 min" is a time.
    r"\b(?:max|maximum|maks|maksimalt|minimum|(?<!\d)(?<!\d\s)min)\b"
    rf"(?:\s+[^\s\d,.;:]+){{0,3}}{_FILLER}",
    re.I,
)
#: Not where a number follows: the limit is then that number's ("5 V, at most 2 A").
_LIMIT_AFTER = re.compile(
    r",?\s(?:at most|at least|at the most|at the least|max|maximum|min|minimum|"
    r"or (?:less|more|fewer|lower|higher|under|over|below|above|smaller|larger|greater|bigger|"
    r"shorter|longer|lighter|heavier|thinner|thicker|slower|faster|better|worse))\b(?!\s*\d)",
    re.I,
)
#: Limits read as they stand, that a "not" shortly before them turns round.
_TURNED = frozenset({"more than", "greater than", "less than", "within"})
_NOT_BEFORE = re.compile(
    r"\b(?:not|cannot|never|no|none|nothing|\w+n['’]t)"
    r"(?:\s+(?!(?:and|but|or|so)\b)[\w'’-]+){0,4}\s+"
    r"(?:more than|greater than|less than|within)\s+\(?\s*[±+−-]?$",
    re.I,
)
#: How far before a number that "not" is looked for.
_NOT_REACH = 64


def _worded(text: str) -> bool:
    """Whether a number is written in words in ``text``."""
    if _IN_WORDS.search(text):
        return True
    after = (match["next"].rstrip(".!?") for match in _WORDED.finditer(text))
    return any(word.casefold() not in _THINGS and unit_word(word) for word in after)


def _unit_unread(text: str, end: int) -> bool:
    """Whether a unit seems to stand after the number that ends at ``end``, where none is read."""
    prefixed = _BEFORE_UNIT.match(text, end)
    if prefixed and unit_word(prefixed["word"].rstrip(".!?")):
        return True
    found = _NEXT_WORD.match(text, end)
    if not found or found["word"].startswith(("'", "’", "/")):
        return False
    word = found["word"].rstrip(".")
    if _UNREAD_UNIT.fullmatch(word):
        return True
    parts = [part for part in re.split(r"[^\w°%²³]+", word) if part]
    return bool(parts) and all(
        part.casefold() not in _THINGS and (unit_word(part) or unit_word(part.lower()))
        for part in parts
    )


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
    second_unit = unread_unit = unread_limit = turned = False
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
        if one.unit:
            second_unit |= _SECOND_UNIT.match(text, after) is not None or (
                one.unit.casefold() in _WEIGHTS and _AFTER_WEIGHT.match(text, after) is not None
            )
            unread_unit |= _POWER.match(text, after) is not None
        else:
            unread_unit |= _unit_unread(text, end)
        # A count of things is followed by their name: "10 screws or fewer".
        thing = None if one.unit else _NEXT_WORD.match(text, end)
        if not one.bound and (
            _LIMIT_BEFORE.search(text, max(last, start - REACH), start)
            or _LIMIT_AFTER.match(text, after)
            or (thing and _LIMIT_AFTER.match(text, thing.end()))
        ):
            unread_limit = True
        if one.bound in _TURNED and _NOT_BEFORE.search(text, max(last, start - _NOT_REACH), start):
            turned = True
        last = end
    if len(lines) == 1:
        lines.append("[no value] no number is read in these words")
    warnings = (
        (_COMMA.search(text), "a comma stands between digits: write 0.5 or 1200, no comma"),
        (_SPACED.search(text), "a space or ' stands inside a number: write 1500, not 1 500"),
        (_FRACTION.search(text), "a fraction is not read: write 0.5, not 1/2"),
        (_BARE_POINT.search(text), "a number begins with a point: write 0.5, not .5"),
        (_worded(text), "a number is written in words: write it in digits"),
        (_MINUS.search(text), "a minus is not read: check the sign in the proposed brief yourself"),
        (second_unit, "only the first word of a unit is read: write mAh, N*m, m/s or °C"),
        (unread_unit, "a unit is not read whole: write mAh, N*m, m/s, mm² or °C after the number"),
        (unread_limit, "a limit is not read: write at most or at least before the number"),
        (turned, 'a limit after "not" may be read the wrong way round: write at most or at least'),
    )
    lines += [f"[look again] {said}" for seen, said in warnings if seen]
    return tuple(lines)
