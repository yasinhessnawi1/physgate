"""``python -m physgate.build.manual assemble <folder> --out DIR [--run RUN]``: the manual.

Reads the folder (:mod:`.inputs` says what it holds), composes the manual in memory, and only
then writes the two files into ``DIR``: ``manual.md`` and ``manual.inputs.json``. ``DIR`` must
be empty or not yet there, and outside the folder read, so a manual never overwrites another
and never becomes an input of the next. A refusal names what is wrong in one line of JSON on the
standard error, exits 2, and writes nothing.

``--run`` names the directory of the run the folder was laid out from. Its approval queue is
the one authority on whether a drawing is released, and this module is the one place of the
package that asks it: through the queue's own reader, for the record's bytes as they lie in the
folder, handing the answer to the reader of the folder. The asking is here and not deeper
because the queue is the orchestrator's record and the rest of the package reads a folder only;
it is here and not outside the package because the run must be named by whoever assembles the
manual, and that is this command. With no run named, nothing is asked, no drawing is marked
released, and the document says so. The run named is held to the folder's run by its id, and
the queue's files are recorded by name, size and sha256 as they were when asked; a queue that
changes while it is asked is refused.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import physgate.orchestrator.drawing_release as queue_reader
from physgate.build.manual.compose import compose
from physgate.build.manual.errors import ManualError
from physgate.build.manual.inputs import EVENTS, read_inputs
from physgate.build.manual.record import (
    MANUAL_FILE,
    QUEUE_FILES,
    RECORD_FILE,
    STATEMENT,
    QueueAsked,
    QueueFile,
    queue_file_of,
    record_of,
    render,
)
from physgate.build.manual.release_state import Queue, Standing
from physgate.orchestrator.events import parse_events
from physgate.orchestrator.exceptions import OrchestratorError

EXIT_WRITTEN = 0
EXIT_REFUSED = 2
#: The most the first line of a run's event log, or a file of its queue, may hold.
MAX_LINE_BYTES = 1 << 20
MAX_QUEUE_BYTES = 256 << 20

DESCRIPTION = (
    "Assemble the assembly manual (ARCH-112) from a run's records: one Markdown document with "
    "the parts list and the bill-of-materials check's verdicts, each drawing by reference to its "
    "SVG with its release state, the wiring from each netlist as a connection table, the "
    "assembly order the close-outs state (or that none is recorded), and each component's "
    "notes; and a record of every input by name, size and sha256. A component with no "
    "close-out is printed with no notes recorded; no run writes close-outs. A drawing is marked "
    "released only where the approval queue of the run named with --run holds an approve bound "
    "to exactly its record's bytes; a release file beside a drawing is a copy and releases "
    "nothing, and with no run named no drawing is marked released. "
    f"{STATEMENT} A missing input is named and refused, never left out. Exit status: 0 written, "
    "2 refused (nothing written)."
)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m physgate.build.manual", description=DESCRIPTION
    )
    actions = parser.add_subparsers(dest="action", required=True)
    assemble = actions.add_parser(
        "assemble",
        help="assemble the manual from a folder of a run's records",
        description=DESCRIPTION,
    )
    assemble.add_argument(
        "folder", type=Path, help="the folder to assemble from (read, never written)"
    )
    assemble.add_argument(
        "--out", type=Path, required=True, help="where to write: empty or not yet there"
    )
    assemble.add_argument(
        "--run",
        type=Path,
        default=None,
        help=(
            "the directory of the run the folder was laid out from: its approval queue is "
            "asked whether each drawing is released (read, never written)"
        ),
    )
    return parser


def _refuse(message: str) -> int:
    print(json.dumps({"error": message}, sort_keys=True), file=sys.stderr)
    return EXIT_REFUSED


def _out_refusal(folder: Path, out: Path) -> str | None:
    """Why ``out`` cannot take the manual, or ``None``."""
    if out.is_symlink():
        return "the output folder is a link"
    if out.exists() and (not out.is_dir() or any(out.iterdir())):
        return "the output folder is not empty: a manual never overwrites another"
    resolved_folder, resolved_out = folder.resolve(), out.resolve()
    if resolved_out == resolved_folder or resolved_folder in resolved_out.parents:
        return "the output folder is inside the folder read: the manual would become an input"
    return None


def _run_id(run: Path) -> str:
    """The id of the run whose directory is ``run``, from the first line of its event log.

    Raises:
        ManualError: it is a link, no directory, or holds no event log that names a run.
    """
    if run.is_symlink() or not run.is_dir():
        msg = "the run named is a link or no directory"
        raise ManualError(msg)
    log = run / EVENTS
    try:
        if log.is_symlink() or not log.is_file():
            msg = f"the run named holds no {EVENTS}: it is not a run's directory"
            raise ManualError(msg)
        with log.open("rb") as handle:
            first = handle.readline(MAX_LINE_BYTES)
        opening = parse_events(first, log=EVENTS) if first.endswith(b"\n") else []
    except OSError as exc:
        msg = f"the event log of the run named cannot be read: {exc.strerror}"
        raise ManualError(msg) from None
    except OrchestratorError as exc:
        msg = f"the event log of the run named does not open as a run's: {exc}"
        raise ManualError(msg) from None
    if not opening:
        msg = f"the {EVENTS} of the run named holds no whole first line: it is not a run"
        raise ManualError(msg)
    return opening[0].run_id


def _queue_files(run: Path) -> tuple[QueueFile, ...]:
    """The queue's files in ``run`` as they are now, each by its name, size and sha256.

    Raises:
        ManualError: one is a link, no file, over the bound or unreadable.
    """
    found: list[QueueFile] = []
    for name in QUEUE_FILES:
        path = run / name
        try:
            if path.is_symlink() or (path.exists() and not path.is_file()):
                msg = f"the {name} of the run named is a link or no file"
                raise ManualError(msg)
            if not path.exists():
                continue
            if path.stat().st_size > MAX_QUEUE_BYTES:
                msg = f"the {name} of the run named is over {MAX_QUEUE_BYTES} bytes"
                raise ManualError(msg)
            found.append(queue_file_of(path.read_bytes(), name))
        except OSError as exc:
            msg = f"the {name} of the run named cannot be read: {exc.strerror}"
            raise ManualError(msg) from None
    return tuple(found)


def _queue_of(run: Path) -> Queue:
    """The approval queue of the run whose directory is ``run``, asked through its own reader."""
    run_dir = run.resolve()

    def ask(record: Path) -> Standing:
        return queue_reader.standing_of(run_dir, record)

    return Queue(run_id=_run_id(run), ask=ask)


def assemble(folder: Path, out: Path, run: Path | None = None) -> int:
    """Assemble the manual from ``folder`` into ``out``; the exit status.

    ``run`` is the directory of the run whose approval queue says which drawings are released;
    with none, the queue is not asked and no drawing is marked released.
    """
    refusal = _out_refusal(folder, out)
    if refusal is not None:
        return _refuse(refusal)
    try:
        queue = None if run is None else _queue_of(run)
        before = () if run is None else _queue_files(run)
        inputs = read_inputs(folder, queue=queue)
        asked: QueueAsked | None = None
        if run is not None and queue is not None:
            asked = QueueAsked(run_id=queue.run_id, files=_queue_files(run))
            if asked.files != before:
                msg = (
                    "the approval queue of the run named changed while it was asked: the "
                    "answers may be of two states of it"
                )
                raise ManualError(msg)
    except ManualError as exc:
        return _refuse(str(exc))
    manual = compose(inputs)
    record = render(record_of(manual, list(inputs.read), asked))
    try:
        out.mkdir(parents=True, exist_ok=True)
        (out / MANUAL_FILE).write_bytes(manual)
        (out / RECORD_FILE).write_bytes(record)
    except OSError as exc:
        return _refuse(f"the manual cannot be written: {exc.strerror}")
    print(json.dumps({"manual": MANUAL_FILE, "record": RECORD_FILE}, sort_keys=True))
    return EXIT_WRITTEN


def main(argv: list[str] | None = None) -> int:
    """The command; the exit status."""
    args = _parser().parse_args(argv)
    return assemble(args.folder, args.out, args.run)
