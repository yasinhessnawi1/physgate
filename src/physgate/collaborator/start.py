"""Starting a run on the brief an interview froze: checked here, and not carried out from here.

A run is started by a person, with a seed, a parameters file, a target repository and a run
folder that the person gives. An interview gives none of them and its model chooses none. What
an interview can hand over is the frozen brief: its path, its sha256 and the interview's id.

Starting a run from an interview is not available yet (:data:`NOT_AVAILABLE`). Until it is, a
request to start is checked as it will be and then refused, and the refusal gives the command
a person runs at a terminal instead (:func:`command`), with a placeholder for everything the
person supplies. The run records the sha256 of the brief it was started on, so the person can
hold it to the digest they confirmed.

The checks, each re-read from the disk and none taken from what the process remembers:

1. the record shows that the person confirmed a brief with this sha256 and that it was frozen;
2. the frozen brief's bytes have this sha256, read without following a link;
3. the brief is still in the form a run may be started on (:mod:`physgate.briefs.check`);
4. the brief shows no canary of the held-out tier or of the reviewers' material, by the check
   a person's words are held to before they reach a role session.
"""

from __future__ import annotations

import hashlib
import os
import shlex
from dataclasses import dataclass
from pathlib import Path

from physgate.briefs.check import brief_problems
from physgate.collaborator.record import RECORD_NAME, RecordError, read_record
from physgate.orchestrator.canaries import CanaryCheck

#: The frozen brief, in the interview's folder.
BRIEF_NAME = "brief.md"
#: What the person supplies when they start the run, as the command names each.
SUPPLIED = ("SEED", "RUN-ID", "PARAMS", "TARGET", "RUN-DIR")
NOT_AVAILABLE = (
    "starting a run from an interview is not available yet; a person starts it at a terminal "
    "with the command given, supplying the seed, the run's id, the parameters file, the target "
    "repository and the run folder"
)


@dataclass(frozen=True)
class Refusal:
    """Why a run was not started, and the command a person runs instead, where the brief holds."""

    reason: str
    command: str | None = None


def command(brief: Path) -> str:
    """The command that starts a run on ``brief``, with a placeholder for what a person gives."""
    seed, run_id, params, target, run_dir = SUPPLIED
    return (
        f"physgate decompose {shlex.quote(str(brief))} --seed {seed} --run-id {run_id} "
        f"--params {params} --target {target} --run-dir {run_dir}"
    )


def read_frozen(folder: Path) -> bytes | None:
    """The frozen brief's bytes, read without following a link; ``None`` if it cannot be read."""
    try:
        fd = os.open(folder / BRIEF_NAME, os.O_RDONLY | os.O_NOFOLLOW)
    except OSError:
        return None
    with os.fdopen(fd, "rb") as handle:
        return handle.read()


def frozen_sha256(folder: Path) -> str | None:
    """The sha256 the record says the person confirmed and the harness froze, if it says so.

    Raises:
        RecordError: the record is not one this package wrote.
    """
    lines = read_record(folder / RECORD_NAME)
    confirmed = {
        line.arguments.get("brief_sha256")
        for line in lines
        if line.actor == "human" and line.action == "confirm"
    }
    for line in lines:
        froze = line.actor == "deterministic" and line.action == "freeze"
        digest = line.arguments.get("brief_sha256")
        if froze and line.outcome == "carried_out" and digest in confirmed:
            return str(digest)
    return None


def request_start(folder: Path, brief_sha256: str, check: CanaryCheck) -> Refusal:
    """Check a request to start a run on the interview's frozen brief; today, always a refusal.

    The refusal carries the command only where every check held: a brief that fails one is not
    handed on, by any way.
    """
    try:
        frozen = frozen_sha256(folder)
    except RecordError as exc:
        return Refusal(f"the interview's record cannot be read: {exc}")
    if frozen is None or frozen != brief_sha256:
        return Refusal("no brief with that sha256 was confirmed and frozen in this interview")
    data = read_frozen(folder)
    if data is None or hashlib.sha256(data).hexdigest() != brief_sha256:
        return Refusal("the frozen brief's file is not the bytes that were confirmed")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return Refusal("the frozen brief is not UTF-8 text")
    problems = brief_problems(text)
    if problems:
        return Refusal("the frozen brief is not in the form a run is started on: " + problems[0])
    seen = check.seen(text)
    if seen is not None:
        return Refusal(f"the frozen brief shows a canary ({seen}); no run is started on it")
    return Refusal(NOT_AVAILABLE, command(folder / BRIEF_NAME))
