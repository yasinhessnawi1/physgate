"""R-ABL-01's parameter file: R-ROLE-01's harness parameters with three changes alone.

The reviewers-off arm runs with R-ROLE-01's parameter file, changed in exactly three fields: an
ablation run (``ablation: true``), not a reportable one (``reportable: false``), with the paired
reviewers switched off (``reviewers: off``). Every other field is the reference arm's, byte for
byte as a value, so the arm differs from its reference in the part it takes away and nothing
else; the round driver holds the two files to that again before any trial runs.

The base must be a reportable harness run's parameters with the paired reviewers on and no part
taken away: anything else is refused, since the arm would then be measured against another
reference than R-ROLE-01's.

The arm's file holds the version's canaries, as its base does, so it is never written inside
this checkout (where it could be committed), through a link or otherwise. Nothing of either file
is ever printed: a refusal is fixed words and the field it names, never a value read from the base
and never an error's own message, which can quote a path or the file.

Usage: ``python derive_params.py BASE OUT``: writes ``OUT`` once (refused where it exists or lies
inside the checkout) and prints the base's and the arm's sha256, or one ``refused_because`` line.
"""

from __future__ import annotations

import hashlib
import json
import os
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
#: The checkout this script lies in, which the arm's file never enters.
CHECKOUT = Path(__file__).resolve().parents[3]


class DeriveError(Exception):
    """The base is not R-ROLE-01's harness parameters, or the arm's file cannot be written.

    ``reason`` is the refusal's name; the words are fixed, or name a field and never its value.
    """

    def __init__(self, reason: str, words: str) -> None:
        """Name the reason and the words."""
        super().__init__(words)
        self.reason = reason


def derive(base: Mapping[str, Any]) -> dict[str, Any]:
    """The arm's parameters: ``base`` with the three changes, refused unless it is a harness's."""
    for name, value in {**BASE, **ON}.items():
        if base.get(name) != value:
            # The base's own value is never said: the file holds the version's canaries.
            raise DeriveError("base", f"the base's {name} is not the harness's {value!r}")
    return {**base, **CHANGES}


def in_checkout(out: Path) -> bool:
    """Whether ``out`` lies inside the checkout, its directory's links followed."""
    real = Path(os.path.realpath(out.parent)) / out.name
    return real.is_relative_to(os.path.realpath(CHECKOUT))


def read_base(path: Path) -> tuple[bytes, dict[str, Any]]:
    """The base's bytes and fields, or refused in fixed words.

    Raises:
        DeriveError: it does not read, or is no JSON object.
    """
    try:
        data = path.read_bytes()
    except OSError:
        raise DeriveError("base_unreadable", "the base does not read") from None
    try:
        fields = json.loads(data)
    except ValueError:
        raise DeriveError("base_not_json", "the base is not JSON") from None
    if not isinstance(fields, dict):
        raise DeriveError("base_not_json", "the base is not a JSON object")
    return data, fields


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
    try:
        # Before anything is read: the arm's file has no place inside the checkout.
        if in_checkout(out):
            raise DeriveError("out_in_checkout", "the arm's file is never written in the checkout")
        data, fields = read_base(base_path)
        arm = canonical(derive(fields))
        try:
            handle = out.open("xb")
        except FileExistsError:
            raise DeriveError("out_exists", "the arm's file is there already") from None
        except OSError:
            raise DeriveError("out_unwritable", "the arm's file cannot be written") from None
        try:
            with handle:
                handle.write(arm)
        except OSError:
            # Never a part of the file left behind as if it were the arm's.
            out.unlink(missing_ok=True)
            raise DeriveError("out_unwritable", "the arm's file cannot be written") from None
    except DeriveError as exc:
        print(json.dumps({"refused_because": exc.reason, "error": str(exc)}, sort_keys=True))
        return 1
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
