"""The manual package asks no model, reaches no network and starts no process.

The manual is assembled by rule, so no module of the package imports a model client, a network
library or anything that starts a process, and of the harness it imports only the readers of a
run's records it needs: the run-event log's parser and replay, the parts decisions, the
bill-of-materials check and the drawing record's reader. Unlike the drawing package it does read
the orchestrator's records, because the parts and the person's decision on each are in the run's
event log and nowhere else; it imports no module that spawns a session. Whether a drawing is
released is the approval queue's to say, and the command's module is the one place that asks
it: no other module of the package names the queue's reader, and each takes the answer handed
in. An assembly is also run with every way of starting a process or opening a connection made
to fail, with no run named and with one: it still completes.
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
#: The orchestrator's modules that spawn a session, make the run's model call or drive the loop.
SPAWNING = (
    "physgate.orchestrator.dispatch",
    "physgate.orchestrator.decompose",
    "physgate.orchestrator.loop",
    "physgate.orchestrator.cli",
)
#: The one module that asks the approval queue, and the reader it asks through.
ASKS_THE_QUEUE = "cli.py"
QUEUE_READER = "physgate.orchestrator.drawing_release"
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
