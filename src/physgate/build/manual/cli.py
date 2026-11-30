"""``python -m physgate.build.manual assemble <folder> --out DIR``: the manual and its record.

Reads the folder (:mod:`.inputs` says what it holds), composes the manual in memory, and only
then writes the two files into ``DIR``: ``manual.md`` and ``manual.inputs.json``. ``DIR`` must
be empty or not yet there, and outside the folder read, so a manual never overwrites another
and never becomes an input of the next. A refusal names what is wrong in one line of JSON on the
standard error, exits 2, and writes nothing.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from physgate.build.manual.compose import compose
from physgate.build.manual.errors import ManualError
from physgate.build.manual.inputs import read_inputs
from physgate.build.manual.record import MANUAL_FILE, RECORD_FILE, STATEMENT, record_of, render

EXIT_WRITTEN = 0
EXIT_REFUSED = 2

DESCRIPTION = (
    "Assemble the assembly manual (ARCH-112) from a run's records: one Markdown document with "
    "the parts list and the bill-of-materials check's verdicts, each drawing by reference to its "
    "SVG with its release state, the wiring from each netlist as a connection table, the "
    "assembly order the close-outs state (or that none is stated), and each component's notes; "
    "and a record of every input by name, size and sha256. "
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


def assemble(folder: Path, out: Path) -> int:
    """Assemble the manual from ``folder`` into ``out``; the exit status."""
    refusal = _out_refusal(folder, out)
    if refusal is not None:
        return _refuse(refusal)
    try:
        inputs = read_inputs(folder)
    except ManualError as exc:
        return _refuse(str(exc))
    manual = compose(inputs)
    record = render(record_of(manual, list(inputs.read)))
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
    return assemble(args.folder, args.out)
