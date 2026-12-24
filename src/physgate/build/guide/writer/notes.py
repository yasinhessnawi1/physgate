"""Lines of a design's own documents, made ready to be quoted at the step they belong to.

An AI says where they stand: the file, the first line and the last. It writes no word of them.
What it points at is read here, out to whole sentences, for half a sentence may say the opposite
of the whole one. What stands before it is read too: the headings, the head of a column, the
sentence that begins a list or comes before a paragraph. Where that holds a "not" or a doubt, or is
no plain English, the lines may mean the opposite of what they say, and are no quote.

The marks of the layout are taken off. The name of a file, of a record or of a symbol is cut, and
"\u2026" stands in its place. Nothing else is left out: a bracket is quoted as it stands. What is
left passes the rules of :mod:`physgate.build.guide.quotes`, or it is not shown.
"""

from __future__ import annotations

import re
from collections.abc import Collection
from dataclasses import dataclass

from physgate.build.guide.cutting import comes_before
from physgate.build.guide.quotes import LEFT_OUT, NO_NAMES, Names, is_electrical, quote_faults
from physgate.build.guide.schema import DesignNote, FromRun
from physgate.build.guide.vocabulary import OF_A_HEADING
from physgate.build.guide.writer.facts import _Held
from physgate.build.guide.writer.work import Sources

#: The most lines one quote is taken from.
MOST_LINES = 12
_FENCE = re.compile(r"^\s*(?:```|~~~)")
_ITEM = re.compile(r"^\s*(?:[-*+]|\d{1,2}[.)])\s+")
_COMMENT = re.compile(r"^\s*(?:#+|//+)\s?")
#: A remark behind a line of code.
_BEHIND = re.compile(r"\s(?:#|//)\s*(.*)$")
#: What marks such a remark: it goes on in no other line.
_ALONE = "\x00"
_CODE = (".py", ".cpp", ".h", ".hpp", ".ini", ".toml")
_MARKS = (
    (re.compile(r"\[([^\]]+)\]\([^)]*\)"), r"\1"),
    (re.compile(r"\*\*(.+?)\*\*"), r"\1"),
    (re.compile(r"(?<![\w*])\*(\S(?:[^*]*\S)?)\*(?![\w*])"), r"\1"),
    # A product of units, as N*m, is written with the sign for it.
    (re.compile(r"(?<=[A-Za-z])\*(?=[A-Za-z])"), "\u00b7"),
    (re.compile(r"\^2\b"), "\u00b2"),
    (re.compile(r"\^3\b"), "\u00b3"),
    (re.compile(r"\+-"), "\u00b1"),
)
_PICTURE = re.compile(r"!\[[^\]]*\]\([^)]*\)")
#: Where a sentence ends. The point of "p. 9" or of "Fig. 3" ends none.
_ENDS = re.compile(
    r"(?<=[.!?])(?<!\bp\.)(?<!\bpp\.)(?<!\bNo\.)(?<!\bFig\.)(?<!\be\.g\.)(?<!\bi\.e\.)"
    r"\s+(?=[A-Z0-9\"\u201c(\u2026])"
)

# -- names that are cut ----------------------------------------------------------------------------

_RECORD = r"(?:std|standard|TFSR|TM|RP-\d+|section|sec\.|brief|ibid\.?|Table|Fig\.)"
#: The name of a file, a record or a symbol: letters that tell a builder nothing.
_NAMED = re.compile(
    r"(?<![\w/.:@-])(?:"
    # A path or a file, of an ending that a design's own files have.
    r"(?:[\w-]+/)*[\w-]+\.(?:py|md|json|tsv|csv|step|stl|toml|ini|cpp|h|hpp|yaml|yml|txt|glb|net)"
    # A symbol, and a node of the design's own records.
    r"|[A-Za-z][A-Za-z0-9]*(?:\.?[A-Za-z0-9]*_[A-Za-z0-9]+)+(?:\.[A-Za-z_]+)*(?:\(\))?"
    r"|(?:mechanical|electrical|control|firmware|integration|sizing|sensing|simulation)"
    r"(?:\.[a-z][a-z0-9_]*)+"
    # A place in a document, and what the design calls a joint.
    rf"|(?:{_RECORD} ?)?(?:\u00a7 ?[\dA-Z][\d.]*)(?: ?(?:,|to|and|-|\u2013) ?\u00a7? ?\d[\d.]*)*"
    rf"|{_RECORD} (?:p\. ?)?(?:\d[\d.]*|[IVX]+\b)(?:, (?:Table|Fig\.) (?:\d+|[IVX]+))?"
    r"|RP-\d+|ibid\."
    r"|J\d{1,2}(?:(?:, | to | and |-)J\d{1,2})*"
    r")(?![\w/@])",
)
#: What is written as code and has no space in it, where it is no plain word.
_AS_CODE = re.compile(r"`([^`]*)`")
_TURNS = re.compile(
    r"\b(?:no|not|none|never|nor|neither|cannot|without|avoid\w*|forbid\w*|prohibit\w*"
    r"|do_?not|don|dont|except|unless|instead|rather than|stop|skip|omit\w*|refrain|beware"
    r"|danger\w*|wrong\w*|bad|mistakes?|incorrect\w*|errors?)\b|n['\u2019]t\b",
    re.IGNORECASE,
)
_DOUBTS = re.compile(
    r"\b(?:assum\w*|maybe|perhaps|possibl[ey]|probabl[ey]|might|could|unverified|unsure|uncertain"
    r"|unclear|unknown|unresolved|tbd|todo|open (?:items?|points?|questions?|issues?)|propos\w+"
    r"|consider\w*|alternatives?|options?|ideas?|draft\w*|reject\w*|withdr[ae]w\w*|supersed\w*"
    r"|dropped|discard\w*|abandon\w*|fail\w*|previous\w*|former\w*|old|earlier|obsolete|attempts?"
    r"|chang(?:e|es|ed) (?:in|since|from|after)|history|reviewer?s?|findings?|used to)\b",
    re.IGNORECASE,
)


def _cut(text: str) -> str:
    """``text`` with "\u2026" for each name of a file, a record or a symbol.

    A name that itself says "not", or that is of something electrical, is no name to leave out in
    silence. It stays, and the quote is refused with it.
    """

    def left_out(name: str) -> str:
        said = " ".join(re.split(r"[^A-Za-z]+|(?<=[a-z])(?=[A-Z])", name))
        return name if _TURNS.search(said) or is_electrical(said) else LEFT_OUT

    def of_code(found: re.Match[str]) -> str:
        inside = found[1].strip()
        plain = re.fullmatch(r"[A-Za-z]+(?: .*)?|\d.*", inside) or " " in inside
        return inside if plain or not inside else left_out(inside)

    text = _AS_CODE.sub(of_code, text)
    text = _NAMED.sub(lambda found: left_out(found[0]), text)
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
    if line.startswith(_ALONE):
        return "remark"
    if said.startswith("|"):
        return "row"
    if said.startswith("#"):
        return "heading"
    return "item" if _ITEM.match(line) else "text"


#: The heads of a table's columns that say where a figure is from, and not what to do.
_FROM = re.compile(r"(?:source|basis|evidence|reference|record|where)s?\b", re.IGNORECASE)


def _cells(line: str) -> list[str]:
    return [one.strip() for one in line.strip().strip("|").split("|")]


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
        return " ".join(self.texts)


def _blocks(lines: list[str]) -> list[_Block]:
    found: list[_Block] = []
    at = 0
    while at < len(lines):
        kind = _kind(lines[at])
        end = at
        if kind == "empty":
            at += 1
            continue
        goes_on = {"row": "row", "item": "text", "text": "text"}.get(kind)
        while end + 1 < len(lines) and _kind(lines[end + 1]) == goes_on:
            end += 1
        held = lines[at : end + 1]
        texts = (
            held
            if kind == "row"
            else [" ".join(_ITEM.sub("", one.lstrip(_ALONE)).split()) for one in held]
        )
        indent = len(lines[at]) - len(lines[at].lstrip())
        found.append(_Block(kind, at, end, indent, tuple(texts)))
        at = end + 1
    return found


def _last_sentence(block: _Block) -> str:
    if block.kind == "row":
        # A table begins nothing, unless a cell of its last row says so.
        last = _cells(block.texts[-1])[-1]
        return last if last.endswith(":") else ""
    return _ENDS.split(block.text)[-1]


#: What says that a sentence is about more than the one right behind it.
_AHEAD = re.compile(r"\b(?:next|following|follows?|below|these|this|all)\b", re.IGNORECASE)


def _leads(blocks: list[_Block], at: int) -> tuple[list[str], list[str]]:
    """The headings above a block, and the sentences that lead in to it, the furthest first."""
    heads: list[str] = []
    said: list[str] = []
    level = 7
    inside = blocks[at].indent
    seeks, near = True, blocks[at].kind != "item"
    for one in reversed(blocks[:at]):
        if one.kind == "heading":
            marks = re.match(r"\s*#+", one.texts[0])
            depth = 0 if marks is None else len(marks[0].strip())
            if depth < level:
                level = depth
                heads.insert(0, one.texts[0].strip().strip("#").strip())
            seeks = False
            continue
        if not seeks:
            continue
        last = _last_sentence(one)
        if one.kind == "item" and one.indent < inside:
            # The item that this one is a part of.
            said.insert(0, last)
            inside, near = one.indent, False
        elif near or (one.kind != "item" and one.indent <= inside):
            # The paragraph before it, or the one that begins its list.
            said.insert(0, last)
            near = False
            seeks = inside > 0
        elif _AHEAD.search(last):
            said.insert(0, last)
    return heads, [one for one in said if one]


_ENGLISH = re.compile(
    r"\b(?:the|an?|each|every|is|are|must|with|on|in|by|and|of|to|for|until|at|its|it|from|this"
    r"|these|that|be|has|have)\b",
    re.IGNORECASE,
)
_NOT_ENGLISH = re.compile(
    r"\b(?:og|er|ikke|aldri|det|skal|som|til|av|nicht|nie|der|die|das|und|ist|kein\w*|el|los|las"
    r"|una?|que|nunca|le|les|pas|jamais|est|et|ne|il|non|mai|niet|nooit|het|een)\b",
    re.IGNORECASE,
)


def _reads(text: str) -> bool:
    """Whether ``text``, which is read and never shown, is plain English."""
    # What has a figure in it is the name of something.
    words = re.findall(r"[^\W\d_]+(?:['\u2019][a-z]+)?", re.sub(r"\S*\d\S*", " ", text))
    if not text.isascii() and any(not one.isascii() for one in words):
        return False
    if all(re.sub(r"['\u2019]s$", "", one.casefold()) in OF_A_HEADING for one in words):
        return True
    return _NOT_ENGLISH.search(text) is None and len(_ENGLISH.findall(text)) * 6 >= len(words)


def _led_in(heads: list[str], said: list[str]) -> str:
    """The words before a line that belong to it: a sentence that ends with a colon.

    Raises:
        NoteError: what stands before the line turns it round, or may.
    """
    for one in (*heads, *said):
        plain = _plain(one)
        why = (
            "holds a not" if _TURNS.search(plain)
            else "says that it is open, or was changed" if _DOUBTS.search(plain)
            else "is not known to be plain English" if not _reads(plain)
            else None
        )  # fmt: skip
        if why is not None:
            msg = f'what stands before them {why}: "{one[:80]}"'
            raise NoteError(msg)
    return " ".join(one for one in said if one.endswith(":"))


def _row(block: _Block, at: int) -> str:
    """The cells of a table's row, each behind the head of its column.

    Those on where a figure is from are left out, once they are known to take nothing back.

    Raises:
        NoteError: a head, or a cell that is left out, turns the row round.
    """
    heads, cells = _cells(block.texts[0]), _cells(block.texts[at])
    if at == 0 or len(heads) != len(cells):
        msg = "the row cannot be read with the heads of its columns"
        raise NoteError(msg)
    _led_in(heads, [])
    kept: list[str] = []
    for head, one in zip(heads, cells, strict=True):
        if re.search(r"[A-Za-z]", one) is None:
            continue
        if _FROM.match(head):
            if _TURNS.search(one) or _DOUBTS.search(one):
                msg = f'its {head.lower()} takes the row back, or may: "{one[:80]}"'
                raise NoteError(msg)
            continue
        kept.append(f"{head}: {one}" if head else one)
    return "; ".join(kept)


def around(sources: Sources, one: Pointed) -> str:
    """The item or the paragraph that the lines of a note are in, with what begins it."""
    lines = sources.lines(one.file)
    start = max(0, min(one.first, len(lines)) - 1)
    while start and _kind(lines[start]) != "heading" and not re.match(r"\d{1,2}[.)]", lines[start]):
        start -= 1
    return " ".join(" ".join(lines[start : one.last]).split())


def _taken(lines: list[str], first: int, last: int, *, whole: bool) -> str:
    """What the lines from ``first`` to ``last`` say, in whole sentences and with their lead-in.

    Lines count from 0. Without ``whole``, a sentence that begins before the first of them, or ends
    after the last, is left out: it may be another one than was meant.

    Raises:
        NoteError: what stands before them turns them round, or may.
    """
    blocks = _blocks(lines)
    found: list[str] = []
    for at, block in enumerate(blocks):
        if block.last < first or block.first > last or block.kind == "heading":
            continue
        heads, said = _leads(blocks, at)
        if block.kind == "row":
            led = _led_in(heads, said)
            rows = range(max(first, block.first), min(last, block.last) + 1)
            text = ". ".join(
                _row(block, one - block.first)
                for one in rows
                if re.search(r"[A-Za-z]", lines[one]) and (one > block.first or len(rows) == 1)
            )
        else:
            text, before = _sentences(
                list(block.texts),
                max(first, block.first) - block.first,
                last - block.first,
                whole=whole,
            )
            if before:
                # Only what stands right before it, and what says that it is about what follows.
                said = [one for one in said if one.endswith(":") or _AHEAD.search(one)]
            led = _led_in(heads, [*said, *before])
        # A lead-in that was asked for too is in the quote already.
        text = " ".join(one for one in ("" if found else led, text) if one)
        if found and re.search(r"[A-Za-z0-9)]$", found[-1]):
            found[-1] += "." if block.kind != "text" else ""
        found.append(text)
    return " ".join(one for one in found if one)


def _sentences(block: list[str], first: int, last: int, *, whole: bool) -> tuple[str, list[str]]:
    """The sentences that the lines from ``first`` to ``last`` are in, and the one before them."""
    before = len(" ".join(block[:first])) + (first > 0)
    upto = len(" ".join(block[: last + 1]))
    text, at = " ".join(block), 0
    kept: list[str] = []
    led: list[str] = []
    for one in _ENDS.split(text):
        start = text.index(one, at)
        at = start + len(one)
        inside = start < upto and at > before
        if inside and (whole or (start >= before and at <= upto)):
            kept.append(one)
        elif not kept:
            led = [one]
    return " ".join(kept), led


def _plain(text: str) -> str:
    """``text`` without the marks of its layout, and with its names cut."""
    if _PICTURE.search(text):
        msg = "they have a picture, which a quote cannot show"
        raise NoteError(msg)
    for pattern, by in _MARKS:
        text = pattern.sub(by, text)
    return " ".join(_cut(text).split()).strip()


def _remarks(lines: list[str]) -> list[str]:
    """The remarks of a program, each in its line. One behind a line of code stands alone."""
    found: list[str] = []
    for line in lines:
        if _COMMENT.match(line):
            found.append(_COMMENT.sub("", line))
            continue
        behind = _BEHIND.search(line)
        found.append("" if behind is None else f"{_ALONE}{behind[1]}")
    return found


@dataclass(frozen=True)
class Quoted:
    """A quote, and whether it says all that the lines pointed at do."""

    note: DesignNote
    whole: bool

    @property
    def text(self) -> str:
        """The words of it."""
        return self.note.text


def noted(
    sources: Sources, one: Pointed, shown: Collection[str], names: Names = NO_NAMES
) -> Quoted:
    """The quote of the lines ``one`` points at.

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
    fences = [at for at, line in enumerate(lines[: one.last]) if _FENCE.match(line)]
    if len(fences) % 2 or any(at >= one.first - 1 for at in fences):
        msg = f"{where}: they are code, and no text"
        raise NoteError(msg)
    if one.file.endswith(_CODE):
        # Of a program only its remarks are words to a reader.
        lines = _remarks(lines)
    refused: NoteError | None = None
    for whole in (True, False):
        try:
            text = _quote_of(lines, one, whole=whole, names=names)
        except NoteError as exc:
            # The first reason is of all that was asked for.
            refused = refused or exc
            continue
        note = DesignNote(
            source=FromRun(kind="run", file=one.file), text=text, before=comes_before(text)
        )
        return Quoted(note, whole)
    msg = f"{where} may not be quoted: {refused}"
    raise NoteError(msg) from refused


def _quote_of(lines: list[str], one: Pointed, *, whole: bool, names: Names) -> str:
    text = _plain(_taken(lines, one.first - 1, one.last - 1, whole=whole))
    if text.endswith(":"):
        msg = "they end before the list that they begin: point at its lines too"
        raise NoteError(msg)
    if why := quote_faults(text, names):
        raise NoteError("; ".join(why))
    return text
