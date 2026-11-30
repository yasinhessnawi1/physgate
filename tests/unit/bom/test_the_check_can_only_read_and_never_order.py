"""The check can query and cannot order (ARCH-121), and it makes no network call and no write.

Every function, class and method the package defines is listed, and none is named for placing an
order, a purchase or a cart, by its first word or by any word of it; every module the package
imports is on a short list, so a network or browser library is refused by not being on it, not
only by being on a list of known ones; no call in the package's source opens, writes, moves or
removes a file or imports by name; and the command, run every way, asks the interpreter to write
nothing anywhere. A distributor adapter, when there is one, is a separate decision and comes with
its own rows.
"""

from __future__ import annotations

import ast
import builtins
import importlib
import inspect
import io
import os
import pkgutil
import re
import tempfile
from pathlib import Path
from typing import Any

import pytest
from bom_helpers import entry, sheet_data, write_json, write_run

import physgate.build
import physgate.build.bom
from physgate.cli import main

ORDERING = ("order", "place", "purchase", "buy", "checkout", "cart", "submit", "reserve")

#: Words that name a step towards buying wherever they sit in a name. "order" is not among them:
#: a minimum order and an order multiple are facts the check reads, named so by ARCH-120.
ORDERING_WORDS = frozenset(
    {
        "place",
        "placed",
        "purchase",
        "buy",
        "checkout",
        "cart",
        "basket",
        "submit",
        "reserve",
        "pay",
        "payment",
        "shop",
        "finalize",
        "finalise",
        "confirm",
        "post",
        "send",
        "upload",
    }
)

#: Every module the package may import. A new one is added here on purpose, or the row is red.
ALLOWED_IMPORTS = frozenset(
    {
        "__future__",
        "argparse",
        "collections",
        "collections.abc",
        "dataclasses",
        "datetime",
        "fractions",
        "json",
        "pathlib",
        "sys",
        "typing",
        "pydantic",
        "physgate.build.bom.check",
        "physgate.build.bom.sheet",
        "physgate.orchestrator.events",
        "physgate.orchestrator.exceptions",
        "physgate.orchestrator.parts",
        "physgate.orchestrator.replay",
    }
)

#: Calls that open, write, move or remove a file, or import or run code by name.
WRITING_CALLS = frozenset(
    {
        "open",
        "write",
        "writelines",
        "write_text",
        "write_bytes",
        "mkdir",
        "makedirs",
        "touch",
        "unlink",
        "remove",
        "rmdir",
        "removedirs",
        "rename",
        "renames",
        "symlink_to",
        "hardlink_to",
        "link_to",
        "chmod",
        "truncate",
        "copy",
        "copyfile",
        "copytree",
        "move",
        "rmtree",
        "__import__",
        "import_module",
        "exec",
        "eval",
        "compile",
        "system",
        "popen",
    }
)
NETWORK = (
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
    "subprocess",
)


def _modules() -> list[str]:
    found = ["physgate.build", "physgate.build.bom"]
    found += [
        f"physgate.build.bom.{one.name}"
        for one in pkgutil.iter_modules(physgate.build.bom.__path__)
    ]
    return found


def _sources() -> list[Path]:
    # This package's own files and the build package's marker: the drawing package beside it
    # runs the tool environment's interpreter and has rows of its own.
    root = Path(physgate.build.__file__).parent
    return sorted([root / "__init__.py", *(root / "bom").rglob("*.py")])


def _defined_names() -> list[str]:
    names: list[str] = []
    for name in _modules():
        module = importlib.import_module(name)
        for held_name, held in vars(module).items():
            if getattr(held, "__module__", None) != name:
                continue
            if inspect.isfunction(held):
                names.append(held_name)
            elif inspect.isclass(held):
                names.append(held_name)
                names.extend(n for n, v in vars(held).items() if callable(v))
    return names


def test_the_package_s_modules_are_the_ones_listed() -> None:
    assert sorted(_modules()) == sorted(
        [
            "physgate.build",
            "physgate.build.bom",
            "physgate.build.bom.check",
            "physgate.build.bom.cli",
            "physgate.build.bom.sheet",
        ]
    )


def test_no_function_class_or_method_is_named_for_ordering() -> None:
    names = _defined_names()
    assert "check_line" in names and "load_sheet" in names  # the listing sees the surface
    for name in names:
        bare = name.lstrip("_").lower()
        assert not bare.startswith(ORDERING), name


def test_no_module_imports_a_network_library() -> None:
    sources = _sources()
    assert len(sources) == 5
    for path in sources:
        tree = ast.parse(path.read_text())
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                imported = [node.module or ""]
            else:
                continue
            for name in imported:
                assert name.split(".")[0] not in NETWORK, (path.name, name)


def _words(name: str) -> set[str]:
    spaced = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", name)
    return {word for word in spaced.lower().split("_") if word}


def test_no_word_of_any_name_is_a_step_towards_buying() -> None:
    names = _defined_names()
    assert "check_line" in names and "border_of" in names  # the listing sees the surface
    for name in names:
        assert not (_words(name) & ORDERING_WORDS), name
    # The rule itself reads words, not prefixes: these are what a prefix rule let through.
    for slipped in ("finalize_order", "post_to_shop", "ConfirmBasket", "_pay_now"):
        assert _words(slipped) & ORDERING_WORDS, slipped


def _imports(path: Path) -> list[str]:
    found: list[str] = []
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Import):
            found.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0, (path.name, "a relative import")
            found.append(node.module or "")
    return found


def test_every_module_the_package_imports_is_on_the_short_list() -> None:
    sources = _sources()
    assert len(sources) == 5
    seen: set[str] = set()
    for path in sources:
        for name in _imports(path):
            assert name in ALLOWED_IMPORTS, (path.name, name)
            seen.add(name)
    assert "physgate.orchestrator.parts" in seen  # the row read the imports it lists


def _called(node: ast.Call) -> str | None:
    if isinstance(node.func, ast.Name):
        return node.func.id
    if isinstance(node.func, ast.Attribute):
        return node.func.attr
    return None


def test_no_call_in_the_package_opens_writes_moves_or_removes_a_file() -> None:
    calls: list[str] = []
    for path in _sources():
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node, ast.Call) and (name := _called(node)) is not None:
                calls.append(name)
                assert name not in WRITING_CALLS, (path.name, name)
    assert "read_bytes" in calls  # the row saw the package's own reads


def test_the_command_run_every_way_asks_to_write_nothing_anywhere(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = write_run(tmp_path / "run")
    node = "electrical.wheel_encoder"
    sheet = write_json(tmp_path / "sheet.json", sheet_data(entry([node])))
    quantities = write_json(
        tmp_path / "q.json",
        {"stated_by": "the operator", "quantities": {node: {"value": 1, "unit": "1"}}},
    )
    ways: list[list[str]] = [
        [],
        ["--json"],
        ["--sheet", str(sheet), "--quantities", str(quantities)],
        ["--sheet", str(sheet), "--quantities", str(quantities), "--json"],
        ["--sheet", str(tmp_path / "absent.json")],
    ]
    # The temporary folder and the working directory are the rows' own, so nothing the command
    # might write, even before the watch begins, lands outside this row's folder.
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    for way in ways:  # once before, so every module is imported and nothing is written by that
        main(["bom", "check", str(run), *way])
    capsys.readouterr()

    asked: list[str] = []
    reads: list[str] = []
    real_open = io.open
    real_os_open = os.open
    writing = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_APPEND | os.O_TRUNC

    def checked_open(file: Any, mode: str = "r", *args: Any, **kwargs: Any) -> Any:  # noqa: ANN401
        if set(mode) & set("wax+"):
            asked.append(f"open({file!r}, {mode!r})")
        else:
            reads.append(str(file))
        return real_open(file, mode, *args, **kwargs)

    def checked_os_open(path: Any, flags: int, *args: Any, **kwargs: Any) -> int:  # noqa: ANN401
        if flags & writing:
            asked.append(f"os.open({path!r}, {flags})")
        return real_os_open(path, flags, *args, **kwargs)

    def refused(name: str) -> Any:  # noqa: ANN401
        def call(*args: object, **kwargs: object) -> None:
            asked.append(f"{name}{args!r}")
            msg = f"the check asked to {name}"
            raise AssertionError(msg)

        return call

    monkeypatch.setattr(builtins, "open", checked_open)
    monkeypatch.setattr(io, "open", checked_open)
    monkeypatch.setattr(os, "open", checked_os_open)
    for name in ("write_text", "write_bytes", "mkdir", "touch", "unlink", "rmdir", "rename"):
        monkeypatch.setattr(Path, name, refused(f"Path.{name}"))
    for name in ("remove", "unlink", "rename", "replace", "mkdir", "makedirs", "rmdir"):
        monkeypatch.setattr(os, name, refused(f"os.{name}"))

    statuses = []
    for way in ways:
        statuses.append(main(["bom", "check", str(run), *way]))
    out = capsys.readouterr().out
    assert asked == []
    assert statuses == [3, 3, 0, 0, 2]  # every way ran to its answer under the watch
    assert out.count('"exit_status"') == 2  # both data ways printed their answer
    assert any(str(run) in one for one in reads)  # the watch saw the run's log being read
