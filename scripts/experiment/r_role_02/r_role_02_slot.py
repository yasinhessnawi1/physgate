"""R-ROLE-02's launch for one slot: one slice of the visible cell, each task's three arms in turn.

A slot is one round of the harness round driver over one slice of the registered order
(``harness-round --order-seed S --part K/N``), with the skills-off arm beside it
(``--ablation skills_off``), on a store of its own (a copy of the authored store, so no two
slots share a work root) and a run root of its own. Each unit of the slice is one task: its
harness trial and its skills-off trial, in the order the round's own generator gives the two,
and the harness trial's raw pair (``baseline run`` on its one-entry set) right after the harness
trial, before anything later starts. So every task's three arms are run on one machine, one
after the other, before the slot takes the next task, and a stop leaves whole tasks behind it.

It calls the ``physgate`` command as a person would (``--physgate``, by default the one beside
this interpreter) and reads only its one printed line, its exit status and the files it says it
wrote. It keeps its own ledger (``<base>/ledger.jsonl``), and a start after any stop goes on from
it: a place assembled is never taken on again, and a raw pair owed is run first.

**Never shown.** Every logged or printed line has the outcome counts (``pass``, ``fail``,
``flaky`` of a tier or an arm; ``passed``, ``failed``, ``flaky`` of a raw round) taken out by
name first; nobody reads an outcome before the analysis.

**Times.** No place starts its first call at or after ``--last-launch``; a place begun before it
goes on after a usage-limit wait. A slot the last launch ends still runs its deferred raw round
(the raw pairs whose harness trial gave no figure) before it records its stop, as any slot's
end does. Nothing at all runs at or after ``--hard-stop``: a call still
running then is stopped (SIGINT, then SIGTERM after a grace) and the stop is recorded. A
usage-limit wait (exit 75) sleeps until the line's ``resume_after`` and is recorded; a reset
after the hard stop ends the slot there, recorded as a limit halt, never worked around.

**Stops.** A wait for a person (77), a refusal, or a raw round's stop ends the slot with the
reason named (fixed words and the command's ``refused_because``); the slot is started again
once the cause is settled, and goes on from its ledger.

Usage::

    python r_role_02_slot.py --base DIR --store STORE --version V --params P --arm-params A
        --run-root R --target-from T --install I --prices DATE --part K/N --tasks 40
        --hard-stop 2026-12-18T04:00:00Z --last-launch 2026-12-17T12:00:00Z
"""

from __future__ import annotations

import argparse
import json
import os
import shlex
import shutil
import signal
import subprocess
import sys
import time
from collections.abc import Iterator, Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

#: The registered values (R-ROLE-02 criteria draft, section 3): the order seed and the seed
#: base are R-ROLE-01's, one trial a task, the arm's name and its mark.
ORDER_SEED = 1124
SEED_BASE = 1
TRIALS = 1
ARM = "skills_off"
#: The round driver's and the baseline's exit statuses this launch reads.
EXIT_WAITING_FOR_LIMIT = 75
EXIT_WAITING_FOR_A_PERSON = 77
EXIT_DONE_WITHOUT_CAPS = 3
ROUND_RECORD = "round.json"
HIDDEN_OUTCOMES = frozenset({"pass", "fail", "flaky"})
HIDDEN_RAW_COUNTS = frozenset({"passed", "failed", "flaky"})
#: The longest one sleep while the account's limit is waited for, and while memory is short.
WAIT_STEP_S = 300.0
#: How long a call stopped at the hard stop is given between SIGINT and SIGTERM.
GRACE_S = 120.0


class SlotStopError(Exception):
    """The slot ends here, for the reason named; a later start goes on from the ledger."""

    def __init__(self, reason: str, words: str) -> None:
        """Name the reason and the words."""
        super().__init__(words)
        self.reason = reason


def now() -> datetime:
    """The clock every rule here is read against."""
    return datetime.now(tz=UTC)


def instant(text: str) -> datetime:
    """An ISO instant, ``Z`` allowed."""
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def strip_outcomes(line: Mapping[str, Any]) -> dict[str, Any]:
    """The printed line with every outcome count taken out by name, the rest as it was."""
    shown: dict[str, Any] = json.loads(json.dumps(line))
    for key in ("tiers", "arms"):
        held = shown.get(key)
        for counts in held.values() if isinstance(held, dict) else ():
            if isinstance(counts, dict):
                for name in HIDDEN_OUTCOMES:
                    counts.pop(name, None)
    raw = shown.get("counts")
    for counts in raw.values() if isinstance(raw, dict) else ():
        if isinstance(counts, dict):
            for name in HIDDEN_RAW_COUNTS:
                counts.pop(name, None)
    trial = shown.get("trial")
    if isinstance(trial, dict):
        for name in ("outcome", "score", "passed"):
            trial.pop(name, None)
    return shown


def last_json(text: str) -> dict[str, Any]:
    """The command's one JSON line: the last line of its output that reads as an object."""
    for raw in reversed(text.strip().splitlines()):
        try:
            value = json.loads(raw)
        except ValueError:
            continue
        if isinstance(value, dict):
            return value
    return {}


def places_of(tasks: int, part: tuple[int, int]) -> int:
    """How many places a slice holds: two per unit (the harness trial and the arm's)."""
    k, n = part
    return 2 * len(range(k, tasks * TRIALS, n))


def mem_available_bytes() -> int | None:
    """The kernel's ``MemAvailable``, or ``None`` where it is not read (not Linux)."""
    try:
        for line in Path("/proc/meminfo").read_text().splitlines():
            if line.startswith("MemAvailable:"):
                return int(line.split()[1]) * 1024
    except (OSError, ValueError, IndexError):
        return None
    return None


class Ledger:
    """The launch's own lines, appended and synced one by one."""

    def __init__(self, path: Path) -> None:
        """Read what is there."""
        self.path = path
        self.lines: list[dict[str, Any]] = []
        if path.exists():
            self.lines = [json.loads(x) for x in path.read_text().splitlines() if x.strip()]

    def add(self, **line: Any) -> None:  # noqa: ANN401 - a ledger line's values
        """Append one line, stamped, synced before anything it names is done."""
        line = {"at": now().isoformat(), **line}
        self.lines.append(line)
        with self.path.open("a") as handle:
            handle.write(json.dumps(line, sort_keys=True, default=str) + "\n")
            handle.flush()
            os.fsync(handle.fileno())

    def of(self, kind: str) -> Iterator[dict[str, Any]]:
        """Every line of one kind, in order."""
        return (x for x in self.lines if x.get("kind") == kind)


class Slot:
    """One slot's places, its raw pairs, and the ledger that lets it go on after a stop."""

    def __init__(self, args: argparse.Namespace) -> None:
        """Hold the inputs; make the slot's own places."""
        self.a = args
        self.base: Path = args.base
        self.base.mkdir(parents=True, exist_ok=True)
        self.round_out = self.base / "round"
        self.raw_base = self.base / "raw"
        self.raw_base.mkdir(exist_ok=True)
        self.ledger = Ledger(self.base / "ledger.jsonl")
        self.hard_stop = instant(args.hard_stop)
        self.last_launch = instant(args.last_launch)
        self.physgate = shlex.split(args.physgate)
        self.part = args.part
        self.places = places_of(args.tasks, args.part)

    def say(self, words: str) -> None:
        """One line to the console log."""
        print(f"{now().isoformat()}  {words}", flush=True)

    # -- calls ----------------------------------------------------------------------------

    def call(self, what: str, place: int | None, argv: Sequence[str]) -> tuple[int, dict[str, Any]]:
        """One ``physgate`` call, stopped at the hard stop; its status and its one line."""
        left = (self.hard_stop - now()).total_seconds()
        if left <= 0:
            raise SlotStopError("hard_stop", "the hard stop has passed: nothing more runs")
        log = self.base / "calls"
        log.mkdir(exist_ok=True)
        stamp = now().strftime("%Y%m%dT%H%M%SZ")
        err = log / f"{stamp}-{what}-{place}.err"
        start = now()
        with err.open("w") as err_file:
            proc = subprocess.Popen(  # noqa: S603 - the operator's own command
                [*self.physgate, *argv],
                stdout=subprocess.PIPE,
                stderr=err_file,
                stdin=subprocess.DEVNULL,
                text=True,
                start_new_session=True,
            )
            try:
                out, _ = proc.communicate(timeout=left)
            except subprocess.TimeoutExpired:
                self.ledger.add(kind="hard_stop", what=what, place=place)
                self._stop(proc)
                raise SlotStopError(
                    "hard_stop", f"{what} at place {place} was stopped at the hard stop"
                ) from None
        line = last_json(out or "")
        self.ledger.add(
            kind="call",
            what=what,
            place=place,
            start=start.isoformat(),
            end=now().isoformat(),
            exit=proc.returncode,
            line=strip_outcomes(line),
        )
        return proc.returncode, line

    def _stop(self, proc: subprocess.Popen[str]) -> None:
        """SIGINT to the call's process group, then SIGTERM after the grace."""
        for sig, wait in ((signal.SIGINT, GRACE_S), (signal.SIGTERM, 30.0)):
            try:
                os.killpg(proc.pid, sig)
            except ProcessLookupError:
                return
            try:
                proc.wait(timeout=wait)
                return
            except subprocess.TimeoutExpired:
                continue

    def wait_for_limit(self, line: Mapping[str, Any], what: str, place: int | None) -> None:
        """Sleep until the line's ``resume_after``; a reset past the hard stop ends the slot."""
        after = (line.get("waiting") or {}).get("resume_after")
        floor = datetime.fromtimestamp(now().timestamp() + WAIT_STEP_S, tz=UTC)
        target = instant(after) if isinstance(after, str) else floor
        target = max(target, now())
        self.ledger.add(kind="limit_wait", what=what, place=place, until=target.isoformat())
        if target >= self.hard_stop:
            raise SlotStopError(
                "limit_halt",
                f"{what} at place {place}: the account's limit resets after the hard stop",
            )
        self.say(f"place {place}: waiting for the usage limit until {target.isoformat()}")
        while (left := (target - now()).total_seconds()) > 0:
            time.sleep(min(left, WAIT_STEP_S))

    def room(self) -> None:
        """Disk above the floor, and memory to start a trial (waited for, never forced)."""
        free = shutil.disk_usage(self.base).free
        if free < self.a.min_free_gb * 1024**3:
            raise SlotStopError("disk", f"{free} bytes free, below the slot's floor")
        while True:
            avail = mem_available_bytes()
            if avail is None or avail >= self.a.min_mem_gb * 1024**3:
                return
            if now() >= self.hard_stop:
                raise SlotStopError("hard_stop", "the hard stop passed while memory was short")
            self.ledger.add(kind="memory_wait", available=avail)
            time.sleep(60.0)

    # -- the harness places -----------------------------------------------------------------

    def harness_argv(self, place: int, resume: bool) -> list[str]:
        """The round driver's call for one place of the slice."""
        a = self.a
        argv = [
            *("harness-round", "--store", str(a.store), "--role", "control"),
            *("--version", a.version, "--tier", "visible"),
            *("--trials", str(TRIALS), "--seed-base", str(SEED_BASE)),
            *("--params", str(a.params), "--run-root", str(a.run_root)),
            *("--target-from", str(a.target_from), "--install", str(a.install)),
            *("--prices", a.prices, "--out", str(self.round_out)),
            *("--order-seed", str(ORDER_SEED), "--part", f"{self.part[0]}/{self.part[1]}"),
            *("--only", str(place)),
            *("--ablation", ARM, "--ablation-params", str(a.arm_params)),
        ]
        if a.tasks_limit is not None:
            argv += ["--tasks", str(a.tasks_limit)]
        if a.shakedown:
            argv.append("--shakedown")
        if resume:
            argv.append("--resume")
        return argv

    def assembled(self) -> dict[int, dict[str, Any]]:
        """Every place assembled, by place."""
        return {int(x["place"]): x for x in self.ledger.of("assembled")}

    def harness_place(self, place: int) -> dict[str, Any]:
        """Take one place on until it is assembled; its ledger line."""

        def begun(p: int) -> bool:
            return any(
                x.get("what") == "harness" and x.get("place") == p for x in self.ledger.of("call")
            )

        # The last launch holds a unit's first place alone: a task whose first trial began
        # before it has its second trial too, so no task is left with one arm.
        started = begun(place) or (place % 2 == 1 and begun(place - 1))
        while True:
            if not started and now() >= self.last_launch:
                raise SlotStopError(
                    "last_launch", f"place {place}: no place starts after the last launch"
                )
            self.room()
            resume = (self.round_out / ROUND_RECORD).exists()
            status, line = self.call("harness", place, self.harness_argv(place, resume))
            started = True
            if status == EXIT_WAITING_FOR_LIMIT:
                self.wait_for_limit(line, "harness", place)
                continue
            if status == EXIT_WAITING_FOR_A_PERSON:
                why = (line.get("waiting") or {}).get("why", "a person's word")
                raise SlotStopError("waiting_for_a_person", f"place {place}: {why}")
            if status not in (0, EXIT_DONE_WITHOUT_CAPS):
                why = str(line.get("refused_because", "refused"))
                raise SlotStopError(why, f"place {place}: harness-round exited {status} ({why})")
            if line.get("params_sha256") != self.a.params_sha256:
                raise SlotStopError("params_differ", f"place {place}: another parameter file ran")
            trial = line.get("trial") or {}
            runs = trial.get("runs")
            if not isinstance(runs, str):
                raise SlotStopError("no_sheet", f"place {place}: the round named no trial set")
            index = int(trial.get("index", place))
            sheet = json.loads(Path(runs).with_name(f"{index:04d}.trial.json").read_bytes())
            entry = {
                "kind": "assembled",
                "place": place,
                "arm": sheet.get("arm"),
                "runs": runs,
                "raw_pair": sheet.get("raw_pair"),
                "run_dir": sheet.get("run_dir"),
                "excluded": sheet.get("excluded") is not None,
                "round_status": line.get("status"),
            }
            self.ledger.add(**entry)
            if sheet.get("class") == "exposure":
                raise SlotStopError(
                    "exposure", f"place {place}: an exclusion of the exposure class"
                )
            return entry

    # -- the raw pairs ------------------------------------------------------------------------

    def raw_round(
        self, place: int, runs: str, *, cell: str | None = None, rerun_of: Path | None = None
    ) -> None:
        """The raw round of one entry (or the slot's deferred ones), until it ends.

        An entry the round excluded is run once more, as R-ROLE-01's launch does: a new round of
        its own beside the first (``--rerun-of``); a once more is the entry's last run.
        """
        name = f"{place:04d}" if cell is None else "deferred"
        out = self.raw_base / name
        if rerun_of is not None:
            out = rerun_of.with_name(rerun_of.name + "-once-more")
        argv = [
            *("baseline", "run", "--store", str(self.a.store), "--role", "control"),
            *("--version", self.a.version, "--runs", runs),
            *("--out", str(out), "--prices", self.a.prices),
        ]
        if rerun_of is not None:
            argv += ["--rerun-of", str(rerun_of)]
        if self.a.shakedown:
            argv.append("--shakedown")
        if cell is not None:
            argv += ["--cell", cell]
        if not any(x.get("out") == str(out) for x in self.ledger.of("raw_started")):
            self.ledger.add(kind="raw_started", place=place, out=str(out), runs=runs, cell=cell)
        while True:
            self.room()
            resume = (out / ROUND_RECORD).exists()
            status, line = self.call("raw", place, [*argv, *(["--resume"] if resume else [])])
            if status == EXIT_WAITING_FOR_LIMIT:
                self.wait_for_limit(line, "raw", place)
                continue
            if status == EXIT_WAITING_FOR_A_PERSON:
                raise SlotStopError("waiting_for_a_person", f"raw {name}: waits for a person")
            if status != 0:
                why = str(line.get("refused_because", "refused"))
                self.ledger.add(kind="raw_stopped", place=place, because=why)
                raise SlotStopError(why, f"raw {name} stopped: {why}")
            excluded = sum(
                int(c.get("excluded", 0))
                for c in (line.get("counts") or {}).values()
                if isinstance(c, dict)
            )
            if excluded and rerun_of is None:
                self.ledger.add(kind="raw_excluded", place=place, out=str(out), excluded=excluded)
                self.raw_round(place, runs, cell=cell, rerun_of=out)
                return
            self.ledger.add(kind="raw_ended", place=place, out=str(out))
            return

    def raw_done(self, place: int) -> bool:
        """Whether the place's raw pair has ended."""
        return any(x.get("place") == place for x in self.ledger.of("raw_ended"))

    def deferred(self) -> None:
        """The raw pairs whose harness trial gave no figure, as one round at the slot's end."""
        waiting = [
            x
            for x in self.assembled().values()
            if x.get("raw_pair") == "at_cell_end" and x.get("arm") != "ablation"
        ]
        if not waiting or self.raw_done(-1):
            return
        entries: list[Any] = []
        for line in sorted(waiting, key=lambda x: int(x["place"])):
            entries += json.loads(Path(line["runs"]).read_bytes())["trials"]
        runs = self.base / "deferred.runs.json"
        if not runs.exists():
            runs.write_text(json.dumps({"format": 1, "trials": entries}, sort_keys=True))
        self.raw_round(-1, str(runs), cell=str(self.round_out / "visible.runs.json"))

    # -- the slot ----------------------------------------------------------------------------

    def run(self) -> int:
        """Every place of the slice in order, each raw pair right after its harness trial."""
        self.ledger.add(kind="start", part=list(self.part), places=self.places)
        try:
            while True:
                done = self.assembled()
                for place, line in sorted(done.items()):
                    if line.get("raw_pair") == "now" and not self.raw_done(place):
                        self.raw_round(place, str(line["runs"]))
                left = [p for p in range(self.places) if p not in done]
                if not left:
                    break
                entry = self.harness_place(left[0])
                self.say(f"place {left[0]}: assembled ({entry.get('arm')})")
            self.deferred()
        except SlotStopError as stop:
            ended = self.after_last_launch(stop) if stop.reason == "last_launch" else stop
            self.ledger.add(kind="stopped", because=ended.reason, words=str(ended))
            self.say(f"STOPPED: {ended.reason}: {ended}")
            return 1
        self.ledger.add(kind="ended", places=self.places)
        self.say(f"ENDED: {self.places} places assembled, every raw pair run")
        return 0

    def after_last_launch(self, stop: SlotStopError) -> SlotStopError:
        """At the last launch the slot's end comes early: its deferred raw round runs first.

        The raw pairs whose harness trial gave no figure run at the slot's end; a slot the last
        launch ends has reached its end, so they run then, or those tasks would leave N for a raw
        record never run while every task the harness scored kept its own. Only the hard stop
        ends a slot with them unrun. The stop the slot records is the last launch's, or the
        deferred round's own where that round stops (the hard stop, a limit halt, a refusal).
        """
        self.ledger.add(kind="last_launch_reached", words=str(stop))
        try:
            self.deferred()
        except SlotStopError as later:
            return later
        return stop


def _part(text: str) -> tuple[int, int]:
    k, _, n = text.partition("/")
    if not (k.isdigit() and n.isdigit() and 0 <= int(k) < int(n)):
        msg = "a slice is K/N, with 0 <= K < N"
        raise argparse.ArgumentTypeError(msg)
    return int(k), int(n)


def main(argv: Sequence[str] | None = None) -> int:
    """Parse, then run the slot."""
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--base", type=Path, required=True)
    p.add_argument("--store", type=Path, required=True)
    p.add_argument("--version", required=True)
    p.add_argument("--params", type=Path, required=True)
    p.add_argument("--params-sha256", required=True)
    p.add_argument("--arm-params", type=Path, required=True)
    p.add_argument("--run-root", type=Path, required=True)
    p.add_argument("--target-from", type=Path, required=True)
    p.add_argument("--install", type=Path, required=True)
    p.add_argument("--prices", required=True)
    p.add_argument("--part", type=_part, required=True)
    p.add_argument("--tasks", type=int, required=True, help="the visible tier's task count")
    p.add_argument("--tasks-limit", type=int, help="the first N tasks only: a shakedown")
    p.add_argument("--shakedown", action="store_true")
    p.add_argument("--hard-stop", required=True)
    p.add_argument("--last-launch", required=True)
    p.add_argument("--min-free-gb", type=float, default=5.0)
    p.add_argument("--min-mem-gb", type=float, default=2.0)
    p.add_argument(
        "--physgate",
        default=str(Path(sys.executable).with_name("physgate")),
        help="the physgate command, as words",
    )
    args = p.parse_args(argv)
    if args.tasks_limit is not None:
        args.tasks = min(args.tasks, args.tasks_limit)
    return Slot(args).run()


if __name__ == "__main__":
    sys.exit(main())
