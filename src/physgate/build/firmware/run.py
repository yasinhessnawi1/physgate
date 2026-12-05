"""``python -m physgate.build.firmware RUN``: the image of every firmware module a run merged.

**Which modules.** A run's merged modules lie in its integration worktree
(``<run>/worktrees/_integration/<module directory>``). A firmware module is a module directory
the run's event log plans for a subtask whose role is of the firmware domain, as the operator
UI reads it (:func:`physgate.ui.design_files.is_firmware`), and that the log then merged.

**Built from what the module committed.** The module's files are taken from git at the
module's merge commit, as the run's log names it, read through the harness's own git layer
against a clean object store: every file under the module directory, none a link or a
submodule, each within a bound. The module as it lies in the merged work must be those bytes,
file for file; where it is not, no image is built and the line says so, because the screen lists
those files beside the image.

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
file and may name scripts, so it never runs outside that containment. The contained build was
measured on macOS; on Linux it runs under bubblewrap with the roots alone, unmeasured here.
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
directory's lock), as the pictures' command does.

The lock probe, the refusal of ``--out`` and the write under a new name are written here as the
pictures' command writes them; the two are not yet one module.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import re
import secrets
import shutil
import stat
import sys
import tempfile
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from pydantic import ValidationError

from physgate.build.firmware.record import (
    ELF_FILE,
    HEX_FILE,
    IMAGES,
    PLAIN,
    RECORD_FILE,
    ImageError,
    Toolchain,
    record_of,
    render,
    simulated_of,
)
from physgate.build.schematics.run import driven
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
from physgate.ui.design_files import is_firmware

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


@dataclass(frozen=True)
class Outcome:
    """What one call did: a line per module, and whether the lock could be asked."""

    lines: tuple[Line, ...]
    toolchain: Toolchain
    lock_asked: bool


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
    """Each merged firmware module of the run, with its last merge commit, in the plan's order.

    The log is read line by line as JSON, for two kinds of line alone: a subtask's plan line
    gives its role and module directory, and its last ``merged`` line the commit. A last line
    cut mid-write is left out. A module directory that is not plain names, or a commit that is
    no object name, is no module here; a module directory two firmware subtasks plan is one.

    Raises:
        RunError: the directory holds no event log, it cannot be read, or a whole line of it is
            not a JSON object.
    """
    raw = _bounded(run_dir / EVENTS, MAX_LOG_BYTES, "event log")
    planned: dict[str, str] = {}
    commits: dict[str, str] = {}
    for number, line in enumerate(raw[: raw.rfind(b"\n") + 1].splitlines(), start=1):
        try:
            held = json.loads(line)
        except ValueError as exc:
            msg = f"line {number} of the run's event log is not JSON"
            raise RunError(msg) from exc
        if not isinstance(held, dict):
            msg = f"line {number} of the run's event log is no event"
            raise RunError(msg)
        subtask, kind = held.get("subtask_id"), held.get("kind")
        if not isinstance(subtask, str):
            continue
        module, role, commit = (
            held.get("module_dir"),
            held.get("assigned_role"),
            held.get("merge_commit"),
        )
        if (
            kind == "subtask_planned"
            and isinstance(module, str)
            and isinstance(role, str)
            and is_firmware(role)
        ):
            planned.setdefault(subtask, module)
        elif kind == "merged" and isinstance(commit, str):
            commits[subtask] = commit
    found: dict[str, Module] = {}
    for subtask, module in planned.items():
        commit = commits.get(subtask)
        if (
            commit is not None
            and _MODULE_DIR.fullmatch(module) is not None
            and _COMMIT.fullmatch(commit) is not None
        ):
            found[module] = Module(module, commit)
    return tuple(found.values())


def committed(run_dir: Path, one: Module) -> dict[str, bytes]:
    """The module's files as its merge commit holds them, by their place in the module.

    Raises:
        BuildError: git holds no file of the module at that commit, holds a link or a submodule
            in it, a name that is not plain, or more files or bytes than the bounds.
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
        if any(re.fullmatch(PLAIN, part) is None for part in inside.split("/")):
            msg = "the module commits a file whose name is not plain: no image is built"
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
            files[inside] = git_blob(integration, f"{one.commit}:{path}")
        except (GitError, OSError) as exc:
            msg = f"git cannot read {inside} at the module's merge commit"
            raise BuildError(msg) from exc
    if not files:
        msg = "the module's merge commit holds no file of the module"
        raise BuildError(msg)
    return files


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
    for was, now in zip(recorded.roots, roots, strict=False):
        if _inside(path, was):
            return Path(now) / os.path.relpath(path, was)
    msg = "a program the run recorded lies in none of its recorded roots"
    raise RunError(msg)


def _answer(argv: list[str]) -> str:
    """The first line a program answers, from an empty environment; empty when it answers none."""
    lines = (run_program(argv) or "").strip().splitlines()
    return lines[0].strip() if lines else ""


def _pins(root: Path) -> tuple[str, ...]:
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
    pio, pio_root = _pio(roots)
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
        identity = Toolchain(pio=f"{PLATFORMIO} {holds}", avr_gcc=said, platformio=_pins(pio_root))
    except ValidationError as exc:
        msg = "the toolchain's answers are not ones a record can hold"
        raise RunError(msg) from exc
    environment = recorded.model_copy(update={"roots": roots, "interpreter": str(interpreter)})
    return Found(environment, roots, pio, identity)


def _pio(roots: tuple[str, ...]) -> tuple[Path, Path]:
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
    for folder, directories, _ in os.walk(work):
        for name in directories:
            path = os.path.join(folder, name)
            if not os.path.islink(path):
                with contextlib.suppress(OSError):
                    os.chmod(path, 0o700)  # noqa: S103 - a folder this module made
    shutil.rmtree(work, ignore_errors=True)


def _left(path: Path) -> bytes:
    """The bytes of a file the build left: a regular file through no link, within the bound.

    Raises:
        BuildError: it is not so.
    """
    try:
        descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
        with os.fdopen(descriptor, "rb") as handle:
            if not stat.S_ISREG(os.fstat(handle.fileno()).st_mode):
                msg = f"what the build left as {path.name} is not a regular file"
                raise BuildError(msg)
            data = handle.read(MAX_IMAGE_BYTES + 1)
    except OSError as exc:
        msg = f"the build left no {path.name} that can be read"
        raise BuildError(msg) from exc
    if len(data) > MAX_IMAGE_BYTES:
        msg = f"the build's {path.name} is over {MAX_IMAGE_BYTES} bytes"
        raise BuildError(msg)
    return data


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
) -> tuple[str, bytes, bytes]:
    """Build ``files`` as the project ``name`` with PlatformIO, contained: env, ELF and HEX.

    Raises:
        BuildError: the build cannot be contained here, passed a bound, ran out of time, ended
            with an error, or left not exactly one environment's ELF and HEX.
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
        try:
            variables = wire(found.environment, bin_dir=work / "bin", temp=temp, taken=_TAKEN)
        except ToolEnvironmentError as exc:
            msg = f"the tool environment's session file cannot be wired: {exc}"
            raise BuildError(msg) from exc
        build_dir = Path(variables.get(BUILD_VARIABLE, ""))
        if not variables.get(BUILD_VARIABLE) or not _inside(str(build_dir), str(temp)):
            msg = f"the session file sets no {BUILD_VARIABLE} inside the call's own folder"
            raise BuildError(msg)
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
        try:
            made = sorted(
                entry.name
                for entry in os.scandir(build_dir)
                if entry.is_dir(follow_symlinks=False)
                and os.path.lexists(build_dir / entry.name / ELF_FILE)
            )
        except OSError as exc:
            msg = "the build left no folder of images"
            raise BuildError(msg) from exc
        if len(made) != 1 or _ENVIRONMENT.fullmatch(made[0]) is None:
            msg = (
                f"the build left {len(made)} environments' images, not one: name the one to "
                "build with --env"
            )
            raise BuildError(msg)
        return made[0], _left(build_dir / made[0] / ELF_FILE), _left(build_dir / made[0] / HEX_FILE)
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
) -> tuple[Change, bool | None]:
    """Build and place the image of ``one``; what changed, and whether it is the simulated one.

    Raises:
        BuildError, ImageError: no image was built or written; the sentence says why.
    """
    files = committed(run_dir, one)
    _held_to_commit(run_dir, one, files)
    simulated = simulated_of({name: data for name, data in files.items() if "/" not in name})
    env, elf, hex_image = built(found, files, one.module.rpartition("/")[2], environment, runner)
    record = record_of(
        module=one.module,
        commit=one.commit,
        environment=env,
        toolchain=found.identity,
        elf=elf,
        hex_image=hex_image,
        simulated=simulated,
    )
    try:
        change = _placed(_folder(out, one.module), elf, hex_image, render(record))
    except OSError as exc:
        msg = f"the image cannot be written: {exc.strerror or exc}"
        raise BuildError(msg) from exc
    return change, record.matches_simulated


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
    if driving is True:
        msg = (
            "a command is driving this run now (it holds the run directory's lock): its "
            "images are built after it is over"
        )
        raise RunError(msg)
    refusal = out_refusal(run_dir, out)
    if refusal is not None:
        raise RunError(refusal)
    lines: list[Line] = []
    for one in modules:
        try:
            change, same = _imaged(run_dir, out, one, found, environment, runner)
        except (BuildError, ImageError) as exc:
            lines.append(Line(one.module, "not built", str(exc), None, None))
        else:
            lines.append(Line(one.module, change, None, f"{one.module}/{ELF_FILE}", same))
    return Outcome(tuple(lines), found.identity, lock_asked=driving is not None)


def exit_status(outcome: Outcome) -> int:
    """0 every firmware module was built, else 1. A run with none is 1: nothing was built."""
    made = all(line.change != "not built" for line in outcome.lines)
    return EXIT_MADE if outcome.lines and made else EXIT_NOT_ALL


# --- the command ------------------------------------------------------------------------------

DESCRIPTION = (
    "Build the image of every firmware module a finished run merged. A firmware module is a "
    "module directory the run's log plans for a role of the firmware domain and then merges. "
    "Its files are taken from git at the module's merge commit, and the module in the run's "
    "merged work must be those bytes. It is built with PlatformIO from the tool environment the "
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
NOT_ASKED = (
    "lock: this filesystem refuses the run directory's lock, so whether a command is driving "
    "the run could not be asked; the modules were built as they lay"
)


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
            "lock_asked": outcome.lock_asked,
            "out": str(out),
            "exit_status": status,
            "modules": [
                {
                    "module": line.module,
                    "change": line.change,
                    "reason": line.reason,
                    "image": line.image,
                    "matches_simulated": line.matches_simulated,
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
    if not outcome.lock_asked:
        print(NOT_ASKED)
    for line in outcome.lines:
        tail = f": {line.reason}" if line.reason else ""
        print(f"{line.module}: {line.change}{_SAID_SIMULATED[line.matches_simulated]}{tail}")
    made = sum(1 for line in outcome.lines if line.change != "not built")
    print(f"{made} built, {len(outcome.lines) - made} not built.")
    return status
