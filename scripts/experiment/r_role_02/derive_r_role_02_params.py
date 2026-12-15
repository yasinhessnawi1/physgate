"""R-ROLE-02's two parameter files: the harness arm's and the skills-off arm's.

The base is the file R-ROLE-01's derivation makes on the machine
(``scripts/experiment/r_role_01/derive_role_params.py``): R-ROLE-01's harness parameters on this
store. R-ROLE-02 loosens the run's limits, as the demonstration runs had them, so that no trial
fails for a review left unanswered or a session's context limit rather than for its design, and
changes nothing else:

- ``token_ceiling`` 20,000,000;
- ``bounds.session_wall_clock_s`` 14,400 (four hours) and ``bounds.session_max_turns`` 400;
- ``review_repair_resumes`` 1 (a review whose answer is not in form is resumed once);
- ``review_compaction`` on;
- ``assumptions`` off (the field the harness requires since the base was committed; off is
  every measured run's value).

The skills-off arm is the harness's file with three changes alone: an ablation run
(``ablation: true``), not a reportable one (``reportable: false``), with the role's skill
switched off (``skills: off``). The round driver holds the two files to that again before any
trial runs.

The base must be a reportable harness run's parameters with the paired reviewers, the skills,
the hooks and the gate on; anything else is refused. Both files hold the version's canaries, as
the base does, so neither is ever written inside this checkout, and nothing of either is ever
printed: a refusal is fixed words and the field it names, never a value.

Usage: ``python derive_r_role_02_params.py BASE HARNESS_OUT ARM_OUT``: writes both once
(refused where one exists or lies inside the checkout) and prints the three sha256 on one JSON
line, or one ``refused_because`` line.
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

#: The limits loosened, by dotted path, and nothing else.
LIMITS: Mapping[str, Any] = {
    "token_ceiling": 20_000_000,
    "bounds.session_wall_clock_s": 14_400.0,
    "bounds.session_max_turns": 400,
    "review_repair_resumes": 1,
    "review_compaction": "on",
    "assumptions": "off",
}
#: The arm's three changes, and nothing else.
ARM: Mapping[str, Any] = {"ablation": True, "reportable": False, "skills": "off"}
#: What the base must say: the harness as measured.
BASE: Mapping[str, Any] = {
    "ablation": False,
    "reportable": True,
    "reviewers": "paired",
    "skills": "on",
    "hooks": "on",
    "gate_mode": "on",
}
CHECKOUT = Path(__file__).resolve().parents[3]


class DeriveError(Exception):
    """The base is not a harness run's parameters, or a file cannot be written."""

    def __init__(self, reason: str, words: str) -> None:
        """Name the reason and the words."""
        super().__init__(words)
        self.reason = reason


def _set(fields: dict[str, Any], dotted: str, value: Any) -> None:  # noqa: ANN401 - JSON
    *parents, last = dotted.split(".")
    place = fields
    for name in parents:
        inner = place.get(name)
        if not isinstance(inner, dict):
            raise DeriveError("base", f"the base has no object {name}")
        place = inner
    place[last] = value


def derive(base: Mapping[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    """The harness arm's parameters and the skills-off arm's, from ``base``."""
    for name, value in BASE.items():
        if base.get(name) != value:
            raise DeriveError("base", f"the base's {name} is not the harness's {value!r}")
    harness: dict[str, Any] = json.loads(json.dumps(base))
    for dotted, value in LIMITS.items():
        _set(harness, dotted, value)
    return harness, {**harness, **ARM}


def _inside_this_checkout(path: Path) -> bool:
    try:
        return path.resolve().is_relative_to(CHECKOUT)
    except OSError:
        return True


def _write_once(path: Path, data: bytes) -> str:
    if _inside_this_checkout(path.parent):
        raise DeriveError("inside_checkout", "a parameter file is never written in the checkout")
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    except FileExistsError:
        raise DeriveError("exists", "a parameter file is written once") from None
    except OSError:
        raise DeriveError("unwritable", "a parameter file cannot be written") from None
    with os.fdopen(fd, "wb") as handle:
        handle.write(data)
    return hashlib.sha256(data).hexdigest()


def canonical(fields: Mapping[str, Any]) -> bytes:
    """The bytes a parameter file is written as."""
    return (json.dumps(fields, indent=1, sort_keys=True) + "\n").encode()


def main(argv: Sequence[str] | None = None) -> int:
    """Write both files and print their digests, or one refusal line."""
    args = list(sys.argv[1:] if argv is None else argv)
    try:
        if len(args) != 3:
            raise DeriveError("usage", "derive_r_role_02_params.py BASE HARNESS_OUT ARM_OUT")
        try:
            raw = Path(args[0]).read_bytes()
            base = json.loads(raw)
        except (OSError, ValueError):
            raise DeriveError("base_unreadable", "the base cannot be read") from None
        if not isinstance(base, dict):
            raise DeriveError("base_unreadable", "the base is not an object")
        harness, arm = derive(base)
        line = {
            "base_sha256": hashlib.sha256(raw).hexdigest(),
            "params_sha256": _write_once(Path(args[1]), canonical(harness)),
            "arm_sha256": _write_once(Path(args[2]), canonical(arm)),
        }
    except DeriveError as exc:
        print(json.dumps({"refused_because": exc.reason, "words": str(exc)}))
        return 1
    print(json.dumps(line, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
