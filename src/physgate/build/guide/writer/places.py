"""Where every part goes: read at references to the run's records, never written by the guide.

A reader who understands the run's files says where a fact stands: which file, which list, which
columns, which name. Nothing here takes a number from that reader. The numbers are read at the
reference, and each is held to what else the run says: a piece's pose to its own surface in the
assembly's file, or to its recorded centre of mass; a count to the rows found; a bought part's size
to the size its maker gives.

- A recorded pose is used exactly.
- A recorded middle is used exactly too. Which way the part lies follows from the recorded size,
  from the holes its screws go through, and for a screw or nut from the hole it stands in.
- What is still open is said on the part. Two holes that cross decide nothing: the part is listed.
- A part that floats or runs into another may slide along one axis, 3 mm at most, and is marked.
- Without a record, or where no such slide helps, a part is listed and not drawn in place.

Left and right are never read from a name: :func:`side_of` works them out from the front.
"""

from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from itertools import combinations, product
from typing import Literal, get_args

from pydantic import BaseModel

from physgate.build.guide.check import OVERLAP_MM3, TOUCH_MM, WAYS, left_of
from physgate.build.guide.schema import (
    MOST_ADJUSTED_MM,
    AdjustedAfter,
    Count,
    Drawing,
    Drawn,
    Figure,
    Fit,
    FittedAfter,
    FromRun,
    Instance,
    InstanceSource,
    Moved,
    Part,
    Polarity,
    Residual,
    Safety,
    Unplaced,
    Volume,
    WrittenAfter,
)
from physgate.build.guide.schema import Solid as Space
from physgate.build.guide.solids import (
    AXES,
    IDENTITY,
    Bounds,
    Matrix,
    Mesh,
    MeshError,
    Placed,
    Shapes,
    Triangle,
    Vec,
    bounds_of,
    minus,
    overlap,
    plus,
    rotation,
    touches,
    turned,
)
from physgate.build.guide.stops import ON_WIRES
from physgate.build.guide.writer.catalogue import (
    CATALOGUE,
    Entry,
    InRun,
    Mates,
    Mount,
    SizeError,
    body_of,
    drawn_of,
    shown,
)
from physgate.build.guide.writer.facts import (
    Collected,
    Gap,
    Judged,
    MadePiece,
    _Held,
)
from physgate.build.guide.writer.facts import Figure as Stated
from physgate.build.guide.writer.mates import Stand, stands
from physgate.build.guide.writer.meshes import (
    Hole,
    cross,
    dot,
    glb_of,
    holes_of,
    mass_of,
    middle_of,
    one_long,
    sides_of,
    solids_in,
    triangles_of,
)
from physgate.build.guide.writer.references import (
    Bought,
    Column,
    Described,
    InAssembly,
    InRows,
    PlaceError,
    References,
    Row,
    either_way,
    held,
    rows_of,
    three,
)
from physgate.build.guide.writer.safety import head_of, judge, worst
from physgate.build.guide.writer.spaces import length, position, space_of, turn
from physgate.build.guide.writer.tables import in_one, names_two, several_in, size_said
from physgate.build.guide.writer.words import is_name
from physgate.build.guide.writer.work import Sources, Work, WorkError

# -- what comes out ------------------------------------------------------------------------------

Kind = Literal["recorded", "adjusted", "fitted", "not_recorded", "refused"]
GapKind = Literal["not_recorded", "conflict", "unreadable"]


class Outcome(_Held):
    """What became of one part, or of several alike that no record tells apart."""

    part: str
    instance: str | None
    #: None where the run does not record how many there are.
    count: int | None
    kind: Kind
    why: str


@dataclass
class Resolved:
    """The parts, the places, the list of those without one, and the made pieces' models."""

    parts: list[Part] = field(default_factory=list)
    instances: list[Instance] = field(default_factory=list)
    unplaced: list[Unplaced] = field(default_factory=list)
    fits: list[Fit] = field(default_factory=list)
    outcomes: list[Outcome] = field(default_factory=list)
    gaps: list[Gap] = field(default_factory=list)
    #: The part number of each part that has one, by the part's id.
    numbers: dict[str, str] = field(default_factory=dict)
    #: The made pieces' model files, by the name the guide gives them.
    models: dict[str, bytes] = field(default_factory=dict)
    #: Every placed part's solid, by the instance.
    solids: dict[str, Placed] = field(default_factory=dict)
    #: The file and the name of the row that places a part, by the part's id.
    rows: dict[str, tuple[str, str]] = field(default_factory=dict)
    #: The part without a place that holds a placed one, by the placed part's id.
    held_by: dict[str, str] = field(default_factory=dict)

    def counts(self) -> dict[Kind, int]:
        """How many parts came out in each way; one that nobody counted is one."""
        found: Counter[Kind] = Counter()
        for one in self.outcomes:
            found[one.kind] += 1 if one.count is None else one.count
        return dict(found)


# -- turns ---------------------------------------------------------------------------------------


def times(a: Matrix, b: Matrix) -> Matrix:
    """``a`` after ``b``."""
    columns = [turned(a, (b[0][i], b[1][i], b[2][i])) for i in range(3)]
    x, y, z = ((columns[0][i], columns[1][i], columns[2][i]) for i in range(3))
    return x, y, z


def angles_of(m: Matrix) -> Vec:
    """The turns about x, y and z, in degrees, whose matrix is ``m``."""
    b = math.asin(max(-1.0, min(1.0, m[0][2])))
    if abs(m[0][2]) > 1 - 1e-9:
        a, c = math.atan2(m[2][1], m[1][1]), 0.0
    else:
        a, c = math.atan2(-m[1][2], m[2][2]), math.atan2(-m[0][1], m[0][0])
    x, y, z = (round(math.degrees(one), 6) + 0.0 for one in (a, b, c))
    return x, y, z


def _square_turns() -> tuple[Matrix, ...]:
    """The 24 ways a box lies along the axes."""
    found: dict[tuple[int, ...], Matrix] = {}
    for by in product((0.0, 90.0, 180.0, 270.0), repeat=3):
        m = rotation(turn(by))
        x, y, z = ((float(round(row[0])), float(round(row[1])), float(round(row[2]))) for row in m)
        found.setdefault(tuple(int(v) for row in (x, y, z) for v in row), (x, y, z))
    return tuple(found.values())


SQUARE_TURNS = _square_turns()


def standing(way: Vec) -> Matrix:
    """A turn that takes z to ``way``."""
    z = one_long(way)
    for square in SQUARE_TURNS:
        if math.dist((square[0][2], square[1][2], square[2][2]), z) < 1e-6:
            return square
    x = one_long(cross(min(AXES, key=lambda one: abs(dot(one, z))), z))
    y = cross(z, x)
    return (x[0], y[0], z[0]), (x[1], y[1], z[1]), (x[2], y[2], z[2])


#: Drawings that look the same turned about their own z.
ROUND: frozenset[Drawing] = frozenset({
    "screw_button", "screw_set", "screw_socket", "screw_socket_m2", "lock_nut", "nut", "washer",
    "o_ring", "hex_standoff", "shaft_collar", "push_on_ring", "round_cell", "miter_gear_20",
    "plain_cylinder",
})  # fmt: skip
#: Drawings that look the same upside down.
EITHER_END: frozenset[Drawing] = frozenset({
    "nut", "washer", "o_ring", "hex_standoff", "shaft_collar", "plain_cylinder", "plain_block",
    "foam_tape",
})  # fmt: skip
#: Drawings that look the same after any turn that puts their box on itself.
BLOCKS: frozenset[Drawing] = frozenset({"plain_block", "foam_tape"})
SCREWS: frozenset[Drawing] = frozenset({
    "screw_button", "screw_set", "screw_socket", "screw_socket_m2",
})  # fmt: skip
NUTS: frozenset[Drawing] = frozenset({"lock_nut", "nut"})

_ON_SHAFT = "The shaft is a close fit in its hole."
#: Kinds that share room on purpose: the most a pair may share, and why. Anything else that does
#: is refused.
FITS: Mapping[frozenset[Drawing | None], tuple[float, str]] = {
    frozenset({"gearmotor_25d", "screw_button"}): (
        45.0, "The screw turns into a threaded hole of the gearbox.",
    ),
    frozenset({"screw_set", "shaft_collar"}): (
        30.0, "The set screw goes through a threaded hole in the collar.",
    ),
    frozenset({"miter_gear_20"}): (
        120.0, "The teeth of the two gears reach into each other.",
    ),
    frozenset({"shaft_with_flat", "miter_gear_20"}): (6.0, _ON_SHAFT),
    frozenset({"shaft_with_flat", "shaft_collar"}): (6.0, _ON_SHAFT),
    frozenset({"shaft_with_flat", "push_on_ring"}): (6.0, _ON_SHAFT),
    frozenset({"balboa_kit", "miter_gear_20"}): (6.0, _ON_SHAFT),
    # None is a piece the run made.
    frozenset({"balboa_kit", None}): (6.0, _ON_SHAFT),
    frozenset({"shaft_with_flat", None}): (6.0, _ON_SHAFT),
}  # fmt: skip

#: How far a part's own size may be from the recorded one, in millimetres, for the two to be one.
SAME_SIZE_MM = 1.0
#: Further than this from every way it could lie, the size is of something else.
OTHER_SIZE_MM = 8.0
#: How far a middle may be from a hole's axis, and how far past its end, in millimetres.
ON_AXIS_MM = 0.5
PAST_END_MM = 10.0
#: A screw of 2 or 3 mm goes through holes of these diameters.
SCREW_HOLES = {"screw_socket_m2": (1.5, 3.0)}
M3_HOLES = (2.4, 4.5)
#: How far a part's own screw hole may be from a piece's, sideways and along.
MOUNT_MM = 0.6
# A spacer may stand between the two.
MOUNT_PAST_MM = 12.0
#: How far a recorded centre of mass and a piece's own may be apart, in millimetres.
SAME_PLACE_MM = 0.1
SLIDE_STEP_MM = 0.25
SLIDE_FINE_MM = 0.05

PARALLEL = math.cos(math.radians(5))
NO_COUNT = "the run does not record how many of it the build takes"
ONE_OF_SEVERAL = (
    "its record offers it beside another part, and does not say whether it takes that one's place "
    "or goes with it"
)
SEVERAL = "one recorded point stands for several of them, and not for each one's place"
TWO_WAYS = "holes in two directions go through its recorded middle, and no record says which"
UNCONFIRMED = (
    "One list of the design gives its place, and nothing else confirms it. Compare it with the "
    "parts round it before you fasten it."
)
WHICH_WAY = (
    "This guide could not read which way round it goes. The picture shows one way as an example."
)
EITHER_WAY = "The design says that it goes on either way round."
#: What stands on the page for a word of the reader's own in a reason.
LEFT_OUT = "(a name that was given)"
_TEXTS = (".py", ".md", ".csv", ".tsv", ".json", ".h", ".ini", ".txt")
_OF_THE_FORM = frozenset({"rows", "solids", "constant", "bought", "fastener", *get_args(Drawing)})
A_PART = "A part of the design"


_ZERO: Vec = (0.0, 0.0, 0.0)


@dataclass(frozen=True)
class _Way:
    """One way a part may lie: its turn, and where its own origin is then."""

    turn: Matrix
    at: Vec
    #: Already moved from the recorded middle: along which axis, and how far.
    moved: tuple[int, float] | None = None


@dataclass(frozen=True)
class _Spot:
    """One recorded middle, with the size and the solid where the run has them."""

    middle: Vec
    size: Vec | None
    solid: list[Triangle] | None
    source: str
    #: Whether it is the centre of mass.
    mass: bool = False


@dataclass(frozen=True)
class _Thing:
    """One bought part to place, with everything known of it."""

    part: str
    drawing: Drawing
    shape: tuple[Space, ...]
    ways: tuple[_Way, ...]
    source: str
    #: That the run gives it another size than it has.
    sized: str | None
    order: int


def _same_look(drawing: Drawing, sides: Vec, ways: Iterable[_Way]) -> tuple[_Way, ...]:
    """``ways`` without those that look like an earlier one."""
    kept: dict[tuple[object, ...], _Way] = {}
    for one in ways:
        spot = tuple(round(v, 3) for v in one.at)
        z = tuple(round(row[2], 3) + 0.0 for row in one.turn)
        key: tuple[object, ...]
        if drawing in BLOCKS:
            key = tuple(round(v, 3) for v in _box_sides(one.turn, sides))
        elif drawing in ROUND:
            back = tuple(-v + 0.0 for v in z)
            key = (max(z, back),) if drawing in EITHER_END else (z, spot)
        else:
            key = (*(round(v, 3) for row in one.turn for v in row), spot)
        kept.setdefault(key, one)
    return tuple(kept.values())


def _weighed(shape: tuple[Space, ...]) -> Vec:
    """The centre of mass of plain shapes, all of one stuff, by lines through them."""
    solid = Shapes(shape)
    low, high = solid.bounds
    n = 40
    total, at = 0.0, [0.0, 0.0, 0.0]
    for i, j in product(range(n), repeat=2):
        x = low[0] + (high[0] - low[0]) * (i + 0.5) / n
        y = low[1] + (high[1] - low[1]) * (j + 0.5) / n
        for a, b in solid.spans((x, y, 0.0), (0.0, 0.0, 1.0)):
            total += b - a
            for axis, value in enumerate((x, y, (a + b) / 2)):
                at[axis] += value * (b - a)
    return at[0] / total, at[1] / total, at[2] / total


def side_of(part: Bounds, build: Bounds, forward: str) -> Literal["left", "right", "middle"]:
    """Which side of the build a part lies on, looking ``forward``, with z up."""
    axis, way = left_of(forward)
    if forward not in WAYS:
        msg = f"{forward} is no way forward"
        raise PlaceError(msg)
    middle = middle_of(build)[axis]
    if way * (part[0 if way > 0 else 1][axis] - middle) > 0:
        return "left"
    if way * (part[1 if way > 0 else 0][axis] - middle) < 0:
        return "right"
    return "middle"


class _Resolver:
    def __init__(self, work: Work, collected: Collected, references: References) -> None:
        self.work = work
        self.collected = collected
        self.given = references
        self.out = Resolved()
        self.made = {one.name: one for one in collected.made}
        self.triangles: dict[str, list[Triangle]] = {}
        self.holes: list[Hole] = []
        #: The same by the placed piece they are in.
        self.holes_of: dict[str, list[Hole]] = {}
        #: Each solid of the assembly's file, and those that are a made piece's.
        self.solids: list[list[Triangle]] = []
        self.taken: set[int] = set()
        #: Why the assembly's file gives no solids, where it was named and gives none.
        self.unread: str | None = None
        self.drawing: dict[str, Drawing | None] = {}
        self.source: dict[str, str] = {}
        self.unsure: dict[str, str | None] = {}
        self.sized: dict[str, str | None] = {}
        self.moved: dict[str, tuple[int, float]] = {}
        #: Where a part stands by what it is joined to, and the placed pieces it was joined to.
        self.fitted: dict[str, tuple[Stand, tuple[str, ...]]] = {}
        self.part_of: dict[str, str] = {}
        self.nuts: list[Vec] = []
        #: The parts drawn one way round of several, in the order they were met.
        self.unsettled: dict[str, None] = {}
        self.numbers: Counter[str] = Counter()
        #: How many of each bought part the run records; none where it does not.
        self.counted: dict[str, int | None] = {}
        #: Why a reference is refused, where its count goes against the run's record.
        self.against: dict[str, str] = {}

    # -- small helps

    def say(self, about: str, text: str, kind: GapKind) -> None:
        self.out.gaps.append(Gap(kind=kind, about=about, text=text))

    def lost(self, part: str, count: int | None, kind: Kind, why: str) -> None:
        self.out.outcomes.append(Outcome(part=part, instance=None, count=count, kind=kind, why=why))

    def put(self, part: str, solid: Placed, drawing: Drawing | None, source: str) -> str:
        with held():
            # A part may still slide, and stands in the guide's space wherever it ends.
            position([v + math.copysign(MOST_ADJUSTED_MM, v) for v in solid.at])
            turn(angles_of(solid.turn))
        self.numbers[part] += 1
        name = f"{part}_{self.numbers[part]}"
        self.out.solids[name] = solid
        self.part_of[name] = part
        self.drawing[name] = drawing
        self.source[name] = source
        return name

    # -- made pieces

    def piece_of(self, row: Row, column: Column) -> MadePiece:
        said = row.cells.get(column)
        for one in self.made.values():
            if said in (one.name, one.geometry_hash):
                return one
        msg = f"line {row.line} of {row.file} names no piece the run made: {said}"
        raise PlaceError(msg)

    def surface(self, piece: MadePiece) -> list[Triangle]:
        if piece.name not in self.triangles:
            files = [one.file for one in piece.exports if one.file.endswith(".stl")]
            if not files:
                msg = f"the run has no STL file of {piece.name}"
                raise PlaceError(msg)
            try:
                found = triangles_of(self.work.read(files[0]))
                Mesh(found)
            except (MeshError, WorkError) as exc:
                msg = f"the file {files[0]} gives no solid: {exc}"
                raise PlaceError(msg) from None
            self.triangles[piece.name] = found
        return self.triangles[piece.name]

    def held_to(self, label: object, piece: MadePiece, turned_by: Matrix, at: Vec) -> str | None:
        """What the pose was held to, or none where the run has nothing else that says it."""
        there = [
            (plus(turned(turned_by, a), at), plus(turned(turned_by, b), at),
             plus(turned(turned_by, c), at))
            for a, b, c in self.surface(piece)
        ]  # fmt: skip
        volume, middle = mass_of(there)
        box = bounds_of(p for t in there for p in t)
        if self.unread is not None:
            msg = f"the file that would confirm its pose cannot be read: {self.unread}"
            raise PlaceError(msg)
        if self.solids:
            for number, one in enumerate(self.solids):
                if number in self.taken:
                    continue
                other, centre = mass_of(one)
                ends = bounds_of(p for t in one for p in t)
                if (
                    abs(other / volume - 1) < 1e-3
                    and math.dist(centre, middle) < SAME_PLACE_MM
                    and max(math.dist(a, b) for a, b in zip(box, ends, strict=True)) < 1.0
                ):
                    self.taken.add(number)
                    return "its surface in the assembly's file"
            msg = "the assembly's file does not have it there"
            raise PlaceError(msg)
        if self.given.weighed is not None:
            listed = self.given.centres.get(self.given.weighed)
            if listed is None:
                msg = f"there is no list {self.given.weighed} to hold its pose to"
                raise PlaceError(msg)
            for row in rows_of(self.work, listed):
                if row.cells.get(listed.label) == label:
                    if math.dist(three(row, listed.centre, "centre"), middle) > SAME_PLACE_MM:
                        msg = f"line {row.line} of {row.file} has its centre of mass elsewhere"
                        raise PlaceError(msg)
                    return "its recorded centre of mass"
        return None

    def pieces(self) -> None:
        if self.given.assembly is not None:
            try:
                with held():
                    self.solids = solids_in(triangles_of(self.work.read(self.given.assembly)))
                if not self.solids:
                    self.unread = "it has no solid in it"
            except (MeshError, WorkError, PlaceError) as exc:
                self.unread = str(exc)
            if self.unread is not None:
                self.say(self.given.assembly, self.unread, "unreadable")
        placed: Counter[str] = Counter()
        for listed in self.given.poses:
            try:
                rows = rows_of(self.work, listed)
            except PlaceError as exc:
                self.say(listed.file, str(exc), "unreadable")
                continue
            for row in rows:
                if row.cells.get(listed.piece) in (None, ""):
                    continue
                label = str(row.cells.get(listed.label))
                try:
                    piece = self.piece_of(row, listed.piece)
                except PlaceError:
                    # A row of something else: the whole assembly's, say.
                    continue
                try:
                    with held():
                        at = three(row, listed.position, "position") if listed.position else _ZERO
                        by = _ZERO if listed.turn is None else three(row, (listed.turn,), "turn")
                        way = rotation(turn(by))
                        spot = (at[0], at[1], at[2])
                        how = self.held_to(row.cells.get(listed.label), piece, way, spot)
                        solid = Placed.put(Mesh(self.surface(piece)), way, spot)
                    name = self.put(piece.name, solid, None, row.file)
                except (PlaceError, WorkError) as exc:
                    self.say(label, str(exc), "conflict")
                    self.lost(piece.name, 1, "refused", str(exc))
                    placed[piece.name] += 1
                    continue
                placed[piece.name] += 1
                if how is None:
                    self.unsure[name] = UNCONFIRMED
                    self.say(label, "nothing else the run has confirms its pose", "not_recorded")
                self.holes_of[name] = [
                    one.placed(way, spot) for one in holes_of(self.surface(piece))
                ]
                self.holes += self.holes_of[name]
                self.out.outcomes.append(
                    Outcome(
                        part=piece.name, instance=name, count=1, kind="recorded",
                        why=f"its pose in {row.file}, line {row.line}"
                        + ("" if how is None else f", held to {how}"),
                    )
                )  # fmt: skip
        for name in self.made:
            if not placed[name]:
                self.lost(name, 1, "not_recorded", "no list of the run gives it a pose")
                placed[name] += 1
        for name, count in placed.items():
            self.piece_part(self.made[name], count)

    def piece_part(self, piece: MadePiece, count: int) -> None:
        if piece.how is None:
            self.say(piece.name, "no record says how it is made: it is taken as cut metal, the "
                     "stronger warning", "conflict")  # fmt: skip
        role: Literal["printed", "made"] = "printed" if piece.how == "printed" else "made"
        try:
            model = glb_of(self.surface(piece))
        except PlaceError as exc:
            self.say(piece.name, str(exc), "unreadable")
            return
        file = f"parts/{piece.name}.glb"
        self.out.models[file] = model
        self.out.parts.append(
            Part(
                source=FromRun(kind="run", file=piece.exports[0].file),
                id=piece.name,
                name=piece.name.replace("_", " ").capitalize(),
                role=role,
                count=Count(value=count, unit="piece"),
                file=file,
                safety=Safety(category="none" if role == "printed" else "cut_metal"),
            )
        )

    # -- bought parts

    def known(self, one: Bought) -> tuple[Part, Entry | None]:
        """The part as the guide lists it, and what the catalogue knows of it."""
        source: FromRun | WrittenAfter
        if isinstance(one.part, Described):
            given = one.part
            # The run's own name for it, in the row it is placed by, may say a graver thing.
            row = one.at.named if isinstance(one.at, InRows) else ""
            said = (given.judged, judge(row, {}).category)
            judged = worst(k for k in said if k is not None) or given.judged
            entry = Entry.model_construct(
                name=given.name or "", role=given.role,
                category=given.category, drawing=given.drawing,
                sizes=given.sizes, page=None, supply=None, body=None, mounts=(), leaves=None,
                pins={},
            )  # fmt: skip
            files = [s.source.file for s in given.sizes.values() if isinstance(s.source, InRun)]
            source = (
                FromRun(kind="run", file=files[0])
                if files
                else WrittenAfter(kind="written_after_the_run_by_an_ai")
            )
            try:
                drawn, shape, _ = drawn_of(entry, self.work)
            except SizeError as exc:
                self.say(one.id, str(exc), "unreadable")
                drawn, shape = None, ()
            part = Part(
                source=source, id=one.id, name=_name_of(given, drawn), role=given.role,
                count=_count(self.counted[one.id]), drawn=drawn, shape=shape,
                safety=Safety(category=judged),
            )  # fmt: skip
            return part, entry
        facts = [f for f in self.collected.shopping if f.part_number == one.part]
        if len(facts) != 1:
            msg = f"the shopping list has {len(facts)} parts with the number {one.part}, not one"
            raise PlaceError(msg)
        seen = shown(facts[0], self.work)
        if seen.supply is not None:
            msg = f"{one.part} is a supply, which has no place"
            raise PlaceError(msg)
        if seen.lacks is not None:
            self.say(one.id, seen.lacks, "unreadable")
        part = Part(
            source=seen.source, id=one.id, name=seen.name, role=seen.role,
            count=_count(self.counted[one.id]), drawn=seen.drawn, shape=seen.shape,
            safety=safety_of(seen.safety),
        )  # fmt: skip
        return part, seen.entry

    def lines(self, drawing: Drawing, middle: Vec) -> list[Hole]:
        """The holes whose axis ``middle`` lies on, the nearest first."""
        low, high = SCREW_HOLES.get(drawing, M3_HOLES)
        if drawing not in SCREWS | NUTS | {"washer"}:
            low, high = 0.0, math.inf
        found: list[tuple[float, float, int]] = []
        for number, hole in enumerate(self.holes):
            aside, past = hole.off(middle)
            if low <= 2 * hole.radius <= high and aside <= ON_AXIS_MM and past <= PAST_END_MM:
                found.append((past, aside, number))
        return [self.holes[number] for _, _, number in sorted(found)]

    def head_side(self, drawing: Drawing, middle: Vec, hole: Hole) -> Vec | None:
        """Which way a screw's head, or a nut's far end, points along ``hole``; or none."""
        along = hole.way
        if drawing in NUTS:
            # A nut is turned onto the screw's end, against what the screw holds together.
            there = dot(minus(middle, hole.middle), along)
            return _along(along, there)
        near = [
            dot(minus(nut, hole.middle), along)
            for nut in self.nuts
            if hole.off(nut)[0] <= ON_AXIS_MM and hole.off(nut)[1] <= 20
        ]
        if near:
            return _along(along, -min(near, key=abs))
        wide = {
            math.copysign(1.0, dot(minus(one.middle, hole.middle), along))
            for one in self.holes
            if one.radius > hole.radius + 0.15
            and one.radius < 3 * hole.radius
            and abs(dot(one.way, along)) > 0.996
            and one.off(middle)[0] <= ON_AXIS_MM
            and one.off(middle)[1] <= PAST_END_MM
        }
        return _along(along, wide.pop()) if len(wide) == 1 else None

    def by_hole(self, drawing: Drawing, middle: Vec, own: Vec) -> tuple[_Way, ...]:
        holes = self.lines(drawing, middle)
        if not holes:
            msg = "no hole's axis goes through its recorded middle, so its direction is not known"
            raise PlaceError(msg)
        first = holes[0]
        across = [one for one in holes if abs(dot(one.way, first.way)) < PARALLEL]
        if drawing not in SCREWS | NUTS | {"washer"}:
            # Of anything else the room round it may still tell which hole it sits on.
            return tuple(
                _about(standing(_along(hole.way, sign)), middle, own)
                for hole in (first, *across)
                for sign in (1.0, -1.0)
            )
        if across:
            raise PlaceError(TWO_WAYS)
        side = None
        if drawing in SCREWS | NUTS:
            side = self.head_side(drawing, middle, first)
        ways = [first.way, _along(first.way, -1.0)] if side is None else [side]
        return tuple(_about(standing(way), middle, own) for way in ways)

    def mounted(self, mounts: Sequence[Mount], way: _Way) -> int:
        """How many of a part's screw holes lie on a hole of a made piece."""
        found = 0
        for mount in mounts:
            spot = plus(turned(way.turn, mount.at), way.at)
            along = turned(way.turn, mount.way)
            for hole in self.holes:
                aside, past = hole.off(spot)
                if (
                    hole.radius <= M3_HOLES[1] / 2
                    and aside <= MOUNT_MM
                    and past <= MOUNT_PAST_MM
                    and abs(dot(hole.way, along)) > 0.996
                ):
                    found += 1
                    break
        return found

    def onto(self, mounts: Sequence[Mount], ways: Iterable[_Way]) -> list[_Way]:
        """``ways`` slid along one axis until every screw hole lies on a piece's hole."""
        found: list[_Way] = []
        for way in ways:
            spot = plus(turned(way.turn, mounts[0].at), way.at)
            along = turned(way.turn, mounts[0].way)
            for hole in self.holes:
                if hole.radius > M3_HOLES[1] / 2 or abs(dot(hole.way, along)) < PARALLEL:
                    continue
                there = plus(hole.start, hole.way, dot(minus(spot, hole.start), hole.way))
                off = [round(one, 2) for one in minus(there, spot)]
                axis = max((0, 1, 2), key=[abs(one) for one in off].__getitem__)
                if not 0 < abs(off[axis]) <= MOST_ADJUSTED_MM:
                    continue
                moved = plus(way.at, AXES[axis], off[axis])
                slid = _Way(way.turn, moved, (axis, off[axis]))
                if self.mounted(mounts, slid) == len(mounts):
                    found.append(slid)
                    break
        return found

    def ways_of(
        self, part: Part, entry: Entry | None, spot: _Spot
    ) -> tuple[tuple[_Way, ...], str | None]:
        """Every way the part may lie by what the run records, and any other size it gives."""
        middle, size, solid = spot.middle, spot.size, spot.solid
        if part.drawn is None:
            msg = "no record gives its size"
            raise PlaceError(msg)
        drawing = part.drawn.name
        own, sides = body_of(entry, part.shape)
        if spot.mass:
            own = _weighed(part.shape)
        mounts = () if entry is None else entry.mounts
        sized: str | None = None
        if size is not None:
            off = {
                m: max(abs(a - b) for a, b in zip(_box_sides(m, sides), size, strict=True))
                for m in SQUARE_TURNS
            }
            least = min(off.values())
            if least > OTHER_SIZE_MM:
                msg = f"its recorded size, {_mm(size)}, is not this part's, {_mm(sides)}"
                raise PlaceError(msg)
            most = SAME_SIZE_MM if least <= SAME_SIZE_MM else least + 0.01
            ways = tuple(_about(m, middle, own) for m, d in off.items() if d <= most)
            if least > SAME_SIZE_MM:
                sized = f"The design gives its size as {_mm(size)}; this part is {_mm(sides)}."
        elif mounts:
            ways = tuple(
                way
                for way in (_about(m, middle, own) for m in SQUARE_TURNS)
                if self.mounted(mounts, way) == len(mounts)
            )
            if not ways:
                msg = "no size is recorded, and its screw holes meet none of the pieces' holes"
                raise PlaceError(msg)
        elif drawing in ROUND:
            ways = self.by_hole(drawing, middle, own)
        else:
            ways = tuple(_about(m, middle, own) for m in SQUARE_TURNS)
        if solid is not None and len(solid) > 12:
            ways = _like(part.shape, ways, Mesh(solid))
        if mounts and size is not None:
            met = {way: self.mounted(mounts, way) for way in ways}
            most_met = max(met.values())
            onto = [] if most_met == len(mounts) else self.onto(mounts, ways)
            ways = tuple(onto) or tuple(way for way in ways if met[way] == most_met)
        return _same_look(drawing, sides, ways), sized

    def bought(self) -> None:
        things: list[_Thing] = []
        fits: list[tuple[Bought, Part, Mates | None]] = []
        # A nut says on which side of its hole the screw's head is, so nuts are read first.
        ordered = sorted(
            enumerate(self.given.bought),
            key=lambda one: 0 if _drawing_of(one[1], self.collected) in NUTS else 1,
        )
        for order, one in ordered:
            against, count = self.against.get(one.id), self.counted[one.id]
            if against is not None:
                self.say(one.id, against, "conflict")
                if count == 0:
                    continue
            try:
                if one.id in self.made:
                    msg = f"{one.id} is the name of a piece the run made"
                    raise PlaceError(msg)  # noqa: TRY301
                with held():
                    part, entry = self.known(one)
            except (PlaceError, WorkError) as exc:
                self.say(one.id, str(exc), "conflict")
                self.lost(one.id, count, "refused", str(exc))
                continue
            if against is None:
                against = _other_size(one, part)
                if against is not None:
                    self.say(one.id, against, "conflict")
            self.out.parts.append(part)
            if isinstance(one.part, str):
                self.out.numbers[one.id] = one.part
            if isinstance(one.at, InRows) and one.at.of in self.given.centres:
                self.out.rows[one.id] = self.given.centres[one.at.of].file, one.at.named
            if count is None:
                self.say(one.id, NO_COUNT, "not_recorded")
            if against is not None:
                self.lost(one.id, count, "refused", against)
                continue
            if one.at is None:
                fits.append((one, part, None if entry is None else entry.mates))
                continue
            try:
                with held():
                    spots = self.spots(one)
            except (PlaceError, WorkError, MeshError) as exc:
                self.say(one.id, str(exc), "conflict")
                # What the run itself lumps together is its own gap; a row or a solid that is
                # not there is a reference that does not hold.
                kind: Kind = "not_recorded" if str(exc) == SEVERAL else "refused"
                self.lost(one.id, count, kind, str(exc))
                continue
            tyre = part.drawn is not None and part.drawn.name == "o_ring"
            for spot in spots:
                try:
                    with held():
                        if tyre:
                            (part, ways), sized = self.stretched(part, spot), None
                            self.out.parts[-1] = part
                        else:
                            ways, sized = self.ways_of(part, entry, spot)
                except (PlaceError, WorkError) as exc:
                    self.lost(one.id, 1, "not_recorded", str(exc))
                    continue
                if part.drawn is None:
                    continue
                if part.drawn.name in NUTS:
                    self.nuts.append(spot.middle)
                things.append(
                    _Thing(one.id, part.drawn.name, part.shape, ways, spot.source, sized, order)
                )
            missing = (count or 0) - len(spots)
            if missing > 0:
                self.lost(one.id, missing, "not_recorded", "no record gives these a position")
        self.stand(things)
        # A place that is found gives way to one that is recorded, so these come last.
        for one, part, mates in fits:
            why, count = "no record gives it a position", self.counted[one.id]
            if mates is not None and count == 1:
                try:
                    with held():
                        self.fit(one, part, mates)
                    continue
                except (PlaceError, WorkError, MeshError) as exc:
                    why = f"{why}, and {exc}"
            self.lost(one.id, count, "not_recorded", why)

    def fit(self, one: Bought, part: Part, mates: Mates) -> None:
        """Place a part the run placed only the neighbours of, where they all meet it.

        Raises:
            PlaceError: they meet it nowhere, in more than one way, or only inside another part.
        """
        if part.drawn is None:
            msg = "no record gives its size"
            raise PlaceError(msg)
        drawing, shape = part.drawn.name, Shapes(part.shape)
        ways = stands(mates, self.holes_of, SQUARE_TURNS)
        if not ways:
            msg = "the pieces made for it do not meet its holes, shaft and faces in any one place"
            raise PlaceError(msg)
        clear = [
            (way, solid)
            for way in ways
            for solid in [Placed.put(shape, way.turn, way.at)]
            if not self.shares(solid, drawing)
        ]
        if not clear:
            msg = "where the pieces made for it meet it, it would stand inside another part"
            raise PlaceError(msg)
        open_ = None
        if len(clear) > 1:
            names = (part.name, str(one.part) if isinstance(one.part, str) else "")
            if one.either is None or not either_way(self.work, one.either, names):
                msg = (
                    f"the pieces made for it meet it in {len(clear)} ways, and no record says "
                    "which: find out which way round it goes before you put the parts round it "
                    "together"
                )
                self.say(one.id, msg, "not_recorded")
                raise PlaceError(msg)
            open_ = EITHER_WAY
        way, solid = clear[0]
        name = self.put(one.id, solid, drawing, self.source[way.to[0]])
        self.fitted[name] = way, way.to
        self.unsure[name] = open_

    def unnamed(self) -> None:
        """List what the run buys, and the solids it has, that no reference names."""
        ids = {one.id for one in self.out.parts}
        # A reference that was refused lists nothing, and its part is listed here.
        named = {
            one.part
            for one in self.given.bought
            if isinstance(one.part, str) and one.id in ids - set(self.made)
        }
        used = {
            offer.place.file: fact.part_number
            for fact in self.collected.shopping
            if fact.part_number in named
            for offer in fact.offers
        }
        for fact in self.collected.shopping:
            if fact.part_number in named or fact.material_of:
                continue
            seen = shown(fact, self.work)
            if seen.supply is not None:
                continue
            beside = [used[one.place.file] for one in fact.offers if one.place.file in used]
            if beside and fact.standing != "wired":
                self.say(
                    fact.part_number,
                    f"its record also offers {beside[0]}, which is used, and does not say whether "
                    "this one takes its place or goes with it",
                    "not_recorded",
                )
                continue
            if fact.count is None and fact.standing == "other":
                # One of several offers: a guide that listed it would say that it is needed.
                self.say(fact.part_number, ONE_OF_SEVERAL, "not_recorded")
                continue
            if fact.count is None:
                self.say(fact.part_number, NO_COUNT, "not_recorded")
            name = "part_" + re.sub(r"[^a-z0-9]+", "_", fact.part_number.lower()).strip("_")[:50]
            while name in ids:
                name += "_x"
            ids.add(name)
            self.out.numbers[name] = fact.part_number
            count = None if fact.count is None else fact.count.value
            self.out.parts.append(
                Part(
                    source=seen.source, id=name, name=seen.name, role=seen.role,
                    count=_count(count), drawn=seen.drawn, shape=seen.shape,
                    safety=safety_of(seen.safety),
                )
            )  # fmt: skip
            self.lost(name, count, "not_recorded", "no reference says where the run has it")
        for number, solid in enumerate(self.solids):
            if number not in self.taken:
                box = bounds_of(p for t in solid for p in t)
                x, y, z = middle_of(box)
                self.say(
                    str(self.given.assembly),
                    f"nothing says what the solid {number} is: {_mm(sides_of(box))}, "
                    f"its middle at {x:.1f}, {y:.1f}, {z:.1f} mm",
                    "not_recorded",
                )

    def named(self, at: InRows) -> list[Row]:
        """The rows a reference names; at least one."""
        listed = self.given.centres.get(at.of)
        if listed is None:
            msg = f"there is no list {at.of}"
            raise PlaceError(msg)
        rows = [r for r in rows_of(self.work, listed) if r.cells.get(listed.label) == at.named]
        if not rows:
            msg = f"{listed.file} has no row named {at.named}"
            raise PlaceError(msg)
        return rows

    def there(self, one: Bought) -> int | None:
        """How many parts the run's own list or file has where ``one`` says; none where nowhere."""
        if one.at is None:
            return None
        if isinstance(one.at, InAssembly):
            return len({n for n in one.at.numbers if 0 <= n < len(self.solids)}) or None
        try:
            with held():
                each = several_in(one.at.named, self.called(one))
                return None if each is None else len(self.named(one.at)) * each
        except (PlaceError, WorkError):
            return None

    def called(self, one: Bought) -> str:
        """The words that say which kind of thing a reference is, for a row that names two."""
        if isinstance(one.part, Described):
            return f"{one.part.name or ''} {one.part.drawing.replace('_', ' ')}"
        fact = next((f for f in self.collected.shopping if f.part_number == one.part), None)
        return "" if fact is None else head_of(fact.offers[0].part)

    def closer(self, one: Bought) -> str | None:
        """Why ``one`` is not the part its row names: the shopping list has one that is closer.

        Two screws of one make differ by a digit, and a reader mixes their numbers up. The figures
        in the row's own name say which it is, up to its first comma: what follows says where.
        """
        if not isinstance(one.part, str) or not isinstance(one.at, InRows):
            return None
        said = _figures(one.at.named.partition(",")[0])
        facts = {f.part_number: f for f in self.collected.shopping if not f.material_of}
        mine = facts.get(one.part)
        if mine is None:
            return None
        beside = {offer.place.file for offer in mine.offers}

        have = said & _figures(" ".join((one.part, *(o.part for o in mine.offers))))
        for number, fact in facts.items():
            if beside & {offer.place.file for offer in fact.offers}:
                # An alternative of the same record is as close as the part itself.
                continue
            # Its own name only: what follows it tells which other parts it goes with.
            shares = said & _figures(" ".join((number, *(head_of(o.part) for o in fact.offers))))
            if shares > have:
                more = ", ".join(sorted(shares - have))
                return (
                    f"the row {one.at.named} is not {one.part}: {number} on the shopping list has "
                    f"more of its name ({more})"
                )
        return None

    def by_model(self, number: str) -> int | None:
        """How many rows of the run's tables name the maker's model of a part, by its digest."""
        entry = next((e for (_, known), e in CATALOGUE.items() if known == number), None)
        if entry is None or entry.mates is None:
            return None
        digest = entry.mates.model
        rows = 0
        for name in self.work.names:
            if name.startswith("modules/") and name.endswith((".tsv", ".csv")):
                try:
                    text = self.work.read(name).decode("utf-8")
                except (WorkError, UnicodeDecodeError):
                    continue
                here = sum(digest in line for line in text.splitlines())
                # The same model may be named by more than one table.
                rows = max(rows, here)
        return rows or None

    def count(self) -> None:
        """Count every bought part from the run's records, and refuse what goes against them.

        A part number may stand in several references, a kind of screw in each place it holds.
        Together they are held to the number the run says it needs.
        """
        of_it: dict[str, list[Bought]] = defaultdict(list)
        for one in self.given.bought:
            self.counted[one.id] = self.there(one)
            if one.at is None and isinstance(one.part, str):
                self.counted[one.id] = self.by_model(one.part)
            if isinstance(one.part, str):
                of_it[one.part].append(one)
            closer = self.closer(one)
            if closer is not None:
                self.against[one.id] = closer
        for number, those in of_it.items():
            fact = next((f for f in self.collected.shopping if f.part_number == number), None)
            if fact is None or fact.count is None:
                continue
            want = fact.count.value
            blank = [one for one in those if self.counted[one.id] is None]
            has = sum(self.counted[one.id] or 0 for one in those)
            if len(blank) == 1 and has < want:
                self.counted[blank[0].id] = want - has
            elif blank or has > want:
                # Taking either number would be a guess: nothing of it is placed, and all listed.
                for one in those:
                    self.against[one.id] = (
                        f"the run records {want} of {number}, and its references name {has}"
                        + (f" and {len(blank)} of them no place" if blank else "")
                    )
                    self.counted[one.id] = 0
                self.counted[those[0].id] = want
            elif has < want:
                self.say(
                    those[0].id,
                    f"the run records {want} of {number}, and its references name {has}",
                    "conflict",
                )
                self.counted[those[0].id] = want - has + (self.counted[those[0].id] or 0)

    def spots(self, one: Bought) -> list[_Spot]:
        """Each recorded middle of a part, with its size and its solid where there is one."""
        if isinstance(one.at, InAssembly):
            if self.given.assembly is None or not self.solids:
                msg = "there is no file of the assembly to find it in"
                raise PlaceError(msg)
            found: list[_Spot] = []
            if len(set(one.at.numbers)) != len(one.at.numbers):
                msg = "a solid is named twice for it"
                raise PlaceError(msg)
            for number in one.at.numbers:
                if not 0 <= number < len(self.solids) or number in self.taken:
                    msg = f"the solid {number} is not there, or is another part's"
                    raise PlaceError(msg)
            for number in one.at.numbers:
                self.taken.add(number)
                solid = self.solids[number]
                box = bounds_of(p for t in solid for p in t)
                found.append(_Spot(middle_of(box), sides_of(box), solid, self.given.assembly))
            return found
        if one.at is None:
            return []
        listed = self.given.centres.get(one.at.of)
        if listed is None:
            msg = f"there is no list {one.at.of}"
            raise PlaceError(msg)
        rows = self.named(one.at)
        each = several_in(one.at.named, self.called(one))
        if each is None:
            msg = (
                f"the row {one.at.named} names two things, and nothing says which of them this is: "
                "name it in the row's own words"
            )
            raise PlaceError(msg)
        if each > 1 or names_two(one.at.named) or len(in_one(one.at.named)) > 1:
            raise PlaceError(SEVERAL)
        spots: list[_Spot] = []
        for row in rows:
            size: Vec | None = None
            if listed.size is not None and isinstance(row.cells.get(listed.size), tuple):
                size = three(row, (listed.size,), "size")
            middle = three(row, listed.centre, "centre")
            spots.append(_Spot(middle, size, None, row.file, listed.mass))
        return spots

    def groove(self, middle: Vec, way: Matrix, most: float) -> float | None:
        """How far from ``middle`` the pieces reach all the way round, square to ``way``."""
        reach: list[float] = []
        for i in range(12):
            angle = math.radians(30 * i + 7)
            out = turned(way, (math.cos(angle), math.sin(angle), 0.0))
            ends = [
                span[1]
                for one in self.out.solids.values()
                for span in one.spans(middle, out)
                if 0 < span[1] < most
            ]
            reach.append(max(ends, default=0.0))
        return min(reach) if min(reach) > 0 and max(reach) - min(reach) < 0.1 else None

    def stretched(self, part: Part, spot: _Spot) -> tuple[Part, tuple[_Way, ...]]:
        """A rubber ring in the groove round its middle: wider and thinner, with as much rubber."""
        if part.drawn is None:
            msg = "no record gives its size"
            raise PlaceError(msg)
        ring = part.drawn.sizes["ring_radius"].value
        section = part.drawn.sizes["section_radius"].value
        found: dict[float, _Way] = {}
        for hole in self.lines("o_ring", spot.middle):
            way = standing(hole.way)
            deep = self.groove(spot.middle, way, ring + 3 * section)
            if deep is not None and deep > ring - section:
                found.setdefault(round(deep, 3), _Way(way, spot.middle))
        if len(found) != 1:
            msg = "the pieces have no one groove round its recorded middle"
            raise PlaceError(msg)
        ((groove, there),) = found.items()
        wide, thin = groove + section, section
        for _ in range(40):
            thin = section * math.sqrt(ring / wide)
            wide = groove + thin
        sizes = {"ring_radius": length(wide), "section_radius": length(thin)}
        shape = space_of("o_ring", {name: one.value for name, one in sizes.items()})
        drawn = part.drawn.model_copy(update={"sizes": sizes})
        return part.model_copy(update={"drawn": drawn, "shape": shape}), (there,)

    # -- putting them there

    def shares(self, solid: Placed, drawing: Drawing | None, but: str = "") -> dict[str, float]:
        """The placed parts this one runs into, and how much of each it takes past its fit."""
        found: dict[str, float] = {}
        for name, other in self.out.solids.items():
            if name == but:
                continue
            shared = overlap(solid, other)
            fit = fit_of(drawing, self.drawing[name])
            if shared > (OVERLAP_MM3 if fit is None else fit[0]):
                found[name] = shared
        return found

    def clear(self, solid: Placed, drawing: Drawing | None, but: str) -> bool:
        """Whether it runs into nothing, but for its fits."""
        for name, other in self.out.solids.items():
            fit = fit_of(drawing, self.drawing[name])
            most = OVERLAP_MM3 if fit is None else fit[0]
            if name != but and overlap(solid, other, most) > most:
                return False
        return True

    def near(self, name: str, solid: Placed) -> bool:
        return any(
            touches(solid, other, TOUCH_MM) for its, other in self.out.solids.items() if its != name
        )

    def stand(self, things: list[_Thing]) -> None:
        # What can lie in one way only goes first: it helps to tell the rest.
        for one in sorted(things, key=lambda t: (len(t.ways), t.order)):
            shape = Shapes(one.shape)
            solids = [Placed.put(shape, way.turn, way.at) for way in one.ways]
            way, open_ = 0, None
            if len(solids) > 1:
                left = self.fitting(one, solids)
                if len(left) > 1:
                    open_ = WHICH_WAY
                    ends = [_end(one.ways[i].turn) for i in left]
                    if one.drawing in ROUND and any(
                        abs(dot(end, ends[0])) < PARALLEL for end in ends
                    ):
                        self.lost(one.part, 1, "not_recorded", TWO_WAYS)
                        continue
                way = left[0]
            try:
                name = self.put(one.part, solids[way], one.drawing, one.source)
            except PlaceError as exc:
                self.lost(one.part, 1, "refused", str(exc))
                continue
            self.unsure[name], self.sized[name] = open_, one.sized
            moved = one.ways[way].moved
            if moved is not None:
                self.moved[name] = moved
        self.settle([name for name in self.out.solids if self.drawing[name] is not None])

    def fitting(self, one: _Thing, solids: Sequence[Placed]) -> list[int]:
        """Which of a part's ways the room round it allows, the likeliest first."""
        into = [sum(self.shares(solid, one.drawing).values()) for solid in solids]
        # How far each must slide to stand clear: not at all, some way, or it cannot.
        far: list[float] = []
        for solid, shared in zip(solids, into, strict=True):
            freed = self.freed(solid, one.drawing) if shared else None
            far.append(0.0 if not shared else math.inf if freed is None else abs(freed[2]))
        left = [i for i, by in enumerate(far) if by < math.inf]
        if not left:
            return [min(range(len(solids)), key=into.__getitem__)]
        left = [i for i in left if self.near("", solids[i])] or left
        # A picture's own top is up where nothing says otherwise.
        return sorted(left, key=lambda i: (_end(one.ways[i].turn)[2] < PARALLEL, far[i]))

    def freed(
        self, solid: Placed, drawing: Drawing | None, name: str = ""
    ) -> tuple[Placed, int, float] | None:
        """``solid`` moved along one axis as little as helps, that axis, and how far.

        None where 3 mm do not help. What sits on a shaft or in a hole slides along it only.
        """
        axes = [0, 1, 2]
        if drawing in ROUND or drawing == "shaft_with_flat":
            end = _end(solid.turn)
            axes = [i for i in axes if abs(end[i]) > PARALLEL]
        found: tuple[float, int, float, Placed] | None = None
        for axis, way in product(axes, (1.0, -1.0)):
            step = 1
            while (far := step * SLIDE_STEP_MM) <= MOST_ADJUSTED_MM:
                if found is not None and far >= found[0]:
                    break
                there = solid.moved(_scaled(AXES[axis], way * far))
                if self.clear(there, drawing, name) and self.near(name, there):
                    found = (far, axis, way, there)
                step += 1
        if found is None:
            return None
        far, axis, way, there = found
        # Then as far as it stood clear before, or on until it lies against its neighbour.
        came = bool(self.shares(solid, drawing, name))
        best = far
        for i in range(1, round((SLIDE_STEP_MM if came else TOUCH_MM) / SLIDE_FINE_MM) + 1):
            tried = round(far + (-i if came else i) * SLIDE_FINE_MM, 4)
            if not 0 < tried <= MOST_ADJUSTED_MM:
                break
            other = solid.moved(_scaled(AXES[axis], way * tried))
            if not self.clear(other, drawing, name) or (came and not self.near(name, other)):
                break
            best, there = tried, other
        return there, axis, round(way * best, 4)

    def settle(self, names: list[str]) -> None:
        """Slide what floats or runs into something, and take out what still does.

        A small part that its wires hold is asked first: where a list has it in the air or in
        another part, it has no place of its own, and that is no fault of the reader's. The part
        it was drawn into then keeps its place.
        """
        hung = {name for name in names if self.drawing[name] in ON_WIRES}
        names = sorted(names, key=lambda name: name not in hung)
        for name in names:
            solid = self.out.solids[name]
            into = self.shares(solid, self.drawing[name], name)
            if not into and self.near(name, solid):
                continue
            if self.holder(self.part_of[name]) is not None and not into:
                continue
            freed = None if name in self.moved else self.freed(solid, self.drawing[name], name)
            if freed is not None:
                self.out.solids[name] = freed[0]
                self.moved[name] = freed[1:]
        for again in (True, False):
            for name in names:
                if name not in self.out.solids:
                    continue
                solid = self.out.solids[name]
                into = self.shares(solid, self.drawing[name], name)
                if into:
                    worst = max(into, key=lambda one: into[one])
                    why = (
                        f"the recorded place puts it {into[worst]:.0f} mm³ into {worst}, and no "
                        f"slide of {MOST_ADJUSTED_MM:g} mm frees it"
                    )
                elif not self.near(name, solid) and self.holder(self.part_of[name]) is None:
                    why = (
                        "nothing that has a place touches it there, and no slide of "
                        f"{MOST_ADJUSTED_MM:g} mm brings it to something"
                    )
                else:
                    continue
                if again and name in self.moved:
                    continue
                del self.out.solids[name]
                self.moved.pop(name, None)
                self.lost(self.part_of[name], 1, "not_recorded" if name in hung else "refused", why)

    def holder(self, part: str) -> str | None:
        """The part without a position that holds ``part``, by a reader's word."""
        by = self.given.held_by.get(part)
        if by is None:
            return None
        there = {self.part_of[name] for name in self.out.solids}
        lost = {one.part for one in self.out.outcomes if one.instance is None}
        return by if by in lost and by not in there else None

    # -- the end

    def bodies(self) -> list[list[str]]:
        """The placed parts in groups that touch, the largest first."""
        group = {name: name for name in self.out.solids}

        def root(name: str) -> str:
            while group[name] != name:
                name = group[name]
            return name

        for a, b in combinations(self.out.solids, 2):
            if root(a) != root(b) and touches(self.out.solids[a], self.out.solids[b], TOUCH_MM):
                group[root(a)] = root(b)
        held: dict[str, list[str]] = defaultdict(list)
        for name in group:
            held[root(name)].append(name)
        return sorted(held.values(), key=len, reverse=True)

    def hanging(self) -> dict[str, str]:
        """What stands apart from the rest, and why: a part without a position holds it."""
        named = {one.id: one.name for one in self.out.parts}
        found: dict[str, str] = {}
        for body in self.bodies()[1:]:
            holders = {by for name in body if (by := self.holder(self.part_of[name])) is not None}
            if not holders:
                why = "it and what it touches stand apart from the rest of the build"
                for name in body:
                    del self.out.solids[name]
                    self.moved.pop(name, None)
                    self.lost(self.part_of[name], 1, "refused", why)
                continue
            holder = named.get(min(holders), min(holders)).partition(" (")[0]
            for name in body:
                self.out.held_by[self.part_of[name]] = min(holders)
                found[name] = f"{holder} holds it, and has no recorded position."
        # A gear on a motor's shaft may touch the rest too, through the gear it turns: what holds
        # it is still the motor. Where one of its kind stands apart, the word is about that one.
        apart = set(self.out.held_by)
        for body in self.bodies()[:1]:
            for name in body:
                by = self.holder(self.part_of[name])
                if by is not None and self.part_of[name] not in apart:
                    holder = named.get(by, by).partition(" (")[0]
                    self.out.held_by[self.part_of[name]] = by
                    found[name] = f"{holder} holds it, and has no recorded position."
        return found

    def finish(self) -> Resolved:
        out = self.out
        hanging = self.hanging()
        for name, solid in out.solids.items():
            part = self.part_of[name]
            if self.unsure.get(name) == WHICH_WAY:
                self.unsettled[part] = None
            source: InstanceSource = FromRun(kind="run", file=self.source[name])
            if name in self.moved:
                axis, by = self.moved[name]
                along: Literal["x", "y", "z"] = "x" if axis == 0 else "y" if axis == 1 else "z"
                source = AdjustedAfter(
                    kind="adjusted_after_the_run", file=self.source[name], axis=along,
                    by=Moved(value=by, unit="mm"),
                )  # fmt: skip
            if name in self.fitted:
                stand, to = self.fitted[name]
                source = FittedAfter(
                    kind="fitted_after_the_run", file=self.source[name], to=to,
                    residual=Residual(value=round(stand.residual, 2), unit="mm"),
                )  # fmt: skip
            out.instances.append(
                Instance(
                    source=source, id=name, part=part, position=position(solid.at),
                    rotation=turn(angles_of(solid.turn)), hangs=hanging.get(name),
                    unsure=self.unsure.get(name), sized=self.sized.get(name),
                )
            )  # fmt: skip
            if self.drawing[name] is not None:
                moved = self.moved.get(name)
                if name in self.fitted:
                    stand, to = self.fitted[name]
                    why = f"its fit to {', '.join(to)}, {stand.residual:.2f} mm off at most"
                    out.outcomes.append(
                        Outcome(part=part, instance=name, count=1, kind="fitted", why=why)
                    )
                    continue
                out.outcomes.append(
                    Outcome(
                        part=part, instance=name, count=1,
                        kind="recorded" if moved is None else "adjusted",
                        why=f"its middle in {self.source[name]}"
                        + ("" if moved is None else f", then {moved[1]:g} mm along {along}"),
                    )
                )  # fmt: skip
        for part in self.unsettled:
            self.say(part, WHICH_WAY, "conflict")
        self.shared()
        without: dict[tuple[str, str], int] = Counter()
        uncounted: set[str] = set()
        for one in out.outcomes:
            if one.instance is None:
                without[one.part, one.why] += one.count or 0
                if one.count is None:
                    uncounted.add(one.part)
        listed = {one.id for one in out.parts}
        whys: dict[str, list[str]] = defaultdict(list)
        lost: Counter[str] = Counter()
        for (part, why), count in without.items():
            if part in listed:
                lost[part] += count
                whys[part].append(why)
        for part, count in lost.items():
            text = "; ".join(dict.fromkeys(whys[part]))
            out.unplaced.append(
                Unplaced(
                    source=next(one.source for one in out.parts if one.id == part),
                    part=part, count=None if part in uncounted else _count(count),
                    why=(text[0].upper() + text[1:])[:190].rstrip(".") + ".",
                )
            )  # fmt: skip
        return out

    def shared(self) -> None:
        """Declare the fits that are needed."""
        most: dict[frozenset[str], float] = {}
        why: dict[frozenset[str], str] = {}
        for a, b in combinations(self.out.solids, 2):
            one, other = self.drawing[a], self.drawing[b]
            fit = fit_of(one, other)
            if fit is None:
                continue
            shared = overlap(self.out.solids[a], self.out.solids[b])
            if shared > OVERLAP_MM3:
                pair = frozenset({self.part_of[a], self.part_of[b]})
                most[pair] = max(most.get(pair, 0.0), shared)
                why[pair] = fit[1]
        for pair, value in most.items():
            names = sorted(pair)
            self.out.fits.append(
                Fit(
                    source=WrittenAfter(kind="written_after_the_run_by_an_ai"),
                    parts=(names[0], names[-1]),
                    most=Volume(value=float(math.ceil(value + 0.5)), unit="mm**3"),
                    reason=why[pair],
                )
            )


def _figures(text: str) -> set[str]:
    """The numbers in a part's name with the letters before them, M3x16 being M3 and 16."""
    split = re.sub(r"(?<=\d)\s*[x×]\s*(?=\d)", " ", text.lower())
    return set(re.findall(r"[a-z]*\d+(?:\.\d+)?", split))


def _name_of(given: Described, drawn: Drawn | None) -> str:
    """A part without a number in words: the reader's own where they are allowed, and its sizes."""
    own = given.name or ""
    name = own if is_name(own) else ""
    if not name:
        name = given.drawing.removeprefix("plain_").replace("_", " ")
        name = name[0].upper() + name[1:]
    sizes = {} if drawn is None else drawn.sizes
    said = [f"{one.replace('_', ' ')} {size.value:g} mm" for one, size in sorted(sizes.items())]
    return ", ".join((name[:80], *said))[:200]


def _strings(held: object) -> Iterable[str]:
    """Every string an answer holds: not the names of its form's own fields."""
    if isinstance(held, str):
        yield held
    elif isinstance(held, BaseModel):
        for name in type(held).model_fields:
            yield from _strings(getattr(held, name))
    elif isinstance(held, Mapping):
        for key, one in held.items():
            yield str(key)
            yield from _strings(one)
    elif isinstance(held, list | tuple):
        for one in held:
            yield from _strings(one)


def _for_the_page(out: Resolved, work: Work, collected: Collected, given: References) -> None:
    """Take the reader's own words out of what the page will show of the places.

    A single name that stands in the run's files stays: a file, a list, a part number. Everything
    else that a reason quotes of the answer is for the reader that gave it (``outcomes``).
    """
    known = {*work.names, *(one.part_number for one in collected.shopping)}
    known |= {one.name for one in collected.made}
    strings = {one for one in _strings(given) if one not in known}
    held: dict[str, bool] = {}
    sources = Sources(work)
    texts = [name for name in work.names if name.endswith(_TEXTS)]
    whole: list[str] = []

    def of_the_run(text: str) -> bool:
        if not whole:
            whole.append("\n".join(line for name in texts for line in sources.lines(name)))
        if text not in held:
            held[text] = len(text.split()) == 1 and text in whole[0]
        return held[text]

    def plain(text: str) -> str:
        for one in sorted(strings, key=len, reverse=True):
            # A short plain word of the form itself, such as a kind, is nobody's own text.
            if len(one) > 3 and one in text and one not in _OF_THE_FORM and not of_the_run(one):
                text = text.replace(one, LEFT_OUT)
        return text

    parts = {one.id for one in out.parts}
    out.gaps = [
        gap.model_copy(
            update={
                "about": A_PART if gap.about in strings - parts else gap.about,
                "text": plain(gap.text),
            }
        )
        for gap in out.gaps
    ]
    out.unplaced = [one.model_copy(update={"why": plain(one.why)}) for one in out.unplaced]


def stands_on(one: Placed, other: Placed) -> bool:
    """Whether ``one`` rests on the top of ``other``."""
    (ax, ay, low), (bx, by, _) = one.bounds
    (cx, cy, _), (dx, dy, high) = other.bounds
    over = min(bx, dx) > max(ax, cx) and min(by, dy) > max(ay, cy)
    return over and abs(low - high) <= TOUCH_MM and touches(one, other, TOUCH_MM)


def _count(value: int | None) -> Count | None:
    return None if value is None else Count(value=value, unit="piece")


def fit_of(one: Drawing | None, other: Drawing | None) -> tuple[float, str] | None:
    """What two kinds may share on purpose, and why; a made piece has no drawing."""
    return None if one is None and other is None else FITS.get(frozenset({one, other}))


def _end(m: Matrix) -> Vec:
    """Which way a part's own top points."""
    return m[0][2], m[1][2], m[2][2]


def _along(way: Vec, sign: float) -> Vec:
    return way if sign > 0 else (-way[0], -way[1], -way[2])


def _scaled(way: Vec, by: float) -> Vec:
    return way[0] * by, way[1] * by, way[2] * by


def _about(m: Matrix, middle: Vec, own: Vec) -> _Way:
    """The way that puts the part's own point ``own`` at ``middle``."""
    return _Way(m, minus(middle, turned(m, own)))


def _box_sides(m: Matrix, sides: Vec) -> Vec:
    x, y, z = (sum(abs(row[i]) * sides[i] for i in range(3)) for row in m)
    return x, y, z


def _mm(size: Vec) -> str:
    return " × ".join(f"{round(one, 1):g}" for one in size) + " mm"


def _like(shape: tuple[Space, ...], ways: tuple[_Way, ...], solid: Mesh) -> tuple[_Way, ...]:
    """Those of ``ways`` in which the part's shape fills the run's own solid best."""
    there = Placed.put(solid, IDENTITY, (0.0, 0.0, 0.0))
    fills = [overlap(Placed.put(Shapes(shape), way.turn, way.at), there) for way in ways]
    return tuple(w for w, fill in zip(ways, fills, strict=True) if fill >= 0.97 * max(fills))


def _other_size(one: Bought, part: Part) -> str | None:
    """Why a screw is not the one its row names: the row gives another thread or length."""
    if not isinstance(one.at, InRows) or part.drawn is None or part.drawn.name not in SCREWS:
        return None
    said, own = size_said(one.at.named.partition(",")[0]), size_said(part.name)
    if said is None or own is None or tuple(map(float, said)) == tuple(map(float, own)):
        return None
    return f"its row says M{said[0]} x {said[1]}, and it is M{own[0]} x {own[1]}"


def _drawing_of(one: Bought, collected: Collected) -> Drawing | None:
    if isinstance(one.part, Described):
        return one.part.drawing
    return next((e.drawing for (_, n), e in CATALOGUE.items() if n == one.part), None)


def _figure(said: Stated | None) -> Figure | None:
    return None if said is None else Figure(value=float(said.value), unit=said.unit)


def safety_of(found: Judged) -> Safety | None:
    """What a part was judged to be, as the guide states it."""
    if found.category is None:
        return None
    legs = None
    if found.plus is not None and found.minus is not None:
        legs = Polarity(plus=found.plus, minus=found.minus)
    return Safety(
        category=found.category,
        rating=_figure(found.rating),
        polarity=legs,
        breaks=_figure(found.breaks),
        can_give=_figure(found.can_give),
    )


def with_holders_rated(parts: Sequence[Part], collected: Collected) -> list[Part]:
    """``parts``, a fuse holder rated as the one fuse of the design that goes into it.

    A holder has no fuse of its own, so nothing gives it a rating. Where the design states two
    ratings of fuses, or its records disagree on one, nothing is taken for it.
    """
    judged = [
        *(one.safety for one in collected.components),
        *(one.safety for one in collected.shopping),
    ]
    fuses = [one for one in judged if one.category == "fuse"]
    ratings = {(one.rating.value, one.rating.unit) for one in fuses if one.rating is not None}
    if len(ratings) != 1 or any(one.over for one in fuses):
        return list(parts)
    ((value, unit),) = ratings
    rated = Safety(category="fuse", rating=Figure(value=float(value), unit=unit))
    return [
        one.model_copy(update={"safety": rated})
        if one.drawn is not None
        and one.drawn.name == "fuse_holder"
        and one.safety == Safety(category="fuse")
        else one
        for one in parts
    ]


def resolve(work: Work, collected: Collected, references: References) -> Resolved:
    """Every part of the run at the place its record gives, or on the list of those without."""
    one = _Resolver(work, collected, references)
    one.pieces()
    one.count()
    one.bought()
    one.unnamed()
    out = one.finish()
    _for_the_page(out, work, collected, references)
    out.parts = with_holders_rated(out.parts, collected)
    return out
