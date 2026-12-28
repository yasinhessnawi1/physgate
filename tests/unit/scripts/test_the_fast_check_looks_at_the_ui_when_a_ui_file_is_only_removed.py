"""``scripts/check-fast.sh``: a removed UI file is a changed UI file.

What still imports it breaks, and only the type check over the whole UI can see that. The script
runs here in a folder of its own, with a stand-in for each program it calls that writes down
what it was asked.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[3] / "scripts" / "check-fast.sh"

#: Stands in for ``uv``: gives the changed files and no test, and passes every check.
UV = """#!/bin/sh
case "$*" in
  *"affected.py changed") cat "$CALLS/changed" ;;
esac
"""
#: Stands in for ``pnpm``: writes each call down, and fails the type check when told to.
PNPM = """#!/bin/sh
echo "$*" >> "$CALLS/asked"
[ "$*" != "run typecheck" ] || [ ! -e "$CALLS/broken" ]
"""


def _fast(tmp_path: Path, changed: list[str], *, broken: bool = False) -> tuple[int, str, str]:
    repo, calls = tmp_path / "repo", tmp_path / "calls"
    for folder in (repo / "scripts", repo / "ui/node_modules", repo / "ui/src", calls):
        folder.mkdir(parents=True)
    shutil.copy(SCRIPT, repo / "scripts")
    (repo / "ui/src/kept.tsx").write_text("")
    (repo / "ui/src/kept.css").write_text("")
    for name, text in (("uv", UV), ("pnpm", PNPM)):
        (calls / name).write_text(text)
        (calls / name).chmod(0o755)
    (calls / "changed").write_text("\n".join(changed) + "\n")
    if broken:
        (calls / "broken").touch()
    done = subprocess.run(
        ["bash", str(repo / "scripts/check-fast.sh")],
        env={**os.environ, "PATH": f"{calls}:{os.environ['PATH']}", "CALLS": str(calls)},
        capture_output=True,
        text=True,
        check=False,
    )
    asked = calls / "asked"
    return done.returncode, asked.read_text() if asked.exists() else "", done.stdout + done.stderr


def test_a_removed_ui_file_runs_the_type_check_and_nothing_that_needs_the_file(
    tmp_path: Path,
) -> None:
    status, asked, said = _fast(tmp_path, ["ui/src/removed.tsx"])
    assert asked == "run typecheck\n", said
    assert status == 0, said
    assert "Fast loop passed" in said


def test_a_ui_that_no_longer_type_checks_fails_the_fast_check(tmp_path: Path) -> None:
    status, _, said = _fast(tmp_path, ["ui/src/removed.tsx"], broken=True)
    assert status == 1
    assert "FAILED: ui" in said and "Fast loop passed" not in said


@pytest.mark.parametrize("beside", [[], ["ui/src/removed.tsx"]], ids=["alone", "beside-a-removed"])
def test_a_ui_file_that_is_there_is_checked_as_before(tmp_path: Path, beside: list[str]) -> None:
    status, asked, said = _fast(tmp_path, ["ui/src/kept.css", "ui/src/kept.tsx", *beside])
    assert status == 0, said
    assert asked.splitlines() == [
        "run typecheck",
        "exec eslint --max-warnings 0 src/kept.tsx",
        "exec prettier --check --ignore-unknown src/kept.css src/kept.tsx",
        "exec vitest related --run --passWithNoTests src/kept.css src/kept.tsx",
    ]


def test_a_change_outside_the_ui_runs_nothing_of_it(tmp_path: Path) -> None:
    status, asked, said = _fast(tmp_path, ["README.md", "scripts/ui/notes.md"])
    assert (status, asked) == (0, ""), said
