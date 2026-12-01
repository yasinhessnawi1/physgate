"""Any script is run one way: on the tool environment's interpreter, isolated, quiet, in time.

A module of the drawing package that needs the kernel keeps its script as text and hands it to
``run_script``. A stand-in interpreter that prints how it was called shows what every script
gets: the isolated mode, the script, the helpers' directory first and the caller's arguments
after it, a working directory and a home of its own that are gone afterwards, and no more time
than the caller allowed.
"""

from __future__ import annotations

import json
import stat
from pathlib import Path

import pytest

from physgate.build.drawings.kernel import TIMEOUT_S, KernelError, run_script

#: Prints, after its marker, the arguments it was started with, its directory and its home.
SAYS_HOW_IT_WAS_CALLED = """#!/bin/sh
printf 'CALLED {"argv": ['
separator=''
for argument in "$@"; do printf '%s"%s"' "$separator" "$argument"; separator=', '; done
printf '], "cwd": "%s", "home": "%s", "path": "%s", "display": "%s"}\\n' \\
  "$(pwd -P)" "$HOME" "$PATH" "${DISPLAY-unset}"
"""
SLEEPS = "#!/bin/sh\nsleep 5\necho 'CALLED {}'\n"


def _tree(root: Path, interpreter: str) -> Path:
    tree = root / "tree"
    (tree / "venv" / "bin").mkdir(parents=True)
    (tree / "helpers").mkdir()
    (tree / "provisioned.json").write_text("{}\n", encoding="utf-8")
    (tree / "helpers" / "geometry.py").write_text("", encoding="utf-8")
    python = tree / "venv" / "bin" / "python"
    python.write_text(interpreter, encoding="utf-8")
    python.chmod(python.stat().st_mode | stat.S_IXUSR)
    return tree


def test_a_script_gets_the_helpers_first_and_the_caller_s_arguments_after_them(
    tmp_path: Path,
) -> None:
    tree = _tree(tmp_path, SAYS_HOW_IT_WAS_CALLED)
    told = run_script(tree, "the script's text", "CALLED", "/a/part.step", "-o", "two words")
    assert told["argv"] == [
        "-I",
        "-c",
        "the script's text",
        str(tree / "helpers"),
        "/a/part.step",
        "-o",
        "two words",
    ]


def test_a_script_runs_in_a_directory_and_a_home_of_its_own_that_are_gone_afterwards(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DISPLAY", ":0")
    monkeypatch.setenv("PATH", f"/somewhere/else:{__import__('os').environ['PATH']}")
    tree = _tree(tmp_path, SAYS_HOW_IT_WAS_CALLED)
    told = run_script(tree, "the script's text", "CALLED")
    work = Path(told["cwd"])
    assert Path(told["home"]) == work / "home" or Path(told["home"]).resolve() == work / "home"
    assert not work.exists()
    assert tmp_path.resolve() not in work.parents
    assert told["path"] == "/usr/bin:/bin"
    assert told["display"] == "unset"


def test_a_script_is_given_the_time_its_caller_allows_and_the_refusal_names_it(
    tmp_path: Path,
) -> None:
    tree = _tree(tmp_path, SLEEPS)
    with pytest.raises(KernelError) as refused:
        run_script(tree, "the script's text", "CALLED", timeout_s=0.5)
    assert str(refused.value) == "the kernel's script ran out of its 0.5 s"
    assert TIMEOUT_S == 600.0  # noqa: PLR2004 - what a caller that names no time is given


def test_a_script_that_answers_with_another_marker_or_no_json_is_refused(tmp_path: Path) -> None:
    tree = _tree(tmp_path, "#!/bin/sh\necho 'OTHER {}'\necho 'CALLED not json'\n")
    with pytest.raises(KernelError, match="printed no MISSING line"):
        run_script(tree, "the script's text", "MISSING")
    with pytest.raises(KernelError, match="printed a CALLED line that is not JSON"):
        run_script(tree, "the script's text", "CALLED")
    assert run_script(tree, "the script's text", "OTHER") == {}


def test_what_is_not_a_tool_environment_is_refused_before_anything_is_run(tmp_path: Path) -> None:
    with pytest.raises(KernelError, match="is not a provisioned tool environment"):
        run_script(tmp_path / "nothing", "the script's text", "CALLED")
    assert json.dumps({}) == "{}"
