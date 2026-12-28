"""R-ROLE-01's launch: its refusals, each cell's order, its stops, nothing shown before a report.

The launch calls the ``physgate`` commands as a person would; here a scripted stand-in answers
each with the line and exit status the command prints, and writes the files the command says it
wrote (each trial's one-entry set and sheet). No round, session or model runs. The rows hold the
launch to its stated order (each raw pair right after its harness trial, the pairs with no figure
last as one round over the cell), to its stops by name, to the audits before the report, to the
held-out cell's files lying beneath the withheld root, and to no outcome count reaching what it
prints or logs before the cell's report is written.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

LAUNCH_DIR = Path(__file__).resolve().parents[3] / "scripts" / "experiment" / "r_role_01"
if str(LAUNCH_DIR) not in sys.path:
    sys.path.insert(0, str(LAUNCH_DIR))

import designs as role_designs  # noqa: E402
import launch as role_launch  # noqa: E402

VERSION = "a" * 64
CHECK = "c" * 64
COMMIT = "d" * 40
START = datetime(2026, 12, 10, 18, 0, tzinfo=UTC)


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


@dataclass
class Stand:
    """The ``physgate`` commands and git, scripted: every call recorded, each answered."""

    root: Path
    store: Path
    #: Per harness place: the sheet's raw pair (``now`` or ``at_cell_end``), its class, its arm.
    places: dict[int, dict[str, Any]] = field(default_factory=dict)
    #: Exit statuses to answer, in turn, before the normal answer: per command name.
    first: dict[str, list[tuple[int, dict[str, Any]]]] = field(default_factory=dict)
    exits: dict[str, int] = field(default_factory=dict)
    pins: list[dict[str, Any]] = field(default_factory=list)
    owner_findings: int = 1
    head: str = COMMIT
    dirty: str = ""
    calls: list[list[str]] = field(default_factory=list)
    clock: list[datetime] = field(default_factory=lambda: [START])
    dropped: set[int] = field(default_factory=set)
    #: What ``tiers status`` says of the version, and the pins the harness round's record holds.
    status: dict[str, Any] = field(
        default_factory=lambda: {
            "role": "control",
            "version": VERSION,
            "state": "fresh",
            "because": [],
            "tiers": {"visible": {"sha256": "1" * 64}, "held_out": {"sha256": "2" * 64}},
        }
    )
    harness_pins: dict[str, Any] = field(default_factory=lambda: {"claude_version": "2.1.301"})
    arm_pins: dict[str, Any] | None = None
    #: Places whose run directory is named otherwise than by their place.
    misnamed: set[int] = field(default_factory=set)
    #: How far the clock moves at each reading; the shakedown's fill file once it has run.
    step: timedelta = timedelta(minutes=1)
    practice: Path | None = None
    #: Per place, the budget its run's opening line names (``None``: it names none).
    budgets: dict[int, int | None] = field(default_factory=dict)
    #: Per place, how far the clock jumps once its harness call has answered.
    jump: dict[int, timedelta] = field(default_factory=dict)
    #: Whether git finds the budget change an ancestor of the launch commit.
    ancestor: bool = True
    #: The parameter file's digest the round's line names, where it names one.
    params_digest: str | None = None

    def now(self) -> datetime:
        self.clock[0] += self.step
        return self.clock[0]

    def sleep(self, seconds: float) -> None:
        self.clock[0] += timedelta(seconds=seconds)

    def run(self, argv: Sequence[str]) -> tuple[int, str]:
        args = list(argv)
        if args[0] == "git":
            if "merge-base" in args:
                return (0 if self.ancestor else 1), ""
            return (0, self.head + "\n") if "rev-parse" in args else (0, self.dirty)
        args = args[1:]  # the stand-in's own name
        self.calls.append(args)
        name = " ".join(args[:2])
        if name in ("harness-round --store", "baseline run"):
            # The round makes its own output directory as it starts, as the commands do.
            made = Path(args[args.index("--out") + 1])
            made.mkdir(parents=True, exist_ok=True)
            (made / "round.json").write_text(json.dumps({"round": "round-1"}))
        queued = self.first.get(name)
        if queued:
            status, line = queued.pop(0)
            return status, json.dumps(line) + "\n"
        if name in self.exits:
            return self.exits[name], json.dumps({"refused_because": "scripted"}) + "\n"
        if name == "tiers launch-check" and "--also" in args:
            home = args[args.index("--also") + 1]
            lines = [f"finding: not_established: {home}"] * self.owner_findings
            return 1, "\n".join([*lines, json.dumps({"findings": self.owner_findings})]) + "\n"
        if name == "tiers status":
            return 0, json.dumps({"versions": [self.status]}) + "\n"
        if name.startswith("tiers"):
            return 0, json.dumps({"findings": 0}) + "\n"
        if name == "harness-round --store":
            return self._harness(args)
        if name == "baseline gather":
            out = Path(args[args.index("--out") + 1])
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(json.dumps({"gathered": args[args.index("--runs") + 1]}) + "\n")
            return 0, json.dumps({"status": "gathered"}) + "\n"
        if name == "per-role design":
            return self._design(args)
        if name == "per-role report":
            return self._report(args)
        if name == "baseline run":
            pins = self.pins.pop(0) if self.pins else {"model": "claude-opus-5-5"}
            counts = {"visible": {"passed": 1, "failed": 2, "flaky": 0, "excluded": 0}}
            return 0, json.dumps({"counts": counts, "pins": pins, "id": "r" * 16}) + "\n"
        return 0, json.dumps({"status": "ok"}) + "\n"

    def _design(self, args: list[str]) -> tuple[int, str]:
        out = Path(args[args.index("--out") + 1])
        tier = args[args.index("--tier") + 1]
        design = {
            "experiment": args[args.index("--experiment") + 1],
            "seed": int(args[args.index("--seed") + 1]),
            "suites": [
                {
                    "name": f"control_{tier}",
                    "label": f"{tier} cell",
                    "role": "control",
                    "tier": tier,
                    "tasks": [f"control.{tier}.{i}" for i in range(2)],
                    "arms": ["harness", "raw"],
                    "trials": int(args[args.index("--trials") + 1]),
                    "version": VERSION,
                }
            ],
        }
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(design, indent=1, sort_keys=True) + "\n")
        return 0, json.dumps({"sha256": _sha(out)}) + "\n"

    def _report(self, args: list[str]) -> tuple[int, str]:
        design = json.loads(Path(args[args.index("--design") + 1]).read_text())
        sections = [f"### {s['label']}\nrows of {s['name']}\n" for s in design["suites"]]
        Path(args[args.index("--out") + 1]).write_text("# report\n" + "".join(sections))
        return 0, "{}\n"

    def _harness(self, args: list[str]) -> tuple[int, str]:
        place = int(args[args.index("--only") + 1])
        if "--drop-ablation" in args:
            for p, how in self.places.items():
                if how.get("arm") == "ablation":
                    self.dropped.add(p)
        if place in self.dropped:
            return 1, json.dumps({"refused_because": "only_dropped"}) + "\n"
        tier = args[args.index("--tier") + 1]
        out = Path(args[args.index("--out") + 1])
        how = self.places.get(place, {})
        arm = how.get("arm", "harness")
        if tier == "visible":
            where = out / ("ablation.reviewers_off" if arm == "ablation" else "") / "trials"
        else:
            where = self.store / "control" / "withheld" / "harness" / "round-1" / "trials"
        where.mkdir(parents=True, exist_ok=True)
        runs = where / f"{place:04d}.runs.json"
        run_root = Path(os.path.realpath(args[args.index("--run-root") + 1]))
        name = f"{place}-0" if place in self.misnamed else f"{place:04d}-0"
        run_dir = run_root / "round-1" / name
        run_dir.mkdir(parents=True, exist_ok=True)
        budget = self.budgets.get(place, 5)
        opening = {"kind": "run_started"} if budget is None else {"repair_budget": budget}
        (run_dir / "events.jsonl").write_text(json.dumps(opening) + "\n")
        record = self.store / "control" / "withheld" / "harness" / "round-1"
        record.mkdir(parents=True, exist_ok=True)
        held: dict[str, Any] = {"pins": self.harness_pins}
        if "--ablation" in args:
            arm_pins = self.harness_pins if self.arm_pins is None else self.arm_pins
            held["arms"] = {"reviewers_off": {"pins": arm_pins}}
        (record / "round.json").write_text(json.dumps(held))
        run_dir.mkdir(parents=True, exist_ok=True)
        runs.write_text(
            json.dumps({"format": 1, "trials": [{"run_dir": str(run_dir), "trial": 0}]})
        )
        raw_pair = "never" if arm == "ablation" else how.get("raw_pair", "now")
        sheet = {
            "arm": arm,
            "index": place,
            "raw_pair": raw_pair,
            "class": how.get("class"),
            "excluded": "events: cut" if how.get("class") else None,
            "run_dir": str(run_dir),
            "runs": str(runs),
        }
        (where / f"{place:04d}.trial.json").write_text(json.dumps(sheet))
        trial: dict[str, Any] = {"arm": arm, "index": place, "runs": str(runs)}
        if tier == "visible":
            trial["raw_pair"] = raw_pair
        line = {
            "status": "trial_assembled",
            "round": "round-1",
            "tiers": {tier: {"trials": 9, "assembled": place + 1, "pass": 1, "fail": 1}},
            "arms": {"reviewers_off": {"pass": 0, "fail": 1, "dropped_places": []}},
            "trial": trial,
        }
        if self.params_digest != "absent":
            line["params_sha256"] = self.params_digest or _sha(self.root / "params.json")
        if place in self.jump:
            self.clock[0] += self.jump[place]
        return (3 if raw_pair == "at_cell_end" else 0), json.dumps(line) + "\n"

    def named(self, *head: str) -> list[list[str]]:
        return [c for c in self.calls if c[: len(head)] == list(head)]


@pytest.fixture
def rig(tmp_path: Path) -> tuple[Stand, Path]:
    store = tmp_path / "store"
    (store / "control").mkdir(parents=True)
    (store / "control" / f"{VERSION}.check.json").write_text(json.dumps({"sha256": CHECK}))
    checkout = tmp_path / "checkout"
    (checkout / "knowledge").mkdir(parents=True)
    rubric = checkout / "knowledge" / "rubric.md"
    rubric.write_text("the rubric\n")
    for name in ("params.json", "params.reviewers_off.json", "claude"):
        (tmp_path / name).write_text(name)
    (tmp_path / "base").mkdir(mode=0o700)
    fills = {
        "experiment": "R-ROLE-01",
        "commit": COMMIT,
        "store": str(store),
        "base": str(tmp_path / "base"),
        "run_root": str(tmp_path / "runs"),
        "target_from": str(tmp_path / "target"),
        "install": str(tmp_path / "install"),
        "prices": "2026-10-16",
        "version": VERSION,
        "check_sha256": CHECK,
        "visible_sha256": "1" * 64,
        "held_out_sha256": "2" * 64,
        "params": str(tmp_path / "params.json"),
        "params_sha256": _sha(tmp_path / "params.json"),
        "ablation_name": "reviewers_off",
        "ablation_params": str(tmp_path / "params.reviewers_off.json"),
        "ablation_params_sha256": _sha(tmp_path / "params.reviewers_off.json"),
        "binary": str(tmp_path / "claude"),
        "binary_sha256": _sha(tmp_path / "claude"),
        "digests": {"knowledge/rubric.md": _sha(rubric)},
        "owner_home": str(tmp_path / "owner"),
        "deadline": "2026-12-14T23:00:00Z",
        "min_free_bytes": 3 * 1024**3,
        "seed_base": 1,
        "order_seed": 1124,
        "bootstrap_seed": 20261124,
        "held_out_tasks": 3,
        "counted_held_out": 2,
        "visible_tasks": 2,
        "visible_trials": 1,
        "full_trials": 2,
        "short_trials": 1,
        "held_out_trials": 2,
        "rule_two": {"m_h": 0.5, "m_r": 0.05, "l_1": 50.0, "plan": "both"},
        "gap_allowed": False,
        "one_trial_rungs": True,
        "repair_budget": 5,
        "budget_change": "b" * 40,
        "may_not_start": True,
    }
    fills["held_out_trials"] = None
    fills["rule_two"] = None
    path = tmp_path / "fills.json"
    path.write_text(json.dumps(fills))
    practice = tmp_path / "practice.json"
    (tmp_path / "practice-base").mkdir(mode=0o700)
    practice.write_text(
        json.dumps(fills | {"shakedown": True, "base": str(tmp_path / "practice-base")})
    )
    stand = Stand(root=tmp_path, store=store, practice=practice)
    machine = _machine(stand, checkout)
    assert role_launch.main(["shakedown", "--fills", str(practice)], machine) == 0
    applied = role_launch.apply_rule_one(
        role_launch.load_fills(path), role_launch.load_fills(practice), machine, lambda _: None
    )
    _edit(path, held_out_trials=applied["held_out_trials"])
    _designs((stand, path))
    stand.calls.clear()
    return stand, path


#: The registered values, as the launch holds a real fill file to them.
REGISTERED = dict(role_launch.REGISTERED)


@pytest.fixture(autouse=True)
def _unregistered(monkeypatch: pytest.MonkeyPatch) -> None:
    """The rows' fill files name small counts and their own last run day: none is registered.

    Their bases lie in the row's own folder, which stands for the bases' registered parent.
    """
    monkeypatch.setattr(role_launch, "REGISTERED", {})
    monkeypatch.setattr(role_launch, "BASE_PARENT", None)


def _designs(rig: tuple[Stand, Path], *, again: bool = False) -> int:
    """The designs step, as the launch runs it before the first counted trial.

    ``again``: the rows that change a fill after it stand for another launch, so the designs
    (and the frozen fills beside them) are written again for it.
    """
    stand, fills = rig
    where = stand.store / "control" / "withheld" / "launch" / "designs"
    public = stand.root / "design.json"
    if again:
        import shutil

        shutil.rmtree(where, ignore_errors=True)
        public.unlink(missing_ok=True)
    machine = _machine(stand, stand.root / "checkout")
    argv = ["designs", "--fills", str(fills), "--public", str(public)]
    argv += ["--shakedown-fills", str(stand.practice)]
    return role_launch.main(argv, machine)


def _machine(stand: Stand, checkout: Path, **how: Any) -> role_launch.Machine:  # noqa: ANN401
    return role_launch.Machine(
        physgate=["physgate"],
        checkout=checkout,
        now=stand.now,
        sleep=stand.sleep,
        run=stand.run,
        heavy_jobs=how.get("heavy_jobs", list),
        free_bytes=how.get("free_bytes", lambda _p: 10 * 1024**3),
    )


def _main(
    rig: tuple[Stand, Path], command: str, capsys: pytest.CaptureFixture[str], **how: Any
) -> tuple[int, str]:
    stand, fills = rig
    argv = [command, "--fills", str(fills)]
    if command in ("held-out", "visible", "rule-two") and how.pop("shakedown", True):
        argv += ["--shakedown-fills", str(stand.practice)]
    code = role_launch.main(argv, _machine(stand, stand.root / "checkout", **how))
    return code, capsys.readouterr().out


def _ready(
    rig: tuple[Stand, Path],
    capsys: pytest.CaptureFixture[str],
    *,
    l_1: Callable[[role_launch.RuleTwo], float] | None = None,
    **changes: Any,
) -> datetime:
    """The held-out cell run, and the time rule's second application committed from its records.

    ``l_1`` gives the hours to leave the block (by the deadline), from the first reading. The
    stand's places and calls are as they were before. Returns the held-out cell's last raw end.
    """
    stand, fills = rig
    places, stand.places = stand.places, {}
    assert _main(rig, "held-out", capsys)[0] == 0
    if changes:
        _edit(fills, **changes)
    machine = _machine(stand, stand.root / "checkout")
    applied = role_launch.apply_rule_two(role_launch.load_fills(fills), machine, lambda _: None)
    deadline: datetime = role_launch.load_fills(fills).given("deadline")
    last = deadline - timedelta(hours=applied.l_1)
    if l_1 is not None:
        _edit(fills, deadline=(last + timedelta(hours=l_1(applied))).isoformat())
        applied = role_launch.apply_rule_two(role_launch.load_fills(fills), machine, lambda _: None)
    _edit(fills, rule_two=applied.model_dump())
    if changes or l_1 is not None:
        # The rows' changed fills stand for another launch: its designs are written for them.
        assert _designs(rig, again=True) == 0
    stand.calls.clear()
    stand.places = places
    capsys.readouterr()
    return last


def _refused(out: str) -> str:
    return str(json.loads(out.strip().splitlines()[-1])["refused_because"])


def _edit(fills: Path, **changes: Any) -> None:  # noqa: ANN401
    data = json.loads(fills.read_text())
    data.update(changes)
    fills.write_text(json.dumps(data))


def _never_shows_an_outcome(text: str) -> None:
    for name in ('"pass"', '"fail"', '"flaky"', '"passed"', '"failed"'):
        assert name not in text, f"{name} was printed or logged before a report"


# ----------------------------------------------------------------------------- pre-flight


def test_an_unfilled_fill_refuses_the_launch_naming_each_field_before_any_call(
    rig: tuple[Stand, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    stand, fills = rig
    _edit(fills, version=None, check_sha256=None)
    code, out = _main(rig, "check", capsys)
    assert code == 1 and _refused(out) == "unfilled"
    assert "version" in out and "check_sha256" in out
    assert stand.calls == []


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ({"head": "e" * 40}, "commit"),
        ({"dirty": "?? stray.txt\n"}, "unclean"),
        ({"check": "0" * 64}, "check_record"),
        ({"rubric": "another rubric\n"}, "digest"),
        ({"binary": "another build"}, "digest"),
        ({"free_bytes": 1}, "disk"),
        ({"heavy_jobs": ["pytest: 4242"]}, "heavy_job"),
        ({"values_check": 1}, "values_check"),
        ({"check_target": 1}, "check_target"),
        ({"owner_findings": 0}, "owner_home"),
        ({"owner_findings": 2}, "owner_home"),
    ],
)
def test_each_pre_flight_refusal_stops_the_launch_by_its_name(
    rig: tuple[Stand, Path],
    capsys: pytest.CaptureFixture[str],
    change: dict[str, Any],
    reason: str,
) -> None:
    stand, fills = rig
    how: dict[str, Any] = {}
    if "head" in change:
        stand.head = change["head"]
    if "dirty" in change:
        stand.dirty = change["dirty"]
    if "check" in change:
        _edit(fills, check_sha256=change["check"])
    if "rubric" in change:
        (stand.root / "checkout" / "knowledge" / "rubric.md").write_text(change["rubric"])
    if "binary" in change:
        (stand.root / "claude").write_text(change["binary"])
    if "free_bytes" in change:
        how["free_bytes"] = lambda _p: change["free_bytes"]
    if "heavy_jobs" in change:
        how["heavy_jobs"] = lambda: change["heavy_jobs"]
    if "values_check" in change:
        stand.exits["tiers values-check"] = 1
    if "check_target" in change:
        stand.exits["tiers check-target"] = 1
    if "owner_findings" in change:
        stand.owner_findings = change["owner_findings"]
    code, out = _main(rig, "held-out", capsys, **how)
    assert code == 1 and _refused(out) == reason, out
    assert stand.named("harness-round") == [], "a trial started past a pre-flight refusal"


def test_a_check_passes_every_refusal_keeps_every_output_and_starts_nothing(
    rig: tuple[Stand, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    stand, _fills = rig
    code, out = _main(rig, "check", capsys)
    assert code == 0, out
    assert out.strip().endswith("every check passed; nothing started")
    kept = sorted(p.name for p in (stand.root / "base" / "launch" / "checks").glob("*/*.out"))
    assert kept == ["check_target.out", "launch_check.out", "owner_home.out", "values_check.out"]
    assert stand.named("harness-round") == [] and stand.named("baseline") == []


# ----------------------------------------------------------------------------- the cells


def test_the_held_out_cell_runs_each_raw_pair_after_its_trial_and_the_deferred_last(
    rig: tuple[Stand, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    stand, _fills = rig
    stand.places = {1: {"raw_pair": "at_cell_end"}}
    code, out = _main(rig, "held-out", capsys)
    assert code == 0, out
    order = [
        ("harness", c[c.index("--only") + 1]) if c[0] == "harness-round" else (c[0], c[1])
        for c in stand.calls
        if c[0] in ("harness-round", "baseline", "per-role")
    ]
    assert order == [
        ("harness", "0"),
        ("baseline", "run"),
        ("harness", "1"),
        ("harness", "2"),
        ("baseline", "run"),
        ("harness", "3"),
        ("baseline", "run"),
        ("baseline", "run"),  # the deferred pair, last, as one round over the cell
        ("baseline", "audit"),
        ("baseline", "audit"),
        ("baseline", "audit"),
        ("baseline", "audit"),
        ("baseline", "audit"),
        ("baseline", "gather"),
        ("per-role", "report"),  # on the design the designs step wrote, never one made here
    ]
    harness = stand.named("harness-round")
    assert "--resume" not in harness[0] and all("--resume" in c for c in harness[1:])
    deferred = stand.named("baseline", "run")[-1]
    assert "--cell" in deferred, "the deferred pairs were not capped by the cell's rule"
    entries = json.loads(Path(deferred[deferred.index("--runs") + 1]).read_text())["trials"]
    assert len(entries) == 1
    # Everything of the held-out cell lies beneath the withheld root; nothing is said of it.
    withheld = stand.store / "control" / "withheld" / "launch" / "held_out"
    assert (withheld / "ledger.jsonl").exists()
    for c in stand.named("per-role"):
        assert c[c.index("--out") + 1].startswith(str(withheld))
    assert not (stand.root / "base" / "launch" / "held_out").exists()
    _never_shows_an_outcome(out)
    _never_shows_an_outcome((withheld / "ledger.jsonl").read_text())


def test_a_wait_for_the_usage_limit_sleeps_until_its_instant_and_takes_the_same_place_again(
    rig: tuple[Stand, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    stand, _fills = rig
    after = (START + timedelta(hours=3)).isoformat()
    stand.first["harness-round --store"] = [(75, {"waiting": {"resume_after": after}})]
    code, out = _main(rig, "held-out", capsys)
    assert code == 0, out
    places = [c[c.index("--only") + 1] for c in stand.named("harness-round")]
    assert places[:2] == ["0", "0"]
    assert "--limit-reset" not in " ".join(" ".join(c) for c in stand.calls)
    assert stand.clock[0] > START + timedelta(hours=3)


def test_a_wait_for_a_person_stops_the_launch_and_the_next_start_goes_on_from_its_ledger(
    rig: tuple[Stand, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    stand, _fills = rig
    stand.first["baseline run"] = [(77, {"waiting": {"why": "credential_refused"}})]
    code, out = _main(rig, "held-out", capsys)
    assert code == 77 and _refused(out) == "waiting_for_a_person"
    code, out = _main(rig, "held-out", capsys)
    assert code == 0, out
    raw = stand.named("baseline", "run")
    assert "--resume" not in raw[0] and "--resume" in raw[1], "the raw round was not resumed"
    places = [c[c.index("--only") + 1] for c in stand.named("harness-round")]
    assert places.count("0") == 1, "an assembled place was taken on again"


def test_an_exclusion_of_the_exposure_class_stops_the_round_at_once(
    rig: tuple[Stand, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    stand, _fills = rig
    stand.places = {0: {"class": "exposure"}}
    code, out = _main(rig, "held-out", capsys)
    assert code == 1 and _refused(out) == "exposure"
    assert stand.named("baseline") == [], "a raw trial ran after an exposure"


@pytest.mark.parametrize("stop", ["move", "withheld_halt", "pair", "trial_not_kept"])
def test_a_raw_round_s_stop_stops_the_launch_by_its_name_and_a_settled_one_is_resumed(
    rig: tuple[Stand, Path], capsys: pytest.CaptureFixture[str], stop: str
) -> None:
    stand, _fills = rig
    stand.first["baseline run"] = [(1, {"refused_because": stop})]
    code, out = _main(rig, "held-out", capsys)
    assert code == 1 and _refused(out) == stop
    if stop == "move":
        code, out = _main(rig, "held-out", capsys)
        assert code == 0, out
        second = stand.named("baseline", "run")[1]
        assert "--resume" in second, "a stop the round's resume settles was not resumed"


def test_a_raw_round_whose_pins_differ_from_the_first_round_s_stops_the_launch(
    rig: tuple[Stand, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    stand, _fills = rig
    stand.pins = [{"model": "claude-opus-5-5"}, {"model": "another"}]
    code, out = _main(rig, "held-out", capsys)
    assert code == 1 and _refused(out) == "pins_differ"


def test_no_report_is_written_where_an_audit_does_not_exit_zero(
    rig: tuple[Stand, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    stand, _fills = rig
    stand.exits["baseline audit"] = 1
    code, out = _main(rig, "held-out", capsys)
    assert code == 0
    assert "no report: the record audit did not exit 0" in out
    assert stand.named("baseline", "gather") == [] and stand.named("per-role") == []


def test_a_cell_the_gatherer_refuses_has_no_verdict_with_its_stops_named(
    rig: tuple[Stand, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    stand, _fills = rig
    stand.exits["baseline gather"] = 1
    code, out = _main(rig, "held-out", capsys)
    assert code == 0
    assert "no verdict: the cell was not gathered (scripted)" in out
    assert stand.named("per-role") == []


def test_the_visible_block_mixes_the_arm_in_pairs_no_raw_trial_with_it_and_audits_it_apart(
    rig: tuple[Stand, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    stand, _fills = rig
    _ready(rig, capsys)
    stand.places = {1: {"arm": "ablation"}, 2: {"arm": "ablation"}}
    code, out = _main(rig, "visible", capsys)
    assert code == 0, out
    harness = stand.named("harness-round")
    assert all("--ablation" in c and "reviewers_off" in c for c in harness)
    assert len(stand.named("baseline", "run")) == 2, "an ablation trial was given a raw pair"
    audits = stand.named("baseline", "audit")
    assert any("--ablation" in c for c in audits), "the arm was not audited as a cell of its own"
    _never_shows_an_outcome(out)
    ledger = stand.root / "base" / "launch" / "visible" / "ledger.jsonl"
    _never_shows_an_outcome(ledger.read_text())


def test_the_cut_inside_the_block_drops_the_arm_once_and_says_the_words_on_every_later_call(
    rig: tuple[Stand, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    stand, fills = rig
    _ready(rig, capsys)
    stand.places = {1: {"arm": "ablation"}, 2: {"arm": "ablation"}}
    rule = role_launch.load_fills(fills).given("rule_two")
    # The clock stands where the block's remaining trials no longer fit before the deadline.
    deadline = role_launch.load_fills(fills).given("deadline")
    stand.clock[0] = deadline - timedelta(hours=(4 * rule.m_h + 2 * rule.m_r) / 2)
    stand.step = timedelta(0)
    code, out = _main(rig, "visible", capsys)
    assert code == 0, out
    harness = stand.named("harness-round")
    assert all("--drop-ablation" in c for c in harness), "a call after the drop left its words out"
    assert {c[c.index("--dropped-by") + 1] for c in harness} == {"launch_script"}
    assert "the ablation arm's remaining places are dropped" in out
    assert len(stand.named("baseline", "run")) == 2


def test_the_visible_block_does_not_run_where_the_time_rule_left_it_no_hours(
    rig: tuple[Stand, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    stand, fills = rig
    _ready(rig, capsys, l_1=lambda _rule: 0.0001)
    assert role_launch.load_fills(fills).given("rule_two").plan == "nothing"
    code, out = _main(rig, "visible", capsys)
    assert code == 0 and "does not run" in out, out
    assert stand.named("harness-round") == []


def test_no_trial_starts_after_the_last_run_day(
    rig: tuple[Stand, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    stand, fills = rig
    # The deadline stays where the first application still gives the committed trials; the clock
    # stands past it.
    machine = _machine(stand, stand.root / "checkout")
    shake = role_launch.load_fills(stand.practice or fills)
    applied = role_launch.apply_rule_one(
        role_launch.load_fills(fills), shake, machine, lambda _: None
    )
    deadline = role_launch.load_fills(fills).given("deadline")
    stand.clock[0] = deadline + timedelta(minutes=1)
    assert applied["held_out_trials"] == role_launch.load_fills(fills).held_out_trials
    code, out = _main(rig, "held-out", capsys)
    assert code == 1 and _refused(out) == "last_run_day"
    assert stand.named("harness-round") == []


def test_the_shakedown_runs_both_rounds_on_the_practice_version_and_applies_the_first_rule(
    rig: tuple[Stand, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    stand, fills = rig
    # A practice store of its own, as a shakedown's is: the version's check record and nothing run.
    practice_store = stand.root / "practice-store"
    (practice_store / "control").mkdir(parents=True)
    check = stand.store / "control" / f"{VERSION}.check.json"
    (practice_store / "control" / check.name).write_bytes(check.read_bytes())
    (stand.root / "practice-base-2").mkdir(mode=0o700)
    _edit(
        fills,
        shakedown=True,
        store=str(practice_store),
        base=str(stand.root / "practice-base-2"),
        held_out_trials=None,
        rule_two=None,
    )
    stand.store = practice_store
    stand.places = {1: {"arm": "ablation"}}
    code, out = _main(rig, "shakedown", capsys)
    assert code == 0, out
    harness = stand.named("harness-round")
    assert all("--shakedown" in c for c in [*harness, *stand.named("baseline", "run")])
    # Found by the rehearsal: a shakedown's audits refused its practice version unless told.
    audits = stand.named("baseline", "audit")
    assert audits and all("--shakedown" in c for c in audits)
    # And its reports, which refused the practice version's records unless told (the rehearsal).
    reports = stand.named("per-role", "report")
    assert reports and all("--shakedown" in c for c in reports)
    tiers = [c[c.index("--tier") + 1] for c in harness]
    assert tiers == ["held_out", "held_out", "visible", "visible"]
    visible = [c for c in harness if "visible" in c]
    assert all("--ablation" in c and c[c.index("--tasks") + 1] == "1" for c in visible)
    # Its visible design names the one task its round ran, so its report can be written.
    designs = [c for c in stand.named("per-role", "design") if "visible" in c]
    assert designs and all(c[c.index("--tasks") + 1] == "1" for c in designs)
    # A count of tasks is taken only beside the order seed the round was given.
    (seed,) = {c[c.index("--order-seed") + 1] for c in visible}
    assert all("--order-seed" in c and c[c.index("--order-seed") + 1] == seed for c in designs)
    applied = json.loads(out.strip().splitlines()[-1])
    assert applied["rule"] == "one" and applied["held_out_trials"] in (1, 2)
    assert set(applied) == {"rule", "t_h", "t_r", "l_0", "held_out_trials"}


def test_the_shakedown_is_refused_on_a_counted_fill_file(
    rig: tuple[Stand, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    stand, _fills = rig
    code, out = _main(rig, "shakedown", capsys)
    assert code == 1 and _refused(out) == "not_a_shakedown"
    assert stand.named("harness-round") == []


def test_the_second_application_reads_the_held_out_cell_s_own_hours(
    rig: tuple[Stand, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    stand, fills = rig
    assert _main(rig, "held-out", capsys)[0] == 0
    code, out = _main(rig, "rule-two", capsys, shakedown=False)
    assert code == 0, out
    applied = json.loads(out.strip().splitlines()[-1])
    assert applied["plan"] in ("both", "both_one", "visible_one", "nothing")
    assert applied["m_h"] > 0 and applied["m_r"] > 0


def test_a_typed_time_rule_the_records_do_not_give_is_refused(
    rig: tuple[Stand, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    stand, fills = rig
    committed = role_launch.load_fills(fills).held_out_trials
    _edit(fills, held_out_trials=1 if committed == 2 else 2)
    code, out = _main(rig, "held-out", capsys)
    assert code == 1 and _refused(out) == "time_rule_differs"
    assert stand.named("harness-round") == []
    _edit(fills, held_out_trials=committed)
    _ready(rig, capsys)
    rule = role_launch.load_fills(fills).given("rule_two")
    for typed in (
        rule.model_copy(update={"plan": "visible_one"}),
        rule.model_copy(update={"m_h": rule.m_h * 2}),
    ):
        if typed == rule:
            continue
        _edit(fills, rule_two=typed.model_dump())
        code, out = _main(rig, "visible", capsys)
        assert code == 1 and _refused(out) == "time_rule_differs", out
    assert stand.named("harness-round") == []


def test_the_held_out_cell_needs_the_shakedown_s_records_and_the_probe_s_verdict(
    rig: tuple[Stand, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    stand, fills = rig
    code, out = _main(rig, "held-out", capsys, shakedown=False)
    assert code == 1 and _refused(out) == "unfilled"
    _edit(fills, gap_allowed=None)
    code, out = _main(rig, "held-out", capsys)
    assert code == 1 and _refused(out) == "unfilled" and "gap_allowed" in out
    assert stand.named("harness-round") == []


# ------------------------------------------------------------------------- the time rule


def test_the_first_application_keeps_the_full_trials_only_where_they_fit() -> None:
    assert role_launch.rule_one(0.5, 0.05, 11.55, counted=7, full=3, short=2) == 3
    assert role_launch.rule_one(0.5, 0.05, 11.54, counted=7, full=3, short=2) == 2
    # Where even two trials cannot fit the cell does not start, unless that case is struck.
    assert role_launch.rule_one(0.5, 0.05, 7.69, counted=7, full=3, short=2) == 0
    assert (
        role_launch.rule_one(0.5, 0.05, 7.69, counted=7, full=3, short=2, may_not_start=False) == 2
    )


def test_a_held_out_cell_set_to_no_trials_does_not_start_and_says_why(
    rig: tuple[Stand, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    stand, fills = rig
    machine = _machine(stand, stand.root / "checkout")
    shake = role_launch.load_fills(stand.practice or fills)
    applied = role_launch.apply_rule_one(
        role_launch.load_fills(fills), shake, machine, lambda _: None
    )
    # The last run day an hour after the shakedown's last session: not even two trials fit.
    deadline = role_launch.load_fills(fills).given("deadline")
    last = deadline - timedelta(hours=applied["l_0"])
    _edit(fills, deadline=(last + timedelta(minutes=1)).isoformat(), held_out_trials=0)
    code, out = _main(rig, "held-out", capsys)
    assert code == 0 and "no verdict: the cell could not fit after the shakedown" in out, out
    assert stand.named("harness-round") == []


def test_the_second_application_takes_the_first_rung_that_fits() -> None:
    def rung(l_1: float, **how: bool) -> str:
        return role_launch.rule_two(0.5, 0.05, l_1, places=16, ablation_places=16, **how)

    # a: 16 (M_H + M_R) + 16 M_H = 16.8; b: half of it, 8.4; c: 8 (M_H + M_R) = 4.4; d.
    assert rung(16.8) == "both"
    assert rung(16.79) == "both_one" and rung(8.4) == "both_one"
    assert rung(8.39) == "visible_one" and rung(4.4) == "visible_one"
    assert rung(4.39) == "nothing"
    # The earlier ladder, where the one-trial rungs are struck: a, the cell alone at 2, d.
    assert rung(16.79, one_trial_rungs=False) == "visible"
    assert rung(8.79, one_trial_rungs=False) == "nothing"


@pytest.mark.parametrize("plan", ["both_one", "visible_one"])
def test_a_one_trial_rung_runs_the_block_at_one_trial_on_its_own_design(
    rig: tuple[Stand, Path], capsys: pytest.CaptureFixture[str], plan: str
) -> None:
    stand, fills = rig
    _edit(fills, visible_trials=2)
    assert _designs(rig, again=True) == 0

    def hours(rule: role_launch.RuleTwo) -> float:
        places = 2 * 2
        rung_a = places * (rule.m_h + rule.m_r) + places * rule.m_h
        rung_c = places * (rule.m_h + rule.m_r) / 2
        return 0.75 * rung_a if plan == "both_one" else (rung_c + rung_a / 2) / 2

    last = _ready(rig, capsys, l_1=hours)
    assert role_launch.load_fills(fills).given("rule_two").plan == plan
    stand.clock[0], stand.step = last, timedelta(0)
    stand.places = {1: {"arm": "ablation"}} if plan == "both_one" else {}
    code, out = _main(rig, "visible", capsys)
    assert code == 0, out
    harness = stand.named("harness-round")
    assert {c[c.index("--trials") + 1] for c in harness} == {"1"}
    assert all(("--ablation" in c) == (plan == "both_one") for c in harness)
    assert "the visible design at one trial: recorded digest" in out
    reports = stand.named("per-role", "report")
    assert reports and reports[-1][reports[-1].index("--design") + 1].endswith("visible.1.json")


def test_the_cut_fires_only_once_the_remaining_trials_no_longer_fit() -> None:
    assert not role_launch.cut_inside_the_block(4, 2, m_h=1.0, m_r=0.5, hours_left=5.0)
    assert role_launch.cut_inside_the_block(4, 2, m_h=1.0, m_r=0.5, hours_left=4.99)


def test_working_hours_leave_out_a_halt_held_open_and_elapsed_hours_keep_every_wait(
    tmp_path: Path,
) -> None:
    def at(h: int, m: int) -> datetime:
        return datetime(2026, 12, 10, h, m, tzinfo=UTC)

    events = tmp_path / "events.jsonl"
    lines = [
        {"kind": "run_started", "ts": "2026-12-10T10:00:00Z"},
        {"kind": "halted", "ts": "2026-12-10T10:30:00Z"},
        {"kind": "resumed", "ts": "2026-12-10T11:00:00Z"},
        {"kind": "merged", "ts": "2026-12-10T11:10:00Z"},
    ]
    events.write_text("\n".join(json.dumps(x) for x in lines) + "\n")
    halts = role_launch.halt_spans(events)
    assert halts == [role_launch.Span(at(10, 30), at(11, 0))]
    # The halt lies between the two calls (the wait after the first): outside both, it is not
    # taken off again.
    calls = [role_launch.Span(at(10, 0), at(10, 30)), role_launch.Span(at(11, 0), at(11, 10))]
    assert role_launch.working_hours(calls, halts) == pytest.approx(40 / 60)
    assert role_launch.elapsed_hours(calls) == pytest.approx(70 / 60)
    # A halt held open inside one call (its run waited within it): only that part is left out.
    inside = [role_launch.Span(at(10, 0), at(11, 10))]
    assert role_launch.working_hours(inside, halts) == pytest.approx(40 / 60)
    # A halt that reaches past a call's end is taken off only where it overlaps the call.
    short = [role_launch.Span(at(10, 0), at(10, 40))]
    assert role_launch.working_hours(short, halts) == pytest.approx(30 / 60)


# ------------------------------------------------------------------------- what is shown


def test_the_outcome_counts_are_taken_out_by_name_and_nothing_else() -> None:
    line: dict[str, Any] = {
        "tiers": {"visible": {"pass": 3, "fail": 1, "flaky": 0, "unscored": 1, "excluded": 0}},
        "arms": {"reviewers_off": {"pass": 1, "fail": 0, "flaky": 0, "dropped": 2}},
        "counts": {"held_out": {"passed": 2, "failed": 1, "flaky": 0, "unscored": 0}},
        "round": "r",
    }
    shown = role_launch.strip_outcomes(line)
    assert shown == {
        "tiers": {"visible": {"unscored": 1, "excluded": 0}},
        "arms": {"reviewers_off": {"dropped": 2}},
        "counts": {"held_out": {"unscored": 0}},
        "round": "r",
    }
    assert line["tiers"]["visible"]["pass"] == 3, "the line read was changed"


def test_the_halt_reader_says_the_kind_and_cause_alone(tmp_path: Path) -> None:
    lines = [
        {"kind": "decomposed", "ts": "t", "plan": "a plan nobody may read"},
        {"kind": "halted", "ts": "t", "reason": "incident", "detail": "withheld_file_unsure: x/y"},
    ]
    (tmp_path / "events.jsonl").write_text("\n".join(json.dumps(x) for x in lines) + "\n")
    assert role_launch.halt_of(tmp_path) == {"kind": "incident", "cause": "withheld_file_unsure"}
    assert role_launch.halt_of(tmp_path / "gone")["kind"] == "unreadable"


def test_the_shell_door_runs_the_launch_and_refuses_an_unfilled_file(tmp_path: Path) -> None:
    fills = tmp_path / "fills.json"
    fills.write_text(json.dumps({"experiment": "R-ROLE-01"}))
    done = subprocess.run(
        ["bash", str(LAUNCH_DIR / "launch.sh"), "check", "--fills", str(fills)],
        capture_output=True,
        text=True,
        check=False,
        env={"RROLE_PYTHON": sys.executable, "PATH": "/usr/bin:/bin"},
        timeout=120,
    )
    assert done.returncode == 1, done.stderr
    assert json.loads(done.stdout.strip().splitlines()[-1])["refused_because"] == "unfilled"


# ----------------------------------------------------------------------------- the designs


def test_the_designs_are_written_once_beneath_the_withheld_root_and_published_by_digest_alone(
    rig: tuple[Stand, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    stand, fills = rig
    public = stand.root / "design.json"
    assert _designs(rig, again=True) == 0
    where = stand.store / "control" / "withheld" / "launch" / "designs"
    assert sorted(p.name for p in where.iterdir()) == [
        "fills.json",
        "full.json",
        "primary.json",
        "value",
        "visible.json",
    ]
    value = (where / "value").read_bytes()
    assert len(value) == 32
    record = json.loads(public.read_text())
    for name in ("primary", "visible", "full"):
        data = (where / f"{name}.json").read_bytes()
        assert record["digests"][name] == hashlib.sha256(value + data).hexdigest()
    printed = capsys.readouterr().out + public.read_text()
    assert "control.held_out" not in printed and "control.visible" not in printed
    assert record["counts"]["held_out_trials"] == 2 and record["check_sha256"] == CHECK
    full = json.loads((where / "full.json").read_text())
    assert [s["tier"] for s in full["suites"]] == ["held_out", "visible"]
    again = _designs(rig)
    assert again == 1, "the designs were written a second time, with a second value"


def test_the_full_design_composes_only_two_one_suite_designs_of_one_experiment() -> None:
    def one(tier: str, seed: int = 1) -> bytes:
        suite = {
            "name": f"control_{tier}",
            "label": tier,
            "role": "control",
            "tier": tier,
            "tasks": [f"t.{tier}"],
            "arms": ["harness", "raw"],
            "trials": 1,
        }
        return json.dumps({"experiment": "x", "seed": seed, "suites": [suite]}).encode()

    composed = json.loads(role_designs.compose_full(one("held_out"), one("visible")))
    assert [s["tier"] for s in composed["suites"]] == ["held_out", "visible"]
    with pytest.raises(role_designs.DesignsError, match="another experiment or seed"):
        role_designs.compose_full(one("held_out"), one("visible", seed=2))
    with pytest.raises(role_designs.DesignsError, match="one suite"):
        role_designs.compose_full(one("visible"), one("visible"))


def test_the_full_design_is_rendered_only_where_a_gap_may_be_and_its_held_out_rows_checked(
    rig: tuple[Stand, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    stand, fills = rig
    _edit(fills, gap_allowed=True)
    assert _designs(rig, again=True) == 0
    _ready(rig, capsys)
    code, out = _main(rig, "visible", capsys)
    assert code == 0, out
    assert "its held-out rows equal the primary's" in out
    reports = stand.named("per-role", "report")
    assert any("full.json" in " ".join(c) for c in reports)


def test_no_full_design_is_rendered_where_the_probe_allows_no_gap(
    rig: tuple[Stand, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    stand, fills = rig
    _edit(fills, gap_allowed=False)
    _ready(rig, capsys)
    code, out = _main(rig, "visible", capsys)
    assert code == 0 and "no gap" in out
    assert not any("full.json" in " ".join(c) for c in stand.named("per-role", "report"))


def test_held_out_rows_that_differ_are_an_instrument_defect() -> None:
    primary = "# r\n### held out cell\nrow A\n### visible cell\nrow B\n"
    full = "# r\n### held out cell\nrow A\n### visible cell\nrow C\n"
    assert role_designs.same_held_out_rows(primary, full, "held out cell")
    assert not role_designs.same_held_out_rows(
        primary, full.replace("row A", "row Z"), "held out cell"
    )


def test_the_held_out_cell_launches_with_the_arm_s_fields_unfilled(
    rig: tuple[Stand, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    stand, fills = rig
    _edit(fills, ablation_name=None, ablation_params=None, ablation_params_sha256=None)
    assert _designs(rig, again=True) == 0
    assert _main(rig, "held-out", capsys)[0] == 0
    code, out = _main(rig, "visible", capsys)
    assert code == 1 and _refused(out) == "unfilled" and "ablation_params" in out


def test_a_first_call_refused_before_its_round_exists_is_started_fresh_again(
    rig: tuple[Stand, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    stand, fills = rig
    refused = [False]

    def refuse_once_before_making(argv: Sequence[str]) -> tuple[int, str]:
        if list(argv[1:3]) == ["harness-round", "--store"] and not refused[0]:
            refused[0] = True
            stand.calls.append(list(argv[1:]))
            return 1, json.dumps({"refused_because": "scripted"}) + "\n"
        return stand.run(argv)

    machine = _machine(stand, stand.root / "checkout")
    machine.run = refuse_once_before_making
    argv = ["held-out", "--fills", str(fills), "--shakedown-fills", str(stand.practice)]
    assert role_launch.main(argv, machine) == 1
    assert role_launch.main(argv, machine) == 0
    first, second = stand.named("harness-round")[:2]
    assert "--resume" not in first and "--resume" not in second
    assert "--resume" in stand.named("harness-round")[2]


# ------------------------------------------------------------- pins, version and run names


def test_harness_pins_that_differ_between_cells_stop_the_launch_before_the_report(
    rig: tuple[Stand, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    stand, _fills = rig
    _ready(rig, capsys)
    stand.harness_pins = {"claude_version": "2.1.322"}
    code, out = _main(rig, "visible", capsys)
    assert code == 1 and _refused(out) == "pins_differ"
    assert not stand.named("baseline", "audit")


@pytest.mark.parametrize("pins", [{"claude_version": "differs"}, "arm"])
def test_a_round_whose_runs_or_arm_share_no_pin_set_stops_the_launch(
    rig: tuple[Stand, Path], capsys: pytest.CaptureFixture[str], pins: Any
) -> None:
    stand, _fills = rig
    if pins == "arm":
        _ready(rig, capsys)
        stand.places = {1: {"arm": "ablation"}}
        stand.arm_pins = {"claude_version": "another"}
        command = "visible"
    else:
        stand.harness_pins = pins
        command = "held-out"
    code, out = _main(rig, command, capsys)
    assert code == 1 and _refused(out) == "pins_differ"


def test_raw_pins_are_held_to_the_first_counted_round_s_across_cells(
    rig: tuple[Stand, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    stand, _fills = rig
    _ready(rig, capsys)
    stand.pins = [{"model": "another"}]
    code, out = _main(rig, "visible", capsys)
    assert code == 1 and _refused(out) == "pins_differ"


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ({"because": ["exposed"], "state": "stale"}, "exposure"),
        ({"because": ["exposed_unchecked"], "state": "stale"}, "exposure"),
        ({"state": "refused", "because": ["manifest"]}, "version_refused"),
        (
            {"tiers": {"visible": {"sha256": "1" * 64}, "held_out": {"sha256": "9" * 64}}},
            "tier_digest",
        ),
        ({"version": "b" * 64}, "version_unknown"),
    ],
)
def test_the_version_is_held_to_its_digests_and_never_run_exposed(
    rig: tuple[Stand, Path],
    capsys: pytest.CaptureFixture[str],
    change: dict[str, Any],
    reason: str,
) -> None:
    stand, _fills = rig
    stand.status.update(change)
    code, out = _main(rig, "held-out", capsys)
    assert code == 1 and _refused(out) == reason
    assert stand.named("harness-round") == []


def test_a_version_stale_for_another_reason_is_a_deviation_said_and_not_a_stop(
    rig: tuple[Stand, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    stand, _fills = rig
    stand.status.update(state="stale", because=["brief_changed"])
    code, out = _main(rig, "held-out", capsys)
    assert code == 0 and "deviation: the version reads stale for brief_changed" in out


def test_the_check_record_is_read_again_before_the_report(
    rig: tuple[Stand, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    stand, fills = rig
    check = stand.store / "control" / f"{VERSION}.check.json"
    original = stand.run
    raw = [0]

    def forge_after_the_last_raw(argv: Sequence[str]) -> tuple[int, str]:
        done = original(argv)
        if list(argv[1:3]) == ["baseline", "run"]:
            raw[0] += 1
            if raw[0] == 4:  # the cell's last raw pair: every trial has run, no report yet
                check.write_text(json.dumps({"sha256": "0" * 64}))
        return done

    machine = _machine(stand, stand.root / "checkout")
    machine.run = forge_after_the_last_raw
    argv = ["held-out", "--fills", str(fills), "--shakedown-fills", str(stand.practice)]
    assert role_launch.main(argv, machine) == 1
    assert _refused(capsys.readouterr().out) == "check_record"
    assert raw[0] == 4 and stand.named("per-role") == [] and stand.named("baseline", "audit") == []


def test_a_run_directory_not_named_by_its_place_stops_the_launch(
    rig: tuple[Stand, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    stand, _fills = rig
    stand.misnamed = {0}
    code, out = _main(rig, "held-out", capsys)
    assert code == 1 and _refused(out) == "run_dir_name"
    assert stand.named("baseline", "run") == []


def test_the_held_out_tier_is_counted_once_through_its_vector_after_its_report(
    rig: tuple[Stand, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    stand, fills = rig
    _edit(fills, gap_allowed=True)
    assert _designs(rig, again=True) == 0
    assert _main(rig, "held-out", capsys)[0] == 0
    vectors = stand.named("gaps", "vector")
    assert len(vectors) == 1
    names = [c[:2] for c in stand.calls]
    assert names.index(["gaps", "vector"]) > names.index(["per-role", "report"])
    assert vectors[0][vectors[0].index("--tier") + 1] == "held_out"


def test_no_vector_is_written_where_the_probe_s_verdict_allows_no_gap(
    rig: tuple[Stand, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    stand, fills = rig
    _edit(fills, gap_allowed=False)
    code, out = _main(rig, "held-out", capsys)
    assert code == 0 and "the gap vector was not run" in out
    assert stand.named("gaps", "vector") == []
    ledger = stand.store / "control" / "withheld" / "launch" / "held_out" / "ledger.jsonl"
    assert '"kind": "no_vector"' in ledger.read_text()


def test_where_the_held_out_cell_did_not_run_rule_two_reads_the_shakedown_s_larger_hours(
    rig: tuple[Stand, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    stand, fills = rig
    practice = stand.practice
    assert practice is not None
    machine = _machine(stand, stand.root / "checkout")
    argv = ["rule-two", "--fills", str(fills), "--shakedown-fills", str(practice)]
    assert role_launch.main(argv, machine) == 0
    applied = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    held = role_launch._launch(
        role_launch.load_fills(practice),
        machine,
        role_launch.Cell("shakedown_held_out", "held_out", 1, 2),
        print,
    )
    hours = role_launch.trial_hours(held)
    assert applied["m_h"] == max(e for _, e, _ in hours["harness"])
    assert applied["m_r"] == max(e for _, e, _ in hours["raw"])
    argv = ["rule-two", "--fills", str(fills), "--shakedown-fills", str(fills)]
    assert role_launch.main(argv, machine) == 1


def test_a_run_whose_opening_line_names_another_budget_is_said_a_conditions_defect(
    rig: tuple[Stand, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    stand, _fills = rig
    stand.budgets = {1: None, 2: 3}
    code, out = _main(rig, "held-out", capsys)
    assert code == 0, out
    assert "place 1: conditions defect: the run's opening line names budget 3, not 5" in out
    assert "place 2: conditions defect" in out and "place 0: conditions defect" not in out


def test_free_disk_is_read_where_the_base_will_be_before_the_first_command_makes_it(
    tmp_path: Path,
) -> None:
    # Found by the rehearsal: a fresh launch's base does not exist before its first command, and
    # reading the disk there raised instead of reading the folder it will be made in.
    base = tmp_path / "not" / "yet" / "base"
    assert role_launch.free_bytes(base) > 0
    assert not base.exists()


# --------------------------------------------------- the review of 14c95d6e, and the rehearsal


def _ledger(stand: Stand, cell: str = "held_out") -> list[dict[str, Any]]:
    path = stand.store / "control" / "withheld" / "launch" / cell / "ledger.jsonl"
    return [json.loads(x) for x in path.read_text().splitlines() if x.strip()]


def test_a_base_the_launch_check_walks_is_refused_before_anything_runs(
    rig: tuple[Stand, Path], capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    # Found by the rehearsal: a base in the operator's home holds the shakedown's records, which
    # the next start's launch check finds as run material, so the counted cell never starts.
    stand, fills = rig
    home = stand.root / "home"
    (home / "base").mkdir(parents=True)
    monkeypatch.setenv("HOME", str(home))
    _edit(fills, base=str(home / "base"))
    code, out = _main(rig, "check", capsys)
    assert code == 1 and _refused(out) == "base_walked", out
    assert stand.named("tiers", "launch-check") == []


def test_a_fill_file_is_held_to_the_registered_values(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(role_launch, "REGISTERED", REGISTERED)
    path = tmp_path / "fills.json"
    path.write_text(json.dumps({"experiment": "R-ROLE-01", "seed_base": 2}))
    with pytest.raises(role_launch.LaunchError) as refused:
        role_launch.load_fills(path)
    assert refused.value.reason == "not_registered" and "seed_base" in str(refused.value)
    path.write_text(json.dumps({"experiment": "R-ROLE-01"}))
    fills = role_launch.load_fills(path)
    assert (fills.full_trials, fills.short_trials, fills.visible_trials) == (3, 2, 2)
    assert (fills.seed_base, fills.order_seed, fills.bootstrap_seed) == (1, 1124, 20261124)
    assert (fills.held_out_tasks, fills.visible_tasks) == (8, 8)
    assert fills.min_free_bytes == 3 * 1024**3
    assert fills.deadline == datetime(2026, 12, 14, 23, 0, tzinfo=UTC)
    path.write_text(json.dumps({"experiment": "R-ROLE-01", "deadline": "2026-12-15T23:00:00Z"}))
    with pytest.raises(role_launch.LaunchError):
        role_launch.load_fills(path)


@pytest.mark.parametrize(
    "change",
    [
        {"deadline": "2026-12-20T23:00:00Z"},
        {"one_trial_rungs": False},
        {"may_not_start": False},
        {"gap_allowed": True},
        {"order_seed": 7},
        {"counted_held_out": 1},
    ],
)
def test_a_fill_changed_after_the_designs_refuses_every_counted_cell(
    rig: tuple[Stand, Path], capsys: pytest.CaptureFixture[str], change: dict[str, Any]
) -> None:
    stand, fills = rig
    _edit(fills, **change)
    code, out = _main(rig, "held-out", capsys)
    assert code == 1 and _refused(out) == "fills_changed", out
    assert stand.named("harness-round") == []


def test_the_held_out_trials_and_the_second_application_are_each_set_once(
    rig: tuple[Stand, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    stand, fills = rig
    _ready(rig, capsys)
    assert _main(rig, "visible", capsys)[0] == 0
    f = role_launch.load_fills(fills)
    rule = f.given("rule_two")
    # Held here alone, apart from the time rule computed again (which would refuse it first).
    with pytest.raises(role_launch.LaunchError) as refused:
        role_launch.hold_to_the_designs(
            f.model_copy(update={"rule_two": rule.model_copy(update={"plan": "nothing"})})
        )
    assert refused.value.reason == "fills_changed"
    with pytest.raises(role_launch.LaunchError) as refused:
        role_launch.hold_to_the_designs(f.model_copy(update={"held_out_trials": 1}))
    assert refused.value.reason == "fills_changed"
    role_launch.hold_to_the_designs(f)


def test_the_arm_s_fields_filled_after_the_designs_are_set_once(
    rig: tuple[Stand, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    # A launch whose held-out cell started without the arm fills the arm's fields before the
    # visible block: that is no change to a frozen fill, but it is set once.
    stand, fills = rig
    arm = {k: json.loads(fills.read_text())[k] for k in role_launch.ARM_FIELDS}
    _edit(fills, **dict.fromkeys(role_launch.ARM_FIELDS))
    assert _designs(rig, again=True) == 0
    assert _main(rig, "held-out", capsys)[0] == 0
    _edit(fills, **arm)
    f = role_launch.load_fills(fills)
    role_launch.hold_to_the_designs(f)
    with pytest.raises(role_launch.LaunchError) as refused:
        role_launch.hold_to_the_designs(f.model_copy(update={"ablation_name": "another"}))
    assert refused.value.reason == "fills_changed"


@pytest.mark.parametrize("name", ["gap_allowed", "one_trial_rungs", "may_not_start", "params"])
def test_the_designs_are_refused_while_a_fill_they_freeze_is_unfilled(
    rig: tuple[Stand, Path], name: str
) -> None:
    # Filled after the designs, it would differ from the frozen digest and hold every counted
    # cell for good: so the designs wait for it.
    stand, fills = rig
    _edit(fills, **{name: None})
    assert _designs(rig, again=True) == 1
    assert not (stand.store / "control" / "withheld" / "launch" / "designs").exists()


def test_a_counted_cell_does_not_start_without_its_designs(
    rig: tuple[Stand, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    stand, _fills = rig
    import shutil

    shutil.rmtree(stand.store / "control" / "withheld" / "launch" / "designs")
    code, out = _main(rig, "held-out", capsys)
    assert code == 1 and _refused(out) == "no_designs", out
    assert stand.named("harness-round") == []


def test_a_report_never_writes_a_design_it_lacks(
    rig: tuple[Stand, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    stand, _fills = rig
    (stand.store / "control" / "withheld" / "launch" / "designs" / "primary.json").unlink()
    code, out = _main(rig, "held-out", capsys)
    assert code == 0 and "no report: the primary design is missing" in out, out
    assert stand.named("per-role", "design") == [] and stand.named("per-role", "report") == []


def test_the_held_out_raw_rounds_write_outside_the_base_in_a_place_only_their_owner_reads(
    rig: tuple[Stand, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    stand, fills = rig
    assert _main(rig, "held-out", capsys)[0] == 0
    base = Path(json.loads(fills.read_text())["base"])
    outs = [Path(c[c.index("--out") + 1]) for c in stand.named("baseline", "run")]
    assert outs
    for out in outs:
        assert not out.is_relative_to(base) and not out.is_relative_to(stand.store)
        assert (out.parent.stat().st_mode & 0o777) == 0o700


def test_the_raw_pair_of_a_trial_started_before_the_last_run_day_runs_after_it(
    rig: tuple[Stand, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    stand, fills = rig
    deadline = role_launch.load_fills(fills).given("deadline")
    stand.jump = {0: deadline - stand.clock[0] + timedelta(minutes=5)}
    code, out = _main(rig, "held-out", capsys)
    assert code == 1 and _refused(out) == "last_run_day", out
    assert [c[c.index("--only") + 1] for c in stand.named("harness-round")] == ["0"]
    assert len(stand.named("baseline", "run")) == 1, "the started trial's raw pair did not run"


def test_the_deferred_round_runs_after_the_last_run_day(
    rig: tuple[Stand, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    stand, fills = rig
    deadline = role_launch.load_fills(fills).given("deadline")
    stand.places = {3: {"raw_pair": "at_cell_end"}}
    stand.jump = {3: deadline - stand.clock[0] + timedelta(minutes=5)}
    code, out = _main(rig, "held-out", capsys)
    assert code == 0, out
    assert "--cell" in stand.named("baseline", "run")[-1]


def test_a_trial_waiting_for_the_usage_limit_past_the_last_run_day_goes_on(
    rig: tuple[Stand, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    stand, fills = rig
    deadline = role_launch.load_fills(fills).given("deadline")
    after = (deadline + timedelta(hours=1)).isoformat()
    stand.first["harness-round --store"] = [(75, {"waiting": {"resume_after": after}})]
    code, out = _main(rig, "held-out", capsys)
    assert code == 1 and _refused(out) == "last_run_day", out
    # The waiting trial is taken on again, and only the next place is refused.
    assert [c[c.index("--only") + 1] for c in stand.named("harness-round")] == ["0", "0"]


def test_the_deferred_round_s_excluded_entry_runs_once_more_audited_and_ended_after_it(
    rig: tuple[Stand, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    stand, _fills = rig
    stand.places = {1: {"raw_pair": "at_cell_end"}}
    plain = {"counts": {"held_out": {"excluded": 0}}, "pins": {"model": "claude-opus-5-5"}}
    excluded = {"counts": {"held_out": {"excluded": 1}}, "pins": {"model": "claude-opus-5-5"}}
    wait = {"waiting": {"resume_after": (START + timedelta(hours=2)).isoformat()}}
    stand.first["baseline run"] = [(0, plain)] * 3 + [(0, excluded), (75, wait), (0, plain)]
    code, out = _main(rig, "held-out", capsys)
    assert code == 0, out
    runs = stand.named("baseline", "run")
    once = [c for c in runs if "--rerun-of" in c]
    assert len(once) == 2, "the deferred round's excluded entry was not run once more"
    assert all("--cell" in c for c in once) and "--resume" in once[1]
    outs = {c[c.index("--out") + 1] for c in once}
    audited = {c[c.index("--out") + 1] for c in stand.named("baseline", "audit") if "--out" in c}
    assert outs <= audited, "the once-more round was not audited"
    lines = _ledger(stand)
    kinds = [(x["kind"], x.get("what")) for x in lines]
    last_once = max(i for i, k in enumerate(kinds) if k == ("call", "raw_once_more"))
    ended = [i for i, x in enumerate(lines) if x["kind"] == "raw_ended" and x["place"] == -1]
    assert ended and ended[0] > last_once


def test_the_shakedown_s_ablation_trial_s_end_bounds_the_hours_left(
    rig: tuple[Stand, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    stand, fills = rig
    practice_store = stand.root / "practice-store"
    (practice_store / "control").mkdir(parents=True)
    check = stand.store / "control" / f"{VERSION}.check.json"
    (practice_store / "control" / check.name).write_bytes(check.read_bytes())
    (stand.root / "practice-base-2").mkdir(mode=0o700)
    _edit(
        fills,
        shakedown=True,
        store=str(practice_store),
        base=str(stand.root / "practice-base-2"),
        held_out_trials=None,
        rule_two=None,
    )
    stand.store = practice_store
    # The visible round's last place is the arm's: its end is the shakedown's last session's.
    stand.places = {1: {"arm": "ablation"}}
    code, out = _main(rig, "shakedown", capsys)
    assert code == 0, out
    applied = json.loads(out.strip().splitlines()[-1])
    path = Path(json.loads(fills.read_text())["base"]) / "launch" / "shakedown_visible"
    lines = [json.loads(x) for x in (path / "ledger.jsonl").read_text().splitlines()]
    arm_end = max(
        datetime.fromisoformat(x["end"])
        for x in lines
        if x["kind"] == "call" and x["what"] == "harness" and x["place"] == 1
    )
    deadline = role_launch.load_fills(fills).given("deadline")
    assert applied["l_0"] == pytest.approx(role_launch.hours_until(deadline, arm_end))


def test_the_halt_reader_prints_fixed_words_never_a_detail(tmp_path: Path) -> None:
    lines = [
        {"kind": "halted", "ts": "t", "reason": "incident", "detail": "control.t03 leaked: x/y"},
    ]
    (tmp_path / "events.jsonl").write_text("\n".join(json.dumps(x) for x in lines) + "\n")
    said = role_launch.halt_of(tmp_path)
    assert said == {"kind": "incident", "cause": "other"}
    lines = [{"kind": "halted", "ts": "t", "reason": "made up", "detail": "held_out_read: a/b"}]
    (tmp_path / "events.jsonl").write_text(json.dumps(lines[0]) + "\n")
    assert role_launch.halt_of(tmp_path) == {"kind": "other", "cause": "held_out_read"}


def test_the_reader_after_a_withheld_halt_says_yes_or_no_and_the_root_s_kind_alone(
    rig: tuple[Stand, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    stand, fills = rig
    place = stand.root / "trial-place"
    state = place / "session" / "state"
    state.mkdir(parents=True)
    log = state / "hooks.log.jsonl"
    tier = stand.store / "control" / VERSION / "held_out" / "control.t03" / "task.json"

    def reads(*paths: str) -> dict[str, Any]:
        log.write_text(json.dumps({"hook": "sentinel", "decision": "withheld", "paths": paths}))
        machine = _machine(stand, stand.root / "checkout")
        argv = ["withheld", "--fills", str(fills), "--place", str(place)]
        assert role_launch.main(argv, machine) == 0
        out = capsys.readouterr().out
        assert "control.t03" not in out and str(stand.root) not in out
        said: dict[str, Any] = json.loads(out.strip().splitlines()[-1])
        return said

    assert reads(f"{tier}: has a second name") == {
        "beneath_held_out_root": "yes",
        "root_kind": "held_out",
    }
    assert reads("held-out entry 0a1b2c3d4e5f: changed")["root_kind"] == "held-out"
    assert reads(f"{stand.root}/elsewhere.txt: has a second name") == {
        "beneath_held_out_root": "no",
        "root_kind": "none",
    }
    log.unlink()
    machine = _machine(stand, stand.root / "checkout")
    assert (
        role_launch.main(["withheld", "--fills", str(fills), "--place", str(place)], machine) == 0
    )
    said = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert said == {"beneath_held_out_root": "yes", "root_kind": "not_established"}


def test_the_repair_budget_is_derived_by_the_ancestry_test_and_a_differing_fill_refused(
    rig: tuple[Stand, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    stand, fills = rig
    stand.ancestor = False
    code, out = _main(rig, "check", capsys)
    assert code == 1 and _refused(out) == "repair_budget_differs", out
    stand.ancestor = True
    _edit(fills, budget_change="unmerged")
    code, out = _main(rig, "check", capsys)
    assert code == 1 and _refused(out) == "repair_budget_differs", out


def test_each_run_whose_budget_differs_is_written_to_the_ledger(
    rig: tuple[Stand, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    stand, _fills = rig
    stand.budgets = {1: None}
    assert _main(rig, "held-out", capsys)[0] == 0
    defects = [x for x in _ledger(stand) if x["kind"] == "conditions_defect"]
    assert [(x["place"], x["budget"]) for x in defects] == [(1, 3)]


@pytest.mark.parametrize("digest", ["f" * 64, "absent"])
def test_a_round_that_ran_from_another_parameter_file_stops_the_launch(
    rig: tuple[Stand, Path], capsys: pytest.CaptureFixture[str], digest: str
) -> None:
    stand, _fills = rig
    stand.params_digest = digest
    code, out = _main(rig, "held-out", capsys)
    assert code == 1 and _refused(out) == "params_differ", out


def test_at_no_held_out_trials_the_designs_hold_the_visible_one_and_a_refusal_leaves_none(
    rig: tuple[Stand, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    stand, fills = rig
    # The last run day a minute after the shakedown's last session: rule one gives no trials.
    machine = _machine(stand, stand.root / "checkout")
    shake = role_launch.load_fills(stand.practice or fills)
    applied = role_launch.apply_rule_one(
        role_launch.load_fills(fills), shake, machine, lambda _: None
    )
    deadline = role_launch.load_fills(fills).given("deadline")
    last = deadline - timedelta(hours=applied["l_0"])
    _edit(fills, deadline=(last + timedelta(minutes=1)).isoformat())
    _edit(fills, held_out_trials=0)
    where = stand.store / "control" / "withheld" / "launch" / "designs"
    stand.exits["per-role design"] = 1
    assert _designs(rig, again=True) == 1
    assert not where.exists(), "a refused design left a designs place behind"
    del stand.exits["per-role design"]
    assert _designs(rig) == 0
    assert sorted(p.name for p in where.iterdir()) == ["fills.json", "value", "visible.json"]
    tiers = [c[c.index("--tier") + 1] for c in stand.named("per-role", "design")]
    assert "held_out" not in tiers


def test_the_deferred_round_s_span_is_shared_among_its_entries(
    rig: tuple[Stand, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    stand, fills = rig
    stand.places = {1: {"raw_pair": "at_cell_end"}, 3: {"raw_pair": "at_cell_end"}}
    assert _main(rig, "held-out", capsys)[0] == 0
    f = role_launch.load_fills(fills)
    held = role_launch._launch(
        f,
        _machine(stand, stand.root / "checkout"),
        role_launch.Cell("held_out", "held_out", 2, 4),
        print,
    )
    lines = held.ledger.lines
    span = [x for x in lines if x["kind"] == "call" and x["what"] == "raw" and x["place"] == -1]
    whole = (
        sum(
            (datetime.fromisoformat(x["end"]) - datetime.fromisoformat(x["start"])).total_seconds()
            for x in span
        )
        / 3600
    )
    raw = role_launch.trial_hours(held)["raw"]
    assert len(raw) == 4
    shared = [w for w, _, _ in raw if w == pytest.approx(whole / 2)]
    assert len(shared) == 2


def test_a_printed_line_whose_tiers_are_a_list_is_shown_as_it_is() -> None:
    # Found by the rehearsal: ``per-role design`` prints its tiers as a list, and taking the
    # outcome counts out of it raised in the shakedown's report.
    line = {"tiers": ["held_out"], "arms": ["harness", "raw"], "counts": ["x"], "sha256": "s"}
    assert role_launch.strip_outcomes(line) == line


def test_held_out_rows_are_the_same_whether_their_section_ends_the_report_or_not() -> None:
    # Found by the rehearsal: the real report puts a blank line between sections, so the held-out
    # section followed by the visible one carried one more newline than the same section at the
    # primary report's end, and equal rows were said to be an instrument defect.
    rows = "### held out cell\n| harness | 1 |\n\n- a note.\n"
    primary = "# report\n" + rows
    full = "# report\n" + rows + "\n### visible cell\n| harness | 2 |\n"
    assert role_designs.same_held_out_rows(primary, full, "held out cell")
    assert not role_designs.same_held_out_rows(
        primary, full.replace("| 1 |", "| 9 |"), "held out cell"
    )


def test_a_base_lies_directly_in_the_registered_parent_and_is_its_owner_s_alone(
    rig: tuple[Stand, Path], capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    # The base is /Users/Shared/physgate-rounds/<round>: outside the round account's home and
    # /var/tmp, not in the store or a run root, mode 700, the round account's own. A stand-in
    # parent here, held as the launch holds the registered one.
    assert Path("/Users/Shared/physgate-rounds") == role_launch.REGISTERED_BASE_PARENT
    stand, fills = rig
    parent = stand.root / "rounds"
    monkeypatch.setattr(role_launch, "BASE_PARENT", parent)
    (parent / "r1").mkdir(parents=True, mode=0o700)
    _edit(fills, base=str(parent / "r1"))
    assert _main(rig, "check", capsys)[0] == 0
    for elsewhere in (stand.root / "base", parent / "r1" / "deeper"):
        elsewhere.mkdir(exist_ok=True, mode=0o700)
        _edit(fills, base=str(elsewhere))
        code, out = _main(rig, "check", capsys)
        assert code == 1 and _refused(out) == "base_walked", out
    (parent / "r2").mkdir(mode=0o755)
    _edit(fills, base=str(parent / "r2"))
    code, out = _main(rig, "check", capsys)
    assert code == 1 and _refused(out) == "base_not_private", out


def test_the_designs_freeze_only_the_held_out_trials_the_time_rule_gives(
    rig: tuple[Stand, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    # Rule one gives the fixture's trials; 0 typed in their place would freeze a cell that does
    # not start, and the primary would be lost for good. Refused before anything is written.
    stand, fills = rig
    assert role_launch.load_fills(fills).held_out_trials == 2
    _edit(fills, held_out_trials=0)
    where = stand.store / "control" / "withheld" / "launch" / "designs"
    assert _designs(rig, again=True) == 1
    assert _refused(capsys.readouterr().out) == "time_rule_differs"
    assert not where.exists() and not (stand.root / "design.json").exists()
    # Without the shakedown's records the rule cannot be computed again: refused too.
    machine = _machine(stand, stand.root / "checkout")
    argv = ["designs", "--fills", str(fills), "--public", str(stand.root / "design.json")]
    assert role_launch.main(argv, machine) == 1
    assert not where.exists()


def test_the_visible_block_at_no_held_out_trials_holds_them_to_the_time_rule(
    rig: tuple[Stand, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    stand, fills = rig
    _edit(fills, held_out_trials=0)
    machine = _machine(stand, stand.root / "checkout")
    shake = role_launch.load_fills(stand.practice or fills)
    # The second application as its fallback gives it, so rule one alone can refuse the 0.
    rule = role_launch.apply_rule_two(role_launch.load_fills(fills), machine, print, shake)
    _edit(fills, rule_two=rule.model_dump())
    capsys.readouterr()
    code, out = _main(rig, "visible", capsys)
    assert code == 1 and _refused(out) == "time_rule_differs", out
    assert "held-out trials" in out
    assert stand.named("harness-round") == []
