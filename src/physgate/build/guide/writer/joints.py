"""Which fastener holds which parts together, worked out from the run's places and shapes.

An AI never pairs a screw with a joint: a long screw where a short one belongs breaks what is
behind it, and both fit the words. A screw stands where the run's own list puts it. What lies
round its shank there is what it holds, and the nut on its axis is its nut. So a joint is a fact
of the design, and an answer only says when it is made.
"""

from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from itertools import product
from typing import Literal

from physgate.build.guide.schema import Cylinder, Part
from physgate.build.guide.solids import Placed, Vec, plus, turned
from physgate.build.guide.stops import drawing_of, is_strap
from physgate.build.guide.writer.meshes import middle_of
from physgate.build.guide.writer.places import NUTS, SCREWS, Resolved
from physgate.build.guide.writer.said import is_power, short_name
from physgate.build.guide.writer.tables import (
    Listed,
    TableRow,
    Torque,
    also_fitted,
    deep_behind,
    gap_between,
    glued_with,
    kept_from_squeezing,
    listed_joints,
    piece_of,
    round_both_ends,
    rows_in,
    several_in,
    size_said,
    slots_of,
    strap_of,
    strapped,
    taller_inside,
    tightened,
    turned_back,
)
from physgate.build.guide.writer.words import is_name
from physgate.build.guide.writer.work import Sources

Form = Literal["nut", "nut_in_pocket", "metal", "plastic", "set", "unknown"]
#: How far outside a shank the parts it goes through are looked for: past the play of its hole.
_ROUND_MM = 1.0
#: How many of the eight lines round a shank a part must meet to be round it.
_MOST_ROUND = 5
#: The least stretch of a line inside a part that counts as meeting it.
_LEAST_MM = 0.3
_ON_AXIS_MM = 0.6
#: How far a gap in a table may be from the one between two parts in their places.
_SAME_GAP_MM = 0.1
#: What a screw's own thread turns into, where that is metal.
_METAL = frozenset({"gearmotor_25d", "hex_standoff", "shaft_collar"})


def _is_small(part: Part) -> bool:
    """Whether a part is a screw, a nut or a washer: what makes a joint and is not held by it."""
    return part.role == "fastener" and (
        drawing_of(part) in SCREWS | NUTS or drawing_of(part) == "washer"
    )


@dataclass(frozen=True)
class Joint:
    """One screw in its place, and what it does there."""

    screw: str
    #: The nuts and washers on its axis.
    beside: tuple[str, ...]
    #: The parts it holds together, from its head on.
    holds: tuple[str, ...]
    form: Form
    #: The run's own name for the joint: "mount to frame".
    label: str = ""
    #: How far its nut is turned back once it touches, where the design leaves the joint loose.
    back: int | None = None
    #: A sleeve or the like that the run's list has in it and no part of the guide is.
    lacks: str | None = None
    #: How many of it the list has for each such screw, where it says so.
    lacks_each: int | None = None
    #: How deep the hole is that its screw turns into, in mm.
    deep: float | None = None
    #: The gap in mm that what it holds leaves to another part, and that part.
    gap: tuple[str, float] | None = None
    #: Whether the end of the screw stands out of its nut.
    past: bool = False
    #: How tight the design turns its screw, where a table says it.
    torque: Torque | None = None

    @property
    def fasteners(self) -> tuple[str, ...]:
        """All of it that is brought with it."""
        return (self.screw, *self.beside)


@dataclass(frozen=True)
class Held:
    """How the parts of a build are held: its joints, and what the run says of the rest."""

    joints: tuple[Joint, ...] = ()
    #: The placed screws, nuts and washers that no joint takes.
    loose: tuple[str, ...] = ()
    #: What each part is stuck on with, by the part's id.
    glue: Mapping[str, str] = field(default_factory=dict)
    #: Of the parts without a place that belong to a joint, its label and how many to a screw.
    small: Mapping[str, tuple[str, int]] = field(default_factory=dict)
    #: Whether a table says that such washers lie under the head and under the nut.
    both_ends: bool = False
    #: The joints a table lists for a part, whose screws have no place.
    listed: Mapping[str, tuple[Listed, ...]] = field(default_factory=dict)
    #: The joints a table lists whose name no part of the guide has.
    unnamed: tuple[Listed, ...] = ()
    #: The screws and nuts without a place that such joints of a table take. Which goes where, and
    #: how long it is, is said with each joint and never by the name of the part.
    by_joint: frozenset[str] = frozenset()
    #: The part each placed one is, by the placed one's id.
    kinds: Mapping[str, str] = field(default_factory=dict)
    #: What the design lists nowhere, and has so that a screw does not squeeze the plastic.
    keeps: frozenset[str] = frozenset()
    #: Whether a strap holds the battery, and the parts with slots for it and for its wires.
    strapped: bool = False
    #: What strap it is, by its kind and its width, where the design says both.
    strap: str | None = None
    slots: str | None = None
    leads: str | None = None
    #: The parts whose taller edge points to the middle of the build.
    inside: frozenset[str] = frozenset()
    #: What of this the design leaves open: a title, a text and the file it is about.
    open: tuple[tuple[str, str, str], ...] = ()


def _axis(solid: Placed) -> Vec:
    x, y, z = solid.turn
    return x[2], y[2], z[2]


def _shank(part: Part) -> Cylinder | None:
    """The shank of a screw's picture: it hangs from the head, down its own axis."""
    first = next(iter(part.shape), None)
    return first if isinstance(first, Cylinder) else None


def _circle(solid: Placed, radius: float) -> list[Vec]:
    """Eight points round a part's own axis."""
    return [
        plus(solid.at, turned(solid.turn, (radius * math.cos(a), radius * math.sin(a), 0.0)))
        for a in (math.pi / 4 * n for n in range(8))
    ]


def _met(solid: Placed, start: Vec, down: Vec, reach: tuple[float, float]) -> float | None:
    """How far down a line first meets a part within ``reach``; none where it does not."""
    for low, high in solid.spans(start, down):
        a, b = max(low, reach[0]), min(high, reach[1])
        if b - a >= _LEAST_MM:
            return a
    return None


def _joint(name: str, of: Mapping[str, Part], solids: Mapping[str, Placed]) -> Joint | None:
    """The joint the placed screw ``name`` makes; none where it holds nothing to anything."""
    shank = _shank(of[name])
    if shank is None:
        return None
    own, long, radius = solids[name], shank.length.value, shank.radius.value
    way = _axis(own)
    down = (-way[0], -way[1], -way[2])
    is_set = drawing_of(of[name]) == "screw_set"
    lines = _circle(own, radius + _ROUND_MM)
    held: list[tuple[float, str]] = []
    beside: list[str] = []
    for one, solid in solids.items():
        if one == name:
            continue
        if _is_small(of[one]):
            off = tuple(a - b for a, b in zip(middle_of(solid.bounds), own.at, strict=True))
            along = sum(a * b for a, b in zip(off, down, strict=True))
            aside = math.sqrt(max(0.0, sum(a * a for a in off) - along * along))
            # A washer may lie between the head and the part, a nut may stop short of the end.
            if (
                drawing_of(of[one]) not in SCREWS
                and aside <= _ON_AXIS_MM
                and abs(sum(a * b for a, b in zip(_axis(solid), way, strict=True))) > 0.99  # noqa: PLR2004
                and -1.0 <= along <= long + 1.0
            ):
                beside.append(one)
            continue
        met = [_met(solid, start, down, (0.0, long)) for start in lines]
        deep = [at for at in met if at is not None]
        if len(deep) >= _MOST_ROUND:
            held.append((min(deep), one))
        elif is_set and _met(solid, own.at, down, (long - _LEAST_MM, long + 1.0)) is not None:
            # The end of a set screw presses on what is before it.
            held.append((long, one))
    if len(held) < 2:  # noqa: PLR2004
        return None
    holds = tuple(one for _, one in sorted(held))
    nuts = [one for one in beside if drawing_of(of[one]) in NUTS]
    form: Form = "unknown"
    past = False
    if is_set:
        form = "set"
    elif nuts:
        nut = solids[nuts[0]]
        form = "nut_in_pocket" if _in_pocket(nut, [solids[one] for one in holds]) else "nut"
        far = max(
            sum((p - q) * d for p, q, d in zip(at, own.at, down, strict=True))
            for at in product(*zip(*nut.bounds, strict=True))
        )
        past = long > far + _LEAST_MM
    elif drawing_of(of[holds[-1]]) in _METAL:
        form = "metal"
    elif of[holds[-1]].role == "printed":
        form = "plastic"
    return Joint(name, tuple(beside), holds, form, past=past)


def _in_pocket(nut: Placed, held: Sequence[Placed]) -> bool:
    """Whether a part closely surrounds the nut, so that it cannot turn there."""
    low, high = nut.bounds
    wide = max(b - a for a, b in zip(low, high, strict=True)) / 2
    way = _axis(nut)
    for solid in held:
        round_it = sum(
            _met(solid, start, way, (-_LEAST_MM, _LEAST_MM)) is not None
            for start in _circle(nut, wide + _ROUND_MM)
        )
        if round_it >= _MOST_ROUND:
            return True
    return False


def _words(part: Part) -> str:
    """The words that say what kind of thing a part is, for a row that names two."""
    return f"{part.name} {drawing_of(part).replace('_', ' ')}"


def _tail(row: str) -> str:
    """Where a row of the run's list has a fastener: what follows its first comma."""
    return row.partition(", ")[2].strip()


def _and(names: Sequence[str]) -> str:
    return " and ".join(dict.fromkeys(names))


def _placed(resolved: Resolved, of: Mapping[str, Part], rows: Sequence[TableRow]) -> list[Joint]:
    """Every joint a placed screw makes, with what the run's tables say of it."""
    kinds = {one.id: one.part for one in resolved.instances}
    found: list[Joint] = []
    for name, part in of.items():
        if not _is_small(part) or drawing_of(part) not in SCREWS:
            continue
        joint = _joint(name, of, resolved.solids)
        if joint is None:
            continue
        file, row = resolved.rows.get(kinds[name], ("", ""))
        label = _tail(row)
        if label:
            back, more = turned_back(rows, label), also_fitted(rows, file, label)
            known = any(more is not None and more[0] in one.name.lower() for one in resolved.parts)
            lacks = None if more is None or known else more[0]
            joint = replace(
                joint, label=label, back=None if back is None else back[0], lacks=lacks,
                lacks_each=None
                if lacks is None or more is None
                else several_in(next(c for c in more[1].cells if c.endswith(label)), lacks),
            )  # fmt: skip
        torque = tightened(rows, label, is_set=joint.form == "set")
        found.append(replace(joint, torque=torque))
    return found


def _apart(one: Placed, other: Placed, across: int) -> float | None:
    """How far two parts lie from each other along the one way in which they do not overlap.

    None where there is no such way, or where it is ``across``.
    """
    between = [
        max(one.bounds[0][i] - other.bounds[1][i], other.bounds[0][i] - one.bounds[1][i])
        for i in range(3)
    ]
    ways = [i for i in range(3) if between[i] > 0]
    return between[ways[0]] if len(ways) == 1 and ways[0] != across else None


def _measured(
    joints: Sequence[Joint],
    of: Mapping[str, Part],
    solids: Mapping[str, Placed],
    rows: Sequence[TableRow],
) -> list[Joint]:
    """``joints`` with the depth and the gap that the run's tables give for them.

    A table gives a depth by the length of the screw alone, so it is taken only where every screw
    that turns into metal is of one size. A gap is taken only where the places of the parts have
    it too: a table may give one that no slide on the shaft can set.
    """
    metal = {size_said(of[one.screw].name) for one in joints if one.form == "metal"}
    size = metal.pop() if len(metal) == 1 else None
    deep = None if size is None else deep_behind(rows, size[1])
    found: list[Joint] = []
    for one in joints:
        if one.form == "metal":
            found.append(replace(one, deep=deep))
            continue
        if one.form != "set":
            found.append(one)
            continue
        slid = one.holds[0]
        along = [abs(v) for v in _axis(solids[one.screw])]
        across = along.index(max(along))
        beside: list[tuple[float, str]] = []
        for other, part in of.items():
            if _is_small(part) or other in one.holds:
                continue
            gap = gap_between(rows, short_name(of[slid]), short_name(part))
            drawn = _apart(solids[slid], solids[other], across)
            if gap is not None and drawn is not None and abs(gap - drawn) <= _SAME_GAP_MM:
                beside.append((gap, other))
        near = min(beside, default=None)
        found.append(one if near is None else replace(one, gap=(near[1], near[0])))
    return found


def _with_slots(parts: Iterable[Part], rows: Sequence[TableRow]) -> tuple[str | None, str | None]:
    """The one part with slots for a strap, and the one with a slot for wires."""
    slots = {one.id: slots_of(rows, short_name(one)) for one in parts if one.role != "fastener"}
    found = [[one for one, held in slots.items() if held[n]] for n in (0, 1)]
    strap, leads = (held[0] if len(held) == 1 else None for held in found)
    return strap, leads


def _with_count(names: str, count: int) -> str:
    return f"{names} ({count})" if count else names


NO_STRAP = "No strap to buy"
NO_STRAP_TEXT = "The design\u2019s own table holds the battery by a strap, and no list has one."


def _names_of(part: Part, resolved: Resolved) -> list[str]:
    """What a table of the run may call a part: its name, its id, and its row in the run's list."""
    row = [resolved.rows[part.id][1]] if part.id in resolved.rows else []
    return [short_name(part), part.id.replace("_", " "), *row]


def held_together(resolved: Resolved, sources: Sources, boards: Collection[str] = ()) -> Held:
    """How the build of ``resolved`` is held together, by its places and the run's own tables.

    ``boards`` are the parts its wiring joins, which a run's table may call its electronics.
    """
    rows = rows_in(sources)
    parts = {one.id: one for one in resolved.parts}
    of = {one.id: parts[one.part] for one in resolved.instances}
    joints = _measured(_placed(resolved, of, rows), of, resolved.solids, rows)
    taken = {one for joint in joints for one in joint.fasteners}
    loose = tuple(one for one, part in of.items() if _is_small(part) and one not in taken)
    labels = {one.label for one in joints}
    joined = {of[one].id for joint in joints for one in joint.holds}
    small = {
        one: (
            _tail(resolved.rows[one][1]),
            several_in(resolved.rows[one][1], _words(parts[one])) or 1,
        )
        for one in {left.part for left in resolved.unplaced}
        if one in resolved.rows and _is_small(parts[one]) and _tail(resolved.rows[one][1]) in labels
    }
    glue: dict[str, str] = {}
    for part in resolved.parts:
        # A battery or a fuse is never glued by this guide; a switch that is pushed has to be held.
        kept = is_power(part) and drawing_of(part) != "slide_switch_board"
        if part.role == "fastener" or kept or part.id in joined:
            continue
        names = _names_of(part, resolved)
        names += ["electronics"] if part.id in boards and part.role == "bought" else []
        by = glued_with(rows, names)
        if by is not None:
            glue[part.id] = by[0]
    solid = {one.id: one.name for one in resolved.parts if one.role != "fastener"}
    listed: dict[str, dict[tuple[object, ...], Listed]] = defaultdict(dict)
    unnamed: list[Listed] = []
    in_table = listed_joints(rows)
    for one in in_table:
        piece = piece_of(one.label, solid)
        if piece is None:
            unnamed.append(replace(one, label=_plain_label(one.label, resolved.parts)))
        if piece is None or piece in joined:
            continue
        # Two switches with two screws each are four alike screws for the switches.
        alike = one.thread, one.lengths, one.nut
        before = listed[piece].get(alike)
        more = 0 if before is None else before.count
        listed[piece][alike] = replace(one, count=one.count + more)
    them = {piece: tuple(alike.values()) for piece, alike in listed.items()}
    strap, leads = _with_slots(resolved.parts, rows)
    strap_in = strapped(rows)
    # The one thing a reader has to get that no list of the design has.
    listed_one = any(map(is_strap, resolved.parts))
    strap_is = None if strap_in is None or listed_one else strap_of(sources)
    no_strap = strap_in is not None and not listed_one and strap_is is None
    lacks = {one.lacks for one in joints if one.lacks is not None}
    return Held(
        keeps=frozenset(one for one in lacks if kept_from_squeezing(rows, one)),
        strapped=strap_in is not None, strap=None if strap_is is None else strap_is[0],
        slots=strap, leads=leads,
        inside=frozenset(
            one.id
            for one in resolved.parts
            if drawing_of(one) == "foam_pad" and taller_inside(rows, _names_of(one, resolved))
        ),
        joints=tuple(joints), loose=loose, glue=glue, small=small,
        both_ends=round_both_ends(rows), listed=them, unnamed=tuple(unnamed),
        by_joint=frozenset(
            left.part
            for left in resolved.unplaced
            if left.part in parts and lengths_for(parts[left.part], in_table) is not None
        ),
        kinds={one.id: one.part for one in resolved.instances},
        open=(
            *_open(joints, loose, them, of, parts, resolved),
            *_not_named(unnamed),
            *_not_listed(in_table, parts.values()),
            *([(NO_STRAP, NO_STRAP_TEXT, strap_in)] if no_strap and strap_in else []),
        ),
    )  # fmt: skip


def _is_screw(part: Part) -> bool:
    """Whether a part is a screw: by its picture, or by its name where it has none."""
    return drawing_of(part) in SCREWS or (
        part.drawn is None and re.search(r"\bscrew\b", part.name, re.IGNORECASE) is not None
    )


def _is_nut(part: Part) -> bool:
    """Whether a part is a nut: by its picture, or by its name where it has none."""
    return drawing_of(part) in NUTS or (
        part.drawn is None
        and not _is_screw(part)
        and re.search(r"\bnuts?\b", part.name, re.IGNORECASE) is not None
    )


def lengths_for(part: Part, listed: Iterable[Listed]) -> tuple[str, ...] | None:
    """The lengths that the joints of a table take of the screws one part is, or none of a nut's.

    None where no such joint takes one of its thread: the table then says nothing of the part.
    """
    thread = thread_of(part)
    ours = [one for one in listed if one.thread == thread]
    if thread is None or not ours:
        return None
    if _is_nut(part):
        return () if any(one.nut for one in ours) else None
    if not _is_screw(part):
        return None
    return tuple(sorted({size for one in ours for size in one.lengths}, key=float))


def thread_of(part: Part) -> str | None:
    """The thread in a part's name: "3" of "Lock nut M3"."""
    said = re.search(r"\bM(\d+(?:\.\d+)?)\b", part.name)
    return None if said is None else said[1]


def named_by_joint(part: Part, sources: Sources) -> tuple[str, str] | None:
    """The name of a screw that a table's joints take in other lengths, and what to know of it.

    One part number stands for one length, and a run may give one for all of them: named by it,
    each joint would be told to take the same screw.
    """
    size = size_said(part.name)
    if size is None or not _is_screw(part):
        return None
    lengths = lengths_for(part, listed_joints(rows_in(sources)))
    if not lengths or lengths == (size[1],):
        return None
    said = " and ".join(filter(None, (", ".join(lengths[:-1]), lengths[-1])))
    name = re.sub(
        rf"\bM{re.escape(size[0])}\s?[x\u00d7]\s?{re.escape(size[1])}", f"M{size[0]}", part.name
    )
    others = [one for one in lengths if one != size[1]]
    rest = " and ".join(filter(None, (", ".join(others[:-1]), others[-1])))
    return f"{name}, {said} mm long", (
        f"This part number is the screw that is {size[1]} mm long. The design\u2019s joints also "
        f"take M{size[0]} screws that are {rest} mm long, and no list of the design has a number "
        "for those. Each step says which length its joint takes."
    )


def _not_named(unnamed: Sequence[Listed]) -> list[tuple[str, str, str]]:
    """The joints of a table that are about no part this guide knows by that name."""
    return [
        (
            f"{screws_said(one)}: what they hold"[:200],
            f"The design\u2019s own table lists them{_called(one)}, and no part of this guide has "
            "that name.",
            one.row.file,
        )
        for one in unnamed
    ]


#: What a table's name for a joint may have between its nouns.
_WHERE = frozenset({"and", "far", "near", "to"})


def _plain_label(label: str, parts: Iterable[Part]) -> str:
    """A table's own name for a joint, where it says no more than a number and names of parts.

    Its words are those of the guide's own parts, as "pan" of a pan plate, and names of things in
    :mod:`.words`: with no verb and no "not" among them, it can tell nobody to do anything. Any
    other name is empty.
    """
    name = " ".join(label.replace("_", " ").split())
    known = {word for one in parts for word in re.findall(r"[a-z]+", one.name.lower())}
    words = re.sub(r"^J\d{1,2}\b ?", "", name).lower().split()
    fits = re.fullmatch(r"[A-Za-z0-9 ]{2,40}", name) and all(
        one in _WHERE or one in known or is_name(one) for one in words
    )
    return name if fits else ""


def _called(one: Listed) -> str:
    """The table's own name for a joint, as :func:`_plain_label` left it."""
    return f" for the joint \u201c{one.label}\u201d" if one.label else ""


def asked_of(one: Listed) -> tuple[str, str]:
    """What is asked of the fasteners of a joint that no part has the name of, and why."""
    return (
        f"what the {screws_said(one)} hold",
        f"the design\u2019s own table lists them{_called(one)}, and no part here has that name",
    )


def _not_listed(listed: Sequence[Listed], parts: Iterable[Part]) -> list[tuple[str, str, str]]:
    """The nuts and the spacers that a table's joints take, and that no list of the design has."""
    have = {thread_of(one) for one in parts if _is_nut(one)}
    nuts: Counter[str] = Counter()
    spacers: Counter[tuple[str, str]] = Counter()
    where: dict[object, str] = {}
    for one in listed:
        if one.nut and one.thread not in have:
            nuts[one.thread] += one.count
            where.setdefault(one.thread, one.row.file)
        if one.spacer is not None:
            spacers[one.thread, one.spacer] += one.count
            where.setdefault((one.thread, one.spacer), one.row.file)
    tail = "and the shopping list has no line for them"
    return [
        *(
            (
                f"Nuts M{thread}: {count} to get",
                f"The design\u2019s own table puts a nut on each of {count} screws "
                f"M{thread}, {tail}.",
                where[thread],
            )
            for thread, count in nuts.items()
        ),
        *(
            (
                f"Spacers for M{thread} screws, {long} mm long: {count} to get",
                f"The design\u2019s own table puts a spacer {long} mm long on each of {count} "
                f"screws M{thread}, {tail}.",
                where[thread, long],
            )
            for (thread, long), count in spacers.items()
        ),
    ]


def screws_said(one: Listed) -> str:
    """The fasteners a table lists for a joint: "3 screws M3 × 10, each with a nut"."""
    long = " and ".join(f"M{one.thread} \u00d7 {size}" for size in one.lengths)
    many = f"{one.count} screw{'' if one.count == 1 else 's'} {long}"
    if not one.nut:
        return many
    return f"{many} and {'a nut' if one.count == 1 else 'a nut for each'}"


def _open(
    joints: Sequence[Joint],
    loose: Sequence[str],
    listed: Mapping[str, Sequence[Listed]],
    of: Mapping[str, Part],
    parts: Mapping[str, Part],
    resolved: Resolved,
) -> tuple[tuple[str, str, str], ...]:
    """What the design leaves open of how it is held together."""
    kinds = {one.id: one.part for one in resolved.instances}
    found: list[tuple[str, str, str]] = []
    lacking: dict[str, dict[str, str]] = defaultdict(dict)
    many: dict[str, Counter[str]] = defaultdict(Counter)
    for joint in joints:
        if joint.lacks is not None:
            names = _and([short_name(of[one]) for one in joint.holds])
            lacking[joint.lacks][names] = resolved.rows[kinds[joint.screw]][0]
            many[joint.lacks][names] += joint.lacks_each or 0
    for what, where in lacking.items():
        found.append(
            (
                f"No {what} to buy or to make",
                f"The design\u2019s own list puts a {what} round the screws of these joints, and "
                f"no part of the design is one: "
                f"{'; '.join(_with_count(name, many[what][name]) for name in where)}.",
                next(iter(where.values())),
            )
        )
    for part in dict.fromkeys(kinds[one] for one in loose):
        file = resolved.rows.get(part, ("", ""))[0]
        found.append(
            (
                f"{short_name(parts[part])}: what it holds",
                "The design gives it a place, and its shapes do not show which parts it holds "
                "together there.",
                file,
            )
        )
    have = {
        size
        for part in parts.values()
        if _is_screw(part) and (size := size_said(part.name)) is not None
    }
    for piece, them in listed.items():
        for one in them:
            none = [size for size in one.lengths if (one.thread, size) not in have]
            text = (
                f"The design\u2019s own table lists {screws_said(one)} to hold it, and no place "
                "for any of them."
            )
            if none:
                sizes = " and ".join(f"M{one.thread} \u00d7 {size}" for size in none)
                text += f" No screw {sizes} is on the shopping list."
            title = f"{short_name(parts[piece])}: the places of its screws"
            found.append((title, text, one.row.file))
    return tuple(found)
