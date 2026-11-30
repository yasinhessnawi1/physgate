"""KiCad's command-line program, found in a provisioned KiCad root and run contained.

**Found by the root's own file.** A provisioned KiCad root carries the tool layer's session file
(:func:`physgate.toolenv.session.read_wiring`): where the program is, which folders and links
its configuration needs in a temporary directory, and which variables name the release's
libraries. That file is read here as the tool layer reads it and applied to a folder made for
the one call. Nothing of the root is written, and no path of KiCad is spelled in this module.

**Run where the harness already runs it.** When a module commits a schematic, the harness makes
its exports again inside the tool containment (:mod:`physgate.oslayer.regeneration`): the
program reads the provisioned roots and the system's own places, writes only the folder made
for the call, has no network, and is held to bounds of time, of bytes written and of what it
says. A schematic is a file a run produced, so the picture is made by that same runner, given
the KiCad root alone and withheld nothing more: it has no reach to withhold. A machine that
cannot contain the program (no bubblewrap on Linux, any other system than Linux and macOS)
makes no picture, and the refusal says so.

**One sheet, one file.** The program is given a copy of the schematic alone, in a folder of its
own, as the circuit helper gives it: no project file beside it sets a colour or a rule, and a
sub-sheet's file is not there. Exactly one file must come out, named for the schematic and
within :data:`MAX_PICTURE_BYTES`; anything else is no picture.

The version is the one the root's own record of provisioning names (``provisioned.json``), and
the program's own answer to ``--version``, asked as the harness asks a native tool when it
measures a tool environment, must be that same version: a root whose program answers another
is not used.
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import shutil
import stat
import tempfile
from dataclasses import dataclass
from pathlib import Path

from physgate.oslayer.containment import ContainmentError
from physgate.oslayer.harness_temp import harness_temp_dir
from physgate.oslayer.regeneration import (
    RegenerationBoundError,
    contained_runner,
    wrapper_on,
)
from physgate.oslayer.regeneration import Runner as Runner  # noqa: PLC0414 - the run's module's
from physgate.toolenv.exceptions import ToolEnvironmentError
from physgate.toolenv.record import run_program
from physgate.toolenv.session import (
    REFUSED_PREFIXES,
    REFUSED_VARIABLES,
    SessionWiring,
    read_wiring,
)

#: The program's name in a KiCad root's session file.
PROGRAM = "kicad-cli"
#: The variable that names a provisioned KiCad root, when no option does.
ROOT_VARIABLE = "PHYSGATE_KICAD_ROOT"
#: The record provisioning writes at a KiCad root, which names the release it copied, and the
#: most of it that is read.
PROVISIONED_FILE = "provisioned.json"
MAX_PROVISIONED_BYTES = 1 << 20
#: How long one export may take, in seconds.
TIMEOUT_S = 300.0
#: The most a picture may hold.
MAX_PICTURE_BYTES = 8 << 20
_VERSION = re.compile(r"[0-9][0-9A-Za-z.+~-]{0,63}")
#: The variables the call's own environment holds, which a root's file may not set.
_TAKEN = ("PATH", "HOME", "TMPDIR", "LANG")


class KicadError(RuntimeError):
    """KiCad's program cannot be found, wired, contained or run, or made no one picture."""


@dataclass(frozen=True)
class Kicad:
    """A provisioned KiCad root as its own file wires it, and the program's version."""

    root: Path
    program: Path
    wiring: SessionWiring
    version: str


def _inside(path: str, root: str) -> bool:
    return path == root or path.startswith(root.rstrip(os.sep) + os.sep)


def found(root: Path) -> Kicad:
    """The KiCad at ``root``: its program by the root's own file, and the version it answers.

    Raises:
        KicadError: the root carries no session file or a refused one, names no program of
            that name, the program is not an executable file inside the root, or it does not
            answer its version.
    """
    real = os.path.realpath(root)
    try:
        wiring = read_wiring(Path(real))
    except ToolEnvironmentError as exc:
        raise KicadError(str(exc)) from exc
    if wiring is None or PROGRAM not in wiring.programs:
        msg = f"{root} is not a provisioned KiCad root: its session file names no {PROGRAM}"
        raise KicadError(msg)
    program = os.path.realpath(Path(real) / wiring.programs[PROGRAM])
    if not (_inside(program, real) and os.path.isfile(program) and os.access(program, os.X_OK)):
        msg = f"the {PROGRAM} the root's session file names is not an executable file inside it"
        raise KicadError(msg)
    answer = run_program([program, "--version"])
    lines = (answer or "").strip().splitlines()
    if not lines or _VERSION.fullmatch(lines[-1].strip()) is None:
        msg = f"{PROGRAM} did not answer its version"
        raise KicadError(msg)
    provisioned = provisioned_version(Path(real))
    if lines[-1].strip() != provisioned:
        msg = (
            f"{PROGRAM} answers a version that is not the one its root's own record of "
            f"provisioning names ({provisioned}): the root is not as it was provisioned"
        )
        raise KicadError(msg)
    return Kicad(Path(real), Path(program), wiring, provisioned)


def provisioned_version(root: Path) -> str:
    """The KiCad version the root's own record of provisioning names.

    Raises:
        KicadError: the root holds no such record, or it names no version.
    """
    path = root / PROVISIONED_FILE
    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_PROVISIONED_BYTES:
            raise ValueError
        held = json.loads(path.read_bytes())
        version = held.get("kicad") if isinstance(held, dict) else None
    except (OSError, ValueError, RecursionError):
        version = None
    if not isinstance(version, str) or _VERSION.fullmatch(version) is None:
        msg = f"the root's {PROVISIONED_FILE} names no KiCad version: it is no provisioned root"
        raise KicadError(msg)
    return version


def _environment(kicad: Kicad, work: Path) -> dict[str, str]:
    """The call's environment: a home and a temporary directory of its own, the root wired in.

    Raises:
        KicadError: an entry of the root's file cannot be held to the root or to the call's
            temporary directory.
    """
    temp, home = work / "temp", work / "home"
    temp.mkdir()
    home.mkdir()
    root = str(kicad.root)
    made = set()
    for relative in kicad.wiring.directories:
        (temp / relative).mkdir(parents=True, exist_ok=True)
        made.add(str(temp / relative))
    for name, relative in kicad.wiring.links.items():
        link, target = temp / name, os.path.realpath(kicad.root / relative)
        if str(link.parent) not in made or not (_inside(target, root) and os.path.exists(target)):
            msg = "a link of the root's session file is not beneath a folder it makes, or leaves it"
            raise KicadError(msg)
        link.symlink_to(kicad.root / relative)
    variables: dict[str, str] = {}
    for name, value in kicad.wiring.variables.items():
        rest = value.replace("{temp}", "").replace("{root}", "")
        if (
            name in REFUSED_VARIABLES
            or name.startswith(REFUSED_PREFIXES)
            or name in _TAKEN
            or "{" in rest
            or "}" in rest
        ):
            msg = "a variable of the root's session file is one the call's start is built on"
            raise KicadError(msg)
        variables[name] = value.replace("{temp}", str(temp)).replace("{root}", root)
    return {
        "PATH": f"/usr/bin{os.pathsep}/bin",
        "HOME": str(home),
        "TMPDIR": str(temp),
        "LANG": "C.UTF-8",
        **variables,
    }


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


def exported(kicad: Kicad, schematic: bytes, name: str, runner: Runner | None = None) -> bytes:
    """KiCad's SVG of ``schematic``, given to the program as the file ``name`` alone.

    Raises:
        KicadError: the program cannot be contained here, passed a bound, ran out of time,
            ended with an error, or left anything but one regular file named for the schematic
            within :data:`MAX_PICTURE_BYTES`.
    """
    run = default_runner() if runner is None else runner
    stem = name.removesuffix(".kicad_sch")
    work = Path(
        os.path.realpath(tempfile.mkdtemp(prefix="physgate-schematic-", dir=harness_temp_dir()))
    )
    try:
        given, out = work / "in", work / "out"
        given.mkdir()
        out.mkdir()
        (given / name).write_bytes(schematic)
        env = _environment(kicad, work)
        argv = [str(kicad.program), "sch", "export", "svg", "--output", str(out), str(given / name)]
        try:
            # What the program said is never read: only how it ended and the file it left.
            code, _ = run(argv, work, env, TIMEOUT_S, [str(kicad.root)])
        except ContainmentError as exc:
            msg = f"{PROGRAM} cannot be contained on this machine, so it is not run: {exc}"
            raise KicadError(msg) from exc
        except RegenerationBoundError as exc:
            msg = f"{PROGRAM} was ended: {exc}"
            raise KicadError(msg) from exc
        except OSError as exc:
            msg = f"{PROGRAM} could not be started: {exc.strerror or exc}"
            raise KicadError(msg) from exc
        if code is None:
            msg = f"{PROGRAM} ran out of its {TIMEOUT_S:g} s"
            raise KicadError(msg)
        if code != 0:
            msg = f"{PROGRAM} ended with an error and made no picture"
            raise KicadError(msg)
        return _one_file(out, f"{stem}.svg")
    finally:
        _remove(work)


def _one_file(out: Path, expected: str) -> bytes:
    """The bytes of the one regular file ``expected`` in ``out``, when it is all ``out`` holds."""
    try:
        with os.scandir(out) as entries:
            left = sorted(entry.name for entry in entries)
        if left != [expected]:
            msg = (
                f"{PROGRAM} left {len(left)} files, not the one picture of the one sheet: a "
                "schematic that draws on a sub-sheet has no one picture"
            )
            raise KicadError(msg)
        descriptor = os.open(out / expected, os.O_RDONLY | os.O_NOFOLLOW)
        with os.fdopen(descriptor, "rb") as handle:
            if not stat.S_ISREG(os.fstat(handle.fileno()).st_mode):
                msg = f"what {PROGRAM} left is not a regular file"
                raise KicadError(msg)
            data = handle.read(MAX_PICTURE_BYTES + 1)
    except OSError as exc:
        msg = f"what {PROGRAM} left cannot be read: {exc.strerror or exc}"
        raise KicadError(msg) from exc
    if len(data) > MAX_PICTURE_BYTES:
        msg = f"the picture is over {MAX_PICTURE_BYTES} bytes"
        raise KicadError(msg)
    return data
