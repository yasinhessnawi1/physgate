"""``physgate autopilot``: drive a run to its end, waiting out the usage limit, rules at level 5.

The run's own ``resume`` is driven again and again (:func:`~physgate.orchestrator.autonomy.drive`):

- where it ends waiting for the account's usage limit (exit 75), the command sleeps to the reset
  the run's log names and drives it again: the launch kit's wait, built in, at either level;
- at level 5, every open item is decided by its rule and every module a rule ended is restarted
  with a re-plan (:mod:`physgate.orchestrator.autonomy`), and the run is driven again.

It stops once a drive ends with nothing left to wait for or decide, and exits as that drive did.
Every step is one the commands a person would run take: ``resume``, a decision written to the
queue by :func:`~physgate.orchestrator.queue.record_decision`, and ``restart-role --replan``'s
three steps, each bound to the digest the one before printed.
"""

from __future__ import annotations

import argparse
import getpass
import os
from collections.abc import Callable, Sequence
from datetime import datetime
from pathlib import Path

from physgate.orchestrator import autonomy
from physgate.orchestrator.common import utc_now
from physgate.orchestrator.events import RuleApplied, read_events
from physgate.orchestrator.exceptions import OrchestratorError
from physgate.orchestrator.record import RunRecord
from physgate.orchestrator.replan import Called, Replanned
from physgate.orchestrator.replay import replay
from physgate.orchestrator.run_config import RunConfig, load_run_config
from physgate.orchestrator.waiting import EXIT_WAITING_FOR_LIMIT, limit_wait

#: The change a restart by the rule writes under the module's specification.
RESTART_NOTE = (
    "Restarted by the level 5 rule: every attempt of this module was rejected. Its specification "
    "is written again from the review's findings."
)


def _emit(run_dir: Path) -> Callable[[dict[str, object]], RuleApplied]:
    def emit(fields: dict[str, object]) -> RuleApplied:
        record = RunRecord(load_run_config(run_dir / "run.json"), run_dir)
        try:
            line = RuleApplied.model_validate({**record.envelope(), **fields})
            record.emit(line)
        finally:
            record.close()
        return line

    return emit


def _run_once(
    main: Callable[[Sequence[str]], int], argv: Sequence[str], run_dir: Path
) -> Callable[[], autonomy.Driven]:
    def once() -> autonomy.Driven:
        code = main(["resume", *argv])
        if code != EXIT_WAITING_FOR_LIMIT:
            return autonomy.Driven(code)
        waiting = limit_wait(run_dir, utc_now(), limit_reset=False)
        after = waiting["resume_after"] if waiting else None
        return autonomy.Driven(code, datetime.fromisoformat(after) if after else utc_now())

    return once


def _decide(run_dir: Path) -> Callable[[], list[RuleApplied]]:
    def decide() -> list[RuleApplied]:
        state = replay(read_events(run_dir / "events.jsonl"))
        return autonomy.decide_open_items(run_dir, state, _emit(run_dir))

    return decide


def _restart(
    run_dir: Path,
    *,
    target: Path,
    brief: bytes,
    caller: Callable[[RunConfig], Callable[[str, Path, str], Called]],
) -> Callable[[], list[str]]:
    from physgate.orchestrator.cli import material_check  # noqa: PLC0415 - the command's own
    from physgate.orchestrator.merge import RunGit  # noqa: PLC0415
    from physgate.orchestrator.replan import replan_role  # noqa: PLC0415
    from physgate.orchestrator.restart import GitSpecs, restart_role  # noqa: PLC0415

    def store_for(config: RunConfig) -> GitSpecs:
        return GitSpecs(RunGit(repo=target, run_dir=run_dir, run_id=config.run_id))

    def restarted(subtask_id: str, *, dry_run: bool, sha256: str | None, replan: bool) -> str:
        done = restart_role(
            run_dir,
            store_for=store_for,
            subtask=subtask_id,
            role=None,
            note=RESTART_NOTE,
            by=autonomy.LEVEL5_BY,
            os_user=getpass.getuser(),
            material=material_check(load_run_config(run_dir / "run.json")),
            dry_run=dry_run,
            sha256=sha256,
            replan=replan,
        )
        return done.proposal.sha256

    def replanned(subtask_id: str, *, dry_run: bool, sha256: str | None) -> Replanned:
        return replan_role(
            run_dir,
            store_for=store_for,
            subtask=subtask_id,
            role=None,
            note=RESTART_NOTE,
            by=autonomy.LEVEL5_BY,
            brief=brief,
            material=material_check(load_run_config(run_dir / "run.json")),
            dry_run=dry_run,
            sha256=sha256,
            caller=caller,
        )

    def restart() -> list[str]:
        events = read_events(run_dir / "events.jsonl")
        done: list[str] = []
        for subtask_id in autonomy.owed_restarts(replay(events), events):
            shown = replanned(subtask_id, dry_run=True, sha256=None)
            made = replanned(subtask_id, dry_run=False, sha256=shown.bound.sha256)
            answered = made.restart
            sha256 = (
                answered.sha256
                if answered is not None
                # The re-plan's call is spent with no answer: the restart is under the old one.
                else restarted(subtask_id, dry_run=True, sha256=None, replan=False)
            )
            _emit(run_dir)(
                {
                    "rule": "restart_replan",
                    "subtask_id": subtask_id,
                    "detail": "re-planned" if answered else "the re-plan gave no answer",
                }
            )
            restarted(subtask_id, dry_run=False, sha256=sha256, replan=answered is not None)
            done.append(subtask_id)
        return done

    return restart


def _resumed(run_dir: Path) -> None:
    _emit(run_dir)({"rule": "limit_resumed", "detail": "the run resumed at the account's reset"})


def autopilot(args: argparse.Namespace, main: Callable[[Sequence[str]], int]) -> int:
    """The command: drive ``resume`` with ``args.rest`` until nothing is left to wait or decide."""
    from physgate.orchestrator.cli import _replan_caller  # noqa: PLC0415

    run_dir = args.run_dir.resolve()
    rest = list(args.rest[1:] if args.rest[:1] == ["--"] else args.rest)
    config = load_run_config(run_dir / "run.json")
    level5 = config.autonomy == "level5"
    brief = args.brief.read_bytes() if args.brief is not None else b""
    if level5 and args.brief is None:
        msg = "a run at level 5 restarts its modules with a re-plan, which is sent the brief"
        raise OrchestratorError(msg, run_dir=str(run_dir))
    return autonomy.drive(
        run_once=_run_once(main, ["--run-dir", str(run_dir), *rest], run_dir),
        level5=level5,
        decide=_decide(run_dir),
        restart=_restart(
            run_dir, target=args.target.resolve(), brief=brief, caller=_replan_caller(os.environ)
        ),
        now=utc_now,
        limit_resumed=lambda: _resumed(run_dir),
    )
