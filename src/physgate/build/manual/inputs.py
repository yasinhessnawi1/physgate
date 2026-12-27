"""The folder a manual is assembled from, read whole, every input named, and nothing passed over.

The folder::

    events.jsonl                       the run's event log: its components and each decision
    price_sheet.json                   the price sheet the bill of materials is checked against
    quantities.json                    optional: the quantity needed per part, as a person states it
    closeouts/<node id>.json           optional: a component's close-out
    drawings/<part>/<part>.drawing.json  a drawing's record, and beside it the SVG it names
    drawings/<part>/<part>.release.json  optional: a copy of the drawing's release
    wiring/<name>.net                  a netlist

**Close-outs are optional, one by one.** No step of a run writes one, so a run's own folder
holds none. A component with no close-out is printed with no notes recorded, its place in the
assembly order is said to be not recorded, and nothing is implied of it. A close-out that is
there means what it always did: every drawing and netlist it names must be in the folder.

**A drawing or a netlist no close-out names.** Where every component has a close-out, the
close-outs account for the whole folder, and one that none of them names is refused: an input
nobody accounts for is one the document would pass over. Where a component has no close-out,
the folder may hold what that component's close-out would have named, so such a drawing or
netlist is read and shown as the folder holds it, with no component given: the event log and a
drawing's record name no component for it, and the manual does not guess one.

Every input the manual needs and does not find is named and refused, never left out of the
document: a drawing or a netlist a close-out names and the folder does not hold, a drawing's
folder with no record, an SVG that is not the one its drawing's record names, a design with an
electrical component and no netlist. So is a close-out of a component the plan does not list,
and a name among the drawings or the wiring that is no part's or no netlist's. Where two modules
of the run export a netlist of one name, the folder holds each with its module's name in front
(:data:`OF_MODULE`): the manual says whose it is, and a close-out that gives the name they share
is refused, since it does not say which of them it means. A file that is a
link is refused.

**Whether a drawing is released** is the approval queue's to say, of the run named where the
manual is assembled, for exactly the record's bytes read here (:mod:`.release_state`). The
queue's answer is handed in; nothing in this module reaches the queue. The run named must be
the run of the folder's event log. A release file beside a drawing is named among the inputs
because it is in the folder, and is never the answer.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from pydantic import ValidationError

from physgate.build.bom.check import (
    Line,
    LineResult,
    check_lines,
    counted_by_the_plan,
    lines_of,
)
from physgate.build.bom.sheet import Header, Quantities, Sheet
from physgate.build.drawings.record import RecordError, load_drawing
from physgate.build.manual.closeout import MAX_CLOSEOUT_BYTES, CloseOut, parse_closeout
from physgate.build.manual.errors import ManualError, first_problem
from physgate.build.manual.netlist import MAX_NETLIST_BYTES, Net, parse_netlist
from physgate.build.manual.order import Order, order_of
from physgate.build.manual.record import Input, Role, input_of
from physgate.build.manual.release_state import Queue, Release, Standing, release_of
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
_NET = ".net"
#: A part's name, as a close-out and a drawing's record spell one: what an entry among the
#: drawings is held to where no close-out names it.
_NAME = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}")
#: A netlist's name where no close-out names it: any one file name the record of inputs can
#: hold, since a module's export is named by its own tool and not by a close-out.
_NET_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}")
#: What stands between a module's name and a netlist's own, where two modules export one name.
OF_MODULE = "--"


@dataclass(frozen=True)
class Drawing:
    """One drawing as the manual shows it: by reference to its SVG, with its release state."""

    part: str
    #: The component whose close-out names the drawing; ``None`` where no close-out does.
    component: str | None
    record_file: str
    svg_file: str
    svg_size: int
    svg_sha256: str
    geometry_hash: str
    release: Release


@dataclass(frozen=True)
class Exported:
    """A netlist's own name, and the module directories its name in the folder starts with.

    More than one only where two directories of the plan have one last name.
    """

    own: str
    modules: tuple[str, ...]


@dataclass(frozen=True)
class Netlist:
    """One netlist, the component whose close-out names it, and its nets."""

    name: str
    #: The component whose close-out names the netlist; ``None`` where no close-out does.
    component: str | None
    file: str
    sha256: str
    nets: tuple[Net, ...]
    #: Whose export it is, where the folder holds it with its module's name in front.
    exported: Exported | None = None


@dataclass(frozen=True)
class Inputs:
    """Everything the manual is assembled from, read and checked."""

    run_id: str
    components: tuple[Component, ...]
    choices: dict[str, str]
    results: tuple[LineResult, ...]
    sheet: Header
    quantities_by: str | None
    #: The close-outs the folder holds, in the plan's order: not every component has one.
    closeouts: tuple[CloseOut, ...]
    #: The id of the run whose approval queue was asked, or ``None`` where no run was named.
    asked_run: str | None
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


def _run(
    reader: _Reader,
) -> tuple[str, tuple[Component, ...], dict[str, str], tuple[Line, ...], tuple[str, ...]]:
    """The run's id, components, choices and lines, and the module directories of its plan."""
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
                "the run's log lists no components (the run did not ask which parts a person "
                "has, or has no decomposition yet); the manual is assembled per component"
            )
            raise ManualError(msg)
        choices: dict[str, str] = {node: held.choice for node, held in parts_choices(state).items()}
        lines = lines_of(state)
        directories = tuple(dict.fromkeys(s.plan.module_dir for s in state.subtasks.values()))
    except OrchestratorError as exc:
        msg = f"the event log cannot be read as a run: {exc}"
        raise ManualError(msg) from None
    return log[0].run_id, state.components, choices, lines, directories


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
        counted = counted_by_the_plan(lines, given.quantities)
        if counted:
            msg = f"{QUANTITIES} names a line the run's plan already counts: {', '.join(counted)}"
            raise ManualError(msg)
    quantities = {} if given is None else dict(given.quantities)
    results = check_lines(lines, sheet, quantities)
    return results, sheet.header, None if given is None else given.stated_by


def _closeouts(reader: _Reader, components: tuple[Component, ...]) -> tuple[CloseOut, ...]:
    """The close-outs the folder holds, in the plan's order; a component may have none."""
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
        data = reader.bytes_of(name, "close-out", MAX_CLOSEOUT_BYTES, needed=False)
        if data is None:
            continue
        closeout = parse_closeout(data, name)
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


def _asked(queue: Queue, path: Path, name: str) -> Standing:
    try:
        return queue.ask(path)
    except (OrchestratorError, RecordError) as exc:
        msg = f"the approval queue of the run named cannot be asked about {name}: {exc}"
        raise ManualError(msg) from None


def _drawing(reader: _Reader, part: str, component: str | None, queue: Queue | None) -> Drawing:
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
    # The copy beside the record is an input because it is in the folder; it is not parsed
    # here and never decides: the queue's answer does, held to the bytes read above.
    release_name = f"{folder}/{part}.release.json"
    copy = reader.bytes_of(release_name, "drawing release", MAX_DRAWING_BYTES, needed=False)
    release = release_of(
        part,
        hashlib.sha256(data).hexdigest(),
        None if queue is None else _asked(queue, path, name),
        run_id="" if queue is None else queue.run_id,
        file_beside=copy is not None,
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


def _unnamed(held: list[str], named: set[str], *, all_closed_out: bool, refusal: str) -> list[str]:
    """What the folder holds and no close-out names: refused where the close-outs are whole."""
    unnamed = sorted(set(held) - named)
    if unnamed and all_closed_out:
        msg = f"{refusal}: {', '.join(unnamed)}"
        raise ManualError(msg)
    return unnamed


def _drawings(
    reader: _Reader, closeouts: tuple[CloseOut, ...], queue: Queue | None, *, all_closed_out: bool
) -> tuple[Drawing, ...]:
    owner = _named_once(closeouts, "drawings")
    unnamed = _unnamed(
        reader.entries(DRAWINGS),
        set(owner),
        all_closed_out=all_closed_out,
        refusal=f"{DRAWINGS} holds a drawing no close-out names",
    )
    odd = [one for one in unnamed if _NAME.fullmatch(one) is None]
    if odd:
        msg = f"{DRAWINGS} holds what is no drawing's folder by its name: {', '.join(odd)}"
        raise ManualError(msg)
    named = [
        _drawing(reader, part, closeout.component, queue)
        for closeout in closeouts
        for part in sorted(closeout.drawings)
    ]
    return (*named, *(_drawing(reader, part, None, queue) for part in unnamed))


def _exported(held: list[str], directories: tuple[str, ...]) -> dict[str, Exported]:
    """Each netlist the folder holds with its module's name in front, by its name there.

    Read from the names alone: a netlist's starts with the last name of a module directory of the
    plan and :data:`OF_MODULE`, and another's, with another module's name, ends in the same own
    name (in any letter case). A lone name that only looks so is a netlist's own.
    """
    split: dict[str, dict[str, Exported]] = {}
    for name in (one.removesuffix(_NET) for one in held if one.endswith(_NET)):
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


def _refuse_a_shared_name(
    closeouts: tuple[CloseOut, ...], held: list[str], exported: dict[str, Exported]
) -> None:
    """Refuse a close-out that names a netlist by the name two modules' netlists share."""
    for closeout in closeouts:
        for name in closeout.netlists:
            alike = [n for n, one in exported.items() if one.own.casefold() == name.casefold()]
            if alike and f"{name}{_NET}" not in held:
                msg = (
                    f"the close-out of {closeout.component} names the netlist {name}, which more "
                    f"than one module exports: it has to name {' or '.join(sorted(alike))}"
                )
                raise ManualError(msg)


def _netlist(
    reader: _Reader, name: str, component: str | None, exported: Exported | None
) -> Netlist:
    file = f"{WIRING}/{name}{_NET}"
    data = reader.needed(file, "netlist", MAX_NETLIST_BYTES)
    return Netlist(
        name=name,
        component=component,
        file=file,
        sha256=input_of(data, file, "netlist").sha256,
        nets=parse_netlist(data, file),
        exported=exported,
    )


def _netlists(
    reader: _Reader,
    closeouts: tuple[CloseOut, ...],
    components: tuple[Component, ...],
    directories: tuple[str, ...],
    *,
    all_closed_out: bool,
) -> tuple[Netlist, ...]:
    owner = _named_once(closeouts, "netlists")
    held = reader.entries(WIRING)
    exported = _exported(held, directories)
    _refuse_a_shared_name(closeouts, held, exported)
    unnamed = _unnamed(
        held,
        {f"{name}{_NET}" for name in owner},
        all_closed_out=all_closed_out,
        refusal=f"{WIRING} holds what no close-out names as a netlist",
    )
    odd = [
        one
        for one in unnamed
        if not one.endswith(_NET) or _NET_NAME.fullmatch(one.removesuffix(_NET)) is None
    ]
    if odd:
        msg = f"{WIRING} holds what is no netlist by its name: {', '.join(odd)}"
        raise ManualError(msg)
    electrical = [one.node for one in components if one.domain == "electrical"]
    if electrical and not owner and not unnamed:
        msg = (
            "no wiring definition: the plan has electrical components "
            f"({', '.join(electrical)}), no close-out names a netlist and the folder holds none"
        )
        raise ManualError(msg)
    named = [
        _netlist(reader, name, closeout.component, exported.get(name))
        for closeout in closeouts
        for name in sorted(closeout.netlists)
    ]
    rest = [one.removesuffix(_NET) for one in unnamed]
    return (*named, *(_netlist(reader, name, None, exported.get(name)) for name in rest))


def read_inputs(folder: Path, *, queue: Queue | None = None) -> Inputs:
    """Every input of the manual in ``folder``, read and checked against one another.

    ``queue`` is the approval queue of the run named, asked once per drawing whether it is
    released; with none, no drawing is released and the document says the queue was not asked.

    Raises:
        ManualError: an input is missing, unreadable, a link or not what it should be; the run
            named is not the folder's run, or its queue cannot be asked; the message names it.
    """
    if folder.is_symlink() or not folder.is_dir():
        msg = "the folder to assemble from is not a folder"
        raise ManualError(msg)
    reader = _Reader(folder)
    run_id, components, choices, lines, directories = _run(reader)
    if queue is not None and queue.run_id != run_id:
        msg = (
            f"the run named is {queue.run_id} and the folder's records are of run {run_id}: "
            "another run's approval queue says nothing of these drawings"
        )
        raise ManualError(msg)
    results, header, quantities_by = _bom(reader, lines)
    closeouts = _closeouts(reader, components)
    closed_out = {one.component for one in closeouts}
    without = tuple(one.node for one in components if one.node not in closed_out)
    drawings = _drawings(reader, closeouts, queue, all_closed_out=not without)
    netlists = _netlists(reader, closeouts, components, directories, all_closed_out=not without)
    return Inputs(
        run_id=run_id,
        components=components,
        choices=choices,
        results=results,
        sheet=header,
        quantities_by=quantities_by,
        closeouts=closeouts,
        asked_run=None if queue is None else queue.run_id,
        drawings=drawings,
        netlists=netlists,
        order=order_of(closeouts, without),
        read=tuple(reader.read),
    )
