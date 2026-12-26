"""``physgate autopilot``: drive a run to its end, waiting out the usage limit, rules at level 5.

The run's own ``resume`` is driven again and again (:func:`~physgate.orchestrator.autonomy.drive`):

- where it ends waiting for the account's usage limit (exit 75), the command sleeps to the reset
  the run's log names and drives it again: the launch kit's wait, built in, at either level;
- at level 5, every open item is decided by its rule and every module a rule ended is restarted
  with a re-plan (:mod:`physgate.orchestrator.autonomy`), and the run is driven again; a part
  the run's parts sheet (``--parts-sheet``) lists as on hand is had, every other part is made
  and found;
- at level 5, after every drive, every find record on the run branch is read again and the
  reading written on the run's log (:func:`recheck_finds`), against the run's last reading or,
  before its first, the last reading of an earlier run of the brief (``--finds-since``).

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
It says why it stopped, and how many drives it began, on one line of standard error and of
:data:`STOPS_FILE` in the run's directory: ``ended``, ``resume_failed`` (at level 5),
``drives_spent`` or the signal's name. A signal during a drive ends the process in that drive's
own handler, so no line is written for it then. Nothing is written to the run's record for a
stop, so a run at level 4 is recorded as it was.

A run has one driver. Each line the command writes itself is written under the run directory's
lock, as a restart's are (:func:`_alone`): where another command drives the run by then, nothing
is written to the run's record, and the command ends with that said. The line of
:data:`STOPS_FILE` is no part of that record, and is written without the lock.

A re-plan's call is made once per restart, never again. A command that ended before the restart
the call was for, or a call the harness refused once it had ended, does not cost the module that
restart: the rule's next pass makes it, in the same command if that drives again and in the next
one if not. The module restarts under the answer the log holds of the rule's own re-plan, or under
the old specification where that gave no answer, was refused or left no result on the log. An
answer that drops or rewords a criterion of the old specification is refused, since no person
reads it, and the rule's line says so (:func:`~physgate.orchestrator.replan.lost_criteria`), as is
one that no longer names a design node another module's specification names too
(:func:`~physgate.orchestrator.replan.lost_nodes`); one an earlier version of the harness took is
held to the same before it is used. An answer to a
re-plan a person made is theirs to confirm: the rule's restart of that module is refused, and the
module waits for them. A person's re-plan that gave no answer is spent, as the rule's own is.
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
from pathlib import Path, PurePosixPath
from types import FrameType
from typing import TypeVar

from physgate.build.bom.sheet import SheetError
from physgate.orchestrator import autonomy, restart_rules
from physgate.orchestrator.common import utc_now
from physgate.orchestrator.credentials import remove_held_secrets
from physgate.orchestrator.events import (
    Event,
    FindsRechecked,
    RestartReplanned,
    Resumed,
    RuleApplied,
    read_events,
)
from physgate.orchestrator.exceptions import OrchestratorError, QueueError
from physgate.orchestrator.find import FIND_DIR, is_find_path, last_readings, rechecked
from physgate.orchestrator.git import git, git_blob
from physgate.orchestrator.ports import MaterialCheck
from physgate.orchestrator.queue import _undriven
from physgate.orchestrator.record import RunRecord
from physgate.orchestrator.replan import (
    Called,
    Replanned,
    ReplanStore,
    call_dir,
    lost_criteria,
    lost_nodes,
    paired_nodes,
    says_lost,
    says_unnamed,
)
from physgate.orchestrator.replay import RunState, replay
from physgate.orchestrator.run_config import RunConfig, load_run_config
from physgate.orchestrator.stop_signals import (
    DRIVER_WAIT_S,
    STOP_SIGNALS,
    on_stop_signals,
    remove_left_credentials,
)
from physgate.orchestrator.waiting import EXIT_WAITING_FOR_LIMIT, limit_wait

#: The change a restart by the rule writes under the module's specification, and the re-plan is
#: sent. An answer on a run's log is bound to these words by their digest, so they stay as they
#: are: other words would refuse the restart of a run stopped between its answer and its restart.
RESTART_NOTE = (
    "Restarted by the level 5 rule: every attempt of this module was rejected. Its specification "
    "is written again from the review's findings."
)
#: The change it writes in their place where the restart issues no answer. No longer than the
#: other: a specification at its size limit then restarts with either.
UNCHANGED_NOTE = (
    "Restarted by the level 5 rule: this module ended without a merge. Its specification is "
    "unchanged: no re-plan's answer was used."
)
#: The most drives one command makes where ``--max-drives`` names none.
MAX_DRIVES = 1_000
#: The file in the run's directory each stop of the command is appended to, one line each: why
#: it stopped, after how many drives, with what exit. Beside the run's record, never in it.
STOPS_FILE = "autopilot-stops.jsonl"
#: How long a drive that waits for the usage limit is waited for where its record names no reset.
UNNAMED_RESET_WAIT_S = 300

#: How often the run directory's lock is asked for again while another command holds it.
_LOCK_WAIT_S = 0.05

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


class _Stopped(BaseException):  # noqa: N818 - a stop, not an error: never caught as one
    """A stop signal that reached the command between its steps."""

    def __init__(self, signum: int) -> None:
        super().__init__(signal.Signals(signum).name)
        self.signum = signum


@contextlib.contextmanager
def _alone(run_dir: Path) -> Iterator[None]:
    """Inside, no other command drives the run: its directory's lock is held here.

    Asked for as long as a driving command asks (:data:`DRIVER_WAIT_S`), so a look or a sweep of
    another command's does not end this one. Never asked for inside itself: the kernel refuses it.

    Raises:
        QueueError: a command drives the run; nothing was written.
    """
    deadline = time.monotonic() + DRIVER_WAIT_S
    while True:
        held = _undriven(run_dir, "autopilot writes nothing to the run's record and stops")
        try:
            held.__enter__()
        except QueueError:
            if time.monotonic() >= deadline:
                raise
            time.sleep(_LOCK_WAIT_S)
        else:
            break
    try:
        yield
    finally:
        held.__exit__(None, None, None)


def _write(run_dir: Path, fields: dict[str, object]) -> RuleApplied:
    """One line of a rule's, written while no other command drives the run."""
    with _alone(run_dir):
        return _emit(run_dir)(fields)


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


def _resumes(run_dir: Path) -> int:
    """How many times the run's log says it was resumed; none where it cannot be read."""
    try:
        return sum(isinstance(e, Resumed) for e in read_events(run_dir / "events.jsonl"))
    except (OSError, OrchestratorError):
        return 0


def without_replaced_word(rest: Sequence[str]) -> list[str]:
    """``resume``'s arguments without ``--credential-replaced``, however short it was written.

    The parser takes any beginning of an option that is no other option's, and ``--cr`` is the
    shortest of this one.
    """
    return [
        one
        for one in rest
        if not (one.startswith("--cr") and "--credential-replaced".startswith(one))
    ]


def _run_once(
    main: Callable[[Sequence[str]], int], argv: Sequence[str], run_dir: Path
) -> Callable[[], autonomy.Driven]:
    """One drive of ``resume`` with ``argv``, each time it is called.

    A person's word that a refused credential was replaced is of one resume. Once a drive has
    resumed the run it is given no more: ``resume`` refuses it for a run that is not halted on
    one, which would end the command at its second drive. Until then it stays, so a word given
    wrongly is still refused.
    """
    before = _resumes(run_dir)

    def once() -> autonomy.Driven:
        taken = _resumes(run_dir) > before
        code = main(["resume", *(without_replaced_word(argv) if taken else argv)])
        if code != EXIT_WAITING_FOR_LIMIT:
            return autonomy.Driven(code)
        waiting = limit_wait(run_dir, utc_now(), limit_reset=False)
        after = waiting["resume_after"] if waiting else None
        # A wait whose record names no reset is waited a while all the same, never driven again
        # at once: a drive that waits again would otherwise spend the bound on drives at once.
        unnamed = utc_now() + timedelta(seconds=UNNAMED_RESET_WAIT_S)
        return autonomy.Driven(code, datetime.fromisoformat(after) if after else unnamed)

    return once


def _branch_finds(target: Path, commit: str) -> dict[str, bytes]:
    """Every find record the run branch holds at ``commit``, by node, as its bytes."""
    listed = git(
        target, "ls-tree", "-r", "-z", "--name-only", commit, "--", f"{FIND_DIR}/",
        objects_only=True, errors="surrogateescape",
    )  # fmt: skip
    return {
        PurePosixPath(path).stem: git_blob(target, f"{commit}:{path}")
        for path in listed.split("\0")
        if path and is_find_path(path)
    }


def recheck_finds(run_dir: Path, target: Path, since: Path | None = None) -> FindsRechecked | None:
    """Read every find record on the run branch again, and write the reading on the run's log.

    Against the run's last reading, or, before its first, the last reading of the run at
    ``since`` (an earlier evaluation run of the same brief), so each run monitors the finds
    the last one made. Written where the branch moved since the last reading, or where none was
    written yet and a record is there to read; ``None`` where nothing was written.

    Raises:
        QueueError: another command drives the run, whose log this may not write.
    """
    with _alone(run_dir):
        return _recheck_finds(run_dir, target, since)


def _recheck_finds(run_dir: Path, target: Path, since: Path | None) -> FindsRechecked | None:
    events = read_events(run_dir / "events.jsonl")
    state = replay(events)
    head = state.run_head
    if head is None:
        return None
    # Every part released to be found: one with no record is surfaced, never passed over.
    released = state.parts_released
    expected = frozenset(
        part.node for part in (released.components if released else ()) if part.choice != "have"
    )
    last, before = last_readings(events)
    since_run: str | None = None
    if last is not None and last.commit == head:
        return None
    if last is None and since is not None:
        earlier = read_events(since / "events.jsonl")
        _, before = last_readings(earlier)
        since_run = load_run_config(since / "run.json").run_id
    now = _branch_finds(target, head)
    if not now and not before and not expected:
        return None
    record = RunRecord(load_run_config(run_dir / "run.json"), run_dir)
    try:
        line = FindsRechecked.model_validate(
            {
                **record.envelope(),
                **rechecked(head, before, now, since_run=since_run, expected=expected),
            }
        )
        record.emit(line)
    finally:
        record.close()
    return line


def _parts_sheet(path: Path | None, *, level5: bool, run_dir: Path) -> autonomy.PartsSheet | None:
    """The run's parts sheet, read once before the first drive; ``None`` where none is named.

    Read only at level 5, where its parts on hand are had by rule; at level 4 a person decides
    each part, so naming one is refused rather than ignored.

    Raises:
        OrchestratorError: a sheet is named at level 4, or cannot be read as one.
    """
    if path is None:
        return None
    if not level5:
        msg = "a parts sheet is read only at level 5: at level 4 a person decides each part"
        raise OrchestratorError(msg, run_dir=str(run_dir))
    try:
        return autonomy.read_parts_sheet(path)
    except SheetError as exc:
        raise OrchestratorError(str(exc), parts_sheet=str(path)) from None


def _decide(
    run_dir: Path, sheet: autonomy.PartsSheet | None = None
) -> Callable[[], list[RuleApplied]]:
    def decide() -> list[RuleApplied]:
        # One hold over the lines and the decisions: neither is written beside another driver.
        with _alone(run_dir):
            state = replay(read_events(run_dir / "events.jsonl"))
            return autonomy.decide_open_items(run_dir, state, _emit(run_dir), sheet)

    return decide


def _refused_answer(why: str | None) -> str:
    """The rule's line on a restart whose re-plan's answer code refused, and ``why`` it did."""
    return (
        f"the re-plan's answer was refused: {why}; the module restarts under its old specification"
    )


def _restart(run_dir: Path, *, brief: bytes, ports: Ports) -> Callable[[], list[str]]:
    from physgate.orchestrator.replan import replan_role  # noqa: PLC0415
    from physgate.orchestrator.restart import (  # noqa: PLC0415
        issued_at,
        replanned_line,
        restart_role,
    )

    def restarted(subtask_id: str, *, dry_run: bool, sha256: str | None, replan: bool) -> str:
        done = restart_role(
            run_dir,
            store_for=ports.store_for,
            subtask=subtask_id,
            role=None,
            note=RESTART_NOTE if replan else UNCHANGED_NOTE,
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

    def lost(state: RunState, events: Sequence[Event], line: RestartReplanned) -> str:
        """What the answer on ``line`` loses of the old specification, in words; blank for nothing.

        A criterion it drops or rewords, or a design node of another module's it no longer names.
        """
        if line.spec is None or line.by != autonomy.LEVEL5_BY:
            return ""
        store = ports.store_for(load_run_config(run_dir / "run.json"))
        issued = issued_at(state, events, line.subtask_id, state.run_head or "")
        old = store.read(issued, state.subtasks[line.subtask_id].plan.spec_path)
        criteria = lost_criteria(old, line.spec)
        nodes = lost_nodes(line.spec, paired_nodes(state, line.subtask_id, old))
        said = [says_lost(criteria)] if criteria else []
        return "; ".join([*said, says_unnamed(nodes)] if nodes else said)

    def restart_one(state: RunState, events: Sequence[Event], subtask_id: str) -> str:
        """Restart one owed module; what came of its re-plan, in the words of the rule's line.

        A restart's re-plan is one call, never made again. Where it was made before, by an earlier
        command, an earlier pass of this one or a person, what it left is used: its line on the
        log, or its folder alone. The answer a person's gave is not the rule's to use, and
        ``restart_role`` refuses it. An answer of the rule's own that an earlier version of the
        harness took without holding it to the old one (:func:`lost`) is held here, before use.
        """
        number = restart_rules.taken(state, subtask_id) + 1
        line = replanned_line(events, subtask_id, number)
        left = call_dir(run_dir, subtask_id, number)
        answered, unanswered = False, "the re-plan gave no answer"
        sha256: str | None = None
        if line is not None:
            missing = lost(state, events, line)
            answered = line.spec is not None and not missing
            if missing:
                unanswered = _refused_answer(missing)
            elif line.cause == "answer_refused":
                unanswered = _refused_answer(line.detail)
        elif left.exists() or left.is_symlink():
            # Cut off, or refused once it had ended: spent, and nothing of it is an answer.
            unanswered = "the re-plan's call left no result on the log and is spent"
            remove_left_credentials(run_dir)
        else:
            # The call's own stop: a signal during it stops its process and removes its
            # credential before the command ends, as restart-role's does.
            with on_stop_signals():
                shown = replanned(subtask_id, dry_run=True, sha256=None)
                made = replanned(subtask_id, dry_run=False, sha256=shown.bound.sha256)
            if made.restart is not None:
                answered, sha256 = True, made.restart.sha256
            elif made.line is not None and made.line.cause == "answer_refused":
                unanswered = _refused_answer(made.line.detail)
        if sha256 is None:
            # Under the answer on the log; with none that stands, under the old specification.
            sha256 = restarted(subtask_id, dry_run=True, sha256=None, replan=answered)
        restarted(subtask_id, dry_run=False, sha256=sha256, replan=answered)
        return "re-planned" if answered else unanswered

    def restart() -> list[str]:
        events = read_events(run_dir / "events.jsonl")
        state = replay(events)
        done: list[str] = []
        for subtask_id in autonomy.owed_restarts(state, events):
            try:
                said = restart_one(state, events, subtask_id)
            except OrchestratorError as exc:
                # Refused: said on a line of its own, which no count takes as a rule applied.
                _write(
                    run_dir,
                    {
                        "rule": "restart_refused",
                        "subtask_id": subtask_id,
                        "detail": f"the restart was refused: {exc}"[:900],
                    },
                )
                continue
            # Written once the restart is taken: a line names only a restart that was made.
            _write(run_dir, {"rule": "restart_replan", "subtask_id": subtask_id, "detail": said})
            done.append(subtask_id)
        return done

    return restart


def _resumed(run_dir: Path) -> None:
    _write(run_dir, {"rule": "limit_resumed", "detail": "the run resumed at the account's reset"})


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


def _say_unread(exc: Exception) -> None:
    line = {"finds_not_read": str(exc)[:500] or type(exc).__name__}
    with contextlib.suppress(OSError, ValueError):
        sys.stderr.write(json.dumps(line, sort_keys=True) + "\n")
        sys.stderr.flush()


def _say(run_dir: Path, reason: str, drives: int, code: int) -> None:
    """Say why the command stopped: on standard error, and on a line of :data:`STOPS_FILE`."""
    line = {
        "autopilot_stopped": reason,
        "drives": drives,
        "exit": code,
        "at": utc_now().isoformat(),
    }
    text = json.dumps(line, sort_keys=True) + "\n"
    with contextlib.suppress(OSError, ValueError):
        sys.stderr.write(text)
        sys.stderr.flush()
    with contextlib.suppress(OSError), (run_dir / STOPS_FILE).open("a", encoding="utf-8") as out:
        out.write(text)


def default_ports(target: Path, run_dir: Path, environ: Mapping[str, str] | None = None) -> Ports:
    """The command's own ports: the run branch in ``target``, and the real call and check."""
    from physgate.orchestrator.cli import _replan_caller, material_check  # noqa: PLC0415
    from physgate.orchestrator.merge import RunGit  # noqa: PLC0415
    from physgate.orchestrator.restart import GitSpecs  # noqa: PLC0415

    def store_for(config: RunConfig) -> ReplanStore:
        return GitSpecs(RunGit(repo=target, run_dir=run_dir, run_id=config.run_id))

    return Ports(
        store_for=store_for,
        caller=_replan_caller(os.environ if environ is None else environ, run_dir),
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
    sheet = _parts_sheet(getattr(args, "parts_sheet", None), level5=level5, run_dir=run_dir)
    rounds = getattr(args, "max_drives", None) or MAX_DRIVES
    guard = _Guard()
    since = getattr(args, "finds_since", None)
    drive_once = _run_once(main, ["--run-dir", str(run_dir), *rest], run_dir)

    begun = 0

    def once() -> autonomy.Driven:
        nonlocal begun
        begun += 1
        ended = drive_once()
        # A resume that failed is followed by no write of this command's.
        if level5 and ended.code != autonomy.EXIT_RESUME_FAILED:
            # Every drive of an evaluation run at level 5 reads its find records again.
            try:
                guard.step(lambda: recheck_finds(run_dir, args.target.resolve(), since))()
            except Exception as exc:  # noqa: BLE001 - a reading that fails never ends the driver
                _say_unread(exc)
        return ended

    used = ports if ports is not None else default_ports(args.target.resolve(), run_dir)
    said: list[tuple[str, int]] = []
    code = 1
    try:
        with guard.installed():
            code = autonomy.drive(
                run_once=once,
                level5=level5,
                decide=guard.step(_decide(run_dir, sheet)),
                restart=guard.step(_restart(run_dir, brief=brief, ports=used)),
                now=now,
                sleep=sleep,
                limit_resumed=guard.step(lambda: _resumed(run_dir)),
                rounds=rounds,
                stopped=lambda reason, drives: said.append((reason, drives)),
            )
    except _Stopped as stop:
        code = 128 + stop.signum
        said.append((str(stop), begun))
    finally:
        # Whatever ended the command: no credential file of a call it made is left behind.
        remove_held_secrets()
        remove_left_credentials(run_dir)
        reason, drives = said[-1] if said else ("raised", begun)
        _say(run_dir, reason, drives, code)
    return code
