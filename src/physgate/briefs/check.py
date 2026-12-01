"""The form a brief must have before a run may be started on it, checked from its text alone.

A brief becomes the decomposition's prompt and is shown to every reviewer, so one written with a
model's help is held to a form before a person is asked to confirm it. Nothing here judges
whether a brief is a good one: the checks are the ones a program can make.

- **Its characters.** At most :data:`MAX_BRIEF_BYTES` of UTF-8, no line longer than
  :data:`MAX_LINE`; no control character but the line break, and no character that shows
  nothing or changes the direction text is read in
  (:func:`refused_character`): what a person confirms is what they saw.
- **Its headings.** The first line is its title (``# ...``); then ``## Context`` with words
  beneath it; then ``## Acceptance criteria``; and no other heading, so nothing a reader of the
  brief takes for a section is one the form does not know.
- **Its criteria.** Numbered 1 to N without a gap or a repeat, read where the reviewers' contract
  reads them (:func:`~physgate.reviewers.contract.issued_criteria`,
  :func:`~physgate.reviewers.contract.criterion_words`), and nothing beneath the heading but
  criteria.
- **Each criterion's source.** Every criterion ends with its source in square brackets.
- **Each criterion's unit.** A criterion that sets a measured figure (a decimal number, a ``±``
  tolerance, or a bound such as "at least 30") writes at least one figure with a unit pint
  reads, or says it is dimensionless. A criterion that sets no such figure (a part to carry, a
  file to deliver, a count of errors) needs none: both committed briefs hold such criteria.
- **A source that cites the interview.** A source part that begins "stated by" has exactly the
  form :data:`STATED_FORM`. :func:`intake_problems` then holds each to the interview it names:
  this person, this intake, a message of the person's at that turn that a quote was checked
  against, and, where a criterion cites nothing but the interview, every number the criterion
  states is a number that message holds.

**What it cannot see.** Whether a source that is not the interview exists or says what the
criterion says; whether a figure's unit is the right one; a criterion that states a bound in
words ("five updates") or as a bare whole number with no bound word before it; and a criterion
that cites a document where the interview was the source. A person reads the brief before
confirming it, and the plan's review reads it again.

The unit of a figure is the word after it, read through the shared spelling guard
(:mod:`physgate.unit_spelling`) before the registry sees it: the registry evaluates arithmetic in
a unit exactly, at no bounded cost, and this text is a model's.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Collection, Mapping
from dataclasses import dataclass

from physgate.gate.units import UREG
from physgate.orchestrator.default_ignorable import RANGES
from physgate.reviewers.contract import criterion_words, issued_criteria
from physgate.unit_spelling import UnitSpellingError, require_bounded_spelling

#: The most a brief may hold, in bytes of UTF-8: several times the longest committed brief.
MAX_BRIEF_BYTES = 65_536
#: The longest line a brief may hold, in characters: several times the longest of a committed
#: brief. The patterns a brief's lines are read with, here and by the reviewers' contract, cost
#: the square of a line's length on a line written to make them, so a line is bounded before any
#: pattern reads it.
MAX_LINE = 4_000
#: The most criteria a brief may number.
MAX_CRITERIA = 200

#: How a source cites the interview, in words: the person's name as the interview was started
#: with it, the interview's id and the number of the person's message in its record.
STATED_FORM = "stated by NAME in intake ID, turn N"
_STATED = re.compile(
    r"^stated by (?P<name>.+) in intake (?P<intake>[A-Za-z0-9_-]{1,64}), "
    r"turn (?P<turn>[1-9][0-9]{0,5})$"
)
_STATED_HEAD = "stated by"

_HEADING = re.compile(r"^(?P<marks>#{1,6})\s+(?P<title>.+?)\s*$")
#: A numbered line, as the reviewers' contract reads one; held to its reading by a test.
_NUMBERED = re.compile(r"^\s*(?P<ref>\d+)[.)]\s+\S")
_CONTEXT = "context"
_CRITERIA = "acceptance criteria"

#: A reference to other criteria by number: its numbers are no figures of this criterion.
_REFERENCE = re.compile(r"\bcriteri(?:on|a)\s+\d+(?:(?:\s*,\s*|\s+(?:to|and)\s+)\d+)*", re.I)
#: A number, and the word after it: the figure's unit, if it is one.
_FIGURE = re.compile(r"(?<![\w.])(?P<number>\d+(?:\.\d+)?)(?:\s?(?P<unit>[^\s\d,;:()\[\]]+))?")
_NUMBER = re.compile(r"(?<![\w.])\d+(?:\.\d+)?")
_DECIMAL = re.compile(r"(?<![\w.])\d+\.\d+")
#: A bound in words before a number: the criterion sets a threshold.
_BOUND = re.compile(
    r"\b(?:at least|at most|not exceed|no more than|no less than|more than|less than|"
    r"greater than|within|up to)\s+[±+−-]?\d",
    re.I,
)
_TOLERANCE = "±"
_DIMENSIONLESS = "dimensionless"
#: How a unit sign of prose is spelt for the registry.
_SPELT = (("°", "deg"), ("%", "percent"), ("³", "**3"), ("²", "**2"))


def refused_character(text: str) -> str | None:
    """Why ``text`` holds a character that is refused, or ``None``; the line break is allowed.

    Refused: every control character but the line break; every format character, which holds
    the marks that change the direction text is read in; every code point Unicode lists as
    showing nothing (:data:`~physgate.orchestrator.default_ignorable.RANGES`); the line and
    paragraph separators; and code points with no meaning (surrogates, private use, unassigned).
    The character is named by its code point and never printed.
    """
    for at, char in enumerate(text):
        if char == "\n":
            continue
        code = ord(char)
        kind = unicodedata.category(char)
        if kind in ("Cc", "Cf", "Cs", "Co", "Cn", "Zl", "Zp") or any(
            low <= code <= high for low, high in RANGES
        ):
            return (
                f"character {at} is U+{code:04X}, one that is not shown or changes how text reads"
            )
    return None


def pint_reads(unit: str) -> bool:
    """Whether ``unit``, a word of prose, is a unit the registry reads.

    Spelt for the registry first (a degree sign, a per cent sign, a superscript power), then
    held to the spelling guard, so the registry is never handed arithmetic.
    """
    spelt = unit
    for sign, word in _SPELT:
        spelt = spelt.replace(sign, word)
    try:
        product = require_bounded_spelling(spelt)
    except UnitSpellingError:
        return False
    try:
        UREG.Unit(product)
    except Exception:  # noqa: BLE001 - pint raises many unrelated types for one fault
        return False
    return True


@dataclass(frozen=True)
class Criterion:
    """One acceptance criterion: its number, its statement and the parts of its source."""

    number: str
    statement: str
    sources: tuple[str, ...]

    @property
    def stated(self) -> tuple[re.Match[str], ...]:
        """The source parts that cite the interview in exactly :data:`STATED_FORM`."""
        found = (_STATED.fullmatch(part) for part in self.sources)
        return tuple(match for match in found if match is not None)

    @property
    def numbers(self) -> tuple[str, ...]:
        """Every number the statement states, but those that name other criteria."""
        return tuple(_NUMBER.findall(_REFERENCE.sub(" ", self.statement)))

    @property
    def units(self) -> tuple[str, ...]:
        """The word after each figure of the statement that the registry reads as a unit."""
        found = []
        for figure in _FIGURE.finditer(_REFERENCE.sub(" ", self.statement)):
            unit = (figure["unit"] or "").rstrip(".")
            if unit and pint_reads(unit):
                found.append(unit)
        return tuple(found)

    @property
    def sets_a_figure(self) -> bool:
        """Whether the statement sets a measured figure: a decimal, a tolerance or a bound."""
        said = _REFERENCE.sub(" ", self.statement)
        return (
            _TOLERANCE in said
            or _DECIMAL.search(said) is not None
            or _BOUND.search(said) is not None
        )


def _split(words: str) -> tuple[str, tuple[str, ...]] | None:
    """A criterion's statement and its source's parts, or ``None`` if it ends with no source."""
    # The sentence's full stop may follow the bracket, as the committed briefs write it.
    words = words.removesuffix(".")
    if not words.endswith("]"):
        return None
    opened = words.rfind("[")
    inside = words[opened + 1 : -1]
    if opened <= 0 or "]" in inside or not inside.strip():
        return None
    parts = tuple(part.strip() for part in inside.split(";") if part.strip())
    return words[:opened].strip(), parts


def criteria(markdown: str) -> tuple[Criterion, ...]:
    """The criteria of ``markdown`` that end with a source, in the brief's order."""
    found = []
    for number, words in criterion_words(markdown).items():
        split = _split(words)
        if split is not None:
            found.append(Criterion(number=number, statement=split[0], sources=split[1]))
    return tuple(found)


def _heading_problems(lines: list[str]) -> list[str]:
    headings = [
        (at, len(match["marks"]), match["title"].casefold())
        for at, match in ((at, _HEADING.fullmatch(line)) for at, line in enumerate(lines))
        if match is not None
    ]
    levels = [(level, title if level == 2 else "") for _, level, title in headings]
    if not headings or headings[0][0] != 0 or headings[0][1] != 1:
        return ["the first line is the brief's title, written `# Title`"]
    if levels[1:] != [(2, _CONTEXT), (2, _CRITERIA)]:
        return [
            "the brief holds its title, then `## Context`, then `## Acceptance criteria`, "
            "and no other heading"
        ]
    context = lines[headings[1][0] + 1 : headings[2][0]]
    if not any(line.strip() for line in context):
        return ["`## Context` holds no words"]
    return []


def _numbering_problems(markdown: str, lines: list[str]) -> list[str]:
    start = next(
        (
            at
            for at, line in enumerate(lines)
            if (match := _HEADING.fullmatch(line)) and match["title"].casefold() == _CRITERIA
        ),
        None,
    )
    if start is None:
        return []
    refs = issued_criteria(markdown) or ()
    numbered = [m["ref"] for m in (_NUMBERED.match(line) for line in lines[start + 1 :]) if m]
    expected = [str(n) for n in range(1, len(numbered) + 1)]
    if not numbered:
        return ["`## Acceptance criteria` numbers no criterion"]
    if len(numbered) > MAX_CRITERIA:
        return [f"the brief numbers more than {MAX_CRITERIA} criteria"]
    if numbered != expected or list(refs) != expected:
        return ["the acceptance criteria are numbered 1, 2, 3 and so on, each number once"]
    worded = criterion_words(markdown)
    if list(worded) != expected:
        return ["an acceptance criterion's words cannot be read by its number"]
    # A line beneath the heading that belongs to no criterion: words after a blank line.
    current = False
    for line in lines[start + 1 :]:
        if _NUMBERED.match(line):
            current = True
        elif not line.strip():
            current = False
        elif not current:
            return ["beneath `## Acceptance criteria` every line belongs to a numbered criterion"]
    return []


def _criterion_problems(markdown: str) -> list[str]:
    problems = []
    sourced = {one.number: one for one in criteria(markdown)}
    for number in criterion_words(markdown):
        one = sourced.get(number)
        if one is None:
            problems.append(f"criterion {number} does not end with its source in square brackets")
            continue
        if not one.statement:
            problems.append(f"criterion {number} states nothing before its source")
        if one.sets_a_figure and not one.units and _DIMENSIONLESS not in one.statement.casefold():
            problems.append(
                f"criterion {number} sets a figure and writes none with a unit that can be "
                "read, and does not say it is dimensionless"
            )
        for part in one.sources:
            if part.casefold().startswith(_STATED_HEAD) and _STATED.fullmatch(part) is None:
                problems.append(
                    f"criterion {number} cites the interview in another form than `{STATED_FORM}`"
                )
    return problems


def brief_problems(markdown: str) -> tuple[str, ...]:
    """Why ``markdown`` is not a brief in the form a run may be started on; empty if it is one.

    The characters and the size are judged first and alone: a text that fails them is read no
    further.
    """
    if len(markdown.encode("utf-8", errors="replace")) > MAX_BRIEF_BYTES:
        return (f"the brief is longer than {MAX_BRIEF_BYTES} bytes",)
    refused = refused_character(markdown)
    if refused is not None:
        return (f"the brief's {refused}",)
    lines = markdown.split("\n")
    if any(len(line) > MAX_LINE for line in lines):
        return (f"a line of the brief is longer than {MAX_LINE} characters",)
    headings = _heading_problems(lines)
    if headings:
        return tuple(headings)
    numbering = _numbering_problems(markdown, lines)
    if numbering:
        return tuple(numbering)
    return tuple(_criterion_problems(markdown))


def intake_problems(
    markdown: str,
    *,
    operator: str,
    intake_id: str,
    messages: Mapping[int, str],
    quoted: Collection[int],
) -> tuple[str, ...]:
    """Why a source of ``markdown`` that cites the interview does not hold to it; empty if all do.

    ``messages`` are the person's recorded messages by their number in the interview's record,
    and ``quoted`` the numbers of those a quote of this brief was checked against. A source in
    :data:`STATED_FORM` must name ``operator`` and ``intake_id`` and a message that is in both.
    Where a criterion cites nothing but the interview, each number it states must be a number
    one of the messages it cites holds: the value is the person's, not the writer's.
    """
    problems = []
    for one in criteria(markdown):
        cited: list[int] = []
        for match in one.stated:
            turn = int(match["turn"])
            if match["name"] != operator or match["intake"] != intake_id:
                problems.append(
                    f"criterion {one.number} cites another person or another interview than "
                    "this one"
                )
            elif turn not in messages:
                problems.append(
                    f"criterion {one.number} cites turn {turn}, which is no message of the "
                    "person's in this interview"
                )
            elif turn not in quoted:
                problems.append(
                    f"criterion {one.number} cites turn {turn}, and no quote of that message "
                    "came with the brief"
                )
            else:
                cited.append(turn)
        if not cited or len(one.stated) != len(one.sources) or len(cited) != len(one.stated):
            continue
        held = {number for turn in cited for number in _NUMBER.findall(messages[turn])}
        missing = sorted(set(one.numbers) - held)
        if missing:
            problems.append(
                f"criterion {one.number} cites only the interview and states "
                f"{', '.join(missing)}, which the cited message does not hold"
            )
    return tuple(problems)
