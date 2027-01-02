"""The verdict on a rerun that is already on disk, from the two runs' records alone.

A rerun that paused and was taken to its end, or one a person decided something in, is finished
after the command that made it. Here it is compared with the run it was made from: no model is
called, no session is started and nothing is written into either directory.

``rerun.rerun`` holds the inputs equal before it makes anything. Here both runs exist, so the two
records are held to each other on the same inputs: the brief, the seed and the other parameters,
the harness checkout, the target's head, the endpoint, the binary's version, and the tool
environment and the role interpreter where a record holds them. Two runs made from different
inputs are two runs, and the second is no rerun of the first. What a record does not hold is named
in the answer (``Comparison.not_recorded``) and never taken for equal. The harness running now
need not be the recorded one: it makes nothing, it only reads.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Any

from physgate.evaluation.observe.cost import require_ended
from physgate.evaluation.observe.exceptions import ManifestError, NotEndedError, RerunError
from physgate.evaluation.observe.manifest import read_run_events
from physgate.evaluation.observe.rerun import (
    RERUN_ADVICE,
    Comparison,
    advised,
    compare_runs,
    restarted,
)
from physgate.orchestrator.events import Event, SessionEnded, SessionSpawned
from physgate.orchestrator.exceptions import OrchestratorError
from physgate.orchestrator.run_config import RunConfig, load_run_config

#: The inputs a rerun is held to one by one, by field, as a refusal names them.
INPUTS: dict[str, str] = {
    "brief_sha256": "brief",
    "harness": "harness checkout",
    "target_head": "target's head",
    "endpoint": "endpoint",
    "claude_version": "binary's version",
    "tool_environment": "tool environment",
    "role_python": "role interpreter",
    "seed": "seed",
}
#: Measured again when a rerun is made and held to nothing: a difference is said, not refused.
#: Where a record lacks one there is no difference to say, and it is named as not recorded.
MEASURED_AGAIN: dict[str, str] = {
    "git_binary": "the git program",
    "os_layer": "the OS layer",
    "network_enforced": "whether the network limit is enforced",
    "binary": "the binary's own bytes",
}


def compare_on_disk(recorded: Path, rerun: Path) -> Comparison:
    """Compare ``rerun``, made before, with the run it was made from, and write nothing.

    Raises:
        RerunError: the two are one run or one is a copy of the other, a person restarted a
            module in either, or they were not made from the same inputs.
        NotEndedError: the recorded run has not ended, or the rerun has not and there is nothing
            to judge it on.
        ManifestError: either directory does not hold a complete run.
    """
    recorded, rerun = Path(recorded).resolve(), Path(rerun).resolve()
    if recorded == rerun:
        msg = "a run is not compared with itself"
        raise RerunError(msg, run_dir=str(recorded))
    mine, theirs = _config(recorded), _config(rerun)
    _two_runs((mine, read_run_events(recorded)), (theirs, read_run_events(rerun)))
    for run_dir, config in ((recorded, mine), (rerun, theirs)):
        if restarted(run_dir / "events.jsonl"):
            msg = "a run a person restarted a module of is no rerun, and has none"
            raise RerunError(msg, run_id=config.run_id, run_dir=str(run_dir))
    _same_inputs(mine, theirs)
    require_ended(recorded)
    try:
        compared = compare_runs(recorded, rerun)
    except NotEndedError as exc:
        raise advised(exc, RERUN_ADVICE) from None
    return compared.model_copy(
        update={
            "not_recorded": _not_recorded(mine, theirs),
            "measured_otherwise": tuple(
                name
                for field, name in MEASURED_AGAIN.items()
                if None not in (a := getattr(mine, field), b := getattr(theirs, field)) and a != b
            ),
        }
    )


def _config(run_dir: Path) -> RunConfig:
    try:
        return load_run_config(run_dir / "run.json")
    except OrchestratorError as exc:
        raise ManifestError(str(exc), **exc.context) from None


def _two_runs(
    recorded: tuple[RunConfig, Sequence[Event]], rerun: tuple[RunConfig, Sequence[Event]]
) -> None:
    """Refuse two directories that hold one run, under its own id or another.

    A session's id is drawn at random, and a run's first line carries the time it was written to
    the microsecond. A copy keeps both, also where its run id was changed and where it was taken
    further since.
    """
    (mine, events), (theirs, others) = recorded, rerun
    if mine.run_id == theirs.run_id:
        msg = "the two directories hold one run: a rerun has a run id of its own"
        raise RerunError(msg, run_id=mine.run_id)
    shared = sorted(_sessions(events) & _sessions(others))
    if shared or (events and others and events[0].ts == others[0].ts):
        msg = "the second run is a copy of the recorded one: it holds what only one run can"
        raise RerunError(
            msg,
            recorded=mine.run_id,
            rerun=theirs.run_id,
            shared=shared[0] if shared else str(events[0].ts),
        )


def _sessions(events: Sequence[Event]) -> set[str]:
    return {e.session_id for e in events if isinstance(e, SessionSpawned | SessionEnded)}


def _same_inputs(recorded: RunConfig, rerun: RunConfig) -> None:
    """Refuse two runs made from different inputs, as a new rerun is refused before it is made."""
    for field, name in INPUTS.items():
        mine, theirs = getattr(recorded, field), getattr(rerun, field)
        if mine != theirs:
            msg = f"the second run is no rerun of the recorded one: its {name} is another"
            raise RerunError(msg, recorded=_short(mine), rerun=_short(theirs))
    apart = {"run_id", "account", *INPUTS, *MEASURED_AGAIN}
    a, b = (c.model_dump(mode="json", exclude=apart) for c in (recorded, rerun))
    changed = sorted(k for k in a if a[k] != b[k])
    # The account is held by its name alone, as a rerun names it, where both records have one.
    if recorded.account and rerun.account and recorded.account.name != rerun.account.name:
        changed.append("account")
    if changed:
        msg = "the second run is no rerun of the recorded one: it was made with other parameters"
        raise RerunError(msg, changed=",".join(changed))


def _short(value: Any) -> str:  # noqa: ANN401 - a field of the configuration, of any type
    """An input as a refusal shows it: what names it, and not every package it holds."""
    for name in ("manifest_digest", "path"):
        if hasattr(value, name):
            return str(getattr(value, name))
    return "not recorded" if value is None else str(value)


def _not_recorded(recorded: RunConfig, rerun: RunConfig) -> tuple[str, ...]:
    """What a rerun is held to or measures, and a record of the two does not hold, by name."""
    sides = (recorded, rerun)
    said = {
        "the harness's commit": any(c.harness.commit is None for c in sides),
        "the tool environment": any(c.tool_environment is None for c in sides),
        "the role interpreter": any(c.role_python is None for c in sides),
        "the account": any(c.account is None for c in sides),
    }
    for field, name in MEASURED_AGAIN.items():
        # A run whose network is open has no limit to enforce, and its record lacks nothing.
        asked = (c for c in sides if field != "network_enforced" or c.network == "none")
        said[name] = any(getattr(c, field) is None for c in asked)
    return tuple(name for name, missing in said.items() if missing)
