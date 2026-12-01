"""The wiring a netlist defines: each net by name, and the pins it connects.

The netlist is KiCad's S-expression export as the circuit helper writes it beside a schematic
(``exports/<name>.net``). It is read here as one expression, strictly and with bounds: lists in
parentheses that all close, strings in double quotes (a backslash escapes the character after
it), words of printable ASCII, and nothing after the outermost list. Of it only the nets are
taken: ``(nets (net (code "1") (name "/A") (node (ref "R1") (pin "1") (pinfunction "A")) ...))``.
A net has one code and one name; a node one reference and one pin, and at most one pin function.
Anything else the export holds (the design, the components, the libraries) is left as it is.

A netlist that cannot be read so is refused, never shown in part: a wiring table with nets
missing would read as a complete one.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from physgate.build.manual.errors import ManualError

#: The most a netlist may hold before it is read: the cap a module's committed netlist is held to.
MAX_NETLIST_BYTES = 1_000_000
#: The deepest a netlist's lists may nest.
MAX_DEPTH = 64
#: One token: space, an opening or a closing parenthesis, a quoted string, a word, or anything
#: else, which no netlist holds outside a string.
_TOKEN = re.compile(r'(\s+)|(\()|(\))|("(?:[^"\\]|\\.)*")|([!#-\'*-~]+)|(.)', re.DOTALL)
_SPACE, _OPEN, _CLOSE, _STRING, _WORD, _OTHER = range(1, 7)
_ESCAPE = re.compile(r"\\(.)", re.DOTALL)
#: A control character, which no name or pin in a wiring table may hold.
_CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f\u2028\u2029]")

Expression = str | list["Expression"]


@dataclass(frozen=True)
class Pin:
    """One pin a net connects: the part's reference, the pin, and the pin's function if named."""

    ref: str
    pin: str
    function: str | None


@dataclass(frozen=True)
class Net:
    """One net: its code, its name and the pins it connects, in the netlist's order."""

    code: str
    name: str
    pins: tuple[Pin, ...]


def _refuse(name: str, why: str) -> ManualError:
    return ManualError(f"the netlist {name} is not one this manual reads: {why}")


def _parse(text: str, name: str) -> Expression:
    """The one expression ``text`` holds."""
    stack: list[list[Expression]] = []
    root: Expression | None = None
    for token in _TOKEN.finditer(text):
        kind = token.lastindex
        if kind == _SPACE:
            continue
        if kind == _OTHER or (not stack and (kind != _OPEN or root is not None)):
            raise _refuse(name, "it is not one expression of lists, strings and words")
        if kind == _OPEN:
            if len(stack) >= MAX_DEPTH:
                raise _refuse(name, f"its lists nest deeper than {MAX_DEPTH}")
            stack.append([])
        elif kind == _CLOSE:
            done = stack.pop()
            if stack:
                stack[-1].append(done)
            else:
                root = done
        elif kind == _STRING:
            stack[-1].append(_ESCAPE.sub(r"\1", token.group()[1:-1]))
        else:
            stack[-1].append(token.group())
    if stack or root is None:
        raise _refuse(name, "a list does not close")
    return root


def _heads(expression: Expression, head: str) -> list[list[Expression]]:
    """The lists directly inside ``expression`` headed by the word ``head``."""
    if not isinstance(expression, list):
        return []
    return [one for one in expression[1:] if isinstance(one, list) and one[:1] == [head]]


def _one_text(expression: list[Expression], field: str, name: str, *, needed: bool) -> str | None:
    """The one text of the field ``field`` inside ``expression``."""
    found = _heads(expression, field)
    if not found and not needed:
        return None
    if len(found) != 1 or len(found[0]) != 2 or not isinstance(found[0][1], str):  # noqa: PLR2004
        raise _refuse(name, f"a {expression[0]} has not exactly one {field}")
    value = found[0][1]
    if not value or _CONTROL.search(value):
        raise _refuse(name, f"a {expression[0]}'s {field} is empty or holds a control character")
    return value


def parse_netlist(data: bytes, name: str) -> tuple[Net, ...]:
    """The nets of the KiCad netlist in ``data``, read from the file ``name``.

    Raises:
        ManualError: it is over the bound, not UTF-8, not one expression, not a KiCad export
            of version ``E``, or a net or a node is not as KiCad writes one.
    """
    if len(data) > MAX_NETLIST_BYTES:
        raise _refuse(name, f"it is over {MAX_NETLIST_BYTES} bytes")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        raise _refuse(name, "it is not UTF-8") from None
    root = _parse(text, name)
    if not isinstance(root, list) or root[:1] != ["export"]:
        raise _refuse(name, "it is not a KiCad export")
    if _one_text(root, "version", name, needed=True) != "E":
        raise _refuse(name, 'its version is not "E"')
    nets = _heads(root, "nets")
    if len(nets) != 1:
        raise _refuse(name, "it has not exactly one list of nets")
    held: list[Net] = []
    for net in nets[0][1:]:
        if not isinstance(net, list) or net[:1] != ["net"]:
            raise _refuse(name, "its list of nets holds something that is not a net")
        pins = tuple(
            Pin(
                ref=str(_one_text(node, "ref", name, needed=True)),
                pin=str(_one_text(node, "pin", name, needed=True)),
                function=_one_text(node, "pinfunction", name, needed=False),
            )
            for node in _heads(net, "node")
        )
        held.append(
            Net(
                code=str(_one_text(net, "code", name, needed=True)),
                name=str(_one_text(net, "name", name, needed=True)),
                pins=pins,
            )
        )
    names = [net.name for net in held]
    if len(set(names)) != len(names):
        raise _refuse(name, "two nets have one name")
    return tuple(held)
