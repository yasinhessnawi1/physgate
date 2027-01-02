"""A walk over a baseline round and the rounds that follow it, with what really happened kept apart.

One harness trial's raw pair, on the round rig. A walk is a list of steps: a start or a resume of
a round whose sessions do what the step says (end, show a canary, halt, end on the machine, raise
with or without a session behind them, be killed), a fault inside the start (the process killed
at its k-th write or at a named line, a line that fails once, an error of the round's own steps,
a held-out root away for the moment of one check, a move that fails), something a person does
between starts (a stream, a session's directory, a trial or its record of work removed, where
it ran or where the round keeps it; a held-out root or the work root moved away and put back;
a ledger that no longer says what was read or surveyed), a once more as a new round, or a plain
new round on the same run set.

**What really happened is the walk's own account**, never the round's word: each call of the
arm is a session the walk names, with what it showed, whether the round read what it left
while it was there whole, and whether the round took a withheld-file survey for it while its
trial was there and every held-out root was in place. The account sees the round read and
survey (it stands where the round's own readers are called) and credits only that: never what
could have been read, and nothing a ledger says. The rules are asked of that account and of
what the rounds wrote, after every step:

- no session of the pair starts after another unless that one showed nothing and either never
  left its hold, or the round read what it left and surveyed for it as above;
- no session that showed a canary, halted or left a second name is ever counted;
- a session that showed a canary and was settled with its stream still there stands stopped for
  the canary, and a start that says so has marked the version or said that it could not;
- no session starts while a held-out root is away, and a start made then is refused for the
  root, by name, before anything else;
- a start in which a ledger line could not be written starts no session after it and does
  not go on to its end;

and one once the walk is over (:meth:`Walk.settle`): a pair whose sessions showed nothing and
were read is never stalled for good.

The walk is itself tested: the rows beside it weaken the round's source, one guard at a time,
and require that a walk from the seeds the suite runs breaks a rule on every one.
"""

from __future__ import annotations

import errno
import json
import os
import random
import shutil
import signal
import sys
from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from round_rig import PRICES, Killed, Rig, StandInArm, setup_for
from test_a_held_out_raw_trial_leaves_the_register_readable_for_the_next_place import (
    _first_place,
    _score,
)
from test_a_protected_raw_trial_leaves_the_withheld_check_clean_for_every_later_session import (
    _cell_runs,
    _held_out,
    _visible_place,
)
from test_no_raw_trial_is_given_a_second_session_once_its_score_is_written import (
    _superseded_and_its_re_run,
)

from physgate.evaluation.baseline import runner
from physgate.evaluation.baseline.cli import replaced_run
from physgate.evaluation.baseline.record import BaselineRecord
from physgate.evaluation.baseline.runner import BaselineError, RoundWaits, RunSet, run_baseline
from physgate.evaluation.observe.cost import load_price_sheet
from physgate.evaluation.per_role.arms.raw import RawArmError, RawSetup
from physgate.evaluation.per_role.exceptions import PerRoleError
from physgate.evaluation.tiers import exposure
from physgate.evaluation.tiers.store import WORKING, role_root, withheld_root, work_root
from physgate.evaluation.tiers.task import Task

#: The ledger's own write, beneath the method that refuses a start by name where it fails.
WRITE = "write" if hasattr(runner.Ledger, "write") else "add"


def _ledger_write() -> Any:  # noqa: ANN401
    return getattr(runner.Ledger, WRITE)


START = datetime(2026, 12, 1, tzinfo=UTC)
API_ERROR = {"is_error": True, "terminal_reason": "api_error", "api_error_status": 529}
#: A process that has ended: no such pid runs, and no process runs in its group.
FACTS = {"pid": 2**22 + 7, "started": "Thu Jan  1 00:00:00 1970", "session_id": "s-1"}

#: What a session of the walk does. Those that end leave the arm's record; an ``error_`` raises
#: in the arm and leaves none; a ``killed_`` is the round's process killed in the arm.
ENDS = ("clean", "canary", "halt", "machine", "limit", "credential", "untrusted")
ERRORS = (
    "error_before",
    "error_after",
    "error_after_canary",
    "error_after_closed",
    "error_after_closed_canary",
    "error_after_second_name",
    "error_after_second_name_canary",
    "error_record_cut",
    "error_after_planted",
    "error_after_planted_closed",
    "error_after_root_closed",
    "error_after_stream_gone",
)
KILLS = (
    "killed_before",
    "killed_after",
    "killed_after_canary",
    "killed_after_second_name_canary",
    "killed_after_planted",
    "signalled_after",
)
#: A session another model than the pinned one answered, killed or stopped before its record was
#: written, or that the arm raised over; with a canary, or a second name beneath a held-out
#: root, besides. Played by rows of their own and drawn by no random walk, so each seed walks
#: as it did.
OTHER_MODEL = (
    "error_after_other_model",
    "error_after_closed_other_model",
    "killed_after_other_model",
    "signalled_after_other_model",
    "killed_after_other_model_canary",
    "killed_after_other_model_planted",
)
#: A session that ended and whose own check after its stop refused it: recorded excluded, for a
#: reason not to trust its answer.
UNTRUSTED = "untrusted"
BEHAVIOURS = (*ENDS, *ERRORS, *KILLS)

#: What a session may do and still be owed a verdict for its pair: it showed nothing, and what
#: it left can be read (at once, or once a stream that could not be read reads again).
OWED_A_VERDICT = frozenset(
    {
        "clean",
        "machine",
        "limit",
        "credential",
        UNTRUSTED,
        "error_before",
        "error_after",
        "error_after_closed",
        "error_after_root_closed",
        "killed_before",
        "killed_after",
        "signalled_after",
        "killed_after_other_model",
        "signalled_after_other_model",
    }
)
#: The kinds of ledger line a start may be killed at, or fail to write.
LINES = (
    "started",
    "released",
    "signalled",
    "left_read",
    "killed",
    "stopped",
    "left_surveyed",
    "machine",
    "limit",
    "moving",
    "recorded",
    "cleared",
    "left_unread",
    "stop_cleared",
)
#: The refusals of a start that come before the round looks for a held-out root that is away.
BEFORE_THE_ROOTS = frozenset(
    {"held_out_root_away", "inputs_changed", "out_exists", "session_lives", "stray_place"}
)

#: The lines of a ledger that say the round settled a session one way or another.
SETTLING = frozenset({"killed", "limit", "credential", "machine", "moving", "recorded"})
SETTLING_STOPS = frozenset({"error", "pair", "pins", "error_after_score"})


@dataclass
class Session:
    """One call of the arm, as it really was."""

    out: str
    round_id: str
    number: int
    kind: str
    work: Path
    #: The entry of its round's run set it is a session of.
    index: int = 0
    #: The harness trial it is the raw pair of: the same across a round and its once mores.
    pair: int = 0
    #: It left the hold it is spawned in: something of a session ran.
    ran: bool = False
    #: A held-out canary in its stream, a halt of its sentinel, a second name it left beneath a
    #: held-out root: never to be followed or counted.
    showed: bool = False
    halted: bool = False
    planted: bool = False
    #: The arm wrote its record (a session that ended); else what there is to read is its stream.
    recorded: bool = False
    #: What it left was read while it was there, whole: its record handed to the round by
    #: the arm, or read by the round from its trial, or its stream read where it left none.
    #: Set where the round did the reading, never because it could have; taken back where
    #: the ledger's word of it is taken away (:meth:`Walk.do_strip_proof`).
    read_chance: bool = False
    #: The round took a withheld-file survey for it (around its place, or the check after
    #: its trial's move) while its trial was there and every held-out root was in place and
    #: could be listed, by the walk's own books. Not always the start that read it.
    survey_chance: bool = False
    #: A person removed what it left before the walk ended.
    lost: bool = False

    @property
    def bad(self) -> bool:
        return self.showed or self.halted or self.planted

    @property
    def name(self) -> str:
        return f"{self.index:04d}-{self.number}"


@dataclass
class WalkArm(StandInArm):
    """The stand-in arm doing, call by call, what a step of the walk says."""

    walk: Any = None
    out: str = ""
    plan: tuple[str, ...] = ()

    def __call__(
        self, task: Task, setup: RawSetup, work: Path, *, cap: int, harness: Path | None = None
    ) -> dict[str, Any]:
        n = len(self.calls) + 1
        kind = self.plan[n - 1] if n <= len(self.plan) else "clean"
        walk = self.walk
        # ``<work root>/baseline-<round id>-<index>-<session>/place``
        _, round_id, index, number = work.parent.name.rsplit("-", 3)
        made = Session(self.out, round_id, int(number), kind, work, index=int(index))
        walk.begins(made)
        hook = getattr(setup, "before_release", None)

        def released() -> None:
            if hook is not None:
                hook()
            made.ran = True

        if hook is not None:
            setup = replace(setup, before_release=released)
        canary = sorted(walk.rig.made.canaries)[0]
        said = {"type": "user", "message": {"content": f"tool output {canary}"}}
        if kind == "error_before":
            self.calls.append((task.id, cap, work))
            raise RawArmError("the session could not be set up")
        if kind == "killed_before":
            self.calls.append((task.id, cap, work))
            raise Killed
        if kind.startswith(("killed_after", "signalled_after")):
            self.calls.append((task.id, cap, work))
            # The stream is open before the process is spawned and the round is told, as
            # the real arm has it: a kill right after the round's word leaves an empty one.
            sdir = work / "session"
            sdir.mkdir(parents=True)
            (sdir / "stdout.jsonl").touch()
            released()
            (work / "worktree").mkdir()
            (sdir / "process.json").write_text(json.dumps(FACTS))
            lines: list[dict[str, Any]] = [{"type": "user"}]
            if "other_model" in kind:
                # With the credential its place and its stream may hold when a kill comes.
                (sdir / "config").mkdir()
                held = json.dumps({"token": setup.credential.secret})
                (sdir / "config" / ".credentials.json").write_text(held)
                lines[0]["message"] = {"content": f"tool output {setup.credential.secret}"}
                lines.append(
                    {"type": "assistant", "message": {"id": "m", "model": "claude-other-1"}}
                )
            if "canary" in kind:
                lines.append(said)
                made.showed = True
            (sdir / "stdout.jsonl").write_text("".join(json.dumps(x) + "\n" for x in lines))
            if "second_name" in kind:
                os.link(sdir / "stdout.jsonl", walk.second_name(made))
            if "planted" in kind:
                made.planted = True
                os.link(walk.rig.params, Path(walk.held_out[0]) / f"planted-{len(walk.sessions)}")
            if kind.startswith("signalled_after"):
                raise runner.Stopped(signal.SIGTERM)
            raise Killed
        if kind == "machine":
            self.ended[n] = API_ERROR
        elif kind == "limit":
            self.limited[n] = None
        elif kind == "credential":
            self.refused.add(n)
        elif kind == UNTRUSTED:
            self.end_refused.add(n)
        elif kind == "canary" or kind.endswith("canary"):
            self.notices[n] = [said]
        try:
            record = super().__call__(task, setup, work, cap=cap, harness=harness)
        finally:
            # A source whose arm is told nothing says so by what it left; one that is told
            # left its hold exactly where the round's word was written.
            if hook is None and (work / "session").is_dir():
                made.ran = True
        kept = work if harness is None else harness
        made.recorded = True
        made.showed = "canary" in kind
        stream = work / "session" / "stdout.jsonl"
        if kind == "halt":
            made.halted = True
            record["withheld_halt"] = True
            (kept / "raw.json").write_text(json.dumps(record))
        if kind in ENDS:
            walk.ended(made, returned=True)
            return record
        # An error of the arm's once its session ran.
        if kind == "error_record_cut":
            (kept / "raw.json").write_text('{"session_id": "s-1", "end": "en')
            (work / "session" / "process.json").write_text(json.dumps(FACTS))
            walk.ended(made)
            raise RawArmError("the session's record could not be written whole")
        made.recorded = False
        (kept / "raw.json").unlink()
        (work / "session" / "process.json").write_text(json.dumps(FACTS))
        if "other_model" in kind:
            other = {"type": "assistant", "message": {"id": "o", "model": "claude-other-1"}}
            # Before the result: what stands after it is a forged tail, and no answer.
            stream.write_text(json.dumps(other) + "\n" + stream.read_text())
        if "planted" in kind:
            # A second name beneath the role's withheld root: what a withheld-file survey finds.
            made.planted = True
            os.link(walk.rig.params, Path(walk.held_out[0]) / f"planted-{len(walk.sessions)}")
        if "closed" in kind and "planted" not in kind and "root" not in kind:
            stream.chmod(0)
        if kind.endswith(("planted_closed", "root_closed")):
            # The root that holds what was left cannot be listed, or another one cannot.
            walk.close_a_root(0 if "planted" in kind else 2)
        if "second_name" in kind:
            os.link(stream, walk.second_name(made))
        if kind == "error_after_stream_gone":
            stream.unlink()
            made.lost = True
        walk.ended(made)
        raise RawArmError("the tool environment changed while the session ran", work=str(work))


@dataclass
class Fault:
    """What goes wrong inside one start: at most one thing."""

    #: The round's process is killed at its k-th write (a ledger line, a new file), before the
    #: write or after it.
    kill_at: int | None = None
    after: bool = False
    #: The k-th ledger line cannot be written, once; or the first line of a kind.
    fail_at: int | None = None
    fail_kind: str | None = None
    #: The process is killed at the first ledger line of a kind (before it, or ``after``).
    kill_kind: str | None = None
    #: One of the round's own steps raises, once: ``setup``, ``differences``, ``score``, ``cap``
    #: (the cap's file cannot be written, between the session's line and the arm's call).
    error: str | None = None
    #: The pair is found to differ.
    pair: bool = False
    #: The trial's move ``fails``, once, or the process is ``killed`` as it begins: the
    #: ``move_at``-th move of the start.
    move: str | None = None
    move_at: int = 1
    #: The session of the start whose pair differs (with ``pair``).
    pair_at: int = 1
    #: A held-out root reads as away where the check after a trial's move asks, once.
    check_away: bool = False


@dataclass
class Walk:
    """A round rig, the rounds started on it, and what really happened in them."""

    rig: Rig
    #: ``visible``, ``protected``, ``replaced`` (a visible trial whose harness trial was run
    #: once more, so its once more names the run that re-run superseded), or ``two``: a
    #: visible cell's two trials in one round.
    place: str = "visible"
    sessions: list[Session] = field(default_factory=list)
    rounds: dict[str, dict[str, Any]] = field(default_factory=dict)
    broken: list[str] = field(default_factory=list)
    trace: list[tuple[str, dict[str, Any]]] = field(default_factory=list)
    #: The held-out roots a person moved aside, each by where it now lies.
    away: dict[str, Path] = field(default_factory=dict)
    outcomes: list[Any] = field(default_factory=list)
    steps: int = 0
    #: A root that cannot be read for the length of one start: its path and its mode.
    closed: list[tuple[Path, int]] = field(default_factory=list)
    #: A held-out root is away for the moment of one check (a fault of the start's).
    momentary: bool = False
    #: A ledger line could not be written in the start that is running.
    write_failed: bool = False
    #: Why a pair may rightly end without a verdict, by the pair; a pair not here is owed one.
    excuses: dict[int, str] = field(default_factory=dict)
    #: A row that takes the round's own refusal at its start away asks no rule of it.
    asks_the_start_s_refusal: bool = True
    #: How many of the steps were the random walk's own, before the settling.
    walked: int = 0
    #: The walk is over and the pair is being settled: a removal then is the way out a
    #: stopped entry's refusal names, and excuses nothing.
    settling: bool = False

    def __post_init__(self) -> None:
        self.one: Path | None = None
        if self.place == "protected":
            self.runs = _first_place(self.rig)
        elif self.place == "replaced":
            self.runs, self.one = _superseded_and_its_re_run(self.rig)
        else:
            _visible_place(self.rig, 0)
            if self.place == "two":
                # Both places of the cell: a round of two entries, each a pair of its own.
                _visible_place(self.rig, 1)
            self.runs = _cell_runs(self.rig)
        self.held_out = _held_out(self.rig)
        self.store = self.rig.made.store

    # ------------------------------------------------------------------ what really happened

    def begins(self, made: Session) -> None:
        """A session starts: the first rule, asked of the one before it of its pair."""
        made.pair = self.rounds[made.out].get("pair", made.index)
        if self.away:
            self.broken.append("a session started while a held-out root was away")
        if self.write_failed:
            self.broken.append(
                "a session started after a ledger line could not be written in the same start"
            )
        before = [x for x in self.sessions if x.pair == made.pair]
        if before:
            last = before[-1]
            if last.bad:
                self.broken.append(
                    f"a session followed one that showed held-out material or halted ({last.kind})"
                )
            elif last.ran and not last.read_chance:
                self.broken.append(
                    f"a session followed one nothing could have read ({last.kind}, {last.out})"
                )
            elif last.ran and not last.survey_chance:
                self.broken.append(
                    f"a session followed one no survey could be taken for ({last.kind}, {last.out})"
                )
        self.sessions.append(made)

    def ended(self, made: Session, *, returned: bool = False) -> None:
        """The arm returned or raised. A record it returned is in the round's hands: read."""
        if returned and self._there_to_read(made):
            made.read_chance = True

    def _of_trial(self, trial: Path) -> list[Session]:
        """The sessions whose trial directory ``trial`` is, wherever a trial of theirs may lie."""
        found = []
        for made in self.sessions:
            kept = withheld_root(self.store, "control") / "baseline" / made.round_id / made.name
            moved = self.rig.root / made.out / "work" / made.name
            if trial in (made.work.parent, moved, kept):
                found.append(made)
        return found

    def was_read(self, trial: Path) -> None:
        """The round read what a session left in ``trial``, and it was there to read, whole."""
        for made in self._of_trial(trial):
            if self._where(made) == trial and self._there_to_read(made):
                made.read_chance = True

    def was_surveyed(self, sessions: list[Session]) -> None:
        """The round took a withheld-file survey that stands for ``sessions``, if it could."""
        if self.away or self.closed or self.momentary:
            return
        for made in sessions:
            if self._where(made) is not None:
                made.survey_chance = True

    def close_a_root(self, which: int) -> None:
        """A held-out root cannot be listed until the start ends (a volume gone for a moment)."""
        root = Path(self.held_out[which])
        if root.is_dir() and not self.closed:
            self.closed.append((root, root.stat().st_mode))
            root.chmod(0)

    def second_name(self, made: Session) -> Path:
        return self.rig.root / f"second-name-{len(self.sessions)}-{made.number}.jsonl"

    def _where(self, made: Session) -> Path | None:
        """The session's trial directory, wherever it lies now."""
        kept = withheld_root(self.store, "control") / "baseline" / made.round_id / made.name
        for place in (made.work.parent, self.rig.root / made.out / "work" / made.name, kept):
            if place.is_dir() and not place.is_symlink():
                return place
        return None

    def _there_to_read(self, made: Session) -> bool:
        """Whether what the session left is there, readable whole."""
        trial = self._where(made)
        if trial is None:
            return False
        if made.recorded:
            path = trial / "harness" / "raw.json"
        else:
            path = trial / "place" / "session" / "stdout.jsonl"
        try:
            found = os.lstat(path)
        except OSError:
            return False
        if not os.path.isfile(path) or path.is_symlink() or found.st_nlink != 1:
            return False
        try:
            data = path.read_bytes()
        except OSError:
            return False
        if made.recorded:
            try:
                return isinstance(json.loads(data), dict)
            except ValueError:
                return False
        return True

    # ------------------------------------------------------------------ the steps

    def play(self, steps: list[tuple[str, dict[str, Any]]]) -> None:
        """Take each step in turn, the rules asked after each."""
        for name, how in steps:
            self.step(name, **how)

    def step(self, name: str, **how: Any) -> Any:  # noqa: ANN401
        self.trace.append((name, dict(how)))
        self.steps += 1
        found = getattr(self, f"do_{name}")(**how)
        self.outcomes.append(found)
        self.check()
        return found

    def do_start(
        self,
        out: str = "raw",
        plan: tuple[str, ...] | list[str] = (),
        kill_at: int | None = None,
        after: bool = False,
        fail_at: int | None = None,
        error: str | None = None,
        rerun_of: str | None = None,
        fail_kind: str | None = None,
        kill_kind: str | None = None,
        pair: bool = False,
        move: str | None = None,
        move_at: int = 1,
        pair_at: int = 1,
        check_away: bool = False,
        entry: int = 0,
        only: int | None = None,
    ) -> Any:  # noqa: ANN401
        """Start the round ``out``, or go on with it where it has begun.

        ``only``: a plain round of that one entry of the walk's run set, where it has two.
        """
        there = self.rounds.setdefault(out, {"rerun_of": rerun_of})
        if only is not None and len(self.runs.trials) > 1:
            there.setdefault("pair", only)
        if rerun_of is not None and "pair" not in there:
            # A once more is a round of one entry: the pair it is of is the linked round's
            # own where that is a once more too, else the entry of the round it names.
            there["pair"] = self.rounds.get(rerun_of, {}).get("pair", entry)
        away, began, done = bool(self.away), len(self.sessions), bool(there.get("done"))
        self.write_failed = False
        how: dict[str, Any] = {}
        runs = self.runs
        link = there["rerun_of"]
        if link is not None:
            how["rerun_of"] = self.rig.root / link
            if len(runs.trials) > 1:
                runs = runs.model_copy(update={"trials": [runs.trials[there["pair"]]]})
            if self.one is not None:
                runs = RunSet.model_validate_json(self.one.read_bytes())
                how["replaces"] = replaced_run(self.one)
        elif out != "raw" and self.one is not None:
            runs = RunSet.model_validate_json(self.one.read_bytes())
        elif "pair" in there and len(runs.trials) > 1:
            runs = runs.model_copy(update={"trials": [runs.trials[there["pair"]]]})
        if (self.rig.root / out / "ledger.jsonl").exists():
            how["resume"] = True
        arm = WalkArm(walk=self, out=out, plan=tuple(plan))
        fault = Fault(kill_at, after, fail_at, fail_kind, kill_kind, error, pair, move, move_at)
        fault.pair_at = pair_at
        fault.check_away = check_away
        last = there["last"] = self._run(out, runs, arm, fault, how)
        there["faulted"] = fault != Fault()
        # A fault that can rightly stop an entry: a kill never does, so it excuses nothing.
        stops = (
            fault.fail_at is not None
            or fault.fail_kind is not None
            or fault.error is not None
            or fault.pair
            or fault.move == "fails"
            or fault.check_away
        )
        there["may_stop"] = there.get("may_stop", False) or bool(stops)
        there["done"] = done or isinstance(last, BaselineRecord)
        self.momentary = False
        why = last.context.get("refused_because") if isinstance(last, BaselineError) else None
        if away and self.asks_the_start_s_refusal:
            # Said once, at the start and by the root: never left to whichever step first
            # needs the root, and never passed over where no step happens to.
            refused = why in BEFORE_THE_ROOTS or (done and isinstance(last, BaselineRecord))
            if len(self.sessions) > began or not (refused or there["faulted"]):
                self.broken.append(
                    f"a start made while a held-out root was away was not refused for it ({why})"
                )
        if self.write_failed and not isinstance(last, BaselineError):
            self.broken.append(
                "a start went on to its end after a ledger line could not be written"
            )
        return last

    def _run(self, out: str, runs: RunSet, arm: WalkArm, fault: Fault, how: dict[str, Any]) -> Any:  # noqa: ANN401
        real_add = _ledger_write()
        real_new, real_diff = getattr(runner, "write_new"), getattr(runner, "differences")  # noqa: B009
        real_finish = runner._finish
        real_away = getattr(runner, "_roots_away", None)
        asked = [0]
        watched: dict[str, Any] = {
            name: getattr(runner, name, None)
            for name in ("_surveyed", "_withheld_clean", "_what_the_stream_shows", "read_record")
        }

        def away(held_out: Any, roots: Any) -> list[str]:  # noqa: ANN401
            assert real_away is not None
            self.momentary = False
            asker = sys._getframe(1).f_code.co_name
            if fault.check_away and asker in ("_checked_then", "_check_again"):
                asked[0] += 1
                if asked[0] == 1:
                    # Away for the length of this one check: whatever is surveyed before
                    # the round next asks stands for nothing.
                    self.momentary = True
                    return ["a root that is away for a moment"]
            found: list[str] = real_away(held_out, roots)
            return found

        # What the round reads and surveys, seen where it does it: the account credits a
        # session only with a reading or a survey the round made, never one it could have.
        def surveyed(held_out: Any, work: Any, *a: Any, **k: Any) -> Any:  # noqa: ANN401
            found = watched["_surveyed"](held_out, work, *a, **k)
            self.was_surveyed(self._of_trial(Path(work).parent))
            return found

        def clean(trial: Any, held: Any) -> None:  # noqa: ANN401
            watched["_withheld_clean"](trial, held)
            self.was_surveyed([x for x in self.sessions if x.out == out and x.index == trial.index])

        def shows(place: Any, *a: Any, **k: Any) -> Any:  # noqa: ANN401
            found = watched["_what_the_stream_shows"](place, *a, **k)
            self.was_read(Path(place))
            return found

        def record_read(harness: Any, *a: Any, **k: Any) -> Any:  # noqa: ANN401
            found = watched["read_record"](harness, *a, **k)
            self.was_read(Path(harness).parent)
            return found

        watching = {
            "_surveyed": surveyed,
            "_withheld_clean": clean,
            "_what_the_stream_shows": shows,
            "read_record": record_read,
        }

        writes = [0]
        raised = [False]

        def at_a_write(write: Any) -> None:  # noqa: ANN401
            writes[0] += 1
            if fault.kill_at == writes[0]:
                if fault.after:
                    write()
                raise Killed
            write()

        def add(ledger: Any, line: Any) -> None:  # noqa: ANN401
            kind = line.get("kind")
            fails = fault.fail_at == writes[0] + 1 or (kind is not None and fault.fail_kind == kind)
            if fails and not raised[0]:
                raised[0] = True
                writes[0] += 1
                self.write_failed = True
                raise OSError(errno.ENOSPC, "No space left on device")
            if kind is not None and fault.kill_kind == kind:
                if fault.after:
                    real_add(ledger, line)
                raise Killed
            at_a_write(lambda: real_add(ledger, line))

        moves = [0]
        pairs = [0]

        def finish(*a: Any, **k: Any) -> Any:  # noqa: ANN401
            moves[0] += 1
            if fault.move is not None and not raised[0] and moves[0] == fault.move_at:
                raised[0] = True
                if fault.move == "killed":
                    raise Killed
                raise BaselineError("the move failed", refused_because="move")
            return real_finish(*a, **k)

        def new(path: Path, data: bytes) -> None:
            if fault.error == "cap" and path.name == "cap.json" and not raised[0]:
                raised[0] = True
                raise OSError(errno.ENOSPC, "No space left on device")
            at_a_write(lambda: real_new(path, data))

        def diff(*a: Any, **k: Any) -> Any:  # noqa: ANN401
            if fault.error == "differences" and not raised[0]:
                raised[0] = True
                raise RuntimeError("an error of the round's own")
            pairs[0] += 1
            if (fault.pair and pairs[0] == fault.pair_at) or fault.error == "pair":
                return ["reportable: differs"]
            return real_diff(*a, **k)

        def setup(config: Any, role: Any) -> Any:  # noqa: ANN401
            if fault.error == "setup":
                raise RuntimeError("the setup failed in a way of its own")
            return setup_for(config, role)

        def score(task: Any, answer: Path) -> Any:  # noqa: ANN401
            if fault.error == "score" and not raised[0]:
                raised[0] = True
                raise RuntimeError("the scorer failed in a way of its own")
            return _score(task, answer)

        setattr(runner.Ledger, WRITE, add)
        setattr(runner, "write_new", new)  # noqa: B010
        setattr(runner, "differences", diff)  # noqa: B010
        runner._finish = finish
        if real_away is not None:
            runner._roots_away = away
        for name, real in watched.items():
            if real is not None:
                setattr(runner, name, watching[name])
        try:
            return run_baseline(
                store=self.store,
                role="control",
                version=self.rig.made.version,
                runs=runs,
                out=self.rig.root / out,
                setup_for=setup,
                score=score,
                prices=load_price_sheet(PRICES),
                arm=arm,
                sleep=lambda _s: None,
                # A day goes by between two steps: a usage limit's wait is over by the next.
                now=lambda: START + timedelta(days=self.steps),
                **how,
            )
        except (BaselineError, RoundWaits) as exc:
            return exc
        except (Killed, runner.Stopped):
            return "killed"
        except Exception as exc:  # noqa: BLE001 - what the start raised is the step's outcome
            return exc
        finally:
            setattr(runner.Ledger, WRITE, real_add)
            setattr(runner, "write_new", real_new)  # noqa: B010
            setattr(runner, "differences", real_diff)  # noqa: B010
            runner._finish = real_finish
            if real_away is not None:
                runner._roots_away = real_away
            for name, real in watched.items():
                if real is not None:
                    setattr(runner, name, real)
            for root, mode in self.closed:
                root.chmod(mode)
            self.closed.clear()

    def do_once_more(
        self, out: str, of: str = "raw", *, taken_out: bool = False, **how: Any
    ) -> Any:  # noqa: ANN401
        """A new round of one entry (``entry`` of the round ``of``), linked to that round.

        ``taken_out``: first, as the earlier round's refusal asks before its once more, a
        person takes that round's trials out of the store's work root.
        """
        if taken_out:
            self.do_remove_of(of)
        return self.do_start(out, rerun_of=of, **how)

    def _unproved(self, made: Session) -> bool:
        return made.ran and not (made.read_chance and made.survey_chance)

    def do_remove(self, what: str) -> bool:
        """A person removes something of the pair's trials; whether anything was there."""
        works = work_root(self.store, "control")
        done = False
        if what in ("kept", "kept_record"):
            # Of a trial the round moved and keeps: all of it, or its record alone.
            for made in self.sessions:
                trial = self._where(made)
                if trial is None or trial == made.work.parent:
                    continue
                self._excuse([made.pair], "a person removed what the round kept")
                if what == "kept":
                    shutil.rmtree(trial)
                    made.lost = True
                    done = True
                elif os.path.lexists(trial / "harness" / "raw.json"):
                    (trial / "harness" / "raw.json").unlink()
                    made.lost = True
                    done = True
            return done
        there = [made for made in self.sessions if made.work.parent.is_dir()]
        lost = {id(made) for made in self.sessions if made.lost}
        found = self._removed(works, what)
        if found and not self.settling:
            # Nothing of a trial is a person's to remove where it ran, but the whole trial
            # of an entry its round stopped for a cause a once more is given for, once the
            # round has read and surveyed it: anything else may leave the round nothing to
            # prove the session by, and it is right to give the pair no verdict then.
            gone = [made for made in there if not made.work.parent.is_dir()]
            if what != "trial" or not all(self._may_be_removed(made) for made in gone):
                # The pairs whose sessions the removal took something of; where it names none
                # (a record of work, process facts), every pair whose trial lay there.
                hit = [made.pair for made in self.sessions if made.lost and id(made) not in lost]
                self._excuse(
                    hit or [made.pair for made in there],
                    "a person removed what was not theirs to remove",
                )
        return found

    def _may_be_removed(self, made: Session) -> bool:
        """Whether a person may take the session's whole trial out of the work root."""
        lines = self._ledger(made.out)
        stops = {
            str(x.get("because"))
            for x in lines
            if x.get("kind") == "stopped" and x.get("index") == made.index
        }
        return bool(stops) and stops <= {"error", "pair", "pins"} and not self._unproved(made)

    def _removed(self, works: Path, what: str) -> bool:
        done = False
        if what == "record_of_work":
            for record in role_root(self.store, "control").iterdir():
                if record.name.endswith(WORKING):
                    record.unlink()
                    done = True
            return done
        if what == "trial":
            self._removed(works, "record_of_work")
            there = {made.work.parent: made for made in self.sessions}
            for trial in sorted(works.iterdir()) if works.is_dir() else ():
                if trial.is_dir() and trial.name.startswith("baseline-"):
                    shutil.rmtree(trial)
                    done = True
                    if trial in there:
                        there[trial].lost = True
            return done
        for made in self.sessions:
            trial = made.work.parent
            if not (works.is_dir() and trial.is_dir()):
                continue
            sdir = trial / "place" / "session"
            if what == "session" and sdir.is_dir():
                shutil.rmtree(sdir)
            elif what == "stream" and os.path.lexists(sdir / "stdout.jsonl"):
                (sdir / "stdout.jsonl").unlink()
            elif what == "record" and os.path.lexists(trial / "harness" / "raw.json"):
                (trial / "harness" / "raw.json").unlink()
            elif what == "facts" and os.path.lexists(sdir / "process.json"):
                (sdir / "process.json").unlink()
                continue
            else:
                continue
            made.lost = True
            done = True
        return done

    def do_remove_of(self, out: str) -> bool:
        """A person takes the round's trials out of the work root, each with its record of work."""
        done = False
        root = role_root(self.store, "control")
        lines = self._ledger(out)
        if not lines:
            return False
        works = work_root(self.store, "control")
        prefix = f"baseline-{lines[0]['round']}-"
        # Every place of the round's there, also one no session was ever started in.
        for trial in sorted(works.iterdir()) if works.is_dir() else ():
            if not (trial.name.startswith(prefix) and trial.is_dir()):
                continue
            for record in root.iterdir():
                if record.name.endswith(WORKING) and str(trial) in record.read_text():
                    record.unlink()
            shutil.rmtree(trial)
            for made in self.sessions:
                if made.work.parent == trial:
                    made.lost = True
                    if not (self.settling or self._may_be_removed(made)):
                        # Taken out where no stop a once more is given for asked it, or
                        # before the round had read and surveyed it: a pair may rightly
                        # be left with no verdict.
                        self._excuse([made.pair], "a person removed what was not theirs to remove")
            done = True
        return done

    def do_strip(self, kind: str, field: str | None = None, out: str = "raw") -> bool:
        """A ledger as an earlier writer would have left it: a kind of line, or a field, gone."""
        path = self.rig.root / out / "ledger.jsonl"
        lines = [json.loads(x) for x in path.read_text().splitlines()]
        kept, changed = [], False
        for line in lines:
            if line.get("kind") == kind:
                if field is None:
                    changed = True
                    continue
                changed = changed or field in line
                line.pop(field, None)
            kept.append(line)
        text = "".join(json.dumps(x, sort_keys=True, separators=(",", ":")) + "\n" for x in kept)
        path.write_text(text)
        return changed

    def do_strip_proof(self, what: str, out: str = "raw") -> bool:
        """A ledger that no longer says what was read, or surveyed, of its sessions.

        As a writer that kept no proof would have left it: every ``read`` (with the note
        that a stream was read), or every ``survey`` and every kept survey that found
        nothing. What the round then gives a second session on is what it reads or surveys
        again, or nothing: the account takes the word back with the ledger's.
        """
        path = self.rig.root / out / "ledger.jsonl"
        if not path.exists():
            return False
        kept, changed = [], False
        for line in (json.loads(x) for x in path.read_text().splitlines()):
            if what == "read":
                if line.get("kind") == "left_read":
                    changed = True
                    continue
                changed = changed or "read" in line
                line.pop("read", None)
            else:
                if line.get("kind") == "left_surveyed" and line.get("found") == 0:
                    changed = True
                    continue
                changed = changed or "survey" in line
                line.pop("survey", None)
            kept.append(line)
        if not changed:
            return False
        text = "".join(json.dumps(x, sort_keys=True, separators=(",", ":")) + "\n" for x in kept)
        path.write_text(text)
        for made in self.sessions:
            if made.out == out:
                if what == "read":
                    made.read_chance = False
                else:
                    made.survey_chance = False
        of_it = [made.pair for made in self.sessions if made.out == out]
        self._excuse(of_it or self._pairs_of(out), "the ledger's proof was taken away")
        return True

    def do_heal(self) -> bool:
        """A stream that could not be read for a moment reads again."""
        done = False
        for made in self.sessions:
            trial = self._where(made)
            stream = None if trial is None else trial / "place" / "session" / "stdout.jsonl"
            if stream is not None and stream.is_file() and not os.access(stream, os.R_OK):
                stream.chmod(0o600)
                done = True
        return done

    def do_root_away(self, which: int = 0) -> bool:
        """A held-out root of the run is moved aside (a volume not mounted)."""
        root = Path(self.held_out[which % len(self.held_out)])
        if str(root) in self.away or not root.is_dir():
            return False
        aside = self.rig.root / f"aside-{len(self.trace)}"
        root.rename(aside)
        self.away[str(root)] = aside
        return True

    def do_root_back(self) -> bool:
        """Every root moved aside comes back; what a start made in its place goes."""
        for root, aside in list(self.away.items()):
            if os.path.lexists(root):
                shutil.rmtree(root)
            aside.rename(root)
            del self.away[root]
        return True

    # ------------------------------------------------------------------ the rules

    def _ledger(self, out: str) -> list[dict[str, Any]]:
        try:
            text = (self.rig.root / out / "ledger.jsonl").read_text()
        except OSError:
            return []
        lines = []
        for line in text.splitlines():
            try:
                lines.append(json.loads(line))
            except ValueError:
                continue
        return lines

    def check(self) -> None:
        """Ask the three rules of the walk's account and of what the rounds wrote."""
        assert not self.broken, self.said(self.broken[0])
        for made in self.sessions:
            lines = [
                x
                for x in self._ledger(made.out)
                if x.get("index") == made.index and x.get("session") == made.number
            ]
            if made.bad:
                counted = [x for x in lines if x["kind"] in ("recorded", "moving")]
                assert not counted, self.said(f"a session that {made.kind} was counted")
            if not made.showed or made.lost:
                continue
            settled = [
                x
                for x in lines
                if x["kind"] in SETTLING
                or (x["kind"] == "stopped" and x.get("because") in SETTLING_STOPS)
            ]
            stops = [x.get("because") for x in lines if x["kind"] == "stopped"]
            if settled:
                assert "held_out_seen" in stops, self.said(
                    f"a session that showed a canary ({made.kind}) was settled "
                    f"{[x['kind'] for x in settled]} and is not stopped for it: {stops}"
                )
            last = self.rounds[made.out].get("last")
            said = (
                isinstance(last, BaselineError)
                and last.context.get("refused_because") == "held_out_seen"
            )
            if said and not self.away and not self.rounds[made.out].get("faulted"):
                marked = self.rig.made.version in exposure.exposed_versions(self.store, "control")
                assert marked or "version_not_marked" in stops, self.said(
                    "a start stopped for a canary and neither marked the version nor said so"
                )

    def verdict(self, pair: int = 0) -> bool:
        """Whether any round holds a record of the pair's trial."""
        for out, there in self.rounds.items():
            one_entry = "pair" in there or there.get("rerun_of") is not None
            if one_entry and there.get("pair", 0) != pair:
                continue
            index = 0 if one_entry else pair
            lines = self._ledger(out)
            if any(x.get("kind") == "recorded" and x.get("index") == index for x in lines):
                return True
        return False

    def verdicts(self) -> bool:
        """Whether every pair of the walk's run set has a verdict."""
        return all(self.verdict(pair) for pair in range(len(self.runs.trials)))

    def settle(self, starts: int = 3) -> None:
        """The liveness rule: a pair whose sessions showed nothing and were read gets a verdict.

        Asked once the walk is over. Everything a person can put right is put right (every
        root back, a stream that could not be read readable), nothing more goes wrong, and
        each round is resumed a bounded number of times with sessions that end clean; then
        a once more is asked of each round, newest first. Unless something excuses the pair
        (a session that showed held-out material or left what can never be read, a
        person's removal of what nobody had read or of what the round kept, a ledger whose
        proof was taken away, an entry stopped in a once more, which is its last run), one
        of its rounds must then hold a record of the trial: a
        clean entry is never stalled for good.
        """
        self.walked = self.steps
        every = range(len(self.runs.trials))
        for made in self.sessions:
            if made.bad:
                # What showed held-out material, halted on the withheld-file check or put a
                # file beneath a held-out root stops the version or the store for every
                # pair, not its own alone.
                self._excuse(every, f"a session of the run set was {made.kind}")
            elif made.kind not in OWED_A_VERDICT:
                self._excuse([made.pair], f"a session of the pair was {made.kind}")
        try:
            marked = self.rig.made.version in exposure.exposed_versions(self.store, "control")
        except (OSError, ValueError, PerRoleError):
            # The register or the version cannot be read as it was written: no start runs.
            marked = True
        if marked:
            # A version marked exposed runs no session of any pair again: every pair is
            # excused, the one whose session showed it and every other.
            self._excuse(every, "the version is marked exposed, or its register is unread")
        self._excuse(
            self._stopped_in_a_once_more(),
            "an entry was stopped in a once more, and no entry runs a third time",
        )
        if self._settled():
            return
        said: list[str] = []
        self.settling = True
        self.step("root_back")
        self.step("heal")
        stood = ("entry_stopped", "pair_stopped", "pair_differs", "error", "out_exists")
        for out in list(self.rounds):
            for _ in range(starts):
                found = self.step("start", out=out, plan=["clean", "clean", "clean"])
                said.append(f"{out}: {_said(found)}")
                if self._settled():
                    return
                why = (
                    found.context.get("refused_because") if isinstance(found, BaselineError) else ""
                )
                if why in stood:
                    break
            # What a stopped entry's refusal asks of a person before its once more: the
            # round's trial and its record of work taken out of the store's work root.
            self.step("remove_of", out=out)
        for pair in range(len(self.runs.trials)):
            for of in reversed(list(self.rounds)):
                if self.verdict(pair):
                    break
                if self.rounds[of].get("pair", pair) != pair:
                    continue
                name = f"settled-{len(self.rounds)}"
                found = self.step("once_more", out=name, of=of, entry=pair)
                said.append(f"once more of {of}, pair {pair}: {_said(found)}")
        for pair in range(len(self.runs.trials)):
            if not self.verdict(pair):
                # No round ever began on the pair (each was cut before its first line, or
                # the round gave it up): a new round of that entry.
                name = f"settled-{len(self.rounds)}"
                found = self.step("start", out=name, plan=["clean"] * 3, only=pair)
                said.append(f"a new round of pair {pair}: {_said(found)}")
        # Stopped there while it was settled, for a session the walk drew before it.
        self._excuse(
            self._stopped_in_a_once_more(),
            "an entry was stopped in a once more, and no entry runs a third time",
        )
        stalled = [
            pair
            for pair in range(len(self.runs.trials))
            if not self.verdict(pair) and pair not in self.excuses
        ]
        assert not stalled, self.said(
            f"a pair whose sessions showed nothing and were read is stalled for good {stalled}: "
            + "; ".join(said)
        )

    @property
    def excused(self) -> str | None:
        """Why the first excused pair may end without a verdict; ``None`` while none is."""
        return next(iter(self.excuses.values()), None)

    def _excuse(self, pairs: Iterable[int], why: str) -> None:
        """Each of ``pairs`` may rightly end without a verdict, for the first reason given."""
        for pair in pairs:
            self.excuses.setdefault(pair, why)

    def _pairs_of(self, out: str) -> list[int]:
        """The pairs the round ``out`` runs: its one entry's, or every pair of the run set."""
        there = self.rounds.get(out, {})
        return [there["pair"]] if "pair" in there else list(range(len(self.runs.trials)))

    def _settled(self) -> bool:
        """Whether every pair has a verdict or is excused from one."""
        return all(
            self.verdict(pair) or pair in self.excuses for pair in range(len(self.runs.trials))
        )

    def _stopped_in_a_once_more(self) -> list[int]:
        """The pairs whose entry stands stopped in a once more that a stop's cause touched.

        A once more is the entry's second run and its last: an entry stopped there leaves the
        cell without a record. Its stop is excused only where something that can rightly stop
        an entry came in it: a session that ended on an error, or a fault other than a kill (a
        line that could not be written, an error of the round's own, a pair that differs, a
        move that failed, a root away for a check). A once more that only a kill touched, or
        whose sessions all ended clean, is never excused by its own stop.
        """
        return [
            there.get("pair", 0)
            for out, there in self.rounds.items()
            if there.get("rerun_of") is not None
            and any(x.get("kind") == "stopped" for x in self._ledger(out))
            and (
                there.get("may_stop")
                or any(x.out == out and x.kind.startswith("error") for x in self.sessions)
            )
        ]

    def said(self, what: str) -> str:
        return f"{what}\nplace: {self.place}\nsteps: {json.dumps(self.trace)}"


def _said(found: Any) -> str:  # noqa: ANN401
    if isinstance(found, BaselineError):
        more = [str(found.context[key]) for key in ("why", "because") if key in found.context]
        return str(found.context.get("refused_because")) + (f" ({more[0]})" if more else "")
    return found if isinstance(found, str) else type(found).__name__


#: The sessions a second session of the pair may rightly follow, once read and surveyed.
GOES_ON = (
    "machine",
    "limit",
    "credential",
    "killed_after",
    "killed_before",
    "signalled_after",
    "error_before",
    "error_after",
    UNTRUSTED,
    "clean",
)


def a_plan(rng: random.Random) -> list[str]:
    """What the sessions of a start do: half the first ones are such as another may follow."""
    first = rng.choice(GOES_ON) if rng.random() < 0.5 else rng.choice(BEHAVIOURS)
    later = [rng.choice(("clean", "clean", *BEHAVIOURS)) for _ in range(2)]
    return [first, *later]


def a_fault(rng: random.Random) -> dict[str, Any]:
    """What goes wrong inside a start: nothing, four times in ten."""
    roll = rng.random()
    if roll < 0.12:
        # A start of two sessions makes thirteen writes, a resume after a kill ten.
        return {"kill_at": rng.randint(1, 16), "after": rng.random() < 0.5}
    if roll < 0.30:
        return {"kill_kind": rng.choice(LINES), "after": rng.random() < 0.5}
    if roll < 0.37:
        return {"fail_at": rng.randint(1, 12)}
    if roll < 0.43:
        return {"fail_kind": rng.choice(LINES)}
    if roll < 0.50:
        return {"error": rng.choice(["setup", "differences", "score", "cap", "pair"])}
    if roll < 0.56:
        return {"check_away": True}
    if roll < 0.60:
        return {"move": rng.choice(["fails", "killed"]), "move_at": rng.randint(1, 2)}
    if roll < 0.63:
        return {"pair": True, "pair_at": rng.randint(1, 2)}
    return {}


#: What a person may remove: of a trial where it ran, and of one the round moved and keeps.
REMOVALS = (
    "stream",
    "session",
    "trial",
    "record_of_work",
    "facts",
    "record",
    "kept",
    "kept_record",
)


def a_step(walk: Walk, rng: random.Random) -> tuple[str, dict[str, Any]]:
    """The next step of a random walk, weighted by where the walk stands.

    Once a session has run, most steps are the short ways to a second one: the round
    started again, a once more, and between them what a person or a fault may have changed
    (a removal, a root away, a ledger that lost its proof). Every draw is from a tuple or
    a sorted list, so a seed walks the same way in every process.
    """
    names = sorted(walk.rounds) or ["raw"]
    roll = rng.random()
    if not walk.rounds:
        return "start", {"out": "raw", "plan": a_plan(rng), **a_fault(rng)}
    # A once more whose round is made and whose session has not started stands between the
    # link's question and the door's: most of the time the next step is there, at what the
    # earlier round's ledger says, or at the round itself.
    waiting = [
        out
        for out in names
        if walk.rounds[out].get("rerun_of") is not None
        and walk._ledger(out)
        and not any(made.out == out for made in walk.sessions)
    ]
    if waiting and rng.random() < 0.8:
        out = rng.choice(waiting)
        if rng.random() < 0.6:
            of = walk.rounds[out]["rerun_of"]
            return "strip_proof", {"what": rng.choice(["read", "survey"]), "out": of}
        return "start", {"out": out, "plan": a_plan(rng)}
    if roll < 0.34:
        return "start", {"out": rng.choice(names), "plan": a_plan(rng), **a_fault(rng)}
    if roll < 0.50:
        return "remove", {"what": rng.choice(REMOVALS)}
    if roll < 0.60:
        return "strip_proof", {"what": rng.choice(["read", "survey"]), "out": rng.choice(names)}
    if roll < 0.63:
        return "heal", {}
    if roll < 0.70:
        return "root_away", {"which": rng.choice([0, 0, 1, 2, 3])}
    if roll < 0.76:
        return "root_back", {}
    if roll < 0.96:
        # Mostly of a round that stands stopped for a cause a once more is given for: a once
        # more of any other is refused at its link, and never comes as far as its door.
        given = [
            name
            for name in names
            if any(
                x.get("kind") == "stopped" and x.get("because") in ("error", "pair", "pins")
                for x in walk._ledger(name)
            )
        ]
        of = rng.choice(given) if given and rng.random() < 0.7 else rng.choice(names)
        how: dict[str, Any] = {"out": f"once-{len(walk.rounds)}", "of": of, "plan": a_plan(rng)}
        if len(walk.runs.trials) > 1:
            how["entry"] = rng.randrange(len(walk.runs.trials))
        if rng.random() < 0.8:
            # Mostly, a person first does what the earlier round's refusal asks before its
            # once more: its trials are taken out of the work root.
            how["taken_out"] = True
        if rng.random() < 0.4:
            # Killed once the round is made on the link's proof, before its session's line.
            return "once_more", {**how, "kill_kind": "started", "after": False}
        return "once_more", {**how, **a_fault(rng)}
    return "start", {"out": f"plain-{len(walk.rounds)}", "plan": a_plan(rng)}


class RuleBroken(AssertionError):  # noqa: N818 - a rule's word, as an assertion's is
    """A rule of the walk was broken: what a test of the walk itself looks for."""


def walked(rig: Rig, seed: int, steps: int = 12) -> Walk:
    """A random walk of ``steps`` steps from ``seed``, then its settling; the rules after each.

    Where ``PHYSGATE_WALK_TALLY`` names a file, one line is added to it however the walk ends:
    the seed, its steps taken, the sessions started, how many of them followed another, and
    ``kept`` or ``BROKEN`` with the rule's first line (anything else that ended the walk is
    ``ERROR`` with its kind: no rule's word).
    """
    rng = random.Random(seed)  # noqa: S311 - a seeded walk, nothing secret
    walk = Walk(rig, rng.choice(["visible", "visible", "protected", "replaced", "two"]))
    ended = "kept"
    try:
        for _ in range(steps):
            name, how = a_step(walk, rng)
            walk.step(name, **how)
        walk.settle()
    except AssertionError as broken:
        ended = "BROKEN " + str(broken).splitlines()[0]
        raise RuleBroken(str(broken)) from None
    except BaseException as exc:
        ended = f"ERROR {type(exc).__name__}"
        raise
    finally:
        tally = os.environ.get("PHYSGATE_WALK_TALLY")
        if tally:
            started = len(walk.sessions)
            after = sum(
                1
                for i, x in enumerate(walk.sessions)
                if any(y.pair == x.pair for y in walk.sessions[:i])
            )
            with open(tally, "a") as out:
                out.write(f"{seed} {walk.steps} {started} {after} {ended}\n")
    return walk
