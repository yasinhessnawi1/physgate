"""The bought parts this program knows, by maker and part number.

Each entry says what a part is called, how it is drawn, its safety category, what is printed at its
pins, and its sizes, every one with where it was read: a maker's or a shop's page, a standard, or
the run itself (a rating or the words of its find record, or a constant of one of its files). A
size of the run's is read each time from the run at hand. Where one is not there the part has no
picture, and the app says so: no size is filled in.

A part that is not here is shown by a plain shape that says there is no picture of it.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Annotated, Literal

from pydantic import Field, model_validator

from physgate.build.guide.schema import (
    DRAWN_SIZES,
    Drawing,
    Drawn,
    FromMaker,
    FromRun,
    RatedPower,
    Resistance,
    SafetyCategory,
    Solid,
    Source,
    Supply,
)
from physgate.build.guide.solids import Shapes
from physgate.build.guide.writer import safety
from physgate.build.guide.writer.facts import Figure, Judged, ShoppingFact, _Held, stated
from physgate.build.guide.writer.literals import Literals
from physgate.build.guide.writer.spaces import At, length, space_of
from physgate.build.guide.writer.work import Work, WorkError

# -- where a size was read -----------------------------------------------------------------------


class Page(_Held):
    """A maker's or a shop's page. ``sheet`` is the maker's own drawing or datasheet."""

    kind: Literal["page"] = "page"
    title: str
    url: str
    sheet: bool = False

    def source(self) -> FromMaker:
        """The page as the guide names it."""
        return FromMaker(kind="maker", title=self.title, url=self.url)


class Standard(_Held):
    """A public standard that fixes the size."""

    kind: Literal["standard"] = "standard"
    name: str


class Rating(_Held):
    """A rating of the part's own find record, in millimetres."""

    kind: Literal["rating"] = "rating"
    name: str


class Words(_Held):
    """The words of the part's own find record that state the size."""

    kind: Literal["words"] = "words"
    text: str


class InRun(_Held):
    """A constant of one of the run's files, in millimetres; less another, where one is named."""

    kind: Literal["constant"] = "constant"
    file: str
    name: str
    #: The way to the number in it, where it is a list: a row by the words it starts with, an
    #: entry by its place, counted from 0.
    path: tuple[str | int, ...] = ()
    less: InRun | None = None


SizeSource = Annotated[Page | Standard | Rating | Words | InRun, Field(discriminator="kind")]


class Size(_Held):
    """One size: its number, or where in the run it is read, always with its source."""

    #: None where the run at hand says it.
    value: float | None
    unit: Literal["mm"] = "mm"
    source: SizeSource
    #: What the number read is multiplied by: a half, for a radius read as a diameter.
    times: float = 1.0

    @model_validator(mode="after")
    def _said_once(self) -> Size:
        read = isinstance(self.source, Rating | InRun)
        if read != (self.value is None):
            msg = "a size is read from the run, or it is a number with the source that states it"
            raise ValueError(msg)
        return self


# -- a part --------------------------------------------------------------------------------------


class Mount(_Held):
    """A hole of the part for a screw: where its middle is, and the way it goes."""

    at: At
    way: At


class Mates(_Held):
    """What the pieces made for a part are joined to: its screw holes, its shaft and two faces.

    All in the part's own frame, where its maker's drawing or model has them. They place the part
    where a run records its neighbours and not itself (:mod:`.mates`).
    """

    #: The digest of the maker's model they were measured on: a run that names it means this part.
    model: str
    page: Page
    #: The one way the holes and the shaft go.
    way: At
    holes: Annotated[tuple[At, ...], Field(min_length=1)]
    #: The least and the most a hole measures across whose screw goes into them.
    least: float
    most: float
    #: A point the shaft's axis goes through, and its radius.
    shaft: At
    shaft_radius: float
    #: How far along its way each of the two faces lies.
    faces: tuple[float, float]


class Entry(_Held):
    """One known part."""

    name: str
    role: Literal["bought", "fastener"] = "bought"
    category: SafetyCategory
    drawing: Drawing | None = None
    sizes: dict[str, Size] = {}
    #: Where the drawing's own fixed sizes were read; none for a general drawing of its kind.
    page: Page | None = None
    #: A thing to get that is no part with a place: its picture.
    supply: Supply | None = None
    #: What a run means by the part's middle and its size, where that is not all of its space.
    body: tuple[At, At] | None = None
    #: The same where the first of its shapes is the part, and the rest are its leads.
    leads: bool = False
    mounts: tuple[Mount, ...] = ()
    #: What says where it stands when the run does not.
    mates: Mates | None = None
    #: Where its own wires or its plug leave it, and which way.
    leaves: Mount | None = None
    #: What is printed at a pin, by the name the schematic gives the pin.
    pins: dict[str, str] = {}

    @model_validator(mode="after")
    def _whole(self) -> Entry:
        if (self.drawing is None) == (self.supply is None):
            msg = "a known part has one picture: a drawing, or a supply"
            raise ValueError(msg)
        wanted = () if self.drawing is None else DRAWN_SIZES.get(self.drawing, ())
        if sorted(self.sizes) != sorted(wanted):
            msg = f"the picture {self.drawing} is drawn to {', '.join(wanted) or 'no size'}"
            raise ValueError(msg)
        return self


class Shown(_Held):
    """A part as the guide shows it, made from its entry and the run at hand."""

    name: str
    role: Literal["bought", "fastener"]
    safety: Judged
    #: Neither where the part is not known, or the run does not say a size of it.
    drawn: Drawn | None
    shape: tuple[Solid, ...]
    supply: Supply | None
    source: Source
    #: Each size with its number and where it was read.
    sizes: dict[str, Size]
    #: Why it has no picture.
    lacks: str | None
    entry: Entry | None


#: Files a run of this harness states its sizes in.
_PARTS = "modules/mechanical/params.py"
_HEAD = "modules/mechanical/head_params.py"


def _pololu(number: str, title: str) -> Page:
    return Page(title=title, url=f"https://www.pololu.com/product/{number}")


def _said(value: float, words: str) -> Size:
    return Size(value=value, source=Words(text=words))


def _rated(name: str, times: float = 1.0) -> Size:
    return Size(value=None, source=Rating(name=name), times=times)


def _on(page: Page, **sizes: float) -> dict[str, Size]:
    return {name: Size(value=value, source=page) for name, value in sizes.items()}


def _by(standard: str, **sizes: float) -> dict[str, Size]:
    return {
        name: Size(value=value, source=Standard(name=standard)) for name, value in sizes.items()
    }


def _constant(name: str, less: str | None = None, times: float = 1.0) -> Size:
    file = _HEAD
    source = InRun(file=file, name=name, less=None if less is None else InRun(file=file, name=less))
    return Size(value=None, source=source, times=times)


def _holes(points: tuple[At, ...], way: At) -> tuple[Mount, ...]:
    return tuple(Mount(at=at, way=way) for at in points)


_X: At = (1.0, 0.0, 0.0)
_Z: At = (0.0, 0.0, 1.0)
_SHARP = Entry(
    name="Distance sensor, Sharp GP2Y0A21YK0F",
    category="none",
    drawing="sharp_ir_sensor",
    page=Page(
        title="Sharp GP2Y0A21YK0F datasheet",
        url="https://www.pololu.com/file/0J85/gp2y0a21yk0f.pdf",
        sheet=True,
    ),
    body=((6.75, 0.0, -2.95), (13.5, 44.5, 18.9)),
    mounts=_holes(((0.75, 18.5, 0.0), (0.75, -18.5, 0.0)), _X),
    leaves=Mount(at=(7.1, 0.0, -12.4), way=(0.0, 0.0, -1.0)),
    # The colours of the cable that is sold for it.
    pins={"Vcc": "red wire", "GND": "black wire", "Vo": "white wire"},
)
_CABLE = Entry(name="Sensor cable, 3 wires, 30 cm", category="none", supply="sensor_cable")
_FILAMENT = Entry(name="PLA filament, 1.75 mm, 1 kg", category="none", supply="filament")
_XT60_SHEET = Page(
    title="AMASS XT60-F sheet",
    url="https://mrsdprojects.ri.cmu.edu/2025teamb/wp-content/uploads/sites/84/2025/05/xt60.pdf",
    sheet=True,
)


def _xt60(name: str, drawing: Drawing) -> Entry:
    return Entry(name=name, category="none", drawing=drawing, page=_XT60_SHEET)


#: The maker's own endings: F is the half with two holes and M the half with two pins, and an H
#: before it says that a cover comes with it.
_XT60: Mapping[str, Entry] = {
    "XT60-F": _xt60("XT60 plug with two holes", "xt60_holes"),
    "XT60H-F": _xt60("XT60 plug with two holes and a cover", "xt60_holes"),
    "XT60-M": _xt60("XT60 plug with two pins", "xt60_socket"),
    "XT60H-M": _xt60("XT60 plug with two pins and a cover", "xt60_socket"),
}
_BALBOA = Page(
    title="Balboa 32U4 control board, dimensions",
    url="https://www.pololu.com/file/0J1264/balboa-32u4-control-board-dimensions.pdf",
    sheet=True,
)
_KIT = Page(
    title="Balboa 32U4 balancing robot kit, dimensions",
    url="https://www.pololu.com/file/0J1283/balboa-32u4-balancing-robot-kit-dimensions.pdf",
    sheet=True,
)
_GEARMOTOR = Entry(
    name="Gearmotor with encoder, Pololu 4864",
    category="motor",
    drawing="gearmotor_25d",
    page=Page(
        title="Pololu 25D gearmotor datasheet",
        url="https://www.pololu.com/file/0J1829/pololu-25d-metal-gearmotors-rev-2-0.pdf",
        sheet=True,
    ),
    # Its name gives the gearbox and motor as 25 mm across and 67 mm long, without the shaft.
    body=((0.0, 0.0, -33.5), (25.0, 25.0, 67.0)),
    mounts=_holes(((8.5, 0.0, 0.0), (-8.5, 0.0, 0.0)), _Z),
    leaves=Mount(at=(18.4, 0.0, -56.0), way=_X),
    pins={
        "M1_red": "red wire",
        "M2_black": "black wire",
        "GND_green": "green wire",
        "VCC_blue": "blue wire",
        "A_yellow": "yellow wire",
        "B_white": "white wire",
    },
)
_ARDUINO = Entry(
    name="Arduino Micro",
    category="none",
    drawing="arduino_micro",
    page=Page(title="Arduino Micro", url="https://docs.arduino.cc/hardware/micro/"),
    pins={
        **{f"D{n}": str(n) for n in range(4, 14)},
        "D0/RX": "RX",
        "D1/TX": "TX",
        "D2/SDA": "2",
        "D3/SCL": "3",
        "+5V": "5V",
        "VIN": "VI",
        "AREF": "REF",
        "RESET": "RST",
        "RXLED/SS": "SS",
        "MOSI": "MO",
        "MISO": "MI",
        "SCK": "SCK",
    },
)


def _resistor(name: str) -> Entry:
    return Entry(name=name, category="none", drawing="resistor")


def _capacitor(name: str, across: float, tall: float, words: str) -> Entry:
    sizes = {"radius": _said(across / 2, words), "length": _said(tall, words)}
    return Entry(name=name, category="polarised_capacitor", drawing="capacitor", sizes=sizes)


def _fuse(name: str, across: float, long: float, words: str, *, leads: bool = False) -> Entry:
    return Entry(
        name=name,
        category="fuse",
        drawing="pigtail_fuse" if leads else "cartridge_fuse",
        sizes={"radius": _said(across / 2, words), "length": _said(long, words)},
    )


def _screw(name: str, drawing: Drawing) -> Entry:
    long = {"length": _rated("length")}
    return Entry(name=name, role="fastener", category="none", drawing=drawing, sizes=long)


_LOCK_NUT = Entry(
    name="Lock nut M3",
    role="fastener",
    category="none",
    drawing="lock_nut",
    sizes=_by("DIN 985, M3", across_flats=5.5, height=4.0),
)
_GEAR = Entry(
    name="Miter gear, module 1, 20 teeth",
    category="none",
    drawing="miter_gear_20",
    # The run has the gear bored and its hub shortened, so its sizes are the run's own.
    sizes={
        "bore": _rated("bore"),
        "outer_radius": Size(
            value=10.7071,
            source=Standard(name="tip of 20 teeth of module 1, one module high, on a 45° cone"),
        ),
        "hub_radius": _constant("MITER_HUB_D", times=0.5),
        "hub_length": _constant("MITER_HUB_L"),
        "length": _constant("MITER_MOUNT", "MITER_TEETH_FROM_APEX"),
    },
)
_AA = _pololu("1003", "Rechargeable NiMH AA battery")
_HARDCASE = Page(
    title="Gens Ace 2200 mAh 2S 60C hard case, shop page",
    url="https://ozrc.com.au/products/gens-ace-2200mah-2s-60c-g-tech-hardcase-lipo-xt60-gea222s60x76gt",
)
_CLIP = Page(title="Littelfuse 01220083Z", url="https://www.datasheets.com/littelfuse/01220083z")
_STARLOCK = Page(
    title="Starlock push-on fastener for a 3 mm shaft",
    url="https://www.efc-intl.com/item/shaft---bolt-retainers/starlock-round-uncapped-metric-push-on-fasteners/11f6490",
)

#: Every known part, by the start of its maker's name in small letters, and its number.
CATALOGUE: Mapping[tuple[str, str], Entry] = {
    # -- boards and electric parts
    ("pololu", "4864"): _GEARMOTOR,
    ("arduino", "A000053"): _ARDUINO,
    ("pololu", "713"): Entry(
        name="Motor driver, Pololu 713",
        category="none",
        drawing="tb6612_carrier",
        page=_pololu("713", "TB6612FNG dual motor driver carrier"),
    ),
    ("adafruit", "3886"): Entry(
        name="Tilt sensor, MPU-6050 board",
        category="none",
        drawing="mpu6050_board",
        page=Page(
            title="Adafruit MPU-6050 board 3886", url="https://www.adafruit.com/product/3886"
        ),
    ),
    ("pololu", "2811"): Entry(
        name="Power switch, Pololu 2811",
        category="none",
        drawing="slide_switch_board",
        page=_pololu("2811", "Mini MOSFET slide switch"),
    ),
    ("sharp", "GP2Y0A21YK0F"): _SHARP,
    ("pololu", "117"): _CABLE,
    ("pololu", "1798"): _CABLE.model_copy(
        update={"name": "Sensor cable, 3 wires with single sockets, 30 cm"}
    ),
    ("jst", "S3B-PH-K-S"): Entry(
        name="JST PH socket for a board, 3 pins",
        category="none",
        drawing="ph_header_3",
        page=Page(
            title="JST PH connector sheet",
            url="https://cdn.sparkfun.com/assets/0/e/f/7/2/ePH.pdf",
            sheet=True,
        ),
    ),
    ("gens ace", "GEA222S60X6GT"): Entry(
        name="Battery, LiPo 2S 2200 mAh",
        category="lithium_battery",
        drawing="lipo_2s_xt60",
        leads=True,
        sizes={
            name: Size(
                value=None,
                source=InRun(file=_PARTS, name="PURCHASED", path=("battery pack", 3, at)),
            )
            for at, name in enumerate(("width", "length", "height"))
        },
        pins={"+": "red wire", "-": "black wire"},
    ),
    ("gens ace", "GEA222S60X76GT"): Entry(
        name="Battery, LiPo 2S 2200 mAh, hard case",
        category="lithium_battery",
        drawing="lipo_2s_xt60",
        leads=True,
        sizes=_on(_HARDCASE, width=31.8, length=92.8, height=17.6),
        pins={"+": "red wire", "-": "black wire"},
    ),
    **{
        (maker, number): entry
        for maker in ("amass", "changzhou amass")
        for number, entry in _XT60.items()
    },
    ("sparkfun", "PRT-10474"): _xt60(
        "Pair of XT60 plugs, one with two pins and one with two holes (the one with pins is shown)",
        "xt60_socket",
    ),
    ("vishay dale", "CMF5510K000BEEB"): _resistor("Resistor, 10 kΩ, 0.1 %"),
    ("vishay dale", "CMF5520K000BEEB"): _resistor("Resistor, 20 kΩ, 0.1 %"),
    ("yageo", "MFP-25BRD52-10K"): _resistor("Resistor, 10 kΩ, 0.1 %"),
    ("yageo", "MFP-25BRD52-20K"): _resistor("Resistor, 20 kΩ, 0.1 %"),
    ("nichicon", "UVR1C331MPD"): _capacitor("Capacitor, 330 µF 16 V", 8, 11.5, "8 x 11.5 mm"),
    ("nichicon", "UVZ1C331MPD"): _capacitor("Capacitor, 330 µF 16 V", 8, 11.5, "8 x 11.5 mm"),
    ("vishay", "MAL201356479E3"): _capacitor("Capacitor, 47 µF 25 V", 8.2, 11, "8.2 x 11 mm"),
    ("optifuse", "TCC-1.5A"): _fuse("Fuse, 1.5 A, 5 × 20 mm", 5, 20, "5x20 mm"),
    ("optifuse", "TSC-1.5A"): _fuse("Fuse, 1.5 A, 5 × 20 mm, glass", 5, 20, "5x20 mm"),
    ("bel fuse", "0603C3500-33"): _fuse("Fuse, 3.5 A, 6.3 × 32 mm", 6.3, 32, "6.3 x 32 mm"),
    ("bel fuse", "0658R3500-41"): _fuse(
        "Fuse with leads, 3.5 A, 5 × 15 mm", 5, 15, "5 x 15 mm", leads=True
    ),
    ("littelfuse", "01220083Z"): Entry(
        name="Clip for a 6.3 mm fuse",
        category="none",
        drawing="fuse_clip",
        sizes=_on(_CLIP, length=7.11, width=7.87, height=10.67),
    ),
    ("pololu", "3075"): Entry(
        name="Small gearmotor 100:1, Pololu 3075",
        category="motor",
        drawing="micro_gearmotor",
        page=Page(
            title="Pololu micro metal gearmotors, dimensions",
            url="https://www.pololu.com/file/0J949/micro-metal-gearmotors-dimensions.pdf",
            sheet=True,
        ),
    ),
    ("pololu", "3576"): Entry(
        name="Balboa 32U4 control board",
        category="none",
        drawing="balboa_board",
        page=_BALBOA,
    ),
    ("pololu", "3575"): Entry(
        name="Balboa 32U4 balancing robot kit",
        category="none",
        drawing="balboa_kit",
        page=_KIT,
        # Read off the maker's model: six holes in each side rail along the axle, an output shaft
        # out of each side, and the rails' outer faces.
        mates=Mates(
            model="9208f9d329b3955eb317685ea1291f30b9ce10dbd82388ea1d5f1bad9b6726e1",
            page=_KIT,
            way=_X,
            holes=tuple((0.0, y, -9.7) for y in (5.0, 12.5, 20.0, 27.5, 35.0, 42.5)),
            least=2.9,
            most=3.6,
            shaft=(0.0, -19.86, -9.68),
            shaft_radius=1.5,
            faces=(-41.0, 41.0),
        ),
    ),
    ("pololu", "1402"): Entry(
        name="Snap-action switch with a 16.7 mm lever",
        category="none",
        drawing="lever_switch",
        page=_pololu("1402", "Snap-action switch with 16.7 mm lever"),
        body=((0.0, 5.1, 0.0), (20.0, 10.2, 6.4)),
        mounts=_holes(((-4.75, 2.5, 0.0), (4.75, 2.5, 0.0)), _Z),
        leaves=Mount(at=(0.7, -3.9, 0.0), way=(0.0, -1.0, 0.0)),
        pins={"COM": "C", "NO": "NO", "NC": "NC"},
    ),
    ("raspberry pi", "SC0872"): Entry(
        name="Raspberry Pi Camera Module 3",
        category="none",
        drawing="camera_module_3",
        page=Page(
            title="Raspberry Pi Camera Module 3 product brief",
            url="https://datasheets.raspberrypi.com/camera/camera-module-3-product-brief.pdf",
            sheet=True,
        ),
        # Its maker gives 25 × 24 × 11.5 mm; the depth is taken from the board's back, which lies
        # against what it is screwed to.
        body=((0.0, 0.0, 5.75), (25.0, 24.0, 11.5)),
        mounts=_holes(
            ((-10.5, -9.93, 0.56), (10.5, -9.93, 0.56), (-10.5, 2.57, 0.56), (10.5, 2.57, 0.56)),
            _Z,
        ),
        leaves=Mount(at=(0.0, 11.9, -1.6), way=(0.0, 1.0, 0.0)),
    ),
    ("generic (pololu", "1003"): Entry(
        name="AA battery, rechargeable NiMH",
        category="battery",
        drawing="round_cell",
        sizes=_on(_AA, radius=7.0, length=50.0),
    ),
    # -- mechanical parts
    ("polymax", "70X3N70"): Entry(
        name="Tyre, O-ring 70 × 3 mm",
        category="none",
        drawing="o_ring",
        sizes={
            "ring_radius": _said(36.5, "70 mm ID x 3 mm section"),
            "section_radius": _said(1.5, "70 mm ID x 3 mm section"),
        },
    ),
    ("khk", "SM1-20"): _GEAR,
    ("generic (model", "M1-20T-1to1"): _GEAR,
    ("misumi", "SCS3"): Entry(
        name="Shaft collar, 3 mm",
        category="none",
        drawing="shaft_collar",
        sizes={
            "bore": _rated("bore"),
            "outer": _rated("outer_diameter"),
            "height": _rated("width"),
        },
    ),
    ("generic (fastener", "PUSH-ON-3MM"): Entry(
        name="Push-on ring, 3 mm",
        role="fastener",
        category="none",
        drawing="push_on_ring",
        sizes={
            "bore": _rated("shaft_diameter"),
            "height": _rated("thickness"),
            **_on(_STARLOCK, outer=9.7),
        },
    ),
    ("xometry", "tilt_shaft-17-4PH-H1025"): Entry(
        name="Shaft, 3 × 45 mm, with one flat",
        category="cut_metal",
        drawing="shaft_with_flat",
        sizes={
            "radius": _rated("diameter", 0.5),
            "length": _rated("length"),
            "across_flat": _said(2.5, "ground 2.5 mm across"),
        },
    ),
    ("keystone", "24310"): Entry(
        name="Spacer M2 × 10 mm, six sides",
        role="fastener",
        category="none",
        drawing="hex_standoff",
        sizes={
            "across_flats": _rated("across_flats"),
            "bore": _rated("thread"),
            "length": _rated("length"),
        },
    ),
    ("3m", "5490"): Entry(
        name="PTFE tape, as 8 × 8 mm pads",
        category="none",
        drawing="foam_tape",
        sizes={
            "width": _said(8, "8 x 8 mm pads"),
            "length": _said(8, "8 x 8 mm pads"),
            "height": _said(1, "to 1.0 mm total"),
        },
    ),
    ("accu", "HNN-M3-A2"): _LOCK_NUT,
    ("mcmaster-carr", "93625A100"): _LOCK_NUT,
    ("accu", "SSB-M3-6-A2"): _screw("Short screw M3 × 6, round head", "screw_button"),
    ("accu", "SSC-M3-16-A2"): _screw("Long screw M3 × 16, hex socket", "screw_socket"),
    ("accu", "SSCP-M3-10-45H"): _screw("Set screw M3 × 10", "screw_set"),
    ("accu", "SSCS-M3-10-A2"): _screw("Screw M3 × 10, hex socket", "screw_socket"),
    ("accu", "SSCS-M2-6-A2"): _screw("Screw M2 × 6, hex socket", "screw_socket_m2"),
    ("polymaker", "PA02001"): _FILAMENT,
    ("esun", "PLA+175B1"): _FILAMENT,
}
#: The metal a workshop makes a piece from: no part of its own number, known by its words.
METAL_SHEET = Entry(name="Aluminium sheet", category="cut_metal", supply="metal_sheet")
_SHEET = re.compile(r"\baluminiu?m sheet\b", re.IGNORECASE)


def entry_of(maker: str, number: str) -> Entry | None:
    """The known part of this number, where its maker is the one the number is known of."""
    said = safety.plain(maker).casefold()
    return next(
        (one for (by, known), one in CATALOGUE.items() if known == number and said.startswith(by)),
        None,
    )


#: What the find records of a part say, by the rating's name: each figure that differs.
Ratings = Mapping[str, tuple[Figure, ...]]

#: The largest size the guide's own layout holds.
MOST_SIZE_MM = 5000.0


class SizeError(ValueError):
    """The run at hand does not say a size: which, and why."""


def _entry_at(held: object, step: str | int) -> object:
    if not isinstance(held, tuple):
        return None
    if isinstance(step, str):
        rows = [one for one in held if isinstance(one, tuple) and one and one[0] == step]
        return rows[0] if len(rows) == 1 else None
    return held[step] if 0 <= step < len(held) else None


def _constant_of(work: Work, source: InRun) -> float:
    try:
        held = Literals(work.read(source.file), source.file, work).value(source.name)
    except WorkError as exc:
        raise SizeError(str(exc)) from exc
    value = None if held is None else held.value
    for step in source.path:
        value = _entry_at(value, step)
    if isinstance(value, bool) or not isinstance(value, int | float):
        msg = f"{source.file} states no number {source.name}"
        raise SizeError(msg)
    return value - (0 if source.less is None else _constant_of(work, source.less))


def size_of(size: Size, work: Work, text: str = "", ratings: Ratings | None = None) -> float:
    """The number of ``size`` in this run.

    Raises:
        SizeError: the run at hand does not say it, or says no size.
    """
    match size.source:
        case Rating(name=name):
            rated = _one_figure(ratings, name)
            if rated is None or rated.unit != "mm":
                msg = f"its find record gives no {name} in millimetres"
                raise SizeError(msg)
            value: float = rated.value
        case InRun() as source:
            value = _constant_of(work, source)
        case Words(text=words):
            wanted = safety.plain(words).casefold()
            # The same words with another number are another size of the same thing.
            like = re.sub(r"\d+(?:\\\.\d+)?", lambda _: r"\d+(?:[.]\d+)?", re.escape(wanted))
            said = [
                set(re.findall(rf"(?<![\d.]){like}", safety.plain(one).casefold()))
                for one in text.splitlines()
            ]
            if not any(wanted in one for one in said):
                msg = f"its find record does not say {words}"
                raise SizeError(msg)
            if any(one and wanted not in one for one in said):
                msg = f"its find records say {' and '.join(sorted(set().union(*said)))}"
                raise SizeError(msg)
            value = size.value or 0
        case _:
            value = size.value or 0
    # Compared before it is multiplied: a whole number may be too long to be made a decimal one.
    if not -MOST_SIZE_MM <= value <= MOST_SIZE_MM or not 0 < value * size.times <= MOST_SIZE_MM:
        msg = f"it gives a size that is not between 0 and {MOST_SIZE_MM:g} mm"
        raise SizeError(msg)
    return round(value * size.times, 4)


def _one_figure(ratings: Ratings | None, name: str) -> Figure | None:
    """What every find record of a part says a rating is.

    Raises:
        SizeError: they say two things, and taking the first would draw one that may be wrong.
    """
    said = dict.fromkeys((ratings or {}).get(name, ()))
    if len(said) > 1:
        both = " and ".join(sorted(f"{one.value:g} {one.unit}" for one in said))
        msg = f"its find records give two values of {name}: {both}"
        raise SizeError(msg)
    return next(iter(said), None)


def _ohm(ratings: Ratings) -> Resistance:
    said = _one_figure(ratings, "resistance")
    if said is None or said.unit != "ohm":
        msg = "its find record gives no resistance in ohm"
        raise SizeError(msg)
    return Resistance(value=float(said.value), unit="ohm")


def _power(ratings: Ratings) -> RatedPower | None:
    """What the find records say a resistor may give off, where they say one thing."""
    said = {
        (float(one.value), one.unit)
        for name in ("power", "power_rating", "rated_power")
        for one in ratings.get(name, ())
    }
    if len(said) != 1:
        return None
    ((value, unit),) = said
    return RatedPower(value=value, unit="W") if unit == "W" and value > 0 else None


def drawn_of(
    entry: Entry, work: Work, text: str = "", ratings: Ratings | None = None
) -> tuple[Drawn, tuple[Solid, ...], dict[str, Size]]:
    """The picture of ``entry`` in this run, the space it takes, and its sizes with their source.

    Raises:
        SizeError: the run at hand does not say one of its sizes.
    """
    if entry.drawing is None:
        msg = "it is a supply, which has no size"
        raise SizeError(msg)
    found = {name: size_of(one, work, text, ratings) for name, one in entry.sizes.items()}
    lacks = sorted(set(DRAWN_SIZES.get(entry.drawing, ())) - set(found))
    if lacks:
        msg = f"no size is given for its {', '.join(lacks)}"
        raise SizeError(msg)
    try:
        shape = space_of(entry.drawing, found)
        drawn = Drawn(
            name=entry.drawing,
            sizes={name: length(value) for name, value in found.items()},
            datasheet=None if entry.page is None or not entry.page.sheet else entry.page.source(),
            resistance=_ohm(ratings or {}) if entry.drawing == "resistor" else None,
            power=_power(ratings or {}) if entry.drawing == "resistor" else None,
        )
    except (ValueError, ArithmeticError, LookupError) as exc:
        if isinstance(exc, SizeError):
            raise
        msg = "its sizes do not go together"
        raise SizeError(msg) from exc
    sizes = {
        name: Size(value=found[name], source=one.source)
        if not isinstance(one.source, Rating | InRun)
        else one
        for name, one in entry.sizes.items()
    }
    return drawn, shape, sizes


def _pages(entry: Entry) -> Page | None:
    """The one page every size of the part was read on, where there is one."""
    read = {one.source for one in entry.sizes.values()}
    if not read:
        return entry.page
    only = read.pop() if len(read) == 1 else None
    return only if isinstance(only, Page) else None


def judged(entry: Entry | None, found: Judged) -> Judged:
    """What the part is to the table of warnings: the stronger of what is known and was read."""
    if entry is None or found.category == entry.category:
        return found
    worst = safety.worst(one for one in (entry.category, found.category) if one is not None)
    if worst == found.category:
        return found
    why = "its part number is known" + ("" if found.category is None else f"; {found.why}")
    return found.model_copy(update={"category": worst, "why": why})


def shown(fact: ShoppingFact, work: Work) -> Shown:
    """How the guide shows a thing to buy: its picture, or why it has none."""
    offer = fact.offers[0]
    known = {id(one): one for by in fact.makers for one in [entry_of(by, fact.part_number)]}
    # Where the run names two makers, a picture would settle what the run leaves open.
    entry = next(iter(known.values())) if len(known) == 1 else None
    if entry is None and fact.material_of and _SHEET.search(offer.part):
        entry = METAL_SHEET
    source: Source = FromRun(kind="run", file=offer.place.file)
    drawn: Drawn | None = None
    shape: tuple[Solid, ...] = ()
    sizes: dict[str, Size] = {}
    lacks: str | None = None
    if entry is None:
        lacks = (
            "the part number is not in the catalogue"
            if len(fact.makers) == 1
            else "the run names two makers of it, so its picture is not known"
        )
    elif entry.drawing is not None:
        page = _pages(entry)
        source = source if page is None else page.source()
        words = "\n".join(one.part for one in fact.offers)
        try:
            drawn, shape, sizes = drawn_of(entry, work, words, stated(fact.offers))
        except SizeError as exc:
            lacks = str(exc)
    return Shown(
        name=(safety.head_of(offer.part) or fact.part_number)[:200]
        if entry is None
        else entry.name,
        role="bought" if entry is None else entry.role,
        safety=judged(entry, fact.safety),
        drawn=drawn,
        shape=shape,
        supply=None if entry is None else entry.supply,
        source=source,
        sizes=sizes,
        lacks=lacks,
        entry=entry,
    )


def printed(entry: Entry | None, pin: str, label: str | None) -> str:
    """What a builder reads at a pin: the board's own print, or the schematic's name of it."""
    name = label or pin
    return name if entry is None else entry.pins.get(name, name)


def body_of(entry: Entry | None, shape: tuple[Solid, ...]) -> tuple[At, At]:
    """The middle and the size a run means by the part's."""
    if entry is not None and entry.body is not None:
        return entry.body
    kept = shape[:1] if entry is not None and entry.leads else shape
    low, high = Shapes(kept).bounds
    x, y, z = ((a + b) / 2 for a, b in zip(low, high, strict=True))
    w, d, h = (b - a for a, b in zip(low, high, strict=True))
    if entry is not None and entry.drawing == "shaft_with_flat":
        # A shaft is as wide as it is round: its flat moves neither its middle nor its size.
        y, d = 0.0, w
    return (x, y, z), (w, d, h)
