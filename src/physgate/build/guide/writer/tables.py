"""What the run's own tables say of how its parts are held: fasteners, glue, and what is left loose.

Only a row of a table is read, and only for what stands in a cell of its own. A sentence of a
report may say that a thing is not so, or was so in an earlier design; no instruction comes from
one. A row that says no, may or cannot says nothing here either.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

from physgate.build.guide.writer.work import Sources

_TABLES = (".md", ".tsv", ".csv")
#: A cell that says one of these of a thing says that it is not so, or not settled.
_NOT_SO = re.compile(
    r"\b(?:no|not|never|nor|neither|cannot|without|instead|unless|may|might|could|or|if|avoid"
    r"|rather)\b|n['\u2019]t\b",
    re.IGNORECASE,
)
_BEGINS = (
    r"^(?:(?:glued|bonded|stuck|fixed|held|taped)\s+)?(?:(?:down|on)\s+)?(?:(?:with|by)\s+)?"
    r"(?:an?\s+)?"
)
#: What a part is stuck on with, by how a cell about it begins; the first that fits is meant.
_GLUES: tuple[tuple[re.Pattern[str], str], ...] = tuple(
    (re.compile(_BEGINS + pattern + r"\b", re.IGNORECASE), said)
    for pattern, said in (
        (
            r"contact (?:adhesive|glue) for polyethylene foam",
            "contact adhesive for polyethylene foam",
        ),
        (r"contact (?:adhesive|glue)", "contact adhesive"),
        (r"epoxy", "epoxy glue"),
        (r"(?:cyanoacrylate|super ?glue)", "cyanoacrylate glue"),
        (r"double-sided foam tape", "double-sided foam tape"),
        (r"foam tape", "double-sided foam tape"),
        (r"double-sided tape", "double-sided tape"),
        (r"(?:glue|adhesive)(?! gun)", "glue"),
    )
)
_ANY_GLUE = re.compile(
    r"\b(?:glue[ds]?|adhesive|epoxy|bonded|cyanoacrylate|tape[ds]?)\b", re.IGNORECASE
)
#: A nut that the design leaves a little loose, and by how much.
_BACK_OFF = re.compile(
    r"\bback(?:ed|s)?\s+(?:it\s+)?off\s+(?:by\s+)?(\d{1,3})\s*(?:deg|\u00b0)", re.IGNORECASE
)
#: A thread and a length, however a run writes them: "M3x16", "M3 ISO 4762 A2-70 x 10".
_THREAD = re.compile(r"\bM(\d+(?:\.\d+)?)(?![\d.])")
_LONG = re.compile(r"(?<![\d.])\s?[x\u00d7]\s?(\d+(?:\.\d+)?)(?![\d.])")
_TIGHT = re.compile(r"\bM(\d+(?:\.\d+)?)\s?[x\u00d7]\s?(\d+(?:\.\d+)?)(?![\d.])")
_BOTH_ENDS = re.compile(
    r"\bunder (?:the|each|its|every) head and (?:(?:the|each|its|every) )?(?:lock ?)?nut\b"
    r"|\bone at each end\b",
    re.IGNORECASE,
)
FIT = re.compile(r"\b(sleeve|bushing|insert)(?:s|es)?\b", re.IGNORECASE)
_SPACER = re.compile(r"(?<![\d.])(\d+(?:\.\d+)?) (?:mm )?spacer\b", re.IGNORECASE)
#: How many of a thing a row stands for: "shims (2)", "2 x shim".
_SEVERAL = re.compile(r"\((\d+)\)|\b(\d+)\s*(?:x|\u00d7)\s", re.IGNORECASE)
_RINGS = frozenset({"washer", "shim"})


def _things(row: str) -> list[tuple[str, frozenset[str]]]:
    """The things a row of a list names before its first comma, each with what kind it is of.

    One thing where it does not name two kinds that a joint is made of: "M3x6 with patch" is one.
    """
    head = row.partition(", ")[0]
    found = [
        (one, frozenset(_plain(one).split()) & _KINDS)
        for one in re.split(r"\s+(?:and|with|\+|&)\s+", head)
    ]
    return found if sum(bool(kinds) for _, kinds in found) > 1 else [(row, frozenset())]


def names_two(row: str) -> bool:
    """Whether a row of a list stands for two things: "sleeve and shims (2)"."""
    return len(_things(row)) > 1


#: What only says which one of a thing is meant: "left and right" is no two things.
_WHICH = frozenset(
    {"left", "right", "front", "rear", "back", "upper", "lower", "top", "bottom", "inner", "outer",
     "first", "second"}
)  # fmt: skip
_ONE_THING = re.compile(r"\b(?:hook and loop|rack and pinion|ball and socket)\b", re.IGNORECASE)
#: What a part is joined with, and is no part of its own.
_WIRES = frozenset(
    {"wire", "wiring", "lead", "header", "cable", "cabling", "harnes", "harness", "jumper", "loom"}
)


#: Where a name goes on with what it is for or where it goes: "screw, lid and deck" is one screw.
_WHERE = re.compile(r"[(,;:]|\b(?:at|between|for|from|in|into|of|on|over|to|under|with)\b", re.I)


def in_one(name: str) -> tuple[str, ...]:
    """The things that one name stands for at once: "bypass capacitor and divider" has two.

    One thing with what it comes with, as "fuse with holder", is one.
    """
    head = _ONE_THING.sub("one", _WHERE.split(name, maxsplit=1)[0])
    items = [one for one in re.split(r"\s+(?:and|\+|&)\s+|/", head) if one.strip()]
    told = [one for one in items if set(re.findall(r"\b[a-z]{3,}\b", one.lower())) - _WHICH]
    return tuple(told) if len(told) == len(items) > 1 else (name,)


def only_wires(name: str) -> bool:
    """Whether a name is that of the wires alone: "wiring, headers and leads"."""
    items = re.split(r"\s+(?:and|\+|&)\s+|[/,]", name.partition("(")[0])
    said = [_plain(one).split() for one in items if one.strip()]
    return bool(said) and all(one and one[-1] in _WIRES for one in said)


def several_in(row: str, what: str = "") -> int | None:
    """How many of ``what`` one row of a list stands for, by the row's own name.

    A row may name two things, as "sleeve and shims (2)" does. A number is that of the thing it
    stands with, and the other is there once. None where nothing says which of them is meant.
    """
    things = _things(row)
    words = set(_plain(what).split())
    if words & _RINGS:
        words |= _RINGS
    met = [one for one, kinds in things if kinds & words] if len(things) > 1 else [row]
    if len(met) != 1:
        return None
    said = _SEVERAL.search(met[0])
    return 1 if said is None else int(said[1] or said[2])


#: What a joint is made of, in the words of a list.
_KINDS = frozenset(
    {"sleeve", "bushing", "insert", "washer", "shim", "nut", "locknut", "screw", "bolt", "spacer",
     "standoff", "ring", "pin", "clip"}
)  # fmt: skip


@dataclass(frozen=True)
class TableRow:
    """One row of a table of the run."""

    file: str
    line: int
    cells: tuple[str, ...]
    #: The first row of its table, which names the columns.
    head: tuple[str, ...] = ()


@dataclass(frozen=True)
class Listed:
    """A joint a table lists, whose fasteners have no place: how many of which, and of what."""

    label: str
    count: int
    #: The thread, and each length the row gives.
    thread: str
    lengths: tuple[str, ...]
    nut: bool
    row: TableRow
    #: How long the spacer is that the row puts there too, in mm.
    spacer: str | None = None


def rows_in(sources: Sources) -> tuple[TableRow, ...]:
    """Every row of every table in the run's modules."""
    found: list[TableRow] = []
    for name in sources.work.names:
        if not (name.startswith("modules/") and name.endswith(_TABLES)):
            continue
        apart = {".md": "|", ".tsv": "\t", ".csv": ","}[name[name.rindex(".") :]]
        head: tuple[str, ...] | None = None
        for at, line in enumerate(sources.lines(name)):
            if apart not in line or (apart == "|" and not line.lstrip().startswith("|")):
                head = None
                continue
            cells = tuple(one.strip() for one in line.strip().strip("|").split(apart))
            if not all(re.fullmatch(r":?-*:?", one) for one in cells):
                head = head or cells
                found.append(TableRow(name, at + 1, cells, head))
    return tuple(found)


_FORWARD = re.compile(r"(?<![\w])([+-]?)([xy])(?:-axis| axis)?(?: is| points)? forwards?\b", re.I)


def forward_of(sources: Sources) -> str | None:
    """Which way is forward in the design's own frame; none where it is not said, or said twice."""
    found = {
        (sign or "+") + axis.lower()
        for name in sources.work.names
        if name.startswith("modules/") and name.endswith(".md")
        for line in sources.lines(name)
        for sign, axis in _FORWARD.findall(line)
    }
    return found.pop() if len(found) == 1 else None


def _plain(text: str) -> str:
    """``text`` in small letters, each word without the s of several."""
    words = re.findall(r"[a-z0-9]+", text.lower())
    return " ".join(
        one[:-1] if len(one) > 3 and one.endswith("s") and not one.endswith("ss") else one  # noqa: PLR2004
        for one in words
    )


def _names(cell: str, names: Iterable[str]) -> bool:
    """Whether one of the things a cell lists is one of ``names``."""
    for item in re.split(r",| and ", cell.partition("(")[0]):
        said = _plain(item)
        if not said:
            continue
        for name in map(_plain, names):
            if said == name or (" " in said and name.startswith(f"{said} ")):
                return True
    return False


def glued_with(rows: Sequence[TableRow], names: Sequence[str]) -> tuple[str, TableRow] | None:
    """What a table says the part of these ``names`` is stuck on with; none where two disagree."""
    found: dict[str, TableRow] = {}
    for row in rows:
        items = [n for n, cell in enumerate(row.cells) if _names(cell, names)]
        if not items:
            continue
        for n, cell in enumerate(row.cells):
            if n in items:
                continue
            clauses = [one.strip() for one in cell.split(";")]
            for clause in clauses:
                if not _ANY_GLUE.search(clause):
                    continue
                if _NOT_SO.search(clause):
                    # The table itself says that it is not stuck, or not settled.
                    return None
                by = next((said for pattern, said in _GLUES if pattern.search(clause)), None)
                if by is not None:
                    found.setdefault(by, row)
    return next(iter(found.items())) if len(found) == 1 else None


def _about(row: TableRow, joint: str) -> bool:
    return any(_plain(joint) in _plain(cell) for cell in row.cells)


def turned_back(rows: Sequence[TableRow], joint: str) -> tuple[int, TableRow] | None:
    """How far, in degrees, the design turns the nuts of ``joint`` back once they touch."""
    found: dict[int, TableRow] = {}
    for row in rows:
        if not joint or not _about(row, joint):
            continue
        for cell in row.cells:
            for clause in re.split(r"[;:]", cell):
                said = _BACK_OFF.search(clause)
                if said is not None and not _NOT_SO.search(clause):
                    found.setdefault(int(said[1]), row)
    return next(iter(found.items())) if len(found) == 1 else None


def also_fitted(rows: Sequence[TableRow], file: str, joint: str) -> tuple[str, TableRow] | None:
    """A sleeve, a bushing or an insert that the list with the joint's screws puts there too."""
    for row in rows:
        if row.file != file:
            continue
        for cell in row.cells:
            what, _, where = cell.partition(", ")
            said = FIT.search(what)
            if said is not None and where == joint:
                return said[1].lower(), row
    return None


def round_both_ends(rows: Sequence[TableRow]) -> bool:
    """Whether a table says that a screw's washers lie at both its ends: at its head and its nut."""
    return any(
        _BOTH_ENDS.search(cell)
        and any(re.search(r"\b(?:washer|shim)s?\b", other, re.IGNORECASE) for other in row.cells)
        for row in rows
        for cell in row.cells
        if not _NOT_SO.search(cell)
    )


def size_said(name: str) -> tuple[str, str] | None:
    """The one thread and length a name gives, as "M3x16" does."""
    found = set(_TIGHT.findall(name))
    return found.pop() if len(found) == 1 else None


def listed_joints(rows: Sequence[TableRow]) -> tuple[Listed, ...]:
    """The joints a table lists by a row of its own: a name, "fasteners", how many and which."""
    found: list[Listed] = []
    for row in rows:
        at = next(
            (n for n, one in enumerate(row.cells) if one.lower() in ("fasteners", "screws")), None
        )
        if at is None or at == 0:
            continue
        counts = [int(one) for one in row.cells[at + 1 :] if re.fullmatch(r"\d{1,3}", one)]
        text = next((one for one in row.cells[at + 1 :] if _THREAD.search(one)), "")
        head = re.split(r";|:| into ", text)[0]
        threads = set(_THREAD.findall(head))
        if not counts or len(threads) != 1:
            continue
        lengths = tuple(dict.fromkeys(_LONG.findall(head)))
        if not lengths:
            continue
        found.append(
            Listed(
                label=row.cells[0], count=counts[0], thread=threads.pop(), lengths=lengths,
                nut=re.search(r"\bnut\b", text) is not None, row=row,
                spacer=_SPACER.findall(text)[0] if len(set(_SPACER.findall(text))) == 1 else None,
            )
        )  # fmt: skip
    return tuple(found)


def piece_of(label: str, ids: Mapping[str, str]) -> str | None:
    """The part a joint's label names last: "J1_pan_plate" is about the pan plate."""
    said = _plain(label.replace("_", " "))
    met = [
        part
        for part, name in ids.items()
        if any(said == one or said.endswith(f" {one}") for one in (_plain(part), _plain(name)))
    ]
    return max(met, key=len) if met else None


_REACH = re.compile(
    r"\bReach = (\d+(?:\.\d+)?) mm length\b.* into the hole, against (\d+(?:\.\d+)?) mm\b"
)
_ONLY_MM = re.compile(r"(\d+(?:\.\d+)?) mm")
_IS_A_GAP = re.compile(r"\b(?:distance|gap|clearance)\b", re.IGNORECASE)
_BY_STRAP = re.compile(r"^(?:the )?(?:pack|battery) by (?:its|a|the) strap$", re.IGNORECASE)
_STRAP_SLOTS = re.compile(r"\bstrap slots? (?:per|in (?:each|the)) (?:long |short |side )?walls?\b")
_LEAD_SLOT = re.compile(r"\blead slot in the [+-]?[xy] end wall\b")
_INSIDE = re.compile(r"\btaller edge (?:inboard|inwards?)\b", re.IGNORECASE)


def deep_behind(rows: Sequence[TableRow], length: str) -> float | None:
    """How deep the hole behind a screw of this length is, where the tables say one depth."""
    found = {
        float(said[2])
        for row in rows
        for cell in row.cells
        if (said := _REACH.search(cell)) is not None
        and float(said[1]) == float(length)
        and not _NOT_SO.search(cell)
    }
    return found.pop() if len(found) == 1 else None


def gap_between(rows: Sequence[TableRow], one: str, other: str) -> float | None:
    """The gap in mm a table of gaps gives between two parts, by the names a reader has."""
    first, second = _plain(one), _plain(other)

    def meant(said: str, name: str) -> bool:
        return said == name or said.startswith(f"{name} ")

    found: set[float] = set()
    for row in rows:
        a, to, b = row.cells[0].partition(" to ")
        ends = _plain(a), _plain(b)
        if not to or not (
            (meant(ends[0], first) and meant(ends[1], second))
            or (meant(ends[0], second) and meant(ends[1], first))
        ):
            continue
        for title, cell in zip(row.head, row.cells, strict=False):
            said = _ONLY_MM.fullmatch(cell)
            if said is not None and _IS_A_GAP.search(title):
                found.add(float(said[1]))
    return found.pop() if len(found) == 1 else None


def kept_from_squeezing(rows: Sequence[TableRow], what: str) -> bool:
    """Whether a row about a ``what`` says that by design the screw does not clamp the plastic."""
    return any(
        "unclamped by design" in cell and not _NOT_SO.search(cell)
        for row in rows
        if any(re.search(rf"\b{re.escape(what)}s?\b", one, re.IGNORECASE) for one in row.cells)
        for cell in row.cells
    )


def strapped(rows: Sequence[TableRow]) -> str | None:
    """The file whose table says that a strap holds the battery; none where no table does."""
    return next(
        (
            row.file
            for row in rows
            for cell in row.cells
            for clause in cell.split(";")
            if _BY_STRAP.fullmatch(clause.strip())
        ),
        None,
    )


#: The one thing read from a sentence, or from a comment of a program of the design, and not from
#: a cell: how wide the strap is. It says what to buy, and nobody does anything by it.
_STRAP = re.compile(
    r"\b(\d{1,3}(?:\.\d)?) mm (?:wide )?(hook[- ]and[- ]loop|webbing|rubber) strap\b", re.IGNORECASE
)
_REFUSED = re.compile(r"\b(?:no|not|never|nor|neither|cannot|without|instead)\b", re.IGNORECASE)


def strap_of(sources: Sources) -> tuple[str, str] | None:
    """The strap the design holds its battery by, "Hook-and-loop strap, 20 mm wide", and the file.

    None where no file says its kind and its width, or two of them say two things.
    """
    found: dict[str, str] = {}
    for name in sources.work.names:
        if not (name.startswith("modules/") and name.endswith((".md", ".py"))):
            continue
        for line in sources.lines(name):
            for said in _STRAP.finditer(line):
                # One that is only one of two counts too: then there are two, and none is taken.
                if _REFUSED.search(line[: said.start()].rpartition(". ")[2]):
                    continue
                kind = "-".join(re.split(r"[- ]", said[2].lower()))
                found.setdefault(f"{kind.capitalize()} strap, {said[1]} mm wide", name)
    return next(iter(found.items())) if len(found) == 1 else None


@dataclass(frozen=True)
class Torque:
    """How tight a table says a screw is turned."""

    #: In newton metre.
    value: float
    #: Whether it is what is added to what turns the screw before it is tight.
    above: bool


_NM = re.compile(r"(?<![\d.])(\d+(?:\.\d+)?)\s?(c?)N\s?[*\u00b7\u22c5.]?\s?m\b")
_CODE = r"\b([A-Z])(\d{1,2})\b"


def _codes(text: str) -> set[str]:
    """The joints a text names by a letter and a number: "J1 to J4" is four of them."""
    found = {a + b for a, b in re.findall(_CODE, text)}
    for a, low, b, high in re.findall(_CODE + r"\s?(?:to|-|\u2013)\s?" + _CODE, text):
        if a == b:
            found |= {f"{a}{n}" for n in range(int(low), int(high) + 1)}
    return found


def tightened(rows: Sequence[TableRow], joint: str, *, is_set: bool) -> Torque | None:
    """How tight a table says the screws of ``joint`` are turned; none where two say two things.

    A row about the tightening torque names the joints a figure is for, by their name, by a letter
    and a number that another table gives them, or as the set screws. Each part of a cell between
    two semicolons is read alone.
    """
    label = re.escape(joint)
    codes = {
        said[1]
        for row in rows
        for cell in row.cells
        if joint
        for said in re.finditer(
            rf"{label}(?: \([^()]*\))?,? ?\(?(?:\d+, )?([A-Z]\d{{1,2}})\b", cell
        )
    }
    found: set[Torque] = set()
    for row in rows:
        first = row.cells[0].lower()
        if "torque" not in first or "tighten" not in first:
            continue
        for clause in (one for cell in row.cells[1:] for one in cell.split(";")):
            said = _NM.search(clause)
            if said is None or _NOT_SO.search(clause):
                continue
            who = clause[: said.start()]
            of_set = "set screw" in who.lower()
            meant = of_set if is_set else not of_set and (
                (bool(joint) and _plain(joint) in _plain(who)) or bool(codes & _codes(who))
            )  # fmt: skip
            if meant:
                value = float(said[1]) / (100 if said[2] else 1)
                found.add(Torque(value=value, above="above running" in first))
    return found.pop() if len(found) == 1 else None


def slots_of(rows: Sequence[TableRow], name: str) -> tuple[bool, bool]:
    """Whether a table gives the part ``name`` slots for a strap, and one for wires."""
    cells = [
        cell
        for row in rows
        if _names(row.cells[0], [name])
        for cell in row.cells[1:]
        if not _NOT_SO.search(cell)
    ]
    return any(map(_STRAP_SLOTS.search, cells)), any(map(_LEAD_SLOT.search, cells))


def taller_inside(rows: Sequence[TableRow], names: Sequence[str]) -> bool:
    """Whether a table says that the taller edge of these parts points to the middle."""
    return any(
        _INSIDE.search(cell) and not _NOT_SO.search(cell)
        for row in rows
        if any(_names(one, names) for one in row.cells)
        for cell in row.cells
    )
