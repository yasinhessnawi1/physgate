"""A run's parts as they lie now, its drawings as they were made, and which drawings are stale.

Three things are read here, and nothing is run: this module needs no kernel.

- **The run's parts.** A run's merged modules lie in its integration worktree
  (``<run>/worktrees/_integration/<module directory>``), the checkout of the run branch every
  accepted attempt is merged into. The module directories are the ones the run's event log plans
  (``subtask_planned``) for a subtask it then merged (``merged``). A part is a file
  ``<part>.result.json`` directly in a module directory whose ``kind`` is ``geometry``: the
  record the tool environment's geometry helper writes beside a part script. Result files of any
  other kind are no part and are counted, not read. What looks like a part and cannot be one is
  listed with its reason: a record that is a link, is not JSON, is not the helper's, is named
  for another part, a part two modules hold, and a STEP file among a module's exports that no
  part's record names (a shape the helper gives no hash, one with a blend, has no record).
  The event log is read line by line as JSON, for those two kinds of line alone; a last line cut
  mid-write is left out, as the run's own reader leaves it out.
- **The run's drawings.** One folder per part in the drawings folder (``<run>/drawings`` unless
  another is named), holding the drawing's record and the files it names, and beside the part
  folders the index ``drawings.json`` that :mod:`.run` writes: for each drawing its record by
  size and sha256, the hash it was made from, which of the datum and holes, the fits and the PMI
  file this version could not put on it, and every check's verdict; the parts that were not
  drawn, each with its reason; and the drawings an earlier making left, each kept whole.
- **The scan**, :func:`scan`: each drawing's recorded geometry hash against its part's current
  one, by the drawing checker's own rule (ARCH-111). A drawing whose part changed is **stale**
  and the line names both hashes. A drawing is made again from the part and never patched:
  :mod:`.run` does that, and moves the older drawing aside whole.

**What "the part's current hash" is.** The hash in the part's record in the merged module. A
node of the design-state graph also carries a ``geometry_hash``, but nothing holds that text to
the geometry helper's hash, so it is not read here: a change on the graph reaches a drawing when
the part's script is run again and writes the part's record anew.

**A release is of a record's bytes.** The scan gives each drawing's record by its sha256 and
says whether a release file lies beside it. Whether those bytes are released is the approval
queue's word, which this module does not read: a drawing made again has other bytes, so no
approval of the older record is one of it.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import secrets
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError

from physgate.build.drawings.check import (
    EXIT_FAILS,
    EXIT_PASSES,
    EXIT_REFUSED,
    EXIT_STALE,
    Finding,
    check_drawing,
)
from physgate.build.drawings.record import (
    MAX_RECORD_BYTES,
    Bytes,
    FileEntry,
    Hash,
    PartName,
    PartRecord,
    RecordError,
    Sha256,
    entry_of,
    load_drawing,
)

if TYPE_CHECKING:
    from collections.abc import Iterator

#: The run's event log, and the most of it that is read.
EVENTS = "events.jsonl"
MAX_LOG_BYTES = 256 << 20
#: Where a run's merged modules lie: the checkout of its run branch.
INTEGRATION = ("worktrees", "_integration")
#: The folder of a run its drawings are written into, one folder per part.
DRAWINGS = "drawings"
#: The index beside the part folders. No part can be named so: a part's name holds no dot.
INDEX = "drawings.json"
#: Where a drawing an earlier making left is kept whole. No part's name starts with ``_``.
SUPERSEDED = "_superseded"
#: A module's folder of exported files, as the geometry helper names it.
EXPORTS = "exports"
#: The version of the index's layout.
INDEX_SCHEMA = 1
SHOWN = "shown, not measured"

PART_NAME = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}")
_RESULT = ".result.json"
_STEP = ".step"
#: The digits of a record's sha256 a superseded drawing's folder is named by.
SHORT = 16

Text = Annotated[str, StringConstraints(min_length=1)]
State = Literal["current", "stale", "not drawn", "no part", "unreadable"]
FeatureName = Literal["datum and holes", "fits", "pmi"]


class RunError(ValueError):
    """A run's directory cannot be read as this module needs it."""


# --- the index --------------------------------------------------------------------------------


def sha256_of(data: bytes) -> str:
    """The sha256 of ``data``, as a record names a file's."""
    return hashlib.sha256(data).hexdigest()


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", strict=True, allow_inf_nan=False)


class TreeFile(_Frozen):
    """A file of the run's merged tree by its path there, its size and its sha256.

    The path is as the run's plan names the module directory, which a drawing's own file names
    are stricter than: so this is not a drawing's file entry.
    """

    file: Text
    size: Bytes
    sha256: Sha256


def tree_file(data: bytes, path: str) -> TreeFile:
    """The bytes of a file of the merged tree, as the index names the file."""
    return TreeFile(file=path, size=Bytes(value=len(data), unit="byte"), sha256=sha256_of(data))


class Feature(_Frozen):
    """One of the things ARCH-110 asks of a drawing beside its views, on one drawing."""

    #: Whether the module that makes it is in this version of the package.
    module_in_this_version: bool
    #: Whether the drawing's record holds it.
    on_the_drawing: bool


class Verdict(_Frozen):
    """One line of the drawing checker, as it answered when the index was written."""

    check: Text
    verdict: Literal["passes", "fails", "stale"]
    message: Text


class Made(_Frozen):
    """One drawing of a run's part, as it lies in its folder."""

    part: PartName
    #: The module directory the part's record lies in, in the run's merged tree.
    module: Text
    #: The drawing's folder, beside the index.
    folder: PartName
    #: The hash the drawing was made from.
    geometry_hash: Hash
    #: The drawing's record. A release is of these bytes and of no others.
    record: FileEntry
    layout: int
    #: The part's record in the merged tree as it was when the index was written.
    part_record: TreeFile
    #: The file in which the part's role says what each hole is for, or null: none was there.
    fits_declared: TreeFile | None = Field(default=...)
    features: dict[FeatureName, Feature]
    checks: tuple[Verdict, ...]


class Left(_Frozen):
    """A part, or what looks like one, that was not drawn, and why."""

    module: Text
    file: Text | None = Field(default=...)
    part: PartName | None = Field(default=...)
    reason: Text


class Superseded(_Frozen):
    """A drawing an earlier making left, kept whole in a folder of its own."""

    part: PartName
    folder: Text
    #: Null where the older folder held no record that can be read.
    record_sha256: Sha256 | None = Field(default=...)
    geometry_hash: Hash | None = Field(default=...)


class Index(_Frozen):
    """What a run's drawings folder holds, written last and whole."""

    schema_: Literal[1] = Field(alias="schema")
    kind: Literal["run_drawings"]
    shown: Text
    run_id: Text
    #: The whole lines of the run's event log that were read, by size and sha256.
    log: FileEntry
    drawings: tuple[Made, ...]
    not_drawn: tuple[Left, ...]
    superseded: tuple[Superseded, ...]


def load_index(path: Path) -> Index | None:
    """The index at ``path``, or None when there is none.

    Raises:
        RunError: it is a link, too large, not JSON, or not an index this version writes.
    """
    if not path.is_symlink() and not path.exists():
        return None
    data = _bytes_of(path, "the drawings' index", MAX_RECORD_BYTES)
    try:
        return Index.model_validate_json(data)
    except ValidationError as exc:
        error = exc.errors()[0]
        where = ".".join(str(part) for part in error["loc"]) or "the top level"
        msg = f"the drawings' index is not one this version writes: {where}: {error['msg']}"
        raise RunError(msg) from exc


# --- the run's parts --------------------------------------------------------------------------


@dataclass(frozen=True)
class Log:
    """What of a run's event log is read: its run, the merged module directories, its bytes."""

    run_id: str
    #: The module directories of the subtasks the run merged, in the order it planned them.
    modules: tuple[str, ...]
    #: The whole lines read, by size and sha256.
    entry: FileEntry
    #: Whether a last line cut mid-write was left out.
    torn: bool
    #: The plan's components, each its node and its domain; None where the plan lists none.
    components: tuple[tuple[str, str], ...] | None = None
    #: Every module directory the plan ever named, merged or not and removed or not: the manual
    #: reads a netlist's module among these.
    directories: tuple[str, ...] = ()


@dataclass(frozen=True)
class Part:
    """A part a run's merged module holds, as its record stands now."""

    name: str
    module: str
    #: The part's record, where it lies.
    record: Path
    geometry_hash: str
    #: The record by its path in the merged tree, its size and its sha256, as it was read.
    entry: TreeFile
    fits: TreeFile | None


@dataclass(frozen=True)
class NotDrawn:
    """What cannot be drawn, and why."""

    module: str
    file: str | None
    part: str | None
    reason: str

    @property
    def place(self) -> str:
        """What it is, by its path in the run's merged tree."""
        if self.file is None or self.file.startswith(f"{self.module}/"):
            return self.file or self.module
        return f"{self.module}/{self.file}"


@dataclass(frozen=True)
class RunParts:
    """A run's parts as they lie now."""

    log: Log
    parts: tuple[Part, ...]
    not_drawn: tuple[NotDrawn, ...]
    #: The result files of another kind in the merged modules: read by nothing here.
    others: int


def _bytes_of(path: Path, what: str, limit: int) -> bytes:
    """The bytes of the regular file at ``path``, never through a link.

    Raises:
        RunError: it is a link, no regular file, over ``limit`` bytes, or cannot be read.
    """
    try:
        if path.is_symlink() or not path.is_file():
            msg = f"{what} is a link or no file: {path.name}"
            raise RunError(msg)
        if path.stat().st_size > limit:
            msg = f"{what} is over {limit} bytes: {path.name}"
            raise RunError(msg)
        return path.read_bytes()
    except OSError as exc:
        msg = f"{what} cannot be read: {exc.strerror}"
        raise RunError(msg) from exc


def _real_folder(root: Path, relative: str) -> Path | None:
    """The folder ``relative`` under ``root`` when every step to it is a real directory."""
    here = root
    for step in relative.split("/"):
        if step in ("", ".", ".."):
            return None
        here = here / step
        if here.is_symlink() or not here.is_dir():
            return None
    return here


def _restarted_as(held: dict[str, object]) -> list[tuple[str, str]]:
    """Each (old id, successor) a restart line plans; empty for any other line.

    Read here from the raw line, as the orchestrator's own reader of the same name does: this
    package imports nothing of the harness, and a test holds the two equal.
    """
    if held.get("kind") != "subtask_restarted":
        return []
    pairs = [(held.get("subtask_id"), held.get("successor"))]
    passes = held.get("superseded")
    for one in passes if isinstance(passes, list) else []:
        if isinstance(one, dict):
            pairs.append((one.get("subtask_id"), one.get("successor")))
    return [(old, new) for old, new in pairs if isinstance(old, str) and isinstance(new, str)]


def _components_of(held: dict[str, object]) -> tuple[tuple[str, str], ...] | None:
    """The components a decomposition's line lists, each its node and domain; None for none.

    Read here from the raw line, for the same reason as :func:`_restarted_as`; a test holds it
    equal to what the orchestrator's replay gives.
    """
    listed = held.get("components") if held.get("kind") == "decomposed" else None
    if not isinstance(listed, list):
        return None
    pairs = [(one.get("node"), one.get("domain")) for one in listed if isinstance(one, dict)]
    return tuple((n, d) for n, d in pairs if isinstance(n, str) and isinstance(d, str))


def read_log(run_dir: Path) -> Log:
    """The run's event log, read for the module directories of the subtasks it merged.

    Raises:
        RunError: the directory holds no event log, the log cannot be read, a whole line of it
            is not a JSON object with a kind, or its first line does not start a run.
    """
    raw = _bytes_of(run_dir / EVENTS, "the run's event log", MAX_LOG_BYTES)
    whole = raw[: raw.rfind(b"\n") + 1]
    planned: dict[str, str] = {}
    directories: dict[str, None] = {}
    merged: set[str] = set()
    run_id: str | None = None
    components: tuple[tuple[str, str], ...] | None = None
    for number, line in enumerate(whole.splitlines(), start=1):
        try:
            held = json.loads(line)
        except ValueError as exc:
            msg = f"line {number} of the run's event log is not JSON"
            raise RunError(msg) from exc
        kind = held.get("kind") if isinstance(held, dict) else None
        if not isinstance(kind, str):
            msg = f"line {number} of the run's event log is no event: it names no kind"
            raise RunError(msg)
        if number == 1:
            named = held.get("run_id")
            if kind != "run_started" or not isinstance(named, str) or not named:
                msg = "the event log's first line does not start a run"
                raise RunError(msg)
            run_id = named
        if kind == "decomposed":
            components = _components_of(held)
        for old, new in _restarted_as(held):  # a successor, in its predecessor's directory
            if old in planned:
                planned[new] = planned[old]
        subtask, module = held.get("subtask_id"), held.get("module_dir")
        if kind == "subtask_planned" and isinstance(subtask, str) and isinstance(module, str):
            planned[subtask] = module
            directories[module] = None
        elif kind == "subtask_removed" and isinstance(subtask, str):
            planned.pop(subtask, None)
        elif kind == "merged" and isinstance(subtask, str):
            merged.add(subtask)
    if run_id is None:
        msg = "the run's event log holds no whole line: it is not a run"
        raise RunError(msg)
    modules = tuple(dict.fromkeys(m for subtask, m in planned.items() if subtask in merged))
    entry = entry_of(whole, EVENTS)
    return Log(
        run_id,
        modules,
        entry,
        torn=len(whole) != len(raw),
        components=components,
        directories=tuple(directories),
    )


def _fits_of(folder: Path, module: str, part: str) -> TreeFile | None:
    """The part's declared fits beside its record, by path, size and sha256; None with none."""
    name = f"{part}.fits.json"
    path = folder / name
    if path.is_symlink() or not path.is_file():
        return None
    try:
        return tree_file(
            _bytes_of(path, "the part's fits file", MAX_RECORD_BYTES), f"{module}/{name}"
        )
    except RunError:
        return None


def _module_parts(integration: Path, module: str) -> tuple[list[Part], list[NotDrawn], int]:
    """The parts of one merged module, what in it cannot be drawn, and its other result files."""
    folder = _real_folder(integration, module)
    if folder is None:
        why = "the module's directory is not a plain directory of the run's merged tree"
        return [], [NotDrawn(module, None, None, why)], 0
    parts: list[Part] = []
    left: list[NotDrawn] = []
    others = 0
    named: set[str] = set()
    for name in sorted(entry.name for entry in os.scandir(folder)):
        if not name.endswith(_RESULT):
            continue
        path = folder / name
        try:
            data = _bytes_of(path, "the result file", MAX_RECORD_BYTES)
        except RunError as exc:
            left.append(NotDrawn(module, name, None, str(exc)))
            continue
        try:
            held: Any = json.loads(data)
        except ValueError:
            left.append(NotDrawn(module, name, None, "the result file is not JSON"))
            continue
        if not isinstance(held, dict) or held.get("kind") != "geometry":
            others += 1
            continue
        try:
            record = PartRecord.model_validate_json(data)
        except ValidationError as exc:
            error = exc.errors()[0]
            where = ".".join(str(part) for part in error["loc"]) or "the top level"
            why = f"the part's record is not one the geometry helper writes: {where}"
            left.append(NotDrawn(module, name, None, why))
            continue
        named.update(entry.file for entry in record.exports)
        if name != record.part + _RESULT:
            why = f"the file is the record of part {record.part}: a record is named for its part"
            left.append(NotDrawn(module, name, record.part, why))
            continue
        parts.append(
            Part(
                name=record.part,
                module=module,
                record=path,
                geometry_hash=record.geometry_hash,
                entry=tree_file(data, f"{module}/{name}"),
                fits=_fits_of(folder, module, record.part),
            )
        )
    exports = folder / EXPORTS
    if not exports.is_symlink() and exports.is_dir():
        for name in sorted(entry.name for entry in os.scandir(exports)):
            file = f"{EXPORTS}/{name}"
            if name.endswith(_STEP) and file not in named:
                why = (
                    "no part's record names this STEP file: a shape the geometry helper gives no "
                    "hash (one with a blend) has no record, and without a record no drawing"
                )
                left.append(NotDrawn(module, file, None, why))
    return parts, left, others


def read_run(run_dir: Path) -> RunParts:
    """The parts the run's merged modules hold now, and what among them cannot be drawn.

    Raises:
        RunError: ``run_dir`` is no run's directory as :func:`read_log` reads one, or it holds
            no integration worktree.
    """
    if run_dir.is_symlink() or not run_dir.is_dir():
        msg = "the run's directory is a link or no directory"
        raise RunError(msg)
    log = read_log(run_dir)
    integration = _real_folder(run_dir, "/".join(INTEGRATION))
    if integration is None:
        msg = "the run holds no integration worktree: nothing of it was merged where it can be read"
        raise RunError(msg)
    parts: list[Part] = []
    left: list[NotDrawn] = []
    others = 0
    for module in log.modules:
        found, not_drawn, other = _module_parts(integration, module)
        parts += found
        left += not_drawn
        others += other
    names = [part.name for part in parts]
    twice = {name for name in names if names.count(name) > 1}
    for part in parts:
        if part.name in twice:
            why = "two modules of the run hold a part of this name, and a drawing's folder is one"
            left.append(NotDrawn(part.module, part.entry.file, part.name, why))
    kept = tuple(sorted((p for p in parts if p.name not in twice), key=lambda p: p.name))
    return RunParts(log, kept, tuple(left), others)


# --- the run's drawings -----------------------------------------------------------------------


def drawings_folder(run_dir: Path, named: Path | None) -> Path:
    """The folder the run's drawings lie in: the one named, or the run's own."""
    return run_dir / DRAWINGS if named is None else named


def part_folders(out: Path) -> tuple[str, ...]:
    """The parts that have a folder of their own in the drawings folder, by name.

    Raises:
        RunError: the drawings folder is a link, or is there and is no directory.
    """
    if out.is_symlink():
        msg = "the drawings folder is a link: a run's drawings are read through no link"
        raise RunError(msg)
    if not out.exists():
        return ()
    if not out.is_dir():
        msg = "the drawings folder is no directory"
        raise RunError(msg)
    with os.scandir(out) as entries:
        return tuple(
            sorted(
                entry.name
                for entry in entries
                if PART_NAME.fullmatch(entry.name) is not None
                and entry.is_dir(follow_symlinks=False)
            )
        )


def record_path(out: Path, part: str) -> Path:
    """Where the drawing's record of ``part`` lies in the drawings folder."""
    return out / part / f"{part}.drawing.json"


def record_entry(path: Path) -> FileEntry | None:
    """The drawing's record at ``path`` by name, size and sha256; None when it is no file."""
    try:
        return entry_of(_bytes_of(path, "the drawing's record", MAX_RECORD_BYTES), path.name)
    except RunError:
        return None


# --- the scan ---------------------------------------------------------------------------------


@dataclass(frozen=True)
class Row:
    """One part of the scan: its drawing against the part as its record stands now."""

    part: str
    state: State
    message: str
    #: The hash the drawing was made from, and the part's current one.
    drawn_from: str | None
    now: str | None
    #: The sha256 of the drawing's record: what a release is of.
    record_sha256: str | None
    #: Whether a release file lies beside the record. Whether it holds is the queue's word.
    release_file: bool
    findings: tuple[Finding, ...]


@dataclass(frozen=True)
class Scan:
    """Every drawing of a run against its part, and what of the run has no drawing."""

    run_id: str
    rows: tuple[Row, ...]
    not_drawn: tuple[NotDrawn, ...]
    #: What the event log is now beside what it was when the drawings were made; None when the
    #: same, or when no index says what it was.
    log: str | None
    superseded: int


def _why_no_part(name: str, left: tuple[NotDrawn, ...]) -> str:
    """Why the run has no part ``name`` to hold its drawing to: none is there, or it is refused."""
    refused: dict[str, list[str]] = {}
    for one in left:
        if one.part == name:
            refused.setdefault(one.reason, []).append(one.place)
    if not refused:
        return "no merged module of the run holds a part of this name now"
    said = "; ".join(f"{', '.join(places)}: {why}" for why, places in refused.items())
    return f"a part of this name is held and cannot be drawn now: {said}"


def _row(
    out: Path, name: str, part: Part | None, left: tuple[NotDrawn, ...] = (), *, folder: bool
) -> Row:
    if not folder:
        assert part is not None
        why = "the run holds this part and no drawing of it: make it (physgate drawing run)"
        return Row(name, "not drawn", why, None, part.geometry_hash, None, False, ())
    path = record_path(out, name)
    release = (out / name / f"{name}.release.json").is_file()
    entry = record_entry(path)
    digest = None if entry is None else entry.sha256
    try:
        record = load_drawing(path)
    except RecordError as exc:
        return Row(name, "unreadable", str(exc), None, None, digest, release, ())
    drawn = record.geometry_hash
    if part is None:
        why = f"the drawing was made from {drawn}, and {_why_no_part(name, left)}"
        return Row(name, "no part", why, drawn, None, digest, release, ())
    try:
        findings = check_drawing(path, part.record)
    except RecordError as exc:
        return Row(name, "unreadable", str(exc), drawn, part.geometry_hash, digest, release, ())
    stale = next((f for f in findings if f.verdict == "stale"), None)
    if stale is not None:
        return Row(
            name, "stale", stale.message, drawn, part.geometry_hash, digest, release, findings
        )
    failed = [f.check for f in findings if f.verdict != "passes"]
    said = (
        f"made from the part as its record now stands: {drawn}"
        if not failed
        else f"made from the part's current hash {drawn}, and it fails: {', '.join(failed)}"
    )
    return Row(name, "current", said, drawn, part.geometry_hash, digest, release, findings)


def _log_now(index: Index | None, log: Log) -> str | None:
    if index is None or index.log == log.entry:
        return None
    then, now = index.log.size.value, log.entry.size.value
    return (
        f"the run's event log held {then} bytes when the drawings were made and holds {now} "
        "now: the run went on, or is another's; the lines below are of the parts as they lie now"
    )


def scan(run_dir: Path, out: Path | None = None) -> Scan:
    """Each drawing of the run against its part's current record, and each part with none.

    Raises:
        RunError: the run or its drawings folder cannot be read.
    """
    where = drawings_folder(run_dir, out)
    held = read_run(run_dir)
    folders = part_folders(where)
    index = load_index(where / INDEX)
    parts = {part.name: part for part in held.parts}
    rows = tuple(
        _row(where, name, parts.get(name), held.not_drawn, folder=name in folders)
        for name in sorted({*parts, *folders})
    )
    superseded = where / SUPERSEDED
    kept = 0
    if not superseded.is_symlink() and superseded.is_dir():
        kept = sum(1 for entry in os.scandir(superseded) if entry.is_dir(follow_symlinks=False))
    return Scan(held.log.run_id, rows, held.not_drawn, _log_now(index, held.log), kept)


def exit_status(found: Scan) -> int:
    """3 a drawing is stale, else 1 anything is not a current drawing that passes, else 0.

    A run with no part and no drawing is 1: nothing was scanned, which is not a pass.
    """
    if any(row.state == "stale" for row in found.rows):
        return EXIT_STALE
    sound = all(
        row.state == "current" and all(f.verdict == "passes" for f in row.findings)
        for row in found.rows
    )
    return EXIT_PASSES if found.rows and sound and not found.not_drawn else EXIT_FAILS


def write_new(path: Path, data: bytes) -> None:
    """Write ``data`` under a new name beside ``path``, then rename it over ``path``.

    The temporary name is opened exclusively and through no link, and a rename replaces what is
    at the final name whole: a reader never meets half a file.
    """
    temporary = path.with_name(f".{path.name}.{secrets.token_hex(8)}.tmp")
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
    descriptor = os.open(temporary, flags, 0o666)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(data)
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def mark(run_dir: Path, out: Path | None, found: Scan) -> tuple[str, ...]:
    """Put each stale drawing's part's current record beside it; the parts it was put for.

    A reader of a drawing's folder alone then reads it stale. Only the copy of the part's
    record is written, whole, under its own name: the drawing and its record are not touched.

    Raises:
        RunError: a part's record or a drawing's folder cannot be read or written.
    """
    where = drawings_folder(run_dir, out)
    parts = {part.name: part for part in read_run(run_dir).parts}
    done: list[str] = []
    for row in found.rows:
        part = parts.get(row.part)
        if row.state != "stale" or part is None:
            continue
        target = where / row.part / f"{row.part}{_RESULT}"
        if target.is_symlink() or (target.exists() and not target.is_file()):
            msg = f"{row.part}{_RESULT} beside the drawing is a link or no file: not replaced"
            raise RunError(msg)
        try:
            write_new(target, _bytes_of(part.record, "the part's record", MAX_RECORD_BYTES))
        except OSError as exc:
            msg = (
                f"the part's record cannot be put beside the drawing of {row.part}: {exc.strerror}"
            )
            raise RunError(msg) from exc
        done.append(row.part)
    return tuple(done)


# --- the command ------------------------------------------------------------------------------

DESCRIPTION = (
    "Scan a run's drawings for staleness (ARCH-111). For each drawing in the run's drawings "
    "folder, the geometry hash it was made from is compared with the hash in the part's record "
    "as it lies now in the run's merged module; a drawing whose part changed is STALE, and its "
    "line names both hashes. A part with no drawing, a drawing whose part is gone and a drawing "
    "that cannot be read are each said. Reads only, runs nothing and needs no kernel, unless "
    "--mark is given. A stale drawing is made again from the part (physgate drawing run), never "
    "patched; the drawing made again has another record, so an approval of the older record is "
    "none of it. The part's current hash is the one in its record: a graph node's geometry_hash "
    "is not read, since nothing holds it to the part's. Exit status: 0 every part has a current "
    "drawing that passes its checks, 3 a drawing is stale, 1 none is stale and something else "
    f"is not so, 2 refused. This is {SHOWN}."
)


def _parser(prog: str) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog=prog, description=DESCRIPTION)
    parser.add_argument("run", type=Path, help="the run's directory")
    parser.add_argument(
        "--drawings",
        type=Path,
        default=None,
        help="the folder the run's drawings lie in (default: drawings in the run's directory)",
    )
    parser.add_argument(
        "--mark",
        action="store_true",
        help=(
            "put the part's current record beside each stale drawing, so a reader of the "
            "drawing's folder alone reads it stale; writes that one file per stale drawing"
        ),
    )
    parser.add_argument("--json", action="store_true", help="print the same as data")
    return parser


def _lines(found: Scan, status: int, marked: tuple[str, ...]) -> Iterator[str]:
    yield f"physgate drawing stale: {SHOWN}."
    yield f"run: {found.run_id}"
    if found.log is not None:
        yield f"log: {found.log}"
    yield ""
    width = max((len(row.part) for row in found.rows), default=4)
    for row in found.rows:
        yield f"{row.part.ljust(width)}  {row.state.upper().ljust(10)}  {row.message}"
        if row.record_sha256 is not None:
            beside = "a release file lies beside it" if row.release_file else "no release file"
            yield f"{' ' * width}  record sha256 {row.record_sha256}; {beside}"
    for left in found.not_drawn:
        what = left.module if left.file is None else f"{left.module}/{left.file}"
        yield f"cannot be drawn: {what}: {left.reason}"
    for part in marked:
        yield f"marked: the part's current record is now beside the drawing of {part}"
    yield ""
    counts = {state: sum(1 for row in found.rows if row.state == state) for state in _STATES}
    said = ", ".join(f"{count} {state}" for state, count in counts.items() if count)
    yield f"{len(found.rows)} parts: {said or 'none'}; {found.superseded} older drawings kept."
    yield SUMMARY[status]


_STATES: tuple[State, ...] = ("current", "stale", "not drawn", "no part", "unreadable")
SUMMARY = {
    EXIT_PASSES: "Every part has a current drawing that passes its checks.",
    EXIT_STALE: "A drawing is STALE: make it again from the part (physgate drawing run).",
    EXIT_FAILS: "No drawing is stale, and not every part has a current drawing that passes.",
}


def _data(found: Scan, status: int, marked: tuple[str, ...]) -> dict[str, Any]:
    return {
        "shown": SHOWN,
        "run_id": found.run_id,
        "log": found.log,
        "parts": [
            {
                "part": row.part,
                "state": row.state,
                "message": row.message,
                "drawn_from": row.drawn_from,
                "now": row.now,
                "record_sha256": row.record_sha256,
                "release_file": row.release_file,
                "checks": [
                    {"check": f.check, "verdict": f.verdict, "message": f.message}
                    for f in row.findings
                ],
            }
            for row in found.rows
        ],
        "cannot_be_drawn": [
            {"module": n.module, "file": n.file, "part": n.part, "reason": n.reason}
            for n in found.not_drawn
        ],
        "marked": list(marked),
        "older_drawings_kept": found.superseded,
        "exit_status": status,
    }


def main(argv: list[str], prog: str = "physgate drawing stale") -> int:
    """The stale scan as a command: ``argv`` is everything after its name."""
    args = _parser(prog).parse_args(argv)
    run_dir: Path = args.run.resolve()
    try:
        found = scan(run_dir, args.drawings)
        marked = mark(run_dir, args.drawings, found) if args.mark else ()
    except RunError as exc:
        print(json.dumps({"error": str(exc)}, sort_keys=True), file=sys.stderr)
        return EXIT_REFUSED
    status = exit_status(found)
    if args.json:
        print(json.dumps(_data(found, status, marked), indent=1))
    else:
        print("\n".join(_lines(found, status, marked)))
    return status
