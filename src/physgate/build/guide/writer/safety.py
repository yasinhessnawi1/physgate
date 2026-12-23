"""What a part is to the table of safety warnings, read from its own words and its symbol.

The table of warnings is chosen by category, so a part put in the wrong one goes unwarned. Three
things hold this reader to the safe side. A schematic's own symbol is believed before any words.
Words that name a danger are looked for before words that name a harmless thing, but for the few
names that hold a danger's word and are another thing (a motor driver, a battery tray). And a
part whose words this reader does not know has no category at all, never ``none``: the guide then
says that no rule covers it.

Only the start of a part's text is read, up to its first comma, "for" or "with": what follows says
what the part is used with, and a filament for a battery tray is no battery.
"""

from __future__ import annotations

import re
from collections.abc import Mapping

from physgate.build.guide.schema import SafetyCategory
from physgate.build.guide.writer.facts import Figure, Judged, WiredNet, WiredPart

_ASIDE = re.compile(r"\([^()]*\)")
_HEAD = re.compile(r"[,;(]|:\s| for | with | to | in an? ", re.IGNORECASE)


def _words(*any_of: str) -> re.Pattern[str]:
    return re.compile(rf"\b(?:{'|'.join(any_of)})s?\b", re.IGNORECASE)


#: In order: the first that is found in a part's head says what it is.
_BY_WORDS: tuple[tuple[re.Pattern[str], SafetyCategory], ...] = (
    (_words("mains", r"(?:110|115|120|230|240) ?V ?AC", "wall adapter"), "mains"),
    (
        _words(
            "motor driver",
            "motor mount",
            "motor bracket",
            "battery tray",
            "battery strap",
            "fuse clip",
            "driver carrier",
        ),
        "none",
    ),
    (
        _words(r"li-?po", r"lithium[a-z-]*", r"li-?ion", "18650", "21700", "lifepo4"),
        "lithium_battery",
    ),
    (_words("battery", "batteries", "cell"), "battery"),
    (_words("fuse"), "fuse"),
    (_words("power supply", "charger", "adapter"), "supply"),
    (_words("electrolytic", "tantalum", "polari[sz]ed capacitor"), "polarised_capacitor"),
    (_words("motor", "gearmotor", "servo", "propeller"), "motor"),
    (_words("sheet", "plate"), "cut_metal"),
    (
        _words(
            "arduino",
            "board",
            "breakout",
            "bumper",
            "cable",
            "camera",
            "collar",
            "connector",
            "filament",
            "gear",
            "header",
            "locknut",
            "module",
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
#: The rating a warning says, by category: its unit, and what a record may call it.
_RATINGS: Mapping[SafetyCategory, tuple[str, tuple[str, ...]]] = {
    "battery": ("V", ("nominal_voltage", "rated_voltage", "supply_voltage")),
    "lithium_battery": ("V", ("nominal_voltage", "rated_voltage", "supply_voltage")),
    "fuse": ("A", ("rated_current", "current_rating")),
    "supply": ("V", ("output_voltage", "rated_voltage", "supply_voltage")),
}


def head_of(text: str) -> str:
    """The start of a part's text, which names the part itself."""
    return " ".join(_HEAD.split(_ASIDE.sub(" ", text), maxsplit=1)[0].split())


def by_words(text: str) -> SafetyCategory | None:
    """What a part's own words say it is; ``None`` where this reader does not know them."""
    head = head_of(text)
    return next((kind for words, kind in _BY_WORDS if words.search(head)), None)


def _legs(part: WiredPart, nets: tuple[WiredNet, ...]) -> tuple[str | None, str | None]:
    """The nets of the plus and the minus leg: KiCad's polarised capacitor has its plus on pin 1."""
    if _BY_SYMBOL.get(part.symbol or "") != "polarised_capacitor":
        return None, None
    at = {pin.pin: net.name for net in nets for pin in net.pins if pin.ref == part.ref}
    return at.get("1"), at.get("2")


def judge(
    text: str,
    ratings: Mapping[str, Figure],
    wired: tuple[WiredPart, ...] = (),
    nets: tuple[WiredNet, ...] = (),
) -> Judged:
    """What a part is, from its text, its record's ratings and the components it is wired as."""
    said = by_words(text)
    drawn = {_BY_SYMBOL[one.symbol] for one in wired if one.symbol and one.symbol in _BY_SYMBOL}
    category, why = said, f"its text starts with: {head_of(text)}"
    if len(drawn) == 1:
        (symbol,) = drawn
        # The symbol does not say what a battery is made of, and the words may.
        weaker = symbol == "none" and said is not None
        if not weaker and not (symbol == "battery" and said == "lithium_battery"):
            category, why = symbol, "its symbol in the schematic"
    if category is None:
        why = "no rule of the reader knows its words"
    rating = None
    if category is not None and category in _RATINGS:
        unit, names = _RATINGS[category]
        rating = next((ratings[n] for n in names if n in ratings and ratings[n].unit == unit), None)
    legs = {_legs(one, nets) for one in wired} if category == "polarised_capacitor" else set()
    plus, minus = legs.pop() if len(legs) == 1 else (None, None)
    if plus is None or minus is None:
        plus = minus = None
    return Judged(category=category, rating=rating, plus=plus, minus=minus, why=why)
