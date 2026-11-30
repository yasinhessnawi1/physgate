"""The PMI check: the STEP file beside a drawing says what the drawing's record says, read as text.

The file is ISO 10303-21 text, and it is read here as text: no CAD kernel, no process. The check
answers one line, ``pmi``, and it fails naming every disagreement it found.

**What is compared.** The file's bytes are the ones the record names (size and sha256), and its
header names the record's schema, which is AP242's. Then, for a record that lists PMI entities:

- the list is exactly what the record's own datum and holes ask for (:func:`expected_entities`):
  a hole with a fit and no ``LIMITS_AND_FITS`` listed for it is an omission, and it is named;
- one ``DATUM``, with the record's letter, and one ``DATUM_FEATURE`` related to it;
- for each hole one ``DIMENSIONAL_SIZE`` named ``diameter`` whose nominal value is the hole's
  diameter; where the record gives the hole a fit, one ``LIMITS_AND_FITS`` on that size with the
  fit's letter, ``hole`` and the fit's grade (``IT7`` is written ``7``), and none where it gives
  none; one ``POSITION_TOLERANCE`` whose magnitude is the hole's tolerance, whose datum system
  names exactly the tolerance's datums, and whose tolerance zone is ``cylindrical or circular``;
- every length in those is in a unit that is the millimetre, and every length unit of the file is.

**How far a link is followed.** Each of those entities is about a shape aspect, and the file
ties a shape aspect to geometry by ``GEOMETRIC_ITEM_SPECIFIC_USAGE`` (for a hole made of several
faces, through a ``COMPOSITE_SHAPE_ASPECT`` and its members). The usage is followed to its
``ADVANCED_FACE``, which must be a face of the solid of the representation the usage names, and
from the face to its surface and the surface's placement:

- the datum's face lies on a ``PLANE`` whose outward normal (the placement's axis, turned when
  the face is not of the same sense) is the record's, and which passes through the centre the
  record gives the datum's face;
- a hole's faces lie on a ``CYLINDRICAL_SURFACE`` with the hole's radius, seen from inside (the
  face is not of the surface's sense, so the material is outside), whose axis is along the
  hole's and passes through the hole's position; and the entity is tied to every such face of
  the file, and to no other.

It stops there. A face's edges are not followed, so two faces lying on one plane are not told
apart, and nothing here knows a face's area. So a tolerance on the wrong hole fails, and one on
the wrong one of two coplanar faces would not.

**What is not compared.** The fit's deviations are not in the file (it carries the class, a
table gives the numbers). The file is not validated against AP242's schema: only the entities
above are read, as the kernel writes them. Anything else of the kind is refused: a file holding
an entity of dimensioning, tolerancing, datums or annotation that is not one of
:data:`KNOWN` fails, so the check passes on no file that says more than it read. That includes
any graphical presentation: this version writes none.

**A record that lists no entity** says the file is geometry alone. Then the file must hold no
such entity at all. A record whose ``pmi`` is null names no file, and the line fails.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import TYPE_CHECKING, Final, Literal

from physgate.build.drawings.check import Context, Finding, digest_problem, read_beside

if TYPE_CHECKING:
    from collections.abc import Sequence

    from physgate.build.drawings.record import Datum, Hole, Pmi, PmiEntity

CHECKS: tuple[str, ...] = ("pmi",)

#: The most a STEP file may hold before it is read.
MAX_STEP_BYTES = 64 << 20
#: What an AP242 file's schema starts with, and the schema this version's writer names.
AP242 = "AP242_MANAGED_MODEL_BASED_3D_ENGINEERING"
FILE_SCHEMA = "AP242_MANAGED_MODEL_BASED_3D_ENGINEERING_MIM_LF {1 0 10303 442 1 1 4 }"
#: How near the file's geometry is to a number the record measured, in millimetres.
FACE_AGREEMENT_MM = 1e-3
#: How near a value in the file is to the record's value it was written from, in millimetres.
VALUE_AGREEMENT_MM = 1e-6
#: How near two unit directions are: the length of their difference.
DIRECTION_AGREEMENT = 1e-6
#: The tolerance zone's form in the file for the record's ``cylindrical``.
ZONE_FORM = "cylindrical or circular"
#: The entities of dimensioning and tolerancing this version reads, and so allows in a file.
KNOWN = frozenset(
    {
        "COMPOSITE_SHAPE_ASPECT",
        "DATUM",
        "DATUM_FEATURE",
        "DATUM_REFERENCE_COMPARTMENT",
        "DATUM_SYSTEM",
        "DIMENSIONAL_CHARACTERISTIC_REPRESENTATION",
        "DIMENSIONAL_SIZE",
        "GEOMETRIC_ITEM_SPECIFIC_USAGE",
        "GEOMETRIC_TOLERANCE",
        "GEOMETRIC_TOLERANCE_WITH_DATUM_REFERENCE",
        "LIMITS_AND_FITS",
        "PLUS_MINUS_TOLERANCE",
        "POSITION_TOLERANCE",
        # The kernel writes these two beside every tolerance zone, a zero angle in the second.
        # They say nothing of a position tolerance and nothing here reads them.
        "RUNOUT_ZONE_DEFINITION",
        "RUNOUT_ZONE_ORIENTATION",
        "SHAPE_ASPECT",
        "SHAPE_ASPECT_RELATIONSHIP",
        "SHAPE_DIMENSION_REPRESENTATION",
        "TOLERANCE_ZONE",
        "TOLERANCE_ZONE_FORM",
    }
)
#: The two of those the kernel writes unasked, and what they are worth here.
STRAY = ("RUNOUT_ZONE_DEFINITION", "RUNOUT_ZONE_ORIENTATION")
MEAN = "they mean nothing here and nothing reads them"
#: What the STEP file with manufacturing information holds and what it does not, for the help.
LIMIT = (
    "The STEP AP242 file carries the datum's letter, each hole's diameter, the class of its fit "
    "and its position tolerance where it has one, each tied to its faces; the fit's deviations "
    "and any drawn presentation are not in it. A fit's grade is written as the kernel's own "
    "reader reads it ('7' for IT7). Beside each tolerance zone the kernel writes a "
    f"{STRAY[0]} and a {STRAY[1]}: {MEAN}. The file was read back by the kernel's reader and "
    "by this package's own text scan; no independent reader was tried, and nothing validated "
    "it against the AP242 schema."
)
#: What marks an entity as dimensioning, tolerancing, a datum or annotation, by its keyword.
_PMI_KEYWORD = re.compile(
    r"DATUM|TOLERANCE|DIMENSION|LIMITS_AND_FITS|SHAPE_ASPECT|ITEM_SPECIFIC_USAGE|RUNOUT"
    r"|ANNOTATION|DRAUGHTING|CALLOUT|TESSELLATED|MODIFIER|(?<!RE)PRESENTATION"
)

Vector = tuple[float, float, float]


# --- the text of an ISO 10303-21 file --------------------------------------------------------


class Part21Error(ValueError):
    """The bytes are not read as an ISO 10303-21 file."""


@dataclass(frozen=True)
class Ref:
    """A reference to another instance: ``#12``."""

    id: int


@dataclass(frozen=True)
class Enum:
    """An enumeration value: ``.T.``."""

    name: str


@dataclass(frozen=True)
class Typed:
    """A value written with its type: ``LENGTH_MEASURE(0.2)``."""

    keyword: str
    parameters: tuple[object, ...]


#: ``*``: a parameter a subtype derives.
DERIVED: Final = Enum("*")


@dataclass(frozen=True)
class Instance:
    """One instance of the data section: its number and its records.

    A simple instance has one record. A complex one, ``#5 = ( A(...) B(...) );``, has several,
    and is found under each of its keywords.
    """

    id: int
    parts: tuple[Typed, ...]

    @property
    def keywords(self) -> tuple[str, ...]:
        """The keyword of each of its records, in the order they are written."""
        return tuple(part.keyword for part in self.parts)

    def of(self, keyword: str) -> tuple[object, ...] | None:
        """The parameters of this instance's record ``keyword``, or None when it has none."""
        return next((p.parameters for p in self.parts if p.keyword == keyword), None)


@dataclass(frozen=True)
class StepFile:
    """A STEP file as read: the schemas its header names and its instances."""

    schemas: tuple[str, ...]
    instances: dict[int, Instance]
    by_keyword: dict[str, tuple[Instance, ...]]

    def all(self, keyword: str) -> tuple[Instance, ...]:
        """Every instance that has a record ``keyword``."""
        return self.by_keyword.get(keyword, ())


_TOKEN = re.compile(
    r"""
      (?P<space>\s+)
    | (?P<comment>/\*.*?\*/)
    | (?P<string>'(?:[^']|'')*')
    | (?P<binary>"[0-9A-F]*")
    | (?P<ref>\#[0-9]+)
    | (?P<enum>\.[A-Z0-9_]+\.)
    | (?P<number>[+-]?[0-9]+(?:\.[0-9]*)?(?:E[+-]?[0-9]+)?)
    | (?P<keyword>!?[A-Z_][A-Z0-9_-]*)
    | (?P<mark>[(),;=$*])
    """,
    re.VERBOSE | re.DOTALL,
)
_Token = tuple[str, str]


def _tokens(text: str) -> list[_Token]:
    found: list[_Token] = []
    at = 0
    # Every token in turn, each starting where the one before it ended: a character between
    # two tokens, or after the last, starts nothing the file may hold.
    for match in _TOKEN.finditer(text):
        if match.start() != at:
            break
        kind = match.lastgroup or ""
        if kind not in ("space", "comment"):
            found.append((kind, match.group()))
        at = match.end()
    if at != len(text):
        msg = f"character {at} starts nothing an ISO 10303-21 file holds"
        raise Part21Error(msg)
    return found


def _statements(tokens: list[_Token]) -> list[list[_Token]]:
    """The tokens between one ``;`` and the next."""
    found: list[list[_Token]] = []
    current: list[_Token] = []
    for token in tokens:
        if token == ("mark", ";"):
            found.append(current)
            current = []
        else:
            current.append(token)
    if current:
        msg = "the file does not end at a ';'"
        raise Part21Error(msg)
    return found


class _Reader:
    """One statement's tokens, read from the left."""

    def __init__(self, tokens: list[_Token], what: str) -> None:
        self._tokens = tokens
        self._at = 0
        self._what = what

    def _fail(self, wanted: str) -> Part21Error:
        return Part21Error(f"{self._what} is not written as an instance: {wanted} is missing")

    def peek(self) -> _Token | None:
        return self._tokens[self._at] if self._at < len(self._tokens) else None

    def take(self, kind: str, text: str | None = None) -> str:
        token = self.peek()
        if token is None or token[0] != kind or (text is not None and token[1] != text):
            raise self._fail(text or f"a {kind}")
        self._at += 1
        return token[1]

    def done(self) -> bool:
        return self._at == len(self._tokens)

    def record(self) -> Typed:
        keyword = self.take("keyword")
        return Typed(keyword, self.listed())

    def listed(self) -> tuple[object, ...]:
        self.take("mark", "(")
        values: list[object] = []
        if self.peek() == ("mark", ")"):
            self._at += 1
            return ()
        while True:
            values.append(self.value())
            token = self.peek()
            if token == ("mark", ","):
                self._at += 1
            elif token == ("mark", ")"):
                self._at += 1
                return tuple(values)
            else:
                raise self._fail("a ',' or a ')'")

    def value(self) -> object:  # noqa: PLR0911 - one return for each kind of value
        token = self.peek()
        if token is None:
            raise self._fail("a value")
        kind, text = token
        if kind == "mark" and text == "(":
            return self.listed()
        if kind == "keyword":
            return self.record()
        self._at += 1
        if kind == "string":
            return text[1:-1].replace("''", "'")
        if kind == "binary":
            return text
        if kind == "ref":
            return Ref(int(text[1:]))
        if kind == "enum":
            return Enum(text[1:-1])
        if kind == "number":
            return float(text) if ("." in text or "E" in text) else int(text)
        if kind == "mark" and text == "$":
            return None
        if kind == "mark" and text == "*":
            return DERIVED
        raise self._fail("a value")


def _instance(tokens: list[_Token]) -> Instance:
    first = tokens[0][1] if tokens else "an empty statement"
    reader = _Reader(tokens, f"the statement starting {first}")
    number = int(reader.take("ref")[1:])
    reader.take("mark", "=")
    parts: list[Typed] = []
    if reader.peek() == ("mark", "("):
        reader.take("mark", "(")
        while reader.peek() != ("mark", ")"):
            parts.append(reader.record())
        reader.take("mark", ")")
    else:
        parts.append(reader.record())
    if not reader.done() or not parts:
        msg = f"instance #{number} holds more than its records, or none"
        raise Part21Error(msg)
    return Instance(number, tuple(parts))


def _plain(statement: list[_Token], word: str) -> bool:
    return statement == [("keyword", word)]


def parse(data: bytes) -> StepFile:
    """Read ``data`` as an ISO 10303-21 file with one header and one data section.

    Raises:
        Part21Error: the bytes are not ASCII, or not such a file, in words.
    """
    try:
        text = data.decode("ascii")
    except UnicodeDecodeError as exc:
        msg = "the file is not ASCII text"
        raise Part21Error(msg) from exc
    statements = _statements(_tokens(text))
    marks = [
        i
        for i, statement in enumerate(statements)
        if len(statement) == 1
        and statement[0][1] in ("ISO-10303-21", "HEADER", "ENDSEC", "DATA", "END-ISO-10303-21")
    ]
    wanted = ("ISO-10303-21", "HEADER", "ENDSEC", "DATA", "ENDSEC", "END-ISO-10303-21")
    if tuple(statements[i][0][1] for i in marks) != wanted or marks[:2] != [0, 1]:
        msg = "the file is not one header section and one data section between the file's marks"
        raise Part21Error(msg)
    if marks[3] != marks[2] + 1 or marks[5] != marks[4] + 1 or marks[5] != len(statements) - 1:
        msg = "the file holds something outside its header and its data section"
        raise Part21Error(msg)
    schemas: tuple[str, ...] | None = None
    for statement in statements[2 : marks[2]]:
        reader = _Reader(statement, "a header entry")
        entry = reader.record()
        if not reader.done():
            msg = "a header entry holds more than its record"
            raise Part21Error(msg)
        if entry.keyword == "FILE_SCHEMA":
            named = entry.parameters[0] if len(entry.parameters) == 1 else None
            if not isinstance(named, tuple) or not all(isinstance(n, str) for n in named):
                msg = "the header's FILE_SCHEMA is not a list of names"
                raise Part21Error(msg)
            schemas = tuple(str(name) for name in named)
    if schemas is None:
        msg = "the header names no FILE_SCHEMA"
        raise Part21Error(msg)
    instances: dict[int, Instance] = {}
    for statement in statements[marks[3] + 1 : marks[4]]:
        instance = _instance(statement)
        if instance.id in instances:
            msg = f"instance #{instance.id} is written twice"
            raise Part21Error(msg)
        instances[instance.id] = instance
    by_keyword: dict[str, list[Instance]] = {}
    for instance in instances.values():
        for keyword in instance.keywords:
            by_keyword.setdefault(keyword, []).append(instance)
    return StepFile(schemas, instances, {k: tuple(v) for k, v in by_keyword.items()})


# --- what the record asks the file to hold ---------------------------------------------------


def expected_entities(datum: Datum | None, holes: Sequence[Hole]) -> tuple[tuple[str, str], ...]:
    """The entities, each with what it is about, that a drawing's datum and holes ask of a file.

    With no datum there is nothing a position tolerance could refer to, and nothing is asked.
    """
    if datum is None:
        return ()
    wanted = [("DATUM", "datum"), ("DATUM_FEATURE", "datum")]
    for hole in holes:
        wanted.append(("DIMENSIONAL_SIZE", hole.id))
        if hole.fit is not None:
            wanted.append(("LIMITS_AND_FITS", hole.id))
        if hole.position_tolerance is not None:
            wanted += [
                ("POSITION_TOLERANCE", hole.id),
                ("DATUM_SYSTEM", hole.id),
                ("TOLERANCE_ZONE", hole.id),
            ]
    return tuple(wanted)


def hole_point(datum: Datum, hole: Hole) -> Vector:
    """Where the hole's axis meets the datum's face, in the part's axes, in millimetres."""
    corner, u, v = datum.corner.value, datum.u.value, datum.v.value
    along_u, along_v = hole.position.u.value, hole.position.v.value
    return (
        corner[0] + along_u * u[0] + along_v * v[0],
        corner[1] + along_u * u[1] + along_v * v[1],
        corner[2] + along_u * u[2] + along_v * v[2],
    )


def grade_text(grade: str) -> str:
    """A grade as a STEP file writes it: ``IT7`` is ``7``, ``IT01`` is ``01``."""
    return grade.removeprefix("IT")


# --- reading the entities --------------------------------------------------------------------


class _OddError(Exception):
    """An instance the check must read is not written as this version reads it."""


def _minus(a: Vector, b: Vector) -> Vector:
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _dot(a: Vector, b: Vector) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _cross(a: Vector, b: Vector) -> Vector:
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _length(a: Vector) -> float:
    return math.sqrt(_dot(a, a))


def _unit(a: Vector, what: str) -> Vector:
    length = _length(a)
    if not math.isfinite(length) or length == 0:
        raise _OddError(f"{what} is a direction of no length")
    return (a[0] / length, a[1] / length, a[2] / length)


def _mm(value: float) -> str:
    return f"{value:.6g}"


def _at(point: Vector) -> str:
    return "(" + ", ".join(_mm(0.0 if abs(c) < 5e-7 else c) for c in point) + ")"  # noqa: PLR2004


@dataclass(frozen=True)
class _Surface:
    """An ``ADVANCED_FACE``'s surface as far as it is followed."""

    kind: Literal["plane", "cylinder", "other"]
    keyword: str
    location: Vector
    axis: Vector
    radius: float
    same_sense: bool

    def said(self) -> str:
        if self.kind == "plane":
            return f"a plane through {_at(self.location)}"
        if self.kind == "cylinder":
            side = "outside" if self.same_sense else "inside"
            return (
                f"a cylinder of diameter {_mm(2 * self.radius)} mm about {_at(self.location)}, "
                f"seen from {side}"
            )
        return f"a surface of the kind {self.keyword}"


class _Reading:
    """The file's entities read against one datum and its holes; every disagreement is kept."""

    def __init__(self, file: StepFile, datum: Datum, holes: Sequence[Hole]) -> None:
        self.file = file
        self.datum = datum
        self.holes = tuple(holes)
        self.problems: list[str] = []
        self._solids: dict[int, frozenset[int]] = {}
        self._usage: dict[int, tuple[int, ...]] = {}

    # - values -

    def _get(self, ref: object, what: str) -> Instance:
        if not isinstance(ref, Ref) or ref.id not in self.file.instances:
            raise _OddError(f"{what} names no instance of the file")
        return self.file.instances[ref.id]

    @staticmethod
    def _record(instance: Instance, keyword: str, count: int) -> tuple[object, ...]:
        parameters = instance.of(keyword)
        if parameters is None or len(parameters) != count:
            raise _OddError(
                f"#{instance.id} is not a {keyword} of {count} attributes, as this version "
                "reads one"
            )
        return parameters

    @staticmethod
    def _real(value: object, what: str) -> float:
        if isinstance(value, bool) or not isinstance(value, int | float):
            raise _OddError(f"{what} is not a number")
        return float(value)

    @staticmethod
    def _refs(value: object, what: str) -> tuple[Ref, ...]:
        if isinstance(value, Ref):
            return (value,)
        if isinstance(value, tuple) and all(isinstance(item, Ref) for item in value):
            return tuple(item for item in value if isinstance(item, Ref))
        raise _OddError(f"{what} is not a reference or a list of them")

    def _triple(self, ref: object, keyword: str, what: str) -> Vector:
        instance = self._get(ref, what)
        numbers = self._record(instance, keyword, 2)[1]
        if not isinstance(numbers, tuple) or len(numbers) != 3:  # noqa: PLR2004 - x, y, z
            raise _OddError(f"#{instance.id} is not a {keyword} of three numbers")
        x, y, z = (self._real(n, f"a coordinate of #{instance.id}") for n in numbers)
        return (x, y, z)

    def _millimetres(self, unit: object, what: str) -> None:
        instance = self._get(unit, f"the unit of {what}")
        if instance.of("LENGTH_UNIT") is None or instance.of("SI_UNIT") != (
            Enum("MILLI"),
            Enum("METRE"),
        ):
            self.problems.append(f"the unit of {what} (#{instance.id}) is not the millimetre")

    def _measure(self, ref: object, keyword: str, typed: str, what: str) -> float:
        """The value of the length ``ref`` names, held to be in millimetres."""
        instance = self._get(ref, what)
        parameters = self._record(instance, keyword, 2)
        value = parameters[0]
        if not isinstance(value, Typed) or value.keyword != typed or len(value.parameters) != 1:
            raise _OddError(f"{what} (#{instance.id}) is not written as a {typed}")
        self._millimetres(parameters[1], what)
        return self._real(value.parameters[0], what)

    # - geometry -

    def _solid_faces(self) -> dict[int, frozenset[int]]:
        """Each representation that holds a solid, with the faces of its solids."""
        found: dict[int, frozenset[int]] = {}
        solids = {instance.id: instance for instance in self.file.all("MANIFOLD_SOLID_BREP")}
        for instance in self.file.instances.values():
            for part in instance.parts:
                if not part.keyword.endswith("SHAPE_REPRESENTATION"):
                    continue
                items = part.parameters[1] if len(part.parameters) == 3 else ()  # noqa: PLR2004
                faces: set[int] = set()
                for item in items if isinstance(items, tuple) else ():
                    if isinstance(item, Ref) and item.id in solids:
                        shell = self._get(
                            self._record(solids[item.id], "MANIFOLD_SOLID_BREP", 2)[1],
                            f"the shell of #{item.id}",
                        )
                        listed = self._record(shell, "CLOSED_SHELL", 2)[1]
                        faces |= {ref.id for ref in self._refs(listed, f"#{shell.id}'s faces")}
                if faces:
                    found[instance.id] = frozenset(faces)
        return found

    def _usages(self) -> dict[int, tuple[int, ...]]:
        """Each shape aspect a usage ties to geometry, with the faces it is tied to."""
        found: dict[int, list[int]] = {}
        for usage in self.file.all("GEOMETRIC_ITEM_SPECIFIC_USAGE"):
            _, _, aspect, used, items = self._record(usage, "GEOMETRIC_ITEM_SPECIFIC_USAGE", 5)
            if not isinstance(aspect, Ref) or not isinstance(used, Ref):
                raise _OddError(f"#{usage.id} names no shape aspect or no representation")
            for item in self._refs(items, f"what #{usage.id} identifies"):
                if item.id not in self._solids.get(used.id, frozenset()):
                    self.problems.append(
                        f"#{usage.id} ties a shape aspect to #{item.id}, which is not a face of "
                        f"a solid of the representation it names (#{used.id})"
                    )
                    continue
                found.setdefault(aspect.id, []).append(item.id)
        return {aspect: tuple(faces) for aspect, faces in found.items()}

    def _faces_of(self, aspect: object, what: str) -> tuple[int, ...]:
        """The faces the shape aspect is tied to, through its members when it is a composite."""
        instance = self._get(aspect, what)
        faces = list(self._usage.get(instance.id, ()))
        if instance.of("COMPOSITE_SHAPE_ASPECT") is not None:
            for relation in self.file.all("SHAPE_ASPECT_RELATIONSHIP"):
                _, _, relating, related = self._record(relation, "SHAPE_ASPECT_RELATIONSHIP", 4)
                if relating == Ref(instance.id) and isinstance(related, Ref):
                    faces += self._usage.get(related.id, ())
        return tuple(dict.fromkeys(faces))

    def _surface(self, face_id: int) -> _Surface:
        face = self.file.instances[face_id]
        _, _, geometry, sense = self._record(face, "ADVANCED_FACE", 4)
        if sense not in (Enum("T"), Enum("F")):
            raise _OddError(f"#{face.id} does not say whether it is of its surface's sense")
        surface = self._get(geometry, f"the surface of #{face.id}")
        kind: Literal["plane", "cylinder", "other"] = "other"
        radius = 0.0
        if surface.of("PLANE") is not None:
            kind, placement = "plane", self._record(surface, "PLANE", 2)[1]
        elif surface.of("CYLINDRICAL_SURFACE") is not None:
            _, placement, written = self._record(surface, "CYLINDRICAL_SURFACE", 3)
            kind, radius = "cylinder", self._real(written, f"the radius of #{surface.id}")
        else:
            return _Surface(
                kind, surface.keywords[0], (0, 0, 0), (0, 0, 1), 0.0, sense == Enum("T")
            )
        placed = self._get(placement, f"the placement of #{surface.id}")
        _, location, axis, _ = self._record(placed, "AXIS2_PLACEMENT_3D", 4)
        along: Vector = (0.0, 0.0, 1.0)
        if axis is not None:
            along = _unit(self._triple(axis, "DIRECTION", "an axis"), f"the axis of #{placed.id}")
        return _Surface(
            kind,
            surface.keywords[0],
            self._triple(location, "CARTESIAN_POINT", f"the location of #{placed.id}"),
            along,
            radius,
            sense == Enum("T"),
        )

    def _on_datum_plane(self, surface: _Surface) -> bool:
        face = self.datum.face
        normal = surface.axis if surface.same_sense else _minus((0, 0, 0), surface.axis)
        wanted = _unit(face.normal.value, "the record's datum normal")
        return (
            surface.kind == "plane"
            and _length(_minus(normal, wanted)) <= DIRECTION_AGREEMENT
            and abs(_dot(_minus(face.centre.value, surface.location), wanted)) <= FACE_AGREEMENT_MM
        )

    def _is_hole(self, surface: _Surface, hole: Hole) -> bool:
        axis = _unit(hole.axis.value, f"the axis of {hole.id}")
        offset = _minus(hole_point(self.datum, hole), surface.location)
        return (
            surface.kind == "cylinder"
            and not surface.same_sense
            and abs(2 * surface.radius - hole.diameter.value) <= FACE_AGREEMENT_MM
            and _length(_cross(surface.axis, axis)) <= DIRECTION_AGREEMENT
            and _length(_cross(offset, surface.axis)) <= FACE_AGREEMENT_MM
        )

    def _tied_to(self, faces: tuple[int, ...]) -> str:
        if not faces:
            return "tied to no face"
        return "tied to " + " and ".join(f"#{f}, {self._surface(f).said()}" for f in faces)

    # - the datum -

    def _datum_ids(self) -> dict[int, str]:
        """Each ``DATUM`` of the file by its number, with its letter."""
        found: dict[int, str] = {}
        for datum in self.file.all("DATUM"):
            letter = self._record(datum, "DATUM", 5)[4]
            found[datum.id] = letter if isinstance(letter, str) else ""
        return found

    def read_datum(self) -> dict[int, str]:
        wanted = self.datum.letter
        datums = self._datum_ids()
        letters = sorted(datums.values())
        if not datums:
            self.problems.append(f"the file holds no DATUM; the record's datum is {wanted}")
        elif letters != [wanted]:
            self.problems.append(
                f"the file's DATUM is {', '.join(repr(letter) for letter in letters)}; the "
                f"record's datum is {wanted}"
            )
        features = self.file.all("DATUM_FEATURE")
        if len(features) != 1:
            self.problems.append(
                f"the file holds {len(features)} DATUM_FEATURE entities; the record's datum "
                "is taken from one face"
            )
        for feature in features:
            related = [
                relation.id
                for relation in self.file.all("SHAPE_ASPECT_RELATIONSHIP")
                if self._record(relation, "SHAPE_ASPECT_RELATIONSHIP", 4)[2] == Ref(feature.id)
                and self._record(relation, "SHAPE_ASPECT_RELATIONSHIP", 4)[3]
                in [Ref(number) for number, letter in datums.items() if letter == wanted]
            ]
            if not related:
                self.problems.append(
                    f"DATUM_FEATURE #{feature.id} is related to no DATUM {wanted} of the file"
                )
            faces = self._faces_of(Ref(feature.id), "the datum feature")
            if not faces or not all(self._on_datum_plane(self._surface(f)) for f in faces):
                self.problems.append(
                    f"DATUM_FEATURE #{feature.id} is {self._tied_to(faces)}, not to a face on "
                    f"the plane of the record's datum (normal {_at(self.datum.face.normal.value)}"
                    f" through {_at(self.datum.face.centre.value)})"
                )
        return datums

    # - the holes -

    def _hole_faces(self) -> dict[str, frozenset[int]]:
        """Each hole of the record with every face of the file's solids that is that hole."""
        every = sorted(set().union(*self._solids.values())) if self._solids else []
        surfaces = {face: self._surface(face) for face in every}
        found: dict[str, frozenset[int]] = {}
        for hole in self.holes:
            found[hole.id] = frozenset(f for f, s in surfaces.items() if self._is_hole(s, hole))
            if not found[hole.id]:
                self.problems.append(
                    f"the file's solid has no cylindrical face that is hole {hole.id} "
                    f"(diameter {_mm(hole.diameter.value)} mm, seen from inside, its axis "
                    f"through {_at(hole_point(self.datum, hole))})"
                )
        return found

    def _about(
        self, entity: str, number: int, aspect: object, hole_faces: dict[str, frozenset[int]]
    ) -> str | None:
        """The hole the entity is tied to, by its faces; None, with the problem kept, for none."""
        faces = self._faces_of(aspect, f"what {entity} #{number} is about")
        for hole, wanted in hole_faces.items():
            if wanted and frozenset(faces) == wanted:
                return hole
        partly = [h for h, wanted in hole_faces.items() if wanted and frozenset(faces) < wanted]
        if faces and partly:
            self.problems.append(
                f"{entity} #{number} is tied to only some of the faces of hole {partly[0]}"
            )
        else:
            self.problems.append(
                f"{entity} #{number} is {self._tied_to(faces)}, which is no hole of the record"
            )
        return None

    def _one_each(self, entity: str, found: dict[str, list[int]], wanted: set[str]) -> None:
        for hole in self.holes:
            numbers = found.get(hole.id, [])
            if hole.id in wanted and not numbers:
                self.problems.append(f"the file holds no {entity} tied to hole {hole.id}")
            elif hole.id not in wanted and numbers:
                self.problems.append(
                    f"{entity} #{numbers[0]} is tied to hole {hole.id}, and the record gives "
                    "that hole none"
                )
            elif len(numbers) > 1:
                self.problems.append(
                    f"the file holds {len(numbers)} {entity} entities tied to hole {hole.id} "
                    f"({', '.join(f'#{n}' for n in numbers)})"
                )

    def _nominal(self, size: Instance) -> list[float]:
        """The nominal values the file gives the size, through its dimension representation."""
        values: list[float] = []
        for link in self.file.all("DIMENSIONAL_CHARACTERISTIC_REPRESENTATION"):
            dimension, representation = self._record(
                link, "DIMENSIONAL_CHARACTERISTIC_REPRESENTATION", 2
            )
            if dimension != Ref(size.id):
                continue
            held = self._get(representation, f"the representation of #{size.id}")
            items = self._record(held, "SHAPE_DIMENSION_REPRESENTATION", 3)[1]
            for item in self._refs(items, f"the items of #{held.id}"):
                instance = self._get(item, f"an item of #{held.id}")
                if instance.of("REPRESENTATION_ITEM") == ("nominal value",):
                    values.append(
                        self._measure(
                            item,
                            "MEASURE_WITH_UNIT",
                            "POSITIVE_LENGTH_MEASURE",
                            f"the nominal value of #{size.id}",
                        )
                    )
        return values

    def read_sizes(self, hole_faces: dict[str, frozenset[int]]) -> None:
        sizes: dict[str, list[int]] = {}
        fits: dict[str, list[int]] = {}
        by_size: dict[int, str] = {}
        for size in self.file.all("DIMENSIONAL_SIZE"):
            aspect, name = self._record(size, "DIMENSIONAL_SIZE", 2)
            about = self._about("DIMENSIONAL_SIZE", size.id, aspect, hole_faces)
            if about is None:
                continue
            sizes.setdefault(about, []).append(size.id)
            by_size[size.id] = about
            hole = next(h for h in self.holes if h.id == about)
            if name != "diameter":
                self.problems.append(
                    f"{about}: DIMENSIONAL_SIZE #{size.id} is named {name!r}, not 'diameter'"
                )
            nominal = self._nominal(size)
            if len(nominal) != 1:
                self.problems.append(
                    f"{about}: DIMENSIONAL_SIZE #{size.id} has {len(nominal)} nominal values"
                )
            elif abs(nominal[0] - hole.diameter.value) > VALUE_AGREEMENT_MM:
                self.problems.append(
                    f"{about}: the file's nominal diameter is {_mm(nominal[0])} mm, the "
                    f"record's {_mm(hole.diameter.value)} mm"
                )
        self._one_each("DIMENSIONAL_SIZE", sizes, {hole.id for hole in self.holes})
        used: set[int] = set()
        for tolerance in self.file.all("PLUS_MINUS_TOLERANCE"):
            given, size_ref = self._record(tolerance, "PLUS_MINUS_TOLERANCE", 2)
            fit = self._get(given, f"what #{tolerance.id} gives")
            form, zone, grade, _ = self._record(fit, "LIMITS_AND_FITS", 4)
            used.add(fit.id)
            about = by_size.get(size_ref.id) if isinstance(size_ref, Ref) else None
            if about is None:
                self.problems.append(
                    f"LIMITS_AND_FITS #{fit.id} is on no DIMENSIONAL_SIZE of a hole of the record"
                )
                continue
            fits.setdefault(about, []).append(fit.id)
            wanted = next(h for h in self.holes if h.id == about).fit
            if wanted is None:
                continue
            if form != wanted.letter or zone != "hole":
                self.problems.append(
                    f"{about}: the file's fit is {form!r} of a {zone!r}, the record's "
                    f"{wanted.letter!r} of a hole"
                )
            if grade != grade_text(wanted.grade):
                self.problems.append(
                    f"{about}: the file's grade is {grade!r}, the record's {wanted.grade} is "
                    f"written {grade_text(wanted.grade)!r}"
                )
        self._one_each(
            "LIMITS_AND_FITS", fits, {hole.id for hole in self.holes if hole.fit is not None}
        )
        for fit in self.file.all("LIMITS_AND_FITS"):
            if fit.id not in used:
                self.problems.append(f"LIMITS_AND_FITS #{fit.id} is on no dimension")

    def _system_letters(self, systems: object, datums: dict[int, str], what: str) -> list[str]:
        letters: list[str] = []
        for system in self._refs(systems, f"the datum systems of {what}"):
            held = self._get(system, f"a datum system of {what}")
            parts = self._record(held, "DATUM_SYSTEM", 5)[4]
            for part in self._refs(parts, f"the compartments of #{held.id}"):
                compartment = self._get(part, f"a compartment of #{held.id}")
                base = self._record(compartment, "DATUM_REFERENCE_COMPARTMENT", 6)[4]
                if not isinstance(base, Ref) or base.id not in datums:
                    raise _OddError(f"#{compartment.id} refers to no DATUM of the file")
                letters.append(datums[base.id])
        return letters

    def read_tolerances(
        self, hole_faces: dict[str, frozenset[int]], datums: dict[int, str]
    ) -> None:
        found: dict[str, list[int]] = {}
        known: set[int] = set()
        referred: set[int] = set()
        zones: dict[int, list[Instance]] = {}
        for zone in self.file.all("TOLERANCE_ZONE"):
            defining = self._record(zone, "TOLERANCE_ZONE", 6)[4]
            for ref in self._refs(defining, f"what #{zone.id} is the zone of"):
                zones.setdefault(ref.id, []).append(zone)
        for tolerance in self.file.all("GEOMETRIC_TOLERANCE"):
            _, _, magnitude, aspect = self._record(tolerance, "GEOMETRIC_TOLERANCE", 4)
            if set(tolerance.keywords) != {
                "GEOMETRIC_TOLERANCE",
                "GEOMETRIC_TOLERANCE_WITH_DATUM_REFERENCE",
                "POSITION_TOLERANCE",
            }:
                self.problems.append(
                    f"the tolerance #{tolerance.id} is {' with '.join(tolerance.keywords)}, not "
                    "a position tolerance with a datum reference"
                )
                continue
            known.add(tolerance.id)
            systems = self._record(tolerance, "GEOMETRIC_TOLERANCE_WITH_DATUM_REFERENCE", 1)[0]
            referred |= {ref.id for ref in self._refs(systems, f"#{tolerance.id}'s datum systems")}
            about = self._about("POSITION_TOLERANCE", tolerance.id, aspect, hole_faces)
            if about is None:
                continue
            found.setdefault(about, []).append(tolerance.id)
            wanted = next(h for h in self.holes if h.id == about).position_tolerance
            if wanted is None:
                continue
            what = f"the position tolerance of {about}"
            value = self._measure(magnitude, "LENGTH_MEASURE_WITH_UNIT", "LENGTH_MEASURE", what)
            if abs(value - wanted.tolerance.value) > VALUE_AGREEMENT_MM:
                self.problems.append(
                    f"{about}: the file's position tolerance is {_mm(value)} mm, the record's "
                    f"{_mm(wanted.tolerance.value)} mm"
                )
            letters = self._system_letters(systems, datums, what)
            if letters != list(wanted.datums):
                self.problems.append(
                    f"{about}: the file's position tolerance refers to "
                    f"{', '.join(letters) or 'no datum'}, the record's to "
                    f"{', '.join(wanted.datums)}"
                )
            forms = [
                self._record(
                    self._get(self._record(z, "TOLERANCE_ZONE", 6)[5], f"the form of #{z.id}"),
                    "TOLERANCE_ZONE_FORM",
                    1,
                )[0]
                for z in zones.get(tolerance.id, [])
            ]
            if forms != [ZONE_FORM]:
                self.problems.append(
                    f"{about}: the file's tolerance zone is "
                    f"{', '.join(repr(form) for form in forms) or 'not there'}, the record's "
                    f"{wanted.zone} one is written {ZONE_FORM!r}"
                )
        self._one_each(
            "POSITION_TOLERANCE",
            found,
            {hole.id for hole in self.holes if hole.position_tolerance is not None},
        )
        for system in self.file.all("DATUM_SYSTEM"):
            if system.id not in referred:
                self.problems.append(f"DATUM_SYSTEM #{system.id} is referred to by no tolerance")
        for tolerance_id, held in zones.items():
            if tolerance_id not in known:
                self.problems.append(
                    f"TOLERANCE_ZONE #{held[0].id} is the zone of #{tolerance_id}, which is no "
                    "position tolerance read here"
                )

    def read(self) -> list[str]:
        self._solids = self._solid_faces()
        self._usage = self._usages()
        for unit in self.file.all("LENGTH_UNIT"):
            if unit.of("SI_UNIT") != (Enum("MILLI"), Enum("METRE")):
                self.problems.append(f"the file's length unit #{unit.id} is not the millimetre")
        datums = self.read_datum()
        hole_faces = self._hole_faces()
        self.read_sizes(hole_faces)
        self.read_tolerances(hole_faces, datums)
        return self.problems


def _foreign(file: StepFile, allowed: frozenset[str]) -> list[str]:
    """The entities of dimensioning, tolerancing or annotation the file holds beyond ``allowed``."""
    found: dict[str, int] = {}
    for instance in file.instances.values():
        for keyword in instance.keywords:
            if _PMI_KEYWORD.search(keyword) and keyword not in allowed:
                found.setdefault(keyword, instance.id)
    return [f"{keyword} (#{number})" for keyword, number in sorted(found.items())]


def scan(
    data: bytes,
    *,
    file_schema: str,
    datum: Datum | None,
    holes: Sequence[Hole],
    entities: Sequence[PmiEntity],
) -> tuple[str, ...]:
    """Every way the STEP file ``data`` disagrees with the record's datum, holes and list.

    Empty when the file says what the record says, as far as the module's text says it is read.
    """
    try:
        file = parse(data)
    except Part21Error as exc:
        return (f"the file is not read as a STEP file: {exc}",)
    problems: list[str] = []
    if not file_schema.startswith(AP242):
        problems.append(f"the record's file_schema, {file_schema!r}, is not AP242's ({AP242}...)")
    if file.schemas != (file_schema,):
        problems.append(
            f"the file's header names the schema {', '.join(map(repr, file.schemas)) or 'none'}, "
            f"the record {file_schema!r}"
        )
    listed = tuple((entity.entity, entity.about) for entity in entities)
    if not listed:
        foreign = _foreign(file, frozenset())
        if foreign:
            problems.append(
                "the record lists no PMI entity, so the file is to be geometry alone, and it "
                f"holds {', '.join(foreign)}"
            )
        return tuple(problems)
    wanted = expected_entities(datum, holes)
    if listed != wanted:
        missing = [f"{e} about {a}" for e, a in wanted if (e, a) not in listed]
        extra = [f"{e} about {a}" for e, a in listed if (e, a) not in wanted]
        told = "; ".join(
            part
            for part in (
                f"it leaves out {', '.join(missing)}" if missing else "",
                f"it lists {', '.join(extra)}, which they do not ask for" if extra else "",
            )
            if part
        )
        problems.append(
            "the record's list of PMI entities is not what its datum and holes ask for: "
            + (told or "it is in another order")
        )
    foreign = _foreign(file, KNOWN)
    if foreign:
        problems.append(
            f"the file holds {', '.join(foreign)}, which this version neither writes nor reads"
        )
    if datum is None:
        problems.append("the record lists PMI entities and has no datum for them to refer to")
        return tuple(problems)
    reading = _Reading(file, datum, holes)
    try:
        reading.read()
    except _OddError as exc:
        reading.problems.append(f"{exc}, so the file is read no further")
    return (*problems, *reading.problems)


def _passes(pmi: Pmi, holes: Sequence[Hole]) -> str:
    name = pmi.file.file
    if not pmi.entities:
        return (
            f"the STEP file {name} is the one the record names and is geometry alone: the "
            "record lists no PMI entity and the file holds none, so the tolerances are in the "
            "record and on the sheet only"
        )
    fitted = [hole.id for hole in holes if hole.fit is not None]
    toleranced = [hole.id for hole in holes if hole.position_tolerance is not None]
    return (
        f"the STEP file {name} is the one the record names, of the schema {pmi.file_schema}; it "
        f"holds the datum's letter on a face of the datum's plane, the diameter of "
        f"{len(holes)} holes, the fit of {', '.join(fitted) or 'none'} and the position "
        f"tolerance of {', '.join(toleranced) or 'none'} to the datum with a cylindrical zone, "
        "each tied to a face on that hole's cylinder (a face's edges are not followed; the "
        "fit's deviations and any graphical presentation are not in the file)"
    )


def check(context: Context) -> tuple[Finding, ...]:
    """The ``pmi`` line: the STEP file beside the record says what the record says."""
    record = context.record
    pmi = record.pmi
    if pmi is None:
        return (
            Finding(
                "pmi",
                "fails",
                "the drawing names no STEP file: its record's pmi is null, so there is no "
                "AP242 file to read",
            ),
        )
    read = read_beside(context.drawing, pmi.file.file, MAX_STEP_BYTES)
    if read.data is None:
        return (Finding("pmi", "fails", read.problem or "the STEP file cannot be read"),)
    problems: list[str] = []
    digest = digest_problem(pmi.file, read.data)
    if digest is not None:
        problems.append(digest)
    problems += scan(
        read.data,
        file_schema=pmi.file_schema,
        datum=record.datum,
        holes=record.holes,
        entities=pmi.entities,
    )
    if problems:
        return (Finding("pmi", "fails", "; ".join(problems)),)
    return (Finding("pmi", "passes", _passes(pmi, record.holes) + _strays(read.data)),)


def _strays(data: bytes) -> str:
    """How many of the kernel's own stray entities the file holds, in words; nothing if none."""
    words = [word for held in parse(data).instances.values() for word in held.keywords]
    counts = [(name, words.count(name)) for name in STRAY]
    if not any(count for _name, count in counts):
        return ""
    said = " and ".join(f"{count} {name}" for name, count in counts)
    return f"; it also holds {said}, which the kernel writes beside each tolerance zone: {MEAN}"
