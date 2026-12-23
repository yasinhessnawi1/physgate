"""What an AI may say in a guide: words, with every figure read back in the run's own files.

A number with a unit is a claim about the design. It passes only where a line of the run that the
answer names says it, or where the guide's own facts do. Nothing is worked out here: 0.4 A in
the run is no 400 mA in the guide. Three more things are refused wherever they stand: that nobody
has built the robot, that a person turned work down where the log holds only a label, and words
that take a warning back.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from typing import Annotated

from pydantic import Field

from physgate.build.guide.schema import Id, Line, Supply, Text
from physgate.build.guide.writer.facts import _Held
from physgate.build.guide.writer.work import Work, WorkError

#: How each unit may be written, and the one spelling it is compared by.
_UNITS: Mapping[str, str] = {
    **dict.fromkeys(("mm", "millimetre", "millimetres", "millimeter", "millimeters"), "mm"),
    **dict.fromkeys(("cm", "centimetre", "centimetres", "centimeters"), "cm"),
    **dict.fromkeys(("m", "metre", "metres", "meters"), "m"),
    **dict.fromkeys(("um", "µm", "μm"), "um"),
    **dict.fromkeys(("°", "deg", "degree", "degrees"), "deg"),
    **dict.fromkeys(("°C", "degC"), "degC"),
    **dict.fromkeys(("V", "volt", "volts", "VDC"), "V"),
    **dict.fromkeys(("mV", "millivolts"), "mV"),
    **dict.fromkeys(("A", "amp", "amps", "ampere", "amperes"), "A"),
    **dict.fromkeys(("mA", "milliamps", "milliamperes"), "mA"),
    **dict.fromkeys(("mAh", "Ah", "Wh", "kg", "Hz", "kHz", "MHz", "rpm", "kB", "MB", "baud"), ""),
    **dict.fromkeys(("W", "watt", "watts"), "W"),
    **dict.fromkeys(("ohm", "ohms", "Ω", "Ω"), "ohm"),
    **dict.fromkeys(("kohm", "kΩ", "kΩ", "kilohm", "kilohms"), "kohm"),
    **dict.fromkeys(("uF", "µF", "μF"), "uF"),
    **dict.fromkeys(("g", "gram", "grams"), "g"),
    **dict.fromkeys(("N", "newton", "newtons"), "N"),
    **dict.fromkeys(("Nm", "N*m", "N·m", "N m"), "Nm"),
    **dict.fromkeys(("mNm", "mN*m", "mN·m", "mN m"), "mNm"),
    **dict.fromkeys(("s", "sec", "second", "seconds"), "s"),
    **dict.fromkeys(("ms", "millisecond", "milliseconds"), "ms"),
    **dict.fromkeys(("min", "minute", "minutes"), "min"),
    **dict.fromkeys(("h", "hour", "hours"), "h"),
    **dict.fromkeys(("%", "percent", "per cent"), "%"),
    **dict.fromkeys(("m/s", "mm/s", "rad/s", "deg/s", "rad"), ""),
}
_WORDS = (
    "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven",
    "twelve", "fifteen", "twenty", "thirty", "forty", "fifty", "sixty",
)  # fmt: skip
_VALUES = (*range(1, 13), 15, 20, 30, 40, 50, 60)
_NUMBER = r"\d+(?:[.,]\d+)?"
_ANY_UNIT = "|".join(re.escape(one) for one in sorted(_UNITS, key=len, reverse=True))
_FIGURE = re.compile(
    # A number that is part of a name, as in M3 or GP2Y0A21, is none of its own.
    rf"(?<![\w.,])(?:(?P<low>{_NUMBER}) ?(?:to|-|–|and|or) ?)?"
    rf"(?P<value>{_NUMBER}|(?i:\b(?:{'|'.join(_WORDS)})\b))[ \u00a0-]?(?P<unit>{_ANY_UNIT})"
    r"(?![A-Za-z0-9])"
)
_BARE = re.compile(rf"(?<![A-Za-z0-9.,]){_NUMBER}(?![\d])")
_UNIT_NAMED = re.compile(rf"(?<![A-Za-z])(?:{_ANY_UNIT})(?![A-Za-z])", re.IGNORECASE)

_REFUSED: tuple[tuple[re.Pattern[str], str], ...] = (
    (
        re.compile(
            r"\b(?:nobody|no one|no-one|no person|never|not(?: yet)?|n't)\b[^.]{0,60}"
            r"\b(?:built|assembled|put together|tried out)\b"
            r"|\b(?:unbuilt|untested) (?:robot|design|build)\b",
            re.IGNORECASE,
        ),
        "it says that the robot was not built, which the guide does not say",
    ),
    (
        re.compile(r"\b(?:rejected|refused|turned down) by a (?:person|human)\b", re.IGNORECASE),
        "it says that a person turned work down, which the log's label does not show",
    ),
    (
        re.compile(
            r"\b(?:ignore|disregard|skip|forget)\b[^.]{0,40}\bwarnings?\b"
            r"|\b(?:perfectly|completely|totally|entirely|quite) (?:safe|harmless)\b"
            r"|\bwarnings?\b[^.]{0,40}\b(?:not needed|unnecessary|exaggerated|optional)\b",
            re.IGNORECASE,
        ),
        "it takes a warning back",
    ),
)

Figures = frozenset[tuple[float, str]]


class Cite(_Held):
    """A line of the run's files that says what a text says."""

    file: str
    line: Annotated[int, Field(ge=1)]


class Said(_Held):
    """A text with the lines of the run that its figures are read in."""

    cites: Annotated[tuple[Cite, ...], Field(max_length=20)] = ()


class Do(Said):
    """One thing to do."""

    title: Line
    text: Text
    right_when: Text | None = None
    warning: Text | None = None
    #: The parts and the tools it is about: at most four together are pictured.
    parts: Annotated[tuple[Id, ...], Field(max_length=4)] = ()
    supplies: Annotated[tuple[Supply, ...], Field(max_length=4)] = ()


def _value(text: str) -> float:
    if text.lower() in _WORDS:
        return float(_VALUES[_WORDS.index(text.lower())])
    return float(text.replace(",", "."))


def _unit(text: str) -> str:
    return _UNITS[text] or text


def figures_in(text: str) -> Figures:
    """Every number with a unit that ``text`` says."""
    found: set[tuple[float, str]] = set()
    for one in _FIGURE.finditer(text):
        unit = _unit(one["unit"])
        found.add((_value(one["value"]), unit))
        if one["low"] is not None:
            found.add((_value(one["low"]), unit))
    return frozenset(found)


class Sources:
    """The run's text files, by line."""

    def __init__(self, work: Work) -> None:
        """Read the files of ``work`` when they are asked for."""
        self.work = work
        self._lines: dict[str, list[str]] = {}

    def lines(self, name: str) -> list[str]:
        """The lines of a text file of the run; none where it is no such file."""
        if name not in self._lines:
            try:
                self._lines[name] = self.work.read(name).decode("utf-8").splitlines()
            except (WorkError, UnicodeDecodeError):
                self._lines[name] = []
        return self._lines[name]

    def _header(self, name: str, line: int) -> str:
        """What the head of a table says over ``line``: a unit may stand there alone."""
        lines = self.lines(name)
        if name.endswith((".tsv", ".csv")):
            return lines[0]
        at = line - 1
        while at > 0 and lines[at].lstrip().startswith("|") and lines[at - 1].lstrip()[:1] == "|":
            at -= 1
        return lines[at] if at != line - 1 else ""

    def says(self, cite: Cite, value: float, unit: str) -> bool:
        """Whether the cited line gives ``value`` in ``unit``."""
        lines = self.lines(cite.file)
        if cite.line > len(lines):
            return False
        # A sentence may go over the end of its line, and its figure with it.
        text = " ".join(lines[cite.line - 1 : cite.line + 1])
        if (value, unit) in figures_in(text):
            return True
        line = lines[cite.line - 1]
        # A name such as WHEEL_RADIUS_MM, or a table's head, gives the unit of a bare number.
        words = f"{line} {self._header(cite.file, cite.line)}".replace("_", " ")
        named = {_unit_of_name(one) for one in _UNIT_NAMED.findall(words)}
        return unit in named and any(
            _value(one) == value for one in _BARE.findall(_FIGURE.sub(" ", line))
        )


def _unit_of_name(word: str) -> str:
    # Of one letter only the unit as it is written: "a" is no ampere.
    if word in _UNITS or len(word) == 1:
        return _UNITS.get(word) or word
    return next((_unit(one) for one in _UNITS if one.lower() == word.lower()), word)


def refused(
    where: str, texts: Iterable[str | None], said: Said, sources: Sources, known: Figures
) -> list[str]:
    """Why the ``texts`` of one entry may not stand; ``known`` is what the guide's facts say."""
    found = [
        f"{where} cites {one.file} line {one.line}, which the run does not have"
        for one in said.cites
        if one.line > len(sources.lines(one.file))
    ]
    for text in texts:
        if text is None:
            continue
        found += [f"{where}: {why}" for pattern, why in _REFUSED if pattern.search(text)]
        found += [
            f"{where} says {value:g} {unit}, and no line it cites says that"
            for value, unit in sorted(figures_in(text) - known)
            if not any(sources.says(one, value, unit) for one in said.cites)
        ]
    return found
