"""``physgate drawing run``: the drawings of a run's own parts, made after the run is over.

For every part the run's merged modules hold (:func:`.stale.read_run`), the drawing is made by
this package's own ``drawing make``, exactly as a person runs it: the STEP file's bytes are held
to the part's record, the shape read back is held to the record's geometry hash, and the sheet
is whatever this version composes. So a version that puts the datum and the holes, the fits or
a PMI file on a drawing puts them on a run's drawings with no change here, and the index says,
drawing by drawing, which of them this version did not have. A part ``make`` refuses is listed
with ``make``'s own sentence, and the other parts are still drawn.

**Where.** One folder per part in ``<run>/drawings`` (or ``--out``), and beside the folders the
index ``drawings.json``, written last. The folder also holds a copy of the part's record as it
was drawn from, so a reader of the folder alone can judge the drawing. Nothing is written into a
module, the design-state graph or any other record of the run: an ``--out`` inside the run's
directory is refused unless it is that one folder. The folder is a real directory and every
file in it is written new, never linked.

**Made again, never patched** (ARCH-111). Each drawing is made whole in a hidden folder of its
own beside the part folders. If the part's folder already holds the same bytes, the new one is
dropped and nothing changes. Otherwise the older folder is moved aside whole, into
``_superseded/<part>.<the first digits of its record's sha256>``, and the new one is renamed
into its place: two renames of whole folders, so a part's folder never holds files of two
makings. The older drawing is kept, with any release file that lay beside it, because an
approval is of a record's bytes: what a person signed can still be shown, and it is not in the
new drawing's folder, so it cannot be read as an approval of the new one. A process stopped
between the two renames leaves the part with no folder, which the stale scan says, and the next
run makes it.

**After the run is over.** A command that drives a run holds the run directory's lock for as
long as it does. This command asks for that lock without waiting and refuses when it cannot
have it. It does not read the run's state: a run that halted or waits on a person, with no
process driving it, is drawn from what it merged so far, and the index names the event log's
bytes so a run that went on afterwards is seen by the stale scan.

Two more commands live here until they are listed as commands of their own:
``physgate drawing run stale RUN`` is :func:`.stale.main`, and ``physgate drawing run bundle RUN
--out DIR`` lays out the folder an assembly manual is assembled from (:func:`bundle`). A run's
directory named ``stale`` or ``bundle`` is given as ``./stale``.
"""

from __future__ import annotations

import argparse
import contextlib
import fcntl
import importlib.util
import io
import json
import os
import re
import secrets
import shutil
import sys
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from physgate.build.drawings import cli as drawing_cli
from physgate.build.drawings import stale
from physgate.build.drawings.check import (
    EXIT_FAILS,
    EXIT_PASSES,
    EXIT_REFUSED,
    check_drawing,
)
from physgate.build.drawings.kernel import ENVIRONMENT_VARIABLE
from physgate.build.drawings.record import (
    DrawingRecord,
    DrawingRecordV2,
    RecordError,
    load_drawing,
    render,
)
from physgate.build.drawings.stale import (
    DRAWINGS,
    EVENTS,
    INDEX,
    INDEX_SCHEMA,
    MAX_LOG_BYTES,
    SHORT,
    SHOWN,
    SUPERSEDED,
    Feature,
    FeatureName,
    Index,
    Left,
    Made,
    NotDrawn,
    Part,
    RunError,
    RunParts,
    Verdict,
    read_run,
    record_entry,
    record_path,
    write_new,
)
from physgate.build.drawings.stale import Superseded as Kept
from physgate.build.manual.netlist import NET, NET_NAME, OF_MODULE, exported, to_name

#: What ARCH-110 asks of a drawing beside its views, and the module of this package that makes
#: each. A module that is not in this version is said so on every drawing made without it.
FEATURES: tuple[tuple[FeatureName, str], ...] = (
    ("datum and holes", "features"),
    ("fits", "fits"),
    ("pmi", "pmi"),
)
Change = Literal["made", "made again", "unchanged", "not drawn"]
#: A folder a drawing is made in before it takes its part's name. No part's name starts so.
_FRESH = re.compile(r"\.[a-z0-9][a-z0-9_-]{0,63}\.new-[0-9a-f]{16}")
#: The most a netlist or a close-out copied into a bundle may hold.
MAX_INPUT_BYTES = 8 << 20


# --- whether the run is being driven ----------------------------------------------------------


def driven(run_dir: Path) -> bool | None:
    """Whether a command is driving the run now; None when this filesystem cannot say.

    A driving command holds the run directory's lock for as long as it drives (``run`` and
    ``resume`` alone; a ``decompose`` alone or shared). Asking
    for it exclusively, without waiting, fails exactly while one does. The lock is given back at
    once: this is a look, and a run started after it is not seen.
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


# --- making one drawing as the command does ---------------------------------------------------


def _make(part_record: Path, out: Path, tree: Path) -> str | None:
    """Run this package's ``drawing make`` on the part; why it refused, or None when it made it.

    The command itself is called, with its own parser, so whatever a version of the package
    verifies and composes when a person runs ``make`` is what a run's drawing is.
    """
    parser = argparse.ArgumentParser(prog="physgate", exit_on_error=False)
    drawing_cli.add_parser(parser.add_subparsers(dest="command"))
    argv = ["drawing", "make", str(part_record), "--out", str(out)]
    args = parser.parse_args([*argv, "--tool-environment", str(tree)])
    said, refused = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(said), contextlib.redirect_stderr(refused):
        status: int = args.func(args)
    if status == EXIT_PASSES:
        return None
    for line in reversed(refused.getvalue().splitlines()):
        try:
            told = json.loads(line)
        except ValueError:
            continue
        if isinstance(told, dict) and isinstance(told.get("error"), str):
            return str(told["error"])
    return f"physgate drawing make ended with status {status} and no sentence"


def _in_this_version(module: str) -> bool:
    return importlib.util.find_spec(f"{__package__}.{module}") is not None


def _features(record: DrawingRecord | DrawingRecordV2) -> dict[FeatureName, Feature]:
    later = record if isinstance(record, DrawingRecordV2) else None
    held: dict[FeatureName, bool] = {
        "datum and holes": later is not None and later.datum is not None,
        "fits": later is not None and later.fit_table is not None,
        "pmi": later is not None and later.pmi is not None and bool(later.pmi.entities),
    }
    return {
        name: Feature(module_in_this_version=_in_this_version(module), on_the_drawing=held[name])
        for name, module in FEATURES
    }


# --- the folder -------------------------------------------------------------------------------


def out_refusal(run_dir: Path, out: Path) -> str | None:
    """Why the drawings are not written into ``out``, or None when they are."""
    if out.is_symlink():
        return f"{out} is a symbolic link: a run's drawings are written into a real directory"
    if out.exists() and not out.is_dir():
        return f"{out} is not a directory"
    real, own = out.resolve(), (run_dir / DRAWINGS).resolve()
    if real != own and (real == run_dir or run_dir in real.parents):
        return (
            f"{out} is inside the run's directory and is not its {DRAWINGS} folder: nothing is "
            "written into a module, the design-state graph or any other record of the run"
        )
    if real != own and any((real / name).exists() for name in (EVENTS, "run.json")):
        return f"{out} is a run's directory: name a folder for the drawings"
    return None


def _clear_unfinished(out: Path) -> None:
    """Remove the hidden folders an earlier making left unfinished: they are this command's."""
    with os.scandir(out) as entries:
        left = [e.name for e in entries if _FRESH.fullmatch(e.name) and not e.is_symlink()]
    for name in left:
        shutil.rmtree(out / name, ignore_errors=True)


def _files(folder: Path) -> dict[str, bytes]:
    return {
        entry.name: (folder / entry.name).read_bytes()
        for entry in os.scandir(folder)
        if entry.is_file(follow_symlinks=False)
    }


def _holds(older: Path, fresh: Path) -> bool:
    """Whether the older folder already holds every file of the fresh one, byte for byte."""
    have = _files(older)
    return all(have.get(name) == data for name, data in _files(fresh).items())


def _aside(out: Path, part: str) -> Path:
    """A name of its own, under the superseded folder, for the part's older drawing."""
    entry = record_entry(record_path(out, part))
    stem = f"{part}.{'unread' if entry is None else entry.sha256[:SHORT]}"
    kept = out / SUPERSEDED
    kept.mkdir(exist_ok=True)
    target, more = kept / stem, 1
    while target.exists() or target.is_symlink():
        more += 1
        target = kept / f"{stem}-{more}"
    return target


def _place(out: Path, part: str, fresh: Path) -> Change:
    """Give the fresh folder the part's name; the older folder, if it differs, moved aside whole.

    Raises:
        RunError: what is at the part's name is a link or no directory.
    """
    final = out / part
    if final.is_symlink() or (final.exists() and not final.is_dir()):
        msg = f"{part} in the drawings folder is a link or no directory: it is not replaced"
        raise RunError(msg)
    if not final.exists():
        fresh.rename(final)
        return "made"
    if _holds(final, fresh):
        shutil.rmtree(fresh)
        return "unchanged"
    final.rename(_aside(out, part))
    fresh.rename(final)
    return "made again"


def _draw(part: Part, out: Path, tree: Path) -> Change:
    """Make the part's drawing whole in a folder of its own, then put it at the part's name.

    Raises:
        RunError: the drawing cannot be made or placed; the sentence says why.
    """
    fresh = out / f".{part.name}.new-{secrets.token_hex(8)}"
    try:
        before = part.record.read_bytes()
        refused = _make(part.record, fresh, tree)
        if refused is not None:
            raise RunError(refused)
        if stale.sha256_of(before) != part.entry.sha256 or part.record.read_bytes() != before:
            msg = "the part's record changed while its drawing was made: nothing is kept of it"
            raise RunError(msg)
        write_new(fresh / part.record.name, before)
        return _place(out, part.name, fresh)
    except OSError as exc:
        msg = f"the drawing cannot be written: {exc.strerror or exc}"
        raise RunError(msg) from exc
    finally:
        if fresh.exists():
            shutil.rmtree(fresh, ignore_errors=True)


# --- the index --------------------------------------------------------------------------------


def _made(part: Part, out: Path) -> Made | None:
    """The part's drawing as it lies in its folder now; None when it has none that reads."""
    path = record_path(out, part.name)
    entry = record_entry(path)
    if entry is None:
        return None
    try:
        record = load_drawing(path)
        findings = check_drawing(path, part.record)
    except RecordError:
        return None
    return Made(
        part=part.name,
        module=part.module,
        folder=part.name,
        geometry_hash=record.geometry_hash,
        record=entry,
        layout=record.schema_,
        part_record=part.entry,
        fits_declared=part.fits,
        features=_features(record),
        checks=tuple(
            Verdict(check=f.check, verdict=f.verdict, message=f.message) for f in findings
        ),
    )


def _kept(out: Path) -> tuple[Kept, ...]:
    """Every older drawing kept under the superseded folder."""
    folder = out / SUPERSEDED
    if folder.is_symlink() or not folder.is_dir():
        return ()
    found: list[Kept] = []
    for name in sorted(e.name for e in os.scandir(folder) if e.is_dir(follow_symlinks=False)):
        part = name.split(".", 1)[0]
        if stale.PART_NAME.fullmatch(part) is None:
            continue
        path = folder / name / f"{part}.drawing.json"
        entry = record_entry(path)
        try:
            made_from: str | None = load_drawing(path).geometry_hash
        except RecordError:
            made_from = None
        found.append(
            Kept(
                part=part,
                folder=f"{SUPERSEDED}/{name}",
                record_sha256=None if entry is None else entry.sha256,
                geometry_hash=made_from,
            )
        )
    return tuple(found)


def _index(held: RunParts, out: Path, left: list[NotDrawn]) -> Index:
    made = [found for part in held.parts if (found := _made(part, out)) is not None]
    return Index.model_validate(
        {
            "schema": INDEX_SCHEMA,
            "kind": "run_drawings",
            "shown": SHOWN,
            "run_id": held.log.run_id,
            "log": held.log.entry,
            "drawings": tuple(made),
            "not_drawn": tuple(
                Left(module=n.module, file=n.file, part=n.part, reason=n.reason) for n in left
            ),
            "superseded": _kept(out),
        }
    )


@dataclass(frozen=True)
class Outcome:
    """What one ``drawing run`` did: each part's change, and the index it wrote."""

    changes: dict[str, Change]
    index: Index
    #: Whether the run directory's lock could be asked. Where it could not, nothing says
    #: whether a command was driving the run.
    lock_asked: bool


def draw_run(run_dir: Path, out: Path, tree: Path) -> Outcome:
    """Make the drawing of every part of the run, and write the index.

    Raises:
        RunError: the run cannot be read, a command is driving it, or ``out`` is refused.
    """
    held = read_run(run_dir)
    driving = driven(run_dir)
    if driving is True:
        msg = (
            "a command is driving this run now, or writing its build guide (it holds the run "
            "directory's lock): its "
            "drawings are made after it is over"
        )
        raise RunError(msg)
    refusal = out_refusal(run_dir, out)
    if refusal is not None:
        raise RunError(refusal)
    try:
        out.mkdir(parents=True, exist_ok=True)
        _clear_unfinished(out)
    except OSError as exc:
        msg = f"the drawings folder cannot be made ready: {exc.strerror or exc}"
        raise RunError(msg) from exc
    left = list(held.not_drawn)
    changes: dict[str, Change] = {}
    for part in held.parts:
        try:
            changes[part.name] = _draw(part, out, tree)
        except RunError as exc:
            changes[part.name] = "not drawn"
            left.append(NotDrawn(part.module, part.entry.file, part.name, str(exc)))
    index = _index(held, out, left)
    try:
        write_new(out / INDEX, render(index).encode("utf-8"))
    except OSError as exc:
        msg = f"the drawings' index cannot be written: {exc.strerror or exc}"
        raise RunError(msg) from exc
    return Outcome(changes, index, lock_asked=driving is not None)


def exit_status(outcome: Outcome) -> int:
    """0 every part was drawn and every drawing passes its checks, else 1.

    A run with no part is 1: nothing was drawn, which is not a pass.
    """
    index = outcome.index
    sound = all(v.verdict == "passes" for made in index.drawings for v in made.checks)
    return EXIT_PASSES if index.drawings and sound and not index.not_drawn else EXIT_FAILS


# --- the manual's input folder ----------------------------------------------------------------


@dataclass(frozen=True)
class Bundle:
    """What a bundle holds, and what the manual needs that it does not."""

    written: tuple[str, ...]
    missing: tuple[str, ...]
    #: What is said of the bundle that is no lack: the manual is assembled from it as it is.
    notes: tuple[str, ...] = ()
    #: Each netlist that is not in the folder by its own name: the name it has there, and whose
    #: file it is.
    renamed: tuple[str, ...] = ()


@dataclass(frozen=True)
class Netlist:
    """One netlist among a merged module's exports: where it lies, its module and its own name."""

    source: Path
    module: str
    own: str


def _copy(source: Path, target: Path, what: str, limit: int = MAX_INPUT_BYTES) -> None:
    """Copy one regular file by its bytes, through no link, to a name that is not there yet.

    Raises:
        RunError: the source is a link, no file, too large or unreadable.
    """
    try:
        if source.is_symlink() or not source.is_file():
            msg = f"{what} is a link or no file: {source.name}"
            raise RunError(msg)
        if source.stat().st_size > limit:
            msg = f"{what} is over {limit} bytes: {source.name}"
            raise RunError(msg)
        data = source.read_bytes()
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("xb") as handle:
            handle.write(data)
    except OSError as exc:
        msg = f"{what} cannot be copied: {exc.strerror or exc}"
        raise RunError(msg) from exc


def _bundle_refusal(run_dir: Path, out: Path) -> str | None:
    if out.is_symlink():
        return f"{out} is a symbolic link: name the folder itself"
    if out.exists() and (not out.is_dir() or any(out.iterdir())):
        return f"{out} is there and is not an empty folder: a bundle is laid out in a new one"
    real = out.resolve()
    if real == run_dir or run_dir in real.parents:
        return f"{out} is inside the run's directory: the bundle only reads the run"
    return None


def _bundle_drawings(
    run_dir: Path, drawings: Path | None, out: Path
) -> tuple[list[str], list[str]]:
    written: list[str] = []
    missing: list[str] = []
    where = stale.drawings_folder(run_dir, drawings)
    found = stale.scan(run_dir, drawings)
    missing += [f"{DRAWINGS}: no drawing of {one.place}: {one.reason}" for one in found.not_drawn]
    for row in found.rows:
        if row.state != "current":
            missing.append(f"{DRAWINGS}/{row.part}: left out, its drawing is {row.state}")
            continue
        path = record_path(where, row.part)
        svg = load_drawing(path).files.svg.file
        names = [path.name, svg]
        if (path.parent / f"{row.part}.release.json").is_file():
            names.append(f"{row.part}.release.json")
        for name in names:
            _copy(path.parent / name, out / DRAWINGS / row.part / name, "a drawing's file")
            written.append(f"{DRAWINGS}/{row.part}/{name}")
    return written, missing


def _ignores_case(out: Path) -> bool:
    """Whether the disk ``out`` goes to reads names that differ only in letter case as one.

    Asked of the nearest folder there with a letter in its name, by its name in the other case;
    nothing is written. Where no name can be asked, the answer is yes.
    """
    real = out.resolve()
    for place in (real, *real.parents):
        other = place.name.swapcase()
        if other != place.name and place.exists():
            named = place.parent / other
            return named.exists() and named.samefile(place)
    return True


def _netlists(run_dir: Path, modules: tuple[str, ...], out: Path) -> dict[str, Netlist]:
    """Each netlist among the merged modules' exports, by its name in the folder. Only reads.

    A netlist keeps its own name, unless another has the same one, or one the disk ``out`` goes to
    reads as the same: each of those is named for its module, :data:`OF_MODULE` and its own name.

    Raises:
        RunError: two netlists have one name with their modules' names in front too, or such a
            name is not one the manual reads, and the folder holds one of a name.
    """
    integration = run_dir.joinpath(*stale.INTEGRATION)
    one_case = _ignores_case(out)

    def key(name: str) -> str:
        return name.casefold() if one_case else name

    held: list[Netlist] = []
    for module in modules:
        exports = integration.joinpath(*module.split("/")) / stale.EXPORTS
        if exports.is_symlink() or not exports.is_dir():
            continue
        names = sorted(e.name for e in os.scandir(exports) if e.name.endswith(NET))
        held += [Netlist(exports / name, module, name) for name in names]
    alike = Counter(key(one.own) for one in held)
    found: dict[str, Netlist] = {}
    taken: dict[str, Netlist] = {}
    for one in held:
        clashes = alike[key(one.own)] > 1
        name = f"{one.module.rpartition('/')[2]}{OF_MODULE}{one.own}" if clashes else one.own
        plain = one.own != NET and NET_NAME.fullmatch(name.removesuffix(NET)) is not None
        if clashes and not plain:
            other = next(o for o in held if o is not one and key(o.own) == key(one.own))
            msg = (
                f"{_alike(other, one)}; with its module's name in front one would be {name!r}, "
                "which is no name the manual reads, and nothing was laid out"
            )
            raise RunError(msg)
        if key(name) in taken:
            msg = (
                f"{_alike(taken[key(name)], one)}; the folder holds one of a name, with the "
                f"modules' names in front too ({name}), and nothing was laid out"
            )
            raise RunError(msg)
        found[name] = taken[key(name)] = one
    return found


def _alike(one: Netlist, other: Netlist) -> str:
    """How the names of two netlists of the run clash, in words."""
    if one.own == other.own:
        return (
            f"two modules of the run export a netlist named {one.own}: {one.module} and "
            f"{other.module}"
        )
    if one.own.casefold() == other.own.casefold():
        return (
            "two netlists of the run have names that differ only in letter case, and the disk "
            f"reads them as one: {one.own} of {one.module} and {other.own} of {other.module}"
        )
    return (
        "two netlists of the run would have one name in the folder, since another module exports "
        f"one of the same name too: {one.own} of {one.module} and {other.own} of {other.module}"
    )


def _renamed(netlists: dict[str, Netlist]) -> dict[str, list[str]]:
    """The names given in place of each clashing one, by that one with its case left out."""
    given: dict[str, list[str]] = {}
    for name, one in netlists.items():
        if name != one.own:
            own = one.own.removesuffix(NET).casefold()
            given.setdefault(own, []).append(name.removesuffix(NET))
    return given


def _names_a_clash(closeout: Path, netlists: dict[str, Netlist]) -> list[str]:
    """What of a close-out's netlists is a name more than one module exports, and the names to use.

    A close-out that cannot be read as one is left to the manual, which refuses it.
    """
    try:
        told = json.loads(closeout.read_bytes())
    except (OSError, ValueError, RecursionError):
        return []
    named = told.get("netlists") if isinstance(told, dict) else None
    given = _renamed(netlists)
    return [
        f"closeouts/{closeout.name}: names the netlist {one}, which more than one module exports: "
        + to_name(given[one.casefold()])
        for one in (named if isinstance(named, list) else [])
        if isinstance(one, str) and f"{one}{NET}" not in netlists and one.casefold() in given
    ]


def _misread(netlists: dict[str, Netlist], directories: tuple[str, ...]) -> list[str]:
    """Each netlist the manual would say is another module's, read as the manual reads it.

    The manual has only the names in the folder and the plan's directories, so a netlist whose
    own name looks like one with a module's name in front may be taken for that module's.
    """
    return [
        f"wiring/{name} is the netlist {one.own.removesuffix(NET)} of the module {one.module}, "
        f"and by its name the manual will say it is the netlist {read.own} of the module "
        f"{' or '.join(read.modules)}"
        for name, one in netlists.items()
        if (read := exported(list(netlists), directories).get(name.removesuffix(NET))) is not None
        and (read.own != one.own.removesuffix(NET) or one.module not in read.modules)
    ]


def _without_wiring(log: stale.Log, netlists: dict[str, Netlist]) -> list[str]:
    """What of the plan's components and their wiring the manual would refuse the folder for."""
    if log.components is None:
        return [
            f"{EVENTS}: the run's log lists no components (the run did not ask which parts a "
            "person has, or has no decomposition yet), and the manual is assembled per component"
        ]
    electrical = [node for node, domain in log.components if domain == "electrical"]
    if electrical and not netlists:
        return [
            f"wiring: the plan has electrical components ({', '.join(electrical)}) and no merged "
            "module exports a netlist"
        ]
    return []


def bundle(  # noqa: PLR0913 - each is one named input of the folder
    run_dir: Path,
    out: Path,
    *,
    drawings: Path | None = None,
    sheet: Path | None = None,
    quantities: Path | None = None,
    closeouts: Path | None = None,
) -> Bundle:
    """Lay out, in the new folder ``out``, what an assembly manual is assembled from.

    From the run, read only: its event log, each current drawing's record, SVG and release
    file, and every netlist among its merged modules' exports (one whose name is not its alone
    with its module's name in front, and said to be: :func:`_netlists`). From the person: the price
    sheet, the quantities and, where there is one, a folder of close-outs, each copied as
    given. What the manual needs and nothing here provides is named, never made up. No step of
    a run writes a close-out and the manual is assembled without them, so a bundle with none
    named lacks nothing for that: it is noted, and no close-out is written.

    Raises:
        RunError: the run cannot be read, ``out`` is refused, or a file cannot be copied.
    """
    refusal = _bundle_refusal(run_dir, out)
    if refusal is not None:
        raise RunError(refusal)
    held = read_run(run_dir)
    netlists = _netlists(run_dir, held.log.modules, out)
    missing: list[str] = []
    if held.log.torn:
        missing.append(f"{EVENTS}: its last line is cut mid-write, which the manual refuses")
    _copy(run_dir / EVENTS, out / EVENTS, "the run's event log", MAX_LOG_BYTES)
    written = [EVENTS]
    drawn, left = _bundle_drawings(run_dir, drawings, out)
    written += drawn
    missing += left
    renamed: list[str] = []
    for name, one in netlists.items():
        _copy(one.source, out / "wiring" / name, "a netlist")
        written.append(f"wiring/{name}")
        if name != one.own:
            renamed.append(f"wiring/{name}: {stale.EXPORTS}/{one.own} of the module {one.module}")
    missing += _without_wiring(held.log, netlists)
    for given, name, why in (
        (sheet, "price_sheet.json", "name the price sheet with --sheet"),
        (quantities, "quantities.json", None),
    ):
        if given is not None:
            _copy(given, out / name, f"the file given as {name}")
            written.append(name)
        elif why is not None:
            missing.append(f"{name}: {why}")
    notes = _misread(netlists, held.log.directories)
    if closeouts is None:
        notes.append(NO_CLOSEOUTS)
    elif closeouts.is_symlink() or not closeouts.is_dir():
        msg = f"{closeouts} is a link or no directory"
        raise RunError(msg)
    else:
        for name in sorted(e.name for e in os.scandir(closeouts) if e.name.endswith(".json")):
            _copy(closeouts / name, out / "closeouts" / name, "a close-out")
            written.append(f"closeouts/{name}")
            missing += _names_a_clash(out / "closeouts" / name, netlists)
    return Bundle(tuple(written), tuple(missing), tuple(notes), tuple(renamed))


# --- the commands -----------------------------------------------------------------------------

DESCRIPTION = (
    "Make the drawing of every part a finished run's merged modules hold. Each part is a "
    "<part>.result.json of kind geometry directly in a module directory of the run's "
    "integration worktree; each drawing is made by this version's own 'drawing make' (the STEP "
    "file held to the part's record, the shape read back held to its geometry hash), into one "
    f"folder per part in the run's {DRAWINGS} folder or --out, with the index {INDEX} beside "
    "them. The index says for each drawing which of the datum and holes, the fits and the PMI "
    "file this version did not put on it, and lists each part that could not be drawn with its "
    "reason; the others are still drawn. A drawing is made again whole and never patched: an "
    f"older one that differs is moved aside into {SUPERSEDED}, with any release file beside "
    "it, and a part's folder never holds files of two makings. Refused while a command is "
    "driving the run. Not read: the run's state (a halted or waiting run that no command is "
    "driving is drawn from what it merged so far) and the design-state graph. Nothing is "
    "written into a module, the graph or any other record of the run. Exit status: 0 every "
    "part drawn and every drawing passes its checks, 1 a part was not drawn or a check fails, "
    f"2 refused. Also here: 'physgate drawing run stale RUN' and 'physgate drawing run bundle "
    f"RUN --out DIR', each with its own --help. This is {SHOWN}."
)
NO_CLOSEOUTS = (
    "no close-outs were named: the manual prints each component with no notes recorded and "
    "says its place in the assembly order is not recorded; a drawing and a netlist are shown "
    "with no component given (--closeouts names a folder of them, if a person wrote any)"
)
BUNDLE_DESCRIPTION = (
    "Lay out, in a new folder, what an assembly manual is assembled from: the run's event log, "
    "each current drawing's record, SVG and release file, and every netlist among the run's "
    "merged modules' exports; and, as a person gives them, the price sheet, the quantities and "
    "the folder of close-outs if there is one. Only reads the run. A netlist whose name another "
    "module's has too (or one that differs only in letter case, on a disk that reads the two as "
    f"one) is written as its module's name, {OF_MODULE} and its own name, and the output says "
    "whose file it is; a close-out names it by that name, where that is one a close-out can give. "
    "The manual reads a netlist's module from these names alone, and the output says where it "
    "would take one for another module's. A stale or unreadable drawing "
    "is left out and said, and so is each part with no drawing, a plan that lists no components, "
    "and wiring no module exports for a plan with an electrical one. No step of a run writes a "
    "close-out, and the manual is assembled without them: with no --closeouts the folder is "
    "still one the manual accepts, and the output notes what the manual prints in their place. A "
    "release file is copied as it is; it releases nothing, the manual asks the run's approval "
    "queue. Exit status: 0 nothing the manual needs is missing, 1 something is and is named, 2 "
    "refused."
)


NOT_ASKED = (
    "lock: this filesystem refuses the run directory's lock, so whether a command is driving "
    "the run could not be asked; the parts were drawn as they lay"
)


def _refuse(message: str) -> int:
    print(json.dumps({"error": message}, sort_keys=True), file=sys.stderr)
    return EXIT_REFUSED


def _run_main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="physgate drawing run", description=DESCRIPTION)
    parser.add_argument("run", type=Path, help="the finished run's directory")
    parser.add_argument(
        "--out",
        type=Path,
        default=None,
        help=f"the folder to write the drawings into (default: {DRAWINGS} in the run's directory)",
    )
    parser.add_argument(
        "--tool-environment",
        type=Path,
        default=None,
        help=(
            "the provisioned tool environment the CAD kernel lives in "
            f"(default: the {ENVIRONMENT_VARIABLE} variable)"
        ),
    )
    parser.add_argument("--json", action="store_true", help="print the same as data")
    args = parser.parse_args(argv)
    named: Path | None = args.tool_environment
    if named is None and os.environ.get(ENVIRONMENT_VARIABLE):
        named = Path(os.environ[ENVIRONMENT_VARIABLE])
    if named is None:
        return _refuse(f"name the tool environment: --tool-environment or {ENVIRONMENT_VARIABLE}")
    run_dir: Path = args.run.resolve()
    out: Path = run_dir / DRAWINGS if args.out is None else args.out.absolute()
    try:
        outcome = draw_run(run_dir, out, named.resolve())
    except RunError as exc:
        return _refuse(str(exc))
    status = exit_status(outcome)
    if args.json:
        data: dict[str, Any] = {
            "changes": outcome.changes,
            "lock_asked": outcome.lock_asked,
            "index": outcome.index.model_dump(mode="json", by_alias=True),
            "out": str(out),
            "exit_status": status,
        }
        print(json.dumps(data, indent=1))
    else:
        print("\n".join(_told(outcome, out)))
    return status


def _told(outcome: Outcome, out: Path) -> list[str]:
    index = outcome.index
    lines = [f"physgate drawing run: {SHOWN}.", f"run: {index.run_id}", f"written into: {out}", ""]
    if not outcome.lock_asked:
        lines.insert(3, NOT_ASKED)
    made = {one.part: one for one in index.drawings}
    for part, change in outcome.changes.items():
        one = made.get(part)
        if change == "not drawn" or one is None:
            continue
        without = [name for name, feature in one.features.items() if not feature.on_the_drawing]
        failed = [v.check for v in one.checks if v.verdict != "passes"]
        lines.append(f"{part}: {change}, from {one.geometry_hash}; layout {one.layout}")
        lines.append(f"  record sha256 {one.record.sha256}")
        lines.append("  not on this drawing: " + (", ".join(without) or "nothing"))
        lines.append(
            "  checks: " + (f"fail: {', '.join(failed)}" if failed else "every one passes")
        )
    for left in index.not_drawn:
        what = left.module if left.file is None else left.file
        lines.append(f"not drawn: {what}: {left.reason}")
    lines.append("")
    lines.append(
        f"{len(index.drawings)} drawings, {len(index.not_drawn)} not drawn, "
        f"{len(index.superseded)} older drawings kept in {SUPERSEDED}."
    )
    lines.append("A drawing is released only by its sign-off; nothing here releases one.")
    return lines


def _bundle_main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="physgate drawing run bundle", description=BUNDLE_DESCRIPTION
    )
    parser.add_argument("run", type=Path, help="the run's directory (read, never written)")
    parser.add_argument("--out", type=Path, required=True, help="the new folder to lay out")
    parser.add_argument("--drawings", type=Path, default=None, help="the run's drawings folder")
    parser.add_argument("--sheet", type=Path, default=None, help="the price sheet")
    parser.add_argument("--quantities", type=Path, default=None, help="the quantities needed")
    parser.add_argument("--closeouts", type=Path, default=None, help="a folder of close-outs")
    args = parser.parse_args(argv)
    try:
        made = bundle(
            args.run.resolve(),
            args.out.absolute(),
            drawings=args.drawings,
            sheet=args.sheet,
            quantities=args.quantities,
            closeouts=args.closeouts,
        )
    except (RunError, RecordError) as exc:
        return _refuse(str(exc))
    print(f"physgate drawing run bundle: laid out in {args.out}")
    for name in made.written:
        print(f"  {name}")
    for name in made.renamed:
        print(f"renamed: {name}")
    for name in made.missing:
        print(f"missing: {name}")
    for note in made.notes:
        print(f"note: {note}")
    return EXIT_FAILS if made.missing else EXIT_PASSES


def main(argv: list[str]) -> int:
    """``physgate drawing run``: ``argv`` is everything after the command's name."""
    if argv[:1] == ["stale"]:
        return stale.main(argv[1:], prog="physgate drawing run stale")
    if argv[:1] == ["bundle"]:
        return _bundle_main(argv[1:])
    return _run_main(argv)
