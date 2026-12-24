"""The assembly record: every piece of a design, where it sits, and what is meant to touch.

``modules/integration/assembly.json`` (format ``physgate.assembly/1``) lists the pieces, the
fasteners, the joints and poses the design moves through, and the relations between pieces: the
places where two of them are meant to share space or to keep apart. :mod:`assembly_fit` checks it.

- **Every number has its unit**, ``{"value": 4, "unit": "mm"}``: lengths in mm, angles in deg,
  counts in 1. A direction is three plain numbers and a step is a plain whole number; neither is a
  quantity. A field that is missing, or that this version does not name, is refused.
- **One frame.** Everything is stated in the assembly's own frame, z up, as the pieces sit when
  every joint is at zero. A piece is turned about its own x, y and z (the matrix is
  ``Rx @ Ry @ Rz``) and then moved to its position.
- **A piece's shape** is ``exact``, a STEP file of the run named from the run's root, with the
  :func:`geometry.geometry_hash` of the shape or, for a shape that gets none, the file's sha256;
  or it is an ``envelope``, a plain box or cylinder (its axis along z) centred on the piece's own
  origin, with how far the real part may differ from it. A bought part that one plain body does not
  follow is several pieces: ``part_of`` names the first of them, and the others are not counted.
- **A screw is never drawn.** A fastener gives its standard, size, length, seat and direction. The
  seat is the point on its axis where the head, or the washers under it, rest on the part; the
  direction points from the head to the tip. A nut is ``at`` a distance from the seat along that
  direction, where it, or the washers under it, rest; ``flat`` is the direction one of its flats
  faces, or null where that is left open. A standard, a size or a length :mod:`fastener_table`
  does not hold is refused; a length its source does not list is read, and the check says so.
- **Each place is its own entry.** Pieces of one ``item`` repeat its ``quantity``, the total
  needed, and the entries are counted against it, all but those that are ``part_of`` another.
- **Relations** name two entries, ``a`` and ``b``: ``thread`` (a fastener, the piece it goes into
  the length of ``engagement`` and the ``material`` the thread is in, one of
  :data:`fastener_table.ENGAGEMENT` or "not known"),
  ``press_fit`` (``interference``, on the diameter), ``crush``
  (``b`` pressed into the soft ``a``: how deep, and the ``direction`` in which it was pressed, from
  the soft face inwards),
  ``held`` (nothing drawn holds them together: the ``gap`` between them), ``gear_mesh`` (the
  ``module``, each gear's number of teeth and centre, and the ``axis`` both turn about),
  ``other_gears`` (gears that is not true of: crossing axes, shifted teeth) and
  ``clearance`` (``at_least`` so far apart, in the ``poses`` named). All but a thread and a
  clearance give a ``reason``. :mod:`assembly_relations` says what each covers.
- **Every entry says what is not the run's own** in ``not_from_run``: a list of texts, one for each
  thing its author set, moved, cut or took from a maker's sheet; empty where nothing was. The
  report prints them all, for a finding may be about them and not about the design.
- **Joints** form chains: each names its parent, or null. A pose gives joints their values; one it
  does not name is at zero.

A record is read whole or refused, with the entry and the reason, so its author can mend it. A run
with no record is neither: :func:`read` answers :class:`NotRecorded`.

This file runs on the tool environment's interpreter, needs the standard library only, and
imports nothing of the harness.
"""

from __future__ import annotations

import json
import math
import os
import re
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import fastener_table  # noqa: E402
from result_file import HelperRefusedError  # noqa: E402

#: The layout this file reads. A record of another is refused, never guessed at.
FORMAT = "physgate.assembly/1"
#: Where a run keeps its record, from the run's root.
PLACE = "modules/integration/assembly.json"
#: The most a record may hold.
MAX_RECORD_BYTES = 4 << 20
#: The most entries any list of a record may hold.
MAX_ENTRIES = 2000
#: The most joints in one chain, and the most washers of one screw: far more than a design has.
MAX_CHAIN = 50
MAX_WASHERS = 10
#: The furthest anything is from the origin, or the most it measures, in mm.
REACH_MM = 5000.0
#: The most a joint or a piece is turned, in deg.
MAX_TURN = 360.0
#: The least side of a shape that is drawn, in mm. The kernel fails on a smaller one, and nothing in
#: a design is made so small.
LEAST_MM = 0.01
#: The components of a point, a rotation and a direction.
AXES = 3
#: How far two directions' product may lie from square and still be called square.
SQUARE = 1e-6

NOT_RECORDED = "not recorded"
MAKING = ("printed", "bought", "made")
PRINTED = "printed"
FACES = ("+x", "-x", "+y", "-y", "+z", "-z")
ID = re.compile(r"[a-z][a-z0-9_]{0,63}")
GEOMETRY_HASH = re.compile(r"sha256:[0-9a-f]{64}")
SHA256 = re.compile(r"[0-9a-f]{64}")
#: A STEP file of the run: plain names from the run's root, none hidden, never a way out of it.
STEP_FILE = re.compile(
    r"(?:[A-Za-z0-9_][A-Za-z0-9._-]*/)*[A-Za-z0-9_][A-Za-z0-9._-]*\.(?:step|stp)"
)

Vec = tuple[float, float, float]


@dataclass(frozen=True)
class Exact:
    """A shape read from a STEP file of the run, held to the hash the record gives."""

    file: str
    geometry_hash: str | None
    sha256: str | None


@dataclass(frozen=True)
class Envelope:
    """A plain box, or a cylinder along z, around a part, and how far the part may differ."""

    box: Vec | None
    diameter: float | None
    length: float | None
    uncertainty: float


@dataclass(frozen=True)
class Piece:
    """One piece in one place."""

    id: str
    item: str
    part_of: str | None
    name: str
    part_number: str | None
    making: str
    print_face: str | None
    quantity: int
    step: int
    moves_with: str | None
    shape: Exact | Envelope
    position: Vec
    rotation: Vec
    not_from_run: tuple[str, ...] = ()


@dataclass(frozen=True)
class Nut:
    """A fastener's nut: its standard, how far from the seat it rests, and where a flat faces."""

    standard: str
    at: float
    flat: Vec | None


@dataclass(frozen=True)
class Washer:
    """One washer of a fastener, under its head or under its nut, the first nearest the part."""

    standard: str
    under: str


@dataclass(frozen=True)
class Fastener:
    """One screw in one place, by its standard and never by a shape."""

    id: str
    standard: str
    size: str
    length: float
    seat: Vec
    direction: Vec
    through: tuple[str, ...]
    into: str | None
    nut: Nut | None
    washers: tuple[Washer, ...]
    step: int
    moves_with: str | None
    not_from_run: tuple[str, ...] = ()


@dataclass(frozen=True)
class Joint:
    """One way the design moves: a turn about, or a slide along, an axis through a point."""

    id: str
    parent: str | None
    kind: str
    point: Vec
    axis: Vec
    not_from_run: tuple[str, ...] = ()


@dataclass(frozen=True)
class Pose:
    """One position of the design: each joint's value, in deg for a turn and mm for a slide."""

    id: str
    joints: Mapping[str, float]
    not_from_run: tuple[str, ...] = ()


@dataclass(frozen=True)
class Relation:
    """Two entries that are meant to share space, to be held apart, or to keep a distance.

    ``numbers`` are in mm, ``counts`` whole, ``points`` and ``directions`` in the assembly's frame,
    by the names the record gives them.
    """

    kind: str
    a: str
    b: str
    numbers: Mapping[str, float]
    points: Mapping[str, Vec]
    directions: Mapping[str, Vec]
    poses: tuple[str, ...]
    reason: str | None
    counts: Mapping[str, int] = field(default_factory=dict)
    material: str | None = None
    not_from_run: tuple[str, ...] = ()


@dataclass(frozen=True)
class Record:
    """A whole assembly record, read."""

    joints: tuple[Joint, ...]
    poses: tuple[Pose, ...]
    pieces: tuple[Piece, ...]
    fasteners: tuple[Fastener, ...]
    relations: tuple[Relation, ...]


@dataclass(frozen=True)
class NotRecorded:
    """What a run with no assembly record is told: nothing was checked, and why."""

    reason: str
    state: str = NOT_RECORDED


# ---- one value ----------------------------------------------------------------------------------


def _fields(given: Any, names: Sequence[str], where: str) -> dict[str, Any]:  # noqa: ANN401 - JSON
    if not isinstance(given, dict):
        raise HelperRefusedError(f"{where} is not an object")
    missing = [name for name in names if name not in given]
    extra = sorted(set(given) - set(names))
    if missing:
        raise HelperRefusedError(f"{where} does not state its {', '.join(missing)}")
    if extra:
        raise HelperRefusedError(f"{where} has a field this format does not name: {extra}")
    return given


def _list(given: Any, where: str) -> list[Any]:  # noqa: ANN401 - JSON
    if not isinstance(given, list):
        raise HelperRefusedError(f"{where} is not a list")
    if len(given) > MAX_ENTRIES:
        raise HelperRefusedError(f"{where} holds more than {MAX_ENTRIES} entries")
    return given


def _number(given: Any, reach: float, where: str) -> float:  # noqa: ANN401 - JSON
    if isinstance(given, bool) or not isinstance(given, (int, float)):
        raise HelperRefusedError(f"{where} is not a number")
    if not -reach <= given <= reach:
        raise HelperRefusedError(f"{where} is beyond {reach:g}, or not finite")
    return given


def _quantity(given: Any, unit: str, where: str) -> Any:  # noqa: ANN401 - JSON
    """The value of a ``{value, unit}`` pair in exactly ``unit``."""
    if not isinstance(given, dict):
        raise HelperRefusedError(f"{where} is a bare value; it is given as a value with its unit")
    pair = _fields(given, ("value", "unit"), where)
    if pair["unit"] != unit:
        raise HelperRefusedError(f"{where} is in {pair['unit']!r}; it is given in {unit!r}")
    return pair["value"]


def _mm(given: Any, where: str) -> float:  # noqa: ANN401 - JSON
    """A length of zero or more."""
    value = _number(_quantity(given, "mm", where), REACH_MM, where)
    if value < 0:
        raise HelperRefusedError(f"{where} is below zero")
    return value


def _size(given: Any, where: str) -> float:  # noqa: ANN401 - JSON
    """A length above zero."""
    value = _mm(given, where)
    if value == 0:
        raise HelperRefusedError(f"{where} is zero")
    return value


def _side(given: Any, where: str) -> float:  # noqa: ANN401 - JSON
    """A length that is drawn: one of :data:`LEAST_MM` or more."""
    value = _mm(given, where)
    if value < LEAST_MM:
        raise HelperRefusedError(f"{where} is below {LEAST_MM:g} mm, too small to draw")
    return value


def _three(given: Any, reach: float, where: str) -> Vec:  # noqa: ANN401 - JSON
    if not isinstance(given, list) or len(given) != AXES:
        raise HelperRefusedError(f"{where} is not three numbers")
    x, y, z = (_number(number, reach, where) for number in given)
    return x, y, z


def _point(given: Any, where: str) -> Vec:  # noqa: ANN401 - JSON
    return _three(_quantity(given, "mm", where), REACH_MM, where)


def _direction(given: Any, where: str) -> Vec:  # noqa: ANN401 - JSON
    """A direction, brought to length one."""
    x, y, z = _three(given, REACH_MM, where)
    length = math.hypot(x, y, z)
    if length < SQUARE:
        raise HelperRefusedError(f"{where} points nowhere: its three numbers are all zero")
    return x / length, y / length, z / length


def _count(given: Any, where: str) -> int:  # noqa: ANN401 - JSON
    value = _quantity(given, "1", where)
    if isinstance(value, bool) or not isinstance(value, int) or not 0 < value <= MAX_ENTRIES:
        raise HelperRefusedError(f"{where} is not a whole number above zero")
    return value


def _step(given: Any, where: str) -> int:  # noqa: ANN401 - JSON
    if isinstance(given, bool) or not isinstance(given, int) or not 0 <= given <= MAX_ENTRIES:
        raise HelperRefusedError(f"{where} is not a whole number of zero or more")
    return given


def _text(given: Any, where: str) -> str:  # noqa: ANN401 - JSON
    if not isinstance(given, str) or not given.strip() or len(given) > MAX_ENTRIES:
        raise HelperRefusedError(f"{where} is not a text")
    return given.strip()


def _own(given: Any, where: str) -> tuple[str, ...]:  # noqa: ANN401 - JSON
    """What of an entry its author set and the run did not."""
    return tuple(
        _text(one, f"{where} not_from_run") for one in _list(given, f"{where} not_from_run")
    )


def _one_of(given: Any, known: Sequence[str], where: str) -> str:  # noqa: ANN401 - JSON
    if not isinstance(given, str) or given not in known:
        raise HelperRefusedError(f"{where} is {given!r}, not one of {', '.join(known) or 'none'}")
    return given


def _id(given: Any, where: str) -> str:  # noqa: ANN401 - JSON
    if not isinstance(given, str) or not ID.fullmatch(given):
        raise HelperRefusedError(f"{where} is not lower-case letters, digits and _, letter first")
    return given


def _or_null(read: Callable[[Any, str], Any], given: Any, where: str) -> Any:  # noqa: ANN401 - JSON
    return None if given is None else read(given, where)


def _named(given: Any, what: str, index: int) -> str:  # noqa: ANN401 - JSON
    """How an entry is called in a refusal: by its id where it has one, else by its place."""
    own = given.get("id") if isinstance(given, dict) else None
    return f"{what} {own}" if isinstance(own, str) and ID.fullmatch(own) else f"{what} {index + 1}"


# ---- one entry ----------------------------------------------------------------------------------


def _shape(given: Any, where: str) -> Exact | Envelope:  # noqa: ANN401 - JSON
    kind = _one_of(given.get("kind") if isinstance(given, dict) else None, SHAPES, f"{where} kind")
    if kind == "exact":
        by = "sha256" if "sha256" in given else "geometry_hash"
        _fields(given, ("kind", "file", by), where)
        if not isinstance(given["file"], str) or not STEP_FILE.fullmatch(given["file"]):
            raise HelperRefusedError(f"{where} file is not a STEP file named from the run's root")
        pattern = SHA256 if by == "sha256" else GEOMETRY_HASH
        if not isinstance(given[by], str) or not pattern.fullmatch(given[by]):
            raise HelperRefusedError(f"{where} {by} is not written as one")
        return Exact(given["file"], given.get("geometry_hash"), given.get("sha256"))
    form = "cylinder" if "cylinder" in given else "box"
    _fields(given, ("kind", form, "uncertainty"), where)
    uncertainty = _mm(given["uncertainty"], f"{where} uncertainty")
    if form == "cylinder":
        round_ = _fields(given["cylinder"], ("diameter", "length"), f"{where} cylinder")
        diameter = _side(round_["diameter"], f"{where} diameter")
        return Envelope(None, diameter, _side(round_["length"], f"{where} length"), uncertainty)
    sides = _point(given["box"], f"{where} box")
    if min(sides) < LEAST_MM:
        raise HelperRefusedError(f"{where} box has a side below {LEAST_MM:g} mm, too small to draw")
    return Envelope(sides, None, None, uncertainty)


SHAPES = ("exact", "envelope")
PIECE = (
    "id",
    "item",
    "part_of",
    "name",
    "part_number",
    "making",
    "print_face",
    "quantity",
    "step",
    "moves_with",
    "shape",
    "position",
    "rotation",
    "not_from_run",
)


def _piece(given: Any, joints: Sequence[str], where: str) -> Piece:  # noqa: ANN401 - JSON
    found = _fields(given, PIECE, where)
    making = _one_of(found["making"], MAKING, f"{where} making")
    face = found["print_face"]
    if making == PRINTED:
        _one_of(face, FACES, f"{where} print_face")
    elif face is not None:
        raise HelperRefusedError(f"{where} is not printed, so its print_face is null")
    return Piece(
        id=_id(found["id"], f"{where} id"),
        item=_id(found["item"], f"{where} item"),
        part_of=_or_null(_id, found["part_of"], f"{where} part_of"),
        name=_text(found["name"], f"{where} name"),
        part_number=_or_null(_text, found["part_number"], f"{where} part_number"),
        making=making,
        print_face=face,
        quantity=_count(found["quantity"], f"{where} quantity"),
        step=_step(found["step"], f"{where} step"),
        moves_with=_moves_with(found["moves_with"], joints, where),
        shape=_shape(found["shape"], f"{where} shape"),
        position=_point(found["position"], f"{where} position"),
        rotation=_three(
            _quantity(found["rotation"], "deg", f"{where} rotation"), MAX_TURN, f"{where} rotation"
        ),
        not_from_run=_own(found["not_from_run"], where),
    )


def _moves_with(given: Any, joints: Sequence[str], where: str) -> str | None:  # noqa: ANN401 - JSON
    return None if given is None else _one_of(given, joints, f"{where} moves_with")


FASTENER = (
    "id",
    "standard",
    "size",
    "length",
    "seat",
    "direction",
    "through",
    "into",
    "nut",
    "washers",
    "step",
    "moves_with",
    "not_from_run",
)


def _nut(given: Any, direction: Vec, where: str) -> Nut:  # noqa: ANN401 - JSON
    found = _fields(given, ("standard", "at", "flat"), where)
    flat = _or_null(_direction, found["flat"], f"{where} flat")
    if flat is not None and abs(sum(a * b for a, b in zip(flat, direction, strict=True))) > SQUARE:
        raise HelperRefusedError(f"{where} flat is not square to the screw's direction")
    return Nut(
        _text(found["standard"], f"{where} standard"), _size(found["at"], f"{where} at"), flat
    )


def _washer(given: Any, nut: Nut | None, where: str) -> Washer:  # noqa: ANN401 - JSON
    found = _fields(given, ("standard", "under"), where)
    places = ("head",) if nut is None else ("head", "nut")
    under = _one_of(found["under"], places, f"{where} under")
    return Washer(_text(found["standard"], f"{where} standard"), under)


def _known(standard: Any, size: str, kind: str, where: str) -> fastener_table.Row:  # noqa: ANN401 - JSON
    """The table's row for a part of a fastener; one the table does not hold is refused."""
    try:
        return fastener_table.row(_text(standard, f"{where} standard"), size, kind)
    except HelperRefusedError as refused:
        raise HelperRefusedError(f"{where}: {refused}") from refused


def _fastener(
    given: Any,  # noqa: ANN401 - JSON
    pieces: Sequence[str],
    joints: Sequence[str],
    where: str,
) -> Fastener:
    found = _fields(given, FASTENER, where)
    direction = _direction(found["direction"], f"{where} direction")
    through = tuple(
        _one_of(name, pieces, f"{where} through") for name in _list(found["through"], where)
    )
    into = None if found["into"] is None else _one_of(found["into"], pieces, f"{where} into")
    nut = None if found["nut"] is None else _nut(found["nut"], direction, f"{where} nut")
    if into is None and nut is None:
        raise HelperRefusedError(f"{where} goes into no piece and has no nut, so nothing holds it")
    if len({*through, into}) != len(through) + 1:
        raise HelperRefusedError(f"{where} names one piece twice in through and into")
    size = _text(found["size"], f"{where} size")
    if len(_list(found["washers"], f"{where} washers")) > MAX_WASHERS:
        raise HelperRefusedError(f"{where} has more than {MAX_WASHERS} washers")
    washers = tuple(
        _washer(one, nut, f"{where} washer") for one in _list(found["washers"], f"{where} washers")
    )
    row = _known(found["standard"], size, "screw", where)
    if nut is not None:
        _known(nut.standard, size, "nut", where)
    for washer in washers:
        _known(washer.standard, size, "washer", where)
        if row.head == "none" and washer.under == "head":
            raise HelperRefusedError(f"{where} has no head, so no washer lies under one")
    return Fastener(
        id=_id(found["id"], f"{where} id"),
        standard=row.standard,
        size=size,
        length=_side(found["length"], f"{where} length"),
        seat=_point(found["seat"], f"{where} seat"),
        direction=direction,
        through=through,
        into=into,
        nut=nut,
        washers=washers,
        step=_step(found["step"], f"{where} step"),
        moves_with=_moves_with(found["moves_with"], joints, where),
        not_from_run=_own(found["not_from_run"], where),
    )


def _joint(given: Any, before: Sequence[str], where: str) -> Joint:  # noqa: ANN401 - JSON
    """One joint; its parent is one listed before it, so no chain closes on itself."""
    found = _fields(given, ("id", "parent", "kind", "point", "axis", "not_from_run"), where)
    parent = found["parent"]
    return Joint(
        id=_id(found["id"], f"{where} id"),
        parent=None if parent is None else _one_of(parent, before, f"{where} parent"),
        kind=_one_of(found["kind"], tuple(JOINT_UNITS), f"{where} kind"),
        point=_point(found["point"], f"{where} point"),
        axis=_direction(found["axis"], f"{where} axis"),
        not_from_run=_own(found["not_from_run"], where),
    )


#: The kinds of joint, and the unit a pose gives each in.
JOINT_UNITS = {"turn": "deg", "slide": "mm"}
_REACH = {"deg": MAX_TURN, "mm": REACH_MM}


def _pose(given: Any, joints: Mapping[str, Joint], where: str) -> Pose:  # noqa: ANN401 - JSON
    found = _fields(given, ("id", "joints", "not_from_run"), where)
    if not isinstance(found["joints"], dict):
        raise HelperRefusedError(f"{where} joints is not an object")
    values = {}
    for name, value in found["joints"].items():
        unit = JOINT_UNITS[joints[_one_of(name, tuple(joints), f"{where} joint")].kind]
        values[name] = _number(
            _quantity(value, unit, f"{where} {name}"), _REACH[unit], f"{where} {name}"
        )
    return Pose(_id(found["id"], f"{where} id"), values, _own(found["not_from_run"], where))


@dataclass(frozen=True)
class _Layout:
    """What one kind of relation states: its lengths, counts, points and directions."""

    numbers: tuple[str, ...] = ()
    counts: tuple[str, ...] = ()
    points: tuple[str, ...] = ()
    directions: tuple[str, ...] = ()
    #: Fields beside those: a reason for every one but the two whose numbers are the reason.
    more: tuple[str, ...] = ("reason",)


#: Every kind of relation and what it states. A thread names a fastener and the piece it goes
#: into; a clearance names any two entries, and a hold, which covers no space, may name a fastener
#: first. Every other kind is between two pieces, so that none can excuse a screw's head.
RELATIONS = {
    "thread": _Layout(numbers=("engagement",), more=("material",)),
    "clearance": _Layout(numbers=("at_least",), more=("poses",)),
    "press_fit": _Layout(numbers=("interference",)),
    "crush": _Layout(numbers=("depth",), directions=("direction",)),
    "held": _Layout(numbers=("gap",)),
    "gear_mesh": _Layout(
        numbers=("module",),
        counts=("teeth_a", "teeth_b"),
        points=("centre_a", "centre_b"),
        directions=("axis",),
    ),
    "other_gears": _Layout(),
}


def _relation(
    given: Any,  # noqa: ANN401 - JSON
    pieces: Sequence[str],
    fasteners: Mapping[str, Fastener],
    poses: Sequence[str],
    where: str,
) -> Relation:
    kind = _one_of(
        given.get("kind") if isinstance(given, dict) else None, tuple(RELATIONS), f"{where} kind"
    )
    layout, where = RELATIONS[kind], f"{where} ({kind})"
    names = ("kind", "a", "b", "not_from_run", *layout.numbers, *layout.counts)
    names += (*layout.points, *layout.directions, *layout.more)
    found = _fields(given, names, where)
    either = (*pieces, *fasteners)
    first = {"thread": tuple(fasteners), "clearance": either, "held": either}.get(kind, pieces)
    a = _one_of(found["a"], first, f"{where} a")
    b = _one_of(found["b"], either if kind == "clearance" else pieces, f"{where} b")
    if a == b:
        raise HelperRefusedError(f"{where} names one entry twice")
    if kind == "thread" and fasteners[a].into != b:
        raise HelperRefusedError(f"{where}: {a} does not go into {b}")
    numbers = {name: _size(found[name], f"{where} {name}") for name in layout.numbers}
    material = None
    if "material" in layout.more:
        known = (*fastener_table.ENGAGEMENT, fastener_table.UNKNOWN)
        material = _one_of(found["material"], known, f"{where} material")
    stated: tuple[str, ...] = ()
    if "poses" in layout.more:
        listed = _list(found["poses"], f"{where} poses")
        stated = tuple(_one_of(name, poses, f"{where} poses") for name in listed)
        if not stated:
            raise HelperRefusedError(f"{where} names no pose")
    return Relation(
        kind=kind,
        a=a,
        b=b,
        numbers=numbers,
        points={name: _point(found[name], f"{where} {name}") for name in layout.points},
        directions={name: _direction(found[name], f"{where} {name}") for name in layout.directions},
        poses=stated,
        reason=_text(found["reason"], f"{where} reason") if "reason" in layout.more else None,
        counts={name: _count(found[name], f"{where} {name}") for name in layout.counts},
        material=material,
        not_from_run=_own(found["not_from_run"], where),
    )


# ---- the whole record ---------------------------------------------------------------------------


def once(names: Sequence[Any], what: str) -> None:
    """Refuse ``names`` where one is there twice.

    Raises:
        HelperRefusedError: a name is repeated; it is named with ``what``.
    """
    seen = set()
    for name in names:
        if name in seen:
            raise HelperRefusedError(f"{what} {name} is there twice")
        seen.add(name)


def _no_repeats(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    once([name for name, _ in pairs], "the field")
    return dict(pairs)


def _no_constant(name: str) -> None:
    raise HelperRefusedError(f"{name} is not a number a record may hold")


def load_json(text: str, what: str) -> Any:  # noqa: ANN401 - JSON
    """``text`` as JSON with no field twice and no number that is not finite.

    Raises:
        HelperRefusedError: it is not.
    """
    try:
        return json.loads(text, object_pairs_hook=_no_repeats, parse_constant=_no_constant)
    except (ValueError, RecursionError) as exc:
        raise HelperRefusedError(f"{what} is not JSON: {str(exc)[:200]}") from exc


def parse(text: str) -> Record:
    """The record written in ``text``.

    Raises:
        HelperRefusedError: it is not a whole record of :data:`FORMAT`; the entry and the reason
            are named.
    """
    given = load_json(text, "the assembly record")
    names = ("format", "joints", "poses", "pieces", "fasteners", "relations")
    if isinstance(given, dict) and given.get("format") != FORMAT:
        raise HelperRefusedError(f"the record's format is {given.get('format')!r}, not {FORMAT!r}")
    whole = _fields(given, names, "the assembly record")
    joints: dict[str, Joint] = {}
    moved_by: dict[str | None, int] = {None: 0}
    listed = {name: _list(whole[name], name) for name in names[1:]}
    for index, one in enumerate(listed["joints"]):
        joint = _joint(one, tuple(joints), _named(one, "joint", index))
        once([*joints, joint.id], "joint")
        joints[joint.id] = joint
        moved_by[joint.id] = moved_by[joint.parent] + 1
        if moved_by[joint.id] > MAX_CHAIN:
            raise HelperRefusedError(f"joint {joint.id} ends a chain of more than {MAX_CHAIN}")
    poses = tuple(
        _pose(one, joints, _named(one, "pose", index)) for index, one in enumerate(listed["poses"])
    )
    if not poses:
        raise HelperRefusedError("the record states no pose; one with no joint moved is enough")
    once([pose.id for pose in poses], "pose")
    pieces = tuple(
        _piece(one, tuple(joints), _named(one, "piece", index))
        for index, one in enumerate(listed["pieces"])
    )
    if not pieces:
        raise HelperRefusedError("the record lists no piece")
    own = tuple(piece.id for piece in pieces)
    _parts(pieces)
    fasteners = tuple(
        _fastener(one, own, tuple(joints), _named(one, "fastener", index))
        for index, one in enumerate(listed["fasteners"])
    )
    once([*own, *(fastener.id for fastener in fasteners)], "the id")
    by_id = {fastener.id: fastener for fastener in fasteners}
    relations = tuple(
        _relation(one, own, by_id, [pose.id for pose in poses], f"relation {index + 1}")
        for index, one in enumerate(listed["relations"])
    )
    once([f"{r.kind} of {' and '.join(sorted((r.a, r.b)))}" for r in relations], "the relation")
    return Record(tuple(joints.values()), poses, pieces, fasteners, relations)


def _parts(pieces: Sequence[Piece]) -> None:
    """Refuse a piece that is part of one that is not there, is itself a part, or another item."""
    whole = {piece.id: piece.item for piece in pieces if piece.part_of is None}
    for piece in pieces:
        if piece.part_of is not None and whole.get(piece.part_of) != piece.item:
            raise HelperRefusedError(
                f"piece {piece.id} is part_of {piece.part_of}, which is no whole piece of the item "
                f"{piece.item}"
            )


def read(root: str | os.PathLike[str]) -> Record | NotRecorded:
    """The record of the run whose merged work is at ``root``, or that it has none.

    Raises:
        HelperRefusedError: there is a record and it cannot be read (:func:`parse`), or a link
            stands in its place.
    """
    path = os.fspath(root)
    for name in PLACE.split("/"):
        path = os.path.join(path, name)
        if os.path.islink(path):
            raise HelperRefusedError(f"{PLACE} is not this run's own: {name} is a link")
    if not os.path.lexists(path):
        return NotRecorded(f"the run has no {PLACE}")
    return parse(read_text(path, PLACE))


def read_text(path: str, what: str) -> str:
    """The text of a regular file of at most :data:`MAX_RECORD_BYTES`.

    Raises:
        HelperRefusedError: it is a link, no file, too large, or not UTF-8.
    """
    if os.path.islink(path) or not os.path.isfile(path):
        raise HelperRefusedError(f"{what} is not a regular file")
    with open(path, "rb") as handle:
        data = handle.read(MAX_RECORD_BYTES + 1)
    if len(data) > MAX_RECORD_BYTES:
        raise HelperRefusedError(f"{what} is larger than {MAX_RECORD_BYTES} bytes")
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise HelperRefusedError(f"{what} is not UTF-8 text") from exc
