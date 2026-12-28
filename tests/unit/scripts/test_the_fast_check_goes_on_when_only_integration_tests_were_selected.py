"""``scripts/check-fast.sh``: a change to integration tests alone still gets its types and lint.

The default run leaves integration rows out, so pytest runs nothing there and says so with exit
code 5. The script goes on only where every selected file holds integration rows, and names them.
It runs here in a folder of its own with a stand-in for ``uv``, whose pytest is the real one.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[3] / "scripts" / "check-fast.sh"

#: Stands in for ``uv``: gives the changed files and the selected tests, runs the real pytest in
#: one process, and writes down every other check it is asked for.
UV = """#!/bin/sh
case "$*" in
  *"affected.py changed") cat "$CALLS/changed"; exit 0 ;;
  *"affected.py tests") cat "$CALLS/changed"; exit 0 ;;
  "run pytest -q -n auto --dist loadgroup "*)
    shift 7; exec "$PYTHON" -m pytest -q -p no:cacheprovider "$@" ;;
  "run pytest "*) shift 2; exec "$PYTHON" -m pytest -p no:cacheprovider "$@" ;;
esac
echo "$*" >> "$CALLS/asked"
"""
SETTINGS = """[pytest]
addopts = --strict-markers -m 'not integration'
markers =
  integration: left out of the default run
"""
INTEGRATION = """import pytest

@pytest.mark.integration
def test_row():
    raise AssertionError("an integration row was run")
"""
FILES = {
    "tests/test_far.py": INTEGRATION,
    "tests/test_far_too.py": INTEGRATION,
    "tests/test_empty.py": "",
    "tests/test_broken.py": "import a_module_that_is_not_there\n",
    "tests/test_near.py": "def test_row():\n    pass\n",
    "tests/test_red.py": "def test_row():\n    assert False\n",
    "tests/test_red_and_far.py": INTEGRATION + "\ndef test_near():\n    assert False\n",
}


def _fast(tmp_path: Path, selected: list[str]) -> tuple[int, str, str]:
    repo, calls = tmp_path / "repo", tmp_path / "calls"
    for folder in (repo / "scripts", repo / "tests", calls):
        folder.mkdir(parents=True)
    shutil.copy(SCRIPT, repo / "scripts")
    (repo / "pytest.ini").write_text(SETTINGS)
    for name, text in FILES.items():
        (repo / name).write_text(text)
    (calls / "uv").write_text(UV)
    (calls / "uv").chmod(0o755)
    (calls / "changed").write_text("\n".join(selected) + "\n")
    done = subprocess.run(
        ["bash", str(repo / "scripts/check-fast.sh")],
        env={
            **os.environ,
            "PATH": f"{calls}:{os.environ['PATH']}",
            "CALLS": str(calls),
            "PYTHON": sys.executable,
        },
        capture_output=True,
        text=True,
        check=False,
    )
    asked = calls / "asked"
    return done.returncode, asked.read_text() if asked.exists() else "", done.stdout + done.stderr


@pytest.mark.parametrize(
    "selected", [["tests/test_far.py"], ["tests/test_far.py", "tests/test_far_too.py"]]
)
def test_integration_files_are_named_and_the_types_and_lint_are_looked_at(
    tmp_path: Path, selected: list[str]
) -> None:
    status, asked, said = _fast(tmp_path, selected)
    assert status == 0, said
    assert "left to the integration run" in said
    for name in selected:
        assert f"    {name}\n" in said
    assert "mypy --strict" in asked and "ruff check" in asked


@pytest.mark.parametrize(
    "selected",
    [
        ["tests/test_empty.py"],
        ["tests/test_far.py", "tests/test_empty.py"],
        ["tests"],
        ["tests/test_broken.py"],
        ["tests/test_red.py", "tests/test_far.py"],
        ["tests/test_red_and_far.py"],
    ],
    ids=["empty", "one-of-two-empty", "whole-suite-broken", "broken", "red", "red-in-one-file"],
)
def test_any_other_run_that_shows_nothing_or_fails_still_stops(
    tmp_path: Path, selected: list[str]
) -> None:
    status, asked, said = _fast(tmp_path, selected)
    assert status == 1, said
    assert "FAILED: tests" in said and "left to the integration run" not in said
    assert asked == ""


def test_a_file_that_runs_rows_beside_an_integration_file_is_as_before(tmp_path: Path) -> None:
    status, asked, said = _fast(tmp_path, ["tests/test_near.py", "tests/test_far.py"])
    assert status == 0, said
    assert "left to the integration run" not in said and "mypy --strict" in asked
