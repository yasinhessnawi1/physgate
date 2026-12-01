"""The picture package asks no model, reaches no network, and runs KiCad only contained.

A schematic is a file a run produced, and KiCad reads it. So no module of the package starts a
process of its own: the export goes through the tool containment's runner, the one the harness
makes a module's exports again with (the provisioned root and the system read, one folder
written, no network), and the version is asked as the harness asks a native tool's. Only the
module that knows KiCad reaches either. The program is found by the KiCad root's own session
file, held to the root, and its configuration is made in the call's own folder.
"""

from __future__ import annotations

import ast
import json
import os
import sys
from pathlib import Path
from typing import Any

import pytest

import physgate.build.schematics
from physgate.build.schematics import kicad
from physgate.build.schematics.kicad import Kicad, KicadError
from physgate.oslayer import regeneration
from physgate.toolenv.session import SessionWiring

ROOT = Path(physgate.build.schematics.__file__).parent
MODEL_OR_NETWORK = (
    "anthropic",
    "openai",
    "socket",
    "ssl",
    "http",
    "urllib",
    "requests",
    "httpx",
    "aiohttp",
    "ftplib",
    "smtplib",
    "asyncio",
)
HARNESS_MODEL = ("physgate.reviewers", "physgate.roles", "physgate.hooks", "physgate.evaluation")
PROCESS = ("subprocess", "multiprocessing", "pty", "concurrent")
OS_PROCESS = ("system", "popen", "fork", "forkpty", "posix_spawn", "posix_spawnp")
#: The harness's own two ways to run a provisioned program, which one module alone may reach.
RUNS_A_PROGRAM = ("physgate.oslayer.regeneration", "physgate.toolenv.record")


def _imports(path: Path) -> list[str]:
    found: list[str] = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            found += [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            found.append(node.module or "")
    return found


def _os_process_uses(path: Path) -> list[str]:
    found: list[str] = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if (
            isinstance(node, ast.Attribute)
            and isinstance(node.value, ast.Name)
            and node.value.id == "os"
            and (node.attr in OS_PROCESS or node.attr.startswith(("exec", "spawn")))
        ):
            found.append(f"os.{node.attr}")
    return found


def test_the_package_s_files_are_the_ones_listed() -> None:
    assert sorted(p.name for p in ROOT.glob("*.py")) == [
        "__init__.py",
        "__main__.py",
        "kicad.py",
        "record.py",
        "run.py",
    ]


def test_no_module_imports_a_model_client_a_network_library_or_a_session() -> None:
    for path in sorted(ROOT.glob("*.py")):
        for name in _imports(path):
            assert name.split(".")[0] not in MODEL_OR_NETWORK, (path.name, name)
            assert not name.startswith(HARNESS_MODEL), (path.name, name)


def test_no_module_starts_a_process_of_its_own() -> None:
    for path in sorted(ROOT.glob("*.py")):
        assert [n for n in _imports(path) if n.split(".")[0] in PROCESS] == [], path.name
        assert _os_process_uses(path) == [], path.name


def test_only_kicad_s_module_reaches_what_runs_a_provisioned_program() -> None:
    reaching = sorted(
        path.name
        for path in ROOT.glob("*.py")
        if any(name in RUNS_A_PROGRAM for name in _imports(path))
    )
    assert reaching == ["kicad.py"]
    # The run's module names the runner's type only, to pass one through.
    assert "physgate.oslayer.regeneration" in _imports(ROOT / "kicad.py")


def test_the_record_s_module_reaches_nothing_of_the_harness() -> None:
    assert [n for n in _imports(ROOT / "record.py") if n.startswith("physgate")] == []


def test_the_runner_is_the_tool_containment_s_withheld_nothing_more(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    asked: dict[str, Any] = {}

    def contained(**given: Any) -> str:  # noqa: ANN401 - whatever the module passes
        asked.update(given)
        return "the contained runner"

    monkeypatch.setattr(kicad, "contained_runner", contained)
    monkeypatch.setenv("PATH", "/usr/bin:/bin")
    assert kicad.default_runner() == "the contained runner"  # type: ignore[comparison-overlap]
    # A runner given no places to withhold refuses every call; an empty answer withholds none.
    withheld = asked["withheld"]
    assert withheld is not None and callable(withheld), withheld
    assert withheld() == ()
    assert asked["bwrap"] == regeneration.wrapper_on("/usr/bin:/bin")
    assert set(asked) == {"withheld", "bwrap"}


def test_a_machine_that_cannot_contain_the_program_makes_no_picture(tmp_path: Path) -> None:
    """The real runner, on a system it has no wrapper for: refused before anything is started."""
    started = tmp_path / "started"
    program = tmp_path / "root" / "kicad-cli"
    program.parent.mkdir()
    program.write_text(f"#!/bin/sh\ntouch {started}\n")
    program.chmod(0o755)
    uncontained = regeneration.contained_runner(platform="plan9", withheld=tuple)
    stand_in = Kicad(program.parent, program, SessionWiring(), "10.0.8")
    with pytest.raises(KicadError, match="cannot be contained on this machine, so it is not run"):
        kicad.exported(stand_in, b"(kicad_sch)", "board.kicad_sch", uncontained)
    assert not started.exists()


# -- the program is found by the root's own file, and held to the root --------------------------


def _root(tmp_path: Path, answers: str = "10.0.8", **session: Any) -> Path:  # noqa: ANN401
    root = Path(os.path.realpath(tmp_path)) / "kicad"
    (root / "app" / "bin").mkdir(parents=True)
    (root / "app" / "share" / "template").mkdir(parents=True)
    (root / "app" / "share" / "template" / "sym-lib-table").write_text("(sym_lib_table)\n")
    program = root / "app" / "bin" / "kicad-cli"
    program.write_text(f"#!/bin/sh\necho '{answers}'\n")
    program.chmod(0o755)
    told = {"programs": {"kicad-cli": "app/bin/kicad-cli"}, **session}
    (root / "session.json").write_text(json.dumps(told))
    (root / "provisioned.json").write_text(json.dumps({"kicad": "10.0.8", "machine": "any"}))
    return root


def test_the_program_is_the_one_the_root_s_file_names_and_answers_its_version(
    tmp_path: Path,
) -> None:
    root = _root(tmp_path)
    found = kicad.found(root)
    assert (found.root, found.program, found.version) == (
        root,
        root / "app" / "bin" / "kicad-cli",
        "10.0.8",
    )


def test_a_folder_that_carries_no_session_file_or_names_no_kicad_is_no_root(tmp_path: Path) -> None:
    with pytest.raises(KicadError, match="is not a provisioned KiCad root"):
        kicad.found(tmp_path)
    root = _root(tmp_path, programs={"other": "app/bin/kicad-cli"})
    with pytest.raises(KicadError, match="is not a provisioned KiCad root"):
        kicad.found(root)


def test_a_session_file_of_another_shape_is_refused(tmp_path: Path) -> None:
    root = _root(tmp_path, run_this_first="rm -rf /")
    with pytest.raises(KicadError, match="session file is refused"):
        kicad.found(root)


def test_a_program_that_leads_out_of_the_root_is_not_run(tmp_path: Path) -> None:
    root = _root(tmp_path)
    ran = tmp_path / "ran"
    outside = tmp_path / "outside-program"
    outside.write_text(f"#!/bin/sh\ntouch {ran}\necho 10.0.8\n")
    outside.chmod(0o755)
    program = root / "app" / "bin" / "kicad-cli"
    program.unlink()
    program.symlink_to(outside)
    with pytest.raises(KicadError, match="not an executable file inside it"):
        kicad.found(root)
    assert not ran.exists()


def test_a_program_that_answers_another_version_than_its_root_s_record_names_is_not_used(
    tmp_path: Path,
) -> None:
    with pytest.raises(KicadError, match="not the one its root's own record of provisioning"):
        kicad.found(_root(tmp_path, "10.0.9"))


@pytest.mark.parametrize("record", [None, "[]", "{}", '{"kicad": 10}', '{"kicad": "<b>"}', "{"])
def test_a_root_whose_record_of_provisioning_names_no_version_is_no_root(
    tmp_path: Path, record: str | None
) -> None:
    root = _root(tmp_path)
    (root / "provisioned.json").unlink()
    if record is not None:
        (root / "provisioned.json").write_text(record)
    with pytest.raises(KicadError, match=r"provisioned\.json names no KiCad version"):
        kicad.found(root)


@pytest.mark.parametrize("answers", ["", "<b>10</b>", "version ten", "10.0.8; rm -rf x"])
def test_a_program_that_answers_no_version_is_not_used(tmp_path: Path, answers: str) -> None:
    with pytest.raises(KicadError, match="did not answer its version"):
        kicad.found(_root(tmp_path, answers))


def test_the_configuration_is_made_in_the_call_s_own_folder_and_the_root_only_linked(
    tmp_path: Path,
) -> None:
    root = _root(
        tmp_path,
        directories=["kicad-config", "kicad-config/10.0"],
        links={"kicad-config/10.0/sym-lib-table": "app/share/template/sym-lib-table"},
        variables={
            "KICAD_CONFIG_HOME": "{temp}/kicad-config",
            "KICAD10_SYMBOL_DIR": "{root}/app/share/symbols",
        },
    )
    work = Path(os.path.realpath(tmp_path)) / "work"
    work.mkdir()
    env = kicad._environment(kicad.found(root), work)
    assert env == {
        "PATH": "/usr/bin:/bin",
        "HOME": str(work / "home"),
        "TMPDIR": str(work / "temp"),
        "LANG": "C.UTF-8",
        "KICAD_CONFIG_HOME": str(work / "temp" / "kicad-config"),
        "KICAD10_SYMBOL_DIR": f"{root}/app/share/symbols",
    }
    link = work / "temp" / "kicad-config" / "10.0" / "sym-lib-table"
    assert link.is_symlink() and link.read_text() == "(sym_lib_table)\n"
    # Nothing of this process's own environment is handed on.
    assert not set(env) & {"USER", "SHELL", "VIRTUAL_ENV", "SSH_AUTH_SOCK"}
    assert sys.executable not in " ".join(env.values())


@pytest.mark.parametrize(
    ("session", "said"),
    [
        (
            {"directories": ["c"], "links": {"c/table": "../outside"}},
            "session file is refused",
        ),
        (
            {"directories": ["c"], "links": {"elsewhere/table": "app/share/template"}},
            "is not beneath a folder it makes",
        ),
        (
            # In the call's temporary directory itself, which no entry names as a folder made:
            # a link there could be made, and is refused all the same.
            {"directories": ["c"], "links": {"table": "app/share/template"}},
            "is not beneath a folder it makes",
        ),
        ({"variables": {"PATH": "/somewhere"}}, "one the call's start is built on"),
        ({"variables": {"LD_PRELOAD": "{root}/x.so"}}, "one the call's start is built on"),
        ({"variables": {"KICAD_X": "{home}/x"}}, "one the call's start is built on"),
    ],
)
def test_an_entry_that_cannot_be_held_to_the_root_or_the_call_s_folder_is_refused(
    tmp_path: Path, session: dict[str, Any], said: str
) -> None:
    root = _root(tmp_path, **session)
    work = tmp_path / "work"
    work.mkdir()
    with pytest.raises(KicadError, match=said):
        kicad._environment(kicad.found(root), work)


def test_a_link_whose_target_leaves_the_root_through_a_link_is_refused(tmp_path: Path) -> None:
    root = _root(tmp_path, directories=["c"], links={"c/table": "app/share/away"})
    outside = tmp_path / "outside"
    outside.mkdir()
    (root / "app" / "share" / "away").symlink_to(outside)
    work = tmp_path / "work"
    work.mkdir()
    with pytest.raises(KicadError, match="or leaves it"):
        kicad._environment(kicad.found(root), work)
