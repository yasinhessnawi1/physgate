"""``review_repair_resumes`` is a run parameter a file may leave out, and left out changes nothing.

A run may name ``review_repair_resumes: 1``: each of its reviews whose verdict was refused is then
resumed once, the same session told why, as the injected-error instrument's reviews have been
since it was adopted there. A parameters file that names none, or names it null, resumes nothing:
the recorded configuration, and every digest of it, is byte for byte what it was before the field
existed, and so is a run recorded before it. A file that names it records it, and a resume under
another value is refused. A value no reviewer could run under is refused when the run is
configured, and so is the parameter on a run that reviews nothing.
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
    _args,
    _exit,
    calls,  # noqa: F401 - the fixture, named by the tests that take it
)
from test_the_plan_review_s_effort_and_output_limit_are_optional_recorded_parameters import (
    PLAIN_SHA256,
    REVIEWING_BYTES,
    REVIEWING_SHA256,
    _Building,
    _reviewing,
    rubrics,  # noqa: F401 - the fixture, named by the tests that use it
)

from physgate.orchestrator import run_config
from physgate.orchestrator.credentials import Credential
from physgate.orchestrator.exceptions import RunConfigError
from physgate.orchestrator.run_config import (
    RunConfig,
    load_run_config,
    require_recorded,
    write_run_config,
)
from physgate.reviewers.claude import ReviewerSetup

NAME = "review_repair_resumes"


def _setup(config: RunConfig, tmp_path: Path) -> ReviewerSetup:
    return ReviewerSetup.of_run(
        config,
        review_root=tmp_path / "rs",
        repo=tmp_path / "target",
        install_bin=tmp_path / "install" / "bin" / "x",
        binary="claude",
        base_url=None,
        credential=Credential(mode="api_key", secret="not-a-key"),
        library=tmp_path / "harness",
    )


# --- the field -------------------------------------------------------------------------------


def test_it_is_a_field_with_no_default_that_a_file_naming_none_leaves_at_none() -> None:
    field = RunConfig.model_fields.get(NAME)
    assert field is not None, f"the run's configuration has no {NAME}"
    assert field.is_required()
    named = getattr(run_config, "review_repairs_named", None)
    assert named is not None, "nothing reads a parameters file that leaves it out"
    assert named({"effort": "high"}) == {"effort": "high", NAME: None}
    # What a file names is kept, to be judged with the rest of the configuration.
    assert named({NAME: 1}) == {NAME: 1}


# --- left out, nothing recorded changes --------------------------------------------------------


def test_left_out_the_recorded_form_and_digest_are_as_before() -> None:
    plain = make_config(harness=CLEAN_HARNESS, tool_search="offered", python_bytecode="written")
    assert plain.sha256() == PLAIN_SHA256
    reviewing = _reviewing()
    assert isinstance(reviewing, RunConfig), reviewing
    assert reviewing.canonical_bytes() == REVIEWING_BYTES
    assert reviewing.sha256() == REVIEWING_SHA256
    assert NAME.encode() not in reviewing.canonical_bytes()


def test_a_run_recorded_before_the_field_reads_as_none_with_its_digest(tmp_path: Path) -> None:
    path = tmp_path / "run.json"
    path.write_bytes(REVIEWING_BYTES)
    loaded = outcome_of(lambda: load_run_config(path))
    assert isinstance(loaded, RunConfig), loaded
    assert getattr(loaded, NAME, "absent") is None
    assert loaded.canonical_bytes() == REVIEWING_BYTES
    assert loaded.sha256() == REVIEWING_SHA256


def test_left_out_a_run_s_reviewers_resume_nothing(tmp_path: Path) -> None:
    assert _setup(make_config(), tmp_path).repair_resumes == 0


# --- named, recorded and held ------------------------------------------------------------------


def test_named_it_is_recorded_read_back_part_of_the_digest_and_given_to_the_reviewers(
    tmp_path: Path,
) -> None:
    named = _reviewing(**{NAME: 1})
    assert isinstance(named, RunConfig), named
    assert b'"review_repair_resumes":1' in named.canonical_bytes()
    assert named.sha256() != REVIEWING_SHA256
    path = tmp_path / "run.json"
    write_run_config(path, named)
    loaded = load_run_config(path)
    assert getattr(loaded, NAME) == 1 and loaded.sha256() == named.sha256()
    assert _setup(loaded, tmp_path).repair_resumes == 1
    with pytest.raises(RunConfigError) as refused:
        require_recorded(path, _reviewing())
    assert NAME in refused.value.context["changed"]


@pytest.mark.parametrize("value", [0, 2, -1, True, "1", 1.0])
def test_a_value_no_review_could_run_under_is_refused(value: object) -> None:
    refused = _reviewing(**{NAME: value})
    assert not isinstance(refused, RunConfig), value
    assert NAME in str(refused), refused


def test_on_a_run_that_reviews_nothing_it_is_refused() -> None:
    nothing = {"reviewers": "off", "ablation": True, "harness": CLEAN_HARNESS}
    refused = outcome_of(lambda: make_config(**nothing, **{NAME: 1}))
    assert not isinstance(refused, RunConfig), refused
    assert NAME in str(refused) and "reviews nothing" in str(refused), refused
    # Left out, a run that reviews nothing is the configuration it always was.
    assert isinstance(outcome_of(lambda: make_config(**nothing)), RunConfig)


# --- through the command -------------------------------------------------------------------------


def _recorded(tmp_path: Path, params: dict[str, Any], reviewer: _Building) -> bytes:
    assert _exit(_args(tmp_path, params), reviewer) == 0
    return (tmp_path / "run" / "run.json").read_bytes()


@pytest.mark.usefixtures("rubrics")
def test_a_parameters_file_without_it_runs_and_records_as_before(
    tmp_path: Path,
    calls: Calls,  # noqa: F811 - the imported fixture, by its name
) -> None:
    params = {k: v for k, v in REVIEWING.items() if k != NAME}
    reviewer = _Building()
    assert NAME.encode() not in _recorded(tmp_path, params, reviewer)
    [plan], [role] = reviewer.built, reviewer.roles
    assert plan._setup.repair_resumes == 0 and role._setup.repair_resumes == 0


@pytest.mark.usefixtures("rubrics")
def test_a_parameters_file_naming_it_gives_every_reviewer_one_resume(
    tmp_path: Path,
    calls: Calls,  # noqa: F811 - the imported fixture, by its name
) -> None:
    reviewer = _Building()
    recorded = _recorded(tmp_path, {**REVIEWING, NAME: 1}, reviewer)
    assert b'"review_repair_resumes":1' in recorded
    [plan], [role] = reviewer.built, reviewer.roles
    assert plan._setup.repair_resumes == 1 and role._setup.repair_resumes == 1
