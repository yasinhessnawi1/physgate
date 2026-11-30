"""The what-if package asks no model, starts no process, and writes in one module only.

A what-if is computed by code. So no module of the package imports a model client, a network
library, anything that starts a process, or a harness module that reaches a model or a session:
of the orchestrator it imports only the seal's shape. Only the module that holds the rule on
where a what-if may go creates, replaces or removes a file.

**What the import rows hold and what they do not.** They hold what the package's own files
import. Importing the seal's shape and the series reader loads the orchestrator package as a
whole, and with it the standard library's process and network modules, which this package never
calls. So one more row holds the whole process: with the command loaded in a fresh interpreter,
no model client's module is loaded at all.
"""

from __future__ import annotations

import ast
import json
import subprocess
import sys
from pathlib import Path

import physgate.whatif

ROOT = Path(physgate.whatif.__file__).parent
MODEL_OR_NETWORK = (
    "anthropic", "openai", "socket", "ssl", "http", "urllib", "requests", "httpx", "aiohttp",
    "ftplib", "smtplib", "asyncio",
)  # fmt: skip
PROCESS = ("subprocess", "multiprocessing", "pty", "concurrent", "threading")
#: Every module of the harness the package may import, by its full name.
HARNESS = (
    "physgate.gate",
    "physgate.orchestrator.trajectory",
    "physgate.series.exceptions",
    "physgate.series.reader",
    "physgate.series.record",
)
OS_PROCESS = ("system", "popen", "fork", "forkpty", "posix_spawn", "posix_spawnp")
OS_PROCESS_PREFIXES = ("exec", "spawn")
#: What creates, replaces or removes a file or a directory.
OS_WRITES = (
    "open", "replace", "rename", "renames", "remove", "unlink", "mkdir", "makedirs", "rmdir",
    "link", "symlink", "truncate", "write", "fdopen", "chmod",
)  # fmt: skip
PATH_WRITES = (
    "write_text", "write_bytes", "mkdir", "unlink", "touch", "rename", "rmdir", "symlink_to",
    "hardlink_to", "chmod",
)  # fmt: skip


def _tree(path: Path) -> ast.Module:
    return ast.parse(path.read_text(encoding="utf-8"))


def _imports(path: Path) -> list[str]:
    found: list[str] = []
    for node in ast.walk(_tree(path)):
        if isinstance(node, ast.Import):
            found += [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            if node.module == "physgate":
                found += [f"physgate.{alias.name}" for alias in node.names]
            else:
                found.append(node.module or "")
    return found


def _writes(path: Path) -> list[str]:
    """Every call in the file that creates, replaces or removes a file, by how it is spelt."""
    found: list[str] = []
    for node in ast.walk(_tree(path)):
        if not isinstance(node, ast.Call):
            continue
        called = node.func
        if isinstance(called, ast.Name) and called.id == "open":
            found.append("open")
        elif isinstance(called, ast.Attribute):
            of_os = isinstance(called.value, ast.Name) and called.value.id == "os"
            if (of_os and called.attr in OS_WRITES) or called.attr in PATH_WRITES:
                found.append(called.attr)
    return found


def _os_process_uses(path: Path) -> list[str]:
    found: list[str] = []
    for node in ast.walk(_tree(path)):
        if (
            isinstance(node, ast.Attribute)
            and isinstance(node.value, ast.Name)
            and node.value.id == "os"
            and (node.attr in OS_PROCESS or node.attr.startswith(OS_PROCESS_PREFIXES))
        ):
            found.append(f"os.{node.attr}")
        elif isinstance(node, ast.ImportFrom) and node.module == "os":
            found += [f"os.{a.name}" for a in node.names]
    return found


def test_the_package_s_files_are_the_ones_listed() -> None:
    assert sorted(p.name for p in ROOT.rglob("*") if p.is_file() and p.suffix != ".pyc") == [
        "__init__.py",
        "__main__.py",
        "cli.py",
        "exceptions.py",
        "models.py",
        "place.py",
        "record.py",
        "runner.py",
    ]


def test_no_module_imports_a_model_client_a_network_library_or_a_process_library() -> None:
    for path in sorted(ROOT.glob("*.py")):
        for name in _imports(path):
            assert name.split(".")[0] not in MODEL_OR_NETWORK, (path.name, name)
            assert name.split(".")[0] not in PROCESS, (path.name, name)
        assert _os_process_uses(path) == [], path.name


def test_of_the_harness_the_package_imports_only_the_listed_modules() -> None:
    found = set()
    for path in sorted(ROOT.glob("*.py")):
        for name in _imports(path):
            if name.split(".")[0] == "physgate" and not name.startswith("physgate.whatif"):
                found.add(name)
    assert sorted(found) == sorted(HARNESS)
    for name in HARNESS:
        assert not name.startswith(
            ("physgate.reviewers", "physgate.roles", "physgate.hooks", "physgate.evaluation",
             "physgate.ui", "physgate.oslayer", "physgate.knowledge")
        )  # fmt: skip
    assert [name for name in HARNESS if name.startswith("physgate.orchestrator")] == [
        "physgate.orchestrator.trajectory"
    ]


def _run_time_code(path: Path) -> list[str]:
    """Every call in the file that imports or runs code named at run time."""
    return [
        node.func.id
        for node in ast.walk(_tree(path))
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id in ("__import__", "exec", "eval", "compile")
    ]


def test_no_module_imports_or_runs_code_named_at_run_time() -> None:
    for path in sorted(ROOT.glob("*.py")):
        assert _run_time_code(path) == [], path.name
        assert not [name for name in _imports(path) if name.split(".")[0] == "importlib"]


def test_a_process_that_loads_the_command_loads_no_model_client() -> None:
    probe = (
        "import json, sys\n"
        "import physgate.whatif.cli, physgate.whatif.__main__\n"
        "print(json.dumps(sorted({name.split('.')[0] for name in sys.modules})))\n"
    )
    done = subprocess.run(  # noqa: S603 - the test interpreter, on a probe written here
        [sys.executable, "-c", probe], capture_output=True, text=True, timeout=120, check=False
    )
    assert done.returncode == 0, done.stderr
    loaded = set(json.loads(done.stdout))
    assert "physgate" in loaded
    assert (
        loaded & {"anthropic", "openai", "httpx", "requests", "aiohttp", "claude_agent_sdk"}
        == set()
    )


def test_only_the_module_that_holds_the_place_rule_writes() -> None:
    writing = {path.name: _writes(path) for path in sorted(ROOT.glob("*.py")) if _writes(path)}
    assert sorted(writing) == ["place.py"]
    assert sorted(writing["place.py"]) == ["fdopen", "mkdir", "open", "replace", "unlink"]


def test_the_rules_find_what_they_are_for(tmp_path: Path) -> None:
    sample = tmp_path / "sample.py"
    sample.write_text(
        "import os, subprocess\nfrom os import execv\nfrom physgate import reviewers\n"
        "import anthropic\nfrom pathlib import Path\nos.system('true')\n"
        "Path('x').write_text('y')\nopen('x', 'w')\nos.replace('a', 'b')\n",
        encoding="utf-8",
    )
    assert sorted(_os_process_uses(sample)) == ["os.execv", "os.system"]
    assert {"subprocess", "anthropic", "physgate.reviewers"} <= set(_imports(sample))
    assert sorted(_writes(sample)) == ["open", "replace", "write_text"]
    sample.write_text("import re\nre.compile('a')\nexec('1')\n__import__('os')\n", encoding="utf-8")
    assert sorted(_run_time_code(sample)) == ["__import__", "exec"]
