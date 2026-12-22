"""The build guide's layout: closed, versioned, every number with its unit, every entry sourced.

``guide.json`` holds what a person needs to build what a run designed: the parts and where each
one sits, the assembly steps, the wiring, what to buy, what to print, the programs, the tests and
the fixes. A field this version does not name is refused, and so is a bare number: a length is
``{"value": 4.0, "unit": "mm"}``.

**Where an entry comes from is part of it.** ``source`` is one of three: a file of the run, a
maker's page, or written after the run by an AI. Nothing is without one.

**One frame.** Positions are in the run's own assembly frame, in millimetres with z up. A pose is
a rotation and then a position: the rotation is about the part's own x, y and z in that order of
nesting (the matrix is ``Rx @ Ry @ Rz``), in degrees.

**A part is a solid and a picture.** A printed part's solid is the mesh of the run's own file. A
bought part's solid is a few plain shapes (``shape``), the space the part takes, given in the
part's own frame; the checks run on it, so they give the same answer whether or not a maker's
model is there. Its picture is drawn by the app (``drawn``, one of a closed list), or is the
maker's own 3D model where the person has added it (``maker``).

The closed layout is a contract with :file:`ui/src/api/buildGuide.ts`, which reads it.
"""

from __future__ import annotations

from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

KIND = "build_guide"
SCHEMA = 1
#: The most bytes a guide may have.
MAX_GUIDE_BYTES = 4 * 1024 * 1024

Id = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{0,63}$")]
Text = Annotated[str, StringConstraints(min_length=1, max_length=1200, pattern=r"\S")]
Line = Annotated[str, StringConstraints(min_length=1, max_length=200, pattern=r"\S")]
Sha256 = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
#: A file of the guide's folder: a folder in it and a plain name, never a path out of it.
GuideFile = Annotated[
    str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{0,31}/[A-Za-z0-9_][A-Za-z0-9._-]{0,120}$")
]
#: A file of the run, relative to its merged work: plain names, none hidden but ``.physgate``.
RunFile = Annotated[
    str,
    StringConstraints(
        pattern=r"^(?:\.physgate/)?[A-Za-z0-9_][A-Za-z0-9._-]*(?:/[A-Za-z0-9_][A-Za-z0-9._-]*)*$",
        max_length=256,
    ),
]
Url = Annotated[str, StringConstraints(pattern=r"^https://[^\s\"<>]{1,500}$")]
Finite = Annotated[float, Field(allow_inf_nan=False)]
Triple = tuple[Finite, Finite, Finite]

#: The pictures the app can draw of a bought part. The app's own list is held to this one.
Drawing = Literal[
    "arduino_micro",
    "capacitor",
    "foam_pad",
    "foam_tape",
    "fuse_holder",
    "gearmotor_25d",
    "half_breadboard",
    "header_socket",
    "lipo_2s_xt60",
    "lock_nut",
    "mpu6050_board",
    "nut",
    "o_ring",
    "pin_strip",
    "plain_block",
    "resistor",
    "screw_button",
    "screw_set",
    "screw_socket",
    "sharp_ir_sensor",
    "slide_switch_board",
    "strap",
    "tb6612_carrier",
    "washer",
    "xt60_socket",
]
#: The colours a wire may have.
WireColour = Literal[
    "black_wire",
    "blue_wire",
    "green_wire",
    "grey_wire",
    "orange_wire",
    "purple_wire",
    "red_wire",
    "white_wire",
    "yellow_wire",
]


class _Held(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)


# -- quantities ----------------------------------------------------------------------------------


class Length(_Held):
    """A length in millimetres."""

    value: Finite
    unit: Literal["mm"]


class Position(_Held):
    """Three lengths along x, y and z, in millimetres."""

    value: Triple
    unit: Literal["mm"]


class Rotation(_Held):
    """Three angles about x, y and z, in degrees."""

    value: Triple
    unit: Literal["deg"]


class Angle(_Held):
    """An angle in degrees."""

    value: Finite
    unit: Literal["deg"]


class Volume(_Held):
    """A volume in cubic millimetres."""

    value: Annotated[Finite, Field(ge=0)]
    unit: Literal["mm**3"]


class Count(_Held):
    """How many of something."""

    value: Annotated[int, Field(ge=1, le=10_000)]
    unit: Literal["piece"]


class Bytes(_Held):
    """A size in bytes."""

    value: Annotated[int, Field(ge=0)]
    unit: Literal["byte"]


class Price(_Held):
    """A price as a shop's page gave it."""

    value: Annotated[Finite, Field(gt=0)]
    unit: Literal["EUR", "NOK", "SEK", "USD"]


class Figure(_Held):
    """Any other number a reader is told, with its unit."""

    value: Finite
    unit: Annotated[str, StringConstraints(pattern=r"^[A-Za-z%][A-Za-z0-9%*/^ -]{0,23}$")]


# -- where an entry comes from -------------------------------------------------------------------


class FromRun(_Held):
    """A file of the run."""

    kind: Literal["run"]
    file: RunFile


class FromMaker(_Held):
    """A maker's or a shop's page."""

    kind: Literal["maker"]
    title: Line
    url: Url


class WrittenAfter(_Held):
    """Written after the run by an AI."""

    kind: Literal["written_after_the_run_by_an_ai"]


Source = Annotated[FromRun | FromMaker | WrittenAfter, Field(discriminator="kind")]


class _Sourced(_Held):
    source: Source


# -- parts ---------------------------------------------------------------------------------------


class Box(_Held):
    """A box about its centre, turned about it."""

    kind: Literal["box"]
    size: Position
    centre: Position
    rotation: Rotation | None = None


class Cylinder(_Held):
    """A cylinder along its own z, about its centre; ``bore`` is a round hole through it."""

    kind: Literal["cylinder"]
    radius: Length
    length: Length
    centre: Position
    rotation: Rotation | None = None
    bore: Length | None = None


class Prism(_Held):
    """A convex outline in its own x and y, extruded along its own z about its centre."""

    kind: Literal["prism"]
    outline: Annotated[tuple[tuple[Finite, Finite], ...], Field(min_length=3, max_length=24)]
    unit: Literal["mm"]
    length: Length
    centre: Position
    rotation: Rotation | None = None
    bore: Length | None = None


Solid = Annotated[Box | Cylinder | Prism, Field(discriminator="kind")]


class Drawn(_Held):
    """A picture the app draws, with the sizes that vary from one part to another."""

    name: Drawing
    sizes: dict[Id, Length] = {}


class MakerModel(_Sourced):
    """The maker's own 3D model: named by its STEP file's bytes, never kept with the guide.

    ``position`` and ``rotation`` put the maker's file (millimetres, z up, as its STEP file has
    it) in the part's own frame.
    """

    source: FromMaker
    step_sha256: Sha256
    file: Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{0,63}\.step$")]
    position: Position
    rotation: Rotation


class Part(_Sourced):
    """One kind of part: what it is, how many the build takes, its solid and its picture."""

    id: Id
    name: Line
    role: Literal["printed", "bought", "fastener"]
    count: Count
    #: A printed part's mesh, a file the guide names.
    file: GuideFile | None = None
    shape: tuple[Solid, ...] = ()
    drawn: Drawn | None = None
    maker: MakerModel | None = None

    @model_validator(mode="after")
    def _one_solid(self) -> Self:
        if self.role == "printed":
            if self.file is None or self.shape or self.drawn or self.maker:
                msg = "a printed part is the run's own file, and nothing else"
                raise ValueError(msg)
        elif self.file is not None or not self.shape or self.drawn is None:
            msg = "a bought part names the space it takes and the picture drawn of it"
            raise ValueError(msg)
        return self


class Instance(_Sourced):
    """One part in its place."""

    id: Id
    part: Id
    position: Position
    rotation: Rotation
    #: Why it touches nothing: it hangs in its own wires, say. Without it, it must touch.
    hangs: Line | None = None
    #: How far it goes when the picture is pulled apart; left out, the way it came in.
    apart: Position | None = None


class Fit(_Sourced):
    """Two kinds of part that share space on purpose, how much at most, and why."""

    parts: tuple[Id, Id]
    most: Volume
    reason: Line


class Cable(_Sourced):
    """A wire drawn through points. It is a picture: no rule is checked on it."""

    id: Id
    name: Line
    colour: WireColour
    width: Length
    points: Annotated[tuple[Position, ...], Field(min_length=2, max_length=32)]
    step: Id


# -- assembly ------------------------------------------------------------------------------------


class Camera(_Held):
    """Where a step is seen from: a point looked at, two angles and a distance."""

    target: Position
    #: From the x axis towards the y axis.
    azimuth: Angle
    #: Above the ground plane.
    elevation: Angle
    distance: Length


class Move(_Held):
    """Parts that come in together, from a distance to their place."""

    instances: Annotated[tuple[Id, ...], Field(min_length=1)]
    start: Position


class AssemblyStep(_Sourced):
    """One step: what arrives and from where, what to do, and when it is right."""

    id: Id
    title: Line
    text: Annotated[tuple[Text, ...], Field(min_length=1, max_length=8)]
    tools: tuple[Line, ...] = ()
    right_when: Text
    warning: Text | None = None
    link: Literal["wire", "program", "test"] | None = None
    arrivals: Annotated[tuple[Move, ...], Field(min_length=1)]
    #: Parts of an earlier step that move into their place in this one.
    moves: tuple[Move, ...] = ()
    #: Parts of an earlier step laid aside: placed, and not drawn in this step.
    aside: tuple[Id, ...] = ()
    camera: Camera


# -- the rest of the guide -----------------------------------------------------------------------


class Wire(_Held):
    """One wire of a wiring step, by the names printed beside the pins."""

    start: Line
    end: Line
    colour: WireColour


class WiringStep(_Sourced):
    """One picture of the wiring: two sides and the wires between them."""

    id: Id
    title: Line
    left: Line
    right: Line
    #: The parts drawn on each side, where one is a part of the guide.
    left_part: Id | None = None
    right_part: Id | None = None
    wires: Annotated[tuple[Wire, ...], Field(min_length=1)]
    text: Text | None = None
    warning: Text | None = None


class Rail(_Held):
    """A line shared by many wires, and its colour."""

    name: Line
    colour: WireColour


class DoStep(_Sourced):
    """Something to do, and how to know it is right."""

    id: Id
    title: Line
    text: Text
    right_when: Text | None = None
    warning: Text | None = None
    #: What is typed for it, on the robot's own serial line.
    key: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9]{1,8}$")] | None = None
    #: A file of the guide it uses, offered to copy and to save.
    file: GuideFile | None = None


class DoList(_Held):
    """A titled list of things to do."""

    id: Id
    title: Line
    intro: Text | None = None
    warning: Text | None = None
    steps: Annotated[tuple[DoStep, ...], Field(min_length=1)]


class Shop(_Held):
    """A shop, and the page the part was seen on."""

    name: Line
    url: Url | None = None


class Given(_Held):
    """How many of a part one shopping line gives."""

    part: Id
    count: Count


class ShoppingItem(_Sourced):
    """One line of the shopping list."""

    id: Id
    group: Line
    name: Line
    why: Text
    note: Text | None = None
    price: Price | None = None
    price_each: bool = False
    shops: tuple[Shop, ...] = ()
    #: A university lab probably has it: a guess, shown as one.
    lab: bool = False
    gives: tuple[Given, ...] = ()


class PrintItem(_Sourced):
    """One printed part: how many, how it lies on the printer, and its file to print."""

    part: Id
    count: Count
    text: Text
    file: GuideFile


class Setting(_Sourced):
    """One print setting."""

    name: Line
    value: Figure | Line


class Note(_Sourced):
    """A short titled paragraph."""

    title: Line
    text: Text


class Fact(_Sourced):
    """One figure of the finished build."""

    label: Line
    value: Figure


class Trouble(_Sourced):
    """What is seen, the likely reason, and what to do."""

    see: Text
    reason: Text
    fix: Text


class Listed(_Held):
    """A file the guide names: its bytes, its size and what it is."""

    file: GuideFile
    sha256: Sha256
    size: Bytes
    what: Line


class Guide(_Held):
    """The whole build guide."""

    kind: Literal["build_guide"]
    schema_: Literal[1] = Field(alias="schema")
    title: Line
    summary: Text
    facts: tuple[Fact, ...]
    notes: tuple[Note, ...]
    #: What the guide changed from the design, each with its reason.
    changes: tuple[Note, ...]
    files: tuple[Listed, ...]
    parts: Annotated[tuple[Part, ...], Field(min_length=1)]
    instances: Annotated[tuple[Instance, ...], Field(min_length=1, max_length=1000)]
    fits: tuple[Fit, ...]
    cables: tuple[Cable, ...]
    assembly: Annotated[tuple[AssemblyStep, ...], Field(min_length=1)]
    shopping_note: Text | None = None
    shopping: tuple[ShoppingItem, ...]
    print_settings: tuple[Setting, ...]
    print_note: Text | None = None
    prints: tuple[PrintItem, ...]
    wiring_note: Text | None = None
    wiring_warning: Text | None = None
    rails: tuple[Rail, ...]
    wiring: tuple[WiringStep, ...]
    wiring_checks: DoList | None = None
    program: tuple[DoList, ...]
    tests: tuple[DoList, ...]
    troubles: tuple[Trouble, ...]
