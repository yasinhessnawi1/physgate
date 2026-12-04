"""R-ABL-01's parameter file: R-ROLE-01's harness parameters with three changes alone.

The reviewers-off arm runs with R-ROLE-01's parameter file, changed in exactly three fields: an
ablation run (``ablation: true``), not a reportable one (``reportable: false``), with the paired
reviewers switched off (``reviewers: off``). Every other field is the reference arm's, byte for
byte as a value, so the arm differs from its reference in the part it takes away and nothing
else; the round driver holds the two files to that again before any trial runs.

The base must be a reportable harness run's parameters with the paired reviewers on and no part
taken away: anything else is refused, since the arm would then be measured against another
reference than R-ROLE-01's.

Usage: ``python derive_params.py BASE OUT``: writes ``OUT`` once (refused where it exists) and
prints the base's and the arm's sha256.
"""

from __future__ import annotations

import hashlib
import json
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

#: The three changes, and nothing else.
CHANGES: Mapping[str, Any] = {"ablation": True, "reportable": False, "reviewers": "off"}
#: What the base must say of the same fields: the harness as measured.
BASE: Mapping[str, Any] = {"ablation": False, "reportable": True, "reviewers": "paired"}
#: The switches a base must leave on, so the arm takes away the reviewers alone.
ON = {"gate_mode": "on", "skills": "on", "hooks": "on"}


class DeriveError(Exception):
    """The base is not R-ROLE-01's harness parameters, or the file is there already."""


def derive(base: Mapping[str, Any]) -> dict[str, Any]:
    """The arm's parameters: ``base`` with the three changes, refused unless it is a harness's."""
    for name, value in {**BASE, **ON}.items():
        if base.get(name) != value:
            msg = f"the base's {name} is {base.get(name)!r}, not the harness's {value!r}"
            raise DeriveError(msg)
    return {**base, **CHANGES}


def canonical(fields: Mapping[str, Any]) -> bytes:
    """The bytes the arm's file holds: sorted keys, one space indent, a final newline."""
    return (json.dumps(fields, indent=1, sort_keys=True) + "\n").encode("utf-8")


def main(argv: Sequence[str] | None = None) -> int:
    """Write the arm's file from the base; print both digests."""
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 2:
        print("usage: derive_params.py BASE OUT", file=sys.stderr)
        return 2
    base_path, out = Path(args[0]), Path(args[1])
    data = base_path.read_bytes()
    try:
        arm = canonical(derive(json.loads(data)))
        if out.exists():
            raise DeriveError("the arm's file is there already")
    except DeriveError as exc:
        print(json.dumps({"refused_because": "base", "error": str(exc)}, sort_keys=True))
        return 1
    out.write_bytes(arm)
    print(
        json.dumps(
            {
                "base_sha256": hashlib.sha256(data).hexdigest(),
                "arm_sha256": hashlib.sha256(arm).hexdigest(),
            },
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
