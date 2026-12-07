"""The plan review's effort and output limit are run parameters a file may leave out.

``plan_review_effort`` and ``plan_review_max_output_tokens`` bound the plan's review alone. A
parameters file that names neither, or names either as null, leaves the plan's review at the
run's own ``effort`` and ``max_output_tokens``: its recorded configuration, and every digest of
it, is byte for byte what it was before the fields existed. A file that names either records it,
and a resume under another value is refused. A value the run could not run under is refused when
the run is configured, and so is either bound on a run that reviews no plan.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from design_review_rig import outcome_of
from orch_helpers import CLEAN_HARNESS, make_config
from test_decompose_reviews_the_plan_before_it_writes_anything import (
    REVIEWING,
    Calls,
    StandIn,
    _args,
    _exit,
    _nothing_recorded,
    _verdict,
    calls,  # noqa: F401 - the fixture, named by the tests that take it
)

import physgate.reviewers.claude as claude
from physgate.orchestrator.exceptions import RunConfigError
from physgate.orchestrator.run_config import (
    ModelStrings,
    RunConfig,
    load_run_config,
    plan_review_bounds_named,
    require_recorded,
    write_run_config,
)
from physgate.reviewers.claude import ClaudeReviewer, claude_reviewers, design_reviewer
from physgate.reviewers.rubric import Rubric

NAMES = ("plan_review_effort", "plan_review_max_output_tokens")
MODELS = ModelStrings(
    decomposition="claude-sonnet-5",
    roles={"electrical": "claude-sonnet-5"},
    reviewers={"electrical": "claude-opus-5-5", "design": "claude-opus-5-5"},
)
#: Taken on master before the fields existed: the plain configuration's digest, and a run that
#: reviews its plan, by its bytes and its digest.
PLAIN_SHA256 = "c1f3ab6192f60f8c1a81549b0386a23895b0e3984fe596557e3d7583befdb6d3"
REVIEWING_SHA256 = "e49958c26553c3086a76f9df4ca21e0d041e29949aa7ff97af675807b59b8aa3"
REVIEWING_BYTES = (
    b'{"run_id":"run-1","seed":7,"brief_sha256":"' + b"a" * 64 + b'","gate_mode":"on",'
    b'"models":{"decomposition":"claude-sonnet-5","roles":{"electrical":"claude-sonnet-5"},'
    b'"reviewers":{"electrical":"claude-opus-5-5","design":"claude-opus-5-5"}},'
    b'"bounds":{"binary_max_retries":0,"session_wall_clock_s":120.0,"session_max_turns":20,'
    b'"infra_retry_delays_s":[]},"token_ceiling":100000,"claude_version":"2.1.272",'
    b'"target_head":"' + b"b" * 40 + b'","endpoint":"default","auth":"api_key",'
    b'"reportable":false,"harness":{"commit":"' + b"c" * 40 + b'","clean":true,'
    b'"uncommitted_sha256":null},"effort":"high","max_output_tokens":64000,'
    b'"thinking_display":"summarized","escalation_backend":"rules","design_review":"on",'
    b'"tool_search":"denied","python_bytecode":"not_written"}\n'
)


def _config(**fields: Any) -> Any:  # noqa: ANN401 - a configuration, or why there is none
    return outcome_of(lambda: make_config(**fields))


def _reviewing(**fields: Any) -> Any:  # noqa: ANN401 - as for _config
    return _config(harness=CLEAN_HARNESS, models=MODELS, design_review="on", **fields)


# --- the fields ------------------------------------------------------------------------------


@pytest.mark.parametrize("name", NAMES)
def test_each_is_a_field_with_no_default_that_null_leaves_the_run_s(name: str) -> None:
    field = RunConfig.model_fields.get(name)
    assert field is not None, f"the run's configuration has no {name}"
    assert field.is_required()
    assert getattr(_reviewing(**{name: None}), name) is None


def test_a_parameters_file_that_names_neither_reads_as_the_run_s_own() -> None:
    assert plan_review_bounds_named({"effort": "high"}) == {
        "effort": "high",
        "plan_review_effort": None,
        "plan_review_max_output_tokens": None,
    }
    # What a file names is kept, to be judged with the rest of the configuration.
    named = {"plan_review_effort": "medium", "plan_review_max_output_tokens": "x"}
    assert plan_review_bounds_named(named) == named


# --- left at the run's own, nothing recorded changes -----------------------------------------


def test_at_the_run_s_own_the_recorded_form_and_digest_are_as_before() -> None:
    plain = make_config(harness=CLEAN_HARNESS, tool_search="offered", python_bytecode="written")
    assert plain.sha256() == PLAIN_SHA256
    reviewing = _reviewing()
    assert isinstance(reviewing, RunConfig), reviewing
    assert reviewing.canonical_bytes() == REVIEWING_BYTES
    assert reviewing.sha256() == REVIEWING_SHA256
    assert b"plan_review" not in reviewing.canonical_bytes()


def test_a_run_recorded_before_the_fields_reads_as_the_run_s_own_with_its_digest(
    tmp_path: Path,
) -> None:
    path = tmp_path / "run.json"
    path.write_bytes(REVIEWING_BYTES)
    loaded = outcome_of(lambda: load_run_config(path))
    assert isinstance(loaded, RunConfig), loaded
    assert (loaded.plan_review_effort, loaded.plan_review_max_output_tokens) == (None, None)
    assert loaded.canonical_bytes() == REVIEWING_BYTES
    assert loaded.sha256() == REVIEWING_SHA256


# --- named, recorded and held ----------------------------------------------------------------


def test_named_they_are_recorded_read_back_and_part_of_the_digest(tmp_path: Path) -> None:
    named = _reviewing(plan_review_effort="medium", plan_review_max_output_tokens=128000)
    assert isinstance(named, RunConfig), named
    recorded = named.canonical_bytes()
    assert b'"plan_review_effort":"medium"' in recorded
    assert b'"plan_review_max_output_tokens":128000' in recorded
    assert named.sha256() != REVIEWING_SHA256
    path = tmp_path / "run.json"
    write_run_config(path, named)
    loaded = load_run_config(path)
    assert (loaded.plan_review_effort, loaded.plan_review_max_output_tokens) == ("medium", 128000)
    assert loaded.sha256() == named.sha256()


@pytest.mark.parametrize(
    "resumed",
    [
        {"plan_review_effort": "low", "plan_review_max_output_tokens": 128000},
        {"plan_review_effort": "medium", "plan_review_max_output_tokens": 32000},
        {"plan_review_effort": None, "plan_review_max_output_tokens": None},
    ],
)
def test_a_resume_under_other_values_is_refused(tmp_path: Path, resumed: dict[str, Any]) -> None:
    named = _reviewing(plan_review_effort="medium", plan_review_max_output_tokens=128000)
    path = tmp_path / "run.json"
    write_run_config(path, named)
    with pytest.raises(RunConfigError) as refused:
        require_recorded(path, _reviewing(**resumed))
    assert "plan_review" in refused.value.context["changed"]


# --- refused ---------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("plan_review_effort", "extreme"),
        ("plan_review_effort", "High"),
        ("plan_review_effort", ""),
        ("plan_review_effort", True),
        ("plan_review_max_output_tokens", 0),
        ("plan_review_max_output_tokens", -1),
        ("plan_review_max_output_tokens", True),
        ("plan_review_max_output_tokens", "64000"),
        ("plan_review_max_output_tokens", 1.5),
    ],
)
def test_a_value_the_run_could_not_run_under_is_refused(name: str, value: object) -> None:
    refused = _reviewing(**{name: value})
    assert not isinstance(refused, RunConfig), value
    assert name in str(refused), refused


@pytest.mark.parametrize("name", NAMES)
def test_either_on_a_run_that_reviews_no_plan_is_refused(name: str) -> None:
    value: object = "medium" if name == "plan_review_effort" else 32000
    refused = _config(design_review="off", **{name: value})
    assert not isinstance(refused, RunConfig), refused
    assert name in str(refused) and "design_review: off" in str(refused), refused
    # Left at the run's own, a run that reviews no plan is the configuration it always was.
    assert isinstance(_config(design_review="off", **{name: None}), RunConfig)


# --- through the command ---------------------------------------------------------------------


class _Building(StandIn):
    """The stand-in plan reviewer, which also builds the real one from what the command gives."""

    def __init__(self) -> None:
        super().__init__(_verdict())
        self.built: list[ClaudeReviewer] = []
        self.roles: list[ClaudeReviewer] = []

    def factory(self, setup: Any, config: Any) -> StandIn:  # noqa: ANN401
        real = design_reviewer(setup, config)
        assert real is not None
        self.built.append(real)
        role = claude_reviewers(setup)["electrical"]
        assert isinstance(role, ClaudeReviewer)
        self.roles.append(role)
        return super().factory(setup, config)


def _bounds(reviewer: ClaudeReviewer) -> tuple[str, int]:
    return reviewer._setup.effort, reviewer._setup.max_output_tokens


@pytest.fixture
def rubrics(monkeypatch: pytest.MonkeyPatch) -> None:
    def rubric(_library: Path, role: str) -> Rubric:
        return Rubric(role=role, text="r", sha256="0" * 64)

    monkeypatch.setattr(claude, "load_rubric", rubric)


@pytest.mark.usefixtures("rubrics")
def test_a_parameters_file_without_them_runs_and_records_as_before(
    tmp_path: Path,
    calls: Calls,  # noqa: F811 - the imported fixture, by its name
) -> None:
    params = {k: v for k, v in REVIEWING.items() if k not in NAMES}
    reviewer = _Building()
    assert _exit(_args(tmp_path, params), reviewer) == 0
    recorded = (tmp_path / "run" / "run.json").read_bytes()
    assert b"plan_review" not in recorded
    [plan], [role] = reviewer.built, reviewer.roles
    run_wide = (REVIEWING["effort"], REVIEWING["max_output_tokens"])
    assert _bounds(plan) == run_wide
    assert _bounds(role) == run_wide


@pytest.mark.usefixtures("rubrics")
def test_a_parameters_file_naming_them_bounds_the_plan_review_alone(
    tmp_path: Path,
    calls: Calls,  # noqa: F811 - the imported fixture, by its name
) -> None:
    params = {**REVIEWING, "plan_review_effort": "low", "plan_review_max_output_tokens": 128000}
    reviewer = _Building()
    assert _exit(_args(tmp_path, params), reviewer) == 0
    loaded = load_run_config(tmp_path / "run" / "run.json")
    assert (loaded.plan_review_effort, loaded.plan_review_max_output_tokens) == ("low", 128000)
    [plan], [role] = reviewer.built, reviewer.roles
    assert _bounds(plan) == ("low", 128000)
    assert _bounds(role) == (REVIEWING["effort"], REVIEWING["max_output_tokens"])


@pytest.mark.parametrize(
    ("name", "value"),
    [("plan_review_effort", "extreme"), ("plan_review_max_output_tokens", 0)],
)
def test_a_parameters_file_naming_a_value_the_run_cannot_take_is_refused_before_the_call(
    tmp_path: Path,
    calls: Calls,  # noqa: F811 - the imported fixture, by its name
    capsys: pytest.CaptureFixture[str],
    name: str,
    value: object,
) -> None:
    reviewer = StandIn(_verdict())
    assert _exit(_args(tmp_path, {**REVIEWING, name: value}), reviewer) == 2
    assert name in capsys.readouterr().err
    assert calls.made == 0
    _nothing_recorded(tmp_path / "run")


def test_a_parameters_file_naming_a_key_no_run_has_is_refused(
    tmp_path: Path,
    calls: Calls,  # noqa: F811 - the imported fixture, by its name
    capsys: pytest.CaptureFixture[str],
) -> None:
    params = {**REVIEWING, "plan_review_thinking_tokens": 1000}
    assert _exit(_args(tmp_path, params), StandIn(_verdict())) == 2
    assert "plan_review_thinking_tokens" in capsys.readouterr().err
    assert calls.made == 0
    _nothing_recorded(tmp_path / "run")
