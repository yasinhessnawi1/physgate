"""Adding a session that reads the web changes nothing any other session is started with.

Held three ways. The written configuration, the settings file, the argument list and the
environment of every kind of session that existed before are the ones the commit before the
researcher produced, byte for byte (kept beside this test, the session files by digest; the
helper that makes the rows says how they are made the same on every machine). The plan call
still writes its own settings, which deny the web tools and wire no hook. And every place in the
source that builds a session's arguments or environment, asks for the binary, or runs the hook
installer is on a list here, so a new place a session starts fails this file until it is listed
and given its rows; the researcher's own builders are named nowhere in the code that proposes
concepts or in the evaluation, whose sessions are the plan call's and the raw agent's.
"""

from __future__ import annotations

import ast
import inspect
import json
from pathlib import Path

import pytest
from spawn_kind_rows import held, rows

import physgate
from physgate.hooks import settings
from physgate.orchestrator import decompose

HERE = Path(__file__).parent
SOURCE = Path(physgate.__file__).resolve().parent
BEFORE = json.loads((HERE / "spawn_kinds_before_the_researcher.json").read_text())

#: The functions that build what a session is started with, and the one that finds the binary.
BUILDERS = (
    "decomposition_argv",
    "role_argv",
    "reviewer_argv",
    "researcher_argv",
    "isolated_env",
    "reviewer_env",
    "researcher_env",
    "claude_binary",
)

#: Every module that calls one, and which. A session is started by the first four; the rest
#: measure the binary or hand its path to one of those four.
CALLERS = {
    "concepts/settings.py": {"claude_binary"},
    "evaluation/baseline/cli.py": {"claude_binary"},
    "evaluation/harness_round.py": {"claude_binary"},
    "evaluation/inject/cli.py": {"claude_binary"},
    "evaluation/observe/cli.py": {"claude_binary"},
    "evaluation/per_role/arms/raw.py": {"isolated_env", "role_argv"},
    "evaluation/per_role/cli.py": {"claude_binary"},
    "evaluation/per_role/firmware/sandbox.py": {"claude_binary"},
    "orchestrator/cli.py": {"claude_binary"},
    "orchestrator/decompose.py": {"claude_binary", "decomposition_argv", "isolated_env"},
    "orchestrator/dispatch.py": {"isolated_env", "role_argv"},
    "reviewers/claude.py": {"isolated_env", "reviewer_argv", "reviewer_env"},
}

#: Every module that runs the hook installer for a session, by the profile it names.
INSTALLERS = {
    "evaluation/per_role/arms/raw.py": "baseline",
    "orchestrator/dispatch.py": "role",
    "reviewers/claude.py": "reviewer",
}

#: Where no session that reads the web is ever started: neither builder is named there.
NEVER_THE_RESEARCHER = ("concepts", "evaluation")


def _modules() -> dict[str, ast.Module]:
    found = {}
    for path in sorted(SOURCE.rglob("*.py")):
        found[path.relative_to(SOURCE).as_posix()] = ast.parse(path.read_text())
    return found


def _called(tree: ast.Module) -> set[str]:
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            func = node.func
            name = func.id if isinstance(func, ast.Name) else getattr(func, "attr", None)
            if name in BUILDERS:
                names.add(name)
    return names


def _installed_profiles(tree: ast.Module) -> list[str]:
    """The profile of each ``hooks install --profile <name>`` argument list in ``tree``."""
    found = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.List):
            continue
        words = [e.value if isinstance(e, ast.Constant) else None for e in node.elts]
        for at in range(len(words) - 3):
            if words[at : at + 3] == ["hooks", "install", "--profile"]:
                found.append(str(words[at + 3]))
    return found


@pytest.mark.parametrize("kind", ["argv", "env", "recorded"])
def test_each_argument_list_environment_and_recorded_value_is_as_it_was(kind: str) -> None:
    now = held(rows())[kind]
    assert sorted(now) == sorted(BEFORE[kind])
    for name, before in BEFORE[kind].items():
        assert now[name] == before, f"{kind}: {name} changed"


def test_each_profile_s_configuration_and_settings_file_are_as_they_were() -> None:
    now = held(rows())["session files"]
    assert len(BEFORE["session files"]) == 20
    assert sorted(now) == sorted(BEFORE["session files"])
    changed = [
        f"{name}: {what}"
        for name, before in BEFORE["session files"].items()
        for what in ("config", "settings")
        if now[name][what] != before[what]
    ]
    assert changed == []


def test_the_plan_call_writes_its_own_settings_which_deny_the_web_tools_and_wire_no_hook() -> None:
    source = inspect.getsource(decompose.call)
    line = 'settings.write_text(json.dumps({"permissions": {"deny": list(WEB_TOOLS)}}) + "\\n")'
    assert source.count(line) == 1
    assert source.count("write_text(") == 1
    # Imported there by name, not one of its own: read from its namespace.
    assert vars(decompose)["WEB_TOOLS"] is settings.WEB_TOOLS
    assert settings.WEB_TOOLS == ("WebFetch", "WebSearch")


def test_every_place_that_builds_a_session_s_arguments_or_asks_for_the_binary_is_listed() -> None:
    found = {name: called for name, tree in _modules().items() if (called := _called(tree))}
    # The module that defines the builders calls the binary's finder nowhere but in itself.
    found.pop("orchestrator/invocation.py", None)
    assert found == CALLERS


def test_every_place_that_runs_the_hook_installer_names_one_profile_and_is_listed() -> None:
    found = {
        name: profiles
        for name, tree in _modules().items()
        if (profiles := _installed_profiles(tree))
    }
    assert found == {name: [profile] for name, profile in INSTALLERS.items()}


@pytest.mark.parametrize("package", NEVER_THE_RESEARCHER)
def test_no_code_that_proposes_concepts_or_evaluates_names_the_researcher(package: str) -> None:
    for path in sorted((SOURCE / package).rglob("*.py")):
        text = path.read_text()
        for word in ("researcher_argv", "researcher_env", '"researcher"', "'researcher'"):
            assert word not in text, f"{path.relative_to(SOURCE)} names {word}"
