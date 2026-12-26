from __future__ import annotations

import hashlib
import json
import random
import re
from pathlib import Path
from typing import Any, get_args

import pytest
from task_fixtures import controller, own_task, write_task_dir

from physgate.evaluation.per_role.answer import power_unit, read_lti_tf
from physgate.evaluation.per_role.leaks import NUMBER
from physgate.evaluation.per_role.metrics import CONTROL_METRIC_UNITS, CONTROL_SCORER_VERSION
from physgate.evaluation.per_role.plant import read_plant
from physgate.evaluation.tiers.authoring import (
    AuthoringError,
    author_brief,
    require_author_model,
    split,
)
from physgate.evaluation.tiers.base import Identifier
from physgate.evaluation.tiers.task import Task, load_task


def test_an_author_on_the_implementers_model_is_refused() -> None:
    with pytest.raises(AuthoringError, match="implementers' own model"):
        require_author_model("claude-opus-5-5", "claude-opus-5-5")
    require_author_model("claude-sonnet-5", "claude-opus-5-5")


def test_the_author_is_told_the_format_and_the_metrics_and_nothing_of_the_harness() -> None:
    brief = author_brief("control")
    for told in ("phase_margin, in deg", "settling_time, in s", "composes", "expect.json"):
        assert told in brief
    for withheld in ("knowledge", "rubric", "reviewer", "gate", "physgate", "harness"):
        assert withheld not in brief.lower()
    # Sessions pooled together are told what their ids begin with, and nothing more.
    # (The name rule's "beginning with a letter" is not an id prefix.)
    assert "dots allowed)" in brief and 'beginning with "' not in brief
    told_prefix = author_brief("control", count=8, id_prefix="b2.")
    assert 'dots allowed, beginning with "b2."' in told_prefix and "up to 8 tasks" in told_prefix
    assert "session" not in told_prefix.replace("Your session", "")


def test_the_author_is_told_every_name_the_scorer_reads_a_plant_and_an_answer_by() -> None:
    brief = author_brief("control")
    # The plant's inputs, each coefficient's unit, and the two optional inputs.
    for told in ("plant_num_0", "plant_den_0", '"s**k"', "plant_gain", "plant_delay"):
        assert told in brief
    # The answer's form and fields, which every task's brief must pass on to the designer.
    for told in ('"form": "lti_tf"', '"gain"', '"num"', '"den"', "proper", "at most 10"):
        assert told in brief
    # The actuator's peak, bounded in the unit the task gives its actuator's limit in.
    assert "actuator_peak, in the unit of actuator_limit" in brief
    assert "  - actuator_limit: " in brief and "  - reference_step: " in brief
    assert f'"version": "{CONTROL_SCORER_VERSION}"' in brief
    # The scorer needs a settling-time bound to set its horizon.
    assert "Every task bounds settling_time" in brief
    for metric in CONTROL_METRIC_UNITS:
        assert f"  - {metric}, in {CONTROL_METRIC_UNITS[metric]}: " in brief


def test_the_author_checks_for_a_settling_time_bound_the_scorer_takes_its_horizon_from() -> None:
    # The scorer's side of this is pinned in tests/scoring, where python-control is.
    flat = " ".join(author_brief("control").split())
    assert (
        'a headline specification on settling_time (op "<=" is the safe form, or "in" with its'
        " upper bound): the scorer refuses a task with none, since its horizon comes from it;"
    ) in flat


def test_the_author_is_not_promised_a_scoring_command_it_does_not_have() -> None:
    assert "command" not in author_brief("control")


def test_the_author_is_told_its_numerical_tools_and_to_write_each_task_as_it_goes() -> None:
    brief = author_brief("control")
    assert "python-control 0.10.1, numpy and scipy" in brief
    assert "no network" in brief
    # The budget, and what it means: one complete task at a time, no tool for every task,
    # and never a refused call repeated (the loop that spent 80 M tokens on nothing).
    assert "fixed token budget" in brief and "stopped when it is spent" in brief
    flat = " ".join(brief.split())
    assert "write each task as one python3 script" in flat and "Then begin the next task" in flat
    assert "A tool for every task is not worth building" in flat
    assert "If a tool call is refused, do not repeat it" in flat


def test_the_author_writes_each_task_with_one_script_that_checks_before_it_writes() -> None:
    flat = " ".join(author_brief("control").split())
    # One call per task, not one per file: the script holds the task and its references,
    # runs the checks and writes every file only once they all pass.
    assert "Every call you make costs the whole conversation again, so make few" in flat
    assert "write each task as one python3 script, run in one call" in flat
    assert "writes all of the task's files only when every check passes" in flat
    assert "Checks, in each task's script, before it writes the task:" in flat


def test_the_author_is_told_the_name_pattern_the_task_schema_holds_names_to() -> None:
    flat = " ".join(author_brief("control").split())
    assert "lower case letters, digits and _, beginning with a letter" in flat
    assert "no space, no dash" in flat
    # The words describe the schema's own pattern for a name.
    patterns = [getattr(m, "pattern", None) for m in get_args(Identifier)[1:]]
    pattern = next(p for p in patterns if isinstance(p, str))
    assert pattern == r"^[a-z][a-z0-9_]*$"
    assert "(settling_time, actuator_effort)" in flat
    for example in ("settling_time", "actuator_effort"):
        assert re.fullmatch(pattern, example)
    for refused in ("settling time", "settling-time", "2_fast", "Overshoot"):
        assert not re.fullmatch(pattern, refused)
    assert "every name matches the pattern above" in flat


def test_the_author_is_told_expect_json_names_a_spec_not_a_metric() -> None:
    flat = " ".join(author_brief("control").split())
    assert "expect.json names a spec by its name" in flat
    assert "each expect.json names a headline spec of the task" in flat


def test_the_brief_states_the_leak_check_exactly_as_the_validator_holds_it() -> None:
    brief = author_brief("control")
    told = f're.findall(r"{NUMBER.pattern}", brief)'
    assert told == r're.findall(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?", brief)'
    assert told in brief


def test_the_author_is_told_why_two_and_ten_leak_and_that_digits_in_names_count() -> None:
    flat = " ".join(author_brief("control").split())
    assert "Every brief holds 2 (the 2 % of settling_time), 10 (order at most 10)" in flat
    assert "digits inside names and units count" in flat
    assert "a name ending in _3 gives 3, a unit s**3 gives 3" in flat
    assert "a gain of 2" in flat and "a time constant of 10" in flat
    # The numbers it names are the numbers the validator would read in every brief.
    assert {2.0, 10.0} <= {float(x) for x in NUMBER.findall(flat)}


def test_the_author_is_shown_plant_coefficients_numbered_from_the_highest_power() -> None:
    flat = " ".join(author_brief("control").split())
    assert "the number counts from the highest power down, it is not the power" in flat
    assert 'plant_den_0 = 0.5 (unit "s**2"), plant_den_1 = 1.2 (unit "s")' in flat
    assert 'plant_den_2 = 0 (unit "1")' in flat
    # The unit words are the scorer's own, power by power.
    assert f'("{power_unit(1)}" for k = 1, "{power_unit(0)}" for k = 0)' in flat
    assert f'plant_den_0 = 0.5 (unit "{power_unit(2)}")' in flat
    assert f'plant_den_1 = 1.2 (unit "{power_unit(1)}")' in flat
    assert f'plant_den_2 = 0 (unit "{power_unit(0)}")' in flat


def test_the_example_task_in_the_brief_loads_as_a_real_task(tmp_path: Path) -> None:
    brief = author_brief("control")
    block = brief[brief.index("\n  task.json:\n") : brief.index("inputs and specs are lists")]
    heads = (
        "  task.json:",
        "  references/good/answer.json:",
        "  references/bad_overshoot/expect.json:",
    )
    files: dict[str, Any] = {}
    for head, after in zip(heads, (*heads[1:], None), strict=True):
        start = block.index(f"\n{head}\n") + len(head) + 2
        end = block.index(f"\n{after}\n") if after is not None else len(block)
        files[head.strip().rstrip(":")] = json.loads(block[start:end])
    task_dir = tmp_path / files["task.json"]["id"]
    for name, data in files.items():
        (task_dir / name).parent.mkdir(parents=True, exist_ok=True)
        (task_dir / name).write_text(json.dumps(data))
    # The bad reference's answer: any answer will do for loading; scoring is not asked here.
    (task_dir / "references/bad_overshoot/answer.json").write_text(
        json.dumps(files["references/good/answer.json"])
    )
    loaded = load_task(task_dir)
    assert sorted(ref.name for ref in loaded.references) == ["bad_overshoot", "good"]
    assert {ref.name: ref.fails for ref in loaded.references}["bad_overshoot"] == "overshoot"
    assert "inputs and specs are lists, never a mapping by name" in brief
    assert '"form"' in json.dumps(files["references/good/answer.json"])
    # The scorer reads the example's plant and its good answer as they stand.
    plant = read_plant(loaded.task)
    assert len(plant.num) == 1 and len(plant.den) == 2
    good = read_lti_tf(task_dir / "references/good/answer.json")
    assert len(good.num) == 2 and len(good.den) == 2


def test_the_author_never_cds_and_keeps_the_work_directory_to_task_directories() -> None:
    flat = " ".join(author_brief("control").split())
    assert "never cd" in flat
    assert "the file tools may not write in $TMPDIR" in flat
    # The scripts run isolated, so a shared module is reached through sys.path.
    assert "python3 -I - <<'EOF' ... EOF" in flat
    assert 'sys.path.insert(0, os.environ["TMPDIR"])' in flat
    assert "since python3 -I does not search the current folder" in flat
    assert "The directory you work in holds task directories and nothing else" in flat
    assert "any other directory there is counted as a task that failed" in flat


@pytest.mark.parametrize("id_prefix", ["", "control.r2a."])
def test_no_line_of_the_brief_is_wider_than_ninety_two_characters(id_prefix: str) -> None:
    brief = author_brief("control", id_prefix=id_prefix)
    # The metric lines are built from the metrics' meanings, not from the brief's text.
    metric_lines = tuple(f"  - {metric}, in " for metric in CONTROL_METRIC_UNITS)
    wide = [
        line for line in brief.splitlines() if len(line) > 92 and not line.startswith(metric_lines)
    ]
    assert wide == []


def _stage(root: Path, count: int = 24) -> Path:
    staging = root / "staging"
    for i in range(count):
        write_task_dir(
            staging / f"control.t{i:02d}",
            own_task(id=f"control.t{i:02d}"),
            {"good": (controller(), None), "bad_slow": (controller(), "settling")},
        )
    return staging


def _split(
    staging: Path, visible: Path, held: Path, *, validation: Path | None = None, **kw: Any
) -> dict[str, Any]:
    """The three-way split, with the validation tier beside the held-out one unless named."""
    beside = held.parent / f"{held.name}.validation" if validation is None else validation
    try:
        return split(staging, visible, held, validation=beside, **kw)
    except TypeError as exc:
        pytest.fail(f"the split takes no validation tier: {exc}")


def _tier(path: Path) -> list[Task]:
    return [load_task(p).task for p in sorted(path.iterdir()) if p.is_dir()]


def test_a_split_sends_eight_to_each_of_three_tiers_and_the_same_seed_splits_alike(
    tmp_path: Path,
) -> None:
    first = _split(_stage(tmp_path / "a"), tmp_path / "a/visible", tmp_path / "a/heldout", seed=7)
    second = _split(_stage(tmp_path / "b"), tmp_path / "b/visible", tmp_path / "b/heldout", seed=7)
    assert first["visible"] == second["visible"] and len(first["visible"]) == 8
    assert first.get("validation_count") == 8 and first["held_out_count"] == 8
    for name in ("validation", "heldout"):
        assert [
            t.id
            for t in _tier(tmp_path / f"a/{'heldout.validation' if name == 'validation' else name}")
        ] == [
            t.id
            for t in _tier(tmp_path / f"b/{'heldout.validation' if name == 'validation' else name}")
        ]
    other = _split(_stage(tmp_path / "c"), tmp_path / "c/visible", tmp_path / "c/heldout", seed=8)
    assert other["visible"] != first["visible"]


def test_the_three_tiers_are_cut_in_the_order_of_one_seeded_shuffle(tmp_path: Path) -> None:
    _split(_stage(tmp_path), tmp_path / "visible", tmp_path / "heldout", seed=11)
    order = [f"control.t{i:02d}" for i in range(24)]
    random.Random(11).shuffle(order)
    assert sorted(p.name for p in (tmp_path / "visible").iterdir()) == sorted(order[:8])
    assert sorted(t.id for t in _tier(tmp_path / "heldout.validation")) == sorted(order[8:16])
    assert sorted(t.id for t in _tier(tmp_path / "heldout")) == sorted(order[16:])


@pytest.mark.parametrize(
    ("name", "label"), [("heldout", "held_out"), ("heldout.validation", "validation")]
)
def test_protected_tasks_carry_canaries_kept_inside_their_tier_and_the_staging_is_gone(
    tmp_path: Path, name: str, label: str
) -> None:
    staging = _stage(tmp_path)
    out = _split(staging, tmp_path / "visible", tmp_path / "heldout", seed=1)
    tier = tmp_path / name
    assert tier.is_dir(), f"the split wrote no {label} tier"
    held = _tier(tier)
    listed = tier / "canaries.json"
    assert listed.is_file(), f"the {label} tier holds no canary list of its own"
    assert sorted(str(t.canary) for t in held) == sorted(json.loads(listed.read_text()))
    assert {t.tier for t in held} == {label} and len(held) == 8
    assert (tier / "SHA256SUMS").is_file()
    prefix = "held_out" if label == "held_out" else "validation"
    assert (
        out.get(f"{prefix}_sha256")
        == hashlib.sha256((tier / "SHA256SUMS").read_bytes()).hexdigest()
    )
    assert out.get(f"{prefix}_canaries_sha256") == hashlib.sha256(listed.read_bytes()).hexdigest()
    assert not staging.exists()
    visible = _tier(tmp_path / "visible")
    assert {t.tier for t in visible} == {"visible"} and {t.canary for t in visible} == {None}


def test_no_canary_is_given_twice_across_the_protected_tiers(tmp_path: Path) -> None:
    _split(_stage(tmp_path), tmp_path / "visible", tmp_path / "heldout", seed=2)
    carried = [
        t.canary for t in _tier(tmp_path / "heldout") + _tier(tmp_path / "heldout.validation")
    ]
    assert len(carried) == 16 and len(set(carried)) == 16


@pytest.mark.parametrize("count", [16, 23, 25])
def test_a_staging_directory_without_exactly_twenty_four_tasks_is_refused(
    tmp_path: Path, count: int
) -> None:
    with pytest.raises(AuthoringError, match="not 24"):
        _split(_stage(tmp_path, count), tmp_path / "visible", tmp_path / "heldout", seed=1)


def test_the_author_is_asked_for_the_three_tiers_worth() -> None:
    assert "up to 24 tasks, one at a time" in author_brief("control")


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ({"tier": "held_out", "canary": "a" * 32}, "tier_not_visible"),
        ({"tier": "validation", "canary": "b" * 32}, "tier_not_visible"),
        ({"canary": "c" * 32}, "carries_canary"),
    ],
    ids=["held out", "validation", "visible with a canary"],
)
def test_the_split_takes_only_what_its_entry_check_admits(
    tmp_path: Path, change: dict[str, Any], reason: str
) -> None:
    staging = _stage(tmp_path)
    task = staging / "control.t03" / "task.json"
    task.write_text(json.dumps({**json.loads(task.read_text()), **change}))
    try:
        _split(staging, tmp_path / "visible", tmp_path / "heldout", seed=1)
    except AuthoringError as exc:
        assert exc.context.get("refused_because") == reason, f"refused for another reason: {exc}"
    else:
        pytest.fail(f"the split took a staged task its entry check refuses ({reason})")
    assert not (tmp_path / "visible").exists() and not (tmp_path / "heldout").exists()


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ({}, None),
        ({"tier": "held_out", "canary": "a" * 32}, "tier_not_visible"),
        ({"tier": "validation", "canary": "a" * 32}, "tier_not_visible"),
        ({"canary": "a" * 32}, "carries_canary"),
        ({"scorer": {"id": "control", "version": "1.1.0"}}, "scorer_version_not_current"),
        ({"scorer": {"id": "control", "version": "9.9.9"}}, "scorer_version_not_current"),
    ],
)
def test_the_entry_check_names_why_a_task_may_not_be_split(
    change: dict[str, Any], reason: str | None
) -> None:
    from physgate.evaluation.tiers import authoring

    check = getattr(authoring, "entry_refusal", None)
    assert check is not None, "there is no entry check shared by the split and the pool"
    assert check(Task.model_validate_json(json.dumps(own_task(**change)))) == reason


def test_a_split_never_writes_over_a_tier(tmp_path: Path) -> None:
    (tmp_path / "heldout").mkdir()
    with pytest.raises(AuthoringError, match="already exists"):
        _split(_stage(tmp_path), tmp_path / "visible", tmp_path / "heldout", seed=1)


def test_a_split_never_writes_over_a_validation_tier(tmp_path: Path) -> None:
    (tmp_path / "heldout.validation").mkdir()
    with pytest.raises(AuthoringError, match="already exists"):
        _split(_stage(tmp_path), tmp_path / "visible", tmp_path / "heldout", seed=1)
    assert not (tmp_path / "heldout").exists() and not (tmp_path / "visible").exists()


def test_a_link_planted_at_the_held_out_tier_s_place_refuses_the_split(tmp_path: Path) -> None:
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (tmp_path / "heldout").symlink_to(elsewhere)  # inert: points at an empty directory
    with pytest.raises(AuthoringError, match="link"):
        _split(_stage(tmp_path), tmp_path / "visible", tmp_path / "heldout", seed=1)
    assert list(elsewhere.iterdir()) == []


def test_a_link_planted_above_the_held_out_tier_refuses_the_split(tmp_path: Path) -> None:
    real = tmp_path / "real"
    real.mkdir()
    (tmp_path / "area").symlink_to(real)
    with pytest.raises(AuthoringError, match="link"):
        _split(
            _stage(tmp_path),
            tmp_path / "visible",
            tmp_path / "area" / "heldout",
            validation=tmp_path / "validation",
            seed=1,
        )
    assert list(real.iterdir()) == []


def test_a_link_inside_a_staged_task_is_never_copied_into_a_tier(tmp_path: Path) -> None:
    staging = _stage(tmp_path)
    secret = tmp_path / "secret.txt"
    secret.write_text("not a task")
    (staging / "control.t00" / "references" / "good" / "extra.json").symlink_to(secret)
    with pytest.raises(AuthoringError, match="link"):
        _split(staging, tmp_path / "visible", tmp_path / "heldout", seed=1)
    assert not (tmp_path / "heldout").exists() and not (tmp_path / "visible").exists()


@pytest.mark.parametrize(
    ("visible", "held", "validation"),
    [
        ("tiers", "tiers/heldout", "validation"),
        ("tiers/visible", "tiers", "validation"),
        ("same", "same", "validation"),
        ("visible", "heldout", "heldout/validation"),
        ("visible", "heldout", "visible"),
        ("visible", "tiers/heldout", "tiers"),
    ],
    ids=[
        "held-out inside visible",
        "visible inside held-out",
        "one place",
        "validation inside held-out",
        "validation where visible is",
        "held-out inside validation",
    ],
)
def test_the_three_tiers_never_share_a_place(
    tmp_path: Path, visible: str, held: str, validation: str
) -> None:
    with pytest.raises(AuthoringError, match="apart"):
        _split(
            _stage(tmp_path),
            tmp_path / visible,
            tmp_path / held,
            validation=tmp_path / validation,
            seed=1,
        )


def test_a_held_out_task_written_without_its_canary_is_caught_when_read_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from physgate.evaluation.tiers import authoring
    from physgate.evaluation.tiers.task import task_bytes

    def losing_the_canary(task: Task) -> bytes:
        return task_bytes(task.model_copy(update={"canary": None, "tier": "visible"}))

    monkeypatch.setattr(authoring, "task_bytes", losing_the_canary)
    with pytest.raises(AuthoringError, match="its own canary"):
        _split(_stage(tmp_path), tmp_path / "visible", tmp_path / "heldout", seed=1)
