r"""R-PG-05, CRITERIA.md §2.6 rule 7: the reading of the counted round's close.

Usage (a step of the counted round's own command sheet, run in the account that holds the round,
after each stage of the round and every hour after the visible stage, until it reports found or
14.12.2026 18:00 UTC passes)::

    python -I round_closed.py --base <the round's base> --store <the round's store>

``--base`` and ``--store`` are the round's own fills (R-ROLE-01's ``launch.py``: ``base`` and
``store``). The launch keeps each counted cell's files in a place of its own, and writes the cell's
``report.md`` there at its report step:
- the visible cell's: ``<base>/launch/visible/report.md`` (written when the visible block ends;
  R-ABL-01's arm runs inside that block);
- the held-out cell's: ``<store>/control/withheld/launch/held_out/report.md``;
- the time rule's second application, as the launch records it the first time a cell starts with
  it: ``<store>/control/withheld/launch/designs/rule_two.json``.

**The round has closed only when** the visible cell's ``report.md`` exists; or the second
application gives the plan ``nothing`` and the held-out cell's ``report.md`` exists. Nothing else
closes it: not a launcher's exit, a refusal or a log line.

**What is read, and why no more.** Rule 7 reads the reports by existence and modification time
only, never their content: this script never opens a ``report.md``. Its second way of closing
needs the plan the second application gave, which only a file holds; so for that way alone it
reads exactly one field, ``plan``, from ``rule_two.json``, and nothing else from any file. That
is the narrowest reading that makes the frozen rule runnable (ruled 6.12.2026, and reported in
``RESULT.md`` as a deviation with this reason). ``rule_two.json`` is read only when the visible
cell's report does not exist. A ``rule_two.json`` that is absent or does not parse, or whose plan
is not ``nothing``, does not close the round by the second way.

It prints one line, and nothing else: the time; found or not; which file, by its label
(``visible`` or ``held_out``, never a path); and that file's modification time. Each line is
committed to this experiment's authoring record, and ``fills.py round-closed`` then appends it
with that commit's id and committer time, read from git. ``W2``'s hours count from the commit of
the first line that reports found (``clock.py`` reads it), and the delay from the file's time to
that commit is published.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import stat
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pins  # noqa: E402
from pins import RefusedError  # noqa: E402

#: R-ROLE-01's ``launch.py``: the launch's place, the role, the withheld root's name, the cells'
#: names and the second application's file. A test holds each to the launch's own constant.
LAUNCH_PLACE = "launch"
ROLE = "control"
WITHHELD = "withheld"
VISIBLE = "visible"
HELD_OUT = "held_out"
DESIGNS = "designs"
RULE_TWO = "rule_two.json"
REPORT = "report.md"
NOTHING = "nothing"
LABELS = (VISIBLE, HELD_OUT)


def places(base: Path, store: Path) -> dict[str, Path]:
    """The two reports and the second application's file, as the launch lays them out."""
    withheld = store / ROLE / WITHHELD / LAUNCH_PLACE
    return {
        VISIBLE: base / LAUNCH_PLACE / VISIBLE / REPORT,
        HELD_OUT: withheld / HELD_OUT / REPORT,
        RULE_TWO: withheld / DESIGNS / RULE_TWO,
    }


def _mtime(path: Path) -> dt.datetime | None:
    """A regular file's modification time, by ``lstat`` alone; ``None`` if there is none."""
    try:
        info = os.lstat(path)
    except OSError:
        return None
    if not stat.S_ISREG(info.st_mode):
        return None
    return dt.datetime.fromtimestamp(info.st_mtime, pins.UTC)


def plan_of(path: Path) -> str | None:
    """The one field ``plan`` of the second application's file; ``None`` if it cannot be read."""
    try:
        if not stat.S_ISREG(os.lstat(path).st_mode):
            return None
        data = json.loads(path.read_bytes())
    except (OSError, ValueError):
        return None
    plan = data.get("plan") if isinstance(data, dict) else None
    return plan if isinstance(plan, str) else None


def reading(base: Path, store: Path, now: dt.datetime | None = None) -> dict[str, Any]:
    """The one line: found or not, which file by its label, and its modification time."""
    at = now if now is not None else pins.now_utc()
    where = places(base, store)
    line: dict[str, Any] = {
        "utc": pins.utc_text(at),
        "found": False,
        "file": None,
        "mtime_utc": None,
        "w2_closed": at >= pins.W2_CLOSE,
    }
    visible = _mtime(where[VISIBLE])
    if visible is not None:
        return {**line, "found": True, "file": VISIBLE, "mtime_utc": pins.utc_text(visible)}
    held = _mtime(where[HELD_OUT])
    if held is not None and plan_of(where[RULE_TWO]) == NOTHING:
        return {**line, "found": True, "file": HELD_OUT, "mtime_utc": pins.utc_text(held)}
    return line


#: The fields of the printed line, and those ``fills.py round-closed`` adds when it is committed.
PRINTED = ("utc", "found", "file", "mtime_utc", "w2_closed")
COMMITTED = ("committed_utc", "commit")


def parse_line(raw: object) -> dict[str, Any]:
    """One committed line, its fields checked: the one form ``clock.py`` reads.

    A committed line is the printed line with ``committed_utc``, the committer time of the commit
    that added it, and ``commit``, that commit's id, beside it: both written by ``fills.py
    round-closed`` from git, never by hand.

    Raises:
        RefusedError: the line is not one this script prints with its commit beside it, or a
            found line names no file or time.
    """
    if not isinstance(raw, dict):
        raise RefusedError("a round-close line is not an object")
    if set(raw) != {*PRINTED, *COMMITTED} or not isinstance(raw["found"], bool):
        raise RefusedError(
            "a round-close line does not hold this script's fields and its commit, as "
            "fills.py round-closed writes them"
        )
    if not isinstance(raw["commit"], str) or not re.fullmatch(
        r"[0-9a-f]{40}|[0-9a-f]{64}", raw["commit"]
    ):
        raise RefusedError("a round-close line's commit is not a commit id")
    pins.parse_utc(str(raw["utc"]))
    pins.parse_utc(str(raw["committed_utc"]))
    if raw["found"]:
        if raw["file"] not in LABELS:
            raise RefusedError("a found round-close line names no report")
        pins.parse_utc(str(raw["mtime_utc"]))
    elif raw["file"] is not None or raw["mtime_utc"] is not None:
        raise RefusedError("a round-close line that found nothing names a file")
    return dict(raw)


def first_found(lines: list[dict[str, Any]]) -> dict[str, Any] | None:
    """The first committed line, by its commit's time, that reports found; ``None`` if none."""
    found = [parse_line(x) for x in lines]
    found = [x for x in found if x["found"]]
    if not found:
        return None
    return min(found, key=lambda x: pins.parse_utc(x["committed_utc"]))


def main(argv: list[str] | None = None) -> int:
    """Print the one line; exit 0 if found, 1 if not."""
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--base", type=Path, required=True)
    parser.add_argument("--store", type=Path, required=True)
    args = parser.parse_args(argv)
    line = reading(args.base, args.store)
    print(json.dumps(line, sort_keys=True))
    return 0 if line["found"] else 1


if __name__ == "__main__":
    sys.exit(main())
