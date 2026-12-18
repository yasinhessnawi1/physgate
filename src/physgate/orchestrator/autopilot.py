"""``physgate autopilot``: drive a run to its end, waiting out the usage limit, rules at level 5.

The run's own ``resume`` is driven again and again (:func:`~physgate.orchestrator.autonomy.drive`):

- where it ends waiting for the account's usage limit (exit 75), the command sleeps to the reset
  the run's log names and drives it again: the launch kit's wait, built in, at either level;
- at level 5, every open item is decided by its rule and every module a rule ended is restarted
  with a re-plan (:mod:`physgate.orchestrator.autonomy`), and the run is driven again.

It stops once a drive ends with nothing left to wait for or decide, and exits as that drive did;
or once its bound on drives (``--max-drives``) is spent, with
:data:`~physgate.orchestrator.autonomy.EXIT_DRIVES_SPENT`, so it never loops for good. Every step
is one the commands a person would run take: ``resume``, a decision written to the queue by
:func:`~physgate.orchestrator.queue.record_decision`, and ``restart-role --replan``'s three steps,
each bound to the digest the one before printed.

A stop signal (SIGTERM, an interrupt, a hang-up) between drives ends the command cleanly: a wait
ends at once, and a step that writes the run's record (a rule's lines and decisions, a restart)
is let finish first, so nothing is left half written. Inside a drive, or a restart's
re-plan call, the signal is the step's own to handle, as it is for the command a person runs:
its sessions are stopped and their credentials removed before it ends. Whatever ends the command,
no credential file of a call it made is left (the sweep the next command on a killed run makes).
It says why it stopped, and after how many drives, on one line of standard error: ``ended``,
``drives_spent`` or the signal's name. No line is written to the run's record for it, so a run at
level 4 is recorded as it was.
"""

from __future__ import annotations

import argparse
import contextlib
import getpass
import json
import os
import signal
import sys
import threading
import time
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from types import FrameType
from typing import TypeVar

from physgate.orchestrator import autonomy
from physgate.orchestrator.common import utc_now
from physgate.orchestrator.credentials import remove_held_secrets
from physgate.orchestrator.events import RuleApplied, read_events
from physgate.orchestrator.exceptions import OrchestratorError
from physgate.orchestrator.ports import MaterialCheck
from physgate.orchestrator.record import RunRecord
from physgate.orchestrator.replan import Called, Replanned, ReplanStore
from physgate.orchestrator.replay import replay
from physgate.orchestrator.run_config import RunConfig, load_run_config
from physgate.orchestrator.stop_signals import (
    STOP_SIGNALS,
    on_stop_signals,
    remove_left_credentials,
)
from physgate.orchestrator.waiting import EXIT_WAITING_FOR_LIMIT, limit_wait

#: The change a restart by the rule writes under the module's specification.
RESTART_NOTE = (
    "Restarted by the level 5 rule: every attempt of this module was rejected. Its specification "
    "is written again from the review's findings."
)
#: The most drives one command makes where ``--max-drives`` names none.
MAX_DRIVES = 1_000
#: How long a drive that waits for the usage limit is waited for where its record names no reset.
UNNAMED_RESET_WAIT_S = 300

_T = TypeVar("_T")

#: What makes a re-plan's one call, given the run's configuration.
Caller = Callable[[RunConfig], Callable[[str, Path, str], Called]]


@dataclass(frozen=True)
class Ports:
    """What a restart reaches outside the run's record, each a test's to replace.

    ``store_for`` is the run branch the specifications are read from and written to; ``caller``
    makes a re-plan's one call, its credential read only then; ``material`` is what a text a
    session will read is held to.
    """

    store_for: Callable[[RunConfig], ReplanStore]
    caller: Caller
    material: Callable[[RunConfig], MaterialCheck]


class _Stopped(Exception):  # noqa: N818 - a stop, not an error
    """A stop signal that reached the command between its steps."""

    def __init__(self, signum: int) -> None:
        super().__init__(signal.Signals(signum).name)
        self.signum = signum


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
        # A wait whose record names no reset is waited a while all the same, never driven again
        # at once: a drive that waits again would otherwise spend the bound on drives at once.
        unnamed = utc_now() + timedelta(seconds=UNNAMED_RESET_WAIT_S)
        return autonomy.Driven(code, datetime.fromisoformat(after) if after else unnamed)

    return once


def _decide(run_dir: Path) -> Callable[[], list[RuleApplied]]:
    def decide() -> list[RuleApplied]:
        state = replay(read_events(run_dir / "events.jsonl"))
        return autonomy.decide_open_items(run_dir, state, _emit(run_dir))

    return decide


def _restart(run_dir: Path, *, brief: bytes, ports: Ports) -> Callable[[], list[str]]:
    from physgate.orchestrator.replan import replan_role  # noqa: PLC0415
    from physgate.orchestrator.restart import restart_role  # noqa: PLC0415

    def restarted(subtask_id: str, *, dry_run: bool, sha256: str | None, replan: bool) -> str:
        done = restart_role(
            run_dir,
            store_for=ports.store_for,
            subtask=subtask_id,
            role=None,
            note=RESTART_NOTE,
            by=autonomy.LEVEL5_BY,
            os_user=getpass.getuser(),
            material=ports.material(load_run_config(run_dir / "run.json")),
            dry_run=dry_run,
            sha256=sha256,
            replan=replan,
        )
        return done.proposal.sha256

    def replanned(subtask_id: str, *, dry_run: bool, sha256: str | None) -> Replanned:
        if not dry_run:
            # A call a kill left may hold its credential still: removed before this one is made.
            remove_left_credentials(run_dir)
        return replan_role(
            run_dir,
            store_for=ports.store_for,
            subtask=subtask_id,
            role=None,
            note=RESTART_NOTE,
            by=autonomy.LEVEL5_BY,
            brief=brief,
            material=ports.material(load_run_config(run_dir / "run.json")),
            dry_run=dry_run,
            sha256=sha256,
            caller=ports.caller,
        )

    def restart() -> list[str]:
        events = read_events(run_dir / "events.jsonl")
        done: list[str] = []
        for subtask_id in autonomy.owed_restarts(replay(events), events):
            try:
                # The call's own stop: a signal during it stops its process and removes its
                # credential before the command ends, as restart-role's does.
                with on_stop_signals():
                    shown = replanned(subtask_id, dry_run=True, sha256=None)
                    made = replanned(subtask_id, dry_run=False, sha256=shown.bound.sha256)
                answered = made.restart
                sha256 = (
                    answered.sha256
                    if answered is not None
                    # The re-plan's call is spent with no answer: the restart is under the old one.
                    else restarted(subtask_id, dry_run=True, sha256=None, replan=False)
                )
                restarted(subtask_id, dry_run=False, sha256=sha256, replan=answered is not None)
            except OrchestratorError as exc:
                # Refused: said on a line of its own, which no count takes as a rule applied.
                _emit(run_dir)(
                    {
                        "rule": "restart_refused",
                        "subtask_id": subtask_id,
                        "detail": f"the restart was refused: {exc}"[:900],
                    }
                )
                continue
            # Written once the restart is taken: a line names only a restart that was made.
            _emit(run_dir)(
                {
                    "rule": "restart_replan",
                    "subtask_id": subtask_id,
                    "detail": "re-planned" if answered else "the re-plan gave no answer",
                }
            )
            done.append(subtask_id)
        return done

    return restart


def _resumed(run_dir: Path) -> None:
    _emit(run_dir)({"rule": "limit_resumed", "detail": "the run resumed at the account's reset"})


class _Guard:
    """A stop signal between the command's steps ends it; one during a step waits for its end.

    A wait (the usage limit's sleep) ends at once with :class:`_Stopped`. A step that writes the
    run's record (a rule's lines and decisions, a restart's) is let finish, so nothing is left
    half written, and the command stops after it. A step that holds a session or a call puts its
    own handler in for its length (``resume``'s, a re-plan's) and puts this one back after.
    """

    def __init__(self) -> None:
        self.stepping = False
        self.pending: int | None = None

    def handle(self, signum: int, _frame: FrameType | None) -> None:
        if self.stepping:
            self.pending = signum
            return
        raise _Stopped(signum)

    def step(self, body: Callable[[], _T]) -> Callable[[], _T]:
        def guarded() -> _T:
            self.stepping = True
            try:
                return body()
            finally:
                self.stepping = False
                if self.pending is not None:
                    raise _Stopped(self.pending)

        return guarded

    @contextlib.contextmanager
    def installed(self) -> Iterator[None]:
        """Inside, the stop signals are this guard's; a signal the launcher ignored stays so."""
        if threading.current_thread() is not threading.main_thread():
            yield
            return
        found: dict[signal.Signals, object] = {}
        for signum in STOP_SIGNALS:
            handler = signal.getsignal(signum)
            if handler == signal.SIG_IGN:
                continue
            found[signum] = handler
            signal.signal(signum, self.handle)
        try:
            yield
        finally:
            for each, before in found.items():
                signal.signal(each, before)  # type: ignore[arg-type]


def _say(reason: str, drives: int, code: int) -> None:
    line = {"autopilot_stopped": reason, "drives": drives, "exit": code}
    with contextlib.suppress(OSError, ValueError):
        sys.stderr.write(json.dumps(line, sort_keys=True) + "\n")
        sys.stderr.flush()


def default_ports(target: Path, run_dir: Path, environ: Mapping[str, str] | None = None) -> Ports:
    """The command's own ports: the run branch in ``target``, and the real call and check."""
    from physgate.orchestrator.cli import _replan_caller, material_check  # noqa: PLC0415
    from physgate.orchestrator.merge import RunGit  # noqa: PLC0415
    from physgate.orchestrator.restart import GitSpecs  # noqa: PLC0415

    def store_for(config: RunConfig) -> ReplanStore:
        return GitSpecs(RunGit(repo=target, run_dir=run_dir, run_id=config.run_id))

    return Ports(
        store_for=store_for,
        caller=_replan_caller(os.environ if environ is None else environ),
        material=material_check,
    )


def autopilot(
    args: argparse.Namespace,
    main: Callable[[Sequence[str]], int],
    *,
    ports: Ports | None = None,
    now: Callable[[], datetime] = utc_now,
    sleep: Callable[[float], None] = time.sleep,
) -> int:
    """The command: drive ``resume`` with ``args.rest`` until nothing is left to wait or decide.

    ``ports``, ``now`` and ``sleep`` are the command's own unless a test gives its stand-ins.
    """
    run_dir = args.run_dir.resolve()
    rest = list(args.rest[1:] if args.rest[:1] == ["--"] else args.rest)
    config = load_run_config(run_dir / "run.json")
    level5 = config.autonomy == "level5"
    brief = args.brief.read_bytes() if args.brief is not None else b""
    if level5 and args.brief is None:
        msg = "a run at level 5 restarts its modules with a re-plan, which is sent the brief"
        raise OrchestratorError(msg, run_dir=str(run_dir))
    rounds = getattr(args, "max_drives", None) or MAX_DRIVES
    used = ports if ports is not None else default_ports(args.target.resolve(), run_dir)
    said: list[tuple[str, int]] = []
    code = 1
    guard = _Guard()
    try:
        with guard.installed():
            code = autonomy.drive(
                run_once=_run_once(main, ["--run-dir", str(run_dir), *rest], run_dir),
                level5=level5,
                decide=guard.step(_decide(run_dir)),
                restart=guard.step(_restart(run_dir, brief=brief, ports=used)),
                now=now,
                sleep=sleep,
                limit_resumed=guard.step(lambda: _resumed(run_dir)),
                rounds=rounds,
                stopped=lambda reason, drives: said.append((reason, drives)),
            )
    except _Stopped as stop:
        code = 128 + stop.signum
        said.append((str(stop), 0))
    finally:
        # Whatever ended the command: no credential file of a call it made is left behind.
        remove_held_secrets()
        remove_left_credentials(run_dir)
        reason, drives = said[-1] if said else ("raised", 0)
        _say(reason, drives, code)
    return code
