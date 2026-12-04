"""R-ROLE-01's design files: the full design, the private value, the recorded digests and the check.

The report reads a design, and the experiment registers three, each written by code from the
tier before the first counted trial, beneath the role's withheld root, and shown to nobody:

- the **primary design**, the held-out suite alone (``physgate per-role design --tier held_out``);
- the **visible design**, the visible suite alone (the same command, ``--tier visible``);
- the **full design**, both suites, composed here from those two files byte for byte, used only
  where a gap may be computed.

A design names the held-out tasks, so none is ever published. What is published (the committed
``design.json``) names the version, the counts, the check record's digest, the seeds, and one
digest per design: the sha256 of a private 32-byte value drawn at the same moment followed by
the design's bytes. The value is kept in a file of its own beside the designs, never published,
so the digests confirm no guess of the ids and can be checked only by someone with access to the
withheld root.

Where the primary and the full design are both rendered, the full design's held-out rows must
equal the primary design's byte for byte (each interval draws from its own label's generator),
or the report is an instrument defect: :func:`same_held_out_rows` is that check.
"""

from __future__ import annotations

import hashlib
import json
import secrets
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from physgate.evaluation.per_role.design import write_design
from physgate.evaluation.per_role.report import parse_design

#: The private value's length, in bytes.
VALUE_BYTES = 32
#: The designs, by the name each is recorded under.
NAMES = ("primary", "visible", "full")


class DesignsError(Exception):
    """The designs could not be composed, sealed or checked, for the reason named."""

    def __init__(self, reason: str, words: str) -> None:
        """Name the reason and the words."""
        super().__init__(words)
        self.reason = reason


def compose_full(primary: bytes, visible: bytes) -> bytes:
    """The full design: the primary's held-out suite and the visible design's suite, as one.

    Each must be one suite of one tier as ``physgate per-role design`` writes it, under the same
    experiment and seed; the full design is written in the same form, so its bytes are fixed by
    its two inputs alone.
    """
    one, other = json.loads(primary), json.loads(visible)
    for design, tier in ((one, "held_out"), (other, "visible")):
        suites = design.get("suites") or []
        if len(suites) != 1 or suites[0].get("tier") != tier:
            raise DesignsError("not_one_suite", f"the {tier} design is not that tier's one suite")
    if (one.get("experiment"), one.get("seed")) != (other.get("experiment"), other.get("seed")):
        raise DesignsError("designs_differ", "the two designs name another experiment or seed")
    full: dict[str, Any] = {**one, "suites": [one["suites"][0], other["suites"][0]]}
    data = (json.dumps(full, indent=1, sort_keys=True) + "\n").encode("utf-8")
    parse_design(data)
    return data


def sealed(value: bytes, designs: Mapping[str, bytes]) -> dict[str, str]:
    """Each design's recorded digest: the sha256 of the private value followed by its bytes."""
    if len(value) != VALUE_BYTES:
        raise DesignsError("value", f"the private value is {VALUE_BYTES} bytes")
    return {name: hashlib.sha256(value + data).hexdigest() for name, data in designs.items()}


def write_sealed(
    where: Path, primary: bytes, visible: bytes, *, value: bytes | None = None
) -> dict[str, str]:
    """Write the full design and the private value beside the two others; the digests.

    ``where`` holds ``primary.json`` and ``visible.json`` as the command wrote them; the full
    design and the value are written as new files only their owner reads, and refused where
    either is there already, so a value is drawn once.
    """
    full = compose_full(primary, visible)
    drawn = secrets.token_bytes(VALUE_BYTES) if value is None else value
    write_design(drawn, where / "value")
    write_design(full, where / "full.json")
    return sealed(drawn, {"primary": primary, "visible": visible, "full": full})


def public_record(
    *,
    experiment: str,
    version: str,
    check_sha256: str,
    counts: Mapping[str, int],
    seeds: Mapping[str, int],
    digests: Mapping[str, str],
) -> dict[str, Any]:
    """What ``design.json`` publishes: never a task id, a brief or a design's bytes."""
    if set(digests) not in (set(NAMES), {"visible"}):
        # The visible design alone where the held-out cell does not start (0 trials).
        raise DesignsError("digests", "the record names one digest per design, of the three")
    return {
        "format": 1,
        "experiment": experiment,
        "version": version,
        "check_sha256": check_sha256,
        "counts": dict(sorted(counts.items())),
        "seeds": dict(sorted(seeds.items())),
        "digests": dict(sorted(digests.items())),
        "digest_rule": "sha256 of the private 32-byte value followed by the design's bytes",
    }


def held_out_rows(report: str, label: str) -> str:
    """The section of a rendered report that holds one suite's rows, by the suite's label."""
    head = f"### {label}"
    start = report.find(head)
    if start < 0:
        raise DesignsError("no_section", "the report holds no section of the held-out suite")
    end = report.find("\n### ", start + len(head))
    section = report[start:] if end < 0 else report[start : end + 1]
    # The blank lines that part it from a next section are the layout's, not its rows'.
    return section.rstrip("\n") + "\n"


def same_held_out_rows(primary_report: str, full_report: str, label: str) -> bool:
    """Whether the full design's held-out rows equal the primary design's, byte for byte."""
    return held_out_rows(primary_report, label) == held_out_rows(full_report, label)
