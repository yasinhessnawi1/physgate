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

**Its name** (:func:`exported`, :func:`to_name`). Where two modules of a run export a netlist of
one name, the folder a manual is assembled from holds each as its module's name,
:data:`OF_MODULE` and its own name. The command that lays the folder out and the manual that
reads it both take the rules of these names from here, so what the one says is what the other
does.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from physgate.build.manual.errors import ManualError

NET = ".net"
#: A netlist's name where no close-out names it: any one file name the record of inputs can
#: hold, since a module's export is named by its own tool and not by a close-out.
NET_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}")
#: What stands between a module's name and a netlist's own, where two modules export one name.
OF_MODULE = "--"
#: A name a close-out can give (:data:`physgate.build.manual.closeout.PartName`).
_CLOSEOUT_NAME = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}")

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


@dataclass(frozen=True)
class Exported:
    """A netlist's own name, and the module directories its name in the folder starts with.

    More than one only where two directories of the plan have one last name.
    """

    own: str
    modules: tuple[str, ...]


def exported(held: list[str], directories: tuple[str, ...]) -> dict[str, Exported]:
    """Each netlist the folder holds with its module's name in front, by its name there.

    Read from the names alone: a netlist's starts with the last name of a module directory of the
    plan and :data:`OF_MODULE`, and another's, with another module's name, ends in the same own
    name (in any letter case). A lone name that only looks so is a netlist's own.
    """
    split: dict[str, dict[str, Exported]] = {}
    for name in (one.removesuffix(NET) for one in held if one.endswith(NET)):
        for last in dict.fromkeys(place.rpartition("/")[2] for place in directories):
            own = name.removeprefix(f"{last}{OF_MODULE}")
            if own and own != name:
                places = tuple(p for p in directories if p.rpartition("/")[2] == last)
                split.setdefault(name, {})[last] = Exported(own, places)
    shared: dict[str, set[str]] = {}
    for ways in split.values():
        for last, one in ways.items():
            shared.setdefault(one.own.casefold(), set()).add(last)
    return {
        name: one
        for name, ways in split.items()
        for one in ways.values()
        if len(shared[one.own.casefold()]) > 1
    }


def to_name(names: list[str]) -> str:
    """What a close-out that gave the name these netlists share is told to do instead.

    A close-out's names have no capital, no point and a shorter bound than a file's, so one of
    these may be a name no close-out can give: it is said to be, and never told to be given.
    """
    can = [name for name in names if _CLOSEOUT_NAME.fullmatch(name)]
    cannot = [name for name in names if name not in can]
    said = [f"name {' or '.join(can)}"] if can else []
    if cannot:
        said.append(
            f"no close-out can name {' or '.join(cannot)} (a name there is at most 64 lower-case "
            "letters, digits, - and _), so leave that netlist out and leave one component without "
            "a close-out: once every component has one, a netlist that none names is refused"
        )
    return "; ".join(said)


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
