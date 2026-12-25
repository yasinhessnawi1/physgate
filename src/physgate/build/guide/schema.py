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

import math
from collections.abc import Mapping
from typing import Annotated, Literal, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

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
#: The furthest anything is from the origin, or the most it measures, in millimetres: a robot a
#: person builds on a table is far inside it.
REACH_MM = 5000.0
Mm = Annotated[float, Field(ge=-REACH_MM, le=REACH_MM, allow_inf_nan=False)]
Size = Annotated[float, Field(gt=0, le=REACH_MM, allow_inf_nan=False)]
Degrees = Annotated[float, Field(ge=-360, le=360, allow_inf_nan=False)]

#: The pictures the app can draw of a bought part. The app's own list is held to this one.
#: ``lipo_2s_xt60`` has the plug half with two holes, as battery packs do, and ``xt60_socket`` is
#: the half that goes into it, with two pins. No name here is a half with holes on a board's side.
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
#: The sizes each picture is drawn to, all of them given by the guide: a picture takes no size
#: from the app that another part would not have. One that is not here has its one real size.
DRAWN_SIZES: Mapping[str, tuple[str, ...]] = {
    "capacitor": ("length", "radius"),
    "foam_pad": ("depth", "tall_inside", "tall_outside", "width"),
    "foam_tape": ("height", "length", "width"),
    "fuse_holder": ("length", "radius"),
    "header_socket": ("height", "length"),
    "lipo_2s_xt60": ("height", "length", "width"),
    "lock_nut": ("across_flats", "height"),
    "nut": ("across_flats", "height"),
    "o_ring": ("ring_radius", "section_radius"),
    "pin_strip": ("length",),
    "plain_block": ("height", "length", "width"),
    "screw_button": ("length",),
    "screw_set": ("length",),
    "screw_socket": ("length",),
    "strap": ("drop", "span", "thick", "width"),
    "washer": ("height", "inner", "outer"),
}
#: The tools and supplies the app draws. They are pictures only: one is no part of the build, has
#: no size or place, and counts for nothing. Each is a general drawing of its kind. A multimeter
#: is off, set to the sound it makes where two points are joined, or set to volts.
#: The ``fuses`` are ceramic; no name here is a glass one.
Supply = Literal[
    "battery_bag",
    "battery_charger",
    "contact_glue",
    "drill_bit",
    "filament",
    "fuses",
    "hex_keys",
    "laptop",
    "micro_usb_cable",
    "multimeter",
    "multimeter_beep",
    "multimeter_volts",
    "pliers",
    "printer",
    "sensor_cable",
    "solder",
    "soldering_iron",
    "spanner",
    "wire_spools",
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
    """A length in millimetres, more than none."""

    value: Size
    unit: Literal["mm"]


class Position(_Held):
    """Three distances along x, y and z, in millimetres."""

    value: tuple[Mm, Mm, Mm]
    unit: Literal["mm"]


class Sides(_Held):
    """A box's three sides along x, y and z, in millimetres, each more than none."""

    value: tuple[Size, Size, Size]
    unit: Literal["mm"]


class Rotation(_Held):
    """Three angles about x, y and z, in degrees."""

    value: tuple[Degrees, Degrees, Degrees]
    unit: Literal["deg"]


class Angle(_Held):
    """An angle in degrees."""

    value: Degrees
    unit: Literal["deg"]


class Above(_Held):
    """How high over the ground a picture is taken from, in degrees.

    At 90 it looks straight down, past 90 it is on the other side of the build, and under the
    ground left and right change places: none of these shows what the picture says.
    """

    value: Annotated[Finite, Field(gt=0, lt=90)]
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
    size: Sides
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

    @model_validator(mode="after")
    def _bore_inside(self) -> Self:
        if self.bore is not None and self.bore.value >= 2 * self.radius.value:
            msg = "the bore is as wide as the cylinder, which leaves nothing of it"
            raise ValueError(msg)
        return self


#: How far a corner may lie outside another edge's line and the outline still be convex, in
#: millimetres: corners are given to a few decimals.
CONVEX_MM = 0.001
#: The least area an outline has, in square millimetres.
LEAST_AREA_MM2 = 0.01


class Prism(_Held):
    """A convex outline in its own x and y, extruded along its own z about its centre."""

    kind: Literal["prism"]
    outline: Annotated[tuple[tuple[Mm, Mm], ...], Field(min_length=3, max_length=24)]
    unit: Literal["mm"]
    length: Length
    centre: Position
    rotation: Rotation | None = None
    bore: Length | None = None

    @model_validator(mode="after")
    def _convex(self) -> Self:
        edges = list(zip(self.outline, self.outline[1:] + self.outline[:1], strict=True))
        area = sum(a[0] * b[1] - b[0] * a[1] for a, b in edges) / 2
        if abs(area) < LEAST_AREA_MM2:
            msg = "the outline encloses no area"
            raise ValueError(msg)
        way = math.copysign(1, area)
        inside = math.inf
        for a, b in edges:
            size = math.dist(a, b)
            if size == 0:
                msg = "the outline names one corner twice in a row"
                raise ValueError(msg)
            # How far a point lies inside this edge's line.
            nx, ny = -way * (b[1] - a[1]) / size, way * (b[0] - a[0]) / size
            if any((x - a[0]) * nx + (y - a[1]) * ny < -CONVEX_MM for x, y in self.outline):
                msg = "the outline is not convex: give it as several convex ones"
                raise ValueError(msg)
            inside = min(inside, -a[0] * nx - a[1] * ny)
        if self.bore is not None and self.bore.value / 2 >= inside:
            msg = "the bore does not lie inside the outline"
            raise ValueError(msg)
        return self


Solid = Annotated[Box | Cylinder | Prism, Field(discriminator="kind")]


class Resistance(_Held):
    """What a resistor's coloured rings say: three digits and a power of ten, in ohm."""

    value: Annotated[float, Field(ge=1, le=1e9, allow_inf_nan=False)]
    unit: Literal["ohm"]

    @model_validator(mode="after")
    def _in_rings(self) -> Self:
        if not math.isclose(self.value, float(f"{self.value:.2e}"), rel_tol=1e-9):
            msg = "a resistor's rings say three digits"
            raise ValueError(msg)
        return self


class Drawn(_Held):
    """A picture the app draws, with the sizes that vary from one part to another.

    ``datasheet`` is the maker's document the picture's dimensions were read from. Only with it
    does the app say a part is drawn from its datasheet; a shop's page is no such document.
    """

    name: Drawing
    sizes: dict[Id, Length] = {}
    datasheet: FromMaker | None = None
    #: What a resistor's rings are drawn for, and only a resistor's.
    resistance: Resistance | None = None

    @model_validator(mode="after")
    def _its_sizes(self) -> Self:
        wanted = DRAWN_SIZES.get(self.name, ())
        if sorted(self.sizes) != sorted(wanted):
            msg = f"the picture {self.name} is drawn to {', '.join(wanted) or 'no size'}"
            raise ValueError(msg)
        if (self.resistance is not None) != (self.name == "resistor"):
            msg = "a resistor's picture says its resistance, and no other does"
            raise ValueError(msg)
        return self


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
    shape: Annotated[tuple[Solid, ...], Field(max_length=64)] = ()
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

    instances: Annotated[tuple[Id, ...], Field(min_length=1, max_length=1000)]
    start: Position


class AssemblyStep(_Sourced):
    """One step: what arrives and from where, what to do, and when it is right."""

    id: Id
    title: Line
    text: Annotated[tuple[Text, ...], Field(min_length=1, max_length=8)]
    tools: Annotated[tuple[Line, ...], Field(max_length=20)] = ()
    right_when: Text
    warning: Text | None = None
    link: Literal["wire", "program", "test"] | None = None
    arrivals: Annotated[tuple[Move, ...], Field(min_length=1, max_length=100)]
    #: Parts of an earlier step that move into their place in this one.
    moves: Annotated[tuple[Move, ...], Field(max_length=100)] = ()
    #: Parts of an earlier step laid aside: placed, and not drawn in this step.
    aside: Annotated[tuple[Id, ...], Field(max_length=1000)] = ()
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
    wires: Annotated[tuple[Wire, ...], Field(min_length=1, max_length=100)]
    text: Text | None = None
    warning: Text | None = None


class Rail(_Held):
    """A line shared by many wires, and its colour."""

    name: Line
    colour: WireColour


class Front(_Held):
    """Which way the build goes: along an axis of its own frame, z up, and what sits at its front.

    Left is not stated: it follows from forward and up, so the two can never disagree.
    """

    forward: Literal["+x", "-x", "+y", "-y"]
    #: A placed part that lies at the front. The rules hold ``forward`` against it.
    at: Id


class WayArrow(_Held):
    """An arrow for a way the whole build goes. The app draws it from the guide's front."""

    kind: Literal["tilt_forward", "drive_forward", "drive_back", "turn_left", "turn_right"]


class WheelArrow(_Held):
    """An arrow for a wheel that rolls the build forward."""

    kind: Literal["wheel_forward"]
    wheel: Id
    side: Literal["left", "right"]


class PointArrow(_Held):
    """An arrow that points at a placed part. It needs no front."""

    kind: Literal["points_at"]
    at: Id


#: An arrow has a meaning and no direction of its own, so none can point against what it says.
Arrow = Annotated[WayArrow | WheelArrow | PointArrow, Field(discriminator="kind")]


class ShownPart(_Held):
    """A picture of one of the build's parts."""

    kind: Literal["part"]
    part: Id


class ShownSupply(_Held):
    """A picture of a tool or a supply."""

    kind: Literal["supply"]
    supply: Supply


class ShownBuild(_Held):
    """A small picture of the finished build with arrows over it. The app says it in words."""

    kind: Literal["build"]
    azimuth: Angle
    elevation: Above
    arrows: Annotated[tuple[Arrow, ...], Field(max_length=4)] = ()


Shown = Annotated[ShownPart | ShownSupply | ShownBuild, Field(discriminator="kind")]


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
    #: What it is about, in pictures.
    shows: Annotated[tuple[Shown, ...], Field(max_length=4)] = ()


class DoList(_Held):
    """A titled list of things to do."""

    id: Id
    title: Line
    intro: Text | None = None
    warning: Text | None = None
    steps: Annotated[tuple[DoStep, ...], Field(min_length=1, max_length=100)]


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
    shops: Annotated[tuple[Shop, ...], Field(max_length=20)] = ()
    #: A university lab probably has it: a guess, shown as one.
    lab: bool = False
    gives: Annotated[tuple[Given, ...], Field(max_length=50)] = ()
    #: The tools and supplies in it, which are no parts of the build.
    supplies: Annotated[tuple[Supply, ...], Field(max_length=6)] = ()

    @model_validator(mode="after")
    def _has_a_picture(self) -> Self:
        if not self.gives and not self.supplies:
            msg = "a thing to get has a picture: the parts it gives, or a tool or supply"
            raise ValueError(msg)
        if len(set(self.supplies)) != len(self.supplies):
            msg = "a tool or supply is shown once"
            raise ValueError(msg)
        if len({one.part for one in self.gives}) != len(self.gives):
            msg = "a part is given once in a line, with its count"
            raise ValueError(msg)
        return self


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
    facts: Annotated[tuple[Fact, ...], Field(max_length=50)]
    notes: Annotated[tuple[Note, ...], Field(max_length=100)]
    #: What the guide changed from the design, each with its reason.
    changes: Annotated[tuple[Note, ...], Field(max_length=100)]
    files: Annotated[tuple[Listed, ...], Field(max_length=400)]
    parts: Annotated[tuple[Part, ...], Field(min_length=1, max_length=300)]
    instances: Annotated[tuple[Instance, ...], Field(min_length=1, max_length=1000)]
    #: None where the build has no front; it then has no arrow that needs one.
    front: Front | None = None
    fits: Annotated[tuple[Fit, ...], Field(max_length=200)]
    cables: Annotated[tuple[Cable, ...], Field(max_length=300)]
    assembly: Annotated[tuple[AssemblyStep, ...], Field(min_length=1, max_length=100)]
    shopping_note: Text | None = None
    shopping: Annotated[tuple[ShoppingItem, ...], Field(max_length=300)]
    print_settings: Annotated[tuple[Setting, ...], Field(max_length=50)]
    print_note: Text | None = None
    prints: Annotated[tuple[PrintItem, ...], Field(max_length=300)]
    wiring_note: Text | None = None
    wiring_warning: Text | None = None
    rails: Annotated[tuple[Rail, ...], Field(max_length=50)]
    wiring: Annotated[tuple[WiringStep, ...], Field(max_length=100)]
    wiring_checks: DoList | None = None
    program: Annotated[tuple[DoList, ...], Field(max_length=20)]
    tests: Annotated[tuple[DoList, ...], Field(max_length=20)]
    troubles: Annotated[tuple[Trouble, ...], Field(max_length=200)]

    @field_validator("schema_", mode="before")
    @classmethod
    def _a_number(cls, value: object) -> object:
        # In Python ``True`` is equal to 1, and a layout's version is not a yes.
        if type(value) is not int:
            msg = "the layout's version is a whole number"
            raise ValueError(msg)
        return value
