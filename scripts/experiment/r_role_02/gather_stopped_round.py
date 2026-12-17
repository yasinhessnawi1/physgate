"""Write a stopped R-ROLE-02 round's two records files from its ledger, as the round would.

A slot runs ``physgate harness-round ... --only PLACE`` one place at a time. The round writes
its records files (``harness_round._outputs``) only once every place of its order is assembled,
so a slot the registered last launch stopped with places left holds none, and the registered
analysis finds no records. This script writes the two files the analysis reads, from the
round's ledger beneath the withheld root, each line made by the round's own
``_record_line``, so the bytes are the ones ``_outputs`` writes for the same places:

- ``<out>/visible.trials.jsonl``: the harness's assembled places of the visible tier;
- ``<out>/ablation.<arm>.trials.jsonl``: the ablation arm's assembled places, the arm named by
  the ledger's inputs.

Both in the round's order, each place's last ``assembled`` line taken, as ``_assembled`` takes
it. A set with no assembled place is not written, as ``_outputs`` writes none.

It refuses, writing nothing, if either file already exists; if the ledger does not begin with
the round's header (its directory's name the round's); if the ledger holds an ``ended`` line
(the round wrote its own files); if any place of the round's order is of a protected tier; if
``--out`` lies beneath the withheld root or holds another round's ``round.json``; or if a record
does not read. It never writes to the ledger or beneath the withheld root.

It prints nothing of any record: on success one JSON line, each file's sha256 and line count
(``null`` for a file not written); on a refusal one JSON line naming why, never an error's text.

Usage::

    python scripts/experiment/r_role_02/gather_stopped_round.py \
        --ledger <withheld>/harness/<round id>/ledger.jsonl --out <slot>/round
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from physgate.evaluation.baseline.record import VERSION_TIERS
from physgate.evaluation.harness_round import (
    ABLATION,
    HARNESS_ROUNDS,
    LEDGER_FORMAT,
    ROUND_RECORD,
    VISIBLE,
    RoundError,
    _Planned,
    _record_line,
    _write_whole,
)
from physgate.evaluation.tiers.task import PROTECTED_TIERS


class RefusedError(Exception):
    """Nothing is written, for the reason named: a fixed code, never a record's content."""

    def __init__(self, reason: str) -> None:
        """Hold ``reason``, the code printed."""
        super().__init__(reason)
        self.reason = reason


def _read_lines(ledger: Path) -> list[dict[str, Any]]:
    """The ledger's whole lines; a last line cut off by a kill is left out, the file untouched."""
    try:
        data = ledger.read_bytes()
    except OSError:
        raise RefusedError("ledger_unreadable") from None
    if data and not data.endswith(b"\n"):
        data = data[: data.rfind(b"\n") + 1]
    lines: list[dict[str, Any]] = []
    for raw in data.splitlines():
        try:
            line = json.loads(raw)
        except ValueError:
            line = None
        if not isinstance(line, dict) or not isinstance(line.get("kind"), str):
            raise RefusedError("ledger_unreadable")
        lines.append(line)
    return lines


def _order(header: dict[str, Any]) -> list[_Planned]:
    """The round's order, as its header holds it: one place line per place, by its index."""
    places = header.get("order")
    if not isinstance(places, list):
        raise RefusedError("not_a_round_header")
    order: list[_Planned] = []
    for i, place in enumerate(places):
        if not isinstance(place, dict) or place.get("index") != i:
            raise RefusedError("order_unreadable")
        tier, arm = place.get("tier"), place.get("arm")
        brief, trial, seed = place.get("brief_sha256"), place.get("trial"), place.get("seed")
        if (
            tier not in VERSION_TIERS
            or not (arm is None or isinstance(arm, str))
            or not isinstance(brief, str)
            or type(trial) is not int
            or type(seed) is not int
        ):
            raise RefusedError("order_unreadable")
        order.append(_Planned(i, tier, brief, trial, seed, arm))
    return order


def _arm_of(header: dict[str, Any]) -> str | None:
    """The round's ablation arm, as its inputs name it (``_arm_named``); ``None`` for none."""
    inputs = header.get("inputs")
    if not isinstance(inputs, dict):
        raise RefusedError("not_a_round_header")
    given = inputs.get("ablation")
    if given is None:
        return None
    if not isinstance(given, dict) or not isinstance(given.get("arm"), str):
        raise RefusedError("not_a_round_header")
    arm = str(given["arm"])
    if not arm or "/" in arm or arm.startswith("."):
        raise RefusedError("not_a_round_header")
    return arm


def _beneath(path: Path, root: Path) -> bool:
    real, top = os.path.realpath(path), os.path.realpath(root)
    return real == top or real.startswith(top.rstrip(os.sep) + os.sep)


def _summary(data: bytes, written: bool) -> dict[str, Any] | None:
    if not written:
        return None
    return {"sha256": hashlib.sha256(data).hexdigest(), "lines": data.count(b"\n")}


def gather(ledger: Path, out: Path) -> dict[str, Any]:
    """Write the round's visible and arm records files; what was written, by digest and lines.

    Raises:
        RefusedError: anything above that stops it, before any file is written.
    """
    if not out.is_dir():
        raise RefusedError("out_missing")
    lines = _read_lines(ledger)
    if not lines:
        raise RefusedError("not_a_round_header")
    header = lines[0]
    round_id = header.get("round")
    if (
        header.get("kind") != "round"
        or header.get("format") != LEDGER_FORMAT
        or not isinstance(round_id, str)
        or not round_id.isalnum()
        or round_id != ledger.parent.name
    ):
        raise RefusedError("not_a_round_header")
    # The ledger lies at <withheld root>/harness/<round>/ledger.jsonl.
    withheld = ledger.parent.parent
    if withheld.name == HARNESS_ROUNDS:
        withheld = withheld.parent
    if _beneath(out, withheld):
        raise RefusedError("out_beneath_withheld_root")
    try:
        named = json.loads((out / ROUND_RECORD).read_bytes()).get("round")
    except (OSError, ValueError, AttributeError):
        named = None
    if named != round_id:
        raise RefusedError("out_not_the_round_s")
    if any(x["kind"] == "ended" for x in lines):
        raise RefusedError("round_ended")
    order = _order(header)
    if any(p.tier in PROTECTED_TIERS for p in order):
        raise RefusedError("protected_tier")
    arm = _arm_of(header)
    if any(p.arm not in (None, arm) for p in order):
        raise RefusedError("order_unreadable")

    visible = out / f"{VISIBLE}.trials.jsonl"
    arm_file = None if arm is None else out / f"{ABLATION}.{arm}.trials.jsonl"
    for path in (visible, arm_file):
        if path is not None and (path.exists() or path.is_symlink()):
            raise RefusedError("file_exists")

    by_index = {x["index"]: x for x in lines if x["kind"] == "assembled"}
    assembled = [(p, by_index[p.index]) for p in order if p.index in by_index]
    harness = [x for p, x in assembled if p.arm is None and p.tier == VISIBLE]
    of_arm = [] if arm is None else [x for p, x in assembled if p.arm == arm]
    try:
        harness_bytes = b"".join(_record_line(x) for x in harness)
        arm_bytes = b"".join(_record_line(x, arm=arm) for x in of_arm)
    except RoundError:
        raise RefusedError("record_not_the_arm_s") from None
    except Exception:  # a validation error's text holds the record's values: never said
        raise RefusedError("record_unreadable") from None

    if harness:
        _write_whole(visible, harness_bytes)
    if arm_file is not None and of_arm:
        _write_whole(arm_file, arm_bytes)
    files: dict[str, Any] = {visible.name: _summary(harness_bytes, bool(harness))}
    if arm_file is not None:
        files[arm_file.name] = _summary(arm_bytes, bool(of_arm))
    return {"files": files}


def main(argv: Sequence[str] | None = None) -> int:
    """The command line: one JSON line, the files written or why nothing was."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("--ledger", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        said = gather(args.ledger, args.out)
    except RefusedError as refused:
        print(json.dumps({"refused_because": refused.reason}, sort_keys=True))
        return 1
    except Exception as exc:  # its text may name a record's content: its kind alone is said
        print(json.dumps({"refused_because": f"error:{type(exc).__name__}"}, sort_keys=True))
        return 1
    print(json.dumps(said, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
