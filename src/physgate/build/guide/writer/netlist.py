"""A run's wiring, from the netlist its schematic was exported to, each entry with its line.

The nets are read by the build manual's own reader, which refuses what it cannot read whole, and
once more here with the components and the line each stands in. The two must agree on every net
and pin, or the netlist is refused: a wire that is missing would read as one that is not needed.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Literal, get_args

from physgate.build.guide.schema import WireColour
from physgate.build.guide.writer.facts import Figure, WiredNet, WiredPart, WiredPin, Wiring
from physgate.build.guide.writer.work import Work, WorkError
from physgate.build.manual.errors import ManualError
from physgate.build.manual.netlist import parse_netlist

_TOKEN = re.compile(r'(\s+)|(\()|(\))|("(?:[^"\\]|\\.)*")|([^\s()"]+)', re.DOTALL)
_ESCAPE = re.compile(r"\\(.)", re.DOTALL)
#: A net's name that states its voltage, as KiCad's own power symbols do: +5V, +3V3.
#: A net a run named after its source is read the same way: VREG_5V.
_VOLTS = re.compile(r"/?(?:\+|[A-Z]+_)(\d+)V(\d*)")
#: The names of a net that power returns by.
RETURNS = frozenset(
    {"0V", "AGND", "DGND", "GND", "GNDA", "GNDD", "GNDPWR", "GNDREF", "PGND", "VSS"}
)
#: What a part's reference and a pin's number may be: a guide prints both.
_MARK = re.compile(r"[^\s]{1,16}")
_COLOURS: dict[str, WireColour] = {one.removesuffix("_wire"): one for one in get_args(WireColour)}


@dataclass
class _List:
    line: int
    head: str = ""
    texts: list[str] = field(default_factory=list)
    lists: list[_List] = field(default_factory=list)

    def all(self, head: str) -> list[_List]:
        return [one for one in self.lists if one.head == head]

    def text(self, head: str) -> str | None:
        found = self.all(head)
        return found[0].texts[0] if found and found[0].texts and found[0].texts[0] else None


def _tree(text: str) -> _List:
    """The outermost list of ``text``, which the manual's reader has already read as one."""
    top = _List(0)
    stack = [top]
    line = 1
    for token in _TOKEN.finditer(text):
        if token[2]:
            made = _List(line)
            stack[-1].lists.append(made)
            stack.append(made)
        elif token[3]:
            stack.pop()
        elif not token[1]:
            said = token[0] if token[5] else _ESCAPE.sub(r"\1", token[0][1:-1])
            here = stack[-1]
            if here.head or token[4]:
                here.texts.append(said)
            else:
                here.head = said
        line += token[0].count("\n")
    return top.lists[0]


def _fields(component: _List) -> dict[str, str]:
    held: dict[str, str] = {}
    for one in component.all("fields"):
        for entry in one.all("field"):
            name = entry.text("name")
            if name is not None and entry.texts:
                held[name] = entry.texts[0]
    return held


def label_of(function: str | None, pin: str) -> str | None:
    """The pin's own name: KiCad adds the pin's number, and a symbol its other uses, to it."""
    if function is None:
        return None
    name = function.removesuffix(f"_{pin}")
    name = re.sub(r"_?\([^()]*\)$", "", name)
    # A connector's generic symbol names each pin by its number alone.
    return None if name in ("", pin, "Pin", f"Pin_{pin}") else name


def colour_of(label: str | None) -> WireColour | None:
    """The one colour the pin's own name states."""
    said = {_COLOURS[one] for one in re.split(r"[_ ]", (label or "").lower()) if one in _COLOURS}
    return said.pop() if len(said) == 1 else None


def volts_of(name: str) -> Figure | None:
    """The voltage a net's own name states."""
    found = _VOLTS.fullmatch(name)
    if found is None:
        return None
    return Figure(value=float(f"{found[1]}.{found[2] or 0}"), unit="V")


def returns(name: str) -> bool:
    """Whether a net is one that power returns by, from its name alone."""
    return name.removeprefix("/").upper() in RETURNS


#: What the pins of a source are called that lead back to it.
_MINUS = re.compile(r"-.*|.*-|NEG(?:ATIVE)?|MINUS|BLACK|0V|V?SS|[ADP]?GND.*|GROUND", re.IGNORECASE)
_PLUS = re.compile(r"\+.*|.*\+|POS(?:ITIVE)?|PLUS|RED", re.IGNORECASE)


def sign_of(pin: WiredPin, nets: Iterable[WiredNet]) -> Literal["+", "-"] | None:
    """Which end of a source a pin of it is; none where neither its name nor its line tells.

    By its own name first, and then by whether its line is one that power returns by. The only
    other pin beside a minus is the plus. Whoever looks for lines with power takes none for a plus:
    a pin that nobody named may be one.
    """

    def told(one: WiredPin, net: WiredNet) -> Literal["+", "-"] | None:
        label = plain_dash(one.label or "")
        if _PLUS.fullmatch(label):
            return "+"
        return "-" if _MINUS.fullmatch(label) or returns(net.name) else None

    own = [(one, net) for net in nets for one in net.pins if one.ref == pin.ref]
    said = {one.pin: told(one, net) for one, net in own}
    here = said.get(pin.pin)
    others = [sign for name, sign in said.items() if name != pin.pin]
    if here is None and len(others) == 1 and others[0] is not None:
        return "+" if others[0] == "-" else "-"
    return here


def plain_dash(text: str) -> str:
    """``text`` with the sign for minus as a dash."""
    return text.replace("\u2212", "-").replace("\u2013", "-")


def wiring_of(work: Work, name: str) -> Wiring:
    """The wiring the netlist ``name`` defines.

    Raises:
        WorkError: it is not a netlist that is read whole.
    """
    data = work.read(name)
    try:
        strict = parse_netlist(data, name)
    except ManualError as exc:
        raise WorkError(str(exc)) from None
    root = _tree(data.decode("utf-8"))
    parts: list[WiredPart] = []
    for listed in root.all("components"):
        for one in listed.all("comp"):
            fields = _fields(one)
            source = next(iter(one.all("libsource")), None)
            symbol = None if source is None else f"{source.text('lib')}:{source.text('part')}"
            ref = one.text("ref")
            if ref is None:
                msg = f"the netlist {name} has a component with no reference"
                raise WorkError(msg)
            parts.append(
                WiredPart(
                    ref=ref,
                    value=one.text("value"),
                    description=one.text("description"),
                    part_number=fields.get("MPN"),
                    maker=fields.get("Maker") or fields.get("Manufacturer"),
                    symbol=symbol,
                    place=work.place(name, one.line),
                )
            )
    nets: list[WiredNet] = []
    for listed in root.all("nets"):
        for net in listed.all("net"):
            title = str(net.text("name"))
            pins: list[WiredPin] = []
            for node in net.all("node"):
                pin = str(node.text("pin"))
                label = label_of(node.text("pinfunction"), pin)
                pins.append(
                    WiredPin(
                        ref=str(node.text("ref")),
                        pin=pin,
                        label=label,
                        colour=colour_of(label),
                        kind=node.text("pintype"),
                        place=work.place(name, node.line),
                    )
                )
            power = any((one.kind or "").startswith("power_") for one in pins)
            nets.append(
                WiredNet(
                    name=title,
                    form="open" if len(pins) < 2 else "wire" if len(pins) == 2 else "joint",  # noqa: PLR2004
                    pins=tuple(pins),
                    feeds=power and len(pins) > 1 and not returns(title),
                    volts=volts_of(title),
                    place=work.place(name, net.line),
                )
            )
    if [(n.name, [(p.ref, p.pin) for p in n.pins]) for n in nets] != [
        (n.name, [(p.ref, p.pin) for p in n.pins]) for n in strict
    ]:
        msg = f"the netlist {name} reads as two different wirings"
        raise WorkError(msg)
    known = {one.ref for one in parts}
    marks = known | {pin.pin for net in nets for pin in net.pins}
    if any(_MARK.fullmatch(one) is None for one in marks):
        msg = f"the netlist {name} has a part or a pin whose mark is no short code"
        raise WorkError(msg)
    lost = sorted({pin.ref for net in nets for pin in net.pins} - known)
    if lost or len(known) != len(parts):
        msg = f"the netlist {name} wires a part it does not list, or lists one twice"
        raise WorkError(msg)
    return Wiring(parts=tuple(parts), nets=tuple(nets), place=work.place(name))
