"""The operator UI's what-if of a run's own design: two reads that compute, and write nothing.

A finished run's design has one code model: the control law the whole-design export wrote as
lines, stepped in time on a stated plant (:mod:`physgate.whatif.whole_design`). These routes
show the operator what that model gives with other parameters, always labelled a what-if.

- the form: whether the run's export lies where this server looks, and if so the closed list
  of parameters that may be changed, each with its value, its unit and its domain;
- one what-if: the model stepped once as exported and once with the changes the request's
  path names, answered as the what-if record's own canonical bytes.

**Where the export is looked for.** The whole-design export is never written inside a run, by
its own rule. So it is looked for beside the run directory, in the run's own root: a folder
named after the run with :data:`EXPORT_SUFFIX` added, holding the answer under
:data:`ANSWER_NAME` and the export's record under :data:`RECORD_NAME`. That folder holds no
run configuration, so it is no run to any run route. Nothing is read anywhere else: no new
root and no new start option. A run with no such folder has no form, and the answer says so.

**The export must be this run's.** The export's record names the commit the law was read at:
the run's last merge. The run's event log is read, and an export whose commit is not the last
merge the log records is refused, so another run's export copied beside this one is not shown
as this run's design.

**Both routes are reads, and neither writes.** The what-if is computed in the server's own
process by code that is the standard library and pydantic alone: no process is started, no
numerical library is loaded, nothing is written (not into the run, not anywhere), and the
guard's read rule holds for the whole request. The cost of one what-if is bounded before any
step by the model's own work bound, from the export alone, and one what-if is computed at a
time: a second request that arrives while one runs is answered that the server is busy, so
requests cannot be stacked to hold the server's processor. The server answers each request in
its own thread, and a what-if is paced (:func:`paced`): after a few milliseconds of computing it
sleeps a little, so the interpreter is free for the server's other requests meanwhile, and it is
abandoned with a refusal, nothing made of it, once :data:`DEADLINE` seconds have passed on the
clock. No process is started for it.

**Only this server's own page starts one.** The route that computes is refused when a browser
says the request was made by another site's page, or by no page (an address typed or followed):
a page open in the operator's browser cannot keep the server computing. The form computes
nothing and is a read like any other.

**The plant is the evaluation's frozen plant**, never the run's own model of itself: the export
states a law and no plant. The form says which plant, and a plant file whose digest is not a
frozen plant's is refused by the model.

**What a request carries.** A what-if's changes are one path segment,
``name=value,name=value``, held to a closed pattern before anything is read: at most eight
changes, each a parameter's name and a decimal number. No unit is carried: a value is in the
parameter's own unit, which the form states. No file path is ever taken from a request, and no
answer names a place on the machine.
"""

from __future__ import annotations

import os
import re
import stat
import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path

import physgate.whatif.whole_design as whole_design
from physgate.orchestrator.events import Merged, read_events
from physgate.ui.exceptions import NotFoundError, PathRefusedError, UIError
from physgate.ui.readers import EVENTS, run_dir_of
from physgate.ui.routes import JSON_TYPE, PARAMETERS, Context, Response, json_response
from physgate.whatif.exceptions import (
    NOT_A_CHANGE,
    NOT_THE_SEALED_BYTES,
    OUTSIDE_THE_DOMAIN,
    WhatIfRefusedError,
)

#: What the folder of a run's export is named with, after the run directory's own name.
EXPORT_SUFFIX = ".whole-design"
#: The answer's and its record's names in that folder: the record's is the export's own rule.
ANSWER_NAME = "answer.json"
RECORD_NAME = f"{ANSWER_NAME}.record.json"

#: What the form answers when no export lies beside the run.
NO_EXPORT = (
    "No whole-design export lies beside this run, so there is no model of its design to step. "
    "Nothing makes one by itself, and no command of the app does: a person makes it after the "
    "run has finished, by calling the whole-design exporter (export_whole_run, in "
    "physgate.evaluation.whole.export) with the run's directory and its repository, and "
    "places its answer and the record beside it in a folder named after the run with "
    f"{EXPORT_SUFFIX} added."
)
#: What the form says of the plant, of what is stepped, and of the numbers' figures.
PLANT = (
    "The plant is the evaluation's frozen plant {version}, at its stated values. It is not "
    "this run's own model of itself: the export states a control law and no plant."
)
LANE = (
    "Only the nominal lane is stepped: the plant's stated values and the push at its nominal "
    "size. The evaluation's scored numbers come from the corners of the plant's ranges and a "
    "band of push sizes, so they are other numbers."
)
FIGURES = (
    "The numbers are given to what the model bears: the steady speed to 0.0001 m/s, the "
    "largest tilt to 0.1 deg and the instant of a fall to 0.01 s. The command is rounded to "
    "whole counts, so a difference in the last bit grows until a count flips, and the "
    "evaluation's own run moves its numbers by nearly that much when its tilt rate is moved by "
    "1e-12 rad/s. The curves are drawn as computed and are good to the same."
)
#: What a second what-if is told while one is being computed.
BUSY = "another what-if is being computed; ask again when it has answered"

#: A paced what-if computes for this long, s, then sleeps this long, s, so the server's other
#: threads have the interpreter; and it is abandoned once this long, s, has passed on the
#: clock. Measured on a laptop busy with other work (load average 13 to 17): a what-if at the
#: model's work bound took 0.44 s paced, and 44 reads of the run list asked meanwhile were
#: answered in 10 ms at the median and 19 ms at most (1.8 ms with nothing computing); unpaced,
#: 61 ms and 142 ms, and in an earlier measurement 254 ms. The real export's takes 0.06 s.
PACE_SLICE = 0.008
PACE_REST = 0.002
DEADLINE = 3.0

#: How a file of the export is opened: for reading, never through a link, never waiting.
OPEN_FLAGS = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC

#: The changes of one what-if as one path segment, by the route table's own pattern.
CHANGES = PARAMETERS["what_if_changes"]
_WHOLE = re.compile(r"^[+-]?[0-9]{1,18}$")

#: One what-if at a time in this process; never waited on.
_computing = threading.Lock()


@dataclass(frozen=True)
class _Asked:
    name: str
    value: float | int
    unit: str | None = None


def _bytes(context: Context, path: Path, most: int, what: str) -> bytes:
    """The bytes of the export's file at ``path``, from one open, at most ``most`` of them.

    Raises:
        PathRefusedError: the allowlist refuses it, or it is a link to another file.
        UIError: it is no regular file, is longer than ``most`` bytes, or cannot be read.
    """
    if context.allowlist.resolve(path) != path:
        msg = f"{what} is a link to another file"
        raise PathRefusedError(msg)
    try:
        fd = os.open(path, OPEN_FLAGS)
    except OSError as exc:
        msg = f"{what} could not be read"
        raise UIError(msg, reason=os.strerror(exc.errno or 0)) from None
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            msg = f"{what} is not a file"
            raise UIError(msg)
        data = b""
        while len(data) <= most:
            chunk = os.read(fd, most + 1 - len(data))
            if not chunk:
                break
            data += chunk
    except OSError as exc:
        msg = f"{what} could not be read"
        raise UIError(msg, reason=os.strerror(exc.errno or 0)) from None
    finally:
        os.close(fd)
    if len(data) > most:
        msg = f"{what} is longer than the {most} bytes read here"
        raise UIError(msg)
    return data


def _last_merge(context: Context, run_dir: Path) -> str | None:
    """The commit of the last merge the run's event log records, or None."""
    log = context.allowlist.resolve(run_dir / EVENTS)
    if not log.is_file():
        return None
    merges = [event.merge_commit for event in read_events(log) if isinstance(event, Merged)]
    return merges[-1] if merges else None


def _design(context: Context, params: Mapping[str, str]) -> whole_design.Design | None:
    """The design of the export beside the run a request names, or None when none lies there.

    Raises:
        NotFoundError: no run of that name.
        PathRefusedError, UIError: a file of the export cannot be read as one.
        WhatIfRefusedError: the export is not one the model runs, or is not this run's.
    """
    run_dir = Path(os.path.realpath(run_dir_of(context, params)))
    named = f"{run_dir.name}{EXPORT_SUFFIX}"
    folder = context.allowlist.resolve(run_dir.parent / named)
    # A link that lands elsewhere is no export of this run: the folder itself, by its own name.
    if folder != run_dir.parent / named or not folder.is_dir():
        return None
    if not os.path.lexists(folder / ANSWER_NAME):
        return None
    design = whole_design.read_design(
        _bytes(context, folder / ANSWER_NAME, whole_design.MAX_ANSWER_BYTES, "the export's answer"),
        _bytes(
            context,
            folder / RECORD_NAME,
            whole_design.MAX_EXPORT_RECORD_BYTES,
            "the export's record",
        ),
        whole_design.FROZEN_PLANT,
        answer_name=ANSWER_NAME,
        record_name=RECORD_NAME,
    )
    merged = _last_merge(context, run_dir)
    if merged is None or design.record.law_commit != merged:
        msg = (
            "the export beside this run is not this run's: its record names the commit its law "
            "was read at, and that is not the last merge this run's log records"
        )
        raise WhatIfRefusedError(NOT_THE_SEALED_BYTES, msg)
    return design


def _refused(exc: WhatIfRefusedError, status: int = 422) -> Response:
    return json_response({"error": str(exc), "kind": exc.kind}, status)


def form(context: Context, params: Mapping[str, str]) -> Response:
    """Whether the run has an export to step, and the closed list of what may be changed.

    A run with no export, and an export that is refused, are both answered 200: each is a state
    of the form, said in words, never an error of the page.
    """
    try:
        design = _design(context, params)
    except WhatIfRefusedError as exc:
        return json_response({"export": True, "refused": {"error": str(exc), "kind": exc.kind}})
    if design is None:
        return json_response({"export": False, "why": NO_EXPORT})
    return json_response(
        {
            "export": True,
            "label": whole_design.LABEL,
            "model": whole_design.MODEL,
            "rests_on": whole_design.RESTS_ON,
            "plant": PLANT.format(version=design.source.plant.version),
            "lane": LANE,
            "figures": FIGURES,
            "source": design.source.model_dump(mode="json"),
            "parameters": whole_design.listing(design),
            "most_changes": {"value": whole_design.MAX_CHANGES, "unit": "count"},
        }
    )


def _asked(changes: str) -> list[_Asked]:
    """The changes one path segment names; an integer stays one, as it was written."""
    if CHANGES.fullmatch(changes) is None:
        msg = "the changes of a what-if are name=value, one to eight of them, by commas"
        raise WhatIfRefusedError(NOT_A_CHANGE, msg)
    found = []
    for one in changes.split(","):
        name, _, spelt = one.partition("=")
        found.append(_Asked(name, int(spelt) if _WHOLE.fullmatch(spelt) else float(spelt)))
    return found


def paced(
    deadline: float = DEADLINE,
    *,
    clock: Callable[[], float] = time.monotonic,
    rest: Callable[[float], None] = time.sleep,
) -> Callable[[], None]:
    """The pace of one what-if computed beside the server's other requests.

    The model calls it before each cut of a period is set up and every few thousand units of
    work. Once :data:`PACE_SLICE` seconds of computing have passed since it last stood aside,
    it sleeps :data:`PACE_REST` seconds, which frees the interpreter for the server's other
    threads. Past ``deadline`` seconds on the clock since it was made, it abandons the what-if
    with a refusal. It changes no number of a what-if that finishes. ``clock`` and ``rest``
    are the clock it reads and how it sleeps.
    """
    started = clock()
    rested = [started]

    def pace() -> None:
        now = clock()
        if now - started > deadline:
            msg = (
                f"the what-if was not computed within {deadline:g} s on the clock and was "
                "abandoned: nothing was made of it"
            )
            raise WhatIfRefusedError(OUTSIDE_THE_DOMAIN, msg)
        if now - rested[0] >= PACE_SLICE:
            rest(PACE_REST)
            rested[0] = clock()

    return pace


def run(context: Context, params: Mapping[str, str]) -> Response:
    """One what-if of the run's exported design, as the what-if record's canonical bytes.

    Answers 200 with the record; 404 where no export lies beside the run; 422 with the reason
    and its kind where the export or a change is refused; 503 while another is being computed.
    """
    try:
        design = _design(context, params)
        if design is None:
            raise NotFoundError(NO_EXPORT, root=params["root"], name=params["name"])
        asked = _asked(params["changes"])
        if not _computing.acquire(blocking=False):
            return json_response({"error": BUSY, "kind": "busy"}, 503)
        try:
            # Paced: the computation stands aside for the server's other requests every few
            # milliseconds, and is abandoned past its deadline on the clock.
            what_if = whole_design.run_whole_design(design, asked, pace=paced())
        finally:
            _computing.release()
    except WhatIfRefusedError as exc:
        return _refused(exc)
    return Response(200, whole_design.render(what_if), JSON_TYPE)
