"""``python -m physgate.build.firmware.programs``: the programs of a robot simulation's case.

A case (``toolenv/robotsim/scenarios.py``) names programs by their sources, and may say how each
is built. The simulation imports nothing of the harness and runs no build: this command builds
them, in the containment a finished run's image is built in
(:func:`physgate.build.firmware.run.built`: the tool environment read, one folder written, no
network, no home), and writes each ELF beside one record of the sources the build was given. The
simulation holds the sources and the ELF to that record; without one it says that the sources
were given and not checked, and names no proven cause. The record shows that these sources and
nothing else of the design went into the build, and that the build left them as they were. It
does not show that they alone decide the ELF, and says so (:data:`NOT_SHOWN`).

A project's ``platformio.ini`` can name code to run. The containment holds such code; it is
refused besides, because code that runs in a build can put anything into the image, and the
image would then not be the listed sources. So the file is read by a closed list: the options
and flags named here and no other, no character that another reader may take for the end of a
line (:func:`plain_text`), only the pinned platform, and no file beside the ``.ini``,
``src`` and ``include``, where PlatformIO would find boards, libraries and their scripts.
Where nothing contains the build on this machine, nothing is built.
"""

from __future__ import annotations

import argparse
import configparser
import hashlib
import json
import os
import re
import stat
import sys
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from physgate.build.firmware.record import ELF_FILE, PLAIN, Toolchain
from physgate.build.firmware.run import (
    COMPILER,
    MAX_FILE_BYTES,
    MAX_FILES,
    MAX_MODULE_BYTES,
    PLATFORMIO,
    BuildError,
    Found,
    RunError,
    built,
    pinned,
    program_of,
)
from physgate.oslayer.regeneration import Runner
from physgate.toolenv.exceptions import ToolEnvironmentError
from physgate.toolenv.record import measure

KIND, VERSION = "robot_programs", 1
RECORD = "programs.json"
INI = "platformio.ini"
MAX_CASE_BYTES = 8 << 20
MAX_PROGRAMS = 16
#: What a record does not show, as it says itself.
NOT_SHOWN = (
    "a source can name a file of the machine it was built on, or the time of the build, and "
    "neither is looked for or recorded"
)
#: Where a tool environment holds its interpreter and its compiler.
INTERPRETER = "venv/bin/python"
COMPILER_AT = "platformio/packages/toolchain-atmelavr/bin/avr-gcc"

_WORD = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_-]{0,63}")
_WORDS = re.compile(r"[A-Za-z0-9_, \n-]{0,500}")
_NUMBER = re.compile(r"[0-9]{1,8}")
#: A flag that names no file, starts nothing and is handed to no other program.
_FLAG = re.compile(
    r"-W[a-z0-9+=-]*|-D[A-Za-z_][A-Za-z0-9_]*(=[A-Za-z0-9_.+-]+)?|-O[0-3sg]|-g|"
    r"-std=[a-z0-9+]+|-f(?!plugin)[a-z][a-z-]*|-save-temps=obj|-mcall-prologues|"
    r"\$\{env(:[A-Za-z0-9_-]+)?\.build_(src_)?(un)?flags\}"
)


def _flags(value: str) -> bool:
    return all(_FLAG.fullmatch(flag) for flag in value.split())


#: The options a project may set, and what each may hold.
_COMMON = {"default_envs": _WORDS, "description": re.compile(r"[^\n!]{0,200}")}
_OPTIONS: Mapping[str, re.Pattern[str] | None] = {
    "platform": re.compile(r"platformio/atmelavr@[0-9]+\.[0-9]+\.[0-9]+"),
    "board": _WORD,
    "framework": re.compile(r"arduino"),
    "extends": re.compile(r"env:[A-Za-z0-9_-]{1,64}"),
    "monitor_speed": _NUMBER,
    # None: a list of flags.
    "build_flags": None,
    "build_src_flags": None,
    "build_unflags": None,
}


@dataclass(frozen=True)
class Program:
    """A program of the case: its source folder, the project in it and the environment to build."""

    name: str
    folder: Path
    project: str
    environment: str


def plain_text(ini: bytes) -> str:
    """The text of a ``platformio.ini``, its lines ended the same for every reader.

    PlatformIO opens the file as text, where a lone carriage return ends a line; a parser given
    the same text as a string does not end one there. Other readers split at more: a vertical
    tab, a form feed, the separators of Unicode. So a line ends with a line feed here, with or
    without one carriage return before it, and every other control, format or separator character
    but the space and the tab is refused, a byte order mark among them.

    Raises:
        BuildError: it is not UTF-8, or holds such a character.
    """
    try:
        text = ini.decode("utf-8").replace("\r\n", "\n")
    except UnicodeDecodeError as exc:
        msg = f"{INI} cannot be read as a plain configuration"
        raise BuildError(msg) from exc
    for char in text:
        if char not in " \t\n" and unicodedata.category(char)[0] in "CZ":
            msg = f"{INI} holds the character U+{ord(char):04X}, which is not allowed here"
            raise BuildError(msg)
    return text


def refuse_code(ini: bytes) -> None:
    """Refuse a ``platformio.ini`` that asks for more than compiling the project's sources.

    Raises:
        BuildError: it is not read as PlatformIO would read it, or holds an option, a flag, a
            platform or a section outside the closed list.
    """
    parser = configparser.ConfigParser(inline_comment_prefixes=("#", ";"), interpolation=None)
    try:
        parser.read_string(plain_text(ini))
    except configparser.Error as exc:
        msg = f"{INI} cannot be read as a plain configuration"
        raise BuildError(msg) from exc
    if parser.defaults():
        msg = f"{INI} sets something for every section, which is not allowed here"
        raise BuildError(msg)
    for section in parser.sections():
        common = section == "platformio"
        if not common and re.fullmatch(r"env(:[A-Za-z0-9_-]{1,64})?", section) is None:
            msg = f"{INI} holds a section that is not allowed here"
            raise BuildError(msg)
        for option, value in parser.items(section):
            allowed = _COMMON if common else _OPTIONS
            if option not in allowed:
                msg = f"{INI} sets {option[:60]!r}, which is not allowed here"
                raise BuildError(msg)
            held = allowed[option]
            if not (_flags(value) if held is None else held.fullmatch(value.strip())):
                msg = f"{INI} sets {option!r} to something that is not allowed here"
                raise BuildError(msg)


def sources(folder: Path) -> dict[str, bytes]:
    """Every file beneath ``folder`` by its place in it, read through no link.

    Raises:
        BuildError: something in it is a link, no regular file, has a second name on disk, is
            not plainly named or cannot be read, or there is more than the bounds.
    """
    found: dict[str, bytes] = {}
    total = 0

    def unread(error: OSError) -> None:
        msg = "a folder of the sources cannot be read"
        raise BuildError(msg) from error

    if os.path.realpath(folder) != str(folder):
        msg = "the folder of the sources is a link or lies behind one"
        raise BuildError(msg)
    for top, folders, names in os.walk(folder, onerror=unread):
        for name in (*folders, *names):
            if re.fullmatch(PLAIN, name) is None or os.path.islink(os.path.join(top, name)):
                msg = "the sources hold a link or a name that is not plain"
                raise BuildError(msg)
        for name in names:
            path = Path(top) / name
            try:
                descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
                with os.fdopen(descriptor, "rb") as handle:
                    held = os.fstat(handle.fileno())
                    if not stat.S_ISREG(held.st_mode) or held.st_nlink != 1:
                        msg = "the sources hold something that is no regular file of one name"
                        raise BuildError(msg)
                    data = handle.read(MAX_FILE_BYTES + 1)
            except OSError as exc:
                unread(exc)
            total += len(data)
            if len(data) > MAX_FILE_BYTES or total > MAX_MODULE_BYTES or len(found) >= MAX_FILES:
                msg = "the sources hold more files or bytes than a build is given"
                raise BuildError(msg)
            found[path.relative_to(folder).as_posix()] = data
    return found


def project_files(found: Mapping[str, bytes], project: str) -> dict[str, bytes]:
    """The project's files by their place in it, held to what a build may be given.

    Raises:
        BuildError: a source lies outside the project, where it would be listed and not built
            from, or beside its ``platformio.ini``, ``src`` and ``include``; or the project's
            configuration is refused (:func:`refuse_code`).
    """
    prefix = "" if project == "." else f"{project}/"
    files: dict[str, bytes] = {}
    for path, data in found.items():
        inside = path.removeprefix(prefix)
        if not path.startswith(prefix):
            msg = f"{path} lies outside the project, so the program is not built from it"
            raise BuildError(msg)
        if inside != INI and inside.split("/")[0] not in ("src", "include"):
            msg = f"{inside} is not a file a project may hold here"
            raise BuildError(msg)
        files[inside] = data
    if INI not in files:
        msg = f"the project holds no {INI}"
        raise BuildError(msg)
    refuse_code(files[INI])
    return files


def read_programs(case: Path) -> list[Program]:
    """The programs a case asks to be built.

    Raises:
        RunError: the case cannot be read, or gives them otherwise than expected.
    """
    try:
        if case.stat().st_size > MAX_CASE_BYTES:
            msg = "the case is too large"
            raise RunError(msg)
        told = json.loads(case.read_text(encoding="utf-8"))["firmwares"]
        beside = Path(os.path.realpath(case.parent))
        found = [
            Program(name, beside / one["sources"], build["project"], build["environment"])
            for name, one in told.items()
            if (build := one.get("build")) is not None
        ]
        relative = [str(told[one.name]["sources"]) for one in found]
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError) as exc:
        msg = "the case cannot be read, or names no programs with sources and a build"
        raise RunError(msg) from exc
    if not 0 < len(found) <= MAX_PROGRAMS:
        msg = f"the case asks for {len(found)} programs to be built, not 1 to {MAX_PROGRAMS}"
        raise RunError(msg)
    for place in (*relative, *(one.project for one in found if one.project != ".")):
        if any(re.fullmatch(PLAIN, part) is None for part in place.split("/")):
            msg = "a program's sources or project is no plain place beside the case"
            raise RunError(msg)
    if any(_WORD.fullmatch(one.environment) is None for one in found):
        msg = "a program's environment is not a name"
        raise RunError(msg)
    return found


def toolchain(root: Path) -> Found:
    """The provisioned tool environment at ``root``, measured.

    Raises:
        RunError: it is no whole tool environment.
    """
    real = os.path.realpath(root)
    interpreter = f"{real}/{INTERPRETER}"
    try:
        measured = measure(
            interpreter, [real], native={COMPILER: f"{real}/{COMPILER_AT}"}, forbidden={}
        )
    except (ToolEnvironmentError, OSError) as exc:
        msg = f"{root} is no tool environment to build with: {exc}"
        raise RunError(msg) from exc
    pio, pio_root = program_of((real,))
    held = [one.version for one in measured.distributions if one.name.lower() == PLATFORMIO]
    if not held:
        msg = f"the tool environment holds no {PLATFORMIO}"
        raise RunError(msg)
    identity = Toolchain(
        pio=f"{PLATFORMIO} {held[0]}",
        avr_gcc=measured.native_tools[0].version,
        platformio=pinned(pio_root),
    )
    return Found(measured, measured.roots, pio, identity)


def build_program(one: Program, found: Found, runner: Runner | None) -> tuple[bytes, object]:
    """Build one program; its ELF, and its entry of the record.

    Raises:
        BuildError: it was not built; the sentence says why.
    """
    given = sources(one.folder)
    files = project_files(given, one.project)
    environment, elf, _ = built(found, files, "program", one.environment, runner, unchanged=True)
    if environment != one.environment:
        msg = "the build left another environment's image than the one asked for"
        raise BuildError(msg)
    return elf, {
        "elf_sha256": hashlib.sha256(elf).hexdigest(),
        "project": one.project,
        "environment": environment,
        "sources": {path: hashlib.sha256(data).hexdigest() for path, data in sorted(given.items())},
    }


def main(argv: list[str], runner: Runner | None = None) -> int:
    """The command: 0 every program was built, 2 refused, with nothing written."""
    parser = argparse.ArgumentParser(
        prog="python -m physgate.build.firmware.programs",
        description="Build the programs of a robot simulation's case, contained, from the "
        f"sources it names. Writes one folder with an ELF per program and {RECORD}, which the "
        "simulation takes with --built. Exit status: 0 every program built, 2 none written.",
    )
    parser.add_argument("--case", required=True, type=Path)
    parser.add_argument("--toolenv-root", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path, help="a folder that is not there yet")
    given = parser.parse_args(argv)
    try:
        programs = read_programs(given.case)
        found = toolchain(given.toolenv_root)
        made = []
        for one in programs:
            try:
                made.append((one, *build_program(one, found, runner)))
            except BuildError as exc:
                msg = f"{one.name}: {exc}"
                raise BuildError(msg) from exc
        given.out.mkdir()
        entries = {}
        for at, (one, elf, entry) in enumerate(made):
            file = f"{at}.{ELF_FILE}"
            (given.out / file).write_bytes(elf)
            entries[one.name] = {"elf": file, **entry}  # type: ignore[dict-item]
        record = {
            "kind": KIND,
            "version": VERSION,
            "not_shown": NOT_SHOWN,
            "toolchain": found.identity.model_dump(mode="json"),
            "programs": entries,
        }
        (given.out / RECORD).write_text(json.dumps(record, indent=1) + "\n", encoding="utf-8")
    except (RunError, BuildError, OSError) as exc:
        print(json.dumps({"error": str(exc)}), file=sys.stderr)
        return 2
    print(json.dumps({"built": [one.name for one in programs], "out": str(given.out)}))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
