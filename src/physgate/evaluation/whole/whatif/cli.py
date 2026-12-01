"""The command: one what-if of a finished run's whole-design export, written into one folder.

``python -m physgate.evaluation.whole.whatif ANSWER --set NAME=VALUE ... --out DIR
[--plant FILE]``. ``ANSWER`` is the answer the whole-design export wrote for the run, with the
export's record beside it (``ANSWER.record.json``), which names the answer's digest. The run's
exported law is stepped in time on the plant of ``FILE`` (the frozen plant when none is named;
a file whose digest is not a frozen plant's is refused), once unchanged and once with the
changes, and one file is written into ``DIR``:
``whole_design.<16 hex of the content's digest>.whatif.json``. A change gives its value in the
parameter's own unit. The export records no time run, so the unchanged run is computed here and
the record says so; it is not a record of the run. The same command twice writes the same bytes
under the same name.

It writes nothing else and nowhere else (the what-if package's place rule), calls no model and
starts no process. Exit status: 0 written, 2 refused, with the reason and its kind as one line
of JSON on the error stream.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path

from physgate.evaluation.whole.whatif import whole_design
from physgate.whatif.exceptions import (
    NOT_A_PLACE_TO_WRITE,
    NOT_THE_SEALED_BYTES,
    WhatIfRefusedError,
)
from physgate.whatif.place import require_place, write
from physgate.whatif.record import LABEL
from physgate.whatif.runner import parse_setting

EXIT_WRITTEN = 0
EXIT_REFUSED = 2

#: How the record the export writes beside its answer is named: the answer's name, then this.
EXPORT_RECORD_SUFFIX = ".record.json"

DESCRIPTION = (
    "Step a finished run's exported control law in time on the evaluation's frozen plant, by "
    "code, once as exported and once with one or more parameters changed, and write the result "
    "as a what-if record. The parameters are a closed list: each coefficient the exported law "
    "names, and each plant parameter the powered loop reads. A what-if is always labelled as "
    "one: it is not a result of the design and not a record of the run, and it is never written "
    "into a run directory, a run's worktree or the design-state graph. The answer is held to the "
    "digest its export's record names. The export records no time run, so the unchanged run is "
    "computed here and is no record of the run either; the what-if says so."
)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m physgate.evaluation.whole.whatif", description=DESCRIPTION
    )
    parser.add_argument(
        "answer",
        type=Path,
        help=(
            "the answer the whole-design export wrote; its record lies beside it, under the "
            f"answer's name and {EXPORT_RECORD_SUFFIX}"
        ),
    )
    parser.add_argument(
        "--plant",
        type=Path,
        default=None,
        help=(
            "a frozen plant's parameter file to step the law on (any other is refused); "
            "the frozen plant when none is named"
        ),
    )
    parser.add_argument(
        "--set",
        dest="settings",
        action="append",
        default=[],
        metavar="NAME=VALUE",
        help=(
            "change one parameter (repeat for more): a coefficient of the exported law by its "
            f"name, or a plant parameter as {whole_design.PLANT_PREFIX}NAME; the value is in the "
            "parameter's own unit"
        ),
    )
    parser.add_argument("--out", type=Path, required=True, help="the directory to write into")
    return parser


def _file(path: Path, most: int, what: str) -> bytes:
    """The bytes of the plain file at ``path``, at most ``most`` of them, or a refusal."""
    try:
        if path.is_symlink() or not path.is_file():
            msg = f"{what} is not a plain file: name the file itself, not a link or a directory"
            raise WhatIfRefusedError(NOT_THE_SEALED_BYTES, msg)
        if path.stat().st_size > most:
            msg = f"{what} holds more than {most} bytes"
            raise WhatIfRefusedError(NOT_THE_SEALED_BYTES, msg)
        return path.read_bytes()
    except (OSError, ValueError) as exc:
        why = exc.strerror if isinstance(exc, OSError) else "its path is not one a file can have"
        msg = f"{what} cannot be read: {why}"
        raise WhatIfRefusedError(NOT_THE_SEALED_BYTES, msg) from None


def _whole_design(args: argparse.Namespace) -> int:
    """The what-if of a whole design: read the export and the plant, run, write one file."""
    out: Path = args.out
    answer: Path = args.answer
    beside = answer.with_name(f"{answer.name}{EXPORT_RECORD_SUFFIX}")
    try:
        require_place(out)
        plant = (
            whole_design.FROZEN_PLANT
            if args.plant is None
            else _file(args.plant, whole_design.MAX_PLANT_BYTES, "the plant file")
        )
        design = whole_design.read_design(
            _file(answer, whole_design.MAX_ANSWER_BYTES, "the answer"),
            _file(beside, whole_design.MAX_EXPORT_RECORD_BYTES, "the export's record"),
            plant,
            answer_name=answer.name,
            record_name=beside.name,
        )
        what_if = whole_design.run_whole_design(design, [parse_setting(s) for s in args.settings])
        rendered = whole_design.render(what_if)
        name = whole_design.file_name(rendered)
        written = write(require_place(out, name), name, rendered)
    except WhatIfRefusedError as exc:
        return _refuse(exc)
    except OSError as exc:
        reason = f"the what-if cannot be written into {out}: {exc.strerror or exc}"
        return _refuse(WhatIfRefusedError(NOT_A_PLACE_TO_WRITE, reason))
    print(LABEL)
    print(f"source: {what_if.source.answer.name}, sha256 {what_if.source.answer.sha256}")
    plant_said = what_if.source.plant
    print(f"plant: sha256 {plant_said.sha256} (frozen {plant_said.version})")
    print(f"model: {what_if.model.name}, solver {what_if.model.solver}")
    for change in what_if.changed:
        print(
            f"changed: {change.name} from {change.old.value!r} {change.old.unit} "
            f"to {change.new.value!r} {change.new.unit}"
        )
    print(f"base: {what_if.base.rests_on}")
    print(f"written: {written}")
    return EXIT_WRITTEN


def _refuse(exc: WhatIfRefusedError) -> int:
    print(json.dumps({"error": str(exc), "kind": exc.kind}, sort_keys=True), file=sys.stderr)
    return EXIT_REFUSED


def main(argv: Sequence[str] | None = None) -> int:
    """Run the command; its exit status."""
    return _whole_design(_parser().parse_args(argv))
