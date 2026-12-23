"""What a part is to the table of safety warnings, read from its own words and its symbol.

The table of warnings is chosen by category, so a part put in the wrong one goes unwarned. Where
the words are unclear this reader gives the stronger warning or no category at all, and a part
with none is one the guide says that no rule covers:

* a schematic's own symbol is believed before any words, but for the two worst dangers, which
  words alone are enough for;
* words that name a danger are looked for before words that name a harmless thing, but for the few
  names that hold a danger's word and are another thing (a motor driver, a battery tray);
* a word that may name anything (a module, a board) makes a part harmless only where nothing else
  its record says names a danger;
* a battery is a lithium one unless its record says that it is made of something else.

What a part is stands at the start of its text, up to its first comma, "for" or "with": what
follows may say what the part is used with, and a filament for a battery tray is no battery.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Mapping

from physgate.build.guide.schema import SafetyCategory
from physgate.build.guide.writer.facts import Figure, Judged, WiredNet, WiredPart

_ASIDE = re.compile(r"\([^()]*\)")
_HEAD = re.compile(r"[,;(]|:\s| for | with | to | in an? ", re.IGNORECASE)


def _words(*any_of: str) -> re.Pattern[str]:
    return re.compile(rf"(?<![A-Za-z0-9])(?:{'|'.join(any_of)})s?(?![A-Za-z0-9])", re.IGNORECASE)


#: A voltage of the mains. 100 to 125 V is one only where it is said to be alternating, and 250 V
#: is none: capacitors, fuses and switches are rated for them.
_MAINS = _words(
    "mains",
    "wall (?:adapter|plug|socket)",
    r"AC ?[-/] ?DC",
    r"AC to DC",
    r"1(?:00|10|15|20|25|27) ?V ?-?AC",
    r"2[234]0 ?V(?:olts?| ?-?AC)?",
    r"\d{2,3} ?V? ?(?:-|~|/|to) ?2[2-6]\d ?V(?: ?-?AC)?",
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
    "SLA",
    "AGM",
)
_BATTERY = _words("battery", "batteries", "cell", "accumulator")
_SUPPLY = _words(
    "power supply",
    "power supplies",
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

#: In order: the first that is found in a part's head says what it is.
_BY_WORDS: tuple[tuple[re.Pattern[str], SafetyCategory], ...] = (
    (
        _words(
            "motor driver",
            "motor mount",
            "motor bracket",
            "battery tray",
            "battery strap",
            "fuse clip",
            "driver carrier",
            "load cell",
            "level (?:converter|shifter)",
            "charging cable",
        ),
        "none",
    ),
    (_words("fuse"), "fuse"),
    (_MAINS, "mains"),
    (_LITHIUM, "lithium_battery"),
    (_BATTERY, "battery"),
    (_SUPPLY, "supply"),
    (_POLARISED, "polarised_capacitor"),
    (_words("motor", "gearmotor", "servo", "propeller"), "motor"),
    (_words("sheet", "plate"), "cut_metal"),
    (
        _words(
            "arduino",
            "bumper",
            "cable",
            "camera",
            "collar",
            "connector",
            "filament",
            "gear",
            "header",
            "locknut",
            "nut",
            "o-?ring",
            "plug",
            "resistor",
            "ring",
            "screw",
            "sensor",
            "shaft",
            "socket",
            "standoff",
            "switch",
            "tape",
            "washer",
            "wheel",
            r"metal film \d+ k?ohm",
        ),
        "none",
    ),
)
#: What may be anything: it is harmless only where the rest of its record names no danger.
_GENERIC = _words("board", "breakout", "module")
#: The dangers looked for in the rest of a record.
_REST: tuple[tuple[re.Pattern[str], SafetyCategory], ...] = (
    (_MAINS, "mains"),
    (_LITHIUM, "lithium_battery"),
    (_BATTERY, "battery"),
    (_SUPPLY, "supply"),
    (_POLARISED, "polarised_capacitor"),
)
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
#: The worst first: the one that is taken where a part's words say two things.
_WORST: tuple[SafetyCategory, ...] = (
    "mains",
    "lithium_battery",
    "battery",
    "supply",
    "polarised_capacitor",
    "fuse",
    "motor",
    "cut_metal",
    "none",
)
#: The rating a warning says, by category: its unit, and what a record may call it. The names of
#: one group mean the same; a later group is asked only where no name of an earlier one is there.
_RATINGS: Mapping[SafetyCategory, tuple[str, tuple[tuple[str, ...], ...]]] = {
    "battery": ("V", (("nominal_voltage",), ("rated_voltage", "supply_voltage"))),
    "lithium_battery": ("V", (("nominal_voltage",), ("rated_voltage", "supply_voltage"))),
    "fuse": ("A", (("rated_current", "current_rating"),)),
    "supply": ("V", (("output_voltage",), ("rated_voltage", "supply_voltage"))),
}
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


def by_words(text: str) -> SafetyCategory | None:
    """What a part's own words say it is; ``None`` where this reader does not know them."""
    head, whole = head_of(text), plain(text)
    found = next((kind for words, kind in _BY_WORDS if words.search(head)), None)
    if found in ("supply", "battery") and _MAINS.search(whole):
        return "mains"
    if found is None and _GENERIC.search(head):
        return next((kind for words, kind in _REST if words.search(whole)), "none")
    if found is None and _MAINS.search(whole):
        return "mains"
    return found


def _legs(part: WiredPart, nets: tuple[WiredNet, ...]) -> tuple[str | None, str | None]:
    """The nets of the plus and the minus leg: KiCad's polarised capacitor has its plus on pin 1."""
    if _BY_SYMBOL.get(part.symbol or "") != "polarised_capacitor":
        return None, None
    at = {pin.pin: net.name for net in nets for pin in net.pins if pin.ref == part.ref}
    return at.get("1"), at.get("2")


def rating_of(
    category: SafetyCategory | None, stated: Stated
) -> tuple[Figure | None, tuple[Figure, ...]]:
    """The rating the category's warning says; or none, and the figures that disagree over it."""
    if category is None or category not in _RATINGS:
        return None, ()
    unit, groups = _RATINGS[category]
    for names in groups:
        held = {one for name in names for one in stated.get(name, ())}
        if held:
            of_it = tuple(sorted(held, key=lambda one: (one.unit, one.value)))
            if len(of_it) > 1:
                return None, of_it
            return (of_it[0], ()) if of_it[0].unit == unit else (None, ())
    return None, ()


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
    return min(held, key=_WORST.index, default=None)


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
    known = [(one, by_words(one)) for one in (text, *also, *names)]
    said = worst(kind for _, kind in known if kind is not None)
    drawn = worst(_drawn(wired))
    if said is None and re.search("[A-Za-z]", number) and _LITHIUM.search(plain(number)):
        said, known = "lithium_battery", [*known, (number, "lithium_battery")]
    category = said
    why = "no rule of the reader knows its words"
    if said is not None:
        from_ = next(one for one, kind in known if kind == said)
        why = f"its text starts with: {head_of(from_)}"
    # A harmless symbol speaks only where the words say nothing, and no symbol against the worst.
    if drawn is not None and (
        said is None or (drawn != "none" and said not in ("mains", "lithium_battery"))
    ):
        category, why = drawn, "its symbol in the schematic"
    whole = " ".join(plain(one) for one in (*(one for one, _ in known), number))
    if category == "battery":
        if _LITHIUM.search(whole):
            category, why = "lithium_battery", f"{why}; its record names a lithium battery"
        elif not _OTHER_CELLS.search(whole):
            category = "lithium_battery"
            why = f"{why}; its chemistry is not recorded, so it is warned of as lithium"
    rating, _ = rating_of(category, stated)
    if category == "fuse" and any(_HOLDER.search(head_of(one)) for one in (text, *also)):
        rating, why = None, f"{why}; the rating of a fuse holder is not the fuse's"
    legs = {_legs(one, nets) for one in wired} if category == "polarised_capacitor" else set()
    plus, minus = legs.pop() if len(legs) == 1 else (None, None)
    if plus is None or minus is None:
        plus = minus = None
    return Judged(category=category, rating=rating, plus=plus, minus=minus, why=why)
