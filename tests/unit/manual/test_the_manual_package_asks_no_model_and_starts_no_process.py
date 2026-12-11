"""The manual package asks no model, reaches no network and starts no process.

The manual is assembled by rule, so no module of the package imports a model client, a network
library or anything that starts a process, and of the harness it imports only the readers of a
run's records it needs: the run-event log's parser and replay, the parts decisions, the
bill-of-materials check and the drawing record's reader. Unlike the drawing package it does read
the orchestrator's records, because the parts and the person's decision on each are in the run's
event log and nowhere else; it imports no module that spawns a session. Whether a drawing is
released is the approval queue's to say, and the command's module is the one place that asks
it: no other module of the package names the queue's reader, and each takes the answer handed
in. What it imports of the orchestrator is listed here name by name for each module, and any
other name is a failure: a parser, a replay, types, and the queue's reader, of which the
command's module calls the one function that reads a drawing's standing and no other. An
assembly is also run with every way of starting a process or opening a connection made to
fail, with no run named and with one: it still completes.
"""

from __future__ import annotations

import ast
import os
import socket
import subprocess
import sys
from pathlib import Path

import pytest
from manual_helpers import FIXTURE, assemble

import physgate.build.manual

ROOT = Path(physgate.build.manual.__file__).parent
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
PROCESS = ("subprocess", "multiprocessing", "pty", "concurrent")
#: The harness modules the package may import: its own, and the readers of a run's records.
HARNESS_ALLOWED = (
    "physgate.build.manual",
    "physgate.build.bom.check",
    "physgate.build.bom.sheet",
    "physgate.build.drawings.record",
    "physgate.orchestrator.events",
    "physgate.orchestrator.exceptions",
    "physgate.orchestrator.parts",
    "physgate.orchestrator.plan",
    "physgate.orchestrator.replay",
)
#: The orchestrator's modules that spawn a session, make the run's model call or a restart's
#: re-plan, or drive the loop.
SPAWNING = (
    "physgate.orchestrator.dispatch",
    "physgate.orchestrator.decompose",
    "physgate.orchestrator.replan",
    "physgate.orchestrator.loop",
    "physgate.orchestrator.cli",
)
#: The one module that asks the approval queue, and the reader it asks through.
ASKS_THE_QUEUE = "cli.py"
QUEUE_READER = "physgate.orchestrator.drawing_release"
#: Every name each module imports of the orchestrator, exactly: a parser, a replay and types
#: that read a run's records, and the reader of a drawing's release. A module not named here
#: imports none.
ORCHESTRATOR_NAMES: dict[str, frozenset[str]] = {
    "cli.py": frozenset(
        {
            "physgate.orchestrator.drawing_release",
            "physgate.orchestrator.events.parse_events",
            "physgate.orchestrator.exceptions.OrchestratorError",
        }
    ),
    "inputs.py": frozenset(
        {
            "physgate.orchestrator.events.parse_events",
            "physgate.orchestrator.exceptions.OrchestratorError",
            "physgate.orchestrator.parts.parts_choices",
            "physgate.orchestrator.plan.Component",
            "physgate.orchestrator.replay.replay",
        }
    ),
}
PACKAGE = "physgate.build.manual"
OS_PROCESS = ("system", "popen", "fork", "forkpty", "posix_spawn", "posix_spawnp")
OS_PROCESS_PREFIXES = ("exec", "spawn")


def _imports(path: Path) -> list[str]:
    found: list[str] = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            found += [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            found.append(node.module or "")
    return found


def _orchestrator_names(source: str) -> set[str]:
    """Every name of the orchestrator the source imports, anywhere in it, written out in full.

    An imported module is its own name; a name imported from a module is the module's and its
    own, joined. A relative import is read from this package, and an import under a condition
    or inside a function is an import.
    """
    found: set[str] = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            found |= {alias.name for alias in node.names}
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ""
            if node.level:
                above = PACKAGE.split(".")[: len(PACKAGE.split(".")) - (node.level - 1)]
                base = ".".join([*above, *([base] if base else [])])
            found |= {f"{base}.{alias.name}" for alias in node.names}
    return {
        name
        for name in found
        if name == "physgate.orchestrator" or name.startswith("physgate.orchestrator.")
    }


def _asked_of_the_queue_s_reader(source: str) -> set[str]:
    """Every name the source takes from the queue's reader, under whatever name it imports it."""
    tree = ast.parse(source)
    known_as = {
        alias.asname or alias.name
        for node in ast.walk(tree)
        if isinstance(node, ast.Import)
        for alias in node.names
        if alias.name == QUEUE_READER
    }
    return {
        node.attr
        for node in ast.walk(tree)
        if isinstance(node, ast.Attribute) and ast.unparse(node.value) in known_as
    }


def _unlisted(file_name: str, source: str) -> set[str]:
    """The orchestrator names ``source`` imports that the list does not give its module."""
    return _orchestrator_names(source) - ORCHESTRATOR_NAMES.get(file_name, frozenset())


def _os_process_uses(path: Path) -> list[str]:
    found: list[str] = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if (
            isinstance(node, ast.Attribute)
            and isinstance(node.value, ast.Name)
            and node.value.id == "os"
            and (node.attr in OS_PROCESS or node.attr.startswith(OS_PROCESS_PREFIXES))
        ):
            found.append(f"os.{node.attr}")
    return found


def test_the_package_s_files_are_the_ones_listed() -> None:
    assert sorted(p.name for p in ROOT.glob("*.py")) == [
        "__init__.py",
        "__main__.py",
        "cli.py",
        "closeout.py",
        "compose.py",
        "errors.py",
        "inputs.py",
        "netlist.py",
        "order.py",
        "record.py",
        "release_state.py",
    ]


def test_no_module_imports_a_model_client_a_network_library_or_a_process() -> None:
    for path in sorted(ROOT.glob("*.py")):
        for name in _imports(path):
            assert name.split(".")[0] not in MODEL_OR_NETWORK + PROCESS, (path.name, name)
        assert _os_process_uses(path) == [], path.name


def test_of_the_harness_only_the_readers_of_a_run_s_records_are_imported() -> None:
    for path in sorted(ROOT.glob("*.py")):
        harness = [name for name in _imports(path) if name.startswith("physgate")]
        if path.name == ASKS_THE_QUEUE:
            assert QUEUE_READER in harness
            harness.remove(QUEUE_READER)
        assert all(name.startswith(HARNESS_ALLOWED) for name in harness), (path.name, harness)


def test_each_module_imports_of_the_orchestrator_exactly_the_names_listed_for_it() -> None:
    assert set(ORCHESTRATOR_NAMES) <= {p.name for p in ROOT.glob("*.py")}
    for path in sorted(ROOT.glob("*.py")):
        names = _orchestrator_names(path.read_text(encoding="utf-8"))
        assert names == ORCHESTRATOR_NAMES.get(path.name, frozenset()), path.name


def test_no_listed_name_is_of_a_module_that_writes_a_run_s_records_or_drives_one() -> None:
    listed = set().union(*ORCHESTRATOR_NAMES.values())
    modules = {QUEUE_READER if n == QUEUE_READER else n.rpartition(".")[0] for n in listed}
    assert modules == {
        QUEUE_READER,
        "physgate.orchestrator.events",
        "physgate.orchestrator.exceptions",
        "physgate.orchestrator.parts",
        "physgate.orchestrator.plan",
        "physgate.orchestrator.replay",
    }
    assert not modules & {*SPAWNING, "physgate.orchestrator.queue"}


def test_the_command_s_module_asks_the_queue_s_reader_for_a_standing_and_nothing_else() -> None:
    source = (ROOT / ASKS_THE_QUEUE).read_text(encoding="utf-8")
    assert _asked_of_the_queue_s_reader(source) == {"standing_of"}
    # The reader's module also lists an item and writes a release file: neither is the manual's.
    for planted in ("queue_reader.list_item(run, record)\n", "queue_reader.release(run, record)\n"):
        asked = _asked_of_the_queue_s_reader(source + "\n" + planted)
        assert asked - {"standing_of"} == {planted.split(".")[1].split("(")[0]}


@pytest.mark.parametrize(
    ("file_name", "planted", "found"),
    [
        (
            "inputs.py",
            "from physgate.orchestrator.loop import Loop\n",
            {"physgate.orchestrator.loop.Loop"},
        ),
        ("inputs.py", "import physgate.orchestrator.queue\n", {"physgate.orchestrator.queue"}),
        (
            "inputs.py",
            "from physgate.orchestrator import queue as q\n",
            {"physgate.orchestrator.queue"},
        ),
        (
            "inputs.py",
            "from physgate.orchestrator.events import parse_events, read_events\n",
            {"physgate.orchestrator.events.read_events"},
        ),
        (
            "inputs.py",
            "def later() -> None:\n    from physgate.orchestrator.dispatch import Dispatcher\n",
            {"physgate.orchestrator.dispatch.Dispatcher"},
        ),
        (
            "inputs.py",
            "from ...orchestrator.queue import record_decision\n",
            {"physgate.orchestrator.queue.record_decision"},
        ),
        ("inputs.py", "from ... import orchestrator\n", {"physgate.orchestrator"}),
        (
            "inputs.py",
            "import physgate.orchestrator.drawing_release\n",
            {"physgate.orchestrator.drawing_release"},
        ),
        (
            "compose.py",
            "from physgate.orchestrator.events import parse_events\n",
            {"physgate.orchestrator.events.parse_events"},
        ),
        (
            "cli.py",
            "from physgate.orchestrator.drawing_release import list_item\n",
            {"physgate.orchestrator.drawing_release.list_item"},
        ),
    ],
    ids=[
        "the loop",
        "the queue as a module",
        "the queue from the package",
        "another name of a listed module",
        "inside a function",
        "a relative import",
        "the package itself",
        "the queue's reader outside the command's module",
        "a listed name in a module with none",
        "a writing name of the queue's reader",
    ],
)
def test_an_orchestrator_import_that_is_not_listed_for_its_module_is_found(
    file_name: str, planted: str, found: set[str]
) -> None:
    source = (ROOT / file_name).read_text(encoding="utf-8")
    assert _unlisted(file_name, source) == set()
    assert _unlisted(file_name, source + "\n" + planted) == found


def test_only_the_command_s_module_names_the_queue_s_reader() -> None:
    for path in sorted(ROOT.glob("*.py")):
        names = _imports(path)
        assert "physgate.orchestrator.queue" not in names, path.name
        assert (QUEUE_READER in names) == (path.name == ASKS_THE_QUEUE), path.name


def test_importing_the_package_loads_no_module_that_spawns_a_session_or_calls_a_model() -> None:
    # Neither model client is installed in the default environment, so the first half holds
    # only where one is; the import rule above is what keeps the package from naming one. The
    # second half holds everywhere: the orchestrator's readers come without the modules that
    # dispatch a session, make the run's one model call or drive the loop.
    probe = (
        "import sys, physgate.build.manual.cli\n"
        "print(sorted(m for m in sys.modules if m.split('.')[0] in ('anthropic', 'openai')\n"
        "    or m in SPAWNING))\n"
    ).replace("SPAWNING", repr(SPAWNING))
    done = subprocess.run([sys.executable, "-c", probe], capture_output=True, text=True, check=True)
    assert done.stdout.strip() == "[]"


def test_an_assembly_completes_with_every_process_and_connection_made_to_fail(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    def refused(*_: object, **__: object) -> None:
        msg = "the assembly tried to start a process or open a connection"
        raise AssertionError(msg)

    monkeypatch.setattr(subprocess.Popen, "__init__", refused)
    monkeypatch.setattr(socket.socket, "connect", refused)
    monkeypatch.setattr(socket, "create_connection", refused)
    for name in ("system", "popen", "fork", "posix_spawn", "posix_spawnp", "execv", "execve"):
        if hasattr(os, name):
            monkeypatch.setattr(os, name, refused)
    assert assemble(FIXTURE, tmp_path / "out", capsys) == (0, None)
    assert assemble(FIXTURE, tmp_path / "asked", capsys, run=_a_run_of_the_fixture(tmp_path)) == (
        0,
        None,
    )
    assert "was asked of the approval queue" in (tmp_path / "asked/manual.md").read_text()


def _a_run_of_the_fixture(tmp_path: Path) -> Path:
    """A directory holding the fixture's own event log and no queue: a run nobody listed in."""
    run = tmp_path / "run"
    run.mkdir()
    (run / "events.jsonl").write_bytes((FIXTURE / "events.jsonl").read_bytes())
    return run
