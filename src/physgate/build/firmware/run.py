"""``python -m physgate.build.firmware RUN``: the image of every firmware module a run merged.

**Which modules.** A run's merged modules lie in its integration worktree
(``<run>/worktrees/_integration/<module directory>``). A firmware module and its merge commit
are taken from the run's event log by the one rule the operator UI takes them by
(:func:`physgate.build.firmware.record.firmware_merges`): a module directory a subtask of the
firmware domain plans, and the last merge of any such subtask.

**Built from what the module committed.** The module's files are taken from git at the
module's merge commit, as the run's log names it, read through the harness's own git layer
against a clean object store: every file under the module directory, none a link or a
submodule, each within a bound. The module as it lies in the merged work must be those bytes,
file for file; where it is not, no image is built and the line says so, because the screen lists
those files beside the image. A file named exactly ``.gitignore`` or ``.gitkeep`` is there for git
alone: it is held to all of this and counts toward the bounds, but the build is not given it (the
folder it holds open is made), and the record and the line name it as left out. Any other name
that is not plain is refused. PlatformIO reads neither file; a module where a file given
to the build names one that was left out, or its configuration holds a pattern that takes one in,
may need it, so it gets no image (a ``.md`` may name one, unless ``platformio.ini`` names more
configuration).

**With the toolchain the run used.** The run's own record (``run.json``) names the tool
environment its sessions built with: its roots, its interpreter, the distributions it can
import and its native tools. PlatformIO is the program the root's own session file names
``pio``, and the session's wiring (its directories, links and variables) is applied to a folder
made for the one call exactly as a session's is (:func:`physgate.toolenv.session.wire`). Before
anything is built, ``avr-gcc`` must answer the version line the run recorded for it and the
interpreter must hold the PlatformIO version the run recorded. ``--toolenv-root`` names the root
where the run's recorded one has moved; the same is asked of it. What is not compared: the
environment's manifest digest over every file of its roots (a full measure of the environment,
which the run makes before it dispatches).

**Built contained.** ``pio run`` builds the module's default environments (or ``--env``) inside
the containment the harness runs a module's exports again in (:mod:`physgate.oslayer.regeneration`):
it reads the tool environment's roots and the system's own places, writes only the folder made
for the call, and has no network. On macOS a build needs three places more, each given to the
call as a root it may read and run from (:data:`MACOS_BUILD_PLACES`): ``/etc/paths``, the
system's ``/bin`` (SCons runs every compiler command through ``/bin/sh``) and Rosetta's
runtime (the pinned compiler for macOS is an x86-64 program). ``platformio.ini`` is a session's
file and may name scripts, so it never runs outside that containment. Anything the contained
build can read, a script of the module can put into the image, and the image is published as a
build file: so the build reads the environment's roots and the system's places alone, and
nothing of the run, the harness or the person's home. The contained build was measured on
macOS; on Linux it runs under bubblewrap with the roots alone, unmeasured here.

**What the build left is read without following a link.** A script of the module runs inside
the build and can put anything where its output goes: a link in place of the build folder or
of the call's temporary folder, or a pipe in place of the ELF. So the image is read from the
call's own folder down, one name at a time, each folder opened relative to the one above it and
never through a link, and each file must be a regular file of one name on disk.
Exactly one environment must leave a ``firmware.elf`` and a ``firmware.hex``; anything else is
no image.

**Where.** ``<run>/firmware/<module directory>/`` holds ``firmware.elf``, ``firmware.hex`` and
``firmware.image.json``, or beneath ``--out``: a folder of derived views inside the run's
directory, as its ``schematics`` and ``drawings`` folders are; a real directory at every step,
never a link; every file written new under a name of its own and renamed into place, the record
last; an ``--out`` inside the run that is not that folder is refused. The record says whether
the ELF's sha256 is the one the module's simulation record names: a build that embeds the paths
it was built at may differ from the image the session simulated, and is said to.

**After the run is over.** The command refuses while a command drives the run (it holds the run
directory's lock), and where the filesystem cannot say whether one does.

The lock probe, the refusal of ``--out`` and the write under a new name are written here as the
pictures' command writes them; the two are not yet one module.
"""

from __future__ import annotations

import argparse
import contextlib
import fcntl
import fnmatch
import json
import os
import re
import secrets
import shutil
import stat
import sys
import tempfile
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from pydantic import ValidationError

from physgate.build.firmware.record import (
    ELF_FILE,
    FOR_GIT,
    HEX_FILE,
    IMAGES,
    PLAIN,
    RECORD_FILE,
    ImageError,
    Toolchain,
    firmware_merges,
    record_of,
    render,
    simulated_of,
)
from physgate.orchestrator.events import restarted_as
from physgate.orchestrator.exceptions import GitError
from physgate.orchestrator.git import git, git_blob
from physgate.oslayer.containment import ContainmentError
from physgate.oslayer.harness_temp import harness_temp_dir
from physgate.oslayer.regeneration import (
    RegenerationBoundError,
    Runner,
    contained_runner,
    wrapper_on,
)
from physgate.toolenv.exceptions import ToolEnvironmentError
from physgate.toolenv.record import ToolEnvironment, run_program
from physgate.toolenv.session import read_wiring, wire

#: The run's event log and record, the most of each that is read, and its merged modules.
EVENTS = "events.jsonl"
RUN_RECORD = "run.json"
MAX_LOG_BYTES = 256 << 20
MAX_RUN_RECORD_BYTES = 16 << 20
INTEGRATION = ("worktrees", "_integration")
#: The program a tool environment's session file names for PlatformIO, the native tool the run
#: records for the compiler, and the distribution that is PlatformIO.
PIO = "pio"
COMPILER = "avr-gcc"
PLATFORMIO = "platformio"
#: The record of provisioning at a tool environment's root, which pins PlatformIO's packages.
PROVISIONED_FILE = "provisioned.json"
MAX_PROVISIONED_BYTES = 4 << 20
#: The variable of the session's wiring that names PlatformIO's build folder.
BUILD_VARIABLE = "PLATFORMIO_BUILD_DIR"
#: The bounds on what is taken from git, and on what a build leaves that is read.
MAX_FILES = 2048
MAX_FILE_BYTES = 10_000_000
MAX_MODULE_BYTES = 64 << 20
MAX_IMAGE_BYTES = 16 << 20
#: How long one build may take, in seconds.
TIMEOUT_S = 900.0
EXIT_MADE, EXIT_NOT_ALL, EXIT_REFUSED = 0, 1, 2
#: What a build reads and runs on macOS beyond the tool environment's roots, each given to the
#: call as one of its roots. Measured on the example run's module, the build fails without each
#: alone: SCons reads ``/etc/paths`` to set its search path and runs every compiler command
#: through ``/bin/sh``, which starts ``/bin/bash``; the pinned ``toolchain-atmelavr`` for macOS is
#: an x86-64 program, run under Rosetta, whose runtime lies in the last. Without
#: ``/etc/paths.d``, ``/usr/bin`` or ``/usr/libexec/rosetta`` it built the same. A place this
#: machine does not have is left out.
MACOS_BUILD_PLACES = ("/private/etc/paths", "/bin", "/Library/Apple/usr/libexec/oah")
#: The variables the call's own environment holds, which the wiring may not set.
_TAKEN = frozenset({"PATH", "HOME", "TMPDIR", "LANG"})

_MODULE_DIR = re.compile(rf"{PLAIN}(/{PLAIN})*")
_COMMIT = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
_ENVIRONMENT = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,63}")
#: One entry of ``git ls-tree -r -l -z``: mode, type, object, size, then the path.
_ENTRY = re.compile(r"([0-7]{6}) (blob|tree|commit) ([0-9a-f]{40,64}) +(-|[0-9]+)\t(.+)", re.DOTALL)
#: What names more configuration in a project's own, in any letter case: with it any file of the
#: module may be configuration, whatever its ending.
MORE_CONFIGURATION = b"extra_configs"
#: The endings of the files of a project that are never read as its configuration's patterns: its
#: C and C++ sources and headers, a linker script, and the scripts its configuration may name.
_CODE = (
    ".c", ".cc", ".cpp", ".cxx", ".h", ".hh", ".hpp", ".hxx", ".ino", ".S", ".s", ".ld", ".py",
)  # fmt: skip
#: The ending of a text for people, which a build reads only where it is named as configuration.
_FOR_PEOPLE = ".md"
#: One name or pattern in a configuration's text: what stands between spaces, quotes, commas,
#: slashes and the signs a value is set off with.
_WORD = re.compile(r"[^\s\"',;=/<>]+")
Change = Literal["built", "built again", "unchanged", "not built"]


class RunError(ValueError):
    """The run cannot be read, is being driven, or the folder to write into is refused."""


class BuildError(RuntimeError):
    """One module's image was not built: the sentence says why."""


@dataclass(frozen=True)
class Module:
    """A firmware module the run merged, and the commit its bytes are held to."""

    module: str
    commit: str


@dataclass(frozen=True)
class Found:
    """The run's toolchain as found: the environment to wire, its roots, PlatformIO, identity."""

    environment: ToolEnvironment
    roots: tuple[str, ...]
    pio: Path
    identity: Toolchain


@dataclass(frozen=True)
class Line:
    """What was done about one module, and why when no image was built."""

    module: str
    change: Change
    reason: str | None
    image: str | None
    matches_simulated: bool | None
    #: The files of the module the build was not given, by their place in it.
    left_out: tuple[str, ...] = ()


@dataclass(frozen=True)
class Outcome:
    """What one call did: a line per module, and the toolchain it was built with."""

    lines: tuple[Line, ...]
    toolchain: Toolchain


# --- the run ----------------------------------------------------------------------------------


def _bounded(path: Path, most: int, what: str) -> bytes:
    """The bytes of ``path``, a regular file through no link, within ``most``.

    Raises:
        RunError: it is a link, no file, too large, or cannot be read.
    """
    try:
        if path.is_symlink() or not path.is_file():
            msg = f"{path} holds no {what}"
            raise RunError(msg)
        if path.stat().st_size > most:
            msg = f"the run's {what} is over {most} bytes"
            raise RunError(msg)
        return path.read_bytes()
    except OSError as exc:
        msg = f"the run's {what} cannot be read: {exc.strerror or exc}"
        raise RunError(msg) from exc


def firmware_modules(run_dir: Path) -> tuple[Module, ...]:
    """Each merged firmware module of the run, with its merge commit, in the plan's order.

    The log is read line by line as JSON; the module directories and their commits are the ones
    :func:`physgate.build.firmware.record.firmware_merges` takes from it, the rule the screen
    takes them by too. A last line cut mid-write is left out.

    Raises:
        RunError: the directory holds no event log, it cannot be read, or a whole line of it is
            not a JSON object.
    """
    raw = _bounded(run_dir / EVENTS, MAX_LOG_BYTES, "event log")
    lines: list[tuple[str, str, str | None, str | None, str | None]] = []
    planned: dict[str, tuple[str | None, str | None]] = {}
    for number, line in enumerate(raw[: raw.rfind(b"\n") + 1].splitlines(), start=1):
        try:
            held = json.loads(line)
        except ValueError as exc:
            msg = f"line {number} of the run's event log is not JSON"
            raise RunError(msg) from exc
        if not isinstance(held, dict):
            msg = f"line {number} of the run's event log is no event"
            raise RunError(msg)
        for old, new in restarted_as(held):  # a successor, planned where its predecessor was
            if old in planned:
                lines.append(("subtask_planned", new, *planned[old], None))
                planned.setdefault(new, planned[old])
        subtask, kind = held.get("subtask_id"), held.get("kind")
        if not isinstance(subtask, str) or not isinstance(kind, str):
            continue
        role, module, commit = (_text(held.get(key)) for key in _FIELDS)
        if kind == "subtask_planned":
            planned.setdefault(subtask, (role, module))
        lines.append((kind, subtask, role, module, commit))
    return tuple(Module(module, commit) for module, commit in firmware_merges(lines).items())


#: The fields of a log line the rule reads beside its kind and subtask.
_FIELDS = ("assigned_role", "module_dir", "merge_commit")


def _text(value: object) -> str | None:
    return value if isinstance(value, str) else None


def driven(run_dir: Path) -> bool | None:
    """Whether a command is driving the run now; None when this filesystem cannot say.

    A driving command holds the run directory's lock for as long as it drives. Asking for it
    exclusively, without waiting, fails exactly while one does; it is given back at once.
    """
    try:
        descriptor = os.open(run_dir, os.O_RDONLY | os.O_DIRECTORY)
    except OSError:
        return None
    try:
        try:
            fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
        except OSError:
            return None
        fcntl.flock(descriptor, fcntl.LOCK_UN)
        return False
    finally:
        os.close(descriptor)


@dataclass(frozen=True)
class Committed:
    """A module's files as its merge commit holds them, by their place in the module."""

    #: What the build is given.
    files: Mapping[str, bytes]
    #: What it is not given: the files that are there for git alone.
    left_out: Mapping[str, bytes]


def _for_git(inside: str) -> bool:
    """Whether ``inside`` is a file for git alone: exactly such a name, in plain folders."""
    *folders, name = inside.split("/")
    return name in FOR_GIT and all(re.fullmatch(PLAIN, part) for part in folders)


def committed(run_dir: Path, one: Module) -> Committed:
    """The module's files as its merge commit holds them: those to build, and those for git alone.

    Raises:
        BuildError: git holds no file to build of the module at that commit, holds a link or a
            submodule in it, a name that is neither plain nor a file for git alone, or more files
            or bytes than the bounds; or a file given to the build names one that is left out.
    """
    integration = run_dir.joinpath(*INTEGRATION)
    try:
        listed = git(
            integration,
            "ls-tree",
            "-r",
            "-l",
            "-z",
            "--full-tree",
            one.commit,
            "--",
            one.module,
            objects_only=True,
        )
    except (GitError, OSError, UnicodeDecodeError) as exc:
        msg = "the module's merge commit cannot be read by git"
        raise BuildError(msg) from exc
    entries = [entry for entry in listed.split("\0") if entry]
    if len(entries) > MAX_FILES:
        msg = f"the module commits more than {MAX_FILES} files"
        raise BuildError(msg)
    files: dict[str, bytes] = {}
    left_out: dict[str, bytes] = {}
    total = 0
    prefix = f"{one.module}/"
    for entry in entries:
        matched = _ENTRY.fullmatch(entry)
        if matched is None or not matched.group(5).startswith(prefix):
            msg = "git listed the module's merge commit in a shape this command does not read"
            raise BuildError(msg)
        mode, kind, size, path = (
            matched.group(1),
            matched.group(2),
            matched.group(4),
            matched.group(5),
        )
        inside = path.removeprefix(prefix)
        if kind != "blob" or mode not in ("100644", "100755"):
            msg = f"the module commits {inside} as a link or a submodule: no image is built"
            raise BuildError(msg)
        for_git = _for_git(inside)
        if not for_git and any(re.fullmatch(PLAIN, part) is None for part in inside.split("/")):
            msg = f"the module commits {inside!r}, whose name is not plain: no image is built"
            raise BuildError(msg)
        count = int(size)
        total += count
        if count > MAX_FILE_BYTES or total > MAX_MODULE_BYTES:
            msg = (
                f"the module commits more than {MAX_FILE_BYTES} bytes in a file or "
                f"{MAX_MODULE_BYTES} in all"
            )
            raise BuildError(msg)
        try:
            data = git_blob(integration, f"{one.commit}:{path}")
        except (GitError, OSError) as exc:
            msg = f"git cannot read {inside} at the module's merge commit"
            raise BuildError(msg) from exc
        (left_out if for_git else files)[inside] = data
    if not files:
        msg = "the module's merge commit holds no file of the module" + (
            f" but {', '.join(left_out)}, which a build is not given" if left_out else ""
        )
        raise BuildError(msg)
    _not_named(files, left_out)
    return Committed(files, left_out)


def _not_named(files: Mapping[str, bytes], left_out: Mapping[str, bytes]) -> None:
    """Hold that no file the build is given names one it is not given, and no pattern takes one in.

    Such a build would be of another project than the module committed: PlatformIO, for one,
    passes over a configuration file it is told to read and does not find, and says nothing. The
    names are looked for as text, in any letter case, in every file but one for people (one of
    those too where the project's configuration names more configuration, which may be any file).
    A pattern is looked for in configuration alone, and only one that starts with a dot takes
    such a name in. What a script puts together or lists as it runs is not looked for.

    Raises:
        BuildError: one does.
    """
    names = sorted({inside.rpartition("/")[2] for inside in left_out})
    more = MORE_CONFIGURATION in files.get("platformio.ini", b"").lower()
    for inside, data in files.items():
        if inside.endswith(_FOR_PEOPLE) and not more:
            continue
        text = data.decode("utf-8", errors="replace")
        for name in names:
            if name in text.lower():
                msg = f"{inside} names {name}, which a build is not given: no image is built"
                raise BuildError(msg)
        if not inside.endswith(".ini") and (not more or inside.endswith(_CODE)):
            continue
        for word in _WORD.findall(text):
            for name in names:
                if word.startswith(".") and fnmatch.fnmatchcase(name, word.lower()):
                    msg = (
                        f"{inside} holds the pattern {word}, which takes in {name}, and a build "
                        "is not given that: no image is built"
                    )
                    raise BuildError(msg)


def _as_it_lies(run_dir: Path, one: Module, inside: str) -> bytes | None:
    """The bytes of the module's file ``inside`` in the merged work, through no link; or None."""
    here = run_dir.joinpath(*INTEGRATION)
    for step in (*one.module.split("/"), *inside.split("/")):
        here = here / step
        if here.is_symlink():
            return None
    try:
        if not here.is_file():
            return None
        with here.open("rb") as handle:
            return handle.read(MAX_FILE_BYTES + 1)
    except OSError:
        return None


def _held_to_commit(run_dir: Path, one: Module, files: Mapping[str, bytes]) -> None:
    """Hold the module in the merged work to the commit's bytes, file for file.

    Raises:
        BuildError: a file the commit holds lies otherwise in the merged work, or not at all.
    """
    for inside, data in files.items():
        if _as_it_lies(run_dir, one, inside) != data:
            msg = (
                f"{inside} in the run's merged work is not the bytes its module's merge "
                "committed: no image is built"
            )
            raise BuildError(msg)


# --- the toolchain ----------------------------------------------------------------------------


def _inside(path: str, root: str) -> bool:
    return path == root or path.startswith(root.rstrip(os.sep) + os.sep)


def _moved(path: str, recorded: ToolEnvironment, roots: tuple[str, ...]) -> Path:
    """``path`` as the run recorded it, beneath the root it is found at now.

    Raises:
        RunError: it lies in no recorded root.
    """
    named = os.path.normpath(path)
    for was, now in zip(recorded.roots, roots, strict=False):
        root = os.path.normpath(was)
        if _inside(named, root):
            relative = os.path.relpath(named, root)
            if relative.split(os.sep)[0] != "..":
                return Path(os.path.normpath(Path(now) / relative))
    msg = "a program the run recorded lies in none of its recorded roots"
    raise RunError(msg)


def _answer(argv: list[str]) -> str:
    """The first line a program answers, from an empty environment; empty when it answers none."""
    lines = (run_program(argv) or "").strip().splitlines()
    return lines[0].strip() if lines else ""


def pinned(root: Path) -> tuple[str, ...]:
    """The PlatformIO platform, tools and libraries the root's record of provisioning pins."""
    path = root / PROVISIONED_FILE
    try:
        held = json.loads(_bounded(path, MAX_PROVISIONED_BYTES, "record of provisioning"))
    except (RunError, ValueError, RecursionError):
        return ()
    pins = held.get("pins", {}) if isinstance(held, dict) else {}
    platformio = pins.get(PLATFORMIO) if isinstance(pins, dict) else None
    if not isinstance(platformio, dict):
        return ()
    found: list[str] = []
    for key in ("platform", "tools", "libraries"):
        value = platformio.get(key)
        for one in [value] if isinstance(value, str) else value if isinstance(value, list) else []:
            if isinstance(one, str):
                found.append(one)
    return tuple(found)


def toolchain(run_dir: Path, root: Path | None = None) -> Found:
    """The tool environment the run recorded, found where it lies, held to what the run recorded.

    ``root``, when given, is where the recorded root that holds the recorded interpreter lies
    now; every path the run recorded beneath that root is looked for beneath ``root``.

    Raises:
        RunError: the run records no tool environment, none of its roots names ``pio``,
            ``avr-gcc`` or PlatformIO is not recorded, or either answers otherwise than the run
            recorded.
    """
    raw = _bounded(run_dir / RUN_RECORD, MAX_RUN_RECORD_BYTES, "record")
    try:
        held = json.loads(raw)
        recorded = ToolEnvironment.model_validate_json(json.dumps(held["tool_environment"]))
    except (ValueError, KeyError, TypeError, RecursionError, ValidationError) as exc:
        msg = "the run's record names no tool environment this command reads"
        raise RunError(msg) from exc
    roots = tuple(recorded.roots)
    if root is not None:
        at = next((n for n, was in enumerate(roots) if _inside(recorded.interpreter, was)), None)
        if at is None:
            msg = "the run's recorded interpreter lies in none of its recorded roots"
            raise RunError(msg)
        roots = (*roots[:at], os.path.realpath(root), *roots[at + 1 :])
    pio, pio_root = program_of(roots)
    compilers = [tool for tool in recorded.native_tools if tool.name == COMPILER]
    versions = [one.version for one in recorded.distributions if one.name.lower() == PLATFORMIO]
    if not compilers or not versions:
        msg = (
            f"the run records no {COMPILER} or no {PLATFORMIO}: which toolchain it used is not "
            "known"
        )
        raise RunError(msg)
    said = _answer([str(_moved(compilers[0].path, recorded, roots)), "--version"])
    if said != compilers[0].version:
        msg = f"{COMPILER} answers {said!r}, not the version line the run recorded"
        raise RunError(msg)
    interpreter = _moved(recorded.interpreter, recorded, roots)
    probe = f"import importlib.metadata as m; print(m.version('{PLATFORMIO}'))"
    holds = _answer([str(interpreter), "-I", "-c", probe])
    if holds != versions[0]:
        msg = f"the environment holds {PLATFORMIO} {holds!r}, not the version the run recorded"
        raise RunError(msg)
    try:
        identity = Toolchain(pio=f"{PLATFORMIO} {holds}", avr_gcc=said, platformio=pinned(pio_root))
    except ValidationError as exc:
        msg = "the toolchain's answers are not ones a record can hold"
        raise RunError(msg) from exc
    environment = recorded.model_copy(update={"roots": roots, "interpreter": str(interpreter)})
    return Found(environment, roots, pio, identity)


def program_of(roots: tuple[str, ...]) -> tuple[Path, Path]:
    """PlatformIO's program as the first root's session file that names it gives it, and the root.

    Raises:
        RunError: no root names it, or it is not an executable file inside its root.
    """
    for one in roots:
        try:
            wiring = read_wiring(Path(one))
        except (ToolEnvironmentError, OSError):
            continue
        if wiring is None or PIO not in wiring.programs:
            continue
        real = os.path.realpath(one)
        program = os.path.realpath(Path(real) / wiring.programs[PIO])
        if not (_inside(program, real) and os.path.isfile(program) and os.access(program, os.X_OK)):
            msg = f"the {PIO} the root's session file names is not an executable file inside it"
            raise RunError(msg)
        return Path(program), Path(real)
    msg = f"no root of the run's tool environment names {PIO} in its session file"
    raise RunError(msg)


# --- one build --------------------------------------------------------------------------------


def default_runner() -> Runner:
    """The tool containment of this machine, withheld nothing beyond what it never reads."""
    return contained_runner(bwrap=wrapper_on(os.environ.get("PATH", "")), withheld=tuple)


def _remove(work: Path) -> None:
    """Remove the call's folder; a folder the build left unwritable is opened up first.

    Each folder is opened without following a link and changed through its descriptor, so a
    link the build left is never followed to change a place outside the call's folder.
    """
    for folder, directories, _ in os.walk(work):
        for name in directories:
            with contextlib.suppress(OSError):
                descriptor = os.open(
                    os.path.join(folder, name), os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
                )
                try:
                    os.fchmod(descriptor, 0o700)  # noqa: S103 - a folder this module made
                finally:
                    os.close(descriptor)
    shutil.rmtree(work, ignore_errors=True)


_FOLDER = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
_FILE = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK


def _opened(parent: int, name: str, what: str) -> int:
    """The folder ``name`` in the folder ``parent``, opened through no link.

    Raises:
        BuildError: it is a link, no folder, or cannot be opened.
    """
    try:
        return os.open(name, _FOLDER, dir_fd=parent)
    except OSError as exc:
        msg = f"the build left {what} that is a link, no folder, or cannot be opened"
        raise BuildError(msg) from exc


def _left(folder: int, name: str) -> bytes:
    """The bytes of the file ``name`` the build left in ``folder``: one regular file, no link.

    Raises:
        BuildError: it is a link, not a regular file, has a second name on disk, or is over the
            bound.
    """
    try:
        descriptor = os.open(name, _FILE, dir_fd=folder)
    except OSError as exc:
        msg = f"the build left no {name} that can be read as a plain file"
        raise BuildError(msg) from exc
    with os.fdopen(descriptor, "rb") as handle:
        held = os.fstat(handle.fileno())
        if not stat.S_ISREG(held.st_mode) or held.st_nlink != 1:
            msg = f"what the build left as {name} is not a regular file of one name on disk"
            raise BuildError(msg)
        data = handle.read(MAX_IMAGE_BYTES + 1)
    if len(data) > MAX_IMAGE_BYTES:
        msg = f"the build's {name} is over {MAX_IMAGE_BYTES} bytes"
        raise BuildError(msg)
    return data


def _collected(work: Path, build: tuple[str, ...]) -> tuple[str, bytes, bytes]:
    """The one environment's ELF and HEX the build left, read from ``work`` down, no link.

    ``build`` is PlatformIO's build folder as names beneath ``work``. Every folder on the way is
    opened relative to the one above it and never through a link.

    Raises:
        BuildError: a folder on the way is a link or no folder, the build left not exactly one
            environment with an ELF, or a file is not one regular file of one name.
    """
    opened: list[int] = []
    try:
        opened.append(os.open(work, _FOLDER))
        for at, name in enumerate(build):
            what = "its build folder" if at == len(build) - 1 else f"the folder {name}"
            opened.append(_opened(opened[-1], name, what))
        with os.scandir(opened[-1]) as entries:
            folders = sorted(entry.name for entry in entries if entry.is_dir(follow_symlinks=False))
        made: list[str] = []
        for name in folders:
            if _ENVIRONMENT.fullmatch(name) is None:
                continue
            with contextlib.suppress(OSError):
                os.stat(f"{name}/{ELF_FILE}", dir_fd=opened[-1], follow_symlinks=False)
                made.append(name)
        if len(made) != 1:
            msg = (
                f"the build left {len(made)} environments' images, not one: name the one to "
                "build with --env"
            )
            raise BuildError(msg)
        environment = _opened(opened[-1], made[0], "its environment's folder")
        opened.append(environment)
        return made[0], _left(environment, ELF_FILE), _left(environment, HEX_FILE)
    except OSError as exc:
        msg = "the build left no folder of images that can be read"
        raise BuildError(msg) from exc
    finally:
        for descriptor in reversed(opened):
            os.close(descriptor)


def _held_to_given(project: Path, files: Mapping[str, bytes]) -> None:
    """Hold the project after its build to the bytes it was given, no file more or less.

    Raises:
        BuildError: something in it was changed, added, removed or put behind a link.
    """
    msg = "the build changed the project it was given, so its image is not of those sources"
    left: set[str] = set()
    for top, folders, names in os.walk(project):
        if any(os.path.islink(os.path.join(top, name)) for name in folders):
            raise BuildError(msg)
        descriptor = os.open(top, _FOLDER)
        try:
            for name in names:
                inside = (Path(top) / name).relative_to(project).as_posix()
                left.add(inside)
                if inside not in files or _left(descriptor, name) != files[inside]:
                    raise BuildError(msg)
        finally:
            os.close(descriptor)
    if left != set(files):
        raise BuildError(msg)


def build_roots(found: Found, platform: str = sys.platform) -> list[str]:
    """The places a build is given to read and run: the environment's roots, and the system's."""
    places = MACOS_BUILD_PLACES if platform == "darwin" else ()
    return [*found.roots, *(place for place in places if os.path.exists(place))]


def built(
    found: Found,
    files: Mapping[str, bytes],
    name: str,
    environment: str | None,
    runner: Runner | None = None,
    *,
    unchanged: bool = False,
    folders: Iterable[str] = (),
) -> tuple[str, bytes, bytes]:
    """Build ``files`` as the project ``name`` with PlatformIO, contained: env, ELF and HEX.

    With ``unchanged`` the project is held to ``files`` again after the build. ``folders`` are
    folders of the project that are there though no file of ``files`` is in them.

    Raises:
        BuildError: the build cannot be contained here, passed a bound, ran out of time, ended
            with an error, or left not exactly one environment's ELF and HEX; or, asked for
            that, it left another project than it was given.
    """
    run = default_runner() if runner is None else runner
    work = Path(
        os.path.realpath(tempfile.mkdtemp(prefix="physgate-firmware-", dir=harness_temp_dir()))
    )
    try:
        project, temp, home = work / "in" / name, work / "temp", work / "home"
        for folder in (project, temp, home):
            folder.mkdir(parents=True)
        for inside, data in files.items():
            target = project.joinpath(*inside.split("/"))
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        for inside in folders:
            project.joinpath(*inside.split("/")).mkdir(parents=True, exist_ok=True)
        try:
            variables = wire(found.environment, bin_dir=work / "bin", temp=temp, taken=_TAKEN)
        except ToolEnvironmentError as exc:
            msg = f"the tool environment's session file cannot be wired: {exc}"
            raise BuildError(msg) from exc
        build_dir = os.path.normpath(variables.get(BUILD_VARIABLE, ""))
        if not variables.get(BUILD_VARIABLE) or not _inside(build_dir, str(temp)):
            msg = f"the session file sets no {BUILD_VARIABLE} inside the call's own folder"
            raise BuildError(msg)
        build = tuple(Path(os.path.relpath(build_dir, work)).parts)
        env = {
            "PATH": f"/usr/bin{os.pathsep}/bin",
            "HOME": str(home),
            "TMPDIR": str(temp),
            "LANG": "C.UTF-8",
            **variables,
        }
        argv = [str(found.pio), "run", "-d", str(project)]
        if environment is not None:
            argv += ["-e", environment]
        try:
            # What the build said is never read: only how it ended and the files it left.
            code, _ = run(argv, work, env, TIMEOUT_S, build_roots(found))
        except ContainmentError as exc:
            msg = f"{PIO} cannot be contained on this machine, so it is not run: {exc}"
            raise BuildError(msg) from exc
        except RegenerationBoundError as exc:
            msg = f"{PIO} was ended: {exc}"
            raise BuildError(msg) from exc
        except OSError as exc:
            msg = f"{PIO} could not be started: {exc.strerror or exc}"
            raise BuildError(msg) from exc
        if code is None:
            msg = f"the build ran out of its {TIMEOUT_S:g} s"
            raise BuildError(msg)
        if code != 0:
            msg = "the build ended with an error and made no image"
            raise BuildError(msg)
        if unchanged:
            _held_to_given(project, files)
        return _collected(work, build)
    finally:
        _remove(work)


# --- the folder -------------------------------------------------------------------------------


def _same_place(one: Path, other: Path) -> bool:
    try:
        return os.path.samefile(one, other)
    except OSError:
        return one == other


def out_refusal(run_dir: Path, out: Path) -> str | None:
    """Why the images are not written into ``out``, or None when they are."""
    if out.is_symlink():
        return f"{out} is a symbolic link: a run's images are written into a real directory"
    if out.exists() and not out.is_dir():
        return f"{out} is not a directory"
    real, own = out.resolve(), (run_dir / IMAGES).resolve()
    if _same_place(real, own):
        return None
    if any(_same_place(place, run_dir) for place in (real, *real.parents)):
        return (
            f"{out} is inside the run's directory and is not its {IMAGES} folder: nothing is "
            "written into a module, the design-state graph or any other record of the run"
        )
    if any((real / name).exists() for name in (EVENTS, RUN_RECORD)):
        return f"{out} is a run's directory: name a folder for the images"
    return None


def _folder(out: Path, module: str) -> Path:
    """The module's folder beneath ``out``, each step made as a real directory or found as one.

    Raises:
        BuildError: a step is a link or no directory.
    """
    out.mkdir(parents=True, exist_ok=True)
    here = out
    for step in module.split("/"):
        here = here / step
        if here.is_symlink() or (here.exists() and not here.is_dir()):
            msg = "a folder on the way to the image is a link or no directory"
            raise BuildError(msg)
        here.mkdir(exist_ok=True)
    return here


def _held(path: Path) -> bytes | None:
    """The bytes at ``path``, or None when nothing is there.

    Raises:
        BuildError: what is there is a link or no regular file: it is not replaced.
    """
    if path.is_symlink() or (path.exists() and not path.is_file()):
        msg = f"{path.name} in the images folder is a link or no file: it is not replaced"
        raise BuildError(msg)
    return path.read_bytes() if path.exists() else None


def _write_new(path: Path, data: bytes) -> None:
    """Write ``data`` under a name of its own beside ``path``, then rename it into place."""
    fresh = path.with_name(f".{path.name}.new-{secrets.token_hex(8)}")
    try:
        with fresh.open("xb") as handle:
            handle.write(data)
        os.replace(fresh, path)
    finally:
        fresh.unlink(missing_ok=True)


def _placed(folder: Path, elf: bytes, hex_image: bytes, record: bytes) -> Change:
    """Put the ELF, the HEX and then the record in ``folder``; what that changed.

    Raises:
        BuildError: a name there is a link or no regular file.
        OSError: a file cannot be written.
    """
    names = (ELF_FILE, HEX_FILE, RECORD_FILE)
    before = tuple(_held(folder / name) for name in names)
    if before == (elf, hex_image, record):
        return "unchanged"
    for name, data in zip(names, (elf, hex_image, record), strict=True):
        _write_new(folder / name, data)
    return "built" if before == (None, None, None) else "built again"


# --- one image, and all of them ----------------------------------------------------------------


def _imaged(
    run_dir: Path,
    out: Path,
    one: Module,
    found: Found,
    environment: str | None,
    runner: Runner | None,
) -> Line:
    """Build and place the image of ``one``; what was done about it.

    Raises:
        BuildError, ImageError: no image was built or written; the sentence says why.
    """
    held = committed(run_dir, one)
    files, left_out = held.files, held.left_out
    _held_to_commit(run_dir, one, {**files, **left_out})
    simulated = simulated_of({name: data for name, data in files.items() if "/" not in name})
    env, elf, hex_image = built(
        found,
        files,
        one.module.rpartition("/")[2],
        environment,
        runner,
        folders=[inside.rpartition("/")[0] for inside in left_out if "/" in inside],
    )
    record = record_of(
        module=one.module,
        commit=one.commit,
        environment=env,
        toolchain=found.identity,
        elf=elf,
        hex_image=hex_image,
        simulated=simulated,
        sources=files,
        left_out=left_out,
    )
    try:
        change = _placed(_folder(out, one.module), elf, hex_image, render(record))
    except OSError as exc:
        msg = f"the image cannot be written: {exc.strerror or exc}"
        raise BuildError(msg) from exc
    return Line(
        one.module,
        change,
        None,
        f"{one.module}/{ELF_FILE}",
        record.matches_simulated,
        tuple(sorted(left_out)),
    )


def build_run(
    run_dir: Path,
    out: Path,
    found: Found,
    environment: str | None = None,
    runner: Runner | None = None,
) -> Outcome:
    """Build the image of every firmware module of the run with the run's toolchain.

    Raises:
        RunError: the run cannot be read, a command is driving it, or ``out`` is refused.
    """
    modules = firmware_modules(run_dir)
    driving = driven(run_dir)
    if driving is not False:
        msg = (
            "a command is driving this run now, or writing its build guide (it holds the run "
            "directory's lock): its "
            "images are built after it is over"
            if driving
            else "this filesystem cannot say whether a command is driving the run (its lock "
            "cannot be asked), so nothing is built"
        )
        raise RunError(msg)
    refusal = out_refusal(run_dir, out)
    if refusal is not None:
        raise RunError(refusal)
    lines: list[Line] = []
    for one in modules:
        try:
            lines.append(_imaged(run_dir, out, one, found, environment, runner))
        except (BuildError, ImageError) as exc:
            lines.append(Line(one.module, "not built", str(exc), None, None))
    return Outcome(tuple(lines), found.identity)


def exit_status(outcome: Outcome) -> int:
    """0 every firmware module was built, else 1. A run with none is 1: nothing was built."""
    made = all(line.change != "not built" for line in outcome.lines)
    return EXIT_MADE if outcome.lines and made else EXIT_NOT_ALL


# --- the command ------------------------------------------------------------------------------

DESCRIPTION = (
    "Build the image of every firmware module a finished run merged. A firmware module is a "
    "module directory the run's log plans for a role of the firmware domain and then merges. "
    "Its files are taken from git at the module's merge commit, and the module in the run's "
    "merged work must be those bytes. A file named exactly .gitignore or .gitkeep is not given to "
    "the build, and the record and the output name it as left out; where a file the build is given "
    "names it, or a pattern in the configuration takes it in, no image is built (a .md may name "
    "it, unless platformio.ini has extra_configs). Any other name that begins with a dot is "
    "refused. It is built with PlatformIO from the tool environment the "
    "run recorded (avr-gcc and PlatformIO held to the versions the run recorded), contained as "
    "the harness contains a module's exports made again (the environment's roots and the system "
    "read, one folder written, no network; on macOS also /etc/paths read and /bin and Rosetta's "
    "runtime run from). Exactly one PlatformIO environment must leave a "
    f"firmware.elf and a firmware.hex. Written with {RECORD_FILE} into the run's {IMAGES} "
    "folder, one folder per module directory, or beneath --out. The record says whether the "
    "ELF's sha256 is the one the module's simulation record names: a rebuilt image may differ "
    "from the simulated one, and is said to. Refused while a command is driving the run. "
    "Nothing is written into a module, the graph or any other record of the run. Exit status: 0 "
    "every firmware module built, 1 one was not or the run holds none, 2 refused. This is a "
    "view made after the run, not something the run produced."
)
#: What a line says of the simulated image, by whether the ELF is its bytes.
_SAID_SIMULATED: Mapping[bool | None, str] = {
    True: ", the same bytes as the simulated image",
    False: ", differs from the simulated image",
    None: "",
}


def _refuse(message: str) -> int:
    print(json.dumps({"error": message}, sort_keys=True), file=sys.stderr)
    return EXIT_REFUSED


def main(argv: list[str]) -> int:
    """The command: ``argv`` is everything after the module's name."""
    parser = argparse.ArgumentParser(
        prog="python -m physgate.build.firmware", description=DESCRIPTION
    )
    parser.add_argument("run", type=Path, help="the finished run's directory")
    parser.add_argument(
        "--out",
        type=Path,
        default=None,
        help=f"the folder to write the images into (default: {IMAGES} in the run's directory)",
    )
    parser.add_argument(
        "--toolenv-root",
        type=Path,
        default=None,
        help="where the run's recorded tool environment root that holds PlatformIO lies now "
        "(default: where the run recorded it)",
    )
    parser.add_argument(
        "--env",
        default=None,
        help="the PlatformIO environment to build (default: the module's default environments)",
    )
    parser.add_argument("--json", action="store_true", help="print the same as data")
    args = parser.parse_args(argv)
    if args.env is not None and _ENVIRONMENT.fullmatch(args.env) is None:
        return _refuse("--env names no PlatformIO environment a platformio.ini can give")
    run_dir: Path = args.run.resolve()
    out: Path = run_dir / IMAGES if args.out is None else args.out.absolute()
    try:
        found = toolchain(run_dir, args.toolenv_root)
        outcome = build_run(run_dir, out, found, args.env)
    except RunError as exc:
        return _refuse(str(exc))
    status = exit_status(outcome)
    if args.json:
        told = {
            "toolchain": outcome.toolchain.model_dump(mode="json"),
            "out": str(out),
            "exit_status": status,
            "modules": [
                {
                    "module": line.module,
                    "change": line.change,
                    "reason": line.reason,
                    "image": line.image,
                    "matches_simulated": line.matches_simulated,
                    "left_out": list(line.left_out),
                }
                for line in outcome.lines
            ],
        }
        print(json.dumps(told, indent=1))
        return status
    print(
        f"firmware images, built after the run with {outcome.toolchain.pio} and "
        f"{outcome.toolchain.avr_gcc}"
    )
    print(f"written into: {out}")
    for line in outcome.lines:
        tail = f": {line.reason}" if line.reason else ""
        if line.left_out:
            tail = f"; left out of the build: {', '.join(line.left_out)}{tail}"
        print(f"{line.module}: {line.change}{_SAID_SIMULATED[line.matches_simulated]}{tail}")
    made = sum(1 for line in outcome.lines if line.change != "not built")
    print(f"{made} built, {len(outcome.lines) - made} not built.")
    return status
