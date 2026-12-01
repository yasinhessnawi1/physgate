"""``drawing run``, ``stale`` and ``release`` refuse until their module is built, then hand over.

Each of the three commands belongs to a module the command line names in a fixed list. While that
module is not in this version the command refuses in a sentence, with the status of a refusal,
whatever follows it. Once it is, everything after the command's name is handed to the module's
``main`` untouched, an option or a call for help included, and its status is the command's.
"""

from __future__ import annotations

import json
import sys
from types import ModuleType

import pytest
from layout_2_helpers import there_but_lacking

from physgate.build.drawings.check import EXIT_REFUSED
from physgate.build.drawings.cli import EXTENSIONS
from physgate.cli import main

PACKAGE = "physgate.build.drawings"
COMMANDS = ("run", "stale", "release")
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
    # The package's own attribute is the real module once anything has imported it.
    monkeypatch.delattr(sys.modules[PACKAGE], module, raising=False)


def _stand_in(monkeypatch: pytest.MonkeyPatch, module: str, status: int) -> list[list[str]]:
    handed: list[list[str]] = []
    stand_in = ModuleType(f"{PACKAGE}.{module}")

    def run(argv: list[str]) -> int:
        handed.append(argv)
        return status

    stand_in.main = run  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, stand_in.__name__, stand_in)
    # ``import package.module as name`` binds the package's attribute where there is one.
    monkeypatch.setattr(sys.modules[PACKAGE], module, stand_in, raising=False)
    return handed


def test_the_commands_that_belong_to_a_module_are_run_stale_and_release() -> None:
    assert [(command, module) for command, module, _help in EXTENSIONS] == [
        ("run", "run"),
        ("stale", "stale"),
        ("release", "release"),
    ]


@pytest.mark.parametrize("command", COMMANDS)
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


@pytest.mark.parametrize("command", COMMANDS)
@pytest.mark.parametrize("following", FOLLOWING, ids=" ".join)
def test_a_command_whose_module_is_built_hands_it_everything_that_follows_and_takes_its_status(
    monkeypatch: pytest.MonkeyPatch, command: str, following: list[str]
) -> None:
    handed = _stand_in(monkeypatch, command, 7)
    not_handed = [_stand_in(monkeypatch, other, 0) for other in COMMANDS if other != command]
    assert main(["drawing", command, *following]) == 7  # noqa: PLR2004 - the stand-in's status
    assert handed == [following]
    assert not_handed == [[], []]


@pytest.mark.parametrize("command", COMMANDS)
@pytest.mark.parametrize("asked", ["--help", "-h"])
def test_a_call_for_help_is_the_module_s_to_answer_and_the_command_line_says_nothing(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    command: str,
    asked: str,
) -> None:
    handed = _stand_in(monkeypatch, command, 0)
    # A command line that answered the call for help itself would print its own usage and end
    # the process (argparse ends it with SystemExit); the module, which answers nothing here,
    # would then never be called.
    answered_itself = None
    try:
        status = main(["drawing", command, asked])
    except SystemExit as ended:
        status, answered_itself = None, ended.code
    said = capsys.readouterr()
    assert (handed, answered_itself, said.out, said.err) == ([[asked]], None, "", "")
    assert status == 0


@pytest.mark.parametrize("command", COMMANDS)
def test_a_module_that_is_there_and_lacks_something_else_is_a_fault_not_a_command_not_built(
    monkeypatch: pytest.MonkeyPatch, command: str
) -> None:
    there_but_lacking(monkeypatch, command)
    with pytest.raises(ModuleNotFoundError, match="something_else"):
        main(["drawing", command, "a-run"])


def test_the_help_lists_the_commands_and_building_the_parser_imports_neither_module(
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
