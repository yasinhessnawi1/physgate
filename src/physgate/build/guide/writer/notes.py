"""Lines of a design's own documents, made ready to be quoted at the step they belong to.

An AI says where they stand: the file, the first line and the last. It writes no word of them.
What it points at is read here, out to whole sentences, for half a sentence may say the opposite
of the whole one. The marks of its layout are taken off, and what stands in brackets goes where it
names a record or a file. What is left passes the rules of :mod:`physgate.build.guide.quotes`, or
it is not shown.
"""

from __future__ import annotations

import re
from collections.abc import Collection

from physgate.build.guide.quotes import OF_ITS_RECORDS, quote_faults
from physgate.build.guide.schema import DesignNote, FromRun
from physgate.build.guide.writer.facts import _Held
from physgate.build.guide.writer.work import Sources

#: The most lines one quote is taken from.
MOST_LINES = 12
_FENCE = re.compile(r"^\s*(?:```|~~~)")
_ITEM = re.compile(r"^\s*(?:[-*+]|\d{1,2}[.)])\s+")
_COMMENT = re.compile(r"^\s*(?:#+|//+)\s?")
_CODE = (".py", ".cpp", ".h", ".hpp", ".ini", ".toml")
_MARKS = (
    (re.compile(r"!\[[^\]]*\]\([^)]*\)"), ""),
    (re.compile(r"\[([^\]]+)\]\([^)]*\)"), r"\1"),
    (re.compile(r"\*\*(.+?)\*\*"), r"\1"),
    (re.compile(r"(?<![\w*])\*(\S(?:[^*]*\S)?)\*(?![\w*])"), r"\1"),
    (re.compile(r"`([^`]*)`"), r"\1"),
    # A product of units, as N*m, is written with the sign for it.
    (re.compile(r"(?<=[A-Za-z])\*(?=[A-Za-z])"), "\u00b7"),
    (re.compile(r"\^2\b"), "\u00b2"),
    (re.compile(r"\^3\b"), "\u00b3"),
    (re.compile(r"\+-"), "\u00b1"),
)
_BRACKETS = re.compile(r"\s*\([^()]*\)")
_ENDS = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"\u201c(])")


class Pointed(_Held):
    """Lines of a document that a builder must know, by their numbers."""

    file: str
    # A line that is not there costs the note, and never the answer.
    first: int
    last: int


class NoteError(ValueError):
    """The lines may not be quoted: why, for the record of the call."""


def _kind(line: str) -> str:
    """Whether a line is empty, or a heading, a row of a table, a list's item or running text."""
    said = line.strip()
    if not said:
        return "empty"
    if said.startswith("|"):
        return "row"
    if said.startswith("#"):
        return "heading"
    return "item" if _ITEM.match(line) else "text"


#: The heads of a table's columns that say where a figure is from, and not what to do.
_FROM = re.compile(r"(?:source|basis|evidence|reference|record|where)s?\b", re.IGNORECASE)


def _cells(line: str) -> list[str]:
    return [one.strip() for one in line.strip().strip("|").split("|")]


def _row(lines: list[str], at: int) -> str:
    """The cells of a table's row that tell of the thing, without those on where it is from."""
    top = at
    while top and _kind(lines[top - 1]) == "row":
        top -= 1
    heads, cells = _cells(lines[top]), _cells(lines[at])
    if at == top or len(heads) != len(cells):
        heads = [""] * len(cells)
    return "; ".join(
        one
        for head, one in zip(heads, cells, strict=True)
        if re.search(r"[A-Za-z]", one) and _FROM.match(head) is None
    )


def around(sources: Sources, one: Pointed) -> str:
    """The item or the paragraph that the lines of a note are in, with what begins it."""
    lines = sources.lines(one.file)
    start = max(0, min(one.first, len(lines)) - 1)
    while start and _kind(lines[start]) != "heading" and not re.match(r"\d{1,2}[.)]", lines[start]):
        start -= 1
    return " ".join(" ".join(lines[start : one.last]).split())


def _blocks(lines: list[str], first: int, last: int) -> list[str]:
    """The paragraphs, items and rows that the lines from ``first`` to ``last`` are part of.

    Each is the lines asked for and the rest of the sentences they are in. Lines count from 0.
    """
    found: list[str] = []
    at = first
    while at <= last:
        kind = _kind(lines[at])
        if kind in ("empty", "heading"):
            at += 1
            continue
        start = end = at
        if kind != "row":
            while _kind(lines[start]) == "text" and start and _kind(lines[start - 1]) in (
                "text", "item",
            ):  # fmt: skip
                start -= 1
            while end + 1 < len(lines) and _kind(lines[end + 1]) == "text":
                end += 1
        found.append(
            _row(lines, at)
            if kind == "row"
            else _sentences(lines[start : end + 1], max(first, start) - start, last - start)
        )
        at = end + 1
    return [one for one in found if one]


def _sentences(block: list[str], first: int, last: int) -> str:
    """The sentences of a block that the lines from ``first`` to ``last`` of it have a part of."""
    texts = [" ".join(_ITEM.sub("", one).split()) for one in block]
    before = len(" ".join(texts[:first])) + (first > 0)
    upto = len(" ".join(texts[: last + 1]))
    whole, at = " ".join(texts), 0
    kept: list[str] = []
    for one in _ENDS.split(whole):
        start = whole.index(one, at)
        at = start + len(one)
        if start < upto and at > before:
            kept.append(one)
    return " ".join(kept)


def _is_talk(inside: str) -> bool:
    """Whether a bracket does no more than name a record, or say how the design came to be.

    One with a "not" or a figure of its own may turn what stands before it round. It stays, and
    the quote is refused with it.
    """
    found = set(quote_faults(f"{inside} is on the part."))
    turns = re.search(
        r"\b(?:not|no|never|only|except|unless|until|but|without|before|after)\b"
        r"|\d ?(?:mm|cm|deg|g|kg|%|N)\b",
        inside,
        re.IGNORECASE,
    )
    return bool(found) and found <= OF_ITS_RECORDS and turns is None


def _plain(text: str) -> str:
    """``text`` without the marks of its layout, and without brackets that name a record."""
    for pattern, by in _MARKS:
        text = pattern.sub(by, text)
    text = _BRACKETS.sub(lambda one: "" if _is_talk(one[0].strip(" ()")) else one[0], text)
    return " ".join(text.split()).strip()


def noted(sources: Sources, one: Pointed, shown: Collection[str]) -> DesignNote:
    """The quote of the lines ``one`` points at. ``shown`` are the files its reader was given.

    Raises:
        NoteError: they are no text it was shown, or they may not stand in a guide.
    """
    where = f"lines {one.first} to {one.last} of {one.file}"
    if one.file not in shown:
        msg = f"{one.file} is no document that this prompt shows"
        raise NoteError(msg)
    lines = sources.lines(one.file)
    if not 1 <= one.first <= one.last <= len(lines):
        msg = f"the design has no {where}"
        raise NoteError(msg)
    if one.last - one.first >= MOST_LINES:
        msg = f"{where}: a quote takes {MOST_LINES} lines at the most"
        raise NoteError(msg)
    fences = [at for at, line in enumerate(lines[: one.last]) if _FENCE.match(line)]
    if len(fences) % 2 or any(at >= one.first - 1 for at in fences):
        msg = f"{where}: they are code, and no text"
        raise NoteError(msg)
    if one.file.endswith(_CODE):
        # Of a program only its remarks are words to a reader.
        lines = [_COMMENT.sub("", line) if _COMMENT.match(line) else "" for line in lines]
    text = _plain(" ".join(_blocks(lines, one.first - 1, one.last - 1)))
    if text.endswith(":"):
        msg = f"{where} end before the list that they begin: point at its lines too"
        raise NoteError(msg)
    why = quote_faults(text)
    if why:
        msg = f"{where} may not be quoted: {'; '.join(why)}"
        raise NoteError(msg)
    return DesignNote(source=FromRun(kind="run", file=one.file), text=text)
