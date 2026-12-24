"""Lines of a design's own documents, made ready to be quoted at the step they belong to.

An AI says where they stand: the file, the first line and the last. It writes no word of them.
What it points at is read here, out to the whole it is a part of, and that is quoted whole or not
at all:

- a paragraph; an item of a list, with all that is under it, the items it is under and the paragraph
  that begins the list; or a row of a table, with each cell that is not empty behind the head of
  its column, and the paragraph that begins the table;
- the headings above it, but for one that only says which part of a document this is
  (:func:`_only_structure`);
- a paragraph before it that ends with a colon, or with no full stop.

What stands beside it and may be about it refuses it, unless it was pointed at too
(:func:`_beside`). So nothing that could turn the words round is left out in silence. The marks of
the layout are taken off. The name of a file, of a record or of a symbol is cut, and "\u2026" stands
in its place: never for a number, and never for a name that says something. What is left passes the
rules of :mod:`physgate.build.guide.quotes`, or the reader is told where the lines are.
"""

from __future__ import annotations

import re
from collections.abc import Collection, Iterable
from dataclasses import dataclass

from physgate.build.guide.cutting import comes_before
from physgate.build.guide.quotes import LEFT_OUT, NO_NAMES, Names, is_electrical, quote_faults
from physgate.build.guide.schema import DesignNote, FromRun
from physgate.build.guide.vocabulary import OF_A_DOCUMENT, OF_A_TITLE, SMALL_WORDS
from physgate.build.guide.writer.facts import _Held
from physgate.build.guide.writer.work import Sources

#: The most lines a note points at.
MOST_LINES = 12
_FENCE = re.compile(r"^\s*(?:```|~~~)")
_ITEM = re.compile(r"^\s*(?:[-*+]|\d{1,2}[.)])\s+")
_REMARK = re.compile(r"^\s*(?:#+|//+)\s?")
#: A remark behind a line of code.
_BEHIND = re.compile(r"\s(?:#|//)")
_CODE = (".py", ".cpp", ".h", ".hpp", ".ini", ".toml")
#: The line under a heading that has no sign before it, and a line drawn across the page.
_RULED = re.compile(r"\s*(?:=+|-{2,}|(?:[-*_] ?){3,})\s*")
#: Stands in a line that no quote can show, for code, a comment or words of someone else. It is no
#: sign that a quote may have, so it refuses whatever it is a part of.
_NO_TEXT = "\x00"
_MARKS = (
    # Where a link leads is said too, and is cut like any other name.
    (re.compile(r"\[([^\]]+)\]\(([^)]*)\)"), r"\1 (\2)"),
    (re.compile(r"\*\*(.+?)\*\*"), r"\1"),
    (re.compile(r"(?<![\w*])\*(\S(?:[^*]*\S)?)\*(?![\w*])"), r"\1"),
    (re.compile(r"`([^`]*)`"), r"\1"),
    # A product of units, as N*m, is written with the sign for it.
    (re.compile(r"(?<=[A-Za-z])\*(?=[A-Za-z])"), "\u00b7"),
    (re.compile(r"\^2\b"), "\u00b2"),
    (re.compile(r"\^3\b"), "\u00b3"),
    (re.compile(r"\+-"), "\u00b1"),
)

# -- names that are cut ----------------------------------------------------------------------------

_PLACE = r"\u00a7 ?\d+(?:\.\d+)*"
#: The name of a file, a record or a symbol: letters that tell a builder nothing.
_NAMED = re.compile(
    r"(?<![\w/.:@-])(?:"
    # A path or a file, of an ending that a design's own files have.
    r"(?:[\w-]+/)*[\w-]+\.(?:py|md|json|tsv|csv|step|stl|toml|ini|cpp|h|hpp|yaml|yml|txt|glb|net)"
    # A symbol, and a node of the design's own records.
    r"|[A-Za-z][A-Za-z0-9]*(?:\.?[A-Za-z0-9]*_[A-Za-z0-9]+)+(?:\.[A-Za-z_]+)*(?:\(\))?"
    r"|(?:mechanical|electrical|control|firmware|integration|sizing|sensing|simulation)"
    r"(?:\.[a-z][a-z0-9_]*)+"
    # A place in a document, by its sign, and what the design calls a joint.
    rf"|(?:(?:std|standard) )?{_PLACE}(?:(?:, | to | and |-|\u2013){_PLACE})*"
    r"|J\d{1,2}(?:(?:, | to | and |-)J\d{1,2})*"
    r")(?![\w/@]|\.\d| ?(?:mm|cm|deg|degrees?|N|kg|g|s|min|%)\b)",
)
_FILE = re.compile(r"[\w/-]+\.[a-z]+")
#: What the last word of a symbol says where it stands for a figure.
_UNITS = "mm cm m deg rad n nm mpa gpa kg g s min hz v a w pct percent"
_FIGURES = frozenset(_UNITS.split())
_TURNS = re.compile(
    r"\b(?:no|not|none|never|nor|neither|cannot|without|avoid\w*|forbid\w*|prohibit\w*"
    r"|don|dont|except|unless|instead|rather than|stop|skip|omit\w*|refrain|beware"
    r"|danger\w*|wrong\w*|bad|mistakes?|incorrect\w*|errors?|open (?:points?|items?))\b"
    r"|n['\u2019]t\b",
    re.IGNORECASE,
)


def _cut(text: str) -> str:
    """``text`` with "\u2026" for each name of a file, a record or a symbol.

    A name that says something is no name to leave out in silence: one with a small word in it, as
    "if" or "before", one that says "not", one of something electrical, and one that stands for a
    figure. It stays, and the quote is refused with it.
    """

    def left_out(found: re.Match[str]) -> str:
        name = found[0]
        words = [one.casefold() for one in re.findall(r"[A-Z]?[a-z]+|[A-Z]+", name)]
        said = " ".join(words)
        speaks = any(len(one) > 1 and one in SMALL_WORDS for one in words)
        figure = "_" in name and not _FILE.fullmatch(name) and (
            words[-1] in _FIGURES or re.search(r"\d", name) is not None
        )  # fmt: skip
        lists = re.match(r"J\d|(?:std |standard )?\u00a7", name) is not None
        turns = _TURNS.search(said) or is_electrical(said)
        return name if not lists and (speaks or figure or turns) else LEFT_OUT

    text = _NAMED.sub(left_out, text)
    return re.sub(rf"{LEFT_OUT}(?:(?:,|;| to| and)? {LEFT_OUT})+", LEFT_OUT, text)


class Pointed(_Held):
    """Lines of a document that a builder must know, by their numbers."""

    file: str
    # A line that is not there costs the note, and never the answer.
    first: int
    last: int


class NoteError(ValueError):
    """The lines may not be quoted: why, for the record of the call."""


class NotThereError(NoteError):
    """There are no such lines, so nobody can be sent to them either."""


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


def _cells(line: str) -> list[str]:
    return [one.strip() for one in line.strip().removeprefix("|").removesuffix("|").split("|")]


# -- a document in blocks --------------------------------------------------------------------------


@dataclass(frozen=True)
class _Block:
    """A heading, a table, a paragraph, or an item of a list with the lines that go on with it."""

    kind: str
    first: int
    last: int
    indent: int
    texts: tuple[str, ...]

    @property
    def text(self) -> str:
        """The words of it; of a table those of its last row."""
        return self.texts[-1] if self.kind == "row" else " ".join(self.texts)

    @property
    def level(self) -> int:
        """How deep a heading is."""
        return len(self.texts[0]) - len(self.texts[0].lstrip("#"))


def _blocks(lines: list[str]) -> list[_Block]:
    found: list[_Block] = []
    at = 0
    while at < len(lines):
        kind = _kind(lines[at])
        end = at
        if kind == "empty" or (kind != "row" and _RULED.fullmatch(lines[at])):
            at += 1
            continue
        goes_on = {"row": "row", "item": "text", "text": "text"}.get(kind)
        under = ""
        while end + 1 < len(lines) and _kind(lines[end + 1]) == goes_on:
            end += 1
            if kind != "row" and _RULED.fullmatch(lines[end]):
                under = "# " if "=" in lines[end] else "## "
                break
        held = lines[at : end + 1 - bool(under)]
        texts = [" ".join(_ITEM.sub("", one).split()) for one in held]
        if under:
            kind, texts = "heading", [under + " ".join(texts)]
        indent = len(lines[at]) - len(lines[at].lstrip())
        found.append(_Block(kind, at, end, indent, tuple(texts)))
        at = end + 1
    return found


# -- what belongs to a block -----------------------------------------------------------------------

#: What a paragraph says that may be about the one right after it.
_POINTS_ON = re.compile(
    r"\b(?:below|following|follow|follows|next|these|this|only|if|unless|except)\b", re.IGNORECASE
)
#: What it says of all that comes after it, and what of that sets a condition.
_POINTS_FAR = re.compile(r"\b(?:below|following|follow|follows|next)\b", re.IGNORECASE)
_SETS = re.compile(r"\b(?:only|if|unless|except|until|when)\b", re.IGNORECASE)
#: How a paragraph begins that is about the one before it.
_POINTS_BACK = re.compile(
    r"\W*(?:this|that|these|those|it|they|but|however|only|if|unless|except|not|never)\b",
    re.IGNORECASE,
)


def _headings(blocks: list[_Block], at: int) -> list[int]:
    """The headings that a block stands under, the furthest first."""
    found: list[int] = []
    for n in range(at - 1, -1, -1):
        one = blocks[n]
        if one.kind == "heading" and (not found or one.level < blocks[found[0]].level):
            found.insert(0, n)
    return found


def _unit(blocks: list[_Block], at: int) -> set[int]:
    """The blocks that the one at ``at`` is a whole with, but for its headings."""
    one = blocks[at]
    found = {at}
    if one.kind == "item":
        # All that is under it, and what it is under.
        for n in range(at + 1, len(blocks)):
            if blocks[n].kind == "heading" or blocks[n].indent <= one.indent:
                break
            found.add(n)
    begins, inside = at, one.indent
    if one.kind == "item" or inside:
        for n in range(at - 1, -1, -1):
            other = blocks[n]
            if other.kind == "heading":
                break
            if other.kind == "item":
                if other.indent < inside:
                    found.add(n)
                    inside = other.indent
            elif other.indent < inside or not other.indent:
                break
            begins = n
    before = begins - 1
    # The paragraph that begins the list or the table, or a label: one with no full stop.
    while before >= 0 and blocks[before].kind == "text":
        listed = blocks[before + 1].kind in ("item", "row")
        if not listed and re.search(r"[.!?)]$", blocks[before].text):
            break
        found.add(before)
        before -= 1
    return found


def _beside(blocks: list[_Block], shown: set[int]) -> None:
    """Hold that nothing beside the blocks that are ``shown`` is about them, and is not shown.

    Raises:
        NoteError: something is, or may be.
    """
    for at in sorted(shown):
        if blocks[at].kind == "heading":
            continue
        above = {*_headings(blocks, at), -1}
        own = -1
        for n in range(at):
            if blocks[n].kind == "heading":
                own = n
            elif own in above and n not in shown:
                said = blocks[n].text
                far = _POINTS_FAR.search(said) and (_SETS.search(said) or _TURNS.search(said))
                if far or (n == at - 1 and _POINTS_ON.search(said)):
                    msg = f'what stands before them may be about them: "{said[:80]}"'
                    raise NoteError(msg)
        after = at + 1
        if after < len(blocks) and after not in shown and blocks[after].kind != "heading":
            said_after = blocks[after].text
            if _POINTS_BACK.match(said_after):
                msg = f'what stands after them may be about them: "{said_after[:80]}"'
                raise NoteError(msg)


#: What the program that ran the design puts behind the title of a record.
_SUBTASK = re.compile(r"\s*\(subtask [a-z]+-[0-9a-f]+\)$")
#: A bracket in a heading that only says where more is: places in a document, and files.
_MORE_AT = re.compile(
    rf"\((?:(?:(?:std )?{_PLACE}|`?[\w-]+\.(?:py|md|tsv|csv|json)`?)(?:, | and )?)+\)"
)
#: The number of a heading, and the number of what a heading names.
_NUMBERED = re.compile(r"^\d{1,2}(?:\.\d{1,2})*[.)]\s|\b(?:checklist|section|criterion) \d{1,2}\b")


def _only_structure(block: _Block, names: Names) -> bool:
    """Whether a heading only says which part of a document this is, and nothing of the work.

    That is known where each word of it is one of a short fixed list. The title of a record, in the
    first line and with the mark of the subtask that wrote it, may name the design's parts too.
    """
    text = block.texts[0].strip("#").strip()
    known = OF_A_DOCUMENT
    if block.first == 0 and block.level == 1 and _SUBTASK.search(text):
        text = _SUBTASK.sub("", text)
        parts = (*names.parts, *names.electrical)
        known |= OF_A_TITLE | {one for name in parts for one in re.findall(r"[a-z]{3,}", name)}
        known -= SMALL_WORDS - OF_A_DOCUMENT - OF_A_TITLE
    text = _MORE_AT.sub(" ", _NUMBERED.sub(" ", text))
    if re.fullmatch(r"[A-Za-z ,.:;()-]*", text) is None:
        return False
    return all(one.casefold() in known for one in re.findall(r"[A-Za-z]+", text))


# -- the words of it -------------------------------------------------------------------------------

#: The heads of a column that only counts the rows of its table.
_COUNTS = frozenset({"#", "no", "no.", "nr", "nr.", "step"})


def _row(block: _Block, at: int) -> str:
    """The cells of a table's row that are not empty, each behind the head of its column.

    The number of the row is left out, where the column does no more than count from one.

    Raises:
        NoteError: the row cannot be read with its heads.
    """
    heads, cells = _cells(block.texts[0]), _cells(block.texts[at])
    rows = [_cells(one) for one in block.texts[2:]]
    ruled = len(block.texts) > 1 and re.fullmatch(r"[|:\- ]+", block.texts[1])
    if at < 2 or not ruled or len(heads) != len(cells):  # noqa: PLR2004 - the head and its line
        msg = "the row cannot be read with the heads of its columns"
        raise NoteError(msg)
    counts = heads[0].casefold() in _COUNTS and [one[0] for one in rows] == [
        str(n + 1) for n in range(len(rows))
    ]
    kept = [
        f"{head}: {one}" if head else one
        for n, (head, one) in enumerate(zip(heads, cells, strict=True))
        if one and not (n == 0 and counts)
    ]
    return "; ".join(kept)


def _taken(lines: list[str], first: int, last: int, names: Names) -> str:
    """What the lines from ``first`` to ``last`` are a part of, whole. Lines count from 0.

    Raises:
        NoteError: something that belongs to it cannot stand with it.
    """
    blocks = _blocks(lines)
    asked = [
        at for at, one in enumerate(blocks)
        if one.last >= first and one.first <= last and one.kind != "heading"
    ]  # fmt: skip
    shown = {one for at in asked for one in _unit(blocks, at)}
    _beside(blocks, shown)
    above = {n for at in shown for n in _headings(blocks, at)}
    found: list[str] = []
    for at in sorted(shown | above):
        block = blocks[at]
        if block.kind == "heading":
            if _only_structure(block, names):
                continue
            text = block.texts[0].strip("#").strip()
            text += "" if re.search(r"[.:!?]$", text) else ":"
        elif block.kind == "row":
            rows = range(max(first, block.first), min(last, block.last) + 1)
            # The heads of the columns are said with each row.
            held = [one - block.first for one in rows if one - block.first > 1 or len(rows) == 1]
            text = ". ".join(_row(block, one) for one in held)
        else:
            text = block.text
            if block.kind == "text" and at not in asked and re.search(r"[\w`*\"]$", text):
                text += ":"
        if text.endswith(":") and _TURNS.search(_plain(text)):
            msg = f'what they stand under holds a not: "{text[:80]}"'
            raise NoteError(msg)
        if found and re.search(r"[^.,:;!?]$", found[-1]):
            found[-1] += "."
        found.append(text)
    return " ".join(one for one in found if one)


def _plain(text: str) -> str:
    """``text`` without the marks of its layout."""
    for pattern, by in _MARKS:
        text = pattern.sub(by, text)
    return " ".join(text.split())


def _of_text(lines: Iterable[str]) -> list[str]:
    """The lines of a document, with those marked that are no words of its own.

    That is code, a picture, what stands in a comment that no page shows, and words of someone else.
    """
    found: list[str] = []
    fenced = hidden = False
    for line in lines:
        fence = not hidden and _FENCE.match(line) is not None
        begins = not fenced and not fence and "<!--" in line
        ends = "-->" in line
        other = line.lstrip().startswith(">") or "![" in line
        marked = fence or fenced or hidden or begins or other
        found.append(_NO_TEXT if marked else line)
        fenced ^= fence
        hidden = (hidden or begins) and not (ends and line.rfind("-->") > line.rfind("<!--"))
    return found


def _of_code(lines: Iterable[str]) -> list[str]:
    """The remarks of a program, each in its line. One behind a line of code cannot be shown."""
    return [
        _REMARK.sub("", one) if _REMARK.match(one) else _NO_TEXT if _BEHIND.search(one) else ""
        for one in lines
    ]


def noted(
    sources: Sources, one: Pointed, shown: Collection[str], names: Names = NO_NAMES
) -> DesignNote:
    """The quote of what the lines ``one`` points at are a part of.

    ``shown`` are the files its reader was given, and ``names`` those of the guide's parts.

    Raises:
        NotThereError: they are no lines it was shown.
        NoteError: they may not stand in a guide.
    """
    where = f"lines {one.first} to {one.last} of {one.file}"
    if one.file not in shown:
        msg = f"{one.file} is no document that this prompt shows"
        raise NotThereError(msg)
    lines = sources.lines(one.file)
    if not 1 <= one.first <= one.last <= len(lines):
        msg = f"the design has no {where}"
        raise NotThereError(msg)
    if one.last - one.first >= MOST_LINES:
        msg = f"{where}: a quote takes {MOST_LINES} lines at the most"
        raise NoteError(msg)
    # Of a program only its remarks are words to a reader.
    lines = _of_code(lines) if one.file.endswith(_CODE) else _of_text(lines)
    if any(_NO_TEXT in line for line in lines[one.first - 1 : one.last]):
        msg = f"{where}: they are code or a comment, and no text"
        raise NoteError(msg)
    try:
        text = _cut(_plain(_taken(lines, one.first - 1, one.last - 1, names)))
        if text.endswith(":"):
            msg = "they end before the list that they begin: point at its lines too"
            raise NoteError(msg)  # noqa: TRY301
        if why := quote_faults(text, names):
            raise NoteError("; ".join(why))  # noqa: TRY301
    except NoteError as exc:
        msg = f"{where} may not be quoted: {exc}"
        raise NoteError(msg) from exc
    source = FromRun(kind="run", file=one.file)
    return DesignNote(source=source, text=text, before=comes_before(text))
