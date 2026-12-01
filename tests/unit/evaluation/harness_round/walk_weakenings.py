"""The round's source weakened, one guard at a time: what a test of the walk walks against.

Each weakening is a guard of the one door, or of the proof it asks for, taken out of a copy of
the source by exact replacements (each text must be there once). The walk is run against the
copy in a process of its own, and must break a rule: a walk that keeps every rule over a round
whose door asks nothing is no evidence that the door is held.

``KEPT`` names, for each weakening, seeds of the walk that break a rule on it. They are among
the seeds the suite walks on every run, so the suite's own walk is red on each weakening; the
row runs those seeds only, to stay within its time. ``PHYSGATE_WALK_WEAKENED_SEEDS`` (``a-b``)
has the rows walk a whole range instead and say, per weakening, which of its seeds broke a rule.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

import physgate

SRC = Path(physgate.__file__).resolve().parents[1]
ROOT = SRC.parent
RUNNER = "physgate/evaluation/baseline/runner.py"
WALK = (
    "tests/unit/evaluation/harness_round/"
    "test_however_a_round_is_walked_no_session_follows_one_that_was_not_proven_to_show_nothing.py"
)
SEEDED = "test_a_walk_from_any_seed"

_DOOR_LINK = (
    '    link = ledger.lines[0].get("rerun_of")\n    if link is None:\n        # By the ledger',
    "    link = None\n    if link is None:\n        # By the ledger",
)
_NO_START_REFUSAL = (
    "    away: list[str] = []\n    for entry in runs.trials:\n        try:\n"
    "            config = load_run_config",
    "    away: list[str] = []\n    for entry in ():\n        try:\n"
    "            config = load_run_config",
)

#: Each weakening by what it takes away: the replacements, each ``(file, old, new)``.
WEAKENINGS: dict[str, tuple[tuple[str, str, str], ...]] = {
    "the door asks nothing": (
        (RUNNER, "    _proved_before(trial, held, session)\n    name = f", "    name = f"),
    ),
    "the round's own proof is passed over": (
        (
            RUNNER,
            "    if session > 1:\n        # A session of this round's own: the one before it,",
            "    if session > 1:\n        return\n    if session > 1:\n"
            "        # A session of this round's own: the one before it,",
        ),
    ),
    "the door passes over the earlier round's proof": ((RUNNER, *_DOOR_LINK),),
    "nothing asks for the earlier round's proof": (
        (RUNNER, *_DOOR_LINK),
        (
            RUNNER,
            "    _linked_proof(store, role, earlier_out, earlier, index, session, trial.tier)\n"
            "    return {",
            "    return {",
        ),
    ),
    "what was read is enough, surveyed or not": (
        (
            RUNNER,
            "    if _survey_found_something(earlier, index, session):\n        # Found, at any",
            "    return\n    if _survey_found_something(earlier, index, session):\n"
            "        # Found, at any",
        ),
    ),
    "what was surveyed is enough, read or not": (
        (
            RUNNER,
            "    if read is None:\n        # A record is what a session that ended leaves;",
            "    if False:\n        # A record is what a session that ended leaves;",
        ),
    ),
    "only its process facts say a session ran": (
        (
            RUNNER,
            "        _left_its_hold(ledger, index, session)\n"
            '        or os.path.lexists(sdir / "process.json")\n'
            '        or _holds_bytes(sdir / "stdout.jsonl")',
            '        os.path.lexists(sdir / "process.json")',
        ),
    ),
    "a killed session whose stream or place is gone is run again": (
        (
            RUNNER,
            '    if ran and not (left["place"] and left["session"] and '
            '(left["stream"] or was_read)):',
            "    if False:",
        ),
    ),
    "the arm is not given the round's word that a session left its hold": (
        (RUNNER, "            before_release=released,\n", ""),
    ),
    "a root a start made again counts as there, and no start is refused for a root": (
        (
            RUNNER,
            "    return [\n        root for root in held_out if not os.path.lexists(root) "
            "or os.path.realpath(root) in empty\n    ]",
            "    return [root for root in held_out if not os.path.lexists(root)]",
        ),
        (RUNNER, *_NO_START_REFUSAL),
    ),
    "no start is refused for a root that is away": ((RUNNER, *_NO_START_REFUSAL),),
    "a ledger line that cannot be written is passed over": (
        (
            RUNNER,
            '            where = {"entry": str(line["index"])} if "index" in line else {}\n'
            "            raise BaselineError(\n                msg,\n"
            "                refused_because=NOT_WRITTEN,\n"
            '                line=str(line.get("kind")),\n'
            "                error=str(exc.strerror),\n                **where,\n"
            "            ) from None",
            "            del exc, msg",
        ),
    ),
}

#: Seeds of the walk that break a rule on each weakening; every one is walked by the suite.
KEPT: dict[str, tuple[int, ...]] = {
    "a killed session whose stream or place is gone is run again": (38, 39, 83),
    "a ledger line that cannot be written is passed over": (78, 96, 106),
    "a root a start made again counts as there, and no start is refused for a root": (7, 72, 88),
    "no start is refused for a root that is away": (7, 72, 88),
    "nothing asks for the earlier round's proof": (25, 29, 64),
    "only its process facts say a session ran": (38, 39, 83),
    "the arm is not given the round's word that a session left its hold": (38, 39, 83),
    "the door asks nothing": (7, 72, 88),
    "the door passes over the earlier round's proof": (166, 189),
    "the round's own proof is passed over": (7, 72, 88),
    "what was read is enough, surveyed or not": (25, 29, 53),
    "what was surveyed is enough, read or not": (47, 164),
}

KEPT_SEEDS = tuple(sorted({seed for seeds in KEPT.values() for seed in seeds}))


def occurrences(name: str) -> list[int]:
    """How often each text a weakening replaces stands in the source as it is."""
    return [(SRC / file).read_text().count(old) for file, old, _new in WEAKENINGS[name]]


def weakened(name: str, into: Path) -> Path:
    """A copy of the source with the weakening ``name`` applied; its ``src`` directory."""
    copy = into / "src"
    shutil.copytree(SRC, copy, ignore=shutil.ignore_patterns("__pycache__", "*.egg-info"))
    for file, old, new in WEAKENINGS[name]:
        path = copy / file
        text = path.read_text()
        assert text.count(old) == 1, f"{name}: the text is there {text.count(old)} times"
        path.write_text(text.replace(old, new))
    return copy


@dataclass(frozen=True)
class Walked:
    """How the walk's seeds ended against one copy of the source."""

    #: Each seed that broke a rule, with the rule's first line.
    broken: dict[int, str]
    #: Each seed that kept every rule.
    kept: tuple[int, ...]
    #: Each seed that ended on anything else: no rule's word, and never counted as one.
    errors: dict[int, str]


def walk_against(src: Path, seeds: tuple[int, ...], work: Path) -> Walked:
    """Walk ``seeds`` against the source at ``src``, in a process of its own; how each ended."""
    env = {
        **os.environ,
        "PYTHONPATH": str(src),
        "PYTHONPYCACHEPREFIX": str(work / "pycache"),
        "PHYSGATE_WALK_SEEDLIST": ",".join(str(seed) for seed in seeds),
        "PHYSGATE_WALK_TALLY": str(work / "tally"),
    }
    where = subprocess.run(
        [sys.executable, "-c", "import physgate; print(physgate.__file__)"],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    assert where.startswith(str(src)), f"the walk would import the source from {where}"
    basetemp = f"--basetemp={work / 'bt'}"
    args = ["-m", "pytest", "-q", "-p", "no:cacheprovider", "-n", "0", basetemp, WALK, "-k", SEEDED]
    subprocess.run([sys.executable, *args], cwd=ROOT, env=env, capture_output=True, check=False)
    broken: dict[int, str] = {}
    kept: list[int] = []
    errors: dict[int, str] = {}
    tally = work / "tally"
    for line in tally.read_text().splitlines() if tally.exists() else ():
        seed, _steps, _sessions, _after, ended = line.split(" ", 4)
        if ended.startswith("BROKEN "):
            broken[int(seed)] = ended[len("BROKEN ") :]
        elif ended == "kept":
            kept.append(int(seed))
        else:
            errors[int(seed)] = ended
    assert set(broken) | set(kept) | set(errors) == set(seeds), "not every seed was walked"
    return Walked(broken, tuple(kept), errors)
