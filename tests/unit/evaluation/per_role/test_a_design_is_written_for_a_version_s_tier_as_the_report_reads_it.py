"""``per-role design`` writes the design the report requires for one tier of a store's version.

One suite, ``<role>_<tier>``, as a round's trial records name it: the tier's every task a
harness round runs, by id in the order of their ids' digests, the arms, trials, seed and the
experiment's words given, the version named. The report then reads it with the version's check
record and every trial the design registers. A protected tier's design is written beneath the
role's withheld root and refused anywhere else before the version is read, as a protected cell's
gathered records are; a practice version's only for a shakedown; an existing file never. What it
prints is counts and the design's digest: no task of a protected tier reaches its output.
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pytest
from report_fixtures import trials

from physgate.cli import main
from physgate.evaluation import harness_round
from physgate.evaluation.harness_round import version_tasks
from physgate.evaluation.per_role.report import parse_design
from physgate.evaluation.tiers.store import withheld_root
from physgate.evaluation.tiers.task import id_digest

BASELINE_TESTS = Path(__file__).resolve().parents[1] / "baseline"
if str(BASELINE_TESTS) not in sys.path:
    sys.path.insert(0, str(BASELINE_TESTS))

from baseline_fixtures import StandInStore, stand_in_store  # noqa: E402

EXPERIMENT = "a shakedown on a practice store (never a result)"
SEED = 20261124
#: A count of tasks follows these: the count is taken only beside the round's order seed.
CUT = ("--shakedown", "--order-seed", "1124", "--tasks")


@pytest.fixture(scope="module")
def practice(tmp_path_factory: pytest.TempPathFactory) -> StandInStore:
    return stand_in_store(tmp_path_factory.mktemp("practice"), practice=True)


@pytest.fixture(scope="module")
def marked(tmp_path_factory: pytest.TempPathFactory) -> StandInStore:
    return stand_in_store(tmp_path_factory.mktemp("marked"), marked=True)


def _design(made: StandInStore, tier: str, out: Path, *extra: str, trials_: int = 2) -> int:
    argv = ["per-role", "design", "--store", str(made.store), "--role", "control"]
    argv += ["--version", made.version, "--tier", tier, "--trials", str(trials_)]
    argv += ["--seed", str(SEED), "--experiment", EXPERIMENT, "--out", str(out), *extra]
    return main(argv)


def _said(capsys: pytest.CaptureFixture[str]) -> tuple[dict[str, Any], str]:
    printed = capsys.readouterr()
    lines = printed.out.strip().splitlines()
    assert len(lines) == 1
    return json.loads(lines[0]), printed.out + printed.err


def _beneath(made: StandInStore, name: str) -> Path:
    return withheld_root(made.store, "control") / "designs" / name


def _expected(made: StandInStore, tier: str, trials_: int, label: str) -> bytes:
    """The design a shakedown wrote by hand before the command, byte for byte as it wrote it."""
    tasks = sorted(made.tasks[tier], key=lambda t: id_digest(t.id))
    design = {
        "experiment": EXPERIMENT,
        "seed": SEED,
        "suites": [
            {
                "name": f"control_{tier}",
                "label": label,
                "role": "control",
                "tier": tier,
                "tasks": [t.id for t in tasks],
                "arms": ["harness", "raw"],
                "trials": trials_,
                "version": made.version,
            }
        ],
    }
    return (json.dumps(design, indent=1, sort_keys=True) + "\n").encode("utf-8")


@pytest.mark.parametrize("tier", ["held_out", "visible"])
def test_a_practice_tier_s_design_is_the_one_the_round_wrote_by_hand(
    tmp_path: Path, practice: StandInStore, tier: str, capsys: pytest.CaptureFixture[str]
) -> None:
    out = _beneath(practice, f"{tmp_path.name}-{tier}.json")
    code = _design(practice, tier, out, "--shakedown", trials_=3)
    said, printed = _said(capsys)
    assert code == 0
    data = out.read_bytes()
    assert data == _expected(practice, tier, 3, f"practice {tier} cell")
    assert said == {
        "suite": f"control_{tier}",
        "tasks": 8,
        "arms": ["harness", "raw"],
        "trials": 3,
        "design_sha256": hashlib.sha256(data).hexdigest(),
    }
    assert out.stat().st_mode & 0o077 == 0


def test_the_report_reads_a_held_out_design_with_its_check_record_and_every_trial(
    tmp_path: Path, practice: StandInStore, capsys: pytest.CaptureFixture[str]
) -> None:
    out = _beneath(practice, f"{tmp_path.name}.json")
    assert _design(practice, "held_out", out, "--shakedown") == 0
    capsys.readouterr()
    spec = json.loads(out.read_bytes())
    parse_design(out.read_bytes())
    records = tmp_path / "trials.jsonl"
    records.write_text("".join(json.dumps(r) + "\n" for r in trials(spec)))
    argv = ["per-role", "report", "--design", str(out), "--trials", str(records)]
    argv += ["--store", str(practice.store), "--shakedown", "--out", str(tmp_path / "out.md")]
    assert main(argv) == 0
    text = (tmp_path / "out.md").read_text()
    assert "practice held_out cell" in text
    assert "check record `" in text


@pytest.mark.parametrize("tier", ["held_out", "validation"])
def test_a_protected_tier_s_design_outside_the_withheld_root_is_refused_before_any_read(
    tmp_path: Path, practice: StandInStore, tier: str, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "design.json"
    argv = ["per-role", "design", "--store", str(practice.store), "--role", "control"]
    # A version the store does not hold: the place is refused before the version is looked for.
    argv += ["--version", "0" * 64, "--tier", tier, "--trials", "1", "--seed", "1"]
    argv += ["--experiment", EXPERIMENT, "--out", str(out), "--shakedown"]
    assert main(argv) == 1
    said, _ = _said(capsys)
    assert said["refused_because"] == "out_not_withheld"
    assert not out.exists()


def test_a_visible_tier_s_design_may_be_written_anywhere(
    tmp_path: Path, practice: StandInStore, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "visible.json"
    assert _design(practice, "visible", out, "--shakedown") == 0
    assert out.read_bytes() == _expected(practice, "visible", 2, "practice visible cell")
    capsys.readouterr()


def test_a_practice_version_s_design_is_written_only_for_a_shakedown(
    tmp_path: Path, practice: StandInStore, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "visible.json"
    assert _design(practice, "visible", out) == 1
    said, _ = _said(capsys)
    assert said["refused_because"] == "practice_version"
    assert not out.exists()


def test_a_design_file_that_is_there_already_is_left_as_it_is(
    tmp_path: Path, practice: StandInStore, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "visible.json"
    out.write_text("kept\n")
    assert _design(practice, "visible", out, "--shakedown") == 1
    said, _ = _said(capsys)
    assert said["refused_because"] == "out_exists"
    assert out.read_text() == "kept\n"


def test_the_arms_and_the_label_are_the_experiment_s_own(
    tmp_path: Path, marked: StandInStore, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "visible.json"
    extra = ["--arms", "harness", "observe", "raw", "--label", "the visible tier"]
    assert _design(marked, "visible", out, *extra) == 0
    capsys.readouterr()
    (suite,) = json.loads(out.read_bytes())["suites"]
    assert (suite["arms"], suite["label"]) == (["harness", "observe", "raw"], "the visible tier")


def test_no_protected_task_reaches_what_the_command_prints(
    tmp_path: Path, marked: StandInStore, capsys: pytest.CaptureFixture[str]
) -> None:
    out = _beneath(marked, f"{tmp_path.name}.json")
    assert _design(marked, "held_out", out) == 0
    _, printed = _said(capsys)
    data = out.read_text()
    held = marked.tasks["held_out"]
    assert all(t.id in data for t in held), "the design names its tasks, beneath the root"
    for task in held:
        assert task.id not in printed and id_digest(task.id) not in printed
    assert "zqmark" not in printed and "label" in data


def test_a_visible_design_of_the_first_tasks_names_those_a_round_with_as_many_runs(
    practice: StandInStore, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # A round run with ``--tasks N`` and an order seed (the shakedown's visible round runs 1) takes
    # the tier's first N tasks in the order of their ids' digests: its design names those, so its
    # report reads every trial it registers (found by the launch's rehearsal).
    out = tmp_path / "one.json"
    assert _design(practice, "visible", out, *CUT, "1", trials_=1) == 0
    said, _ = _said(capsys)
    assert said["tasks"] == 1
    first = min(practice.tasks["visible"], key=lambda t: id_digest(t.id))
    (suite,) = json.loads(out.read_text())["suites"]
    assert suite["tasks"] == [first.id]


@pytest.mark.parametrize("count", [1, 2])
def test_the_first_tasks_a_design_names_are_those_a_round_with_that_order_seed_runs(
    practice: StandInStore,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    count: int,
) -> None:
    out = tmp_path / "first.json"
    assert _design(practice, "visible", out, *CUT, str(count), trials_=1) == 0
    _said(capsys)
    (suite,) = json.loads(out.read_text())["suites"]
    found = version_tasks(practice.store, "control", practice.version)
    inputs = SimpleNamespace(
        tiers=("visible",),
        tasks=count,
        trials=1,
        order_seed=1124,
        role="control",
        seed_base=0,
        ablation=None,
    )
    order = harness_round._order(cast(Any, inputs), found, frozenset())
    ran = {found.tasks["visible"][one.brief_sha256].id for one in order}
    assert ran == set(suite["tasks"]) and len(ran) == count


def test_a_count_of_tasks_without_the_round_s_order_seed_is_refused(
    practice: StandInStore, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # A round with no order seed takes its first tasks by their briefs' digests, not their ids',
    # so the design named other tasks and the report refused the records once they were paid for.
    out = tmp_path / "none.json"
    assert _design(practice, "visible", out, "--shakedown", "--tasks", "1") == 1
    said, _ = _said(capsys)
    assert said["refused_because"] == "tasks_without_order" and "order seed" in said["error"]
    assert not out.exists()


@pytest.mark.parametrize("tasks", ["0", "999"])
def test_a_task_count_the_tier_does_not_hold_is_refused(
    practice: StandInStore, tmp_path: Path, capsys: pytest.CaptureFixture[str], tasks: str
) -> None:
    out = tmp_path / "none.json"
    assert _design(practice, "visible", out, *CUT, tasks) == 1
    assert _said(capsys)[0]["refused_because"] == "tasks"
    assert not out.exists()


def test_a_protected_tier_s_design_is_the_tier_s_whole(
    practice: StandInStore, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # A held-out design names every task, the flagged ones too, so the report can leave those
    # out itself: a count of tasks has no place there.
    out = _beneath(practice, "cut.json")
    assert _design(practice, "held_out", out, *CUT, "1") == 1
    assert _said(capsys)[0]["refused_because"] == "tasks"
