"""R-EV-01's launch refuses before seed 1, runs the seeds in order, and reads each attempt.

The launch script (``experiments/R-EV-01/probe_launch.py``) calls ``physgate tiers status`` and
``physgate tiers probe`` as a person would. Here a stand-in answers each call in-process, on a
throwaway store of the baseline round's stand-in tasks: the status line is the real
``tiers status`` reading of that store, and each probe line is the real probe's, with a fixture
way of answering in place of the search. So the register, its count and the status entry are
real; a row that wants a void line rewrites what the stand-in returns for one seed. The checkout
is a small git repository of its own whose pinned files are fixture files, so the registered
values a row holds the launch to are that repository's, never the experiment's.

The rows hold the launch to CRITERIA.md: its refusals before seed 1 (§4.6), which of them end the
experiment (§7.2), each void condition of §7.1 and where it stops, the second attempt's rules,
the reading of §6, what it writes (only beneath the withheld root, nothing in the checkout, the
store still read as fresh) and what it prints (no task, no path of the store).
"""

from __future__ import annotations

import contextlib
import importlib.util
import json
import os
import re
import signal
import subprocess
import sys
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from probe_fixtures import FixtureMethod, StandInStore, api, stand_in_store

from physgate.evaluation.per_role.exceptions import PerRoleError
from physgate.evaluation.tiers.exposure import SESSION_MARKERS
from physgate.evaluation.tiers.store import withheld_root
from physgate.evaluation.tierset_cli import status

ROOT = Path(__file__).resolve().parents[4]
EXPERIMENT = ROOT / "experiments" / "R-EV-01"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "r_ev_01_probe_launch", EXPERIMENT / "probe_launch.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


pl = _load()

FREEZE_AT = datetime(2026, 12, 8, 19, 3, 41, tzinfo=UTC)
PINNED = {
    "src/physgate/evaluation/tiers/probe.py": b"the probe\n",
    "uv.lock": b"the lock\n",
}


@pytest.fixture(autouse=True)
def _outside_a_session(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in SESSION_MARKERS:
        monkeypatch.delenv(name, raising=False)


# ------------------------------------------------------------------------------------ the checkout


def _git(repo: Path, *args: str, date: datetime | None = None) -> str:
    env = {
        **os.environ,
        "GIT_AUTHOR_NAME": "t",
        "GIT_AUTHOR_EMAIL": "t@example.invalid",
        "GIT_COMMITTER_NAME": "t",
        "GIT_COMMITTER_EMAIL": "t@example.invalid",
        "GIT_CONFIG_NOSYSTEM": "1",
        "HOME": str(repo.parent),
    }
    if date is not None:
        stamp = date.strftime("%Y-%m-%dT%H:%M:%S+0000")
        env |= {"GIT_AUTHOR_DATE": stamp, "GIT_COMMITTER_DATE": stamp}
    done = subprocess.run(
        ["git", "-C", str(repo), *args], check=True, env=env, capture_output=True, text=True
    )
    return done.stdout.strip()


def _write(repo: Path, files: dict[str, bytes]) -> None:
    for path, data in files.items():
        (repo / path).parent.mkdir(parents=True, exist_ok=True)
        (repo / path).write_bytes(data)


@dataclass
class Checkout:
    repo: Path
    freeze_sha: str

    def commit(self, files: dict[str, bytes], message: str) -> str:
        _write(self.repo, files)
        _git(self.repo, "add", "-A")
        _git(self.repo, "commit", "-q", "--allow-empty", "-m", message, date=FREEZE_AT)
        return _git(self.repo, "rev-parse", "HEAD")


def _checkout(root: Path, *, adding: dict[str, bytes] | None = None) -> Checkout:
    """A checkout whose freeze holds the pinned files and whose next commit adds the script."""
    repo = root / "checkout"
    repo.mkdir(parents=True)
    _git(repo, "init", "-q", "-b", "master")
    _write(repo, PINNED)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "freeze", date=FREEZE_AT)
    made = Checkout(repo, _git(repo, "rev-parse", "HEAD"))
    made.commit({pl.SCRIPT: b"# the launch script\n", **(adding or {})}, "launch script")
    return made


def _registered(checkout: Checkout, expected: Any) -> Any:  # noqa: ANN401
    pins = {path: pl._sha256(data) for path, data in PINNED.items()}
    return pl.Registered(checkout.freeze_sha, FREEZE_AT, pins, expected)


# ------------------------------------------------------------------------------------ the stand-in


def _status_line(store: Path) -> tuple[bytes, int]:
    """``physgate tiers status --store`` as the command prints it, and its exit code."""
    try:
        found = status(store.resolve())
    except (OSError, PerRoleError) as exc:
        return (
            json.dumps({"refused_because": "store_unreadable", "error": str(exc)}) + "\n"
        ).encode(), 1
    refused = any(v["state"] == "refused" for v in found["versions"])
    code = 1 if refused or any(found["left"].values()) else 0
    return (json.dumps(found, sort_keys=True) + "\n").encode(), code


def _expected(made: StandInStore) -> Any:  # noqa: ANN401
    entry = next(v for v in status(made.store)["versions"] if v["version"] == made.version)
    held_out = entry["tiers"]["held_out"]
    return pl.Expected(
        made.version, entry["model"], held_out["count"], held_out["sha256"], entry["check"]
    )


def _probe(made: StandInStore, method: FixtureMethod, seed: int) -> tuple[bytes, int]:
    try:
        found = api("physgate.evaluation.tiers.probe.probe_version")(
            withheld_root(made.store, "control"), made.version, seed=seed, method=method
        )
    except PerRoleError as exc:
        reason = exc.context.get("refused_because", "refused")
        return (json.dumps({"refused_because": reason, "error": str(exc)}) + "\n").encode(), 1
    return (json.dumps(found.model_dump(mode="json"), sort_keys=True) + "\n").encode(), 0


Rewrite = Callable[[bytes, int], tuple[bytes, int]]


@dataclass
class Stand:
    """``physgate``, answered in-process: every call recorded, a seed's line rewritten on ask."""

    made: StandInStore
    method: FixtureMethod = field(default_factory=FixtureMethod)
    before: dict[int, Callable[[], None]] = field(default_factory=dict)
    after: dict[int, Rewrite] = field(default_factory=dict)
    interrupt_at: int | None = None
    stop_at: int | None = None
    #: What each ``tiers status`` call answers instead, in turn (``None``: the real reading).
    statuses: list[tuple[bytes, int] | None] = field(default_factory=list)
    #: An error raised in place of the probe at a seed, or of the status call at ``0``.
    errors: dict[int, BaseException] = field(default_factory=dict)
    calls: list[list[str]] = field(default_factory=list)
    interrupted: bool = False

    def __call__(self, args: Any) -> tuple[bytes, int]:  # noqa: ANN401
        args = list(args)
        self.calls.append(args)
        if args[:2] == ["tiers", "status"]:
            if 0 in self.errors:
                raise self.errors[0]
            answer = self.statuses.pop(0) if self.statuses else None
            return answer if answer is not None else _status_line(Path(args[3]))
        if args[:2] == ["tiers", "practice"]:
            built = stand_in_store(Path(args[3]).parent, practice=True)
            line = {"version": built.version, "practice": True}
            entry = _expected(built)
            line["held_out"] = {"count": entry.held_out_count, "sha256": entry.held_out_sha256}
            return (json.dumps(line, sort_keys=True) + "\n").encode(), 0
        assert args[:2] == ["tiers", "probe"], args
        seed = int(args[args.index("--seed") + 1])
        assert Path(args[args.index("--withheld") + 1]) == withheld_root(self.made.store, "control")
        if seed in self.before:
            self.before[seed]()
        if self.stop_at == seed:
            raise KeyboardInterrupt
        if seed in self.errors:
            raise self.errors[seed]
        out, code = _probe(self.made, self.method, seed)
        if seed in self.after:
            out, code = self.after[seed](out, code)
        if self.interrupt_at == seed:
            self.interrupted = True
        return out, code

    def seeds(self) -> list[int]:
        return [int(c[c.index("--seed") + 1]) for c in self.calls if c[:2] == ["tiers", "probe"]]


@dataclass
class Clock:
    at: datetime
    step: timedelta = timedelta(seconds=60)

    def __call__(self) -> datetime:
        now = self.at
        self.at += self.step
        return now


@dataclass
class Run:
    """One launch's world and what it printed."""

    checkout: Checkout
    stand: Stand
    registered: Any
    clock: Clock
    said: list[str] = field(default_factory=list)
    env: dict[str, str] = field(default_factory=dict)
    tty: bool = True
    answers: tuple[str, ...] = ("yes", "yes")
    python: str = "3.12.9"
    tempdir: Path | None = None

    def world(self) -> Any:  # noqa: ANN401
        answers = iter(self.answers)
        stand = self.stand

        @contextlib.contextmanager
        def holding() -> Iterator[Callable[[], bool]]:
            yield lambda: stand.interrupted

        return pl.World(
            repo=self.checkout.repo,
            physgate=stand,
            now=self.clock,
            env=self.env,
            isatty=lambda: self.tty,
            ask=lambda _prompt: next(answers),
            say=self.said.append,
            python=self.python,
            host="the host",
            system="the system",
            holding=holding,
            tempdir=lambda: self.tempdir or Path("unused"),
        )

    def launch(self, *argv: str) -> int:
        args = list(argv) or ["run", "--store", str(self.stand.made.store)]
        code: int = pl.main(args, world=self.world(), registered=self.registered)
        return code

    @property
    def folder(self) -> Path:
        folder: Path = withheld_root(self.stand.made.store, "control") / pl.FOLDER
        return folder

    def attempts(self) -> list[Any]:
        found: list[Any] = pl.read_attempts(self.folder)
        return found

    def refusals(self) -> list[dict[str, Any]]:
        log = self.folder / pl.REFUSED_LOG
        found: list[dict[str, Any]] = pl._events(log) if log.is_file() else []
        return found

    def last_reading(self) -> dict[str, Any]:
        events = self.attempts()[-1].events
        reading: dict[str, Any] = next(e for e in events if e["event"] == "reading")
        return reading

    def measurements(self) -> int:
        lines = api("physgate.evaluation.tiers.exposure.register_lines")(
            self.stand.made.store, "control"
        )
        return sum(1 for line in lines if line.kind == "measurement")


@pytest.fixture
def run(tmp_path: Path) -> Run:
    made = stand_in_store(tmp_path / "si")
    checkout = _checkout(tmp_path)
    return Run(
        checkout=checkout,
        stand=Stand(made),
        registered=_registered(checkout, _expected(made)),
        clock=Clock(FREEZE_AT + timedelta(hours=1)),
    )


def _line(out: bytes) -> dict[str, Any]:
    found: dict[str, Any] = json.loads(out)
    return found


def _rewritten(change: Callable[[dict[str, Any]], None]) -> Rewrite:
    def rewrite(out: bytes, code: int) -> tuple[bytes, int]:
        line = _line(out)
        change(line)
        return (json.dumps(line, sort_keys=True) + "\n").encode(), code

    return rewrite


def _items(run: Run, number: int = -1) -> set[int]:
    return {cause[0] for cause in run.attempts()[number].events[-2]["causes"]}


# ------------------------------------------------------------------------------ what is registered


def _criteria() -> str:
    return (EXPERIMENT / "CRITERIA.md").read_text()


def test_the_registered_values_are_the_criteria_s_own() -> None:
    text = _criteria()
    table = dict(re.findall(r"^ *\| `([^`]+)` \| `([0-9a-f]{64})` \|$", text, re.MULTILINE))
    assert table == pl.PINS and len(table) == 20
    expected = pl.REGISTERED.expected
    assert f"**The version:** `{expected.version}`" in text
    assert f'`"model": "{expected.model}"`' in text
    assert f"`tiers.held_out.count` {expected.held_out_count}," in text
    assert f"`tiers.held_out.sha256` equal to\n  `{expected.held_out_sha256}`" in text
    check = re.search(r"`check` equal to\n  `(\{[^`]+\})`", text)
    assert check is not None and json.loads(check.group(1)) == expected.check
    assert tuple(range(1, 11)) == pl.SEEDS
    command = (
        "UV_PROJECT_ENVIRONMENT=.venv-evaluation uv run --frozen --group evaluation \\\n"
        "  physgate tiers probe"
    )
    assert command in text
    assert " ".join(pl.PHYSGATE) == "uv run --frozen --group evaluation physgate"
    assert pl.UV_ENV == {"UV_PROJECT_ENVIRONMENT": ".venv-evaluation"}
    assert pl.REGISTERED.freeze_at + pl.LIMIT == datetime(2026, 12, 11, 19, 3, 41, tzinfo=UTC)
    assert "Seed 1 of the first attempt starts within 72 hours" in text
    assert "above **12.5 %**" in text and (pl.UNDECIDED_NUMERATOR, pl.UNDECIDED_DENOMINATOR) == (
        1,
        8,
    )


def test_the_practice_values_are_what_the_practice_store_writes() -> None:
    source = (ROOT / "src" / "physgate" / "evaluation" / "tiers" / "practice.py").read_text()
    assert f'model="{pl.PRACTICE_MODEL}"' in source
    assert f'source="{pl.PRACTICE_CHECK_SOURCE}"' in source


def test_the_launch_script_runs_the_module_with_the_evaluation_interpreter() -> None:
    script = (EXPERIMENT / "launch.sh").read_text()
    assert '"$repo/.venv-evaluation/bin/python"' in script
    assert 'exec "$python" -I -B "$here/probe_launch.py" "$@"' in script
    assert os.access(EXPERIMENT / "launch.sh", os.X_OK)


# --------------------------------------------------------------------------------- a whole attempt


def test_an_attempt_runs_the_ten_seeds_in_order_and_reads_composes(run: Run) -> None:
    assert run.launch() == 0
    assert run.stand.seeds() == list(range(1, 11))
    (attempt,) = run.attempts()
    kinds = [e["event"] for e in attempt.events]
    assert kinds[0] == "launch" and kinds[-3:] == ["after", "reading", "end"]
    assert kinds[1:-3] == ["seed_start", "seed_end"] * 10
    launch = attempt.events[0]
    assert launch["attempt"] == 1 and launch["clean"] is True
    assert launch["pins"] == dict(run.registered.pins)
    assert launch["probe_entries"] == 0 and launch["python"] == "3.12.9"
    assert set(launch["statements"]) == {"plain_terminal", "no_live_run"}
    assert launch["status_before"]["exit"] == 0
    assert launch["limit"] == "2026-12-11T19:03:41Z"
    ends = [e for e in attempt.events if e["event"] == "seed_end"]
    assert [e["probe"]["measurement"]["count"] for e in ends] == list(range(1, 11))
    assert all((attempt.folder / f"seed-{s:02d}.exit").read_text() == "0\n" for s in pl.SEEDS)
    reading = run.last_reading()
    assert reading["verdict"] == "composes (no counterexample found)"
    assert reading["p_max"] == 0 and reading["causes"] == [] and reading["deviations"] == []
    assert reading["second_attempt_by"] is None
    assert run.measurements() == 10
    # The store still reads as it did, its folder no leftover, and the checkout untouched.
    entry = next(v for v in status(run.stand.made.store)["versions"])
    assert entry["state"] == "fresh" and not any(status(run.stand.made.store)["left"].values())
    assert _git(run.checkout.repo, "status", "--porcelain", "--untracked-files=all") == ""
    printed = "\n".join(run.said)
    assert "reading: composes (no counterexample found)" in printed
    assert "control.t" not in printed and str(run.stand.made.store) not in printed
    assert "the host" not in printed
    assert re.search(r"launch record sha256: [0-9a-f]{64}", printed)
    assert "refused-launch log sha256: none" in printed


def test_a_tier_turning_on_one_requirement_reads_does_not_compose_after_all_ten_seeds(
    run: Run,
) -> None:
    run.stand.method = FixtureMethod(decides="first")
    assert run.launch() == 0
    assert run.stand.seeds() == list(range(1, 11))
    reading = run.last_reading()
    assert reading["verdict"] == "does not compose" and reading["p_max"] == 8
    assert reading["seeds_with_a_pass"] == 10


def test_answers_not_found_read_inconclusive(run: Run) -> None:
    run.stand.method = FixtureMethod(missing=(0,))
    assert run.launch() == 0
    reading = run.last_reading()
    assert reading["verdict"] == "inconclusive" and reading["undecided"] == [80, 80]


def test_one_undecided_task_in_eight_still_reads_composes(run: Run) -> None:
    def one_undecided(line: dict[str, Any]) -> None:
        f = line["findings"]
        f["tasks_failed_by_every_single_requirement_answer"] -= 1
        f["tasks_undecided"] += 1
        f["answers"]["fail"] -= 1
        f["answers"]["found"] -= 1
        f["answers"]["not_found"] += 1

    run.stand.after = {s: _rewritten(one_undecided) for s in pl.SEEDS}
    assert run.launch() == 0
    reading = run.last_reading()
    assert reading["undecided"] == [10, 80]
    assert reading["verdict"] == "composes (no counterexample found)"


def test_an_earlier_measurement_is_a_deviation_and_voids_nothing(run: Run) -> None:
    _probe(run.stand.made, FixtureMethod(), 0)
    assert run.launch() == 0
    reading = run.last_reading()
    assert reading["verdict"] == "composes (no counterexample found)"
    assert len(reading["deviations"]) == 1 and "is 2, not 1" in reading["deviations"][0]


# --------------------------------------------------------------------------- refused before seed 1


def _dirty(run: Run) -> None:
    (run.checkout.repo / "stray.txt").write_text("stray\n")


def _pin_moved(run: Run) -> None:
    run.checkout.commit({"uv.lock": b"another lock\n"}, "lock moved")


def _probe_entry(run: Run) -> None:
    (withheld_root(run.stand.made.store, "control") / ".probe-left").mkdir()


def _no_version(run: Run) -> None:
    run.registered = replace(
        run.registered, expected=replace(run.registered.expected, version="f" * 64)
    )


def _off_master(run: Run) -> None:
    _git(run.checkout.repo, "checkout", "-q", "-b", "side")
    run.checkout.commit({}, "a commit no master holds")


def _no_script(run: Run) -> None:
    run.registered = replace(run.registered, script="experiments/R-EV-01/another.py")


REFUSALS: dict[str, tuple[Callable[[Run], None], str]] = {
    "a Claude Code session": (
        lambda r: r.env.update(CLAUDECODE="1"),
        "inside_a_claude_code_session",
    ),
    "no terminal": (lambda r: setattr(r, "tty", False), "not_at_a_terminal"),
    "a statement not given": (
        lambda r: setattr(r, "answers", ("yes", "no")),
        "statements_not_given",
    ),
    "a checkout not clean": (_dirty, "checkout_not_clean"),
    "a pinned digest differs": (_pin_moved, "pins_differ"),
    "a .probe-* entry": (_probe_entry, "probe_entry_left"),
    "no entry of the version": (_no_version, "version_not_in_status"),
    "a run commit on no master ref": (_off_master, "not_a_run_commit"),
    "a run commit without the script": (_no_script, "not_a_run_commit"),
}


@pytest.mark.parametrize("case", sorted(REFUSALS))
def test_a_launch_is_refused_before_seed_1_and_starts_no_attempt(run: Run, case: str) -> None:
    make, reason = REFUSALS[case]
    make(run)
    assert run.launch() == 1
    assert run.stand.seeds() == [] and run.attempts() == [] and run.measurements() == 0
    (refused,) = run.refusals()
    assert refused["refused_because"] == reason and refused["ends_experiment"] is False
    assert refused["attempt"] == 1 and refused["at"].endswith("Z")
    assert run.said[0] == json.dumps({"refused_because": reason})
    assert "control.t" not in "\n".join(run.said)


def test_a_probe_entry_is_removed_unopened_and_the_launch_is_made_again(run: Run) -> None:
    _probe_entry(run)
    assert run.launch() == 1
    (withheld_root(run.stand.made.store, "control") / ".probe-left").rmdir()
    assert run.launch() == 0
    assert run.last_reading()["verdict"] == "composes (no counterexample found)"
    assert [r["refused_because"] for r in run.refusals()] == ["probe_entry_left"]


def test_a_status_entry_not_as_registered_ends_the_experiment(run: Run) -> None:
    good = run.registered
    run.registered = replace(good, expected=replace(good.expected, model="another-model"))
    assert run.launch() == 1
    (refused,) = run.refusals()
    assert refused["refused_because"] == "version_not_as_registered"
    assert refused["ends_experiment"] is True and refused["status"]["exit"] == 0
    run.registered = good
    assert run.launch() == 1
    assert run.refusals()[-1]["refused_because"] == "experiment_ended"
    assert run.stand.seeds() == []


def test_a_script_added_where_a_pin_differs_ends_the_experiment(tmp_path: Path) -> None:
    made = stand_in_store(tmp_path / "si")
    checkout = _checkout(tmp_path, adding={"uv.lock": b"moved with the script\n"})
    checkout.commit({"uv.lock": PINNED["uv.lock"]}, "lock put back")
    run = Run(checkout, Stand(made), _registered(checkout, _expected(made)), Clock(FREEZE_AT))
    assert run.launch() == 1
    (refused,) = run.refusals()
    assert refused["refused_because"] == "instrument_moved" and refused["ends_experiment"] is True


def test_no_first_attempt_after_the_limit(run: Run) -> None:
    run.clock = Clock(FREEZE_AT + pl.LIMIT + timedelta(seconds=1))
    assert run.launch() == 1
    (refused,) = run.refusals()
    assert refused["refused_because"] == "first_limit_passed" and refused["ends_experiment"]


def test_the_limit_is_read_again_right_before_seed_1(run: Run) -> None:
    run.clock = Clock(FREEZE_AT + pl.LIMIT - timedelta(seconds=30))
    assert run.launch() == 1
    assert run.refusals()[0]["refused_because"] == "first_limit_passed"
    assert run.stand.seeds() == []


def test_a_store_with_no_withheld_root_is_refused_and_nothing_written(
    run: Run, tmp_path: Path
) -> None:
    empty = tmp_path / "empty"
    empty.mkdir()
    assert run.launch("run", "--store", str(empty)) == 1
    assert run.said[0] == json.dumps({"refused_because": "not_a_store"})
    assert list(empty.iterdir()) == []


# ------------------------------------------------------------------------ void, and where it stops


def _refusal(word: str) -> Rewrite:
    return lambda _out, _code: (
        (json.dumps({"refused_because": word, "error": "x"}) + "\n").encode(),
        1,
    )


def _measure_outside(run: Run) -> Callable[[], None]:
    return lambda: _probe(run.stand.made, FixtureMethod(), 0) and None


VOID_LINES: dict[str, tuple[int, Rewrite | None, int]] = {
    "1 a refusal": (3, _refusal("probe_failed"), 1),
    "2 two lines": (2, lambda out, code: (out + out, code), 2),
    "2 not a result line": (2, lambda _out, code: (b"{}\n", code), 2),
    "2 a usage error": (2, lambda _out, _code: (b"", 2), 2),
    "2 a call killed": (2, lambda _out, _code: (b"", -2), 2),
    "3 the tier changed": (2, _rewritten(lambda line: line.update(tier_sha256="0" * 64)), 3),
    "4 another seed": (2, _rewritten(lambda line: line.update(seed=99)), 4),
    "4 another version": (2, _rewritten(lambda line: line.update(version="e" * 64)), 4),
    "5 another count of tasks": (
        2,
        _rewritten(lambda line: line["findings"].update(tasks=7)),
        5,
    ),
    "6 another method": (2, _rewritten(lambda line: line.update(method={"answers": "other"})), 6),
    "7 a broken sum": (
        2,
        _rewritten(lambda line: line["findings"]["answers"].update(asked=17)),
        7,
    ),
}


@pytest.mark.parametrize("case", sorted(VOID_LINES))
def test_a_void_line_stops_the_attempt_at_its_seed(run: Run, case: str) -> None:
    seed, rewrite, item = VOID_LINES[case]
    if rewrite is not None:
        run.stand.after[seed] = rewrite
    assert run.launch() == 0
    assert run.stand.seeds() == list(range(1, seed + 1))
    causes = run.last_reading()["causes"]
    assert [item, seed] in [c[:2] for c in causes]
    (attempt,) = run.attempts()
    assert attempt.events[-3]["event"] == "after" and attempt.events[-3]["probe_entries"] == 0
    reading = run.last_reading()
    assert reading["verdict"] == "void"
    assert reading["second_attempt_by"] == pl._utc(attempt.end() + pl.LIMIT)
    assert "§7.2 requires a second attempt" in "\n".join(run.said)


def test_a_probe_made_outside_the_launch_skips_the_count(run: Run) -> None:
    run.stand.before[2] = _measure_outside(run)
    assert run.launch() == 0
    assert run.stand.seeds() == [1, 2]
    assert [8, 2] in [c[:2] for c in run.last_reading()["causes"]]


def test_a_version_exposed_while_the_attempt_ran_voids_it(run: Run) -> None:
    def mark(out: bytes, code: int) -> tuple[bytes, int]:
        api("physgate.evaluation.tiers.exposure.mark_exposed")(
            run.stand.made.store, "control", run.stand.made.version, by="t", reason="a row"
        )
        return out, code

    run.stand.after[10] = mark
    assert run.launch() == 0
    assert run.stand.seeds() == list(range(1, 11))
    assert _items(run) == {9}


def test_a_probe_entry_left_after_the_last_seed_voids_it(run: Run) -> None:
    def leave(out: bytes, code: int) -> tuple[bytes, int]:
        (withheld_root(run.stand.made.store, "control") / ".probe-kept").mkdir()
        return out, code

    run.stand.after[10] = leave
    assert run.launch() == 0
    assert _items(run) == {10}


def test_a_pinned_file_changed_while_the_attempt_ran_stops_and_voids_it(run: Run) -> None:
    def change() -> None:
        (run.checkout.repo / "uv.lock").write_bytes(b"changed\n")

    run.stand.before[2] = change
    assert run.launch() == 0
    assert run.stand.seeds() == [1, 2]
    assert 13 in _items(run)
    reading = run.last_reading()
    assert reading["verdict"] == "void"


def test_an_interrupt_records_the_call_then_stops_cut_short(run: Run) -> None:
    run.stand.interrupt_at = 4
    run.stand.after[4] = lambda _out, _code: (b"", -2)
    assert run.launch() == 0
    assert run.stand.seeds() == [1, 2, 3, 4]
    (attempt,) = run.attempts()
    assert (attempt.folder / "seed-04.exit").read_text() == "-2\n"
    assert {2} <= _items(run)


def test_an_interrupt_after_a_good_line_is_cut_short(run: Run) -> None:
    run.stand.interrupt_at = 4
    assert run.launch() == 0
    assert run.stand.seeds() == [1, 2, 3, 4]
    assert _items(run) == {14}


def test_a_launch_stopped_mid_call_leaves_a_record_the_next_launch_reads_as_void(run: Run) -> None:
    run.stand.stop_at = 3
    with pytest.raises(KeyboardInterrupt):
        run.launch()
    run.stand.stop_at = None
    first = run.attempts()[0]
    assert [e["event"] for e in first.events][-2:] == ["seed_start", "after"]
    assert run.launch() == 0
    first, second = run.attempts()
    assert second.events[0]["attempt"] == 2
    judged = pl.judge_all([first], run.registered, run.registered.expected)[0]
    assert [2, 3] in [list(c[:2]) for c in judged.causes]
    assert run.last_reading()["verdict"] == "composes (no counterexample found)"


def test_a_launch_killed_outright_leaves_a_record_void_by_items_2_and_14(run: Run) -> None:
    run.stand.after[3] = _refusal("probe_failed")
    assert run.launch() == 0
    (attempt,) = run.attempts()
    record = attempt.folder / pl.RECORD
    kept = record.read_bytes().splitlines(keepends=True)
    starts = [i for i, raw in enumerate(kept) if json.loads(raw)["event"] == "seed_start"]
    record.write_bytes(b"".join(kept[: starts[-1] + 1]))  # as a kill after seed 3's start
    judged = pl.judge_all(run.attempts(), run.registered, run.registered.expected)[0]
    assert {2, 14} <= judged.items


def test_an_interrupt_during_the_last_seed_never_reads_composes(run: Run) -> None:
    run.stand.interrupt_at = 10
    assert run.launch() == 0
    assert run.stand.seeds() == list(range(1, 11))
    assert _items(run) == {14}
    assert run.last_reading()["verdict"] == "void"


def test_an_unreadable_status_after_the_last_seed_never_reads_composes(run: Run) -> None:
    run.stand.statuses = [None, (b"not a status line\n", 1)]
    assert run.launch() == 0
    assert run.stand.seeds() == list(range(1, 11))
    assert _items(run) == {14}
    assert run.last_reading()["verdict"] == "void"


def test_an_error_mid_attempt_is_recorded_by_its_type_and_the_after_checks_still_run(
    run: Run,
) -> None:
    run.stand.errors[3] = OSError(5, "a path of the store")
    assert run.launch() == 1
    (attempt,) = run.attempts()
    kinds = [e["event"] for e in attempt.events]
    assert kinds[-3:] == ["seed_start", "crash", "after"]
    assert attempt.events[-2]["type"] == "OSError"
    printed = "\n".join(run.said)
    assert "OSError" in printed and "a path of the store" not in printed
    assert run.said[-2] == json.dumps({"refused_because": "launch_error"})
    judged = pl.judge_all([attempt], run.registered, run.registered.expected)[0]
    assert [2, 3] in [list(c[:2]) for c in judged.causes]


@pytest.mark.parametrize(
    ("error", "reason"),
    [(OSError(5, "words"), "launch_error"), (KeyboardInterrupt(), "interrupted_before_seed_1")],
)
def test_an_error_or_interrupt_before_seed_1_is_a_refused_launch(
    run: Run, error: BaseException, reason: str
) -> None:
    run.stand.errors[0] = error
    assert run.launch() == 1
    assert run.attempts() == [] and run.stand.seeds() == []
    assert run.refusals()[-1]["refused_because"] == reason
    assert "words" not in "\n".join(run.said)


def test_seed_1_s_start_is_the_moment_the_limit_was_held_to(run: Run) -> None:
    assert run.launch() == 0
    (attempt,) = run.attempts()
    start = next(e for e in attempt.events if e["event"] == "seed_start")
    assert start["at"] == attempt.events[0]["at"]


# ------------------------------------------------------------------------------ the second attempt


def _void_first(run: Run) -> None:
    run.stand.after[3] = _refusal("probe_failed")
    assert run.launch() == 0
    run.stand.after.clear()
    run.stand.calls.clear()


def test_a_second_attempt_runs_every_seed_again_at_the_first_s_commit(run: Run) -> None:
    _void_first(run)
    assert run.launch() == 0
    assert run.stand.seeds() == list(range(1, 11))
    first, second = run.attempts()
    assert second.events[0]["attempt"] == 2
    assert second.events[0]["run_commit"] == first.events[0]["run_commit"]
    reading = run.last_reading()
    assert reading["verdict"] == "composes (no counterexample found)"
    assert run.launch() == 1
    assert run.refusals()[-1]["refused_because"] == "experiment_has_its_ending"


def test_a_second_attempt_is_refused_at_another_commit(run: Run) -> None:
    _void_first(run)
    run.checkout.commit({}, "a later commit")
    assert run.launch() == 1
    assert run.refusals()[-1]["refused_because"] == "not_the_first_attempt_s_commit"
    assert run.refusals()[-1]["attempt"] == 2


def test_a_second_attempt_is_refused_on_another_python(run: Run) -> None:
    _void_first(run)
    run.python = "3.12.10"
    assert run.launch() == 1
    assert run.refusals()[-1]["refused_because"] == "python_differs"


def test_no_second_attempt_after_its_limit(run: Run) -> None:
    _void_first(run)
    end = run.attempts()[0].end()
    run.clock = Clock(end + pl.LIMIT + timedelta(seconds=1))
    assert run.launch() == 1
    refused = run.refusals()[-1]
    assert refused["refused_because"] == "experiment_has_its_ending"
    assert "no second attempt started within" in refused["words"]


def test_a_repeated_seed_with_another_key_ends_with_no_verdict(run: Run) -> None:
    _void_first(run)
    run.stand.after[1] = _rewritten(lambda line: line["measurement"].update(key="a" * 64))
    assert run.launch() == 0
    assert run.stand.seeds() == [1]
    reading = run.last_reading()
    assert reading["verdict"] == "no verdict" and [12, 1] in [c[:2] for c in reading["causes"]]


def test_two_void_attempts_with_no_pass_end_with_no_verdict(run: Run) -> None:
    _void_first(run)
    run.stand.after[5] = _refusal("probe_failed")
    assert run.launch() == 0
    reading = run.last_reading()
    assert reading["verdict"] == "no verdict" and "two void attempts" in reading["why"]
    assert run.launch() == 1


def test_a_pass_on_a_valid_line_stands_in_a_void_attempt_and_no_second_runs(run: Run) -> None:
    run.stand.method = FixtureMethod(decides="first")
    run.stand.after[3] = _refusal("probe_failed")
    assert run.launch() == 0
    reading = run.last_reading()
    assert reading["verdict"] == "does not compose" and reading["seeds_with_a_pass"] == 2
    assert run.launch() == 1
    assert run.refusals()[-1]["refused_because"] == "experiment_has_its_ending"


@pytest.mark.parametrize("word", sorted(pl.UNPROBEABLE))
def test_a_version_that_cannot_be_probed_at_seed_1_ends_with_no_verdict(
    run: Run, word: str
) -> None:
    run.stand.after[1] = _refusal(word)
    assert run.launch() == 0
    reading = run.last_reading()
    assert reading["verdict"] == "no verdict" and reading["second_attempt_by"] is None
    assert run.launch() == 1


def test_an_unreadable_record_refuses_the_launch(run: Run) -> None:
    _void_first(run)
    record = run.attempts()[0].folder / pl.RECORD
    record.write_bytes(b"not an event\n" + record.read_bytes())
    assert run.launch() == 1
    assert run.refusals()[-1]["refused_because"] == "launch_record_unreadable"


# ----------------------------------------------------------------------------- the lines, practice


def test_the_lines_are_copied_only_once_there_is_an_ending(run: Run, tmp_path: Path) -> None:
    out = tmp_path / "probe-lines.jsonl"
    store = str(run.stand.made.store)
    assert run.launch("lines", "--store", store, "--out", str(out)) == 1
    assert not out.exists()
    assert run.launch() == 0
    assert run.launch("lines", "--store", store, "--out", str(out)) == 0
    (attempt,) = run.attempts()
    kept = b"".join((attempt.folder / f"seed-{s:02d}.stdout").read_bytes() for s in pl.SEEDS)
    assert out.read_bytes() == kept and len(out.read_bytes().splitlines()) == 10


def test_a_practice_launch_runs_on_its_own_store_and_writes_nothing_beneath_another(
    run: Run, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The stand-in store's own model and check source stand in for what tiers practice writes.
    real = run.stand.made
    monkeypatch.setattr(pl, "PRACTICE_MODEL", _expected(real).model)
    monkeypatch.setattr(pl, "PRACTICE_CHECK_SOURCE", _expected(real).check["source"])
    run.tempdir = tmp_path / "practice"
    run.tempdir.mkdir()

    built: dict[str, StandInStore] = {}

    class PracticeStand(Stand):
        def __call__(self, args: Any) -> tuple[bytes, int]:  # noqa: ANN401
            args = list(args)
            if args[:2] == ["tiers", "practice"]:
                out, code = super().__call__(args)
                built["store"] = StandInStore(Path(args[3]), _line(out)["version"], {}, (), ())
                self.made = built["store"]
                return out, code
            return super().__call__(args)

    run.stand = PracticeStand(real)
    assert run.launch("practice") == 0
    practice = built["store"]
    assert practice.store == (tmp_path / "practice" / "store").resolve()
    assert run.stand.seeds() == list(range(1, 11))
    record = withheld_root(practice.store, "control") / pl.FOLDER
    (attempt,) = pl.read_attempts(record)
    assert attempt.events[0]["mode"] == "practice"
    assert not (withheld_root(real.store, "control") / pl.FOLDER).exists()
    assert any("store built" in line for line in run.said)
    assert all(line.startswith("practice: ") for line in run.said)


def test_a_practice_line_that_is_no_practice_store_s_is_refused(run: Run) -> None:
    assert pl.practice_expected(b'{"version": "v", "practice": false}', run.registered) is None
    registered = pl.REGISTERED
    real = json.dumps(
        {
            "version": registered.expected.version,
            "practice": True,
            "held_out": {"count": 8, "sha256": "s"},
        }
    ).encode()
    assert pl.practice_expected(real, registered) is None


# -------------------------------------------------------------------------- the real world's parts


def test_an_interrupt_is_noted_and_never_raised_while_held() -> None:
    before = signal.getsignal(signal.SIGINT)
    with pl._holding_signals() as came:
        assert came() is False
        os.kill(os.getpid(), signal.SIGINT)
        assert came() is True
    assert signal.getsignal(signal.SIGINT) is before


def test_a_command_that_cannot_start_is_an_exit_of_its_own(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(pl, "PHYSGATE", (str(tmp_path / "no-such-command"),))
    assert pl._run_physgate(tmp_path)(["tiers", "status"]) == (b"", pl.ENVIRONMENT_FAILED)


def test_the_command_with_its_own_world_refuses_a_place_that_is_no_store(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert pl.main(["run", "--store", str(tmp_path)]) == 1
    printed = capsys.readouterr().out.splitlines()
    assert printed[0] == json.dumps({"refused_because": "not_a_store"})
    assert list(tmp_path.iterdir()) == []


def test_a_launch_after_the_ending_says_no_further_launch_is_allowed(run: Run) -> None:
    assert run.launch() == 0
    run.said.clear()
    assert run.launch() == 1
    assert "no further launch is allowed" in "\n".join(run.said)
    assert "launch again" not in "\n".join(run.said)


def test_a_pinned_file_absent_where_the_script_is_added_ends_the_experiment(
    tmp_path: Path,
) -> None:
    made = stand_in_store(tmp_path / "si")
    checkout = _checkout(tmp_path)
    _git(checkout.repo, "rm", "-q", "uv.lock")
    _git(checkout.repo, "commit", "-q", "--amend", "--no-edit", date=FREEZE_AT)
    checkout.commit(PINNED, "lock put back")
    run = Run(checkout, Stand(made), _registered(checkout, _expected(made)), Clock(FREEZE_AT))
    assert run.launch() == 1
    (refused,) = run.refusals()
    assert refused["refused_because"] == "instrument_moved" and refused["ends_experiment"] is True


def test_git_failing_where_the_script_is_added_is_a_refusal_to_retry(
    run: Run, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = pl.Launch.git

    def failing(self: Any, *args: str) -> tuple[str, int]:  # noqa: ANN401
        if args[:2] == ("cat-file", "-e"):
            return "", 128
        return real(self, *args)  # type: ignore[no-any-return]

    monkeypatch.setattr(pl.Launch, "git", failing)
    assert run.launch() == 1
    (refused,) = run.refusals()
    assert refused["refused_because"] == "git_unreadable" and refused["ends_experiment"] is False


def test_the_lines_copied_are_only_result_lines(run: Run, tmp_path: Path) -> None:
    run.stand.after[2] = lambda out, code: (out + out, code)
    assert run.launch() == 0
    run.stand.after.clear()
    assert run.launch() == 0
    out = tmp_path / "lines.jsonl"
    assert run.launch("lines", "--store", str(run.stand.made.store), "--out", str(out)) == 0
    copied = out.read_bytes().splitlines()
    assert len(copied) == 11 and all(pl.result_line(line) is not None for line in copied)


def test_launch_sh_logs_its_own_refusal_where_the_environment_is_missing(
    run: Run, tmp_path: Path
) -> None:
    place = tmp_path / "bare" / "experiments" / "R-EV-01"
    place.mkdir(parents=True)
    script = place / "launch.sh"
    script.write_bytes((EXPERIMENT / "launch.sh").read_bytes())
    done = subprocess.run(
        ["bash", str(script), "run", "--store", str(run.stand.made.store)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 1
    assert done.stdout.splitlines()[0] == json.dumps(
        {"refused_because": "evaluation_environment_missing"}
    )
    (refused,) = run.refusals()
    assert refused["refused_because"] == "evaluation_environment_missing"
    assert refused["ends_experiment"] is False and refused["at"].endswith("Z")
