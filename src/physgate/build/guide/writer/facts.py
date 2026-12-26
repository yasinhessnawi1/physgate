"""What was collected of a run: closed records, each with the place it was read from.

A number is a value with its unit. A thing the run did not record is absent, and where that
matters it is a :class:`Gap`, which says so in words: nothing here is filled in or guessed.
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from physgate.build.guide.schema import RunStatus, SafetyCategory, WireColour


class _Held(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)


class Line(_Held):
    """A line of a file, counted from 1."""

    value: Annotated[int, Field(ge=1)]
    unit: Literal["line"]


class Place(_Held):
    """Where a fact was read: the file, its digest, and the line where the fact has one."""

    file: str
    line: Line | None
    sha256: str


class Pieces(_Held):
    """How many of a thing there are."""

    value: Annotated[int, Field(ge=0)]
    unit: Literal["piece"]


def pieces(value: int) -> Pieces:
    """``value`` pieces."""
    return Pieces(value=value, unit="piece")


class Figure(_Held):
    """A figure with the unit the run wrote it in."""

    value: float | int
    unit: str


class Gap(_Held):
    """Something the run did not record, records in two ways, or holds and cannot be read."""

    kind: Literal["not_recorded", "conflict", "unreadable"]
    about: str
    text: str
    places: tuple[Place, ...] = ()


# -- wiring --------------------------------------------------------------------------------------


class WiredPart(_Held):
    """One component of a netlist."""

    ref: str
    value: str | None
    description: str | None
    #: Its value as the netlist has it, which is judged and shown as a name in quotes alone.
    whole: str | None = None
    part_number: str | None
    maker: str | None
    #: Its symbol, as ``library:part``: a schematic's own library says what kind of thing it is.
    symbol: str | None
    place: Place


class WiredPin(_Held):
    """One pin a net joins."""

    ref: str
    pin: str
    #: The name the symbol gives the pin, without what KiCad adds to it.
    label: str | None
    #: The wire's colour, where the pin's own name states one.
    colour: WireColour | None
    #: What the symbol says the pin does, as KiCad words it (``power_in``, ``output``).
    kind: str | None
    place: Place


class WiredNet(_Held):
    """One net, and what it asks of a builder.

    A net of two pins is one wire. One of more is a wire from each pin to a joint they share,
    and the netlist does not say how that joint is made. One of a single pin joins nothing.
    """

    name: str
    form: Literal["wire", "joint", "open"]
    pins: tuple[WiredPin, ...]
    #: Whether a pin on it takes or gives power, and it is no return.
    feeds: bool
    #: The voltage the net's own name states.
    volts: Figure | None
    place: Place


class Wiring(_Held):
    """One netlist, read whole."""

    parts: tuple[WiredPart, ...]
    nets: tuple[WiredNet, ...]
    place: Place


# -- parts ---------------------------------------------------------------------------------------


class Offer(_Held):
    """One candidate of a find record: the session's own research, never a supplier's quote."""

    node: str
    part: str
    #: None where the record gives a price that is none.
    price: Figure | None
    availability: str
    #: Where the session says it read the facts, in its own words.
    said_source: str
    #: The page those words start with, where they start with one.
    page: str | None
    read_on: str
    ratings: dict[str, Figure]
    place: Place


def stated(offers: tuple[Offer, ...]) -> dict[str, tuple[Figure, ...]]:
    """What the records state of a part, by the rating's name: each figure that differs."""
    held: dict[str, tuple[Figure, ...]] = {}
    for offer in offers:
        for name, one in offer.ratings.items():
            if one not in held.get(name, ()):
                held[name] = (*held.get(name, ()), one)
    return held


class Judged(_Held):
    """What a part is to the table of safety warnings, and what that was read from."""

    #: None where no rule of the reader knows the part: the guide then says so.
    category: SafetyCategory | None
    rating: Figure | None = None
    #: What its sources say the rating is, where they disagree: none of it is stated then.
    over: tuple[Figure, ...] = ()
    #: The most direct current a fuse can cut off, and what a battery gives when its lines touch.
    breaks: Figure | None = None
    can_give: Figure | None = None
    #: The nets a polarised capacitor's plus and minus legs go to.
    plus: str | None = None
    minus: str | None = None
    why: str


class WiredJudged(_Held):
    """One component of the wiring, judged whether or not a find record names it."""

    ref: str
    #: The part number of its find record; none where no record names it.
    part_number: str | None
    safety: Judged
    place: Place


class ShoppingFact(_Held):
    """One part number, however many find records name it and however they spell its maker."""

    part_number: str
    #: Every maker its records name, each once; more than one only where they are not the same.
    makers: Annotated[tuple[str, ...], Field(min_length=1)]
    #: ``wired``: the netlist names it. ``counted``: its record says how many are needed.
    #: ``first``: its record lists it first and nothing says which was chosen. ``other``: an
    #: alternative or a companion of another; the record does not say which.
    standing: Literal["wired", "counted", "first", "other"]
    count: Pieces | None
    refs: tuple[str, ...]
    #: The made pieces its records are about, for a material they are made of.
    material_of: tuple[str, ...]
    offers: tuple[Offer, ...]
    safety: Judged


class Export(_Held):
    """A file the run made of a piece, and its bytes as its record names them."""

    file: str
    sha256: str


class MadePiece(_Held):
    """A piece the run made files of, from the record its geometry was measured in."""

    name: str
    geometry_hash: str
    exports: tuple[Export, ...]
    #: ``printed`` where its find record buys filament, ``made`` where it quotes the piece's own
    #: file; none where neither says.
    how: Literal["printed", "made"] | None
    #: The find record's offers to make it, and the material it names beside them.
    quotes: tuple[Offer, ...]
    place: Place


class PlacedRow(_Held):
    """One row of a table of the run that names a made piece by its geometry's own digest."""

    piece: str
    cells: dict[str, str]
    place: Place


class Collected(_Held):
    """Everything read of one run."""

    commit: str
    status: RunStatus
    log: Place
    #: What the log leaves open in the design: a title, a sentence and its line.
    open_points: tuple[OpenPointFact, ...]
    wiring: tuple[Wiring, ...]
    #: Every component of the wiring as the table of warnings sees it.
    components: tuple[WiredJudged, ...]
    shopping: tuple[ShoppingFact, ...]
    made: tuple[MadePiece, ...]
    placed: tuple[PlacedRow, ...]
    gaps: tuple[Gap, ...]


class OpenPointFact(_Held):
    """One open point of the design, and the line of the log it is read from."""

    title: str
    text: str
    place: Place


Collected.model_rebuild()
