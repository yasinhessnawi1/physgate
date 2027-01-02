"""CI runs the tests in legs of whole files. Every file is on exactly one, and each leg is run."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import suite_shard

ROOT = Path(__file__).resolve().parents[3]
WORKFLOW = (ROOT / ".github" / "workflows" / "check.yml").read_text()


def _job(name: str) -> str:
    """One job's own lines of the workflow."""
    found = re.search(rf"^  {name}:\n((?:    .*\n|\n)+)", WORKFLOW, re.MULTILINE)
    assert found is not None, name
    return found.group(1)


@pytest.mark.parametrize("suite", ["tests", "scoring"])
def test_the_legs_the_workflow_runs_hold_every_file_once(suite: str) -> None:
    listed = re.search(r"shard: \[(.*)\]", _job(suite))
    assert listed is not None
    legs = re.findall(r'"(\d+)/(\d+)"', listed.group(1))
    counts = {int(count) for _, count in legs}
    assert len(counts) == 1, legs
    count = counts.pop()
    assert [int(index) for index, _ in legs] == list(range(count))
    files = suite_shard.test_files(suite)
    dealt = [name for index in range(count) for name in suite_shard.shard(files, index, count)]
    assert sorted(dealt) == files
    assert f"suite_shard.py VERIFY {suite} {count}\n" in _job("static")


@pytest.mark.parametrize("suite", ["tests", "scoring"])
def test_each_leg_is_told_which_one_it_is(suite: str) -> None:
    assert f"PHYSGATE_{suite.upper()}_SHARD: ${{{{ matrix.shard }}}}\n" in _job(suite)


def test_the_two_suites_share_no_file_and_this_file_is_in_the_first() -> None:
    tests, scoring = (set(suite_shard.test_files(suite)) for suite in ("tests", "scoring"))
    assert scoring
    assert not tests & scoring
    assert Path(__file__).resolve().relative_to(ROOT).as_posix() in tests


def test_a_folder_pytest_does_not_go_into_is_left_out(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "pyproject.toml").write_text(
        '[tool.pytest.ini_options]\nnorecursedirs = ["scoring", ".venv-*"]\n'
    )
    for name in (
        "a/test_x.py",
        "a/y_test.py",
        "a/helper.py",
        "scoring/test_z.py",
        ".venv-1/test_v.py",
    ):
        path = tmp_path / "tests" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("")
    monkeypatch.setattr(suite_shard, "ROOT", tmp_path)
    assert suite_shard.test_files("tests") == ["tests/a/test_x.py", "tests/a/y_test.py"]
    assert suite_shard.test_files("scoring") == ["tests/scoring/test_z.py"]
