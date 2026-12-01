"""The what-if package asks no model, starts no process, and writes in one module only.

A what-if is computed by code. So no module of the package imports a model client, a network
library, anything that starts a process, or a harness module that reaches a model or a session:
of the orchestrator it imports only the seal's shape. Only the module that holds the rule on
where a what-if may go creates, replaces or removes a file.

**What the import rows hold and what they do not.** They hold what the package's own files
import. Importing the seal's shape and the series reader loads the orchestrator package as a
whole, and with it the standard library's process and network modules, which this package never
calls. So two more rows hold everything behind those imports. One reads the import graph off
the source, from this package's files through every module of the harness that loading them
loads, and fails when that graph holds a model client's library or one of the harness's own
modules that start a model's session or call one. The other loads the command in a fresh
interpreter and holds what was really loaded to the same, and to lying within that graph.

**The evaluation's two modules.** The what-if of a run's exported design computes with the
evaluation's law module (a law's shape, its unit check, its one evaluator) and its plant module
(the plant file's reader and two derivations). Both are the standard library and pydantic
alone. They are the only modules of the evaluation the package imports or loads, by name, and
the rows hold that neither leads anywhere else in the evaluation: not to its tier code, not to
its numerical libraries.

**Not held.** A module of the harness beyond this package that imports a launcher inside one of
its functions (the orchestrator's repair module does) is not followed, since nothing is loaded
until that function is called; this package calls of the harness only the series reader's
checked read, the series parser and the unit registry.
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
#: The two modules of the evaluation the package computes with, and nothing else of it.
EVALUATION = ("physgate.evaluation.whole.law", "physgate.evaluation.whole.plant")
#: What loading those two loads of the evaluation: themselves and the packages above them.
EVALUATION_LOADED = ("physgate.evaluation", "physgate.evaluation.whole", *EVALUATION)
#: Numerical libraries the harness's environment never has, and no module here may ask for.
NUMERICAL = ("numpy", "scipy", "control", "matplotlib")
#: Every module of the harness the package may import, by its full name.
HARNESS = (
    "physgate.evaluation.whole",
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


def _from_imports(path: Path) -> list[tuple[str, str]]:
    """Every ``from module import name`` of the file, as the module and the name."""
    return [
        (node.module or "", alias.name)
        for node in ast.walk(_tree(path))
        if isinstance(node, ast.ImportFrom)
        for alias in node.names
    ]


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
        "README.md",
        "__init__.py",
        "__main__.py",
        "cli.py",
        "exceptions.py",
        "models.py",
        "place.py",
        "record.py",
        "runner.py",
        "whole_design.py",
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
            ("physgate.reviewers", "physgate.roles", "physgate.hooks", "physgate.ui",
             "physgate.oslayer", "physgate.knowledge")
        )  # fmt: skip
    # Of the evaluation: its law module and its plant module, from one file, and nothing else.
    of_evaluation = {
        (path.name, name, alias)
        for path in sorted(ROOT.glob("*.py"))
        for name, alias in _from_imports(path)
        if name.startswith("physgate.evaluation")
    }
    assert of_evaluation == {
        ("whole_design.py", "physgate.evaluation.whole", "law"),
        ("whole_design.py", "physgate.evaluation.whole", "plant"),
    }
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


SOURCE = ROOT.parent.parent
#: A model client's library, should the harness ever take one.
CLIENTS = ("anthropic", "openai", "claude_agent_sdk", "litellm", "google", "mistralai", "cohere")
#: The harness's own modules that start a model's session or call one.
LAUNCHERS = (
    "physgate.orchestrator.dispatch",
    "physgate.orchestrator.decompose",
    "physgate.orchestrator.processes",
    "physgate.reviewers.claude",
)


def _file_of(module: str) -> Path | None:
    """The source file of a module of the harness, or None when it names none."""
    base = SOURCE.joinpath(*module.split("."))
    for candidate in (base.with_suffix(".py"), base / "__init__.py"):
        if candidate.is_file():
            return candidate
    return None


def _at_load(node: ast.AST) -> list[ast.stmt]:
    """The import statements under ``node`` that run when its module is loaded.

    A function's body runs when it is called, and a block under ``if TYPE_CHECKING:`` never
    runs, so neither is entered. Everything else is: a class body, a ``try``, a plain ``if``.
    """
    found: list[ast.stmt] = []
    for child in ast.iter_child_nodes(node):
        if isinstance(child, ast.Import | ast.ImportFrom):
            found.append(child)
        elif isinstance(child, ast.FunctionDef | ast.AsyncFunctionDef | ast.Lambda):
            continue
        elif isinstance(child, ast.If) and "TYPE_CHECKING" in ast.unparse(child.test):
            found += _at_load(ast.Module(body=child.orelse, type_ignores=[]))
        else:
            found += _at_load(child)
    return found


def _named_by(path: Path, module: str) -> list[str]:
    """Every module ``path`` imports as it is loaded, relative imports resolved."""
    package = module if path.name == "__init__.py" else module.rpartition(".")[0]
    found: list[str] = []
    for node in _at_load(_tree(path)):
        if isinstance(node, ast.Import):
            found += [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ""
            if node.level:
                above = package.split(".")
                up = above[: len(above) - (node.level - 1)]
                base = ".".join([*up, base] if base else up)
            found.append(base)
            found += [f"{base}.{alias.name}" for alias in node.names]
    return found


def _import_graph(start: list[str]) -> tuple[set[str], set[str]]:
    """What importing ``start`` loads, read off the source: harness modules, other names.

    Every import that runs when a module is loaded counts, and importing a module loads each
    package above it. An import inside a function is not followed: it runs only if that
    function is called. This package's own files are held more tightly, by every import
    anywhere in them (the rows above), so no function here can bring a model in later.
    """
    harness: set[str] = set()
    other: set[str] = set()
    waiting = list(start)
    while waiting:
        module = waiting.pop()
        parts = module.split(".")
        if parts[0] != "physgate":
            other.add(parts[0])
            continue
        for length in range(1, len(parts) + 1):
            name = ".".join(parts[:length])
            path = _file_of(name)
            if path is None or name in harness:
                continue
            harness.add(name)
            waiting += _named_by(path, name)
    return harness, other


def _own_modules() -> list[str]:
    return sorted(
        "physgate.whatif" if p.stem == "__init__" else f"physgate.whatif.{p.stem}"
        for p in ROOT.glob("*.py")
    )


def test_nothing_the_package_imports_however_far_reaches_a_model() -> None:
    harness, other = _import_graph(_own_modules())
    assert set(_own_modules()) <= harness
    assert "physgate.series.reader" in harness
    assert "physgate.orchestrator.trajectory" in harness
    assert sorted(harness & set(LAUNCHERS)) == []
    assert sorted(other & set(CLIENTS)) == []
    assert sorted(other & set(NUMERICAL)) == []
    assert sorted(name for name in harness if name.startswith("physgate.evaluation")) == sorted(
        EVALUATION_LOADED
    )


def test_the_graph_finds_a_client_and_a_launcher_where_one_is_imported(tmp_path: Path) -> None:
    # From the module that starts a session, the walk does reach the launchers.
    harness, _ = _import_graph(["physgate.orchestrator.dispatch"])
    assert "physgate.orchestrator.dispatch" in harness
    assert "physgate.orchestrator.processes" in harness
    for launcher in LAUNCHERS:
        assert _file_of(launcher) is not None, launcher
    # An import of a client that runs at load is seen, guarded or not, in a class or a branch.
    sample = tmp_path / "sample.py"
    sample.write_text(
        "from typing import TYPE_CHECKING\ntry:\n    import anthropic\nexcept ImportError:\n"
        "    anthropic = None\nif TYPE_CHECKING:\n    import openai\nelse:\n"
        "    from ..reviewers import claude\nclass Holder:\n    from . import dispatch\n"
        "def later():\n    import cohere\n",
        encoding="utf-8",
    )
    named = _named_by(sample, "physgate.orchestrator.sample")
    assert "anthropic" in named
    assert "physgate.orchestrator.dispatch" in named
    assert "physgate.reviewers.claude" in named
    # What never runs at load is not followed; in this package's own files it is still held.
    assert "openai" not in named
    assert "cohere" not in named
    assert "cohere" in _imports(sample)


def test_a_process_that_loads_the_command_has_loaded_nothing_that_reaches_a_model() -> None:
    probe = (
        "import json, sys\n"
        "import physgate.whatif.cli, physgate.whatif.__main__\n"
        "print(json.dumps(sorted(sys.modules)))\n"
    )
    done = subprocess.run(  # noqa: S603 - the test interpreter, on a probe written here
        [sys.executable, "-c", probe], capture_output=True, text=True, timeout=120, check=False
    )
    assert done.returncode == 0, done.stderr
    loaded = set(json.loads(done.stdout))
    assert "physgate.whatif.runner" in loaded
    assert "physgate.whatif.whole_design" in loaded
    assert sorted(loaded & set(LAUNCHERS)) == []
    assert sorted(name for name in loaded if name.startswith("physgate.evaluation")) == sorted(
        EVALUATION_LOADED
    )
    assert sorted({name.split(".")[0] for name in loaded} & set(NUMERICAL)) == []
    assert sorted({name.split(".")[0] for name in loaded} & set(CLIENTS)) == []
    # What a process loads lies within what the source's import graph says it can.
    harness, _ = _import_graph(_own_modules())
    outside = sorted(n for n in loaded if n.startswith("physgate.") and n not in harness)
    assert outside == []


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
