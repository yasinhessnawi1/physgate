"""``python -m physgate.build.schematics RUN``: a picture of every schematic a finished run holds.

**Which schematics.** A run's merged modules lie in its integration worktree
(``<run>/worktrees/_integration/<module directory>``), the checkout of the run branch. The module
directories are the ones the run's event log plans for a subtask it then merged. A schematic is
a file ``<name>.kicad_sch`` directly in such a directory.

**Held to what the module committed.** No record of a module names its schematic's bytes, so the
file as it lies proves nothing. The picture is made from the bytes git holds for the file at the
module's merge commit, as the run's log names it, read through the harness's own git layer
against a clean object store. The file in the merged work is compared with those bytes; where
it differs, no picture is made and the line says so, because the screen shows that file beside
the picture.

**Made by the provisioned KiCad**, contained (:mod:`.kicad`), then set to repeat its bytes
and its strokes joined into lines (:func:`.record.repeatable`) and judged by the rule the
operator UI serves a picture under (:func:`physgate.ui.design_files.svg_refusal`): a picture the
screen would refuse is not written. That includes its size: the screen reads at most
:data:`physgate.ui.design_files.MAX_SVG_BYTES`, a bound on what judging a picture costs in
memory, and that one constant is the bound here, so a picture over it is refused, never let
through by a bound of its own.

**Where.** ``<run>/schematics/<module directory>/<name>.svg`` with ``<name>.picture.json`` beside
it, or beneath ``--out``. The same convention as a run's drawings folder: a folder of derived
views inside the run's directory, which no reader of a run's records lists, digests or enters;
a real directory at every step, never a link; every file written new under a name of its own
and renamed into place, never linked; no file named as a run's own records are. An ``--out``
inside the run's directory that is not that folder is refused, judged by which directory each
of its parents is and not by its spelling (a run named in another letter case, on a volume that
folds case, is the same run): nothing is written into a module,
the design-state graph or any record of the run. The record is written after its picture, so a
process stopped between the two leaves a record that names other bytes, which the screen says.

**After the run is over.** A command that drives a run holds the run directory's lock for as
long as it does. This command asks for that lock without waiting and refuses when it cannot
have it. It does not read the run's state: a run that halted or waits on a person, with no
process driving it, is pictured from what it merged so far.

The lock probe, the refusal of ``--out`` and the write under a new name are written here as the
drawings' run command writes them; the two are not yet one module.
"""

from __future__ import annotations

import argparse
import fcntl
import json
import os
import re
import secrets
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from physgate.build.schematics.kicad import (
    ROOT_VARIABLE,
    Kicad,
    KicadError,
    Runner,
    exported,
    found,
)
from physgate.build.schematics.record import (
    PICTURE_SUFFIX,
    PICTURES,
    PLAIN,
    RECORD_SUFFIX,
    SCHEMATIC_SUFFIX,
    PictureError,
    Stem,
    record_of,
    render,
    repeatable,
)
from physgate.orchestrator.events import restarted_as
from physgate.orchestrator.exceptions import GitError
from physgate.orchestrator.git import git, git_blob
from physgate.ui.design_files import MAX_SVG_BYTES as MAX_SVG_BYTES  # noqa: PLC0414 - the bound
from physgate.ui.design_files import svg_refusal

#: The run's event log, the most of it that is read, and where its merged modules lie.
EVENTS = "events.jsonl"
MAX_LOG_BYTES = 256 << 20
INTEGRATION = ("worktrees", "_integration")
#: The most of a schematic that is read.
MAX_SCHEMATIC_BYTES = 10_000_000
EXIT_MADE, EXIT_NOT_ALL, EXIT_REFUSED = 0, 1, 2

_MODULE_DIR = re.compile(rf"{PLAIN}(/{PLAIN})*")
_SCHEMATIC = re.compile(rf"({Stem}){re.escape(SCHEMATIC_SUFFIX)}")
_COMMIT = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
Change = Literal["made", "made again", "unchanged", "not pictured"]


class RunError(ValueError):
    """The run cannot be read, is being driven, or the folder to write into is refused."""


@dataclass(frozen=True)
class Schematic:
    """A schematic a merged module holds, and the commit its bytes are held to."""

    module: str
    name: str
    stem: str
    path: Path
    commit: str


@dataclass(frozen=True)
class Line:
    """What was done about one schematic, and why when no picture was made."""

    module: str
    schematic: str
    change: Change
    reason: str | None
    picture: str | None


@dataclass(frozen=True)
class Outcome:
    """What one call did: a line per schematic, and whether the lock could be asked."""

    lines: tuple[Line, ...]
    kicad_version: str
    lock_asked: bool


# --- the run ----------------------------------------------------------------------------------


def driven(run_dir: Path) -> bool | None:
    """Whether a command is driving the run now; None when this filesystem cannot say.

    A driving command holds the run directory's lock for as long as it drives (``run`` and
    ``resume`` alone; a ``decompose`` alone or shared). Asking
    for it exclusively, without waiting, fails exactly while one does. The lock is given back
    at once: this is a look, and a run started after it is not seen.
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


def _real_folder(root: Path, relative: str) -> Path | None:
    """The folder ``relative`` under ``root`` when every step to it is a real directory."""
    here = root
    for step in relative.split("/"):
        here = here / step
        if here.is_symlink() or not here.is_dir():
            return None
    return here


def merged_modules(run_dir: Path) -> dict[str, str]:
    """Each merged module directory of the run, with its last merge commit, in the plan's order.

    The log is read line by line as JSON, for two kinds of line alone: a subtask's plan line
    gives its module directory, and its last ``merged`` line the commit. A last line cut
    mid-write is left out, as the run's own reader leaves it out. A module directory that is
    not plain names, or a commit that is no object name, is no module here.

    Raises:
        RunError: the directory holds no event log, the log cannot be read, or a whole line of
            it is not a JSON object.
    """
    log = run_dir / EVENTS
    try:
        if log.is_symlink() or not log.is_file():
            msg = f"{run_dir} holds no {EVENTS}: it is not a run's directory"
            raise RunError(msg)
        if log.stat().st_size > MAX_LOG_BYTES:
            msg = f"the run's event log is over {MAX_LOG_BYTES} bytes"
            raise RunError(msg)
        raw = log.read_bytes()
    except OSError as exc:
        msg = f"the run's event log cannot be read: {exc.strerror or exc}"
        raise RunError(msg) from exc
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
        for old, new in restarted_as(held):  # a successor, in its predecessor's directory
            if old in planned:
                planned.setdefault(new, planned[old])
        subtask, kind = held.get("subtask_id"), held.get("kind")
        if not isinstance(subtask, str):
            continue
        module, commit = held.get("module_dir"), held.get("merge_commit")
        if kind == "subtask_planned" and isinstance(module, str):
            planned.setdefault(subtask, module)
        elif kind == "merged" and isinstance(commit, str):
            commits[subtask] = commit
    return {
        module: commits[subtask]
        for subtask, module in planned.items()
        if subtask in commits
        and _MODULE_DIR.fullmatch(module) is not None
        and _COMMIT.fullmatch(commits[subtask]) is not None
    }


def schematics(run_dir: Path) -> tuple[Schematic, ...]:
    """Every schematic directly in a merged module directory of the run's merged work.

    Raises:
        RunError: as :func:`merged_modules`.
    """
    integration = run_dir.joinpath(*INTEGRATION)
    listed: list[Schematic] = []
    for module, commit in merged_modules(run_dir).items():
        folder = _real_folder(integration, module)
        if folder is None:
            continue
        with os.scandir(folder) as entries:
            names = sorted(entry.name for entry in entries)
        for name in names:
            matched = _SCHEMATIC.fullmatch(name)
            if matched is not None:
                listed.append(Schematic(module, name, matched.group(1), folder / name, commit))
    return tuple(listed)


def _as_it_lies(path: Path) -> bytes:
    """The schematic's bytes in the merged work, through no link.

    Raises:
        PictureError: it is a link, no regular file, too large, or cannot be read.
    """
    try:
        if path.is_symlink() or not path.is_file():
            msg = "the schematic in the merged work is a link or no file"
            raise PictureError(msg)
        with path.open("rb") as handle:
            data = handle.read(MAX_SCHEMATIC_BYTES + 1)
    except OSError as exc:
        msg = f"the schematic in the merged work cannot be read: {exc.strerror or exc}"
        raise PictureError(msg) from exc
    if len(data) > MAX_SCHEMATIC_BYTES:
        msg = f"the schematic is over {MAX_SCHEMATIC_BYTES} bytes"
        raise PictureError(msg)
    return data


def committed(run_dir: Path, one: Schematic) -> bytes:
    """The schematic's bytes as its module's merge commit holds them.

    Raises:
        PictureError: git holds no such file at that commit, or it is too large.
    """
    integration = run_dir.joinpath(*INTEGRATION)
    spec = f"{one.commit}:{one.module}/{one.name}"
    try:
        size = int(git(integration, "cat-file", "-s", spec, objects_only=True))
        if size > MAX_SCHEMATIC_BYTES:
            msg = f"the committed schematic is over {MAX_SCHEMATIC_BYTES} bytes"
            raise PictureError(msg)
        return git_blob(integration, spec)
    except (GitError, OSError, ValueError) as exc:
        msg = "the module's merge commit holds no such schematic that git can read"
        raise PictureError(msg) from exc


# --- the folder -------------------------------------------------------------------------------


def out_refusal(run_dir: Path, out: Path) -> str | None:
    """Why the pictures are not written into ``out``, or None when they are."""
    if out.is_symlink():
        return f"{out} is a symbolic link: a run's pictures are written into a real directory"
    if out.exists() and not out.is_dir():
        return f"{out} is not a directory"
    real, own = out.resolve(), (run_dir / PICTURES).resolve()
    if _same_place(real, own):
        return None
    # By what the folders are, never by how they are spelt: on a volume that folds letter case
    # the run named in another case is the same run, and its text is no part of this path's.
    if any(_same_place(place, run_dir) for place in (real, *real.parents)):
        return (
            f"{out} is inside the run's directory and is not its {PICTURES} folder: nothing is "
            "written into a module, the design-state graph or any other record of the run"
        )
    if any((real / name).exists() for name in (EVENTS, "run.json")):
        return f"{out} is a run's directory: name a folder for the pictures"
    return None


def _same_place(one: Path, other: Path) -> bool:
    """Whether two paths are one place: the same file where both exist, else the same text."""
    try:
        return os.path.samefile(one, other)
    except OSError:
        return one == other


def _folder(out: Path, module: str) -> Path:
    """The module's folder beneath ``out``, each step made as a real directory or found as one.

    Raises:
        PictureError: a step is a link or no directory.
    """
    out.mkdir(parents=True, exist_ok=True)
    here = out
    for step in module.split("/"):
        here = here / step
        if here.is_symlink() or (here.exists() and not here.is_dir()):
            msg = "a folder on the way to the picture is a link or no directory"
            raise PictureError(msg)
        here.mkdir(exist_ok=True)
    return here


def _held(path: Path) -> bytes | None:
    """The bytes at ``path``, or None when nothing is there.

    Raises:
        PictureError: what is there is a link or no regular file: it is not replaced.
    """
    if path.is_symlink() or (path.exists() and not path.is_file()):
        msg = f"{path.name} in the pictures folder is a link or no file: it is not replaced"
        raise PictureError(msg)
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


def _placed(folder: Path, stem: str, picture: bytes, record: bytes) -> Change:
    """Put the picture and then its record in ``folder``; what that changed.

    Raises:
        PictureError: a name there is a link or no regular file.
        OSError: a file cannot be written.
    """
    at, beside = folder / f"{stem}{PICTURE_SUFFIX}", folder / f"{stem}{RECORD_SUFFIX}"
    before = (_held(at), _held(beside))
    if before == (picture, record):
        return "unchanged"
    _write_new(at, picture)
    _write_new(beside, record)
    return "made" if before == (None, None) else "made again"


# --- one picture, and all of them --------------------------------------------------------------


def _pictured(
    run_dir: Path, out: Path, one: Schematic, kicad: Kicad, runner: Runner | None
) -> Change:
    """Make and place the picture of ``one``.

    Raises:
        PictureError, KicadError: no picture was made; the sentence says why.
    """
    held = committed(run_dir, one)
    if _as_it_lies(one.path) != held:
        msg = (
            "the schematic in the run's merged work is not the bytes its module's merge "
            "committed: no picture is made of either"
        )
        raise PictureError(msg)
    picture = repeatable(exported(kicad, held, one.name, runner), f"{one.stem}{PICTURE_SUFFIX}")
    if len(picture) > MAX_SVG_BYTES:
        msg = (
            f"the picture holds {len(picture)} bytes and the screen reads at most "
            f"{MAX_SVG_BYTES}, so it is not written"
        )
        raise PictureError(msg)
    refusal = svg_refusal(picture)
    if refusal is not None:
        msg = f"the screen would not show KiCad's picture, so it is not written: {refusal}"
        raise PictureError(msg)
    record = record_of(
        module=one.module,
        stem=one.stem,
        schematic=held,
        commit=one.commit,
        picture=picture,
        kicad_version=kicad.version,
    )
    try:
        return _placed(_folder(out, one.module), one.stem, picture, render(record))
    except OSError as exc:
        msg = f"the picture cannot be written: {exc.strerror or exc}"
        raise PictureError(msg) from exc


def picture_run(run_dir: Path, out: Path, kicad: Kicad, runner: Runner | None = None) -> Outcome:
    """Make the picture of every schematic of the run with ``kicad``.

    Raises:
        RunError: the run cannot be read, a command is driving it, or ``out`` is refused.
    """
    found_here = schematics(run_dir)
    driving = driven(run_dir)
    if driving is True:
        msg = (
            "a command is driving this run now, or writing its build guide (it holds the run "
            "directory's lock): its "
            "pictures are made after it is over"
        )
        raise RunError(msg)
    refusal = out_refusal(run_dir, out)
    if refusal is not None:
        raise RunError(refusal)
    lines: list[Line] = []
    for one in found_here:
        where = f"{one.module}/{one.stem}{PICTURE_SUFFIX}"
        try:
            change = _pictured(run_dir, out, one, kicad, runner)
        except (PictureError, KicadError) as exc:
            lines.append(Line(one.module, one.name, "not pictured", str(exc), None))
        else:
            lines.append(Line(one.module, one.name, change, None, where))
    return Outcome(tuple(lines), kicad.version, lock_asked=driving is not None)


def exit_status(outcome: Outcome) -> int:
    """0 every schematic was pictured, else 1. A run with no schematic is 1: nothing was made."""
    made = all(line.change != "not pictured" for line in outcome.lines)
    return EXIT_MADE if outcome.lines and made else EXIT_NOT_ALL


# --- the command ------------------------------------------------------------------------------

DESCRIPTION = (
    "Make a picture of every schematic a finished run's merged modules hold. A schematic is a "
    "<name>.kicad_sch directly in a module directory of the run's integration worktree. Its "
    "bytes are held to the ones git holds at the module's merge commit; the provisioned KiCad's "
    "own command-line program exports those bytes as SVG, contained as the harness contains it "
    "when it makes a module's exports again (the KiCad root and the system read, one folder "
    "written, no network); the opening and the time in the title are set so the same schematic "
    "gives the same bytes, each style declaration is written as an attribute so a page that "
    "forbids inline styles still paints it, and the strokes KiCad writes one path each (every "
    "glyph of its text) are joined into lines where their paint draws them the same, so a "
    "sheet with notes fits what the screen reads. Written as <name>.svg with <name>.picture.json "
    "into the run's "
    f"{PICTURES} folder, one folder per module directory, or beneath --out. A schematic that "
    "cannot be pictured is listed with its reason and the others are still made. Refused while "
    "a command is driving the run. Not read: the run's state (a halted or waiting run that no "
    "command is driving is pictured from what it merged so far). Nothing is written into a "
    "module, the graph or any other record of the run. Exit status: 0 every schematic "
    "pictured, 1 one was not or the run holds none, 2 refused. This is a view made after the "
    "run, not something the run produced."
)
NOT_ASKED = (
    "lock: this filesystem refuses the run directory's lock, so whether a command is driving "
    "the run could not be asked; the schematics were pictured as they lay"
)


def _refuse(message: str) -> int:
    print(json.dumps({"error": message}, sort_keys=True), file=sys.stderr)
    return EXIT_REFUSED


def main(argv: list[str]) -> int:
    """The command: ``argv`` is everything after the module's name."""
    parser = argparse.ArgumentParser(
        prog="python -m physgate.build.schematics", description=DESCRIPTION
    )
    parser.add_argument("run", type=Path, help="the finished run's directory")
    parser.add_argument(
        "--out",
        type=Path,
        default=None,
        help=f"the folder to write the pictures into (default: {PICTURES} in the run's directory)",
    )
    parser.add_argument(
        "--kicad-root",
        type=Path,
        default=None,
        help=f"the provisioned KiCad root (default: the {ROOT_VARIABLE} variable)",
    )
    parser.add_argument("--json", action="store_true", help="print the same as data")
    args = parser.parse_args(argv)
    named: Path | None = args.kicad_root
    if named is None and os.environ.get(ROOT_VARIABLE):
        named = Path(os.environ[ROOT_VARIABLE])
    if named is None:
        return _refuse(f"name the provisioned KiCad root: --kicad-root or {ROOT_VARIABLE}")
    run_dir: Path = args.run.resolve()
    out: Path = run_dir / PICTURES if args.out is None else args.out.absolute()
    try:
        outcome = picture_run(run_dir, out, found(named))
    except (RunError, KicadError) as exc:
        return _refuse(str(exc))
    status = exit_status(outcome)
    if args.json:
        told = {
            "kicad_version": outcome.kicad_version,
            "lock_asked": outcome.lock_asked,
            "out": str(out),
            "exit_status": status,
            "schematics": [
                {
                    "module": line.module,
                    "schematic": line.schematic,
                    "change": line.change,
                    "reason": line.reason,
                    "picture": line.picture,
                }
                for line in outcome.lines
            ],
        }
        print(json.dumps(told, indent=1))
        return status
    print(f"schematic pictures, made after the run by KiCad {outcome.kicad_version}")
    print(f"written into: {out}")
    if not outcome.lock_asked:
        print(NOT_ASKED)
    for line in outcome.lines:
        tail = f": {line.reason}" if line.reason else ""
        print(f"{line.module}/{line.schematic}: {line.change}{tail}")
    pictured = sum(1 for line in outcome.lines if line.change != "not pictured")
    print(f"{pictured} pictured, {len(outcome.lines) - pictured} not pictured.")
    return status
