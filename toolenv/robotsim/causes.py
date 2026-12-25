"""What a case says of its programs: their sources, how each is started, and proven causes.

The harness builds a program from the sources the case gives, contained, and its record binds
the two. Where a finished binary is given without one nothing does, and the report says so.

A cause is one thing changed between two programs bound so. It is told as proven only where
the robot stood in no way before, whatever was taken for what nobody has settled, and stands in
some after that change alone. That is another matter than a trace that says where to look
first, which is a hint (:mod:`verdict`).
"""

from __future__ import annotations

import hashlib
import math
import os
import re
import stat
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace
from typing import Any

from loop import Lift
from quantities import (
    MAX_BYTES,
    Reader,
    RobotError,
    beside,
    digests_under,
    fields,
    read_json,
    read_text,
)
from wiring import Netlist


@dataclass(frozen=True)
class Program:
    """A program as the case tells of it: what it is, its source files by their digest."""

    says: str
    sources: dict[str, str] = field(default_factory=dict)
    #: In the sources, the PlatformIO project and its environment that are built.
    project: str | None = None
    environment: str | None = None
    #: How a hand starts the robot with it; None holds it upright until its motors start.
    start: Lift | None = None
    #: What of that start is our own choice, by its names in the case.
    start_ours: tuple[str, ...] = ()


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
        if program.start is not None:
            ours = (k for k, v in given["start"].items() if v["source"].startswith("ours"))
            program = replace(program, start_ours=tuple(ours))
        if "sources" in given:
            place = f"{where}.sources"
            sources = _sources(case, given["sources"], place)
            program = replace(program, sources=sources)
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
    return lift


def read_built(path: str, programs: dict[str, Program], where: str) -> dict[str, str]:
    """The programs the harness built from the case's own sources: a copy of each in ``where``.

    ``path`` is the record of ``python -m physgate.build.firmware.programs``, which builds in a
    sandbox; nothing is built here, since a project's configuration can name code to run. Every
    program in it is held to the case: the same source files by their digests, the same project
    and environment, and an ELF of the digest the record gives, which is copied as it is read.
    """
    raw = fields(
        read_json(path, "built"),
        "built",
        ("kind", "version", "toolchain", "programs"),
        ("not_shown",),
    )
    if (raw["kind"], raw["version"]) != ("robot_programs", 1):
        raise RobotError("built is no record of built programs")
    if not isinstance(raw["programs"], dict):
        raise RobotError("built.programs is not an object")
    copies = {}
    for at, (name, entry) in enumerate(raw["programs"].items()):
        place = f"built.programs.{name}"
        fields(entry, place, ("elf", "elf_sha256", "project", "environment", "sources"))
        program = programs.get(name)
        if program is None or not program.sources:
            raise RobotError(f"{place} is no program of the case with sources")
        if entry["sources"] != program.sources:
            raise RobotError(f"{place} was built from other sources than the case's")
        if (entry["project"], entry["environment"]) != (program.project, program.environment):
            raise RobotError(f"{place} was built otherwise than the case says")
        data = _elf(beside(path, entry["elf"], f"{place}.elf"), place)
        if hashlib.sha256(data).hexdigest() != entry["elf_sha256"]:
            raise RobotError(f"{place}.elf is not the file that was built")
        copies[name] = os.path.join(where, f"{at}.elf")
        with open(copies[name], "xb") as file:
            file.write(data)
    return copies


def _elf(path: str, where: str) -> bytes:
    """The bytes of one regular file of one name, opened through no link."""
    try:
        opened = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError:
        raise RobotError(f"{where}.elf cannot be read as a plain file") from None
    with os.fdopen(opened, "rb") as file:
        held = os.fstat(file.fileno())
        if not stat.S_ISREG(held.st_mode) or held.st_nlink != 1:
            raise RobotError(f"{where}.elf is no regular file of one name")
        data = file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise RobotError(f"{where}.elf is larger than {MAX_BYTES} bytes")
    return data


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
        if len({(programs[given[k]].project, programs[given[k]].environment)
                for k in ("before", "after")}) != 1:  # fmt: skip
            raise RobotError(f"{where}: the two are not built alike, so it is not one change")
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
