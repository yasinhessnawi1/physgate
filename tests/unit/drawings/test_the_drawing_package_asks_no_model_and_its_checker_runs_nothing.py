"""The drawing package asks no model and reaches no network, and its checker runs nothing.

A drawing is checked by rules and never judged by a model, so no module of the package imports a
model client or a network library. Only the module that hands scripts to the tool environment's
interpreter starts a process; the checker and everything it imports start none, so a check runs
anywhere, with no kernel and no environment. That holds for the check modules the checker lists
by name as well: each is followed through everything it imports inside the package.

The package's modules are a closed list: the six of the first drawing, and the names kept for
what ARCH-110 still asks (the features, the fits, the PMI file, the release, a run's drawings).
A module under any other name is not covered by a rule here until it is listed.
"""

from __future__ import annotations

import ast
from pathlib import Path

import physgate.build.drawings
from physgate.build.drawings.check import FEATURE_CHECKS
from physgate.build.drawings.cli import EXTENSIONS

ROOT = Path(physgate.build.drawings.__file__).parent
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
#: The harness's own modules that reach a model or a session.
HARNESS_MODEL = ("physgate.orchestrator", "physgate.reviewers", "physgate.roles", "physgate.hooks")
#: The modules that start a process.
PROCESS = ("subprocess", "multiprocessing", "pty", "concurrent")
#: What of ``os`` starts a process: reachable through a plain ``import os``, so held by name.
OS_PROCESS = ("system", "popen", "fork", "forkpty", "posix_spawn", "posix_spawnp")
OS_PROCESS_PREFIXES = ("exec", "spawn")
PACKAGE = "physgate.build.drawings"
#: The modules every version of the package has.
ALWAYS = ("__init__.py", "check.py", "cli.py", "kernel.py", "record.py", "sheet.py")
#: The modules a version may have beside them, and no other.
MAY_BE = (
    "check_features.py",
    "check_fits.py",
    "check_pmi.py",
    "features.py",
    "fits.py",
    "pmi.py",
    "position.py",
    "release.py",
    "run.py",
    "stale.py",
)
#: The modules a check module may read its rule from: tables and arithmetic, no kernel.
RULES = ("fits.py", "position.py")


def _imports(path: Path) -> list[str]:
    found: list[str] = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            found += [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            found.append(node.module or "")
    return found


def _starts_a_process_of_os(name: str) -> bool:
    return name in OS_PROCESS or name.startswith(OS_PROCESS_PREFIXES)


def _os_process_uses(path: Path) -> list[str]:
    """Every ``os.<name>`` and ``from os import <name>`` in the file that starts a process."""
    found: list[str] = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if (
            isinstance(node, ast.Attribute)
            and isinstance(node.value, ast.Name)
            and node.value.id == "os"
            and _starts_a_process_of_os(node.attr)
        ):
            found.append(f"os.{node.attr}")
        elif isinstance(node, ast.ImportFrom) and node.module == "os":
            found += [f"os.{a.name}" for a in node.names if _starts_a_process_of_os(a.name)]
    return found


def _starts_a_process(path: Path) -> bool:
    imported = any(name.split(".")[0] in PROCESS for name in _imports(path))
    return imported or bool(_os_process_uses(path))


def _own(path: Path) -> list[str]:
    """The package's own modules ``path`` imports, as file names."""
    found: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and node.level == 0:
            module = node.module or ""
            # ``from the.package import module`` names a module by its alias.
            names = [module, *(f"{module}.{alias.name}" for alias in node.names)]
        elif isinstance(node, ast.ImportFrom):
            # A relative import, held to be of the package itself whatever its depth.
            module = f"{PACKAGE}.{node.module}" if node.module else PACKAGE
            names = [module, *(f"{module}.{alias.name}" for alias in node.names)]
        else:
            continue
        for name in names:
            if name.startswith(PACKAGE + "."):
                found.add(name[len(PACKAGE) + 1 :].split(".")[0] + ".py")
    return sorted(found)


def _reached(start: str, root: Path = ROOT) -> list[str]:
    """``start`` and every module of the package it imports, through whatever imports it."""
    seen: list[str] = []
    waiting = [start]
    while waiting:
        name = waiting.pop()
        if name in seen or not (root / name).is_file():
            continue
        seen.append(name)
        waiting += _own(root / name)
    return sorted(seen)


def test_the_package_s_files_are_the_six_and_only_listed_names_beside_them() -> None:
    present = sorted(p.name for p in ROOT.glob("*.py"))
    assert [name for name in ALWAYS if name not in present] == []
    assert [name for name in present if name not in ALWAYS + MAY_BE] == []
    assert sorted(p.name for p in ROOT.iterdir() if p.is_dir() and p.name != "__pycache__") == []


def test_every_module_the_checker_or_the_command_names_is_a_listed_name() -> None:
    assert [f"{module}.py" for module, _lines in FEATURE_CHECKS] == [
        "check_features.py",
        "check_fits.py",
        "check_pmi.py",
    ]
    assert [f"{module}.py" for _command, module, _help in EXTENSIONS] == [
        "run.py",
        "stale.py",
        "release.py",
    ]
    for name in (
        *(f"{module}.py" for module, _lines in FEATURE_CHECKS),
        *(f"{module}.py" for _command, module, _help in EXTENSIONS),
    ):
        assert name in MAY_BE, name


def test_no_module_imports_a_model_client_or_a_network_library() -> None:
    for path in sorted(ROOT.glob("*.py")):
        for name in _imports(path):
            assert name.split(".")[0] not in MODEL_OR_NETWORK, (path.name, name)
            assert not name.startswith(HARNESS_MODEL), (path.name, name)


def test_only_the_kernel_s_module_starts_a_process() -> None:
    starting = sorted(path.name for path in ROOT.glob("*.py") if _starts_a_process(path))
    assert starting == ["kernel.py"]


def test_no_module_starts_a_process_through_os() -> None:
    # The kernel's module starts its process through subprocess alone.
    for path in sorted(ROOT.glob("*.py")):
        assert _os_process_uses(path) == [], path.name


def test_the_rule_on_os_finds_a_process_started_through_os(tmp_path: Path) -> None:
    sample = tmp_path / "sample.py"
    sample.write_text(
        "import os\nfrom os import execv, getcwd\nos.system('true')\nos.popen('true')\n",
        encoding="utf-8",
    )
    assert sorted(_os_process_uses(sample)) == ["os.execv", "os.popen", "os.system"]
    assert _starts_a_process(sample)


def test_the_checker_imports_nothing_that_starts_a_process() -> None:
    checker = _imports(ROOT / "check.py")
    own = [name for name in checker if name.startswith("physgate.")]
    # Its check modules are imported by their own names, written out, and nothing else of the
    # package beside the record and the sheet.
    assert sorted(set(own)) == [
        *(f"{PACKAGE}.{module}" for module, _lines in FEATURE_CHECKS),
        f"{PACKAGE}.record",
        f"{PACKAGE}.sheet",
    ]
    for name in ("record.py", "sheet.py", "check.py"):
        assert not _starts_a_process(ROOT / name), name


def test_no_check_module_reaches_the_kernel_or_starts_a_process_through_what_it_imports() -> None:
    # Each check module that is in this version is followed through everything it imports.
    for module, _lines in FEATURE_CHECKS:
        reached = _reached(f"{module}.py")
        assert "kernel.py" not in reached, (module, reached)
        for name in reached:
            assert not _starts_a_process(ROOT / name), (module, name)
    reached = _reached("check.py")
    assert "kernel.py" not in reached
    assert [
        name for name in reached if name not in ("check.py", "record.py", "sheet.py", *RULES)
    ] == [f"{module}.py" for module, _lines in FEATURE_CHECKS if (ROOT / f"{module}.py").is_file()]
    for name in RULES:
        assert not _starts_a_process(ROOT / name), name


def test_no_module_imports_another_by_a_name_put_together_at_run_time() -> None:
    for path in sorted(ROOT.glob("*.py")):
        text = path.read_text(encoding="utf-8")
        assert "import_module" not in text, path.name
        assert "__import__" not in text, path.name
        assert "importlib" not in _imports(path), path.name


def test_the_rule_on_check_modules_follows_an_import_to_the_kernel(tmp_path: Path) -> None:
    (tmp_path / "check_pmi.py").write_text(
        f"from {PACKAGE} import pmi\nfrom {PACKAGE}.check import Finding\n", encoding="utf-8"
    )
    (tmp_path / "pmi.py").write_text("from . import kernel\n", encoding="utf-8")
    (tmp_path / "kernel.py").write_text("import subprocess\n", encoding="utf-8")
    (tmp_path / "check.py").write_text("", encoding="utf-8")
    reached = _reached("check_pmi.py", tmp_path)
    assert reached == ["check.py", "check_pmi.py", "kernel.py", "pmi.py"]
    assert _starts_a_process(tmp_path / "kernel.py")
