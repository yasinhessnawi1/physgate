"""The UI server's fence: it imports only what is listed, so it cannot connect out or spawn.

Nor can it load code by name. A syntax-tree test over the package source, beside the runtime
guard: the guard aborts such an operation when a request makes it, and this refuses the code
that would make it before it is ever run. It is an allowlist, so a module nobody thought to
name is refused too. What it does not see is what an allowed in-repository module imports in
turn; that reach is what the runtime guard is for. The fence covers the package and the module
of every route the command's composition root registers beside its table, which runs inside
the server as the package's own handlers do.
"""

from __future__ import annotations

import ast
import sys
from pathlib import Path

import pytest
from ui_rig import swept

import physgate.ui

PACKAGE = Path(physgate.ui.__file__).parent

#: Every module the server package may import, and nothing else.
ALLOWED_MODULES = {
    "__future__",
    "argparse",
    "collections.abc",
    "contextlib",
    "contextvars",
    "dataclasses",
    # When the server showed an item's view: the queue's own time value, held in memory.
    "datetime",
    # A stream the allowlist refuses is reported as an error the trajectory check reads.
    "errno",
    "hashlib",
    # The zip of a run's build files is made in a buffer in memory, never in a file.
    "io",
    "zipfile",
    # The action token is compared in constant time.
    "hmac",
    # The action token is escaped into the page's head.
    "html",
    "http",
    "http.server",
    "ipaddress",
    "json",
    "os",
    "pathlib",
    "re",
    # The action token is made from the system's cryptographic source at each start.
    "secrets",
    "socket",
    # File-type tests on a stat result: the walk refuses a link where a directory was judged.
    "stat",
    "sys",
    "threading",
    # A what-if computed inside a request is paced by the clock: it sleeps a little every few
    # milliseconds, so other requests are answered, and is abandoned past its deadline.
    "time",
    # The guard recognises the decision function by its code object on the call stack.
    "types",
    "typing",
    "urllib.parse",
    # The decision request's shape, validated whole at the boundary, as every record is.
    "pydantic",
    "physgate",
    "physgate.hooks.paths",
    "physgate.orchestrator.credentials",
    "physgate.orchestrator.exceptions",
    "physgate.orchestrator.run_config",
    # The concept alternatives' record: its closed schema and its one strict loader, so a set is
    # shown only as the command that wrote it would read it back. The record's module imports
    # the decomposition's plan models, and through them the module that makes the call; the
    # server calls the loader alone, and inside a request the guard refuses a spawn.
    "physgate.concepts.record",
    # The guard's action kind admits the approval queue's decision function and nothing
    # else, by its code; the decisions file's name is bound from it.
    "physgate.orchestrator.queue",
    # The readers the command line uses, and their exceptions. Each is imported for its
    # read function only. Two of these modules can start a process elsewhere (the manifest
    # runs git to check commits, the run configuration measures a checkout); the server
    # calls neither of those functions, and inside a request the guard refuses a spawn.
    "physgate.evaluation.observe.cost",
    # Each call's result, read from its stream through the server's allowlist; no process.
    "physgate.evaluation.observe.calls",
    "physgate.evaluation.observe.exceptions",
    "physgate.evaluation.observe.manifest",
    "physgate.gate.exceptions",
    "physgate.gate.graph",
    "physgate.orchestrator.common",
    "physgate.orchestrator.events",
    "physgate.orchestrator.gate_events",
    "physgate.orchestrator.replay",
    # The restart rules replay holds a restart line to: what the status names as restartable.
    # It imports the event log's model and replay alone, and runs nothing.
    "physgate.orchestrator.restart_rules",
    "physgate.orchestrator.trajectory",
    "physgate.state.exceptions",
    "physgate.state.store",
    # The graph and run views' readers. The decision sequence's module can also run git (to
    # map commits to trees for a rerun's comparison); the server calls only its pure
    # ``decisions``, and inside a request the guard refuses a spawn. The rest read records.
    "physgate.evaluation.observe.sequence",
    "physgate.evaluation.observe.trace",
    "physgate.orchestrator.accounting",
    "physgate.orchestrator.change_sets",
    "physgate.state.schema",
    # The precondition registry, asked for each module's open entries and their own reasons, so
    # no reason is born in the page. It reads the run state it is given and nothing else.
    "physgate.orchestrator.completion",
    # The builders held while the design each implements has not merged, as the run state it is
    # given holds them; it reads that state and nothing else.
    "physgate.orchestrator.design_wait",
    # The closing pass held while a domain module has not settled, as the run state it is given
    # holds it; it reads that state and nothing else.
    "physgate.orchestrator.closing_wait",
    # The subtasks of a run that ended ``unrun`` that never ran, as the run state it is given holds
    # them; it reads that state and nothing else.
    "physgate.orchestrator.wait_cycle",
    # The attempts a subtask gets, sent beside the run's configuration: a constant, which the
    # event log's own model already imports.
    "physgate.orchestrator.budget",
    # The simulation routes. The gate's record shapes, read to join a checked quantity to the
    # gate records that name it; pydantic models, which the event log's model already imports.
    "physgate.orchestrator.protocols",
    # The series reader's own rule for which records an attempt sealed: the one the change check
    # and the review packet use, so a file no session's end seals is never named.
    "physgate.series.reader",
    # The shape of a quantity's check against its record, as the change check wrote it.
    "physgate.series.seal",
    # The frozen agreement tolerance, shown in words, never copied.
    "physgate.series.tolerance",
    # The reader's two refusals, each turned into a row of its own or a refusal, never a 500.
    "physgate.series.exceptions",
    # The names of a loop's two traces, so the harness's own extractors decide what is drawn as
    # a loop's frequency response. It imports the standard-library series writer, which runs
    # nothing when imported.
    "physgate.series.extract",
    # The record format's column and record shapes, as the reader returns them, and its one
    # parser, which admits the sealed bytes the record route then serves unchanged.
    "physgate.series.record",
    # The review listing's per-column arithmetic, so the screen states the reviewer's numbers.
    "physgate.series.summary",
    # The curated library's readers. The changed lines of a proposed change, made in memory.
    "difflib",
    # The role rule, the candidate's schema, and promotion's own finder and pure description of
    # what it writes, so the screen describes the write the terminal makes. Nothing here calls
    # promotion's write, its terminal check or its helpers that make folders.
    "physgate.knowledge.loader",
    "physgate.knowledge.staging",
    "physgate.knowledge.promote",
    "physgate.knowledge.exceptions",
    # The bounds tables as the gate loads them, and the catalogue's energy-store classes.
    "physgate.gate.bounds_table",
    "physgate.gate.catalogue",
    # The drawings routes. The drawing record's own reader and its rule for a part's name, and
    # the checker, whose lines the screen shows: both read files and run nothing. Never the
    # package's command or its kernel module, which start the CAD kernel's interpreter.
    "physgate.build.drawings.record",
    "physgate.build.drawings.check",
    # The reader of a run's parts as they lie now in its merged modules, which a drawing is held
    # to for stale, and the reader of a release file, whose claim is handed to the queue. Both
    # read files; the server calls neither module's writer, and a read route can write nothing.
    "physgate.build.drawings.stale",
    "physgate.build.drawings.release",
    # The design-files routes. A parts list is a table of quoted fields: the standard library's
    # reader parses text it is handed and opens nothing. The XML parser holds an image of a
    # schematic, and a run's drawing, to plain shapes and text before a browser is handed it;
    # it fetches nothing, and a file that declares a document type or an entity is refused
    # before it is parsed.
    "csv",
    "xml.etree",
    # The what-if routes. The model of a run's exported design is the evaluation's (it runs only
    # on the evaluation's frozen plant), imported by the readers alone, by its module's name
    # from its package, and the what-if package's refusal: the standard library and pydantic
    # alone, bytes in and a record out. It opens no file, writes nothing and starts nothing; its
    # one read is the frozen plant's file, when it is loaded. Never either package's command or
    # the module that writes a what-if into a folder.
    "physgate.evaluation.whole.whatif",
    "physgate.whatif.exceptions",
    # The bill-of-materials check's verdicts, shown beside a parts list. Its rules and its
    # sheet's schema and loader: they read a parsed log and one sheet file, write nothing and
    # reach no network, which that package's own rows hold (an import allowlist of its own, no
    # write call, no socket). Never its command, which prints and takes paths from arguments.
    "physgate.build.bom.check",
    "physgate.build.bom.sheet",
    # The 3D views' routes and the kit's model read at start. The GLB file's reader and its
    # record's reader: both hold bytes they are handed to rules, open nothing and run nothing.
    # Never the package's converter, which starts the CAD kernel's interpreter.
    "physgate.build.models3d.glb",
    "physgate.build.models3d.record",
    # A firmware image's record, read beside a firmware module: pydantic and the standard
    # library alone, bytes in and a record out; it opens no file and starts nothing. Never the
    # package's command, which builds with PlatformIO.
    "physgate.build.firmware.record",
    # A run's build guide: its layout, its rules, the geometry the rules run on and the reader
    # that joins them. Bytes are handed in by the route; none of these opens a file or starts
    # anything. Never the package's command, which adds makers' models with the CAD kernel.
    "physgate.build.guide.folder",
    # How the writing of a guide stands: pydantic and the standard library alone, bytes in and a
    # record out. Never the writer, which calls an AI and writes the run's guide folder.
    "physgate.build.guide.progress",
}
#: The build packages' modules the server may import: readers and rule modules that run nothing.
BUILD_READERS = frozenset(
    {
        "physgate.build.drawings.record",
        "physgate.build.drawings.check",
        "physgate.build.drawings.stale",
        "physgate.build.drawings.release",
        "physgate.build.bom.check",
        "physgate.build.bom.sheet",
        "physgate.build.models3d.glb",
        "physgate.build.models3d.record",
        "physgate.build.firmware.record",
        "physgate.build.guide.folder",
        "physgate.build.guide.progress",
    }
)
#: Names that load or evaluate code however they are reached.
FORBIDDEN_NAMES = {"eval", "exec", "compile", "__import__", "import_module", "breakpoint"}


def _registered() -> list[Path]:
    """The module of every handler the composition root registers beside the package's own.

    Such a handler runs inside the server as the package's own do, so it is held to the same
    fence, wherever its module lives.
    """
    modules = {route.handler.__module__ for route in swept()}
    outside = {m for m in modules if m != "physgate.ui" and not m.startswith("physgate.ui.")}
    return sorted(Path(str(sys.modules[m].__file__)) for m in outside)


def _sources() -> list[Path]:
    found = sorted(PACKAGE.rglob("*.py"))
    assert found, "a fence over no files proves nothing"
    return [*found, *_registered()]


def _problems(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(), filename=str(path))
    found: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            modules = [node.module or ""] if node.level == 0 else []
        else:
            modules = []
        for module in modules:
            if module not in ALLOWED_MODULES and not module.startswith("physgate.ui"):
                found.append(f"{path.name}: imports {module}")
        # A bare name is the builtin; an attribute is forbidden only where it loads code by
        # name, so a regular expression's ``re.compile`` is not mistaken for the builtin.
        if isinstance(node, ast.Name) and node.id in FORBIDDEN_NAMES:
            found.append(f"{path.name}: uses {node.id}")
        if isinstance(node, ast.Attribute) and node.attr in {"import_module", "__import__"}:
            found.append(f"{path.name}: uses {node.attr}")
    return found


def test_the_server_package_imports_only_what_is_listed() -> None:
    problems = [p for source in _sources() for p in _problems(source)]
    assert problems == []


def test_the_fence_reaches_the_module_of_every_route_the_root_registers() -> None:
    import physgate.evaluation.evidence as evidence

    assert _registered() == [Path(str(evidence.__file__))]
    assert set(_registered()) <= set(_sources())


def test_the_drawings_routes_import_the_reader_and_the_checker_and_never_the_kernel() -> None:
    """The drawings package's command and kernel start a process; the server names neither."""
    readers = {
        "physgate.build.drawings.record",
        "physgate.build.drawings.check",
        "physgate.build.drawings.stale",
        "physgate.build.drawings.release",
    }
    assert readers <= ALLOWED_MODULES
    # No module of a build package is allowed but the listed readers, each added on purpose.
    assert {m for m in ALLOWED_MODULES if m.startswith("physgate.build")} == BUILD_READERS
    assert {m for m in BUILD_READERS if ".drawings." in m} == readers
    planted = PACKAGE / "drawings.py"
    assert _problems(planted) == []
    source = planted.read_text()
    for refused in ("drawings.kernel", "drawings.cli", "drawings.sheet", "subprocess"):
        assert refused not in source, refused


#: What the guide's rules may import, wherever in a module the import stands.
GUIDE_IMPORTS = {
    "__future__", "collections", "collections.abc", "concurrent.futures", "dataclasses", "datetime",
    "hashlib", "itertools", "json", "math", "pydantic", "re", "struct", "threading", "typing",
    "unicodedata",
    "physgate.build.guide.aside", "physgate.build.guide.check", "physgate.build.guide.cutting",
    "physgate.build.guide.hazards",
    "physgate.build.guide.looked", "physgate.build.guide.plugs", "physgate.build.guide.power",
    "physgate.build.guide.said", "physgate.build.guide.schema", "physgate.build.guide.solids",
    "physgate.build.guide.shafts", "physgate.build.guide.source", "physgate.build.guide.stops",
    "physgate.build.guide.tips",
    "physgate.build.guide.warnings", "physgate.build.guide.words",
    "physgate.build.models3d.glb", "physgate.build.models3d.record",
}  # fmt: skip
#: What reads or writes a file, or gets at a module or at code by its name.
REACHES = {
    "open", "read_text", "read_bytes", "write_text", "write_bytes", "urlopen", "import_module",
    "eval", "exec", "globals", "vars", "locals", "sys", "__import__", "__builtins__",
    "__loader__", "__spec__", "__subclasses__", "__globals__", "Path", "ProcessPoolExecutor",
}  # fmt: skip
GUIDE_RULES = (
    "aside.py", "schema.py", "solids.py", "stops.py", "warnings.py", "hazards.py",
    "cutting.py", "check.py", "folder.py", "looked.py", "plugs.py", "power.py",
    "progress.py", "said.py", "shafts.py", "source.py", "tips.py", "words.py",
)  # fmt: skip


def _guide_reaches(text: str) -> list[str]:
    """What in a module of the guide's rules reaches past its own words and figures."""
    found: list[str] = []
    for node in ast.walk(ast.parse(text)):
        if isinstance(node, ast.Import):
            found += [one.name for one in node.names if one.name not in GUIDE_IMPORTS]
        elif isinstance(node, ast.ImportFrom):
            if node.level or node.module not in GUIDE_IMPORTS:
                found.append(node.module or ".")
            found += [one.name for one in node.names if one.name in REACHES]
        elif isinstance(node, ast.Name) and node.id in REACHES:
            found.append(node.id)
        elif isinstance(node, ast.Attribute) and node.attr in REACHES:
            found.append(node.attr)
    return found


@pytest.mark.parametrize("module", GUIDE_RULES)
def test_the_guide_s_rules_open_no_file_and_never_import_its_command(module: str) -> None:
    """What the route imports reaches only its own package, the 3D readers and plain modules."""
    text = (PACKAGE.parent / "build" / "guide" / module).read_text(encoding="utf-8")
    assert _guide_reaches(text) == []


@pytest.mark.parametrize(
    "planted",
    [
        "import pathlib\n    return pathlib.Path('/etc/hosts').read_text()",
        "from pathlib import Path\n    return Path('a').read_bytes()",
        "return text.read_text()",
        "import urllib.request\n    return urllib.request.urlopen(text)",
        "from urllib import request\n    return request",
        "import importlib\n    return importlib.import_module(text)",
        "return __import__(text)",
        "import subprocess\n    return subprocess.run(text)",
        "import os\n    return os.environ",
        "import socket\n    return socket.socket()",
        "return open(text)",
        "return eval(text)",
        "from physgate.build.guide.writer import cli\n    return cli",
        "from concurrent.futures import ProcessPoolExecutor\n    return ProcessPoolExecutor()",
        "return json.sys.modules",
        "from . import folder\n    return folder",
    ],
)
def test_what_reaches_out_of_the_guide_s_rules_is_seen_inside_a_function_too(planted: str) -> None:
    """In the rules on dangers, which read what strangers wrote."""
    text = (PACKAGE.parent / "build" / "guide" / "hazards.py").read_text(encoding="utf-8")
    assert _guide_reaches(f"{text}\n\ndef planted(text):\n    {planted}\n") != []


def test_the_3d_routes_import_the_readers_and_never_the_converter() -> None:
    """The converter starts the CAD kernel's interpreter: no route or loader names it."""
    for module in ("models3d.py", "kit.py"):
        planted = PACKAGE / module
        assert _problems(planted) == []
        tree = ast.parse(planted.read_text())
        imported = {
            alias.name if isinstance(node, ast.Import) else node.module or ""
            for node in ast.walk(tree)
            if isinstance(node, ast.Import | ast.ImportFrom)
            for alias in node.names
        }
        assert {m for m in imported if m.startswith("physgate.build")} == {
            "physgate.build.models3d.glb",
            "physgate.build.models3d.record",
        }, module
        assert not imported & {"subprocess", "physgate.build.drawings.kernel"}, module
    assert _problems_of("from physgate.build.models3d.convert import convert_step\n") == [
        "planted.py: imports physgate.build.models3d.convert"
    ]


def test_the_design_files_routes_read_a_module_s_files_and_import_no_tool_that_made_them() -> None:
    """The helpers and the build packages start programs; the reader names none of them."""
    reader = PACKAGE / "design_files.py"
    assert _problems(reader) == []
    tree = ast.parse(reader.read_text())
    imported = {
        alias.name if isinstance(node, ast.Import) else node.module or ""
        for node in ast.walk(tree)
        if isinstance(node, ast.Import | ast.ImportFrom)
        for alias in node.names
    }
    assert {m for m in imported if m.startswith("physgate")} == {
        # The bill-of-materials check's rules and sheet, for the verdict beside a parts list.
        "physgate.build.bom.check",
        "physgate.build.bom.sheet",
        # A firmware image's record, read closed beside a firmware module.
        "physgate.build.firmware.record",
        "physgate.orchestrator.events",
        "physgate.orchestrator.exceptions",
        "physgate.ui.exceptions",
        # The names no screen lists, shared with the downloads.
        "physgate.ui.names",
        "physgate.ui.readers",
        "physgate.ui.routes",
    }
    assert not imported & {"subprocess", "shutil", "tempfile", "socket", "importlib", "io"}
    # A planted import of a tool that made the files is caught by the fence itself, and so is
    # the check's own command and the command that lists a failing line in a run's queue.
    for planted in (
        "physgate.build.schematics.record",
        "physgate.build.drawings.kernel",
        "physgate.build.bom.cli",
        "physgate.orchestrator.bom_return",
        "physgate.build.firmware.run",
    ):
        assert _problems_of(f"from {planted} import x\n") == [f"planted.py: imports {planted}"]
    assert _problems_of("import subprocess\n") == ["planted.py: imports subprocess"]


def test_the_what_if_routes_import_the_model_and_never_the_command_or_the_writer() -> None:
    """The what-if package's command and its place module write a file; the server names neither."""
    named = {m for m in ALLOWED_MODULES if "whatif" in m}
    assert named == {"physgate.evaluation.whole.whatif", "physgate.whatif.exceptions"}
    routes = PACKAGE / "whatif.py"
    assert _problems(routes) == []
    # The evaluation's package is named by one import, of its model alone, in the readers.
    model = "from physgate.evaluation.whole.whatif import whole_design as whole_design\n"
    importing = [p.name for p in _sources() if _imports_the_model(p)]
    assert importing == ["readers.py"]
    assert _imports_the_model(PACKAGE / "readers.py") == [
        ("physgate.evaluation.whole.whatif", "whole_design")
    ]
    assert model in (PACKAGE / "readers.py").read_text()
    for path in _sources():
        source = path.read_text()
        for refused in (
            "whatif.place",
            "whatif.cli",
            "whatif.runner",
            "import place",
            "import cli",
        ):
            assert refused not in source, (path.name, refused)
    assert "subprocess" not in routes.read_text()
    # The package's other modules, reached any way an import can spell them, are caught.
    assert _problems_of("from physgate.whatif import place\n") == [
        "planted.py: imports physgate.whatif"
    ]
    assert _problems_of("import physgate.whatif.cli\n") == [
        "planted.py: imports physgate.whatif.cli"
    ]
    assert _problems_of("from physgate.whatif.place import write\n") == [
        "planted.py: imports physgate.whatif.place"
    ]
    assert _problems_of("import physgate.evaluation.whole.whatif.cli\n") == [
        "planted.py: imports physgate.evaluation.whole.whatif.cli"
    ]
    assert _problems_of("from physgate.evaluation.whole.whatif.cli import main\n") == [
        "planted.py: imports physgate.evaluation.whole.whatif.cli"
    ]


def _imports_the_model(path: Path) -> list[tuple[str, str]]:
    """Each import of the evaluation's what-if package in ``path``: its module, and the name."""
    found: list[tuple[str, str]] = []
    for node in ast.walk(ast.parse(path.read_text(), filename=str(path))):
        if isinstance(node, ast.Import):
            found += [(a.name, "") for a in node.names if "evaluation.whole.whatif" in a.name]
        elif isinstance(node, ast.ImportFrom) and "evaluation.whole.whatif" in (node.module or ""):
            found += [(node.module or "", a.name) for a in node.names]
    return found


def _problems_of(source: str) -> list[str]:
    """What the fence says of ``source`` as a file of the package."""
    import tempfile

    with tempfile.TemporaryDirectory() as folder:
        planted = Path(folder) / "planted.py"
        planted.write_text(source)
        return _problems(planted)


def test_the_fence_catches_a_planted_outbound_import(tmp_path: Path) -> None:
    planted = tmp_path / "planted.py"
    planted.write_text("import urllib.request\nfrom subprocess import run\nx = eval('1')\n")
    assert _problems(planted) == [
        "planted.py: imports urllib.request",
        "planted.py: imports subprocess",
        "planted.py: uses eval",
    ]
