"""The what-if model of a run's exported design lives with the evaluation, and reaches little.

It is the evaluation's model, since it runs only on the evaluation's frozen plant, so it lives
in the evaluation's package (``physgate.evaluation.whole.whatif``). What it may reach is held
here, from its source and from a fresh interpreter that loads its command:

- of the evaluation, its law module and its plant module, and nothing else: not the tier code,
  not the scorer, not the time run that needs numerical libraries;
- of the harness, the what-if package's label, refusal kinds, place rule and setting reader;
- no numerical library, no process, no model client, no network library.

The harness's core reaches the model only through the operator UI's readers, which a row of the
orchestrator's tests holds (no core module imports the evaluation beyond those that did).
"""

from __future__ import annotations

import ast
import json
import subprocess
import sys
from pathlib import Path

import physgate.evaluation.whole.whatif as package

ROOT = Path(package.__file__).parent
#: Of the evaluation, outside this package: the two modules the model computes with.
EVALUATION = {"physgate.evaluation.whole.law", "physgate.evaluation.whole.plant"}
#: Of the harness: the what-if package's label, refusals, place rule and setting reader.
HARNESS = {
    "physgate.whatif.exceptions",
    "physgate.whatif.place",
    "physgate.whatif.record",
    "physgate.whatif.runner",
}
NUMERICAL = ("numpy", "scipy", "control", "matplotlib")
FORBIDDEN = (
    *NUMERICAL,
    "subprocess",
    "multiprocessing",
    "socket",
    "http",
    "urllib",
    "anthropic",
    "openai",
    "claude_agent_sdk",
)


def _imported(path: Path) -> set[str]:
    """Every module the file imports, by its full name; ``from a import b`` as ``a.b``."""
    found: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            found |= {alias.name for alias in node.names}
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            found |= {f"{node.module}.{alias.name}" for alias in node.names}
    return found


def test_the_package_s_files_are_the_ones_listed() -> None:
    assert sorted(p.name for p in ROOT.rglob("*") if p.is_file() and p.suffix != ".pyc") == [
        "README.md",
        "__init__.py",
        "__main__.py",
        "cli.py",
        "whole_design.py",
    ]


def test_of_the_evaluation_it_imports_its_law_and_plant_and_of_the_harness_the_what_if_s_own() -> (
    None
):
    imported = set().union(*(_imported(path) for path in ROOT.glob("*.py")))
    # Its own modules aside: ``from physgate.evaluation.whole.whatif.cli import main`` and the like.
    outside = {
        name
        for name in imported
        if name.startswith("physgate.") and not name.startswith("physgate.evaluation.whole.whatif")
    }
    assert {n for n in outside if n.startswith("physgate.evaluation")} == EVALUATION
    of_harness = {n for n in outside if not n.startswith("physgate.evaluation")}
    assert of_harness, "the model shares the what-if package's label and refusals"
    for name in of_harness:
        assert any(name == h or name.startswith(f"{h}.") for h in HARNESS), name
    for name in imported:
        assert name.split(".")[0] not in FORBIDDEN, name


def test_a_process_that_loads_its_command_loads_no_numerical_library_and_no_tier_code() -> None:
    code = (
        "import json, sys; import physgate.evaluation.whole.whatif.cli; "
        "print(json.dumps(sorted(sys.modules)))"
    )
    done = subprocess.run(  # noqa: S603 - the test interpreter, loading the command
        [sys.executable, "-I", "-c", code], capture_output=True, text=True, check=False
    )
    assert done.returncode == 0, done.stderr
    loaded = set(json.loads(done.stdout))
    assert "physgate.evaluation.whole.whatif.whole_design" in loaded
    of_evaluation = {n for n in loaded if n.startswith("physgate.evaluation")}
    assert of_evaluation == {
        "physgate.evaluation",
        "physgate.evaluation.whole",
        "physgate.evaluation.whole.whatif",
        "physgate.evaluation.whole.whatif.cli",
        "physgate.evaluation.whole.whatif.whole_design",
        *EVALUATION,
    }
    assert sorted({n.split(".")[0] for n in loaded} & set(NUMERICAL)) == []
    assert not {n for n in loaded if n.startswith(("physgate.evaluation.tiers", "physgate.gaps"))}
