"""R-ROLE-01's launch: the pre-flight refusals, the cells one place at a time, and their reports.

``launch.sh`` runs this file from the launch commit's clean checkout. Every number it needs is
read from one fill file (``--fills``), and it refuses to start while any field there is unfilled,
so no value is chosen after a trial is seen. It calls the ``physgate`` commands as a person
would (``RROLE_PHYSGATE``, by default ``uv run --frozen physgate``) and never imports their
machinery: what it reads of them is their one printed line, their exit status and the files
they say they wrote.

Commands:

- ``check``: the pre-flight refusals alone: the fill file whole; the checkout at the named
  commit and clean; every pinned file's digest; the version's check record's digest; the client
  binary's build; free disk; no other heavy job alive; and the three launch checks
  (``tiers launch-check``, ``tiers check-target``, ``tiers values-check``), each exit 0, with the
  launch check run again with the owner's home named, which must find exactly one
  ``not_established`` finding, for that folder. Every output is kept.
- ``shakedown``: the never-counted shakedown on a practice version: both arms on its held-out
  tasks, one trial each, then one visible harness trial, its raw pair and one trial of the
  ablation arm in one round. It ends by printing the time rule's first application, with its
  inputs, for a person to commit as a fill.
- ``held-out``: the held-out cell at the trials the fill gives (set by that first application).
- ``visible``: the visible block as the second application set it: the visible cell with the
  ablation arm mixed in, or alone, or nothing; with the cut inside the block checked after each
  trial.
- ``rule-two``: the time rule's second application, from the held-out cell's own wall clocks.
- ``halt RUN_DIR``: a stopped trial's halt, its kind and cause only, never anything else of it.

How a cell runs. Each place of the cell's order is one call of ``physgate harness-round
--only PLACE`` (``--resume`` after the first). A place whose sheet says its raw pair runs now is
followed at once by a one-entry raw round (``physgate baseline run --runs <its one-entry set>``);
one whose pair runs at the cell's end is kept, and those run last as one round in the cell's
order, capped by the cell's rule (``--cell``). The account's usage limit is waited for (the
command's ``resume_after``, never a person's word in a loop); a wait for a person, a refusal,
an exposure-class exclusion, a stop of a raw round, or pins that differ from the first counted
round's stop the launch, each named; a raw round stopped under a stop its own resume settles is
resumed on the next start. Once the cell's last place and every raw round have ended, the record
audit runs over every arm of the cell (each raw round, the harness records, an ablation arm's as
a cell of its own) and the cell's report is written only where every audit exits 0: the gatherer
brings the cell into one file, the one-suite design is written from the tier, and the report is
rendered. A cell the gatherer refuses (a pair with no counted raw record, an excluded record) has
no verdict, and the launch writes the stops that left it so, by name and count, never a task.

What is shown. Until a cell's report is written nobody reads a pass or a fail: every printed or
logged line has the outcome counts (``pass``, ``fail``, ``flaky`` under a tier or an arm,
``passed``, ``failed``, ``flaky`` under a raw round's counts) taken out by name first. Everything
of the held-out cell (its log, its design, its gathered records and its report) is written
beneath the role's withheld root and never printed.

Hours. A trial's working hours are the spans of the launch's own calls that worked on it (the
decomposition, the plan's review and the run, inside the round's call), less the spans its run's
event log holds with a halt open; its elapsed hours run from its first call's start to its last
call's end, every wait between included. A raw trial's are the span of its round's call(s),
which holds its session and the round's clearing and move of it.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shlex
import shutil
import statistics
import subprocess
import sys
import time
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, StringConstraints, ValidationError

from physgate.evaluation.baseline.pairs import SETTLED_STOPS
from physgate.evaluation.baseline.runner import EXPOSURE_STOPS, NOT_KEPT, RERUN_STOPS
from physgate.evaluation.harness_round import (
    ABLATION,
    EXIT_DONE_WITHOUT_CAPS,
    EXIT_WAITING_FOR_A_PERSON,
    HARNESS_ROUNDS,
    ROUND_RECORD,
)
from physgate.evaluation.tiers.store import withheld_root
from physgate.evaluation.tiers.task import Role
from physgate.orchestrator.waiting import EXIT_WAITING_FOR_LIMIT

sys.path.insert(0, str(Path(__file__).resolve().parent))
import designs  # noqa: E402 - the experiment's own module, beside this file

ROLE: Role = "control"
#: The outcome counts a launch never prints or logs before a cell's report is written.
HIDDEN_OUTCOMES = frozenset({"pass", "fail", "flaky"})
HIDDEN_RAW_COUNTS = frozenset({"passed", "failed", "flaky"})
#: The launch's own files beneath the role's withheld root, apart from the round driver's.
LAUNCH_PLACE = "launch"
#: The heavy jobs no counted trial runs beside: a test or mutation run, or another measured run.
HEAVY_JOBS = (
    "pytest",
    "run_mutants",
    "physgate run",
    "physgate resume",
    "physgate harness-round",
    "physgate baseline run",
)
#: The longest a launch sleeps at once while the round waits for the usage limit.
WAIT_STEP_S = 300.0

Sha256 = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
Commit = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{40}$")]
#: The visible block's rungs: the visible cell with the arm at 2 trials (``both``), at 1 trial
#: (``both_one``), the visible cell alone at 1 trial (``visible_one``), or, on the earlier ladder,
#: alone at 2 (``visible``); or nothing.
VisiblePlan = Literal["both", "both_one", "visible_one", "visible", "nothing"]
#: The rungs that run the arm, and the rungs at one trial.
WITH_THE_ARM = frozenset({"both", "both_one"})
ONE_TRIAL = frozenset({"both_one", "visible_one"})


class LaunchError(Exception):
    """The launch stops here, for the reason it names; its exit status is ``status``."""

    def __init__(self, reason: str, words: str, status: int = 1) -> None:
        """Name the reason and the words; the launch exits with ``status``."""
        super().__init__(words)
        self.reason = reason
        self.status = status


class RuleTwo(BaseModel):
    """The time rule's second application, as committed: its inputs and what it set."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    m_h: float
    m_r: float
    l_1: float
    plan: VisiblePlan


#: The fields only a round with the ablation arm needs: the shakedown and the visible block.
ARM_FIELDS = ("ablation_name", "ablation_params", "ablation_params_sha256")


class Fills(BaseModel):
    """Every value the launch reads, each filled before it starts; ``None`` is unfilled.

    The analysis's seeds and the counts are the criteria's, written here so the launch reads
    them from one committed file. A new version's blind check may change the counts.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    experiment: str
    shakedown: bool = False
    commit: Commit | None = None
    store: Path | None = None
    base: Path | None = None
    run_root: Path | None = None
    target_from: Path | None = None
    install: Path | None = None
    prices: str | None = None
    version: Sha256 | None = None
    check_sha256: Sha256 | None = None
    #: The two tiers' digests, as ``physgate tiers status`` prints them for the version.
    visible_sha256: Sha256 | None = None
    held_out_sha256: Sha256 | None = None
    params: Path | None = None
    params_sha256: Sha256 | None = None
    ablation_name: str | None = None
    ablation_params: Path | None = None
    ablation_params_sha256: Sha256 | None = None
    binary: Path | None = None
    binary_sha256: Sha256 | None = None
    #: Files of the checkout pinned by digest, by their path in the checkout.
    digests: dict[str, Sha256] | None = None
    owner_home: Path | None = None
    #: The last instant a counted trial may start: 24:00 Oslo time on the last run day.
    deadline: datetime | None = None
    min_free_bytes: int | None = None
    seed_base: int | None = None
    order_seed: int | None = None
    bootstrap_seed: int | None = None
    held_out_tasks: int | None = None
    counted_held_out: int | None = None
    visible_tasks: int | None = None
    visible_trials: int | None = None
    full_trials: int | None = None
    short_trials: int | None = None
    #: Set by the time rule's first application, committed before the held-out cell starts.
    held_out_trials: int | None = None
    #: Set by its second application, committed before the visible block starts.
    rule_two: RuleTwo | None = None
    #: Whether a gap may be computed: true where R-EV-01's verdict is "composes" or
    #: "inconclusive", false otherwise; read before the visible block's report.
    gap_allowed: bool | None = None
    #: The owner's yes to the time rule's one-trial rungs of the visible block, and to the
    #: held-out cell that does not start where even its short trials cannot fit.
    one_trial_rungs: bool | None = None
    #: The repair budget every counted harness run records on its opening line, or 3 where the
    #: change that records it is not in the launch commit (that line then names none).
    repair_budget: int | None = None
    may_not_start: bool | None = None

    def unfilled(self, *, also: Sequence[str] = ()) -> list[str]:
        """Every field the launch needs and the file leaves unfilled, by name."""
        needed = [
            name
            for name in type(self).model_fields
            if name
            not in (
                "held_out_trials",
                "rule_two",
                "shakedown",
                "gap_allowed",
                "one_trial_rungs",
                "may_not_start",
            )
            and name not in ARM_FIELDS
        ]
        return [name for name in (*needed, *also) if getattr(self, name) is None]

    def given(self, name: str) -> Any:  # noqa: ANN401 - one field, whatever its type
        """A field the launch was held to before it started: never ``None`` here."""
        value = getattr(self, name)
        if value is None:
            raise LaunchError("unfilled", f"the fill {name!r} is not filled")
        return value


def load_fills(path: Path) -> Fills:
    """The fill file, or the launch refused with the reason."""
    try:
        return Fills.model_validate_json(path.read_bytes())
    except (OSError, ValidationError) as exc:
        raise LaunchError("fills_unreadable", f"the fill file does not read: {exc}") from exc


# ------------------------------------------------------------------------- what is shown


def strip_outcomes(line: Mapping[str, Any]) -> dict[str, Any]:
    """The printed line with every outcome count taken out by name, the rest as it was."""
    shown: dict[str, Any] = json.loads(json.dumps(line))
    for key in ("tiers", "arms"):
        for counts in (shown.get(key) or {}).values():
            if isinstance(counts, dict):
                for name in HIDDEN_OUTCOMES:
                    counts.pop(name, None)
    for counts in (shown.get("counts") or {}).values():
        if isinstance(counts, dict):
            for name in HIDDEN_RAW_COUNTS:
                counts.pop(name, None)
    return shown


# ------------------------------------------------------------------------------ the hours


def _instant(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def halt_open_s(events: Path) -> float:
    """The seconds a run's event log holds with a halt open: each halt to the line after it."""
    try:
        lines = [json.loads(x) for x in events.read_text().splitlines() if x.strip()]
    except (OSError, ValueError):
        return 0.0
    open_s = 0.0
    for line, after in zip(lines, lines[1:], strict=False):
        if line.get("kind") == "halted" and "ts" in line and "ts" in after:
            open_s += max(0.0, (_instant(after["ts"]) - _instant(line["ts"])).total_seconds())
    return open_s


@dataclass(frozen=True)
class Span:
    """One call the launch made, by when it began and ended."""

    start: datetime
    end: datetime

    @property
    def seconds(self) -> float:
        """The call's length in seconds."""
        return max(0.0, (self.end - self.start).total_seconds())


def working_hours(calls: Sequence[Span], halted_s: float = 0.0) -> float:
    """A trial's working hours: its calls' spans, less the time its run held a halt open."""
    return max(0.0, sum(c.seconds for c in calls) - halted_s) / 3600.0


def elapsed_hours(calls: Sequence[Span]) -> float:
    """A trial's elapsed hours: its first call's start to its last call's end, waits included."""
    if not calls:
        return 0.0
    return (
        max(0.0, (max(c.end for c in calls) - min(c.start for c in calls)).total_seconds()) / 3600
    )


def hours_until(deadline: datetime, now: datetime) -> float:
    """The hours from ``now`` to the deadline, never below 0."""
    return max(0.0, (deadline - now).total_seconds() / 3600.0)


def rule_one(
    t_h: float,
    t_r: float,
    l_0: float,
    *,
    counted: int,
    full: int,
    short: int,
    may_not_start: bool = True,
) -> int:
    """The held-out cell's trials: ``full`` if they fit, else ``short`` if those fit, else 0.

    0 is the cell that does not start, where even ``short`` cannot fit; with ``may_not_start``
    false (the earlier rule) the cell runs ``short`` whenever ``full`` does not fit.
    """
    if counted * full * (t_h + t_r) <= l_0:
        return full
    if not may_not_start or counted * short * (t_h + t_r) <= l_0:
        return short
    return 0


def rule_two(
    m_h: float,
    m_r: float,
    l_1: float,
    *,
    places: int,
    ablation_places: int,
    one_trial_rungs: bool = True,
) -> VisiblePlan:
    """What the visible block runs: the first rung whose projected hours fit.

    ``places`` and ``ablation_places`` are the block's at its registered trials. The rungs: the
    cell with the arm; with ``one_trial_rungs``, both again at one trial of two, then the cell
    alone at one trial (the cell alone at its full trials could never be reached after the
    second rung, which always costs less); without, the cell alone at its full trials. Then
    nothing.
    """
    if places * (m_h + m_r) + ablation_places * m_h <= l_1:
        return "both"
    if one_trial_rungs:
        if (places * (m_h + m_r) + ablation_places * m_h) / 2 <= l_1:
            return "both_one"
        if places * (m_h + m_r) / 2 <= l_1:
            return "visible_one"
        return "nothing"
    if places * (m_h + m_r) <= l_1:
        return "visible"
    return "nothing"


def cut_inside_the_block(
    harness_type_left: int, raw_left: int, *, m_h: float, m_r: float, hours_left: float
) -> bool:
    """Whether the ablation arm's remaining places are dropped now: the rest no longer fits."""
    return harness_type_left * m_h + raw_left * m_r > hours_left


# ---------------------------------------------------------------------------- the machine


@dataclass(frozen=True)
class Done:
    """One command's end: its exit status, its last printed line read as JSON, and its span."""

    status: int
    line: dict[str, Any]
    span: Span
    stdout: str


@dataclass
class Machine:
    """Every call outside this file, so a test can stand in for each."""

    physgate: Sequence[str]
    checkout: Path
    now: Callable[[], datetime] = lambda: datetime.now(UTC)
    sleep: Callable[[float], None] = time.sleep
    run: Callable[[Sequence[str]], tuple[int, str]] = field(default=lambda argv: _run(argv))
    heavy_jobs: Callable[[], list[str]] = field(default=lambda: _heavy_jobs())
    free_bytes: Callable[[Path], int] = field(default=lambda p: shutil.disk_usage(p).free)

    def call(self, *args: str) -> Done:
        """Run one ``physgate`` command and read its last JSON line."""
        start = self.now()
        status, out = self.run([*self.physgate, *args])
        end = self.now()
        last = next((x for x in reversed(out.splitlines()) if x.strip().startswith("{")), "{}")
        try:
            line = json.loads(last)
        except ValueError:
            line = {}
        return Done(status, line if isinstance(line, dict) else {}, Span(start, end), out)

    def git(self, *args: str) -> str:
        """Run git in the checkout; a non-zero exit stops the launch."""
        status, out = self.run(["git", "-C", str(self.checkout), *args])
        if status != 0:
            raise LaunchError("git", f"git {' '.join(args)} exited {status}")
        return out


def _toplevel(here: Path) -> Path:
    """The checkout this file lies in, wherever in it the file was moved."""
    status, out = _run(["git", "-C", str(here), "rev-parse", "--show-toplevel"])
    if status != 0:
        raise LaunchError("git", "the launch does not lie in a git checkout")
    return Path(out.strip())


def _run(argv: Sequence[str]) -> tuple[int, str]:
    done = subprocess.run(list(argv), capture_output=True, text=True, check=False)  # noqa: S603
    return done.returncode, done.stdout


def _heavy_jobs() -> list[str]:
    own = {os.getpid(), os.getppid()}
    found = []
    for pattern in HEAVY_JOBS:
        done = subprocess.run(  # noqa: S603 - a fixed program, a fixed pattern
            ["/usr/bin/pgrep", "-f", pattern], capture_output=True, text=True, check=False
        )
        found += [f"{pattern}: {pid}" for pid in done.stdout.split() if int(pid) not in own]
    return found


def sha256_of(path: Path) -> str:
    """The sha256 of the file at ``path``."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


# ------------------------------------------------------------------------- the pre-flight


def preflight(fills: Fills, machine: Machine, keep: Path, *, arm: bool = True) -> list[str]:
    """Every pre-flight refusal, in order; the launch checks' outputs kept in ``keep``.

    Returns the lines said, each check by name. Raises at the first refusal.
    """
    said: list[str] = []
    missing = fills.unfilled(also=ARM_FIELDS if arm else ())
    if missing:
        raise LaunchError("unfilled", "the fill file leaves unfilled: " + ", ".join(missing))
    head = machine.git("rev-parse", "HEAD").strip()
    if head != fills.commit:
        raise LaunchError("commit", f"the checkout is at {head}, not the launch commit")
    if machine.git("status", "--porcelain", "--untracked-files=all").strip():
        raise LaunchError("unclean", "the checkout holds a change or a file git does not track")
    said.append(f"commit {head}, clean")
    for name, expected in sorted(fills.given("digests").items()):
        if sha256_of(machine.checkout / name) != expected:
            raise LaunchError("digest", f"{name} is not at its pinned digest")
    files = [("params", fills.given("params"), fills.params_sha256)]
    if arm:
        files.append(
            ("ablation_params", fills.given("ablation_params"), fills.ablation_params_sha256)
        )
    files.append(("binary", fills.given("binary"), fills.binary_sha256))
    for name, path, expected in files:
        if sha256_of(Path(path)) != expected:
            raise LaunchError("digest", f"the {name} file is not at its pinned digest")
    said.append(f"{len(fills.given('digests')) + len(files)} pinned digests equal")
    said += version_check(fills, machine)
    free = machine.free_bytes(Path(fills.given("base")))
    if free < fills.given("min_free_bytes"):
        raise LaunchError("disk", f"{free} bytes free, below the launch's floor")
    jobs = machine.heavy_jobs()
    if jobs:
        raise LaunchError("heavy_job", "another heavy job is alive: " + "; ".join(jobs))
    said.append("free disk above the floor; no other heavy job")
    said += launch_checks(fills, machine, keep)
    return said


def launch_checks(fills: Fills, machine: Machine, keep: Path) -> list[str]:
    """The three launch checks, each exit 0, and the one with the owner's home named."""
    store, source = str(fills.given("store")), str(fills.given("target_from"))
    keep.mkdir(parents=True, exist_ok=True)
    checks = {
        "launch_check": ("tiers", "launch-check", "--store", store, "--source", source),
        "check_target": ("tiers", "check-target", "--path", source),
        "values_check": (
            "tiers",
            "values-check",
            "--store",
            store,
            "--role",
            ROLE,
            "--version",
            str(fills.version),
        ),
        "owner_home": (
            *("tiers", "launch-check", "--store", store, "--source", source),
            *("--also", str(fills.given("owner_home"))),
        ),
    }
    said = []
    for name, args in checks.items():
        done = machine.call(*args)
        (keep / f"{name}.out").write_text(done.stdout)
        if name != "owner_home":
            if done.status != 0:
                raise LaunchError(name, f"{name} exited {done.status}; its output is kept")
            said.append(f"{name}: exit 0")
            continue
        findings = [x for x in done.stdout.splitlines() if x.startswith("finding: ")]
        home = str(fills.given("owner_home")).rstrip("/")
        wanted = [f for f in findings if f.startswith(f"finding: not_established: {home}")]
        if done.status != 1 or len(findings) != 1 or len(wanted) != 1:
            raise LaunchError(
                name,
                "the check with the owner's home named must find that folder alone, "
                f"not_established, and exit 1; it exited {done.status} with "
                f"{len(findings)} findings",
            )
        said.append("owner_home: exactly one not_established finding, that folder")
    return said


# ------------------------------------------------------------------------------- the cells


@dataclass(frozen=True)
class Cell:
    """One cell of the launch: its tier, trials, the arm mixed in, and where its files go."""

    name: str
    tier: Literal["held_out", "visible"]
    trials: int
    places: int
    ablation: bool = False
    tasks: int | None = None


@dataclass
class Ledger:
    """The launch's own record of a cell: one JSON line per step, synced, read again on start."""

    path: Path
    lines: list[dict[str, Any]] = field(default_factory=list)

    @classmethod
    def open(cls, path: Path) -> Ledger:
        """The ledger at ``path``, its earlier lines read back."""
        path.parent.mkdir(parents=True, exist_ok=True)
        lines = []
        if path.exists():
            lines = [json.loads(x) for x in path.read_text().splitlines() if x.strip()]
        return cls(path, lines)

    def add(self, **line: Any) -> None:  # noqa: ANN401 - a JSON line
        """Append one line and sync it before anything it names is done."""
        self.lines.append(line)
        with self.path.open("a") as handle:
            handle.write(json.dumps(line, sort_keys=True, default=str) + "\n")
            handle.flush()
            os.fsync(handle.fileno())

    def of(self, kind: str) -> Iterator[dict[str, Any]]:
        """Every line of one kind, in order."""
        return (x for x in self.lines if x.get("kind") == kind)


@dataclass
class Launch:
    """One cell's run, its ledger and the words every later call must repeat."""

    fills: Fills
    machine: Machine
    cell: Cell
    ledger: Ledger
    say: Callable[[str], None]

    @property
    def store(self) -> str:
        """The store the cell runs on."""
        return str(self.fills.given("store"))

    @property
    def base(self) -> Path:
        """Where the launch's visible files and raw rounds go."""
        return Path(self.fills.given("base"))

    @property
    def round_out(self) -> Path:
        """The round driver's output directory for this cell."""
        return self.base / "rounds" / self.cell.name

    def _shake(self) -> list[str]:
        return ["--shakedown"] if self.fills.shakedown else []

    def _drop_words(self) -> list[str]:
        drop = next(self.ledger.of("dropped"), None)
        return [] if drop is None else ["--drop-ablation", drop["why"], "--dropped-by", drop["by"]]

    def _log(self, what: str, place: int | None, done: Done, **more: Any) -> None:  # noqa: ANN401
        self.ledger.add(
            kind="call",
            what=what,
            place=place,
            start=done.span.start.isoformat(),
            end=done.span.end.isoformat(),
            exit=done.status,
            line=strip_outcomes(done.line),
            **more,
        )

    def _harness_args(self, place: int, resume: bool) -> list[str]:
        f = self.fills
        args = [
            *("harness-round", "--store", self.store, "--role", ROLE),
            *("--version", str(f.version), "--tier", self.cell.tier),
            *("--trials", str(self.cell.trials), "--seed-base", str(f.seed_base)),
            *("--params", str(f.params), "--run-root", str(f.run_root)),
            *("--target-from", str(f.target_from), "--install", str(f.install)),
            *("--prices", str(f.prices), "--out", str(self.round_out)),
            *("--order-seed", str(f.order_seed), "--only", str(place)),
        ]
        if self.cell.tasks is not None:
            args += ["--tasks", str(self.cell.tasks)]
        if self.cell.ablation:
            args += [
                "--ablation",
                str(f.ablation_name),
                "--ablation-params",
                str(f.ablation_params),
            ]
        if resume:
            args.append("--resume")
        return [*args, *self._shake(), *self._drop_words()]

    def _wait_for_limit(self, line: Mapping[str, Any]) -> None:
        after = (line.get("waiting") or {}).get("resume_after")
        floor = self.machine.now().timestamp() + WAIT_STEP_S
        target = (
            _instant(after) if isinstance(after, str) else datetime.fromtimestamp(floor, tz=UTC)
        )
        while (left := (target - self.machine.now()).total_seconds()) > 0:
            self.machine.sleep(min(left, WAIT_STEP_S))

    def assembled(self) -> list[dict[str, Any]]:
        """Every place the cell assembled, as the ledger holds it."""
        return list(self.ledger.of("assembled"))

    def next_place(self, dropped: set[int]) -> int | None:
        """The first place not yet assembled, dropped or skipped; ``None`` once none is left."""
        done = {x["place"] for x in self.assembled()} | dropped
        done |= {x["place"] for x in self.ledger.of("skipped")}
        return next((p for p in range(self.cell.places) if p not in done), None)

    def harness_place(self, place: int) -> dict[str, Any] | None:
        """Take one place on until it is assembled; its sheet, ``None`` if it was dropped."""
        # A round is resumed where its own record lies in its output directory (the round wrote it),
        # and started fresh where it does not: never decided from the launch's own lines alone.
        resume = (self.round_out / ROUND_RECORD).exists()
        while True:
            self._before_a_trial()
            done = self.machine.call(*self._harness_args(place, resume))
            self._log("harness", place, done)
            resume = True
            if done.status == EXIT_WAITING_FOR_LIMIT:
                self.say(f"place {place}: waiting for the usage limit to reset")
                self._wait_for_limit(done.line)
                continue
            if done.status == EXIT_WAITING_FOR_A_PERSON:
                why = (done.line.get("waiting") or {}).get("why", "a person's word")
                raise LaunchError("waiting_for_a_person", f"place {place}: {why}", status=77)
            if done.status == 1 and done.line.get("refused_because") == "only_dropped":
                # The arm's place was dropped by the drop this call (or an earlier one) carried:
                # it is never taken on, and the order goes on with the next place.
                self.ledger.add(kind="skipped", place=place)
                return None
            if done.status not in (0, EXIT_DONE_WITHOUT_CAPS):
                raise LaunchError(
                    str(done.line.get("refused_because", "refused")),
                    f"place {place}: harness-round exited {done.status}",
                )
            trial = done.line.get("trial") or {}
            runs = trial.get("runs")
            if not isinstance(runs, str):
                raise LaunchError("no_sheet", f"place {place}: the round named no trial set")
            index = int(trial.get("index", place))
            sheet_path = Path(runs).with_name(f"{index:04d}.trial.json")
            sheet: dict[str, Any] = json.loads(sheet_path.read_bytes())
            self._run_dir_named(index, sheet, done.line.get("round"))
            budget = opening_budget(Path(str(sheet.get("run_dir"))))
            if budget != self.fills.given("repair_budget"):
                self.say(
                    f"place {place}: conditions defect: the run's opening line names budget "
                    f"{budget}, not {self.fills.repair_budget}"
                )
            self.ledger.add(
                kind="assembled",
                place=place,
                arm=sheet.get("arm"),
                sheet=str(sheet_path),
                runs=runs,
                round=done.line.get("round"),
                excluded=sheet.get("excluded") is not None,
                raw_pair=sheet.get("raw_pair"),
                run_dir=sheet.get("run_dir"),
                round_status=done.line.get("status"),
                dropped_places=_dropped_places(done.line),
            )
            if sheet.get("class") == "exposure":
                raise LaunchError(
                    "exposure",
                    f"place {place}: an exclusion of the exposure class: the round stops",
                )
            return sheet

    def _run_dir_named(self, index: int, sheet: Mapping[str, Any], round_id: object) -> None:
        """A trial's run directory is named by its place alone: ``<run root>/<round>/<iiii>-<n>``.

        For the held-out cell a name is all an operator sees of a trial, so it carries the trial's
        index in the order and never anything of its task.
        """
        run_dir = Path(str(sheet.get("run_dir")))
        root = Path(os.path.realpath(self.fills.given("run_root")))
        name = run_dir.name
        index_part, _, attempt = name.partition("-")
        if (
            run_dir.parent != root / str(round_id)
            or index_part != f"{index:04d}"
            or not attempt.isdigit()
        ):
            raise LaunchError(
                "run_dir_name", f"place {index}: the run directory is not named by its place"
            )

    def _before_a_trial(self) -> None:
        if self.machine.now() >= self.fills.given("deadline"):
            raise LaunchError("last_run_day", "no counted trial starts after the last run day")
        free = self.machine.free_bytes(self.base)
        if free < self.fills.given("min_free_bytes"):
            raise LaunchError("disk", f"{free} bytes free, below the launch's floor")

    def raw_round(self, place: int, runs: str, *, cell: str | None = None) -> None:
        """The raw round of one entry (or the cell's deferred ones), its stops classed by name."""
        name = f"{self.cell.name}-{place:04d}" if cell is None else f"{self.cell.name}-deferred"
        out = self.base / "raw" / name
        args = [
            *("baseline", "run", "--store", self.store, "--role", ROLE),
            *("--version", str(self.fills.version), "--runs", runs),
            *("--out", str(out), "--prices", str(self.fills.prices)),
            *self._shake(),
        ]
        if cell is not None:
            args += ["--cell", cell]
        resume = (out / ROUND_RECORD).exists()
        if not resume:
            self._before_a_trial()
        if not any(x.get("out") == str(out) for x in self.ledger.of("raw_started")):
            self.ledger.add(kind="raw_started", place=place, out=str(out), runs=runs)
        while True:
            done = self.machine.call(*args, *(["--resume"] if resume else []))
            self._log("raw", place, done, out=str(out))
            resume = True
            if done.status == EXIT_WAITING_FOR_LIMIT:
                self._wait_for_limit(done.line)
                continue
            if done.status == EXIT_WAITING_FOR_A_PERSON:
                raise LaunchError("waiting_for_a_person", f"raw {name}: waits", status=77)
            if done.status != 0:
                self._raw_stop(name, done.line)
            self._pins_equal(name, done.line)
            excluded = sum(
                int(c.get("excluded", 0))
                for c in (done.line.get("counts") or {}).values()
                if isinstance(c, dict)
            )
            self.ledger.add(kind="raw_ended", place=place, out=str(out), excluded=excluded)
            if excluded and cell is None:
                self._once_more(place, runs, out)
            return

    def _raw_stop(self, name: str, line: Mapping[str, Any]) -> None:
        why = str(line.get("refused_because", "refused"))
        self.ledger.add(kind="raw_stopped", round=name, because=why)
        if why in SETTLED_STOPS:
            hint = "remove the cause, then start the launch again: it resumes this round"
        elif why in RERUN_STOPS:
            hint = "if the cause can be removed without a pin or the commit, run it once more"
        elif why in EXPOSURE_STOPS or why == NOT_KEPT:
            hint = "never run once more; the cell has no verdict for this trial"
        else:
            hint = "a person looks before anything runs"
        raise LaunchError(why, f"raw {name} stopped: {why}; {hint}")

    def _pins_equal(self, name: str, line: Mapping[str, Any]) -> None:
        pins = line.get("pins")
        if pins is not None:
            same_pins(self.fills, "raw", name, pins)

    def harness_pins(self) -> None:
        """The harness round's pins: one set its runs share, the first counted round's.

        Read from the round's record beneath the withheld root once its last place is
        assembled; a pin its runs do not share, or one that differs from the first counted
        harness round's (in any cell), stops the launch before the cell's report. An ablation
        arm's runs must share the harness's pins.
        """
        round_id = next(x["round"] for x in self.assembled() if x.get("round"))
        place = withheld_root(Path(self.store), ROLE) / HARNESS_ROUNDS / str(round_id)
        record_path = place / ROUND_RECORD
        try:
            record = json.loads(record_path.read_bytes())
        except (OSError, ValueError) as exc:
            raise LaunchError("round_record", "the harness round's record does not read") from exc
        pins = record.get("pins") or {}
        if any(value == "differs" for value in pins.values()):
            raise LaunchError(
                "pins_differ", f"{self.cell.name}: the round's runs share no one pin set"
            )
        for arm, held in (record.get("arms") or {}).items():
            if held.get("pins") != pins:
                raise LaunchError("pins_differ", f"{self.cell.name}: the arm {arm}'s pins differ")
        same_pins(self.fills, "harness", self.cell.name, pins)

    def _once_more(self, place: int, runs: str, earlier: Path) -> None:
        out = earlier.with_name(earlier.name + "-once-more")
        args = [
            *("baseline", "run", "--store", self.store, "--role", ROLE),
            *("--version", str(self.fills.version), "--runs", runs),
            *("--out", str(out), "--prices", str(self.fills.prices)),
            *("--rerun-of", str(earlier)),
            *self._shake(),
        ]
        done = self.machine.call(*args)
        self._log("raw_once_more", place, done, out=str(out))
        if done.status != 0:
            self._raw_stop(out.name, done.line)
        self._pins_equal(out.name, done.line)

    def run_places(self, *, on_each: Callable[[], None] | None = None) -> None:
        """Every place of the cell, in order, with each raw pair right after its harness trial."""
        while True:
            # A raw pair a stop left unfinished is settled first, before any later place starts:
            # each raw trial runs right after its harness trial, never after a later one.
            for line in self.assembled():
                if line.get("raw_pair") == "now" and not self._raw_done(int(line["place"])):
                    self.raw_round(int(line["place"]), str(line["runs"]))
            dropped = {p for x in self.assembled() for p in x.get("dropped_places", [])}
            place = self.next_place(dropped)
            if place is None:
                break
            if on_each is not None:
                on_each()
                dropped = {p for x in self.assembled() for p in x.get("dropped_places", [])}
                place = self.next_place(dropped)
                if place is None:
                    break
            sheet = self.harness_place(place)
            if sheet is None:
                continue
            self.say(f"place {place}: assembled ({sheet.get('arm')})")
        self.deferred_round()
        self.harness_pins()

    def _raw_done(self, place: int) -> bool:
        return any(x.get("place") == place for x in self.ledger.of("raw_ended"))

    def deferred_round(self) -> None:
        """The raw trials whose harness trial gave no figure, as one round in the cell's order."""
        waiting = [
            x
            for x in self.assembled()
            if x.get("raw_pair") == "at_cell_end" and x["arm"] != ABLATION
        ]
        if not waiting or any(self.ledger.of("deferred_ended")):
            return
        entries = []
        for line in sorted(waiting, key=lambda x: int(x["place"])):
            entries += json.loads(Path(line["runs"]).read_bytes())["trials"]
        runs = self.files() / "deferred.runs.json"
        runs.write_text(json.dumps({"format": 1, "trials": entries}, sort_keys=True))
        self.raw_round(-1, str(runs), cell=str(self.tier_runs()))
        self.ledger.add(kind="deferred_ended", entries=len(entries))

    def files(self) -> Path:
        """Where the launch keeps the cell's own files: beneath the withheld root if held out."""
        if self.cell.tier == "held_out":
            place = withheld_root(Path(self.store), ROLE) / LAUNCH_PLACE / self.cell.name
        else:
            place = self.base / LAUNCH_PLACE / self.cell.name
        place.mkdir(parents=True, exist_ok=True)
        return place

    def tier_runs(self, arm: str | None = None) -> Path:
        """The harness round's run set of the cell's tier, or of its ablation arm."""
        if arm is not None:
            return self.round_out / f"{ABLATION}.{arm}.runs.json"
        if self.cell.tier == "visible":
            return self.round_out / "visible.runs.json"
        round_id = next(x["round"] for x in self.assembled() if x.get("round"))
        held = withheld_root(Path(self.store), ROLE) / HARNESS_ROUNDS / str(round_id)
        return held / f"{self.cell.tier}.runs.json"

    def report(self) -> str:
        """The audits, then the gatherer, the design and the report; or the cell's no verdict."""
        f, files = self.fills, self.files()
        version_check(f, self.machine)  # the check record read again before any report
        audits: list[tuple[str, list[str]]] = [
            (
                "harness",
                [
                    *("--harness", self.cell.tier, str(self.tier_runs())),
                    str(self.tier_runs().with_suffix("").with_suffix(".trials.jsonl")),
                ],
            )
        ]
        for line in self.ledger.of("raw_started"):
            audits.append((Path(line["out"]).name, ["--runs", line["runs"], "--out", line["out"]]))
        if self.cell.ablation:
            arm = str(f.ablation_name)
            arm_runs = self.tier_runs(arm)
            arm_trials = arm_runs.with_suffix("").with_suffix(".trials.jsonl")
            audits.append((arm, ["--ablation", "visible", str(arm_runs), str(arm_trials)]))
        failed = []
        for name, args in audits:
            done = self.machine.call(
                *("baseline", "audit", "--store", self.store, "--role", ROLE),
                *("--version", str(f.version), "--prices", str(f.prices), *args),
            )
            self._log("audit", None, done, audited=name)
            if done.status != 0:
                failed.append(f"{name}: exit {done.status}")
        if failed:
            self.ledger.add(kind="no_report", because="audit", audits=failed)
            return "no report: the record audit did not exit 0 for " + "; ".join(failed)
        gathered = files / "gathered.jsonl"
        done = self.machine.call(
            *("baseline", "gather", "--store", self.store, "--role", ROLE),
            *("--version", str(f.version), "--runs", str(self.tier_runs())),
            *("--out", str(gathered), *self._shake()),
        )
        self._log("gather", None, done)
        if done.status != 0:
            stops: dict[str, int] = {}
            for line in self.ledger.of("raw_stopped"):
                stops[line["because"]] = stops.get(line["because"], 0) + 1
            words = ", ".join(f"{k}: {v}" for k, v in sorted(stops.items())) or "none named"
            why = str(done.line.get("refused_because", "refused"))
            self.ledger.add(kind="no_verdict", because=why, stops=stops)
            return f"no verdict: the cell was not gathered ({why}); its stops: {words}"
        name = "primary" if self.cell.tier == "held_out" else "visible"
        if self.cell.tier == "visible" and self.cell.trials == 1:
            name = "visible.1"  # a one-trial rung's design, never the registered trials'
        registered = designs_place(f) / f"{name}.json"
        design = registered if registered.exists() else files / "design.json"
        if not design.exists():
            done = self.machine.call(
                *("per-role", "design", "--store", self.store, "--role", ROLE),
                *("--version", str(f.version), "--tier", self.cell.tier),
                *("--trials", str(self.cell.trials), "--seed", str(f.bootstrap_seed)),
                *("--experiment", f.experiment, "--out", str(design), *self._shake()),
            )
            self._log("design", None, done)
            if done.status != 0:
                return f"no report: the design was refused ({done.line.get('refused_because')})"
        report = files / "report.md"
        done = self.machine.call(
            *("per-role", "report", "--design", str(design), "--trials", str(gathered)),
            *("--out", str(report), "--store", self.store),
        )
        self._log("report", None, done)
        if done.status != 0:
            return "no report: the report refused the records (its words are kept, not shown)"
        self.ledger.add(kind="reported", report=str(report))
        if self.cell.tier == "held_out" and not self.fills.shakedown and not f.gap_allowed:
            why = "R-EV-01's verdict gives no gap measurement on this version"
            self.ledger.add(kind="no_vector", because=why)
            return f"report written; the gap vector was not run: {why}"
        if self.cell.tier == "held_out" and not self.fills.shakedown:
            # The harness arm's held-out tier is counted once through its vector, so the look
            # is a measurement line in the register.
            runs = self.tier_runs()
            done = self.machine.call(
                *("gaps", "vector", "--withheld", str(withheld_root(Path(self.store), ROLE))),
                *("--version", str(f.version), "--tier", "held_out", "--runs", str(runs)),
                *("--trials", str(runs.with_suffix("").with_suffix(".trials.jsonl"))),
            )
            self._log("gaps_vector", None, done)
            if done.status != 0:
                return "report written; the gap vector's look was refused (its words are kept)"
        where = "beneath the withheld root" if self.cell.tier == "held_out" else str(report)
        return f"report written ({where})"


def opening_budget(run_dir: Path) -> int | None:
    """The repair budget a run's opening line names; 3 where it names none (as the code reads it).

    ``None`` where the opening line cannot be read.
    """
    try:
        with (run_dir / "events.jsonl").open() as handle:
            first = json.loads(handle.readline())
    except (OSError, ValueError):
        return None
    budget = first.get("repair_budget", 3) if isinstance(first, dict) else None
    return budget if isinstance(budget, int) else None


def same_pins(fills: Fills, kind: str, name: str, pins: Mapping[str, Any]) -> None:
    """Hold ``pins`` to the first counted round's of the same kind, across every cell.

    The first is kept in the launch's own file beside the base (a shakedown's in its own
    base, so a practice round never sets the counted rounds' pins).
    """
    path = Path(fills.given("base")) / LAUNCH_PLACE / "pins.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    kept: dict[str, Any] = json.loads(path.read_bytes()) if path.exists() else {}
    if kind not in kept:
        kept[kind] = {"round": name, "pins": pins}
        path.write_text(json.dumps(kept, sort_keys=True, indent=1) + "\n")
    elif kept[kind]["pins"] != pins:
        raise LaunchError(
            "pins_differ",
            f"{name}'s {kind} pins differ from the first round's ({kept[kind]['round']})",
        )


def version_check(fills: Fills, machine: Machine) -> list[str]:
    """The version as ``tiers status`` reads it, and its check record, held to the fills.

    Made before the first trial and again before each report: an exposure or a check record
    that differs stops the experiment; a tier digest that differs is another version; a
    version stale for another reason is a deviation, said and recorded, never a stop.
    """
    check = Path(fills.given("store")) / ROLE / f"{fills.version}.check.json"
    try:
        recorded = json.loads(check.read_bytes()).get("sha256")
    except (OSError, ValueError, AttributeError) as exc:
        raise LaunchError("check_record", "the version's check record does not read") from exc
    if recorded != fills.check_sha256:
        raise LaunchError("check_record", "the version's check record is not the pinned one")
    done = machine.call("tiers", "status", "--store", str(fills.store))
    found = [
        v
        for v in done.line.get("versions") or []
        if v.get("role") == ROLE and v.get("version") == fills.version
    ]
    if len(found) != 1:
        raise LaunchError("version_unknown", "tiers status does not list the version once")
    version = found[0]
    because = list(version.get("because") or [])
    if version.get("state") == "refused":
        raise LaunchError(
            "version_refused", "tiers status refuses the version: " + ", ".join(because)
        )
    if {"exposed", "exposed_unchecked"} & set(because):
        raise LaunchError(
            "exposure", "tiers status says the version is exposed: nothing runs on it"
        )
    tiers = version.get("tiers") or {}
    for tier, expected in (
        ("visible", fills.given("visible_sha256")),
        ("held_out", fills.given("held_out_sha256")),
    ):
        if (tiers.get(tier) or {}).get("sha256") != expected:
            raise LaunchError("tier_digest", f"the {tier} tier is not at its pinned digest")
    said = ["check record at its pinned digest", "tier digests equal; version not exposed"]
    if version.get("state") == "stale":
        said.append("deviation: the version reads stale for " + ", ".join(because))
    return said


def _dropped_places(line: Mapping[str, Any]) -> list[int]:
    arms = line.get("arms") or {}
    return sorted(int(p) for counts in arms.values() for p in counts.get("dropped_places", []))


def halt_of(run_dir: Path) -> dict[str, str]:
    """A stopped run's halt, its kind and cause alone: the last halt line's reason and detail.

    Nothing else of the run is read out: no plan, specification, stream or answer.
    """
    try:
        lines = [json.loads(x) for x in (run_dir / "events.jsonl").read_text().splitlines() if x]
    except (OSError, ValueError):
        return {"kind": "unreadable", "cause": "the run's event log does not read"}
    halts = [x for x in lines if x.get("kind") == "halted"]
    if not halts:
        return {"kind": "none", "cause": "the run's log holds no halt"}
    last = halts[-1]
    cause = str(last.get("detail", "")).split(":", 1)[0].strip()
    return {"kind": str(last.get("reason")), "cause": cause}


# ------------------------------------------------------------------------- the time rule


def trial_hours(launch: Launch) -> dict[str, list[tuple[float, float, datetime]]]:
    """Each trial's working and elapsed hours and its end, by arm: ``harness`` and ``raw``."""
    calls: dict[tuple[str, int], list[Span]] = {}
    for line in launch.ledger.of("call"):
        if line["what"] in ("harness", "raw", "raw_once_more") and line["place"] is not None:
            arm = "harness" if line["what"] == "harness" else "raw"
            span = Span(_instant(line["start"]), _instant(line["end"]))
            calls.setdefault((arm, int(line["place"])), []).append(span)
    by_arm: dict[str, list[tuple[float, float, datetime]]] = {"harness": [], "raw": []}
    runs = {int(x["place"]): x for x in launch.assembled()}
    for (arm, place), spans in sorted(calls.items()):
        if arm == "harness" and runs.get(place, {}).get("arm") == ABLATION:
            continue
        halted = 0.0
        if arm == "harness" and runs.get(place, {}).get("run_dir"):
            halted = halt_open_s(Path(runs[place]["run_dir"]) / "events.jsonl")
        by_arm[arm].append(
            (working_hours(spans, halted), elapsed_hours(spans), max(s.end for s in spans))
        )
    return by_arm


# ------------------------------------------------------------------------------- commands


def _launch(fills: Fills, machine: Machine, cell: Cell, say: Callable[[str], None]) -> Launch:
    files = (
        withheld_root(Path(fills.given("store")), ROLE) / LAUNCH_PLACE / cell.name
        if cell.tier == "held_out"
        else Path(fills.given("base")) / LAUNCH_PLACE / cell.name
    )
    return Launch(fills, machine, cell, Ledger.open(files / "ledger.jsonl"), say)


def run_shakedown(fills: Fills, machine: Machine, say: Callable[[str], None]) -> dict[str, Any]:
    """The shakedown's two rounds, its reports, and the time rule's first application."""
    if not fills.shakedown:
        raise LaunchError("not_a_shakedown", "a shakedown runs only on a practice fill file")
    held = _launch(fills, machine, Cell("shakedown_held_out", "held_out", 1, 2), say)
    held.run_places()
    say(held.report())
    visible = _launch(
        fills, machine, Cell("shakedown_visible", "visible", 1, 2, ablation=True, tasks=1), say
    )
    visible.run_places()
    say(visible.report())
    return apply_rule_one(fills, fills, machine, say)


def _shakedown_cells(
    shakedown: Fills, machine: Machine, say: Callable[[str], None]
) -> tuple[Launch, Launch]:
    """The shakedown's two cells, as their own ledgers hold them."""
    if not shakedown.shakedown:
        raise LaunchError("not_a_shakedown", "the time rule reads a shakedown's fill file")
    held = _launch(shakedown, machine, Cell("shakedown_held_out", "held_out", 1, 2), say)
    seen = _launch(
        shakedown, machine, Cell("shakedown_visible", "visible", 1, 2, ablation=True, tasks=1), say
    )
    return held, seen


def apply_rule_one(
    fills: Fills, shakedown: Fills, machine: Machine, say: Callable[[str], None]
) -> dict[str, Any]:
    """The first application: from the shakedown's own wall clocks, under ``fills``' counts.

    Read from the shakedown's ledgers alone, so the same records always give the same trials,
    and a typed value can be held to it (:func:`held_to_the_rule`).
    """
    held, seen = _shakedown_cells(shakedown, machine, say)
    hours, other = trial_hours(held), trial_hours(seen)
    if not hours["harness"] or not hours["raw"]:
        raise LaunchError("no_hours", "the shakedown has no held-out trial to take hours from")
    t_h = max(w for w, _, _ in hours["harness"])
    t_r = max(w for w, _, _ in hours["raw"])
    ends = [e for by_arm in (hours, other) for arm in by_arm.values() for _, _, e in arm]
    l_0 = hours_until(fills.given("deadline"), max(ends))
    trials = rule_one(
        t_h,
        t_r,
        l_0,
        counted=fills.given("counted_held_out"),
        full=fills.given("full_trials"),
        short=fills.given("short_trials"),
        may_not_start=fills.given("may_not_start"),
    )
    return {"rule": "one", "t_h": t_h, "t_r": t_r, "l_0": l_0, "held_out_trials": trials}


def held_to_the_rule(typed: object, computed: object, rule: str) -> None:
    """Refuse a committed value of the time rule that its records do not give.

    The rule is decided from wall clocks only, at the moment named; a value typed into the
    fill file after a figure could have been seen is never taken in place of it.
    """
    if typed != computed:
        raise LaunchError(
            "time_rule_differs",
            f"the committed {rule} is not what the records give ({computed!r}): it is never typed",
        )


def run_held_out(
    fills: Fills, machine: Machine, say: Callable[[str], None], shakedown: Fills | None = None
) -> str:
    """The held-out cell at the committed trials, then its report beneath the withheld root.

    The committed trials are held to the first application computed again from the shakedown's
    records (``shakedown``, its fill file), and the isolation probe's verdict is read first.
    """
    if shakedown is None:
        raise LaunchError("unfilled", "the held-out cell needs the shakedown's fill file")
    fills.given("gap_allowed")  # the probe's verdict is read before the cell, never after
    computed = apply_rule_one(fills, shakedown, machine, say)["held_out_trials"]
    held_to_the_rule(fills.given("held_out_trials"), computed, "held-out trials")
    trials = fills.held_out_trials
    if trials == 0:
        return (
            "no verdict: the cell could not fit after the shakedown "
            "(the time rule's first application)"
        )
    if trials not in (fills.full_trials, fills.short_trials):
        raise LaunchError("unfilled", "the held-out trials are the time rule's, committed first")
    assert trials is not None
    places = fills.given("counted_held_out") * trials
    launch = _launch(fills, machine, Cell("held_out", "held_out", trials, places), say)
    launch.run_places()
    return launch.report()


def apply_rule_two(
    fills: Fills,
    machine: Machine,
    say: Callable[[str], None],
    shakedown: Fills | None = None,
) -> RuleTwo:
    """The second application, from the held-out cell's own elapsed hours.

    Where the held-out cell did not run, ``shakedown`` is the shakedown's fill file: M_H and M_R
    are then the larger of the elapsed hours of its two held-out harness trials and of their two
    raw sessions, and L_1 runs from the end of the shakedown's last session.
    """
    visible = fills.given("visible_tasks") * fills.given("visible_trials")
    if shakedown is not None:
        held, seen = _shakedown_cells(shakedown, machine, say)
        hours, other = trial_hours(held), trial_hours(seen)
        if not hours["harness"] or not hours["raw"]:
            raise LaunchError("no_hours", "the shakedown has no held-out trial to take hours from")
        m_h = max(e for _, e, _ in hours["harness"])
        m_r = max(e for _, e, _ in hours["raw"])
        ends = [e for by_arm in (hours, other) for arm in by_arm.values() for _, _, e in arm]
        l_1 = hours_until(fills.given("deadline"), max(ends))
        plan = rule_two(
            m_h,
            m_r,
            l_1,
            places=visible,
            ablation_places=visible,
            one_trial_rungs=fills.given("one_trial_rungs"),
        )
        return RuleTwo(m_h=m_h, m_r=m_r, l_1=l_1, plan=plan)
    trials = fills.given("held_out_trials")
    places = fills.given("counted_held_out") * trials
    held = _launch(fills, machine, Cell("held_out", "held_out", trials, places), say)
    hours = trial_hours(held)
    if not hours["harness"] or not hours["raw"]:
        raise LaunchError("no_hours", "the held-out cell has no trial to take hours from")
    m_h = statistics.median(e for _, e, _ in hours["harness"])
    m_r = statistics.median(e for _, e, _ in hours["raw"])
    last = max(e for _, _, e in hours["raw"])
    l_1 = hours_until(fills.given("deadline"), last)
    plan = rule_two(
        m_h,
        m_r,
        l_1,
        places=visible,
        ablation_places=visible,
        one_trial_rungs=fills.given("one_trial_rungs"),
    )
    return RuleTwo(m_h=m_h, m_r=m_r, l_1=l_1, plan=plan)


def run_visible(
    fills: Fills, machine: Machine, say: Callable[[str], None], shakedown: Fills | None = None
) -> str:
    """The visible block as the second application set it, the cut checked before each trial."""
    rule = fills.rule_two
    if rule is None:
        raise LaunchError("unfilled", "the visible block is the time rule's, committed first")
    fills.given("gap_allowed")  # the probe's verdict is read before the block, not after it
    fallback = shakedown if fills.given("held_out_trials") == 0 else None
    computed = apply_rule_two(fills, machine, say, fallback)
    held_to_the_rule(rule, computed, "visible block's rung and its inputs")
    if rule.plan == "nothing":
        return "the visible block does not run: the time rule left it no hours"
    both = rule.plan in WITH_THE_ARM
    trials = 1 if rule.plan in ONE_TRIAL else fills.given("visible_trials")
    if rule.plan in ONE_TRIAL:
        say(one_trial_design(fills, machine))
    tasks = fills.given("visible_tasks")
    places = tasks * trials * (2 if both else 1)
    launch = _launch(fills, machine, Cell("visible", "visible", trials, places, ablation=both), say)

    def check_the_cut() -> None:
        if not both or any(launch.ledger.of("dropped")):
            return
        dropped = {p for x in launch.assembled() for p in x.get("dropped_places", [])}
        assembled = len(launch.assembled())
        harness_type_left = places - assembled - len(dropped)
        harness_done = sum(1 for x in launch.assembled() if x.get("arm") != ABLATION)
        raw_left = tasks * trials - harness_done
        left = hours_until(fills.given("deadline"), machine.now())
        if cut_inside_the_block(
            harness_type_left, raw_left, m_h=rule.m_h, m_r=rule.m_r, hours_left=left
        ):
            why = (
                f"projected {harness_type_left} harness-type and {raw_left} raw trials "
                f"exceed {left:.2f} h left"
            )
            launch.ledger.add(
                kind="dropped", why=why, by="launch_script", at=machine.now().isoformat()
            )
            say(f"the ablation arm's remaining places are dropped: {why}")

    launch.run_places(on_each=check_the_cut)
    said = launch.report()
    if not fills.given("gap_allowed"):
        return (
            said
            + "; no gap: the isolation probe's verdict allows none, and no full design is rendered"
        )
    return said + "; " + full_report(fills, machine, launch)


def one_trial_design(fills: Fills, machine: Machine) -> str:
    """The visible design written again at one trial, its digest under the same private value.

    Under a one-trial rung the design at the registered trials is never rendered; this one is,
    written once beside it before the block's first trial. Its digest is printed for the dated
    fill that records it.
    """
    where = designs_place(fills)
    design = where / "visible.1.json"
    if not design.exists():
        done = machine.call(
            *("per-role", "design", "--store", str(fills.store), "--role", ROLE),
            *("--version", str(fills.version), "--tier", "visible", "--trials", "1"),
            *("--seed", str(fills.bootstrap_seed), "--experiment", fills.experiment),
            *("--out", str(design), *(["--shakedown"] if fills.shakedown else [])),
        )
        if done.status != 0:
            raise LaunchError(str(done.line.get("refused_because", "design")), "the 1-trial design")
    value = (where / "value").read_bytes()
    digest = designs.sealed(value, {"visible_one": design.read_bytes()})["visible_one"]
    return f"the visible design at one trial: recorded digest {digest}"


def designs_place(fills: Fills) -> Path:
    """Where the registered designs and the private value lie: beneath the withheld root."""
    return withheld_root(Path(fills.given("store")), ROLE) / LAUNCH_PLACE / "designs"


def write_designs(fills: Fills, machine: Machine, public: Path) -> dict[str, Any]:
    """The primary and visible designs from the tier, the full one, the value and the record.

    Written once, before the first counted trial, at the held-out trials the time rule set.
    """
    trials = fills.given("held_out_trials")
    where = designs_place(fills)
    if public.exists() or where.exists():
        raise LaunchError(
            "designs_exist", "the designs were written already: they are written once"
        )
    where.mkdir(parents=True, mode=0o700)
    shake = ["--shakedown"] if fills.shakedown else []
    for name, tier, count in (
        ("primary", "held_out", trials),
        ("visible", "visible", fills.given("visible_trials")),
    ):
        done = machine.call(
            *("per-role", "design", "--store", str(fills.store), "--role", ROLE),
            *("--version", str(fills.version), "--tier", tier, "--trials", str(count)),
            *("--seed", str(fills.bootstrap_seed), "--experiment", fills.experiment),
            *("--out", str(where / f"{name}.json"), *shake),
        )
        if done.status != 0:
            raise LaunchError(str(done.line.get("refused_because", "design")), f"the {name} design")
    digests = designs.write_sealed(
        where, (where / "primary.json").read_bytes(), (where / "visible.json").read_bytes()
    )
    record = designs.public_record(
        experiment=fills.experiment,
        version=str(fills.version),
        check_sha256=str(fills.check_sha256),
        counts={
            "held_out_tasks": fills.given("held_out_tasks"),
            "counted_held_out": fills.given("counted_held_out"),
            "held_out_trials": trials,
            "visible_tasks": fills.given("visible_tasks"),
            "visible_trials": fills.given("visible_trials"),
        },
        seeds={
            "bootstrap": fills.given("bootstrap_seed"),
            "order": fills.given("order_seed"),
            "seed_base": fills.given("seed_base"),
        },
        digests=digests,
    )
    public.write_text(json.dumps(record, indent=1, sort_keys=True) + "\n")
    return record


def full_report(fills: Fills, machine: Machine, visible: Launch) -> str:
    """The full design's report, beneath the withheld root, and the check of its held-out rows."""
    trials = fills.given("held_out_trials")
    places = fills.given("counted_held_out") * trials
    held = _launch(fills, machine, Cell("held_out", "held_out", trials, places), visible.say)
    where = designs_place(fills)
    parts = [held.files() / "gathered.jsonl", visible.files() / "gathered.jsonl"]
    primary = held.files() / "report.md"
    if not all(p.exists() for p in (*parts, primary, where / "full.json")):
        return "no gap: a cell of the full design has no report"
    both = where / "full.trials.jsonl"
    both.write_text("".join(p.read_text() for p in parts))
    out = where / "full.report.md"
    done = machine.call(
        *("per-role", "report", "--design", str(where / "full.json"), "--trials", str(both)),
        *("--out", str(out), "--store", str(fills.store)),
    )
    if done.status != 0:
        return "no gap: the full design's report was refused (its words are kept, not shown)"
    label = json.loads((where / "primary.json").read_bytes())["suites"][0]["label"]
    if not designs.same_held_out_rows(primary.read_text(), out.read_text(), label):
        return "instrument defect: the full design's held-out rows differ from the primary's"
    return "the full design's report is written; its held-out rows equal the primary's"


def main(argv: Sequence[str] | None = None, machine: Machine | None = None) -> int:
    """The launch's command line; ``machine`` stands in for every call outside this file."""
    parser = argparse.ArgumentParser(prog="launch.sh", description=__doc__.split("\n", 1)[0])
    parser.add_argument(
        "command",
        choices=("check", "shakedown", "designs", "held-out", "rule-two", "visible", "halt"),
    )
    parser.add_argument("--fills", type=Path)
    parser.add_argument("--run-dir", type=Path)
    parser.add_argument("--public", type=Path, help="designs: where design.json is written")
    parser.add_argument(
        "--shakedown-fills",
        type=Path,
        help="the shakedown's fill file: the time rule is computed again from its records",
    )
    args = parser.parse_args(argv)
    if args.command == "halt":
        if args.run_dir is None:
            parser.error("halt needs --run-dir")
        print(json.dumps(halt_of(args.run_dir), sort_keys=True))
        return 0
    if args.fills is None:
        parser.error(f"{args.command} needs --fills")
    if machine is None:
        machine = Machine(
            physgate=shlex.split(os.environ.get("RROLE_PHYSGATE", "uv run --frozen physgate")),
            checkout=_toplevel(Path(__file__).resolve().parent),
        )

    def say(words: str) -> None:
        print(words, flush=True)

    try:
        fills = load_fills(args.fills)
        if args.command == "rule-two":
            fallback = None if args.shakedown_fills is None else load_fills(args.shakedown_fills)
            print(apply_rule_two(fills, machine, say, fallback).model_dump_json())
            return 0
        if args.command == "designs":
            if args.public is None:
                parser.error("designs needs --public")
            print(json.dumps(write_designs(fills, machine, args.public), sort_keys=True))
            return 0
        keep = (
            Path(fills.given("base"))
            / LAUNCH_PLACE
            / "checks"
            / machine.now().strftime("%Y%m%dT%H%M%SZ")
        )
        arm = args.command != "held-out"
        for line in preflight(fills, machine, keep, arm=arm):
            say(line)
        if args.command == "check":
            say("every check passed; nothing started")
            return 0
        if args.command == "shakedown":
            print(json.dumps(run_shakedown(fills, machine, say), sort_keys=True))
        elif args.command == "held-out":
            shake = None if args.shakedown_fills is None else load_fills(args.shakedown_fills)
            say(run_held_out(fills, machine, say, shake))
        else:
            shake = None if args.shakedown_fills is None else load_fills(args.shakedown_fills)
            say(run_visible(fills, machine, say, shake))
    except LaunchError as exc:
        print(json.dumps({"refused_because": exc.reason, "error": str(exc)}, sort_keys=True))
        return exc.status
    return 0


if __name__ == "__main__":
    sys.exit(main())
