"""``check_entry_files.py`` and ``ctx_mutate.py``: one bad entry or list hides no other.

Each used to stop with a traceback at the first thing it could not take, and what came after was
never looked at. Both run here on a tiny repository of the test's own.
"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "scripts" / "mutation"))

import check_entry_files  # noqa: E402
import ctx_mutate  # noqa: E402
from mutant_repo import baseline, git, mutant, tiny  # noqa: E402


def _listed(repo: Path, name: str, entries: list[dict[str, Any]]) -> str:
    path = repo.parent / name
    path.write_text(json.dumps(entries))
    return str(path)


def _repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    repo = tiny(tmp_path)
    (repo / "notes" / "deep").mkdir(parents=True)
    (repo / "notes" / "deep" / "a.md").write_text("a\n")
    (repo / "tests/unit/sheets").mkdir()
    (repo / "tests/unit/sheets/one.json").write_text("{}\n")
    (repo / "tests/unit/test_sheets.py").write_text(
        'from pathlib import Path\n\nSHEETS = Path(__file__).parent / "sheets"\n'
        "assert (SHEETS / 'one.json').is_file()\n\n\ndef test_sheets():\n    assert SHEETS\n"
    )
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-m", "more")
    (repo / ".venv").symlink_to(sys.prefix)
    monkeypatch.chdir(repo)
    return repo


def test_an_entry_that_names_a_folder_is_checked_with_all_the_folder_holds(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    repo = _repo(tmp_path, monkeypatch)
    as_row = mutant("a", "test_sum.py")
    as_row["tests"].append("notes")
    as_data = mutant("b", "test_sheets.py") | {"data": ["tests/unit/sheets", "notes"]}
    after_a_file = as_data | {"name": "c", "data": ["notes/deep/a.md", "notes", *as_data["data"]]}
    argv = ["x", _listed(repo, "one.json", [as_row, as_data, after_a_file])]
    status = check_entry_files.main(argv)
    said = capsys.readouterr().out
    assert said.splitlines() == ["one.json: 3 entries, 3 sets of files, 0 failures"]
    assert status == 0
    # The folder left out is still missed.
    argv = ["x", _listed(repo, "two.json", [mutant("d", "test_sheets.py")])]
    assert check_entry_files.main(argv) == 1
    assert "does not name 1 file(s) its rows read" in capsys.readouterr().out


def test_a_list_that_cannot_be_checked_fails_and_the_next_is_still_checked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    repo = _repo(tmp_path, monkeypatch)
    gone = mutant("gone", "test_sum.py") | {"file": "src/physgate/gone.py"}
    lists = [
        _listed(repo, "gone.json", [gone]),
        _listed(repo, "short.json", [{"name": "short"}]),
        str(tmp_path / "absent.json"),
        _listed(repo, "good.json", [mutant("good", "test_sum.py")]),
    ]
    assert check_entry_files.main(["x", *lists]) == 1
    said = capsys.readouterr().out
    assert "gone: the find string occurs 0 times" in said
    for name in ("short.json", "absent.json"):
        assert f"{name}: could not be checked" in said
    assert "good.json: 1 entries, 1 sets of files, 0 failures" in said
    assert check_entry_files.main(["x", lists[1]]) == 1, "a list never checked passed"


def test_an_entry_named_as_a_baseline_that_holds_a_change_fails_the_check(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    repo = _repo(tmp_path, monkeypatch)
    true_one = baseline("baseline_first", "test_sum.py")
    assert check_entry_files.main(["x", _listed(repo, "a.json", [true_one])]) == 0
    named = mutant("baseline_sum", "test_sum.py")
    assert check_entry_files.main(["x", _listed(repo, "b.json", [true_one, named])]) == 1
    assert "baseline_sum: named as a baseline, but it holds a change" in capsys.readouterr().out


def _context(
    repo: Path, monkeypatch: pytest.MonkeyPatch, entries: list[dict[str, Any]]
) -> tuple[int | None, dict[str, dict[str, Any]]]:
    """Run the context driver in ``repo``; no folder it made may be left when it ends."""
    made: list[str] = []
    make = tempfile.mkdtemp

    def recorded(*args: Any, **kwargs: Any) -> str:
        made.append(make(*args, **kwargs))
        return made[-1]

    monkeypatch.setattr(tempfile, "mkdtemp", recorded)
    monkeypatch.setattr(ctx_mutate, "WORKTREE", repo)
    out = repo.parent / "out.jsonl"
    monkeypatch.setattr(sys, "argv", ["x", _listed(repo, "ctx.json", entries), str(out)])
    status: int | None = ctx_mutate.main()
    assert made and not [folder for folder in made if Path(folder).exists()]
    return status, {r["name"]: r for r in map(json.loads, out.read_text().splitlines())}


def test_a_stale_context_mutant_is_refused_and_the_ones_after_it_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = _repo(tmp_path, monkeypatch)
    good = mutant("good", "test_sum.py")
    stale = mutant("stale", "test_sum.py", old="    return a * b\n")
    gone = good | {"name": "gone", "file": "src/physgate/gone.py"}
    status, results = _context(repo, monkeypatch, [stale, gone, good])
    assert list(results) == ["baseline", "stale", "gone", "good", "baseline-last"]
    for name in ("stale", "gone"):
        assert results[name]["exit"] == "refused" and results[name]["killed"] is False
        assert "occurs 0 times" in results[name]["first"]
        assert set(results[name]) == set(results["good"])
    assert results["good"]["killed"] is True
    assert status == 1
    status, results = _context(repo, monkeypatch, [good])
    assert status == 0, results


@pytest.mark.parametrize(
    "entry",
    [mutant("survives", "test_sum.py", "    return b + a\n"), mutant("red", "test_red.py")],
    ids=["a-survivor", "a-red-baseline"],
)
def test_the_context_driver_s_exit_status_is_1_unless_all_is_killed_and_green(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, entry: dict[str, Any]
) -> None:
    status, results = _context(_repo(tmp_path, monkeypatch), monkeypatch, [entry])
    assert "baseline-last" in results
    assert status == 1
