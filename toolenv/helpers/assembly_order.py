"""In which order does an assembly go together, and which screw comes before a part it clamps.

``python assembly_order.py ROOT [--out FILE]`` reads the assembly record of the run at ROOT
(:mod:`assembly_record`) and prints its steps in order, for a person, and writes the same as JSON.
It reads the step numbers and measures no shape, so it needs no CAD kernel.

**It advises and decides nothing.** It is no gate, its report is no result file the physics gate or
a reviewer takes for evidence, and a report that lists nothing does not say that the order works
(:data:`NOT_COVERED` is part of every report).

What it lists:

- **too_early**: a screw in a step before that of a part it clamps, which nobody can follow;
- **later**: a screw in a step after all it clamps is there, with what was placed since. No fault by
  itself: a person sees whether one of those is in the way of the screw;
- **no_part_number**: a bought item with no part number, once, with its number of places;
- **no_join_stated**: a piece that no screw clamps and no relation of :data:`JOINS` holds. No fault
  by itself: glue and straps are often not recorded;
- **split**: a piece in another step than the piece it is part of;
- **steps**: every step, with its pieces and its fasteners.

The order in which the record lists its entries changes nothing.

A run with no record, or one that cannot be read, gets a report that says ``not recorded``.

This file runs on the tool environment's interpreter, needs the standard library only, and
imports nothing of the harness.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections import Counter
from collections.abc import Mapping, Sequence
from typing import Any

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import assembly_record  # noqa: E402
from assembly_record import Fastener, NotRecorded, Record  # noqa: E402
from result_file import HelperRefusedError, quantity  # noqa: E402

FORMAT = "physgate.assembly_order/1"
READ = "read"
#: The relations that hold two pieces together. A clearance keeps them apart and a gear pair only
#: turns.
JOINS = ("thread", "press_fit", "crush", "held")
BOUGHT = "bought"
#: What this report does not look at. Every report ends with it.
NOT_COVERED: tuple[str, ...] = (
    "Whether a part can be put in, or a tool or a hand can reach. A screw that comes too late to "
    "be reached is not found: a later screw is only listed with what was placed before it.",
    "A screw and all its parts moved together to a wrong step.",
    "Whether the record is true, or lists every part.",
    "Glue, straps, cables, solder and wiring that the record does not state.",
    "Whether an item with a part number can be bought.",
)


def clamped(fastener: Fastener) -> tuple[str, ...]:
    """The pieces ``fastener`` goes through, then the one it goes into where there is one."""
    into = () if fastener.into is None else (fastener.into,)
    return (*fastener.through, *into)


def _step_of(record: Record) -> dict[str, int]:
    return {piece.id: piece.step for piece in record.pieces}


def _fasteners(record: Record) -> list[Fastener]:
    return sorted(record.fasteners, key=lambda fastener: fastener.id)


def too_early(record: Record) -> list[dict[str, Any]]:
    """Each fastener in a step before that of a piece it clamps, with those pieces."""
    step_of = _step_of(record)
    found = []
    for fastener in _fasteners(record):
        missing = [name for name in sorted(clamped(fastener)) if step_of[name] > fastener.step]
        if missing:
            pieces = [{"piece": name, "step": step_of[name]} for name in missing]
            found.append({"fastener": fastener.id, "step": fastener.step, "pieces": pieces})
    return found


def later(record: Record) -> list[dict[str, Any]]:
    """Each fastener in a step after all it clamps is there, with every piece placed since.

    A piece of the fastener's own step counts as placed since: the record does not say which of
    the two comes first. A fastener that clamps nothing is left out.
    """
    step_of = _step_of(record)
    found = []
    for fastener in _fasteners(record):
        names = clamped(fastener)
        if not names:
            continue
        there = max(step_of[name] for name in names)
        if fastener.step > there:
            since = [name for name in sorted(step_of) if there < step_of[name] <= fastener.step]
            found.append(
                {
                    "fastener": fastener.id,
                    "step": fastener.step,
                    "clamped_by_step": there,
                    "placed_since": since,
                }
            )
    return found


def no_part_number(record: Record) -> list[dict[str, Any]]:
    """Each bought item with no part number, once, with its places; a part of a piece is none."""
    places = Counter(
        piece.item
        for piece in record.pieces
        if piece.making == BOUGHT and piece.part_number is None and piece.part_of is None
    )
    return [{"item": item, "places": quantity(places[item], "1")} for item in sorted(places)]


def no_join_stated(record: Record) -> list[str]:
    """The pieces that no fastener clamps and no relation of :data:`JOINS` names.

    A piece that is part of another counts as its whole, and only the whole is listed.
    """
    whole = {piece.id: piece.part_of or piece.id for piece in record.pieces}
    joined = {name for fastener in record.fasteners for name in clamped(fastener)}
    for relation in record.relations:
        if relation.kind in JOINS:
            joined |= {relation.a, relation.b}
    # A relation may name a fastener, which is no piece and has no whole.
    held = {whole[name] for name in joined if name in whole}
    return sorted(set(whole.values()) - held)


def split(record: Record) -> list[dict[str, Any]]:
    """Each piece in another step than the piece it is part of."""
    step_of = _step_of(record)
    return [
        {
            "piece": piece.id,
            "step": piece.step,
            "part_of": piece.part_of,
            "part_of_step": step_of[piece.part_of],
        }
        for piece in sorted(record.pieces, key=lambda piece: piece.id)
        if piece.part_of is not None and step_of[piece.part_of] != piece.step
    ]


def steps(record: Record) -> list[dict[str, Any]]:
    """Every step the record uses, rising, with its pieces and its fasteners."""
    used = {piece.step for piece in record.pieces} | {one.step for one in record.fasteners}
    return [
        {
            "step": step,
            "pieces": sorted(piece.id for piece in record.pieces if piece.step == step),
            "fasteners": sorted(one.id for one in record.fasteners if one.step == step),
        }
        for step in sorted(used)
    ]


# ---- the report ---------------------------------------------------------------------------------


def report_on(record: Record) -> dict[str, Any]:
    """The report on ``record``."""
    return {
        "format": FORMAT,
        "state": READ,
        "advice": "for a person to read; it blocks nothing and proves no order right",
        "too_early": too_early(record),
        "later": later(record),
        "no_part_number": no_part_number(record),
        "no_join_stated": no_join_stated(record),
        "split": split(record),
        "steps": steps(record),
        "not_covered": list(NOT_COVERED),
    }


def not_recorded(reason: str) -> dict[str, Any]:
    """The report of a run whose assembly was not recorded: no order was read, and why."""
    return {
        "format": FORMAT,
        "state": assembly_record.NOT_RECORDED,
        "reason": reason,
        "not_covered": list(NOT_COVERED),
    }


def _early_line(one: Mapping[str, Any]) -> str:
    comes = " ".join(
        f"{piece['piece']}, which it clamps, comes in step {piece['step']}."
        for piece in one["pieces"]
    )
    return f"Screw {one['fastener']} is in step {one['step']}. {comes}"


def _later_line(one: Mapping[str, Any]) -> str:
    said = (
        f"Screw {one['fastener']} is in step {one['step']}. All it clamps is there by step "
        f"{one['clamped_by_step']}. "
    )
    if not one["placed_since"]:
        return f"{said}No piece was placed since."
    since = ", ".join(one["placed_since"])
    return f"{said}Placed since: {since}. See that the screw can still be reached."


def _split_line(one: Mapping[str, Any]) -> str:
    return (
        f"{one['piece']} is in step {one['step']}. {one['part_of']}, which it is part of, is in "
        f"step {one['part_of_step']}."
    )


def _step_line(one: Mapping[str, Any]) -> str:
    pieces, fasteners = (", ".join(one[name]) or "none" for name in ("pieces", "fasteners"))
    return f"Step {one['step']}. Pieces: {pieces}. Screws: {fasteners}."


def as_text(report: Mapping[str, Any]) -> str:
    """The report as a person reads it: each list with its count, the steps, what is left open."""
    lines = ["Assembly order, as the record gives it. It advises only: it blocks nothing.", ""]
    if report["state"] == assembly_record.NOT_RECORDED:
        lines += [f"Not recorded: {report['reason']}", "No order was read."]
    else:
        groups = {
            "Screws in a step before a part they clamp": [
                _early_line(one) for one in report["too_early"]
            ],
            "Screws in a step after all they clamp is there, no fault by itself": [
                _later_line(one) for one in report["later"]
            ],
            "Bought items with no part number in the record": [
                f"{one['item']}, places: {one['places']['value']}"
                for one in report["no_part_number"]
            ],
            "Pieces with no join stated, no fault by itself": report["no_join_stated"],
            "Pieces in another step than the piece they are part of": [
                _split_line(one) for one in report["split"]
            ],
        }
        for name, found in groups.items():
            lines += [f"{name} ({len(found)}):", *(f"- {line}" for line in found), ""]
        lines += [f"Steps ({len(report['steps'])}):"]
        lines += [f"- {_step_line(one)}" for one in report["steps"]]
    lines += ["", "Not covered by this report:"]
    lines += [f"- {line}" for line in report["not_covered"]]
    return "\n".join(lines) + "\n"


def main(argv: Sequence[str] | None = None) -> int:
    """Print the report on the run at ROOT; 0 whatever it finds.

    2 where the record is refused, the report breaks down, or it cannot be written to ``--out``.
    """
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n", 1)[0])
    parser.add_argument("root", help="the run's merged work, which holds modules/")
    parser.add_argument("--out", help="also write the report here, as JSON")
    args = parser.parse_args(argv)
    code = 0
    try:
        record = assembly_record.read(args.root)
        if isinstance(record, NotRecorded):
            report = not_recorded(record.reason)
        else:
            report = report_on(record)
    except HelperRefusedError as refused:
        print(f"refused: {refused}", file=sys.stderr)
        report, code = not_recorded(f"the record could not be read: {refused}"), 2
    except Exception as broken:  # noqa: BLE001 - a report that says so, whatever it was
        print(f"broke down: {type(broken).__name__}: {broken}", file=sys.stderr)
        why = f"the report broke down on it ({type(broken).__name__}: {broken})"
        report, code = not_recorded(why), 2
    # Printed first, so that a report that cannot be written is still read.
    print(as_text(report), end="")
    if args.out is not None:
        try:
            with open(args.out, "w", encoding="utf-8", newline="\n") as handle:
                handle.write(json.dumps(report, indent=2, allow_nan=False) + "\n")
        except OSError as refused:
            print(f"not written: {refused}", file=sys.stderr)
            code = 2
    return code


if __name__ == "__main__":
    sys.exit(main())
