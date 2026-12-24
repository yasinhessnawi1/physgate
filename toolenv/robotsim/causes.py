"""What a case says of its programs: their sources, how each is started, and proven causes.

A program is built here from the sources the case gives. Where a finished binary is given
beside them nothing binds the two, and the report says so.

A cause is one thing changed between two programs built here. It is told as proven only where
the robot stood in no way before, whatever was taken for what nobody has settled, and stands in
some after that change alone. That is another matter than a trace that says where to look
first, which is a hint (:mod:`verdict`).
"""

from __future__ import annotations

import math
import os
import re
import shutil
import subprocess
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace
from typing import Any

from loop import Lift
from quantities import Reader, RobotError, beside, digests_under, fields, read_text
from wiring import Netlist

#: A build that takes longer than this is given up.
BUILD_S = 600


@dataclass(frozen=True)
class Program:
    """A program as the case tells of it: what it is, its source files by their digest."""

    says: str
    sources: dict[str, str] = field(default_factory=dict)
    #: The folder of the sources, and in it the PlatformIO project and its environment to build.
    folder: str | None = None
    project: str | None = None
    environment: str | None = None
    #: How a hand starts the robot with it; None holds it upright until its motors start.
    start: Lift | None = None


@dataclass(frozen=True)
class Cause:
    """One thing that was changed between two programs, and what was wrong before."""

    id: str
    what: str
    about: tuple[str, ...]
    changed: str
    before: str
    after: str


def _text(raw: Any, where: str) -> str:
    if not isinstance(raw, str) or not raw.strip():
        raise RobotError(f"{where} is not a few words")
    return raw


def _sources(case: str, name: Any, where: str) -> dict[str, str]:
    """Every file in or under the folder ``name`` beside the case, by its digest."""
    folder = os.path.normpath(beside(case, name, where))
    beneath = os.path.relpath(folder, os.path.dirname(os.path.abspath(case)))
    real = os.path.realpath(os.path.dirname(os.path.abspath(case)))
    if os.path.realpath(folder) != os.path.normpath(os.path.join(real, beneath)):
        raise RobotError(f"{where} is a link or lies behind one")
    return digests_under(folder, where)


def read_programs(raw: Any, case: str) -> dict[str, Program]:
    """The case's ``firmwares``; a folder of sources lies beside the case at ``case``."""
    if not isinstance(raw, dict):
        raise RobotError("firmwares does not say what each is")
    found = {}
    for name, given in raw.items():
        where = f"firmwares.{name}"
        fields(given, where, ("is",), ("sources", "build", "start"))
        program = Program(_text(given["is"], f"{where}.is"), start=_start(given, where))
        if "sources" in given:
            place = f"{where}.sources"
            sources = _sources(case, given["sources"], place)
            program = replace(
                program, sources=sources, folder=beside(case, given["sources"], place)
            )
        if "build" in given:
            build = fields(given["build"], f"{where}.build", ("project", "environment"))
            project, named = (
                _text(build[k], f"{where}.build.{k}") for k in ("project", "environment")
            )
            if os.path.normpath(f"{project}/platformio.ini") not in program.sources:
                raise RobotError(f"{where}.build.project holds no platformio.ini of the sources")
            if not re.fullmatch(r"[A-Za-z0-9_]+", named):
                raise RobotError(f"{where}.build.environment is not a name")
            program = replace(program, project=os.path.normpath(project), environment=named)
        found[name] = program
    return found


def _start(given: dict[str, Any], where: str) -> Lift | None:
    if "start" not in given:
        return None
    where = f"{where}.start"
    raw = fields(given["start"], where, ("rests_at", "still", "lifted_over", "held"))
    reader = Reader()
    lift = Lift(
        reader.number(raw["rests_at"], f"{where}.rests_at", "angle", low=-math.inf),
        *(reader.number(raw[k], f"{where}.{k}", "time") for k in ("still", "lifted_over", "held")),
    )
    if reader.assumed:
        raise RobotError(f"{reader.assumed[0]['what']} is assumed: how it is started is chosen")
    if lift.over_s <= 0:
        raise RobotError(f"{where}.lifted_over is no time at all")
    return lift


def build(program: Program, name: str, where: str) -> str:
    """Build ``program`` from a copy of its sources in the empty folder ``where``; the ELF.

    PlatformIO runs offline on the tool environment's own packages, with nothing of the caller's
    environment, and the copy is held to the digests the report will give.
    """
    if program.folder is None or program.project is None or program.environment is None:
        raise RobotError(f"no program file is given for {name}, and the case does not build it")
    copy, core = os.path.join(where, "sources"), os.path.join(where, "core")
    shutil.copytree(program.folder, copy, symlinks=True)
    if digests_under(copy, f"the sources of {name}") != program.sources:
        raise RobotError(f"the sources of {name} changed while they were read")
    tools = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "platformio")
    os.mkdir(core)
    os.mkdir(os.path.join(where, "home"))
    for part in ("platforms", "packages", "lib"):
        if os.path.exists(os.path.join(tools, part)):
            os.symlink(os.path.join(tools, part), os.path.join(core, part))
    nowhere = "http://127.0.0.1:9"
    try:
        done = subprocess.run(  # noqa: S603 - the tool environment's own program, no shell
            [os.path.join(os.path.dirname(sys.executable), "pio"), "run", "-j", "2",
             "-d", os.path.join(copy, program.project), "-e", program.environment],
            cwd=where, capture_output=True, text=True, timeout=BUILD_S, check=False,
            env={
                "PATH": "/usr/bin:/bin", "LC_ALL": "C", "PYTHONDONTWRITEBYTECODE": "1",
                "HOME": os.path.join(where, "home"),
                "PLATFORMIO_CORE_DIR": core,
                "PLATFORMIO_BUILD_DIR": os.path.join(where, "build"),
                "PLATFORMIO_WORKSPACE_DIR": os.path.join(where, "workspace"),
                "PLATFORMIO_CACHE_DIR": os.path.join(where, "cache"),
                "PLATFORMIO_SETTING_ENABLE_TELEMETRY": "no",
                "PLATFORMIO_SETTING_CHECK_PLATFORMIO_INTERVAL": "36500",
                "PLATFORMIO_NO_ANSI": "true",
                "PLATFORMIO_DISABLE_PROGRESSBAR": "true",
                "HTTP_PROXY": nowhere, "HTTPS_PROXY": nowhere, "ALL_PROXY": nowhere,
            },
        )  # fmt: skip
    except (OSError, subprocess.TimeoutExpired) as error:
        raise RobotError(f"{name} cannot be built here: {type(error).__name__}") from None
    elf = os.path.join(where, "build", program.environment, "firmware.elf")
    if done.returncode or not os.path.isfile(elf):
        last = [line for line in (done.stdout + done.stderr).splitlines() if line.strip()][-3:]
        raise RobotError(f"{name} does not build from its sources: {' / '.join(last)[:500]}")
    return elf


def read_causes(raw: Any, programs: dict[str, Program], netlist: str) -> list[Cause]:
    """The case's ``causes``, each held to be one change between programs of known sources."""
    if not isinstance(raw, list):
        raise RobotError("causes is not a list")
    wiring = Netlist(read_text(netlist, "netlist"))
    known = {*wiring.values, *wiring.nets}
    found: list[Cause] = []
    for at, given in enumerate(raw):
        where = f"causes[{at}]"
        fields(given, where, ("id", "what", "about", "changed", "before", "after"))
        if not isinstance(given["id"], str) or not re.fullmatch(
            r"[a-z][a-z0-9-]{0,63}", given["id"]
        ):
            raise RobotError(f"{where}.id is not small letters, digits and dashes")
        if given["id"] in {cause.id for cause in found}:
            raise RobotError(f"{where}.id is there twice")
        what = _text(given["what"], f"{where}.what")
        if re.search(r"\d", what):
            raise RobotError(f"{where}.what holds a figure")
        about = given["about"]
        if not isinstance(about, list) or not about or not all(ref in known for ref in about):
            raise RobotError(f"{where}.about names something that is not in the wiring")
        for end in ("before", "after"):
            if given[end] not in programs or not programs[given[end]].sources:
                raise RobotError(f"{where}.{end} is no firmware whose sources are given")
        before, after = (programs[given[end]].sources for end in ("before", "after"))
        differ = [name for name in {*before, *after} if before.get(name) != after.get(name)]
        if len(differ) != 1:
            raise RobotError(f"{where}: {len(differ)} source files differ, so it is not one change")
        if programs[given["before"]].start != programs[given["after"]].start:
            raise RobotError(f"{where}: the two are not started alike, so it is not one change")
        found.append(
            Cause(given["id"], what, tuple(about), _text(given["changed"], f"{where}.changed"),
                  given["before"], given["after"])
        )  # fmt: skip
    return found


def proven_causes(
    causes: Sequence[Cause],
    settings: Sequence[dict[str, Any]],
    to_stand: Sequence[str],
    never_stood: Callable[[str], bool],
) -> list[dict[str, Any]]:
    """The causes whose one change made the robot stand, with how many ways it stood in.

    A way counts where the robot stood through every scenario it is to stand through: usually,
    with the model's own choices as usual, and surely, with every one of them made otherwise too.
    ``never_stood`` says of a program that it stood in no way under any of them.
    """

    def ways(name: str, how: str) -> int:
        return sum(s[how][name] == list(to_stand) != [] for s in settings)

    found = []
    for cause in causes:
        usual = [ways(name, "usually_stood_through") for name in (cause.before, cause.after)]
        sure = [ways(name, "stood_through") for name in (cause.before, cause.after)]
        if usual[0] or sure[0] or not usual[1] or not never_stood(cause.before):
            continue
        found.append(
            {
                "id": cause.id,
                "what": cause.what,
                "about": list(cause.about),
                "changed": cause.changed,
                "stood_before": usual[0],
                "stood_after": usual[1],
                "stood_surely_before": sure[0],
                "stood_surely_after": sure[1],
                "of": len(settings),
            }
        )
    return found
