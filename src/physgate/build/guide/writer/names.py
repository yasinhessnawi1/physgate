"""What a sentence of the guide calls a part whose name only the run knows.

A run names its parts as it likes: "SAFE pack", "Fuse 10 A" for a fuse of 2 A, "12 V mains" in a
lamp of 5 V. In the middle of a sentence such a name is a promise the guide makes. So a sentence
says what the part is in the guide's own word, and the run's name stands behind it in quotes, as a
label. A name of nothing but listed words, whose figures the record bears out, is kept.
"""

from __future__ import annotations

import re
from collections.abc import Mapping

from physgate.build.guide.schema import Safety, SafetyCategory
from physgate.build.guide.writer.tables import size_said
from physgate.build.guide.writer.words import is_known

_BY_CATEGORY: Mapping[SafetyCategory, str] = {
    "battery": "Battery",
    "fuse": "Fuse",
    "lithium_battery": "Battery",
    "mains": "Mains part",
    "motor": "Motor",
    "polarised_capacitor": "Capacitor",
    "supply": "Power source",
}
_FASTENER = re.compile(r"\b(screw|bolt|nut|washer|spacer|standoff)s?\b", re.IGNORECASE)
#: What a run may call a piece of its own: a noun of a build, in a name and in no order.
_PIECES = frozenset(
    {
        "bumper",
        "bumpers",
        "cap",
        "case",
        "chassis",
        "cover",
        "deck",
        "decks",
        "hex",
        "shell",
        "support",
        "supports",
    }
)
#: Words a wiring list may use that are a claim or a danger in a sentence.
_CLAIMS = frozenset({"mains"})
_FIGURE = re.compile(r"(?<![\w.])(\d+(?:[.,]\d+)?)\s?(V|A|mA|W|kV)(?:AC|DC)?\b")


def disagrees(name: str, safety: Safety | None) -> str | None:
    """The figure of a name that its record states otherwise; none where they agree."""
    rating = None if safety is None else safety.rating
    if rating is None:
        return None
    for figure, unit in _FIGURE.findall(name):
        value = float(figure.replace(",", "."))
        value, unit = (value / 1000, "A") if unit == "mA" else (value, unit)
        if unit == rating.unit and abs(value - rating.value) > 1e-6:
            return f"{rating.value:g} {rating.unit}"
    return None


def _known(word: str) -> bool:
    return is_known(word) or word.lower() in _PIECES


def is_plain(name: str, safety: Safety | None) -> bool:
    """Whether a name may stand in a sentence as it is."""
    words = re.findall(r"[^\W_]+", _FIGURE.sub("", name))
    letters = [one for one in words if one.isalpha()]
    if any(not _known(one) or one.lower() in _CLAIMS for one in letters):
        # A lone letter, "D washer", says which one is meant.
        if any(len(one) > 1 or not one.isupper() for one in letters if not _known(one)):
            return False
        if any(one.lower() in _CLAIMS for one in letters):
            return False
    rating = None if safety is None else safety.rating
    return not _FIGURE.search(name) or (rating is not None and disagrees(name, safety) is None)


def noun_of(name: str, safety: Safety | None, role: str = "bought") -> str:
    """The guide's own word for a part."""
    if safety is not None and safety.category in _BY_CATEGORY:
        return _BY_CATEGORY[safety.category]
    fastener = _FASTENER.search(name)
    if fastener is not None:
        size = size_said(name)
        word = fastener[1].capitalize()
        return word if size is None else f"{word} M{size[0]} \u00d7 {size[1]}"
    return "Piece" if role in ("made", "printed") else "Part"


def labelled(noun: str, name: str, *more: str) -> str:
    """The guide's word for a thing with the run's own name as a label.

    Where the word says what the thing is, the label stands behind it in brackets and in no
    sentence. A "part" or a "piece" says nothing, so there the label goes with it.
    """
    said = " ".join(re.sub("[\u201c\u201d,()]", " ", name).split())[:120]
    if noun in ("Part", "Piece"):
        return f"{noun} \u201c{said}\u201d" + (f" ({', '.join(more)})" if more else "")
    return f"{noun} ({', '.join((f'\u201c{said}\u201d', *more))})"


def open_name(noun: str, name: str, stated: str | None) -> tuple[str, str] | None:
    """What a name leaves open: that the record states another figure, or that it claims a thing."""
    if stated is not None:
        return (
            f"{noun}: its name and its record differ",
            f"The design calls it \u201c{name[:120]}\u201d, and its record states {stated}. Find "
            "out which is right before you use it.",
        )
    if re.search(r"\b(?:safe|mains|tested|approved|certified|harmless)\b", name, re.IGNORECASE):
        return (
            f"{noun}: what its name says",
            f"The design calls it \u201c{name[:120]}\u201d. No record of the design bears that "
            "out, so do not rely on it.",
        )
    return None
