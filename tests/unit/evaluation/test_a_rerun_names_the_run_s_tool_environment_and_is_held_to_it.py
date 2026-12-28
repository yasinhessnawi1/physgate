"""A rerun names the recorded run's tools as a person would, and is made on the same tools only.

A run's record holds what its tool environment and its role interpreter measured as. The
parameters ``decompose`` takes hold only their names: the interpreter, the roots and the native
tools by path, and the role interpreter by its path. The rerun's parameters are those names. What
they lead to is held to the record before anything is driven, since a rerun on other tools is a
second run, not a rerun.
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
from pathlib import Path
from typing import Any

import pytest
from observe_rig import fake_run, target_repo

from physgate.evaluation.observe import rerun as rerun_module
from physgate.evaluation.observe.exceptions import RerunError
from physgate.evaluation.observe.manifest import read_manifest
from physgate.evaluation.observe.rerun import Comparison, RerunPlan, rerun
from physgate.orchestrator.cli import _harness_root
from physgate.orchestrator.dispatch import probe_interpreter
from physgate.orchestrator.role_python import measure as measure_role_python
from physgate.orchestrator.tool_environment import NamedToolEnvironment, measure_named

BRIEF = "Build two modules.\n"


@pytest.fixture(autouse=True)
def scripted_endpoint(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "http://127.0.0.1:9")


@pytest.fixture
def places(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    """What the hold asked the places a tool environment may not lie in for.

    The answer is stood in: this test's own directory lies in the machine's temporary files,
    which are one of those places.
    """
    asked: list[dict[str, Any]] = []

    def forbidden(**named: Any) -> dict[str, Path]:  # noqa: ANN401
        asked.append(named)
        return {}

    monkeypatch.setattr(rerun_module, "forbidden_places", forbidden)
    return asked


def _program(path: Path, says: str) -> None:
    path.write_text(f"#!/bin/sh\nprintf '%s\\n' '{says}'\n")
    path.chmod(0o755)


def _tools(tmp_path: Path) -> dict[str, Any]:
    """A stand-in environment's tree, and how a run's parameters name it."""
    root = Path(os.path.realpath(tmp_path)) / "tools" / "env"
    (root / "bin").mkdir(parents=True)
    (root / "lib").mkdir()
    _program(root / "bin" / "python3", _answer(root))
    _program(root / "bin" / "avr-gcc", "avr-gcc (GCC) 7.3.0")
    (root / "lib" / "margins.py").write_text("def margin(): return 1\n")
    return {
        "interpreter": str(root / "bin" / "python3"),
        "roots": [str(root)],
        "native": {"avr-gcc": str(root / "bin" / "avr-gcc")},
    }


def _answer(root: Path, version: str = "3.12.9") -> str:
    where = ("prefix", "base_prefix", "exec_prefix", "base_exec_prefix")
    return json.dumps(
        {
            "version": version,
            **dict.fromkeys(where, str(root)),
            "path": [str(root / "lib")],
            "physgate": False,
            "distributions": [["control", "0.10.1"]],
        }
    )


def _recorded(tmp_path: Path, **overrides: Any) -> tuple[Path, Path, Path]:  # noqa: ANN401
    """A recorded run, its target and its brief."""
    brief = tmp_path / "brief.md"
    brief.write_text(BRIEF)
    repo = target_repo(tmp_path)
    digest = hashlib.sha256(BRIEF.encode()).hexdigest()
    run = fake_run(tmp_path, "run-a", repo, overrides={"brief_sha256": digest, **overrides})
    return run, repo, brief


def _drive(tmp_path: Path, run: Path, repo: Path, brief: Path) -> RerunPlan:
    """The plan a rerun of ``run`` is driven with, or the refusal."""

    class Driven(Exception):  # noqa: N818 - carries the plan out, and is no error
        pass

    def driver(plan: RerunPlan) -> None:
        raise Driven(plan)

    found: Comparison | None = None
    try:
        found = rerun(
            run,
            brief=brief,
            run_id="run-r",
            run_dir=tmp_path / "elsewhere" / "run-r",
            target=repo,
            install=tmp_path / "install",
            review_root=tmp_path / "review-scratch",
            driver=driver,
        )
    except Driven as driven:
        (plan,) = driven.args
        assert isinstance(plan, RerunPlan)
        return plan
    raise AssertionError(found)


def test_the_parameters_hold_the_names_a_person_gives_and_no_measurement(
    tmp_path: Path, places: list[dict[str, Any]]
) -> None:
    named = _tools(tmp_path)
    measured = measure_named(named, forbidden={})
    python = measure_role_python(named["interpreter"], probe=probe_interpreter, harness=None)
    made = _recorded(tmp_path, tool_environment=measured, role_python=python)
    params = json.loads(json.dumps(_drive(tmp_path, *made).params()))
    assert params["tool_environment"] == named
    assert params["role_python"] == named["interpreter"]
    # What decompose makes of them is what the run recorded.
    NamedToolEnvironment.model_validate(params["tool_environment"], strict=False)
    assert measure_named(params["tool_environment"], forbidden={}) == measured
    assert len(places) == 1


def test_a_run_that_names_no_tools_is_made_again_with_none(tmp_path: Path) -> None:
    params = _drive(tmp_path, *_recorded(tmp_path)).params()
    assert params["tool_environment"] is None
    assert params["role_python"] is None


def test_a_rerun_on_a_changed_tool_environment_is_refused_before_it_is_driven(
    tmp_path: Path, places: list[dict[str, Any]]
) -> None:
    named = _tools(tmp_path)
    made = _recorded(tmp_path, tool_environment=measure_named(named, forbidden={}))
    _drive(tmp_path, *made)  # unchanged, it is driven
    (Path(named["roots"][0]) / "lib" / "margins.py").write_text("def margin(): return 20\n")
    with pytest.raises(RerunError, match="tool environment"):
        _drive(tmp_path, *made)
    # Held clear of the places decompose holds it clear of, the rerun's own among them.
    assert places[-1] == {
        "harness": _harness_root(),
        "install": (tmp_path / "install").resolve(),
        "run_dir": (tmp_path / "elsewhere" / "run-r").resolve(),
        "target": made[1].resolve(),
    }


def test_a_rerun_on_another_role_interpreter_is_refused_before_it_is_driven(
    tmp_path: Path,
) -> None:
    named = _tools(tmp_path)
    python = measure_role_python(named["interpreter"], probe=probe_interpreter, harness=None)
    made = _recorded(tmp_path, role_python=python)
    assert _drive(tmp_path, *made).params()["role_python"] == named["interpreter"]
    root = Path(named["roots"][0])
    _program(root / "bin" / "python3", _answer(root, version="3.13.0"))
    with pytest.raises(RerunError, match="Python") as refused:
        _drive(tmp_path, *made)
    assert refused.value.context["changed"] == "version"


def test_a_real_interpreter_is_named_by_the_path_the_run_named(tmp_path: Path) -> None:
    base = Path(sys.base_prefix) / "bin" / "python3"
    if not base.is_file():
        pytest.skip("this interpreter's base has no python3 by that name")
    python = measure_role_python(str(base), probe=probe_interpreter, harness=None)
    run, repo, brief = _recorded(tmp_path, role_python=python)
    assert read_manifest(run).config.role_python == python
    assert _drive(tmp_path, run, repo, brief).params()["role_python"] == str(base)
