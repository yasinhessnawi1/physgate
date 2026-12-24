"""What a case says of its programs: the files each was built from, and the causes it puts forward.

A cause is one thing changed between two programs. It is told as proven only where that change
alone made the robot stand in more of the ways it may be put together. That is another matter
than a trace that says where to look first, which is a hint (:mod:`verdict`).
"""

from __future__ import annotations

import hashlib
import os
import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from quantities import RobotError, beside, fields
from wiring import Netlist

MAX_SOURCES = 1000
MAX_SOURCE_BYTES = 10_000_000


@dataclass(frozen=True)
class Program:
    """A firmware as the case tells of it: what it is, and its source files by their digest."""

    says: str
    sources: dict[str, str] = field(default_factory=dict)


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


def _sources(folder: str, where: str) -> dict[str, str]:
    """Every file in or under ``folder`` by its digest, so that none can be left out."""
    found = {}
    for here, inner, names in os.walk(folder):
        inner.sort()
        for name in sorted(names):
            path = os.path.join(here, name)
            if os.path.islink(path) or os.path.getsize(path) > MAX_SOURCE_BYTES:
                raise RobotError(f"{where} holds a link or a file too large for a source")
            with open(path, "rb") as file:
                found[os.path.relpath(path, folder)] = hashlib.sha256(file.read()).hexdigest()
            if len(found) > MAX_SOURCES:
                raise RobotError(f"{where} holds more than {MAX_SOURCES} files")
    if not found:
        raise RobotError(f"{where} is no folder with files in it")
    return found


def read_programs(raw: Any, case: str) -> dict[str, Program]:
    """The case's ``firmwares``; a folder of sources lies beside the case at ``case``."""
    if not isinstance(raw, dict):
        raise RobotError("firmwares does not say what each is")
    found = {}
    for name, given in raw.items():
        where = f"firmwares.{name}"
        fields(given, where, ("is",), ("sources",))
        sources = {}
        if "sources" in given:
            place = f"{where}.sources"
            sources = _sources(beside(case, given["sources"], place), place)
        found[name] = Program(_text(given["is"], f"{where}.is"), sources)
    return found


def read_causes(raw: Any, programs: dict[str, Program], netlist: str) -> list[Cause]:
    """The case's ``causes``, each held to be one change between programs of known sources."""
    if not isinstance(raw, list):
        raise RobotError("causes is not a list")
    with open(netlist, encoding="utf-8") as file:
        wiring = Netlist(file.read())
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
        found.append(
            Cause(given["id"], what, tuple(about), _text(given["changed"], f"{where}.changed"),
                  given["before"], given["after"])
        )  # fmt: skip
    return found


def proven_causes(
    causes: Sequence[Cause], settings: Sequence[dict[str, Any]], to_stand: Sequence[str]
) -> list[dict[str, Any]]:
    """The causes whose one change made the robot stand in more ways, with both counts.

    A way counts where the robot stood through every scenario it is to stand through, with the
    model's own choices as usual for both programs alike.
    """

    def ways(name: str) -> int:
        return sum(s["usually_stood_through"][name] == list(to_stand) != [] for s in settings)

    return [
        {
            "id": cause.id,
            "what": cause.what,
            "about": list(cause.about),
            "changed": cause.changed,
            "stood_before": ways(cause.before),
            "stood_after": ways(cause.after),
            "of": len(settings),
        }
        for cause in causes
        if ways(cause.after) > ways(cause.before)
    ]
