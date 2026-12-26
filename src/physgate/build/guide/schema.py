"""The build guide's layout: closed, versioned, every number with its unit, every entry sourced.

``guide.json`` holds what a person needs to build what a run designed: the parts and where each
one sits, the assembly steps, the wiring, what to buy, what to print, the programs, the tests and
the fixes. A field this version does not name is refused, and so is a bare number: a length is
``{"value": 4.0, "unit": "mm"}``.

**Where an entry comes from is part of it.** ``source`` is one of four: a file of the run, a
maker's page, or written after the run by an AI or by the guide's own code. Nothing
is without one. A placed part or a
cable may say a fourth thing: it was arranged after the run, since the run gave it no place.

**Two versions.** The second says how the run ended (``run``), so a run that did not finish can
show what it has and no assembly; lists cut and bent metal beside printed parts (``making``) and
the parts the run gave no position (``unplaced``); names the design's open points; and carries
the safety warnings that follow from what the parts are (:mod:`.warnings`). A guide of the first
version is read as it always was and has none of these.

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
from typing import Annotated, Final, Literal, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

KIND = "build_guide"
#: The version a guide is written in now, and the first one, which is still read.
SCHEMA = 2
FIRST_SCHEMA = 1
#: The fixed sentences of a guide: those of the first guides an AI wrote, and those after them.
OLD_WORDING: Final = "older"
NEW_WORDING: Final = "newer"
#: The same as the newer ones, with a tip beside some steps of the assembly.
TIPS_WORDING: Final = "with_tips"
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
#: Of an XT60 pair, ``xt60_socket`` is the half with two pins and ``xt60_holes`` the half with two
#: holes, whichever side of the robot has it. ``lipo_2s_xt60`` has the half with holes, as battery
#: packs do: only the one with pins goes into it.
Drawing = Literal[
    "arduino_micro",
    "balboa_board",
    "balboa_kit",
    "camera_module_3",
    "capacitor",
    "cartridge_fuse",
    "foam_pad",
    "foam_tape",
    "fuse_clip",
    "fuse_holder",
    "gearmotor_25d",
    "half_breadboard",
    "header_socket",
    "hex_standoff",
    "lever_switch",
    "lipo_2s_xt60",
    "lock_nut",
    "micro_gearmotor",
    "miter_gear_20",
    "mpu6050_board",
    "nut",
    "o_ring",
    "ph_header_3",
    "pigtail_fuse",
    "pin_strip",
    "plain_block",
    "plain_cylinder",
    "push_on_ring",
    "resistor",
    "round_cell",
    "screw_button",
    "screw_set",
    "screw_socket",
    "screw_socket_m2",
    "shaft_collar",
    "shaft_with_flat",
    "sharp_ir_sensor",
    "slide_switch_board",
    "strap",
    "tb6612_carrier",
    "washer",
    "xt60_holes",
    "xt60_socket",
]
#: The sizes each picture is drawn to, all of them given by the guide: a picture takes no size
#: from the app that another part would not have. One that is not here has its one real size.
DRAWN_SIZES: Mapping[str, tuple[str, ...]] = {
    "capacitor": ("length", "radius"),
    "cartridge_fuse": ("length", "radius"),
    "foam_pad": ("depth", "tall_inside", "tall_outside", "width"),
    "foam_tape": ("height", "length", "width"),
    "fuse_clip": ("height", "length", "width"),
    "fuse_holder": ("length", "radius"),
    "header_socket": ("height", "length"),
    "hex_standoff": ("across_flats", "bore", "length"),
    "lipo_2s_xt60": ("height", "length", "width"),
    "lock_nut": ("across_flats", "height"),
    "miter_gear_20": ("bore", "hub_length", "hub_radius", "length", "outer_radius"),
    "nut": ("across_flats", "height"),
    "o_ring": ("ring_radius", "section_radius"),
    "pigtail_fuse": ("length", "radius"),
    "pin_strip": ("length",),
    "plain_block": ("height", "length", "width"),
    "plain_cylinder": ("height", "radius"),
    "push_on_ring": ("bore", "height", "outer"),
    "round_cell": ("length", "radius"),
    "screw_button": ("length",),
    "screw_set": ("length",),
    "screw_socket": ("length",),
    "screw_socket_m2": ("length",),
    "shaft_collar": ("bore", "height", "outer"),
    "shaft_with_flat": ("across_flat", "length", "radius"),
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
    "metal_sheet",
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
    "strap",
    "tape",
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
    unit: Literal["EUR", "GBP", "NOK", "SEK", "USD"]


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


class WrittenByCode(_Held):
    """Written after the run by code, from fixed sentences and the guide's own tables."""

    kind: Literal["written_after_the_run_by_code"]


class FromFitCheck(_Held):
    """Found after the run by a separate check of how the parts fit. Never the run's own record."""

    kind: Literal["found_after_the_run_by_a_fit_check"]


class FromSimulation(_Held):
    """Found after the run by a simulation of the robot, and not on a real one."""

    kind: Literal["found_after_the_run_by_a_simulation"]


class ArrangedAfter(_Held):
    """Put in its place after the run, by code: the run gave it none. Never said of a text."""

    kind: Literal["arranged_after_the_run"]


#: The furthest a part may be moved from where the run has it, in millimetres.
MOST_ADJUSTED_MM = 3.0


class Moved(_Held):
    """How far along an axis, and which way."""

    value: Annotated[Finite, Field(ge=-MOST_ADJUSTED_MM, le=MOST_ADJUSTED_MM)]
    unit: Literal["mm"]

    @field_validator("value")
    @classmethod
    def _at_all(cls, value: float) -> float:
        if value == 0:
            msg = "a part that is moved is moved by more than nothing"
            raise ValueError(msg)
        return value


class AdjustedAfter(_Held):
    """A place of the run's, moved a little after it, by code: along one axis, and how far.

    The run's record put the part into another or clear of it, and this place does not.
    """

    kind: Literal["adjusted_after_the_run"]
    file: RunFile
    axis: Literal["x", "y", "z"]
    by: Moved


#: How far a part may be from meeting the ones that say where it stands, in millimetres.
MOST_RESIDUAL_MM = 1.0


class Residual(_Held):
    """How far, at most, a part is from meeting what it was fitted to."""

    value: Annotated[Finite, Field(ge=0, le=MOST_RESIDUAL_MM)]
    unit: Literal["mm"]


class FittedAfter(_Held):
    """A place found after the run, by code: the run has its neighbours in theirs and not it.

    The neighbours' holes and faces meet the part's own there, and nowhere else.
    """

    kind: Literal["fitted_after_the_run"]
    #: The run's file that gives the neighbours their places.
    file: RunFile
    to: Annotated[tuple[Id, ...], Field(min_length=1, max_length=50)]
    residual: Residual


class LineNumber(_Held):
    """A line of a file, counted from 1."""

    value: Annotated[int, Field(ge=1)]
    unit: Literal["line"]


class FromLog(_Held):
    """A line of the run's event log, which lies beside its work and not in it."""

    kind: Literal["run_log"]
    line: LineNumber


Source = Annotated[FromRun | FromMaker | WrittenAfter | WrittenByCode, Field(discriminator="kind")]
#: Where a cable comes from.
PlaceSource = Annotated[
    FromRun | FromMaker | WrittenAfter | ArrangedAfter, Field(discriminator="kind")
]
#: Where a part in its place comes from.
InstanceSource = Annotated[
    FromRun | FromMaker | WrittenAfter | ArrangedAfter | AdjustedAfter | FittedAfter,
    Field(discriminator="kind"),
]


class _Sourced(_Held):
    source: Source


# -- safety --------------------------------------------------------------------------------------

#: What a part is, to the table of safety warnings. ``none`` is a judgement that no rule of the
#: table is about it; a part nobody judged has no category at all, and the guide then says so.
SafetyCategory = Literal[
    "battery",
    "cut_metal",
    "fuse",
    "lithium_battery",
    "mains",
    "motor",
    "none",
    "polarised_capacitor",
    "supply",
]
#: The unit of the one rating a part of each of these categories must have.
RATED: Mapping[str, str] = {
    "battery": "V",
    "fuse": "A",
    "lithium_battery": "V",
    "supply": "V",
}
#: The categories whose parts give a current of their own.
_GIVES = ("battery", "lithium_battery")
#: The rules of the table, by name. A warning's words are the table's own, never a guide's.
RuleName = Literal[
    "battery_unplugged",
    "first_power_up",
    "fuse",
    "lithium_battery",
    "mains",
    "no_rule",
    "polarity",
    "power_check",
    "rating_missing",
    "sharp_metal",
    "solder",
    "wiring_missing",
]


class Polarity(_Held):
    """Which net each leg of a polarised capacitor goes to."""

    plus: Line
    minus: Line


class Safety(_Held):
    """What a part is to the table of warnings, and the figures its warnings say."""

    category: SafetyCategory
    #: The rating the design states; none where it states none, and the guide then says so.
    rating: Figure | None = None
    polarity: Polarity | None = None
    #: The most direct current a fuse can cut off, by a figure of the design's records that says it
    #: is of direct current; none where no figure says so.
    breaks: Figure | None = None
    #: What a battery gives when its two lines touch, by a figure of the design's records that says
    #: it is the short-circuit current. What a battery may give in use is another figure.
    can_give: Figure | None = None

    @model_validator(mode="after")
    def _of_its_category(self) -> Self:
        if self.rating is not None and self.rating.unit != RATED.get(self.category):
            msg = f"a rating of {self.category} is in {RATED.get(self.category, 'no unit')}"
            raise ValueError(msg)
        if self.polarity is not None and self.category != "polarised_capacitor":
            msg = "only a polarised capacitor says which leg goes to which net"
            raise ValueError(msg)
        for held, kinds in ((self.breaks, ("fuse",)), (self.can_give, _GIVES)):
            if held is not None and (held.unit != "A" or self.category not in kinds):
                msg = "a fuse says what current it breaks and a battery what it gives, in A"
                raise ValueError(msg)
        return self


class RuleWarning(_Held):
    """A warning the table asks for: the rule's name, and the table's own words."""

    rule: RuleName
    text: Text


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


class RatedPower(_Held):
    """The most heat a resistor is made to give off."""

    value: Annotated[float, Field(gt=0, le=1e4, allow_inf_nan=False)]
    unit: Literal["W"]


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
    #: What the run's record says a resistor may give off; None where no record says it, or two
    #: of them say two things.
    power: RatedPower | None = None

    @model_validator(mode="after")
    def _its_sizes(self) -> Self:
        wanted = DRAWN_SIZES.get(self.name, ())
        if sorted(self.sizes) != sorted(wanted):
            msg = f"the picture {self.name} is drawn to {', '.join(wanted) or 'no size'}"
            raise ValueError(msg)
        if (self.resistance is not None) != (self.name == "resistor"):
            msg = "a resistor's picture says its resistance, and no other does"
            raise ValueError(msg)
        if self.power is not None and self.name != "resistor":
            msg = "a picture says the power of a resistor, and of nothing else"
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
    #: ``made`` is cut or bent from metal, to a file of the run.
    role: Literal["printed", "made", "bought", "fastener"]
    #: None where the run does not record how many the build takes: the guide then says so.
    count: Count | None
    #: A printed or made part's mesh, a file the guide names.
    file: GuideFile | None = None
    shape: Annotated[tuple[Solid, ...], Field(max_length=64)] = ()
    drawn: Drawn | None = None
    maker: MakerModel | None = None
    #: None where nobody judged it: the guide then says that no rule covers it.
    safety: Safety | None = None

    @model_validator(mode="after")
    def _one_solid(self) -> Self:
        if self.role in ("printed", "made"):
            if self.file is None or self.shape or self.drawn or self.maker:
                msg = f"a {self.role} part is the run's own file, and nothing else"
                raise ValueError(msg)
        elif self.file is not None or bool(self.shape) != (self.drawn is not None):
            # Neither, where the run records no size: such a part may be listed and not placed.
            msg = "a bought part names the space it takes and the picture drawn of it"
            raise ValueError(msg)
        if self.count is None and self.role in ("printed", "made"):
            msg = "a part the run made itself has a count"
            raise ValueError(msg)
        return self


class Instance(_Held):
    """One part in its place."""

    source: InstanceSource
    id: Id
    part: Id
    position: Position
    rotation: Rotation
    #: Why it touches nothing: it hangs in its own wires, say. Without it, it must touch.
    hangs: Line | None = None
    #: How far it goes when the picture is pulled apart; left out, the way it came in.
    apart: Position | None = None
    #: What the run leaves open of how it sits: which way round it goes, say.
    unsure: Line | None = None
    #: That the run gives it another size than it has: about the drawing, and nothing to act on.
    sized: Line | None = None


class Unplaced(_Sourced):
    """Parts the build needs and the run gave no position: how many, why, and their step."""

    part: Id
    #: None where the run does not record how many there are.
    count: Count | None
    why: Line
    step: Id | None = None


class Fit(_Sourced):
    """Two kinds of part that share space on purpose, how much at most, and why."""

    parts: tuple[Id, Id]
    most: Volume
    reason: Line


class Cable(_Held):
    """A wire drawn through points. It is a picture: no rule is checked on it."""

    source: PlaceSource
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


#: The most lines one step has.
MOST_LINES = 40
#: The most notes that one step says it does not show.
MOST_UNSHOWN = 20


class Unshown(_Sourced):
    """Lines of the design's own documents on a step, which the guide does not show.

    Nobody knows that their words do no harm, so there is no field here for a word of them. Their
    reader is told that they are there.
    """

    source: FromRun
    first: LineNumber
    last: LineNumber


class Tip(_Sourced):
    """A short piece of workshop knowledge beside a step, from the program's own list."""

    source: WrittenByCode
    id: Id
    text: Line


class AssemblyStep(_Sourced):
    """One step: what arrives and from where, what to do, and when it is right."""

    id: Id
    title: Line
    #: What to see to before the first of it.
    before: Annotated[tuple[Text, ...], Field(max_length=5)] = ()
    #: One thing to do in each, in order.
    text: Annotated[tuple[Text, ...], Field(min_length=1, max_length=MOST_LINES)]
    #: What to know beside it. Nothing here is a thing to do, so nothing of it has a number.
    remarks: Annotated[tuple[Text, ...], Field(max_length=20)] = ()
    #: What makes the work easier (:mod:`.tips`); only a guide of the wording with tips has any.
    tip: Tip | None = None
    #: Where the design's own documents say more of it, which is not shown.
    unshown: Annotated[tuple[Unshown, ...], Field(max_length=MOST_UNSHOWN)] = ()
    tools: Annotated[tuple[Line, ...], Field(max_length=20)] = ()
    right_when: Text
    warning: Text | None = None
    rule_warnings: Annotated[tuple[RuleWarning, ...], Field(max_length=100)] = ()
    link: Literal["wire", "program", "test"] | None = None
    #: None where every part the step brings has no recorded position.
    arrivals: Annotated[tuple[Move, ...], Field(max_length=100)]
    #: Parts of an earlier step that move into their place in this one.
    moves: Annotated[tuple[Move, ...], Field(max_length=100)] = ()
    #: Parts of an earlier step laid aside: placed, and not drawn in this step.
    aside: Annotated[tuple[Id, ...], Field(max_length=1000)] = ()
    #: Parts of this step with no straight way in past the parts that are there: the search of the
    #: guide's own code found none, and the reader is told so.
    blocked: Annotated[tuple[Id, ...], Field(max_length=1000)] = ()
    #: Whether it says to stop, to wait or to ask someone: it is then nothing to mark as done.
    stops: bool = False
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
    #: Whether it says to stop, to wait or to ask someone: it is then nothing to mark as done.
    stops: bool = False


class Rail(_Held):
    """A line shared by many wires, and its colour."""

    name: Line
    colour: WireColour


class Volts(_Held):
    """A voltage, more than none."""

    value: Annotated[Finite, Field(gt=0)]
    unit: Literal["V"]


class PowerNet(_Sourced):
    """A net that feeds something: its voltage where the design states one, and its return."""

    name: Line
    returns: Line
    volts: Volts | None = None
    #: A pin of each where a tip of the meter finds it: no picture need name a net.
    at: Line | None = None
    returns_at: Line | None = None
    current: Literal["ac", "dc"] | None = None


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
    #: What the text ends in, one on each line: the parts to lay out before the first joint.
    items: Annotated[tuple[Text, ...], Field(max_length=700)] = ()
    right_when: Text | None = None
    warning: Text | None = None
    #: What is typed for it, on the robot's own serial line.
    key: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9]{1,8}$")] | None = None
    #: A file of the guide it uses, offered to copy and to save.
    file: GuideFile | None = None
    #: What it is about, in pictures.
    shows: Annotated[tuple[Shown, ...], Field(max_length=4)] = ()
    #: Whether it says to stop, to wait or to ask someone: it is then nothing to mark as done.
    stops: bool = False


class DoList(_Held):
    """A titled list of things to do."""

    id: Id
    title: Line
    intro: Text | None = None
    warning: Text | None = None
    rule_warnings: Annotated[tuple[RuleWarning, ...], Field(max_length=100)] = ()
    steps: Annotated[tuple[DoStep, ...], Field(min_length=1, max_length=100)]


class Shop(_Held):
    """A shop, and the page the part was seen on."""

    name: Line
    url: Url | None = None


class Given(_Held):
    """How many of a part one shopping line gives; none where the run does not record it."""

    part: Id
    count: Count | None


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
    #: None where nobody judged it: the line then says that no rule covers it.
    safety: Safety | None = None
    rule_warnings: Annotated[tuple[RuleWarning, ...], Field(max_length=100)] = ()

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


class MakeItem(_Sourced):
    """One part cut or bent from metal: how many, from what, how, and the file it is made to."""

    part: Id
    count: Count
    material: Line | None = None
    text: Text
    file: GuideFile
    rule_warnings: Annotated[tuple[RuleWarning, ...], Field(max_length=100)] = ()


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


class ModuleEnd(_Held):
    """One module of the design, and whether its work was merged."""

    module: Line
    merged: bool
    #: What the run's log shows of one that was not.
    shows: Text | None = None


class RunStatus(_Held):
    """How the run ended, as its event log replays."""

    state: Literal["finished", "finished_with_open_points", "unfinished"]
    commit: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{40}$")]
    modules: Annotated[tuple[ModuleEnd, ...], Field(max_length=50)]
    #: Why it did not finish; empty for a run that did.
    why: Annotated[tuple[Text, ...], Field(max_length=50)] = ()

    @model_validator(mode="after")
    def _agrees(self) -> Self:
        if (self.state == "unfinished") != bool(self.why):
            msg = "a run that did not finish says why, and one that did has nothing to say"
            raise ValueError(msg)
        if self.state != "unfinished" and not all(one.merged for one in self.modules):
            msg = "a run with a module that was not merged did not finish"
            raise ValueError(msg)
        return self


class OpenPoint(_Held):
    """Something the run's own records leave open in the design."""

    title: Line
    text: Text
    source: Annotated[FromRun | FromLog, Field(discriminator="kind")]


#: What a check after the run can find: two parts in one place, a screw of another size than its
#: hole, a part that nothing holds or that hangs on its own wires, a screw longer than it needs to
#: be, gears drawn without teeth, a part it could not look at, and what it could not decide. Of a
#: simulation: that the robot fell in a way it may be put together, that no way is known in which it
#: does not, or that it stood in each of them.
Found = Literal[
    "clash",
    "fell",
    "gears",
    "hangs_on_wires",
    "held_by_nothing",
    "long",
    "may_fall",
    "misfit",
    "not_decided",
    "not_placed",
    "simulated",
]
_SIMULATED: frozenset[str] = frozenset({"fell", "may_fall", "simulated"})


class FoundAfter(_Held):
    """Something a check after the run found in the design, and the step it is about."""

    what: Found

    title: Line
    text: Text
    source: Annotated[FromFitCheck | FromSimulation, Field(discriminator="kind")]
    #: The first step in which every part it is about is there; none where that is not known.
    step: Id | None = None

    @model_validator(mode="after")
    def _of_its_own_check(self) -> Self:
        if isinstance(self.source, FromSimulation) != (self.what in _SIMULATED):
            msg = "an outcome of a simulation is what a simulation finds, and nothing else is"
            raise ValueError(msg)
        return self


class Missing(_Held):
    """A section the guide should have and does not: no answer for it passed the rules."""

    section: Literal["assembly", "wiring", "texts"]
    why: Annotated[tuple[Text, ...], Field(min_length=1, max_length=20)]


class Listed(_Held):
    """A file the guide names: its bytes, its size and what it is."""

    file: GuideFile
    sha256: Sha256
    size: Bytes
    what: Line


#: The halves of a battery plug that are known by their number: AMASS's own part numbers.
PlugNumber = Literal["XT60-F", "XT60-M", "XT60H-F", "XT60H-M"]


class BatteryPlug(_Held):
    """The robot's own plug for the battery, as the design's records have it."""

    #: What the pictures of the wiring call it; none where the design lists none.
    name: Line | None
    #: The half that the battery has and the half that the robot has, each by its maker's own part
    #: number in the records; none where they name no such number, or more than one. Whether the two
    #: go together is worked out from these (:func:`.plugs.joined`), and is never stated.
    pack: PlugNumber | None = None
    robot: PlugNumber | None = None


class Called(_Held):
    """What the design calls a thing that the guide has only a word of its own for."""

    #: The guide's own name of it, as the list before the first joint has it.
    name: Line
    #: The design's name, which is a label and nothing to do; none where it is not shown.
    said: Annotated[str, StringConstraints(min_length=1, max_length=61, pattern=r"\S")] | None
    #: Whether the design has a name for it at all.
    named: bool = True


class Guide(_Held):
    """The whole build guide."""

    kind: Literal["build_guide"]
    schema_: Literal[1, 2] = Field(alias="schema")
    #: Which of the fixed sentences it has. A guide is held whole to those it was written with, so
    #: one of an earlier wording still opens; what is written now has the one with tips.
    wording: Literal["older", "newer", "with_tips"] = OLD_WORDING
    title: Line
    summary: Text
    #: How the run ended; a guide of the first version does not say.
    run: RunStatus | None = None
    #: The sections nobody wrote; one without its assembly shows no placed part either.
    missing: Annotated[tuple[Missing, ...], Field(max_length=3)] = ()
    #: What the run's own records leave open in the design.
    open_points: Annotated[tuple[OpenPoint, ...], Field(max_length=100)] = ()
    #: What a separate check found after the run, and not what the run says itself.
    found_after: Annotated[tuple[FoundAfter, ...], Field(max_length=100)] = ()
    #: The warnings about what no step, list or line of the guide holds.
    rule_warnings: Annotated[tuple[RuleWarning, ...], Field(max_length=300)] = ()
    facts: Annotated[tuple[Fact, ...], Field(max_length=50)]
    notes: Annotated[tuple[Note, ...], Field(max_length=100)]
    #: What the guide changed from the design, each with its reason.
    changes: Annotated[tuple[Note, ...], Field(max_length=100)]
    files: Annotated[tuple[Listed, ...], Field(max_length=400)]
    #: The parts, those in their place and the steps: none only where the guide has no assembly
    #: to show, which :mod:`.check` holds.
    parts: Annotated[tuple[Part, ...], Field(max_length=300)]
    instances: Annotated[tuple[Instance, ...], Field(max_length=1000)]
    #: The parts the run gave no position.
    unplaced: Annotated[tuple[Unplaced, ...], Field(max_length=300)] = ()
    #: None where the build has no front; it then has no arrow that needs one.
    front: Front | None = None
    fits: Annotated[tuple[Fit, ...], Field(max_length=200)]
    cables: Annotated[tuple[Cable, ...], Field(max_length=300)]
    assembly: Annotated[tuple[AssemblyStep, ...], Field(max_length=100)]
    shopping_note: Text | None = None
    shopping: Annotated[tuple[ShoppingItem, ...], Field(max_length=300)]
    print_settings: Annotated[tuple[Setting, ...], Field(max_length=50)]
    print_note: Text | None = None
    prints: Annotated[tuple[PrintItem, ...], Field(max_length=300)]
    making_note: Text | None = None
    #: The parts cut or bent from metal.
    making: Annotated[tuple[MakeItem, ...], Field(max_length=300)] = ()
    wiring_note: Text | None = None
    wiring_warning: Text | None = None
    wiring_rule_warnings: Annotated[tuple[RuleWarning, ...], Field(max_length=100)] = ()
    #: The nets that feed something, each checked with a meter before any power.
    power_nets: Annotated[tuple[PowerNet, ...], Field(max_length=50)] = ()
    #: What is known of how the battery is joined to the robot. None where the design has no
    #: battery, or has cells that lie in a holder; in any other guide with a battery, none is a
    #: question.
    battery_plug: BatteryPlug | None = None
    #: The lines that battery power reaches and that no check with the meter covers, by the names
    #: the guide has for them.
    unmeasured: Annotated[tuple[Line, ...], Field(max_length=50)] = ()
    #: The parts with a danger in how they are powered that the design's wiring list leaves out.
    unwired: Annotated[tuple[Id, ...], Field(max_length=50)] = ()
    #: The sides of the wiring that a part number of the wiring itself ties to their part. For any
    #: other side nothing shows that it is that part, so it waits: to be left out here is to wait.
    tied_by_number: Annotated[tuple[Line, ...], Field(max_length=400)] = ()
    #: What the design calls the parts of the list before the first joint, where the guide's own
    #: name for one does not say which it is.
    called: Annotated[tuple[Called, ...], Field(max_length=300)] = ()
    #: How the wires are joined; none where the design does not record it.
    joints: Literal["plugged", "soldered"] | None = None
    rails: Annotated[tuple[Rail, ...], Field(max_length=50)]
    wiring: Annotated[tuple[WiringStep, ...], Field(max_length=100)]
    #: Before the first joint: the parts laid out, and the person who looks at each of them.
    wiring_first: DoList | None = None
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

    @model_validator(mode="after")
    def _of_its_version(self) -> Self:
        if self.schema_ == FIRST_SCHEMA:
            newer = sorted(_newer(self))
            if newer:
                msg = f"a guide of the first version has no {', '.join(newer)}"
                raise ValueError(msg)
        elif self.run is None:
            msg = "a guide says how its run ended"
            raise ValueError(msg)
        elif (self.run.state == "finished_with_open_points") != bool(self.open_points) and (
            self.run.state != "unfinished"
        ):
            msg = "a finished run says that it has open points exactly where the guide lists some"
            raise ValueError(msg)
        return self


#: The fields the second version added. A guide that used one and called itself of the first
#: version would escape the rules that came with it.
_ADDED = frozenset(
    {
        "battery_plug",
        "before",
        "blocked",
        "breaks",
        "called",
        "can_give",
        "found_after",
        "items",
        "joints",
        "making",
        "making_note",
        "missing",
        "open_points",
        "power",
        "power_nets",
        "rule_warnings",
        "remarks",
        "run",
        "safety",
        "sized",
        "stops",
        "tip",
        "unmeasured",
        "unplaced",
        "unshown",
        "unsure",
        "unwired",
        "wiring_first",
        "wiring_rule_warnings",
        "wording",
    }
)


def _newer(held: object) -> set[str]:
    """What of the second version is used anywhere in ``held``."""
    if isinstance(held, tuple):
        return set().union(*(_newer(one) for one in held))
    if isinstance(held, ArrangedAfter):
        return {"part arranged after the run"}
    if isinstance(held, WrittenByCode):
        return {"text written by code"}
    if isinstance(held, AdjustedAfter):
        return {"part moved after the run"}
    if isinstance(held, FittedAfter):
        return {"part fitted after the run"}
    if not isinstance(held, BaseModel):
        return set()
    if isinstance(held, Part | Unplaced | Given) and held.count is None:
        return {"count that is not recorded"}
    found = {name for name in _ADDED & held.model_fields_set if getattr(held, name)}
    if isinstance(held, Part) and held.role == "made":
        found.add("made part")
    return found.union(*(_newer(getattr(held, name)) for name in type(held).model_fields))
