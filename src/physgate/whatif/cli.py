"""``python -m physgate.whatif run``: one what-if from one simulation record.

``run RECORD --sha256 HEX --set NAME=VALUE[UNIT] ... --out DIR`` reads the series record
``RECORD``, held to the digest given (the file's bytes against that digest and nothing more:
the run's log is not read), changes the named parameters, runs
the record's own model again by code and writes one file into ``DIR``:
``<record id>.<16 hex of the content's digest>.whatif.json``. The unit of a change is the
recorded one when none is given; a unit in brackets is of the recorded unit's kind. The same
command twice writes the same bytes under the same name.

It writes nothing else and nowhere else, calls no model and starts no process. Exit status: 0
written, 2 refused, with the reason and its kind as one line of JSON on the error stream.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path

from physgate.whatif.exceptions import NOT_A_PLACE_TO_WRITE, WhatIfRefusedError
from physgate.whatif.models import REGISTER, TOLERANCE
from physgate.whatif.place import require_place, write
from physgate.whatif.record import LABEL, file_name, render
from physgate.whatif.runner import parse_setting, run_what_if

EXIT_WRITTEN = 0
EXIT_REFUSED = 2

DESCRIPTION = (
    "Run a recorded simulation's own model again, by code, with one or more of the record's "
    "stated parameters changed, and write the result as a what-if record. A what-if is always "
    "labelled as one: it is not a result of the design and not a record of the run, and it is "
    "never written into a run directory, a run's worktree or the design-state graph. A record "
    "is run only when exactly one code model computes a record of its shape "
    f"({', '.join(model.name for model in REGISTER)}) and that model, on the record's unchanged "
    f"inputs, reproduces every recorded sample within {TOLERANCE:g} of the trace's size; "
    "anything else is refused with its reason. It does not run the script the record names, so "
    "it does not show that the script produced the recorded curve."
)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m physgate.whatif", description=DESCRIPTION)
    actions = parser.add_subparsers(dest="action", required=True)
    run = actions.add_parser(
        "run", help="one what-if from one series record", description=DESCRIPTION
    )
    run.add_argument("record", type=Path, help="the series record's file, <record id>.json")
    run.add_argument(
        "--sha256",
        required=True,
        help=(
            "a sha256 for the record file, 64 lower-case hexadecimal digits. What is checked: "
            "that the file's bytes have this digest. Nothing else is: the run's log is not "
            "read, so whether this is the digest a session sealed the record with is for the "
            "caller to know"
        ),
    )
    run.add_argument(
        "--set",
        dest="settings",
        action="append",
        default=[],
        metavar="NAME=VALUE[UNIT]",
        help="change one stated parameter (repeat for more); quote a unit's brackets in a shell",
    )
    run.add_argument("--out", type=Path, required=True, help="the directory to write into")
    return parser


def _refuse(exc: WhatIfRefusedError) -> int:
    print(json.dumps({"error": str(exc), "kind": exc.kind}, sort_keys=True), file=sys.stderr)
    return EXIT_REFUSED


def main(argv: Sequence[str] | None = None) -> int:
    """Run the command; its exit status."""
    args = _parser().parse_args(argv)
    out: Path = args.out
    try:
        # Judged before anything is read or computed, and again for the file's own name.
        require_place(out)
        what_if = run_what_if(args.record, args.sha256, [parse_setting(s) for s in args.settings])
        rendered = render(what_if)
        name = file_name(what_if, rendered)
        written = write(require_place(out, name), name, rendered)
    except WhatIfRefusedError as exc:
        return _refuse(exc)
    except OSError as exc:
        reason = f"the what-if cannot be written into {out}: {exc.strerror or exc}"
        return _refuse(WhatIfRefusedError(NOT_A_PLACE_TO_WRITE, reason))
    print(LABEL)
    print(
        f"source: {what_if.source.name} ({what_if.source.record}), sha256 {what_if.source.sha256}"
    )
    print(f"model: {what_if.model.name}, solver {what_if.model.solver}")
    for change in what_if.changed:
        print(
            f"changed: {change.name} from {change.old.value!r} {change.old.unit} "
            f"to {change.new.value!r} {change.new.unit}"
        )
    for case in what_if.base_case:
        print(
            f"base case: {case.trace} reproduced within {case.largest_difference.value:.3g} "
            f"{case.largest_difference.unit} (allowed: {TOLERANCE:g} of {case.scale.value:.6g})"
        )
    print(f"written: {written}")
    return EXIT_WRITTEN
