"""``drawing run`` and ``drawing release`` refuse until their module is built, then hand over.

Each of the two commands belongs to a module the command line names in a fixed list. While that
module is not in this version the command refuses in a sentence, with the status of a refusal,
whatever follows it. Once it is, everything after the command's name is handed to the module's
``main`` untouched, an option or a call for help included, and its status is the command's.
"""

from __future__ import annotations

import importlib
import json
import sys
from types import ModuleType

import pytest

from physgate.build.drawings.check import EXIT_REFUSED
from physgate.build.drawings.cli import EXTENSIONS
from physgate.cli import main

PACKAGE = "physgate.build.drawings"
FOLLOWING: tuple[list[str], ...] = (
    [],
    ["a-run"],
    ["a-run", "--out", "somewhere"],
    ["--help"],
    ["-h"],
    ["--", "-x"],
    ["a-drawing", "--item", "3"],
)


def _not_built(monkeypatch: pytest.MonkeyPatch, module: str) -> None:
    monkeypatch.setitem(sys.modules, f"{PACKAGE}.{module}", None)


def _stand_in(monkeypatch: pytest.MonkeyPatch, module: str, status: int) -> list[list[str]]:
    handed: list[list[str]] = []
    stand_in = ModuleType(f"{PACKAGE}.{module}")

    def run(argv: list[str]) -> int:
        handed.append(argv)
        return status

    stand_in.main = run  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, stand_in.__name__, stand_in)
    return handed


def test_the_commands_that_belong_to_a_module_are_run_and_release() -> None:
    assert [(command, module) for command, module, _help in EXTENSIONS] == [
        ("run", "run"),
        ("release", "release"),
    ]


@pytest.mark.parametrize("command", ["run", "release"])
@pytest.mark.parametrize("following", FOLLOWING, ids=" ".join)
def test_a_command_whose_module_is_not_built_refuses_in_a_sentence_whatever_follows_it(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    command: str,
    following: list[str],
) -> None:
    _not_built(monkeypatch, command)
    assert main(["drawing", command, *following]) == EXIT_REFUSED
    said = capsys.readouterr()
    assert said.out == ""
    assert json.loads(said.err) == {
        "error": f"physgate drawing {command} is not built in this version"
    }


@pytest.mark.parametrize("command", ["run", "release"])
@pytest.mark.parametrize("following", FOLLOWING, ids=" ".join)
def test_a_command_whose_module_is_built_hands_it_everything_that_follows_and_takes_its_status(
    monkeypatch: pytest.MonkeyPatch, command: str, following: list[str]
) -> None:
    other = "release" if command == "run" else "run"
    handed = _stand_in(monkeypatch, command, 7)
    not_handed = _stand_in(monkeypatch, other, 0)
    assert main(["drawing", command, *following]) == 7  # noqa: PLR2004 - the stand-in's status
    assert handed == [following]
    assert not_handed == []


def test_a_module_that_is_there_and_lacks_something_else_is_a_fault_not_a_command_not_built(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    real = importlib.import_module

    def lacking(name: str, package: str | None = None) -> object:
        if name == f"{PACKAGE}.run":
            raise ModuleNotFoundError("No module named 'something_else'", name="something_else")
        return real(name, package)

    monkeypatch.setattr(importlib, "import_module", lacking)
    with pytest.raises(ModuleNotFoundError, match="something_else"):
        main(["drawing", "run", "a-run"])


def test_the_help_lists_both_commands_and_building_the_parser_imports_neither_module(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    handed = _stand_in(monkeypatch, "run", 0)
    with pytest.raises(SystemExit) as left:
        main(["drawing", "--help"])
    assert left.value.code == 0
    # The help is wrapped, and a hyphen may end a line: the words are compared without spaces.
    said = "".join(capsys.readouterr().out.split())
    for command, _module, words in EXTENSIONS:
        assert command in said
        assert "".join(words.split()) in said
    assert handed == []
