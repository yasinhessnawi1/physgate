"""The design the per-role report requires, written for one tier of a store's version.

``physgate per-role report`` takes a design (:class:`.report.Design`): an experiment's registered
suites, its bootstrap seed and the trials of each arm. A design for a version's tier is written
here by the rules the report already holds a suite to:

- **one suite, the tier's whole**, named ``<role>_<tier>`` as every trial record of a round on it
  names its suite, and naming the version, so a held-out suite is held to the version's check
  record and leaves out what it flagged;
- **its tasks are the ones a harness round runs on the tier** (each one a session can be given),
  by id, in the order of their ids' digests: a fixed order that tells nothing of the tier's. A
  visible design may name the first ``tasks`` of them, the ones a round given that count and an
  order seed runs (a shakedown's visible round runs one). A round with no order seed takes its
  first tasks in another order, so a count is refused without the seed. A protected tier's design
  is always the tier's whole, its flagged tasks too, which the report leaves out itself;
- **its arms are given** (``harness`` and ``raw`` unless others are), and so are its trials, its
  bootstrap seed and the experiment's words: each is the experiment's own, never a default here;
- **a practice version's design is a shakedown's**: refused unless told so, as the report and
  the gatherer refuse it.

A protected tier's design names every task of the tier, so it is written beneath the role's
withheld root, as a protected cell's gathered records are, and refused anywhere else before
anything of the version is read (``out_not_withheld``). The file is new (``out_exists``
otherwise), held by the report's own parser before it is written. What is printed is counts and
the design's digest, never a task.
"""

from __future__ import annotations

import hashlib
import json
import os
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from physgate.evaluation.per_role.exceptions import PerRoleError
from physgate.evaluation.per_role.report import Arm, parse_design
from physgate.evaluation.tiers.task import PROTECTED_TIERS, Role, Tier, id_digest


class DesignError(PerRoleError):
    """No design is written, for a reason it names: a place or a count, never a task."""


def _refuse(reason: str, msg: str) -> DesignError:
    return DesignError(msg, refused_because=reason)


def suite_name(role: Role, tier: Tier) -> str:
    """The suite a tier's trials are recorded under, as a round's trial records name it."""
    return f"{role}_{tier}"


def out_refusal(store: Path, role: Role, tier: Tier, out: Path) -> DesignError | None:
    """Why the design of ``tier`` may not be written at ``out``, or ``None``.

    A protected tier's design goes beneath the role's withheld root, or nowhere.
    """
    from physgate.evaluation.tiers.store import withheld_root

    if tier in PROTECTED_TIERS:
        real = Path(os.path.realpath(out.parent)) / out.name
        if not real.is_relative_to(os.path.realpath(withheld_root(store, role))):
            msg = "a protected tier's design is written beneath the withheld root only"
            return _refuse("out_not_withheld", msg)
    return None


def design_for(
    store: Path,
    role: Role,
    version: str,
    tier: Tier,
    *,
    trials: int,
    seed: int,
    experiment: str,
    arms: Sequence[Arm] = ("harness", "raw"),
    label: str | None = None,
    shakedown: bool = False,
    tasks: int | None = None,
    order_seed: int | None = None,
) -> bytes:
    """The design of ``tier`` of ``version``, as the bytes its file holds; held by the parser.

    ``label`` is the suite's words in the report; left out, ``<tier> cell``, and ``practice
    <tier> cell`` on a practice version. ``order_seed`` is the round's own, given with a count of
    tasks: which tasks come first does not depend on its value, only on there being one.

    Raises:
        DesignError: the version is a practice one and this is no shakedown
            (``practice_version``), a count of tasks is given for a protected tier or is not
            one the tier holds (``tasks``) or is given without the round's order seed
            (``tasks_without_order``), or the design is not one the report reads
            (``not_a_design``).
        PerRoleError: the version cannot be read as a harness round reads it, for the reason
            it names (the tier at most, never a task).
    """
    from physgate.evaluation.harness_round import version_tasks
    from physgate.evaluation.tiers.manifest import VERSION_NAME, practice_refusal

    if not VERSION_NAME.fullmatch(version):
        raise _refuse("version_unknown", "a version is named by its 64 hex digits")
    if tasks is not None and tier in PROTECTED_TIERS:
        raise _refuse("tasks", "a protected tier's design is the tier's whole: no count of tasks")
    if tasks is not None and order_seed is None:
        msg = (
            "a round with no order seed takes its first tasks in another order than a design "
            "names them: give the round's order seed, or leave the count of tasks out"
        )
        raise _refuse("tasks_without_order", msg)
    found = version_tasks(store, role, version)
    practice = practice_refusal(found.manifest, shakedown=shakedown)
    if practice is not None:
        raise _refuse(practice[0], practice[1])
    ordered = sorted(found.tasks[tier].values(), key=lambda t: id_digest(t.id))
    if tasks is not None:
        if not 1 <= tasks <= len(ordered):
            raise _refuse("tasks", f"the tier holds {len(ordered)} tasks; {tasks} were asked for")
        # The cut of a round in the registered order: its first tasks by their ids' digests.
        ordered = ordered[:tasks]
    if label is None:
        label = f"{'practice ' if found.manifest.practice else ''}{tier} cell"
    design: dict[str, Any] = {
        "experiment": experiment,
        "seed": seed,
        "suites": [
            {
                "name": suite_name(role, tier),
                "label": label,
                "role": role,
                "tier": tier,
                "tasks": [t.id for t in ordered],
                "arms": list(arms),
                "trials": trials,
                "version": version,
            }
        ],
    }
    data = (json.dumps(design, indent=1, sort_keys=True) + "\n").encode("utf-8")
    try:
        parse_design(data)
    except PerRoleError as exc:
        # The parser's words name a field, never a task.
        raise _refuse("not_a_design", str(exc)) from None
    return data


def write_design(data: bytes, out: Path) -> str:
    """Write ``data`` to ``out``, a new file only its owner reads; its sha256.

    Raises:
        DesignError: ``out_exists`` where the file is there already.
    """
    out.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    try:
        fd = os.open(out, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    except FileExistsError:
        raise _refuse("out_exists", "the design's file is there already") from None
    try:
        view = memoryview(data)
        while view:
            view = view[os.write(fd, view) :]
        os.fsync(fd)
    finally:
        os.close(fd)
    return hashlib.sha256(data).hexdigest()


__all__ = ["DesignError", "design_for", "out_refusal", "suite_name", "write_design"]
