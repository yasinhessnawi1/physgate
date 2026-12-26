"""What the guide's own sentences call its parts, and which of them only fixed texts are about."""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence

from physgate.build.guide.schema import Drawing, Part, SafetyCategory

#: What the actions of an answer are never about, by its category.
_POWER: frozenset[SafetyCategory] = frozenset(
    {"battery", "fuse", "lithium_battery", "mains", "polarised_capacitor", "supply"}
)
#: And by its picture: what has bare ends of its own, or joins or breaks a line to the power.
_WIRED: frozenset[Drawing] = frozenset(
    {
        "capacitor",
        "cartridge_fuse",
        "fuse_clip",
        "fuse_holder",
        "ph_header_3",
        "pigtail_fuse",
        "resistor",
        "slide_switch_board",
        "xt60_holes",
        "xt60_socket",
    }
)
#: Names that are written with a capital letter in the middle of a sentence too.
_PROPER = frozenset({"Arduino", "Balboa", "Raspberry"})
#: Where the thing itself ends in a name: "switch with a lever", "nut M3", "clip for a fuse".
_REST = re.compile(r" (?=(?:with|for|of|in|from)\b|\S*\d|[A-Z]{2,})")
_ODD = {"foot": "feet", "battery": "batteries"}


def is_power(part: Part) -> bool:
    """Whether only a fixed text is about ``part``: it is of the power, or nobody judged it."""
    if part.safety is None or part.safety.category in _POWER:
        return True
    return part.drawn is not None and part.drawn.name in _WIRED


def short_name(part: Part) -> str:
    """A part's name in a sentence: up to its first comma or bracket, or to what it comes with."""
    return re.split(r",| \(| with ", part.name, maxsplit=1)[0].strip() or part.name


def _low(name: str) -> str:
    """``name`` as it stands inside a sentence."""
    first = name.partition(" ")[0].rstrip(",")
    if first in _PROPER or re.fullmatch(r"[A-Z][a-z-]+", first) is None:
        return name
    return name[0].lower() + name[1:]


#: The guide's own words for a part of which it does not know more, and what may follow one.
OWN_WORDS = (
    "Battery", "Capacitor", "Converter", "Fuse", "Mains part", "Motor", "Part", "Piece",
    "Power source",
)  # fmt: skip
_OWN_WORD = re.compile(
    rf"(?:{'|'.join(OWN_WORDS)})"
    r"(?: no\. \d+(?: \([^()]*\))*|(?: [^\s()\u201c]+)?(?: \([^()\u201c]*\))*)"
)


def is_own_word(name: str) -> bool:
    """Whether a name is the guide's own word with a mark or a number: nobody finds a part by it."""
    return _OWN_WORD.fullmatch(name) is not None


def in_sentence(part: Part) -> str:
    """One part in the middle of a sentence, without its article: "motor mount"."""
    return _low(short_name(part))


def side(name: str) -> str:
    """One side of a wiring picture in a sentence: "the motor driver", but "J2"."""
    plain = re.match(r"[A-Z][a-z-]+\b|\S+ [a-z]", name) is not None
    if name.lower().startswith("the "):
        return _low(name)
    return f"the {_low(name)}" if plain else name


def _more(name: str) -> str | None:
    """``name`` of several, where it is a name in plain words."""
    thing, *rest = _REST.split(name, maxsplit=1)
    before, _, last = thing.rpartition(" ")
    if re.fullmatch(r"[a-z]+", last) is None:
        return None
    if last in ("tape", "foam"):
        return " ".join(("pieces of", thing, *rest))
    plural = _ODD.get(last) or (last + ("es" if last.endswith(("ch", "sh", "s", "x")) else "s"))
    return " ".join(one for one in (before, plural, *rest) if one)


def several(names: Sequence[str], most: int = 8) -> str:
    """Names in a sentence: "a, b and c"."""
    held = list(dict.fromkeys(names))
    if not held:
        return "none"
    if len(held) > most:
        return f"{', '.join(held[:most])} and {len(held) - most} more"
    return held[0] if len(held) == 1 else f"{', '.join(held[:-1])} and {held[-1]}"


def the(parts: Iterable[tuple[Part, int | None]]) -> str:
    """Parts in a sentence with how many of each: "the frame and the 4 lock nuts M3".

    Two parts of one name are one thing to a reader, so they are counted together. A count nobody
    recorded is not said.
    """
    held: dict[str, int | None] = {}
    for part, count in parts:
        name = _low(short_name(part))
        before = held.get(name, 0)
        held[name] = None if count is None or before is None else before + count
    said: list[str] = []
    for name, count in held.items():
        if count is None or count == 1:
            said.append(f"the {name}")
        else:
            many = _more(name)
            said.append(f"the {name} ({count} of them)" if many is None else f"the {count} {many}")
    return several(said)


#: The side of a picture of the wiring that is no part.
SHARED = "the shared joints"
#: What the guide itself calls the end of a part: a leg, the end of a fuse, a wire by its colour.
_OWN_PIN = re.compile(
    r"(?:plus|minus) (?:contact|leg)|contact marked [+\u2212]|(?:end|leg) \S{1,6}|[a-z]+ wire"
    r"|contact \S{1,8}, its mark not recorded"
)


def quoted(name: str) -> str:
    """A name of the design's own as a label in a sentence: a net, or what is printed at a pin."""
    return f"“{name.replace('“', '').replace('”', '')}”"


def pin_said(name: str) -> str:
    """What a builder finds at a pin: the guide's own words as they are, any other as a label."""
    if re.match(r"(?:end|leg) ", name):
        return name
    return f"the {name}" if _OWN_PIN.fullmatch(name) else quoted(name)


#: What stands in the guide in the place of a design's or a shop's own words, which are never shown.
IN_THE_FILE = r"in the file [A-Za-z0-9_./-]{1,256}(?:, line \d+)?"
USED = "The design uses it. Its own record of it is {where}."
RECORDED = "The design's own record of it is {where}"
NO_RECORD = "The design uses it, and none of its shopping records names one to buy."
MADE = "Have it made to this file. The design's own record of it is {where}."
MADE_UNSAID = "Cut and bend it to this file. The design does not record how it is to be made."


def where_said(file: str, line: int | None) -> str:
    """Where in the run's files a thing is described."""
    return f"in the file {file}" + ("" if line is None else f", line {line}")


def begun(text: str) -> str:
    """``text`` as a sentence begins."""
    return text[:1].upper() + text[1:]
