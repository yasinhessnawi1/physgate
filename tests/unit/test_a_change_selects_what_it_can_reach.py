"""``scripts/affected.py``: what a change can reach, for the fast loop and the UI gate.

The check script skips the operator UI's gate on this script's word, so a wrong "no" is a gate
that did not run. Every case here that expects a "no" is paired with a near one that must say
yes.
"""

from __future__ import annotations

import os
import re
import subprocess
from functools import cache
from pathlib import Path

import affected
import pytest

HOOK_TEST = "tests/unit/hooks/test_the_shell_splitter_finds_commands_not_text.py"
POWER_TEST = "tests/unit/gate/test_check_4_refuses_a_supply_its_consumers_exceed.py"


def test_a_changed_module_selects_the_tests_whose_imports_reach_it() -> None:
    picked = affected.tests_for(["src/physgate/gate/check_power.py"])
    assert picked is not None
    assert POWER_TEST in picked
    assert HOOK_TEST not in picked


def test_a_change_reaches_through_a_chain_of_imports() -> None:
    # The shell splitter's test imports the shell module, which imports the hooks' exceptions.
    picked = affected.tests_for(["src/physgate/hooks/exceptions.py"])
    assert picked is not None
    assert HOOK_TEST in picked


def test_a_test_tree_helper_selects_the_tests_that_import_it_by_its_bare_name() -> None:
    picked = affected.tests_for(["tests/unit/hooks/hook_helpers.py"])
    assert picked is not None
    assert "tests/unit/hooks/test_a_reviewer_reads_only_beneath_its_allowance.py" in picked
    assert POWER_TEST not in picked


def test_a_test_that_needs_the_evaluation_environment_is_never_named_to_the_default_one() -> None:
    # Pytest collects a file named on its command line whatever its exclusions say, and the
    # scorers' tests cannot import in the default environment.
    picked = affected.tests_for(["src/physgate/hooks/withheld.py"])
    assert picked is not None
    assert picked, "the change reaches tests in the default environment"
    assert not [test for test in picked if test.startswith("tests/scoring/")]
    left = affected.left_to_the_full_check(["src/physgate/hooks/withheld.py"])
    assert left and all(test.startswith("tests/scoring/") for test in left)


def test_a_changed_test_selects_itself() -> None:
    assert affected.tests_for([HOOK_TEST]) == [HOOK_TEST]


def test_a_file_that_is_not_python_selects_the_tests_that_name_its_directory() -> None:
    picked = affected.tests_for(["experiments/R-OP-01/README.md"])
    assert picked is not None
    assert "tests/test_frozen_tree_fence.py" in picked


@pytest.mark.parametrize(
    ("changed", "reader"),
    [
        (".env.example", "tests/unit/test_every_flag_is_a_required_recorded_run_parameter.py"),
        (
            "src/physgate/build/drawings/iso286.json",
            "tests/unit/drawings/"
            "test_the_fit_table_names_its_sources_and_is_refused_when_its_cells_disagree.py",
        ),
    ],
)
def test_a_file_that_is_not_python_selects_the_tests_that_name_it(
    changed: str, reader: str
) -> None:
    picked = affected.tests_for([changed])
    assert picked is not None
    assert reader in picked
    assert HOOK_TEST not in picked


def test_a_file_a_helper_names_selects_the_tests_that_import_the_helper(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _tree(tmp_path, monkeypatch)
    assert affected.tests_for(["tests/unit/a/rows.csv"]) == ["tests/unit/a/test_by_helper.py"]
    # Named by a module of the package, beside it.
    assert affected.tests_for(["src/pkg/table.csv"]) == ["tests/unit/a/test_by_module.py"]


def test_a_file_a_module_of_another_tree_names_selects_the_tests_that_import_the_module(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _tree(tmp_path, monkeypatch)
    # The module in between names nothing, and no test names the file or its folder.
    assert affected.tests_for(["library/a/limits.toml"]) == ["tests/unit/a/test_by_reader.py"]
    assert affected.tests_for(["library/a/tool.toml"]) == ["tests/unit/a/test_by_script.py"]


def test_a_changed_bounds_table_selects_the_gate_tests_that_load_it() -> None:
    picked = affected.tests_for(["knowledge/electrical/bounds.toml"])
    assert picked is not None
    assert "tests/unit/gate/test_check_1_judges_an_uncatalogued_name_by_its_suffix.py" in picked
    assert HOOK_TEST not in picked


def test_a_file_no_test_names_selects_everything_unless_it_is_a_document(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _tree(tmp_path, monkeypatch)
    named = "tests/unit/a/rows.csv"
    assert affected.tests_for([named, "a-new-file.toml"]) is None
    assert affected.tests_for([named, "new-folder/data.csv"]) is None
    for document in ("NOTES.md", "LICENSE", "new-folder/notes.md"):
        assert affected.tests_for([document]) == []
    # A document a helper names reaches the tests that name it themselves, and no others.
    assert affected.tests_for(["GUIDE.md"]) == ["tests/unit/a/test_other.py"]
    # A file only a test of another environment names is placed: the full check runs that test.
    assert affected.tests_for(["tests/scoring/curve.csv"]) == []
    assert affected.left_to_the_full_check(["tests/scoring/curve.csv"]) == [
        "tests/scoring/test_curve.py"
    ]


def _tree(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A small tree of its own for the selection, in place of this repository's."""
    files = {
        "src/pkg/__init__.py": "",
        "src/pkg/table.py": 'TABLE = "table.csv"\n',
        "src/pkg/limits.py": 'LIMITS = "limits.toml"\n',
        "src/pkg/reader.py": "import pkg.limits\n",
        "scripts/tool.py": 'SETTINGS = "tool.toml"\n',
        "tests/conftest.py": "",
        "tests/unit/a/rows_helper.py": 'ROWS, GUIDE = "rows.csv", "GUIDE.md"\n',
        "tests/unit/a/test_by_helper.py": "import rows_helper\n",
        "tests/unit/a/test_by_module.py": "import pkg.table\n",
        "tests/unit/a/test_by_reader.py": "import pkg.reader\n",
        "tests/unit/a/test_by_script.py": "import tool\n",
        "tests/unit/a/test_other.py": 'GUIDE = "GUIDE.md"\n',
        "tests/scoring/test_curve.py": 'CURVE = "curve.csv"\n',
    }
    for name, text in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text)
    monkeypatch.setattr(affected, "REPO", root)
    for cached in (affected._graph, affected._closure, affected._text):
        monkeypatch.setattr(affected, cached.__name__, cache(cached.__wrapped__))


@pytest.mark.parametrize(
    "changed",
    [
        "tests/conftest.py",
        "tests/harness_pin.py",
        "pyproject.toml",
        "uv.lock",
        ".python-version",
        "scripts/affected.py",
        "src/physgate/gate/a_module_that_was_deleted.py",
    ],
)
def test_shared_fixtures_the_environment_or_a_deleted_module_select_everything(
    changed: str,
) -> None:
    assert affected.tests_for([HOOK_TEST, changed]) is None


@pytest.mark.parametrize(
    "changed",
    [
        "tests/unit/ui/test_every_response_forbids_storing_it.py",
        "tests/integration/hooks/anything.py",
        "experiments/R-OP-01/README.md",
        "desktop/src-tauri/src/main.rs",
        "src/physgate/bypass_corpus.py",
    ],
)
def test_the_ui_gate_is_skipped_only_for_a_change_that_cannot_reach_it(changed: str) -> None:
    assert affected.ui_affected([changed]) is None


@pytest.mark.parametrize(
    "changed",
    [
        "ui/src/main.tsx",
        "src/physgate/ui/server.py",
        "src/physgate/state/store.py",
        "src/physgate/cli.py",
        "tests/ui_rig.py",
        "scripts/check-ui.sh",
        "scripts/affected.py",
        "pyproject.toml",
        "knowledge/README.md",
        "a-new-top-level-file",
        "tests/ui_concepts_rig.py",
        "src/physgate/concepts/propose.py",
        "tests/unit/concepts/concepts_rig.py",
        "tests/unit/drawings/plate_drawing/plate.svg",
        "tests/unit/drawings/plate_drawing/plate.result.json",
        "tests/unit/schematics/fixtures/sensor_wiring.svg",
    ],
)
def test_the_ui_gate_runs_for_a_change_that_can_reach_it(changed: str) -> None:
    reason = affected.ui_affected(["src/physgate/bypass_corpus.py", changed])
    assert reason is not None
    assert changed in reason


def test_every_python_file_the_browser_tests_start_can_reach_the_ui_gate() -> None:
    ui = affected.REPO / "ui"
    started = {
        found
        for path in [*(ui / "e2e").glob("*.ts"), ui / "playwright.config.ts"]
        for found in re.findall(r"\b(?:tests|scripts|src)/[\w/]+\.py\b", path.read_text())
    }
    assert {"tests/ui_e2e_runs.py", "tests/ui_concepts_rig.py"} <= started
    for script in sorted(started):
        assert affected.ui_affected([script]) is not None, script


def test_a_failure_to_read_the_change_runs_the_ui_gate(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def broken() -> list[str]:
        msg = "no base"
        raise affected.AffectedError(msg)

    monkeypatch.setattr(affected, "changed_files", broken)
    assert affected.main(["ui"]) == 0
    assert affected.main(["tests"]) == 0
    assert capsys.readouterr().out.splitlines()[-1] == "tests"


def test_skip_has_an_exit_code_no_crash_can_give() -> None:
    assert affected.NOT_AFFECTED not in {0, 1, 2}


def _git(repo: Path, *args: str) -> str:
    env = {"PATH": os.environ["PATH"], "HOME": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
    identity = ["-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false"]
    done = subprocess.run(
        ["git", *identity, "-C", str(repo), *args],
        capture_output=True,
        text=True,
        check=True,
        env=env,
    )
    return done.stdout


def test_the_change_is_committed_uncommitted_and_untracked_files_since_the_merge_base(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "master")
    for name in ("kept", "edited", "committed"):
        (repo / name).write_text("0\n")
    _git(repo, "add", ".")
    _git(repo, "commit", "-q", "-m", "base")
    _git(repo, "switch", "-q", "-c", "work")
    (repo / "committed").write_text("1\n")
    _git(repo, "commit", "-q", "-am", "work")
    (repo / "edited").write_text("1\n")
    (repo / "untracked").write_text("1\n")
    monkeypatch.setattr(affected, "REPO", repo)
    monkeypatch.setenv("PHYSGATE_CHECK_BASE", "master")
    monkeypatch.setenv("HOME", os.devnull)
    assert affected.changed_files() == ["committed", "edited", "untracked"]
