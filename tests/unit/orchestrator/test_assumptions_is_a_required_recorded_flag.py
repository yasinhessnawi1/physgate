"""Whether a role's work may state an assumption is a flag of the register, required and recorded.

``assumptions`` is ``on`` or ``off`` (ARCH-153). A new run names it; it is never read from the
environment and has no default. A run recorded before the flag existed admitted no assumption and
reads as ``off``, with exactly the digest its first line carries; so does every ``off`` run, whose
recorded form and first line leave it out. An ``on`` run records it in both, and a resumed run is
held to the value it was recorded with. ``on`` is refused where nobody would judge an assumption:
with ``reviewers: off``, and in an ablation run.
"""

from __future__ import annotations

import json
import typing
from pathlib import Path
from typing import Any

from design_review_rig import outcome_of
from orch_helpers import CLEAN_HARNESS, make_config, ticking_clock

import physgate.flags as flags
from physgate.orchestrator.events import EventLog, RunStarted, read_events
from physgate.orchestrator.run_config import RunConfig, load_run_config, write_run_config


def _config(**fields: Any) -> Any:  # noqa: ANN401 - a configuration, or why there is none
    return outcome_of(lambda: make_config(**fields))


def test_the_register_names_the_flag_with_on_and_off_last() -> None:
    flag = flags.ASSUMPTIONS
    assert flag.name == "assumptions"
    assert flag.values == ("on", "off")
    assert flag.architecture == "ARCH-153"
    assert flags.REGISTER[-1] is flag
    assert typing.get_args(flags.Assumptions) == flag.values
    assert "before the switch existed" in flag.meanings["off"]


def test_the_flag_is_a_required_field_recorded_only_when_on(tmp_path: Path) -> None:
    field = RunConfig.model_fields["assumptions"]
    assert field.is_required()
    on = _config(assumptions="on")
    off = _config(assumptions="off")
    assert isinstance(on, RunConfig), on
    assert isinstance(off, RunConfig), off
    assert b'"assumptions":"on"' in on.canonical_bytes()
    assert b"assumptions" not in off.canonical_bytes()
    path = tmp_path / "on.json"
    write_run_config(path, on)
    assert load_run_config(path).assumptions == "on"


def test_a_run_recorded_before_the_flag_reads_as_off_with_its_digest(tmp_path: Path) -> None:
    config = _config(assumptions="off")
    assert isinstance(config, RunConfig), config
    path = tmp_path / "run.json"
    write_run_config(path, config)
    assert "assumptions" not in json.loads(path.read_bytes())
    loaded = load_run_config(path)
    assert loaded.assumptions == "off"
    assert loaded.sha256() == config.sha256()


def test_a_recorded_digest_is_the_same_before_and_after_the_flag() -> None:
    # The digest a run recorded before the switch existed, for the scripted runs' configuration.
    golden = Path(__file__).resolve().parent / "assumptions_off_golden" / "merged" / "run.json"
    config = make_config(harness=CLEAN_HARNESS, os_layer_absent="allow", assumptions="off")
    assert config.canonical_bytes() == golden.read_bytes()


def test_any_other_value_is_refused() -> None:
    for value in ("auto", True, "", None):
        refused = _config(assumptions=value)
        assert not isinstance(refused, RunConfig), value
        assert "assumptions" in str(refused), refused


def test_on_is_refused_where_no_reviewer_judges_an_assumption() -> None:
    clean = {"harness": CLEAN_HARNESS}
    unreviewed = _config(assumptions="on", reviewers="off", ablation=True, **clean)
    assert not isinstance(unreviewed, RunConfig)
    assert "reviewers: off" in str(unreviewed)
    ablation = _config(assumptions="on", ablation=True, **clean)
    assert not isinstance(ablation, RunConfig)
    assert "ablation" in str(ablation)
    admitted = _config(assumptions="off", reviewers="off", ablation=True, **clean)
    assert isinstance(admitted, RunConfig), admitted


def _first_line(tmp_path: Path, **said: Any) -> Any:  # noqa: ANN401 - the line, or the refusal
    path = tmp_path / "events.jsonl"

    def write() -> RunStarted:
        log = EventLog(path, run_id="run-1", gate_mode="on", clock=ticking_clock())
        try:
            log.emit(RunStarted, config_sha256="c" * 64, **said)
        finally:
            log.close()
        first = read_events(path)[0]
        assert isinstance(first, RunStarted)
        return first

    return outcome_of(write)


def test_the_first_line_names_the_flag_only_when_on(tmp_path: Path) -> None:
    on = _first_line(tmp_path / "on", assumptions="on")
    assert isinstance(on, RunStarted), on
    assert on.assumptions == "on"
    assert b'"assumptions":"on"' in (tmp_path / "on" / "events.jsonl").read_bytes()
    off = _first_line(tmp_path / "off")
    assert isinstance(off, RunStarted), off
    assert b"assumptions" not in (tmp_path / "off" / "events.jsonl").read_bytes()
    for n, value in enumerate(("off", True, "auto")):
        refused = _first_line(tmp_path / str(n), assumptions=value)
        assert not isinstance(refused, RunStarted), value


def test_a_run_s_record_writes_the_flag_on_its_first_line(tmp_path: Path) -> None:
    from loop_fakes import Rig, plan

    for name, value, said in (("on", "on", "on"), ("off", "off", None)):
        run_dir = tmp_path / name
        run_dir.mkdir()
        loop = Rig(run_dir, config_overrides={"assumptions": value}).open()
        loop.record.start(plan("s1"))
        loop.close()
        first = read_events(run_dir / "events.jsonl")[0]
        assert isinstance(first, RunStarted)
        assert first.assumptions == said


def test_a_resumed_run_is_held_to_the_value_it_was_recorded_with(tmp_path: Path) -> None:
    from loop_fakes import Rig, plan

    run_dir = tmp_path / "run"
    run_dir.mkdir()
    loop = Rig(run_dir, config_overrides={"assumptions": "off"}).open()
    loop.record.start(plan("s1"))
    loop.close()
    reopened = outcome_of(lambda: Rig(run_dir, config_overrides={"assumptions": "on"}).open())
    assert isinstance(reopened, Exception), "a run resumed under another assumptions value"


def test_both_example_parameters_name_the_flag_off() -> None:
    from physgate.orchestrator.cli import EXAMPLES

    paths = sorted(EXAMPLES.glob("params.*.json"))
    assert len(paths) == 2
    for path in paths:
        assert json.loads(path.read_text()).get("assumptions") == "off", path.name


def test_the_comparisons_know_the_flag() -> None:
    from physgate.evaluation.observe.compare import REPORTED
    from physgate.evaluation.per_role.arms.compare import RUN_FIELDS

    assert "assumptions" in REPORTED
    assert RUN_FIELDS.get("assumptions") == "harness"
