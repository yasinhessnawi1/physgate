"""What a part is to the table of safety warnings, read from everything its records say of it.

The table of warnings is chosen by category, so a part put in the wrong one goes unwarned. A part
is therefore the **gravest** thing that any of its records says: the words anywhere in its texts,
the voltages its ratings and texts state, its cells, its part number, its schematic symbol.

* A harmless word (a sensor, a socket, a kit) never cancels a grave one. It makes a part harmless
  only where no record says anything grave of it.
* Only an exception of :data:`EXCEPTIONS` lowers what a record says. Each is named and says why.
  It takes away its own words, and the rest of the record is searched as before.
* A battery is a lithium one unless its record says that it is made of something else.
* A part that nothing here knows has no category, and the guide says that no rule covers it.

A rating is stated only where every source of it agrees (:func:`rating_of`).
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Mapping
from typing import NamedTuple

from physgate.build.guide.schema import SafetyCategory
from physgate.build.guide.warnings import GRAVEST, MOST_AC_V, MOST_DC_V
from physgate.build.guide.writer.facts import Figure, Judged, WiredNet, WiredPart

_ASIDE = re.compile(r"\([^()]*\)")
_HEAD = re.compile(r"[,;(]|:\s| for | with | to | in an? ", re.IGNORECASE)


def _words(*any_of: str) -> re.Pattern[str]:
    return re.compile(rf"(?<![A-Za-z0-9])(?:{'|'.join(any_of)})s?(?![A-Za-z0-9])", re.IGNORECASE)


#: What is joined to the mains. A voltage of it is found by :func:`_deadly`.
_MAINS = _words(
    "mains",
    "household (?:current|voltage)",
    "line voltage",
    "wall (?:adapter|plug|socket|outlet|wart)",
    "power outlet",
    "schuko",
    r"IEC(?: ?60320)? ?-?C(?:5|6|7|8|13|14)",
    r"AC ?[-/] ?DC",
    r"AC to DC",
    r"HLK-[A-Z0-9]+",
)
#: The cells named by their size, alone or inside a maker's longer code: 18650, INR18650-30Q.
_CELLS = r"(?:[A-Z]{2,4}-?)?(?:16340|18350|18650|20700|21700|26650|26700|32650|32700)[A-Z]*"
_LITHIUM = _words(
    r"li-?po(?:ly(?:mer)?)?",
    r"li[ -](?:poly(?:mer)?|ion|po|fe|mn|s)(?:po4)?",
    r"li-?ion",
    r"li-?fe-?(?:po4)?",
    "lihv",
    "lfp",
    r"li(?=[ -](?:pack|battery|cell))",
    r"lithium[a-z-]*",
    r"[CB]R(?:1025|12(?:16|20|25)|16(?:16|20|32)|20(?:12|16|25|32)|23(?:20|30|54)|24(?:12|30|50|77)"
    r"|3032)[A-Z]*",
    "CR123A?",
    "power ?bank",
    r"[IN][NCMF]R-?\d{5}[A-Z]*",
    _CELLS,
)
#: What a battery that is no lithium one says it is made of.
_OTHER_CELLS = _words(
    r"ni-? ?mh",
    r"ni-? ?cd",
    r"nickel[ -](?:metal|cadmium|hydride)(?:[ -]hydride)?",
    "alkaline",
    "lead[ -]acid",
    r"zinc[ -](?:air|carbon|chloride)",
    "silver oxide",
    # Alone, these letters name a way to print, and other things too.
    "(?:SLA|AGM)(?= (?:battery|batteries|pack|cell|accumulator))",
)
#: What takes a chemistry back, just before it: a battery that is "not alkaline" says nothing.
_NOT = re.compile(
    r"\b(?:not|non|no|never|without|except|than|instead of|replaces?|unlike)\b[ -](?:\w+ ){0,2}$",
    re.IGNORECASE,
)
#: A pack of lithium cells has 3.7 V for each, which no count of other cells gives.
_LITHIUM_PACKS = frozenset({3.7, 7.4, 11.1, 14.8, 18.5, 22.2})
#: A count of cells in series, or a charge, is said of a battery and of nothing else.
_BATTERY = _words(
    "battery",
    "batteries",
    "cell",
    "accumulator",
    "accu",
    "akku",
    # In capitals and by itself: a sensor has "pull-ups", and they hold no charge.
    r"(?-i:(?<!-)UPS)",
    "uninterruptible",
    r"back-?up (?:power|supply)",
    r"(?:energy|power|rechargeable) (?:pack|bank|station)",
    r"[1-9]\d?S(?:\d+P)?",
    r"\d+(?:[.,]\d+)? ?(?:m?Ah|Wh)",
)
_CHARGE = frozenset({"mAh", "Ah", "Wh", "mA*h", "A*h", "W*h"})
_SUPPLY = _words(
    "power supply",
    "power supplies",
    "bench supply",
    "supply (?:board|brick|module|unit)",
    "power module",
    "charger",
    "charging",
    "adapter",
    "converter",
    "regulator",
    r"DC ?[-/] ?DC",
    "inverter",
    "transformer",
)
_POLARISED = _words("electrolytic", "tantalum", "polari[sz]ed capacitor")
#: A holder's current is what the holder carries, and says nothing of the fuse in it.
_HOLDER = _words(r"fuse ?-?holder", "fuse block", "fuse socket")

#: What each grave word says of a part, wherever in a text it stands.
_GRAVE: tuple[tuple[re.Pattern[str], SafetyCategory], ...] = (
    (_MAINS, "mains"),
    (_LITHIUM, "lithium_battery"),
    (_BATTERY, "battery"),
    (_SUPPLY, "supply"),
    (_POLARISED, "polarised_capacitor"),
    (_words("fuse"), "fuse"),
    (_words("motor", "gearmotor", "servo", "propeller"), "motor"),
)
_CUT_METAL = _words("sheet", "plate")
#: Names of harmless things. One of them says something only where no record says a grave thing.
_HARMLESS = _words(
    "arduino",
    "board",
    "bracket",
    "breakout",
    "bumper",
    "cable",
    "camera",
    "carrier",
    "(?:ceramic|film) capacitor",
    "clip",
    "collar",
    "connector",
    "driver",
    "filament",
    "gear",
    "header",
    "load cell",
    "locknut",
    "module",
    "mount",
    "nut",
    "o-?ring",
    "plug",
    "resistor",
    "ring",
    "screw",
    "sensor",
    "shaft",
    "shifter",
    "socket",
    "standoff",
    "strap",
    "switch",
    "tape",
    "tray",
    "washer",
    "wheel",
    r"metal film \d+ k?ohm",
)


class Exempt(NamedTuple):
    """Words that a grave thing is named by, in a part that is none; and why they are believed."""

    name: str
    #: What is taken out of a text before it is searched.
    words: re.Pattern[str]
    why: str
    #: What the start of the text must say for it; none where the words alone are enough.
    of: re.Pattern[str] | None = None


_SAID_VOLTS = r"\d+(?:[.,]\d+)? ?k?V(?:olts?| ?-?[AD]C)?"
_FUSE = _words("fuse")
_CAPACITOR = _words("capacitor", "electrolytic", "tantalum", r"\d+(?:\.\d+)? ?[munp]F")
_STANDS = _words(
    "fuse", "capacitor", "electrolytic", "tantalum", "connector", "header", "cable", "wire",
    "switch", "relay", "resistor", "diode", "transistor", "terminal",
)  # fmt: skip
#: Every way a grave word is not believed. Nothing else lowers a category.
EXCEPTIONS: tuple[Exempt, ...] = (
    Exempt(
        "motor driver",
        _words("motor[ _-]drivers?", "motor[ _-](?:mount|bracket)"),
        "it is the board or the piece beside a motor, and does not turn",
    ),
    Exempt(
        "battery tray",
        _words("battery[ _-](?:tray|strap)"),
        "it holds a battery, and the battery is a part of its own",
    ),
    Exempt(
        "fuse clip",
        _words(r"fuse clips?(?: for [^,;]*?fuse)?"),
        "it holds a fuse, and the fuse is a part of its own",
    ),
    Exempt("load cell", _words("load cell"), "it weighs, and holds no charge"),
    Exempt(
        "level shifter",
        _words("level (?:converter|shifter)"),
        "it changes a signal, and feeds nothing",
    ),
    Exempt("charging cable", _words("charging cable"), "it is a wire, and the charger is not it"),
    Exempt(
        "regulator of a board",
        re.compile(r"(?<=[,;(]).*?\b(?:regulator|converter)s?\b", re.IGNORECASE),
        "named after a controller's own name, it is a chip on that board, which the board's "
        "maker rated for it",
        _words("arduino", "controller", "control board"),
    ),
    Exempt(
        "what a fuse or a capacitor stands",
        re.compile(rf"(?<![\w.]){_SAID_VOLTS}(?![A-Za-z0-9])", re.IGNORECASE),
        "its voltage is the most it may be used at, and not what it is joined to",
        re.compile(f"{_FUSE.pattern}|{_CAPACITOR.pattern}", re.IGNORECASE),
    ),
    Exempt(
        "what a switch is approved for",
        _words(r"(?:125|250) ?V(?: ?-?AC)?"),
        "125 V and 250 V are what a contact is tested at; the mains are said as 120 V or 230 V",
        _words("switch", "relay"),
    ),
    Exempt(
        "what a connector is rated for",
        _words(rf"rated (?:for |to |at |up to )?{_SAID_VOLTS}"),
        "it says how much it may be used at, and not what it is joined to",
        _words("connector", "cable", "wire", "header", "terminal", "switch", "relay"),
    ),
    Exempt(
        "insulation test",
        _words(rf"isolat(?:ion|ed)(?: voltage)?:? {_SAID_VOLTS}", rf"{_SAID_VOLTS} isolation"),
        "it is the voltage the insulation was tested at",
    ),
    Exempt(
        "KV of a motor",
        _words(r"\d+ ?KV"),
        "written of a motor it is its speed for each volt",
        _words("motor", "gearmotor"),
    ),
    Exempt(
        "the battery a fuse or a motor is for",
        re.compile(r"\b(?:for|from|in|to|on) (?:\w+ )??(?:\w+ )??(?:battery|batteries)\b", re.I),
        "it is a fuse or a motor, whose own warning would be lost",
        _words("fuse", "motor", "gearmotor"),
    ),
)
#: Ratings that are the most a part stands, by name, whatever the part is.
_TESTED = re.compile("withstand|isolation|breakdown|dielectric|surge|test|insulation")
#: Ratings that are so only of a part that carries or breaks a current (:data:`_STANDS`).
_RATED = re.compile("rated_voltage|voltage_rating|voltage_max|max(?:imum)?_voltage")
_VOLTS = re.compile(
    r"(?<![\w.])(\d+(?:[.,]\d+)?) ?(m|k)?V(?:olts?)?(?: ?-?(AC|DC))?(?![A-Za-z0-9])",
    re.IGNORECASE,
)
_SCALE: Mapping[str, float] = {"": 1, "m": 1e-3, "k": 1e3}
#: What KiCad's own symbols are. One that is harmless speaks only where the words say nothing.
_BY_SYMBOL: Mapping[str, SafetyCategory] = {
    "Device:Battery": "battery",
    "Device:Battery_Cell": "battery",
    "Device:C_Polarized": "polarised_capacitor",
    "Device:C_Polarized_Small": "polarised_capacitor",
    "Device:C_Polarized_US": "polarised_capacitor",
    "Device:Fuse": "fuse",
    "Device:Fuse_Small": "fuse",
    "Device:Polyfuse": "fuse",
    "Device:R": "none",
    "Device:R_Small": "none",
    "Device:R_US": "none",
}
#: The same for a whole library of them.
_BY_LIBRARY: Mapping[str, SafetyCategory] = {"Converter_ACDC": "mains", "Motor": "motor"}
#: The rating a warning says, by category: its unit, and what a record may call it. The names of
#: one group mean the same; a later group is asked only where no name of an earlier one is there.
_RATINGS: Mapping[SafetyCategory, tuple[str, tuple[tuple[str, ...], ...]]] = {
    "battery": ("V", (("nominal_voltage",), ("rated_voltage", "supply_voltage"))),
    "lithium_battery": ("V", (("nominal_voltage",), ("rated_voltage", "supply_voltage"))),
    "fuse": ("A", (("rated_current", "current_rating"),)),
    "supply": ("V", (("output_voltage",), ("rated_voltage", "supply_voltage"))),
}
#: What a record calls the most direct current that a fuse can cut off. It is the whole name that is
#: read: with any other word in it, nobody knows what the figure holds for, and it is not taken. A
#: name with a voltage in it is one of these, for whether that is enough is not for this program.
_BREAKS_DC = re.compile(
    r"(?:dc_)(?:rated_|max_|maximum_)?(?:break|breaking|interrupt|interrupting)"
    r"_(?:capacity|current|rating)"
    r"|(?:rated_|max_|maximum_)?(?:break|breaking|interrupt|interrupting)"
    r"_(?:capacity|current|rating)_v?dc"
)
#: Any figure at all that is about cutting off, whatever it holds for.
_BREAKS = re.compile(r"(?:^|_)(?:break|interrupt)(?:ing)?(?:_|$)")
#: Any figure at all of direct current that is about cutting off, whatever else its name says.
_ANY_BREAKS_DC = re.compile(r"(?:break|interrupt).*dc(?:_|$)|(?:^|_)\d*v?dc_.*(?:break|interrupt)")
#: What a record calls the current that a battery gives when its two lines touch, the whole name
#: again. What it may give in use, for long or in a burst, is another figure and settles nothing.
_SHORTED = re.compile(r"(?:max_|maximum_)?short_?circuit_(?:discharge_)?current")
#: Any figure at all of a current when two lines touch.
_ANY_SHORT = re.compile("short_?circuit|fault")
#: What every record of a part states, by the rating's name: one figure for each that differs.
Stated = Mapping[str, tuple[Figure, ...]]


def plain(text: str) -> str:
    """``text`` with every kind of dash and space as the plain one."""
    said = unicodedata.normalize("NFKC", text)
    said = "".join("-" if unicodedata.category(one) == "Pd" else one for one in said)
    return " ".join(said.replace("\u2212", "-").split())


def head_of(text: str) -> str:
    """The start of a part's text, which names the part itself."""
    return " ".join(_HEAD.split(_ASIDE.sub(" ", plain(text)), maxsplit=1)[0].split())


def _bare(text: str) -> str:
    """``text`` without the words an exception takes away, and with the rest as it was."""
    head, left = head_of(text), plain(text)
    for one in EXCEPTIONS:
        if one.of is None or one.of.search(head):
            left = one.words.sub(" ~ ", left)
    return left


def _deadly(volts: float, current: str) -> bool:
    """Whether a voltage can kill; one that does not say its current is held to the lower limit."""
    return volts > (MOST_DC_V if current.casefold() == "dc" else MOST_AC_V)


def _signals(text: str) -> set[SafetyCategory]:
    """Every grave thing ``text`` says of a part, wherever in it."""
    left = _bare(text)
    found = {kind for words, kind in _GRAVE if words.search(left)}
    for number, scale, current in _VOLTS.findall(left):
        if _deadly(float(number.replace(",", ".")) * _SCALE[scale.casefold()], current):
            found.add("mains")
    # A plate or a sheet named later in a text is what the part is fixed to.
    if _CUT_METAL.search(head_of(left)):
        found.add("cut_metal")
    return found


def by_words(text: str) -> SafetyCategory | None:
    """What a part's own words say it is; ``None`` where this reader does not know them."""
    found = worst(_signals(text))
    return "none" if found is None and _HARMLESS.search(head_of(text)) else found


def _of_ratings(stated: Stated, texts: tuple[str, ...]) -> set[SafetyCategory]:
    """What a part's ratings say it is: what it is fed with, and whether it holds a charge."""
    stands = any(_STANDS.search(head_of(one)) for one in texts)
    found: set[SafetyCategory] = set()
    for name, figures in stated.items():
        for one in figures:
            if one.unit in _CHARGE or name.startswith("cells_in_"):
                found.add("battery")
            if one.unit not in ("V", "mV", "kV"):
                continue
            if _TESTED.search(name) or (stands and _RATED.search(name)):
                continue
            current = "dc" if re.search(r"(?:^|_)v?dc(?:_|$)", name) else ""
            if _deadly(one.value * _SCALE[one.unit[:-1]], current):
                found.add("mains")
    return found


def _other_cells(text: str) -> bool:
    """Whether ``text`` says that its battery is made of something that is no lithium."""
    return any(not _NOT.search(text[: one.start()]) for one in _OTHER_CELLS.finditer(text))


def _legs(part: WiredPart, nets: tuple[WiredNet, ...]) -> tuple[str | None, str | None]:
    """The nets of the plus and the minus leg: KiCad's polarised capacitor has its plus on pin 1."""
    if _BY_SYMBOL.get(part.symbol or "") != "polarised_capacitor":
        return None, None
    at = {pin.pin: net.name for net in nets for pin in net.pins if pin.ref == part.ref}
    return at.get("1"), at.get("2")


def _figures(unit: str, text: str) -> frozenset[float]:
    """Every figure in volts or in amperes that ``text`` says."""
    said = re.findall(
        rf"(?<![\w.])(\d+(?:[.,]\d+)?) ?(m?){unit}(?:mps?|mp[eè]res?|olts?)?(?: ?-?[AD]C)?"
        r"(?![A-Za-z0-9*])",
        plain(text),
    )
    return frozenset(
        round(float(number.replace(",", ".")) * _SCALE[scale], 9) for number, scale in said
    )


def rating_of(
    category: SafetyCategory | None, stated: Stated, texts: Iterable[str] = ()
) -> tuple[Figure | None, tuple[Figure, ...]]:
    """The rating the category's warning says; or none, and the figures that disagree over it.

    Every source is asked: each rating of each record, each text, the part number. A text may say
    other figures too (a holder's, a full battery's), so the rating is the one figure that every
    source that says any has in common. Where there is none, or more than one, none is stated.
    """
    if category is None or category not in _RATINGS:
        return None, ()
    unit, groups = _RATINGS[category]
    sources: list[frozenset[float]] = []
    for names in groups:
        held = {one for name in names for one in stated.get(name, ())}
        if held:
            if any(one.unit not in (unit, f"m{unit}") for one in held):
                return None, ()
            sources = [
                frozenset({round(one.value * (1 if one.unit == unit else 1e-3), 9)}) for one in held
            ]
            break
    sources += [said for said in (_figures(unit, one) for one in texts) if said]
    if not sources:
        return None, ()
    common = frozenset.intersection(*sources)
    if len(common) == 1:
        (value,) = common
        return (Figure(value=value, unit=unit) if value > 0 else None), ()
    if common:
        return None, ()
    return None, tuple(Figure(value=one, unit=unit) for one in sorted(frozenset.union(*sources)))


def _amperes(stated: Stated, name: re.Pattern[str]) -> list[float]:
    """What the records state in amperes under a name that is ``name`` and nothing more."""
    return [
        round(one.value * _SCALE[one.unit[:-1]], 9)
        for said, figures in stated.items()
        if name.fullmatch(said)
        for one in figures
        if one.unit in ("A", "mA", "kA") and one.value > 0
    ]


def _amperes_of(stated: Stated, words: re.Pattern[str]) -> list[float]:
    """What the records state in amperes under any name that has ``words`` in it."""
    return [
        round(one.value * _SCALE[one.unit[:-1]], 9)
        for said, figures in stated.items()
        if words.search(said)
        for one in figures
        if one.unit in ("A", "mA", "kA")
    ]


def breaks_of(stated: Stated) -> Figure | None:
    """The most direct current a fuse can cut off: the least that any figure of it says.

    Only a figure whose own name says that it is of direct current counts. Alternating current stops
    by itself many times a second, and a battery's does not.
    """
    said = _amperes(stated, _BREAKS_DC)
    if said and any(one < min(said) for one in _amperes_of(stated, _ANY_BREAKS_DC)):
        # At another voltage it cuts off less: nobody knows which of the two holds here.
        return None
    return Figure(value=min(said), unit="A") if said else None


def breaks_unsaid(stated: Stated) -> bool:
    """Whether the records have a figure for what a fuse cuts off, and none of direct current."""
    return breaks_of(stated) is None and any(_BREAKS.search(said) for said in stated)


def can_give_of(stated: Stated) -> Figure | None:
    """What a battery gives when its two lines touch: the most that any figure of it says."""
    said = _amperes(stated, _SHORTED)
    if said and any(one > max(said) for one in _amperes_of(stated, _ANY_SHORT)):
        return None
    return Figure(value=max(said), unit="A") if said else None


def _drawn(wired: Iterable[WiredPart]) -> set[SafetyCategory]:
    """What the symbols of the components are, where this reader knows them."""
    found: set[SafetyCategory] = set()
    for one in wired:
        symbol = one.symbol or ""
        kind = _BY_SYMBOL.get(symbol) or _BY_LIBRARY.get(symbol.partition(":")[0])
        if kind is not None:
            found.add(kind)
    return found


def worst(held: Iterable[SafetyCategory]) -> SafetyCategory | None:
    """The one of ``held`` with the gravest warning; none of none."""
    return min(held, key=GRAVEST.index, default=None)


def _gives_power(wired: tuple[WiredPart, ...], nets: tuple[WiredNet, ...]) -> bool:
    """Whether a component feeds a net: by its symbol, or by a plus and a minus of its own."""
    refs = {one.ref for one in wired}
    pins = [pin for net in nets if len(net.pins) > 1 for pin in net.pins if pin.ref in refs]
    signs = {(pin.label or "")[:1] for pin in pins}
    return {"+", "-"} <= signs or any(
        pin.kind is not None and pin.kind.partition("+")[0] == "power_out" for pin in pins
    )


#: Symbols of KiCad's own that have a plus and a minus, and give no power.
_TAKES = re.compile(r"Device:(?:Buzzer|C|D|L|LED|R|Speaker)(?:_.*)?")


def _has_poles(wired: tuple[WiredPart, ...], nets: tuple[WiredNet, ...]) -> bool:
    """Whether what a harmless word is said of has a plus and a minus of its own all the same.

    A "board" that feeds a robot is drawn as a plug with two poles. One that takes power says so at
    its pins, and is none.
    """
    refs = {one.ref for one in wired if _TAKES.fullmatch(one.symbol or "") is None}
    pins = [pin for net in nets if len(net.pins) > 1 for pin in net.pins if pin.ref in refs]
    if any((pin.kind or "").partition("+")[0] in ("input", "power_in") for pin in pins):
        return False
    return {"+", "-"} <= {(pin.label or "")[:1] for pin in pins}


def judge(
    text: str,
    stated: Stated,
    wired: tuple[WiredPart, ...] = (),
    nets: tuple[WiredNet, ...] = (),
    also: tuple[str, ...] = (),
    number: str = "",
) -> Judged:
    """What a part is, from its text, its records' ratings and the components it is wired as.

    ``also`` is its text in other records, and ``number`` its part number, which is asked only for
    the name of a lithium cell.
    """
    names = [one for part in wired for one in (part.value, part.description) if one is not None]
    texts = tuple(dict.fromkeys((text, *also, *names)))
    # A number without a letter may be anything: 21700 is a cell and a price.
    coded = number if re.search("[A-Za-z]", number) else ""
    known = [(kind, f"its text says so: {head_of(one)}") for one in texts for kind in _signals(one)]
    known += [
        (kind, f"its part number says so: {number}")
        for kind in _signals(coded)
        if kind in ("mains", "lithium_battery")
    ]
    known += [(kind, "a rating of its record says so") for kind in _of_ratings(stated, texts)]
    known += [(kind, "its symbol in the schematic") for kind in _drawn(wired)]
    category = worst(kind for kind, _ in known)
    if category in (None, "none"):
        harmless = [one for one in texts if by_words(one) == "none"]
        if harmless:
            category, why = "none", f"its text starts with: {head_of(harmless[0])}"
        elif category is None:
            why = "no rule of the reader knows its words"
        else:
            why = "its symbol in the schematic"
    else:
        why = next(said for kind, said in known if kind == category)
    if category == "battery":
        volts = {one.value for held in stated.values() for one in held if one.unit == "V"}
        volts |= {one for said in texts for one in _figures("V", said)}
        if volts & _LITHIUM_PACKS:
            category, why = "lithium_battery", f"{why}; its voltage is that of lithium cells"
        elif not any(_other_cells(plain(one)) for one in texts):
            category = "lithium_battery"
            why = f"{why}; its chemistry is not recorded, so it is warned of as lithium"
    rating, over = rating_of(category, stated, (*texts, coded))
    if (category is None and _gives_power(wired, nets)) or (
        category == "none" and _has_poles(wired, nets)
    ):
        # Nothing is known of it but that power comes from it. As a supply without a rating it is
        # never joined, and nobody is told to connect any power.
        category, why = "supply", "power comes from it, and no record says what it is"
    if category == "fuse" and any(_HOLDER.search(head_of(one)) for one in (text, *also)):
        rating, over, why = None, (), f"{why}; the rating of a fuse holder is not the fuse's"
    legs = {_legs(one, nets) for one in wired} if category == "polarised_capacitor" else set()
    plus, minus = legs.pop() if len(legs) == 1 else (None, None)
    if plus is None or minus is None:
        plus = minus = None
    return Judged(
        category=category, rating=rating, over=over, plus=plus, minus=minus, why=why,
        breaks=breaks_of(stated) if category == "fuse" else None,
        can_give=can_give_of(stated) if category in ("battery", "lithium_battery") else None,
    )  # fmt: skip
