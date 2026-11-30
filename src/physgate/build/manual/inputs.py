"""The folder a manual is assembled from, read whole, every input named, and nothing passed over.

The folder::

    events.jsonl                       the run's event log: its components and each decision
    price_sheet.json                   the price sheet the bill of materials is checked against
    quantities.json                    optional: the quantity needed per part, as a person states it
    closeouts/<node id>.json           one close-out per component of the plan
    drawings/<part>/<part>.drawing.json  a drawing's record, and beside it the SVG it names
    drawings/<part>/<part>.release.json  optional: the drawing's release
    wiring/<name>.net                  a netlist a close-out names

Every input the manual needs and does not find is named and refused, never left out of the
document: a component of the plan with no close-out, a drawing or a netlist a close-out names
and the folder does not hold, an SVG that is not the one its drawing's record names, a design
with an electrical component and no netlist. So is what the folder holds and no close-out names
(a drawing's folder, a netlist, a close-out of a component the plan does not list): an input
nobody accounts for is one the document would pass over. A file that is a link is refused.
Only the quantities and a drawing's release may be absent, and the document says so where they
would be.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from pydantic import ValidationError

from physgate.build.bom.check import Line, LineResult, check_lines, lines_of
from physgate.build.bom.sheet import Header, Quantities, Sheet
from physgate.build.drawings.record import RecordError, load_drawing
from physgate.build.manual.closeout import MAX_CLOSEOUT_BYTES, CloseOut, parse_closeout
from physgate.build.manual.errors import ManualError, first_problem
from physgate.build.manual.netlist import MAX_NETLIST_BYTES, Net, parse_netlist
from physgate.build.manual.order import Order, order_of
from physgate.build.manual.record import Input, Role, input_of
from physgate.build.manual.release_state import Release, release_of
from physgate.orchestrator.events import parse_events
from physgate.orchestrator.exceptions import OrchestratorError
from physgate.orchestrator.parts import parts_choices
from physgate.orchestrator.replay import replay

if TYPE_CHECKING:
    from physgate.orchestrator.plan import Component

EVENTS = "events.jsonl"
SHEET = "price_sheet.json"
QUANTITIES = "quantities.json"
CLOSEOUTS = "closeouts"
DRAWINGS = "drawings"
WIRING = "wiring"
#: The most any one input may hold before it is read: the event log's bound, the largest.
MAX_INPUT_BYTES = 256 << 20
#: The most a drawing's record, its SVG or its release may hold.
MAX_DRAWING_BYTES = 8 << 20
MAX_SHEET_BYTES = 8 << 20


@dataclass(frozen=True)
class Drawing:
    """One drawing as the manual shows it: by reference to its SVG, with its release state."""

    part: str
    component: str
    record_file: str
    svg_file: str
    svg_size: int
    svg_sha256: str
    geometry_hash: str
    release: Release


@dataclass(frozen=True)
class Netlist:
    """One netlist, the component whose close-out names it, and its nets."""

    name: str
    component: str
    file: str
    sha256: str
    nets: tuple[Net, ...]


@dataclass(frozen=True)
class Inputs:
    """Everything the manual is assembled from, read and checked."""

    run_id: str
    components: tuple[Component, ...]
    choices: dict[str, str]
    results: tuple[LineResult, ...]
    sheet: Header
    quantities_by: str | None
    closeouts: tuple[CloseOut, ...]
    drawings: tuple[Drawing, ...]
    netlists: tuple[Netlist, ...]
    order: Order
    read: tuple[Input, ...]


class _Reader:
    """Reads the folder's files, each once, and keeps each as the record names it."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.read: list[Input] = []

    def bytes_of(self, name: str, role: Role, limit: int, *, needed: bool = True) -> bytes | None:
        """The bytes of the input ``name``, or ``None`` if it is optional and absent."""
        path = self.folder / name
        try:
            if path.is_symlink():
                msg = f"the input {name} ({role}) is a link; the manual reads no link"
                raise ManualError(msg)
            if not path.exists() and not needed:
                return None
            if not path.is_file():
                msg = f"the input {name} ({role}) is missing"
                raise ManualError(msg)
            if path.stat().st_size > limit:
                msg = f"the input {name} ({role}) is over {limit} bytes"
                raise ManualError(msg)
            data = path.read_bytes()
        except OSError as exc:
            msg = f"the input {name} ({role}) cannot be read: {exc.strerror}"
            raise ManualError(msg) from None
        self.read.append(input_of(data, name, role))
        return data

    def needed(self, name: str, role: Role, limit: int) -> bytes:
        """The bytes of the input ``name``, which must be there."""
        data = self.bytes_of(name, role, limit)
        assert data is not None
        return data

    def entries(self, directory: str) -> list[str]:
        """The names directly inside the folder's ``directory``, none if it is not there."""
        path = self.folder / directory
        if path.is_symlink():
            msg = f"the folder {directory} is a link; the manual reads no link"
            raise ManualError(msg)
        if not path.exists():
            return []
        if not path.is_dir():
            msg = f"{directory} is not a folder"
            raise ManualError(msg)
        return sorted(one.name for one in path.iterdir())


def _run(reader: _Reader) -> tuple[str, tuple[Component, ...], dict[str, str], tuple[Line, ...]]:
    raw = reader.needed(EVENTS, "event log", MAX_INPUT_BYTES)
    if raw and not raw.endswith(b"\n"):
        msg = f"the event log's last line is cut mid-write: {EVENTS} is not a whole record"
        raise ManualError(msg)
    try:
        log = parse_events(raw, log=EVENTS)
        if not log:
            msg = f"{EVENTS} holds no line: it is not a run"
            raise ManualError(msg)
        state = replay(log)
        if state.components is None:
            msg = (
                "the run lists no components (it did not ask which parts a person has); the "
                "manual is assembled per component"
            )
            raise ManualError(msg)
        choices: dict[str, str] = {node: held.choice for node, held in parts_choices(state).items()}
        lines = lines_of(state)
    except OrchestratorError as exc:
        msg = f"the event log cannot be read as a run: {exc}"
        raise ManualError(msg) from None
    return log[0].run_id, state.components, choices, lines


def _bom(
    reader: _Reader, lines: tuple[Line, ...]
) -> tuple[tuple[LineResult, ...], Header, str | None]:
    data = reader.needed(SHEET, "price sheet", MAX_SHEET_BYTES)
    try:
        sheet = Sheet.model_validate_json(data)
    except ValidationError as exc:
        msg = f"{SHEET} is not a price sheet the check reads ({first_problem(exc)})"
        raise ManualError(msg) from None
    given_bytes = reader.bytes_of(QUANTITIES, "quantities", MAX_SHEET_BYTES, needed=False)
    given = None
    if given_bytes is not None:
        try:
            given = Quantities.model_validate_json(given_bytes)
        except ValidationError as exc:
            msg = f"{QUANTITIES} is not a quantities file the check reads ({first_problem(exc)})"
            raise ManualError(msg) from None
        strays = sorted(set(given.quantities) - {line.node for line in lines})
        if strays:
            msg = f"{QUANTITIES} names a part that is no line of the run: {', '.join(strays)}"
            raise ManualError(msg)
    quantities = {} if given is None else dict(given.quantities)
    results = check_lines(lines, sheet, quantities)
    return results, sheet.header, None if given is None else given.stated_by


def _closeouts(reader: _Reader, components: tuple[Component, ...]) -> tuple[CloseOut, ...]:
    planned = [one.node for one in components]
    held = reader.entries(CLOSEOUTS)
    strays = sorted(set(held) - {f"{node}.json" for node in planned})
    if strays:
        msg = (
            f"{CLOSEOUTS} holds what is no close-out of a component of the plan: "
            f"{', '.join(strays)}"
        )
        raise ManualError(msg)
    found: list[CloseOut] = []
    for node in planned:
        name = f"{CLOSEOUTS}/{node}.json"
        closeout = parse_closeout(reader.needed(name, "close-out", MAX_CLOSEOUT_BYTES), name)
        if closeout.component != node:
            msg = f"{name} is the close-out of {closeout.component}, not of {node}"
            raise ManualError(msg)
        found.append(closeout)
    return tuple(found)


def _named_once(closeouts: tuple[CloseOut, ...], field: str) -> dict[str, str]:
    """Each name ``field`` lists across the close-outs, and the component that names it."""
    owner: dict[str, str] = {}
    for closeout in closeouts:
        for name in getattr(closeout, field):
            if name in owner:
                msg = f"{name} is named in the {field} of {owner[name]} and {closeout.component}"
                raise ManualError(msg)
            owner[name] = closeout.component
    return owner


def _drawing(reader: _Reader, part: str, component: str) -> Drawing:
    folder = f"{DRAWINGS}/{part}"
    name = f"{folder}/{part}.drawing.json"
    data = reader.needed(name, "drawing record", MAX_DRAWING_BYTES)
    path = reader.folder / name
    try:
        record = load_drawing(path)
        again = path.read_bytes()
    except (RecordError, OSError) as exc:
        msg = f"{name} is not a drawing's record: {exc}"
        raise ManualError(msg) from None
    if again != data:
        msg = f"{name} changed while it was read"
        raise ManualError(msg)
    if record.part != part:
        msg = f"{name} is the drawing of {record.part}, not of {part}"
        raise ManualError(msg)
    svg = record.files.svg
    svg_name = f"{folder}/{svg.file}"
    svg_data = reader.needed(svg_name, "drawing svg", MAX_DRAWING_BYTES)
    held = input_of(svg_data, svg_name, "drawing svg")
    if held.size.value != svg.size.value or held.sha256 != svg.sha256:
        msg = f"{svg_name} is not the SVG its drawing's record names (its size or sha256 differ)"
        raise ManualError(msg)
    release_name = f"{folder}/{part}.release.json"
    release = release_of(
        data,
        reader.bytes_of(release_name, "drawing release", MAX_DRAWING_BYTES, needed=False),
        release_name,
    )
    return Drawing(
        part=part,
        component=component,
        record_file=name,
        svg_file=svg_name,
        svg_size=svg.size.value,
        svg_sha256=svg.sha256,
        geometry_hash=record.geometry_hash,
        release=release,
    )


def _drawings(reader: _Reader, closeouts: tuple[CloseOut, ...]) -> tuple[Drawing, ...]:
    owner = _named_once(closeouts, "drawings")
    strays = sorted(set(reader.entries(DRAWINGS)) - set(owner))
    if strays:
        msg = f"{DRAWINGS} holds a drawing no close-out names: {', '.join(strays)}"
        raise ManualError(msg)
    return tuple(
        _drawing(reader, part, closeout.component)
        for closeout in closeouts
        for part in sorted(closeout.drawings)
    )


def _netlists(
    reader: _Reader, closeouts: tuple[CloseOut, ...], components: tuple[Component, ...]
) -> tuple[Netlist, ...]:
    owner = _named_once(closeouts, "netlists")
    strays = sorted(set(reader.entries(WIRING)) - {f"{name}.net" for name in owner})
    if strays:
        msg = f"{WIRING} holds what no close-out names as a netlist: {', '.join(strays)}"
        raise ManualError(msg)
    electrical = [one.node for one in components if one.domain == "electrical"]
    if electrical and not owner:
        msg = (
            "no wiring definition: the plan has electrical components "
            f"({', '.join(electrical)}) and no close-out names a netlist"
        )
        raise ManualError(msg)
    found: list[Netlist] = []
    for closeout in closeouts:
        for name in sorted(closeout.netlists):
            file = f"{WIRING}/{name}.net"
            data = reader.needed(file, "netlist", MAX_NETLIST_BYTES)
            found.append(
                Netlist(
                    name=name,
                    component=closeout.component,
                    file=file,
                    sha256=input_of(data, file, "netlist").sha256,
                    nets=parse_netlist(data, file),
                )
            )
    return tuple(found)


def read_inputs(folder: Path) -> Inputs:
    """Every input of the manual in ``folder``, read and checked against one another.

    Raises:
        ManualError: an input is missing, unreadable, a link, not what it should be, or not
            accounted for by a close-out; the message names it.
    """
    if folder.is_symlink() or not folder.is_dir():
        msg = "the folder to assemble from is not a folder"
        raise ManualError(msg)
    reader = _Reader(folder)
    run_id, components, choices, lines = _run(reader)
    results, header, quantities_by = _bom(reader, lines)
    closeouts = _closeouts(reader, components)
    drawings = _drawings(reader, closeouts)
    netlists = _netlists(reader, closeouts, components)
    return Inputs(
        run_id=run_id,
        components=components,
        choices=choices,
        results=results,
        sheet=header,
        quantities_by=quantities_by,
        closeouts=closeouts,
        drawings=drawings,
        netlists=netlists,
        order=order_of(closeouts),
        read=tuple(reader.read),
    )
