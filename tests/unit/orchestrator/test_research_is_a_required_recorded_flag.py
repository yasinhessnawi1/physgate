"""Whether a run researches what its plan names is a recorded flag that parameters may leave out.

``research`` is ``off``, ``observe`` or ``on`` (ARCH-021). It is never read from the environment.
A run's parameters may leave it out, and it is then ``off``: parameters written before the flag
give the run, the digest and the recorded bytes they gave. A run recorded before the flag existed
reads as ``off``, with exactly the digest its first line carries, and so does every ``off`` run,
named or left out: its recorded form and its first line leave the flag out, so each is, byte for
byte, what a run wrote before the flag existed. The bytes those rows are held to were taken from
the code before the flag, not from the code under test.

The register names all three values; a run takes only the ones something implements, and today
that is ``off``. The rows on what another value records admit it for the row alone, as the change
that builds the value will, so the record's form is held before any run can write it.

No measured run and no run that names held-out roots researches: the evaluation refuses each at
any value but ``off``, at its start and at every run and resume.

Every name the flag adds is looked up when a row asks for it, so a row fails on its assertion,
not at collection, in a tree without the flag.
"""

from __future__ import annotations

import json
import typing
from pathlib import Path
from typing import Any

import pytest
from design_review_rig import outcome_of
from orch_helpers import CLEAN_HARNESS, make_config, ticking_clock

import physgate.flags as flags
from physgate.evaluation import requirements as evaluation_requirements
from physgate.evaluation.observe import compare
from physgate.orchestrator import run_config
from physgate.orchestrator.events import EventLog, RunStarted, read_events
from physgate.orchestrator.replay import replay
from physgate.orchestrator.requirements import RunFacts
from physgate.orchestrator.run_config import RunConfig, load_run_config, write_run_config
from physgate.oslayer.probe import Present

VALUES = ("off", "observe", "on")
NOT_OFF = ("observe", "on")
PRESENT = Present(mechanism="seatbelt", claude_version="2.1.301")

#: A run's recorded form before the flag existed, as the code before the flag wrote it: the
#: helper's run on a clean checkout, with the search tool offered and its sessions' Python
#: writing bytecode, as every run recorded before those fields existed reads.
RUN_JSON_BEFORE = (
    b'{"run_id":"run-1","seed":7,"brief_sha256":"' + b"a" * 64 + b'","gate_mode":"on",'
    b'"models":{"decomposition":"claude-sonnet-5","roles":{"electrical":"claude-sonnet-5"},'
    b'"reviewers":{"electrical":"claude-opus-5-5"}},"bounds":{"binary_max_retries":0,'
    b'"session_wall_clock_s":120.0,"session_max_turns":20,"infra_retry_delays_s":[]},'
    b'"token_ceiling":100000,"claude_version":"2.1.272","target_head":"' + b"b" * 40 + b'",'
    b'"endpoint":"default","auth":"api_key","reportable":false,"harness":{"commit":"'
    + b"c"
    * 40
    + b'","clean":true,"uncommitted_sha256":null},"effort":"high","max_output_tokens":64000,'
    b'"thinking_display":"summarized","escalation_backend":"rules"}\n'
)
DIGEST_BEFORE = "c1f3ab6192f60f8c1a81549b0386a23895b0e3984fe596557e3d7583befdb6d3"

#: What a run opened through the loop's own record wrote before the flag existed: its recorded
#: form, and the digest of it that its first line carries.
OPENED_RUN_JSON_BEFORE = RUN_JSON_BEFORE[:-2] + (
    b',"os_layer_absent":"allow","tool_search":"denied","python_bytecode":"not_written"}\n'
)
OPENED_DIGEST_BEFORE = "9f145363ffadddaaadba3c2a7039c51bf78a2b94e4f2f9cc718c8f5fc6287175"


def _config(**fields: Any) -> Any:  # noqa: ANN401 - a configuration, or why there is none
    return outcome_of(lambda: make_config(**fields))


@pytest.fixture
def every_value_built(monkeypatch: pytest.MonkeyPatch) -> None:
    """Admit every value the register names, as the changes that build them will."""
    built = getattr(run_config, "BUILT", {})
    monkeypatch.setitem(built, "research", VALUES)


# --- the register and the configuration -------------------------------------------------------


def test_the_register_names_the_flag_with_off_observe_and_on() -> None:
    flag = getattr(flags, "RESEARCH", None)
    assert flag is not None, "the register has no research flag"
    assert flag.name == "research"
    assert flag.values == VALUES
    assert flag.architecture == "ARCH-021"
    assert flag in flags.REGISTER, "the register does not name the research flag"
    position = flags.REGISTER.index(flag)
    assert flags.REGISTER[position - 1] is flags.HOOKS
    assert typing.get_args(getattr(flags, "Research", None)) == flag.values
    # Each meaning says what a reader of a run's record needs.
    assert "before the switch existed" in flag.meanings["off"]
    assert "no research session runs" in flag.meanings["observe"]
    assert "web search and fetch" in flag.meanings["on"]


@pytest.mark.usefixtures("every_value_built")
@pytest.mark.parametrize("value", NOT_OFF)
def test_the_flag_is_recorded_only_when_not_off(value: str, tmp_path: Path) -> None:
    field = RunConfig.model_fields.get("research")
    assert field is not None, "the run's configuration has no research"
    named = _config(research=value)
    off = _config(research="off")
    assert isinstance(named, RunConfig), named
    assert isinstance(off, RunConfig), off
    assert f'"research":"{value}"'.encode() in named.canonical_bytes()
    assert b"research" not in off.canonical_bytes()
    assert named.sha256() != off.sha256()
    path = tmp_path / "named.json"
    write_run_config(path, named)
    assert f'"research":"{value}"'.encode() in path.read_bytes()
    assert load_run_config(path).research == value


def test_an_off_run_s_recorded_form_is_byte_for_byte_a_run_s_before_the_flag(
    tmp_path: Path,
) -> None:
    config = _config(
        research="off", harness=CLEAN_HARNESS, tool_search="offered", python_bytecode="written"
    )
    assert isinstance(config, RunConfig), config
    assert config.canonical_bytes() == RUN_JSON_BEFORE
    assert config.sha256() == DIGEST_BEFORE
    path = tmp_path / "run.json"
    write_run_config(path, config)
    assert path.read_bytes() == RUN_JSON_BEFORE


def test_parameters_that_leave_the_flag_out_and_ones_that_say_off_give_the_same_records(
    tmp_path: Path,
) -> None:
    absent = _config(harness=CLEAN_HARNESS, tool_search="offered", python_bytecode="written")
    assert isinstance(absent, RunConfig), absent
    assert getattr(absent, "research", None) == "off"
    assert absent.canonical_bytes() == RUN_JSON_BEFORE
    assert absent.sha256() == DIGEST_BEFORE
    # Through the loop's own record: the configuration and every line it writes.
    left_out = _opened(tmp_path / "absent")
    named = _opened(tmp_path / "off", research="off")
    assert isinstance(left_out, tuple), left_out
    assert isinstance(named, tuple), named
    assert left_out == named
    assert left_out[0] == OPENED_RUN_JSON_BEFORE
    assert b"research" not in left_out[0] + left_out[1]


def test_a_run_recorded_before_the_flag_reads_as_off_with_its_digest_unchanged(
    tmp_path: Path,
) -> None:
    path = tmp_path / "run.json"
    path.write_bytes(RUN_JSON_BEFORE)  # what a run before the flag wrote: it names no research
    loaded = outcome_of(lambda: load_run_config(path))
    assert isinstance(loaded, RunConfig), loaded
    assert getattr(loaded, "research", None) == "off"
    assert loaded.canonical_bytes() == RUN_JSON_BEFORE
    assert loaded.sha256() == DIGEST_BEFORE


def test_a_value_the_register_does_not_name_is_refused() -> None:
    assert isinstance(_config(research="off"), RunConfig)
    for value in ("ask", True, None, "ON", "repair:1"):
        refused = _config(research=value)
        assert not isinstance(refused, RunConfig), value
        assert "research" in str(refused), refused


@pytest.mark.parametrize("ablation", [False, True])
@pytest.mark.parametrize("value", NOT_OFF)
def test_a_value_nothing_implements_yet_is_refused_by_a_rule_that_names_it(
    value: str, ablation: bool
) -> None:
    refused = _config(research=value, ablation=ablation, harness=CLEAN_HARNESS)
    assert not isinstance(refused, RunConfig), f"research: {value} is taken, and nothing reads it"
    assert f"research: {value} is not built" in str(refused), refused
    assert "research: off" in str(refused), refused
    # The same run at the value every run has had is a run.
    assert isinstance(_config(research="off", ablation=ablation, harness=CLEAN_HARNESS), RunConfig)


# --- the run's first line ---------------------------------------------------------------------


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


@pytest.mark.parametrize("value", NOT_OFF)
def test_the_first_line_names_the_flag_only_when_not_off(value: str, tmp_path: Path) -> None:
    named = _first_line(tmp_path / "named", research=value)
    assert isinstance(named, RunStarted), named
    assert getattr(named, "research", None) == value
    raw = (tmp_path / "named" / "events.jsonl").read_bytes()
    assert f'"research":"{value}"'.encode() in raw
    off = _first_line(tmp_path / "off")
    assert isinstance(off, RunStarted), off
    # The line of a run before the flag, byte for byte.
    assert (tmp_path / "off" / "events.jsonl").read_bytes() == (
        b'{"seq":0,"ts":"2026-09-26T12:00:00.000000Z","run_id":"run-1","gate_mode":"on",'
        b'"kind":"run_started","config_sha256":"' + b"c" * 64 + b'","escalation_backend":null}\n'
    )


def test_the_first_line_says_observe_on_or_nothing(tmp_path: Path) -> None:
    for n, value in enumerate(("off", True, "ask")):
        refused = _first_line(tmp_path / str(n), research=value)
        assert not isinstance(refused, RunStarted), value
        assert "research" in str(refused), refused


def _opened(run_dir: Path, **overrides: Any) -> Any:  # noqa: ANN401 - the run's files, or why not
    from loop_fakes import Rig, plan

    def start() -> tuple[bytes, bytes]:
        run_dir.mkdir()
        loop = Rig(run_dir, config_overrides={"harness": CLEAN_HARNESS, **overrides}).open()
        try:
            loop.record.start(plan("s1"))
        finally:
            loop.close()
        return (run_dir / "run.json").read_bytes(), (run_dir / "events.jsonl").read_bytes()

    return outcome_of(start)


def test_an_off_run_opened_through_its_record_writes_the_bytes_a_run_before_the_flag_wrote(
    tmp_path: Path,
) -> None:
    from physgate.orchestrator.record import SIGN_OFF_RULES

    assert SIGN_OFF_RULES is not None
    opened = _opened(tmp_path / "run", research="off")
    assert isinstance(opened, tuple), opened
    recorded, events = opened
    assert recorded == OPENED_RUN_JSON_BEFORE
    # Both lines the opening writes. The sign-off table's version is the code's own and not the
    # flag's to hold, so it is read from where the record reads it.
    assert events == (
        b'{"seq":0,"ts":"2026-09-26T12:00:00.000000Z","run_id":"run-1","gate_mode":"on",'
        b'"kind":"run_started","config_sha256":"' + OPENED_DIGEST_BEFORE.encode() + b'",'
        b'"escalation_backend":"rules","sign_offs":"' + SIGN_OFF_RULES.encode() + b'"}\n'
        b'{"seq":1,"ts":"2026-09-26T12:00:00.001000Z","run_id":"run-1","gate_mode":"on",'
        b'"kind":"subtask_planned","subtask_id":"s1","spec_path":"specs/s1.md",'
        b'"assigned_role":"electrical","module_dir":"modules/s1"}\n'
    )


@pytest.mark.usefixtures("every_value_built")
@pytest.mark.parametrize("value", NOT_OFF)
def test_a_run_s_record_writes_the_flag_in_its_configuration_and_on_its_first_line(
    value: str, tmp_path: Path
) -> None:
    opened = _opened(tmp_path / "run", research=value)
    assert isinstance(opened, tuple), opened
    recorded, _ = opened
    assert json.loads(recorded).get("research") == value
    first = read_events(tmp_path / "run" / "events.jsonl")[0]
    assert isinstance(first, RunStarted)
    assert getattr(first, "research", "absent") == value
    # The line's digest is the recorded form's, the flag in it.
    assert first.config_sha256 != OPENED_DIGEST_BEFORE


# --- what replay reads -------------------------------------------------------------------------


def _started(**said: Any) -> Any:  # noqa: ANN401 - the line, or why there is none
    return outcome_of(
        lambda: RunStarted(
            seq=0,
            ts="2026-11-12T00:00:00.000000Z",
            run_id="run-1",
            gate_mode="on",
            config_sha256="0" * 64,
            **said,
        )
    )


def test_replay_reads_the_run_s_research_from_its_first_line() -> None:
    plain = _started()
    assert isinstance(plain, RunStarted), plain
    assert getattr(replay([plain]), "research", None) == "off"
    for value in NOT_OFF:
        line = _started(research=value)
        assert isinstance(line, RunStarted), line
        assert getattr(replay([line]), "research", None) == value


# --- what a comparison reads, and what ships ---------------------------------------------------


@pytest.mark.usefixtures("every_value_built")
def test_a_comparison_reports_research_and_never_refuses_on_it() -> None:
    assert "research" in compare.REPORTED
    assert "research" not in (*compare.DRIFT, *compare.PER_RUN)
    assert compare.census_problems() == []
    off, on = _config(research="off"), _config(research="on")
    assert isinstance(off, RunConfig), off
    assert isinstance(on, RunConfig), on
    assert compare.drift(off, on) == []
    a, b = off.model_dump(), on.model_dump()
    assert [name for name in compare.REPORTED if a[name] != b[name]] == ["research"]


def test_the_example_parameters_are_as_they_were_and_name_no_research() -> None:
    from physgate.orchestrator.cli import EXAMPLES

    paths = sorted(EXAMPLES.glob("params.*.json"))
    assert len(paths) == 2
    for path in paths:
        assert "research" not in json.loads(path.read_text()), path.name


# --- no measured run, and no run with held-out roots, researches -------------------------------


def _refusals(config: RunConfig, *, new_run: bool = True) -> list[str]:
    facts = RunFacts(config=config, os_layer=PRESENT, shell_sessions=True, new_run=new_run)
    return [
        why
        for requirement in evaluation_requirements.REQUIREMENTS
        if (why := requirement(facts)) is not None
    ]


def _measured(**fields: Any) -> Any:  # noqa: ANN401 - a configuration, or why there is none
    """A measured run that meets every other requirement: reportable, unless ``fields`` say."""
    plain = _config()
    assert isinstance(plain, RunConfig), plain
    pinned = plain.models.model_copy(
        update={"reviewers": {"electrical": "claude-opus-5-5", "design": "claude-opus-5-5"}}
    )
    kind = {} if "ablation" in fields else {"reportable": True}
    return _config(models=pinned, harness=CLEAN_HARNESS, design_review="observe", **kind, **fields)


def test_the_evaluation_registers_the_rule() -> None:
    rule = getattr(evaluation_requirements, "no_research_for_measured_or_held_out_runs", None)
    assert rule is not None, "the evaluation has no rule about research"
    assert rule in evaluation_requirements.REQUIREMENTS


@pytest.mark.usefixtures("every_value_built")
@pytest.mark.parametrize("new_run", [True, False])
@pytest.mark.parametrize("value", NOT_OFF)
@pytest.mark.parametrize(
    ("fields", "kind"),
    [({}, "a reportable run"), ({"ablation": True}, "an ablation run")],
)
def test_a_measured_run_that_researches_is_refused_at_its_start_and_at_every_resume(
    fields: dict[str, Any], kind: str, value: str, new_run: bool
) -> None:
    researching = _measured(research=value, **fields)
    assert isinstance(researching, RunConfig), researching
    refused = _refusals(researching, new_run=new_run)
    assert len(refused) == 1, refused
    assert refused[0].startswith(f"{kind} researches nothing: research: off, here {value}")
    quiet = _measured(research="off", **fields)
    assert isinstance(quiet, RunConfig), quiet
    assert _refusals(quiet, new_run=new_run) == []


@pytest.mark.usefixtures("every_value_built")
@pytest.mark.parametrize("value", NOT_OFF)
def test_a_run_that_names_held_out_roots_and_researches_is_refused_though_it_is_not_measured(
    value: str, tmp_path: Path
) -> None:
    # A root outside any tier-set store: no other rule of the evaluation speaks of it.
    root = tmp_path / "kept-apart"
    root.mkdir()
    named = str(Path(root).resolve())
    researching = _config(research=value, held_out=(named,))
    assert isinstance(researching, RunConfig), researching
    refused = _refusals(researching)
    assert len(refused) == 1, refused
    assert refused[0].startswith(
        f"a run that names held-out roots researches nothing: research: off, here {value}"
    )
    quiet = _config(research="off", held_out=(named,))
    assert isinstance(quiet, RunConfig), quiet
    assert _refusals(quiet) == []


@pytest.mark.usefixtures("every_value_built")
@pytest.mark.parametrize("value", NOT_OFF)
def test_a_run_that_is_neither_is_the_product_s_and_is_not_held_to_the_rule(value: str) -> None:
    ordinary = _config(research=value)
    assert isinstance(ordinary, RunConfig), ordinary
    assert not ordinary.reportable and not ordinary.ablation and not ordinary.held_out
    assert _refusals(ordinary) == []
