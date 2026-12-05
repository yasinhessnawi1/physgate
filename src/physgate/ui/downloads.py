"""The operator UI's downloads: a run's build files, one at a time or all in one zip.

**A build file is a file a screen already offers, and nothing else.** The set is taken from the
screens' own readers, never from a walk of the run's folders: of each part's drawing in the
run's ``drawings`` folder, its record, its sheet where the screen shows it, and the STEP file
its record names where the bytes are the ones it names (:func:`_drawing_files`); of each module
in the run's merged work, every file the design-files screen lists with its bytes measured, each
part's result record the screen reads, the picture of a schematic where the screen shows it, and
a firmware module's rebuilt ELF and HEX where the screen serves them through their record
(:func:`_module_files`); and the assembly manual a person made after the run into the run's
own ``manual`` folder, its document and the record of its inputs, which the Drawings screen
lists from :func:`listing` (:func:`_manual_files`). A file is addressed by the run and its
sha256, the one the screen shows beside it: a request names no path, and an id no file of the
set has is a 404.

**What is served is the bytes the id names, read once.** Each file is opened by the path the
screens' readers held to the allowlist, without following a link at its last name, and the open
descriptor must be a regular file with one name on disk: a link swapped in, or a second name
given to a refused file, is refused there. The bytes read must hash to the id, so a file that
changed after it was listed, or a directory above it swapped for one elsewhere, serves nothing.
A sheet and a picture are held again to the same plain-drawing rule the screens hold them to.
A firmware module's files are listed by the design-files screen as files of the module, so they
are offered as every other file of a module is; no harness check is made on them, there or here.

**Some names are never served, wherever they lie** (:func:`refusal`): a credential, the
environment file, the server's own ``ui.out``, a session's stream or any other log of lines, and
anything in a run's session or hook-state folders. The set's own shape already keeps them out,
since every build file lies in one of five folders of the run; the rule holds besides, and no
screen lists such a name either (:mod:`physgate.ui.names`).

**The zip is made in memory, of exactly the set.** No temporary file, a fixed time on every
entry so the same files give the same bytes, and a cap on the bytes read: a set over the cap is
refused whole, never cut, so a zip never lacks a file the screens offer without saying so.

**The two downloads are reads asked for from this server's own page.** They act on nothing, so
the operator's token is not asked for; like the what-if route they are refused to another site's
page and to an address typed into the browser (``own_page_only``). The listing is a read like
the screens' own.
"""

from __future__ import annotations

import hashlib
import io
import os
import re
import stat
import zipfile
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import physgate.ui.design_files as design_files
from physgate.build.drawings.record import MAX_RECORD_BYTES, RecordError
from physgate.ui import drawings
from physgate.ui.exceptions import GuardRefusedError, NotFoundError, UIError
from physgate.ui.names import never_shown
from physgate.ui.readers import run_dir_of
from physgate.ui.routes import PARAMETERS, Context, Response, json_response

#: The most of one file that is served.
MAX_FILE_BYTES = 64 << 20
#: The most bytes of files one zip is made of; a run whose build files come to more is refused.
MAX_ZIP_BYTES = 128 << 20
#: The most files one zip holds.
MAX_ZIP_FILES = 2048
#: The most of a run's name the zip's name and its folder carry: room is left for the ending.
MAX_TOP = 100
#: The time every entry of a zip carries: the earliest a zip can say, so the bytes repeat.
ZIP_TIME = (1980, 1, 1, 0, 0, 0)
ZIP_TYPE = "application/zip"
#: What a file's download is said to be, by its name's ending; anything else is plain bytes.
CONTENT_TYPES: Mapping[str, str] = {
    ".json": "application/json",
    ".svg": "image/svg+xml",
    ".step": "model/step",
    ".stp": "model/step",
    ".stl": "model/stl",
    ".csv": "text/csv; charset=utf-8",
    ".net": "text/plain; charset=utf-8",
    ".kicad_sch": "text/plain; charset=utf-8",
    ".md": "text/markdown; charset=utf-8",
    ".ini": "text/plain; charset=utf-8",
    ".c": "text/plain; charset=utf-8",
    ".cpp": "text/plain; charset=utf-8",
    ".h": "text/plain; charset=utf-8",
    ".hpp": "text/plain; charset=utf-8",
    ".ino": "text/plain; charset=utf-8",
    ".py": "text/plain; charset=utf-8",
    ".hex": "text/plain; charset=us-ascii",
}
OCTETS = "application/octet-stream"
#: The folder of a run the assembly manual is written into after the run, and its two files: the
#: document and the record of its inputs. A test holds the names to the manual package's own.
MANUAL_DIR = "manual"
MANUAL_FILES = ("manual.md", "manual.inputs.json")
#: What each build file is, as the listing says: by the screen that offers it.
Kind = Literal["drawing", "module", "picture", "manual", "firmware_image"]

#: Folders never served from: a run's session folders, which hold every session's login and
#: stream, and a session's hook state.
NEVER_FOLDERS = frozenset({"sessions", "state"})
#: A download's name: a plain file name, the one form a header can carry without escaping.
_UNSAFE = re.compile(r"[^A-Za-z0-9._-]")


class DownloadRefusedError(UIError):
    """A build file, or the zip of them, that is not served: why, and which, relative to the run."""


@dataclass(frozen=True)
class BuildFile:
    """One file a screen offers: its id, where it lies relative to the run, and how it is held.

    ``judge`` is the plain-drawing rule a sheet or a picture is held to again when it is read,
    or ``None``.
    """

    sha256: str
    relative: str
    path: Path
    judge: Callable[[bytes], str | None] | None = None
    kind: Kind = "module"


def refusal(relative: str) -> str | None:
    """Why a file at ``relative`` (to the run) is never served, or ``None`` when it may be."""
    names = relative.split("/")
    if never_shown(names[-1]):
        return "it is a credential, the environment file, the server's output or a log of lines"
    if any(part in NEVER_FOLDERS for part in names[:-1]) or any(p.startswith(".") for p in names):
        return "it lies in a session's or the hook layer's folder, or a hidden one"
    return None


def download_name(relative: str) -> str:
    """The name a file is saved as: its own name, made plain."""
    plain = _UNSAFE.sub("_", relative.rpartition("/")[2]).lstrip(".")[:128]
    return plain or "build-file"


def content_type(relative: str) -> str:
    """The media type a file is served as, by its name's ending."""
    name = relative.rpartition("/")[2]
    for ending, media in CONTENT_TYPES.items():
        if name.endswith(ending):
            return media
    return OCTETS


def take(found: BuildFile, most: int | None = None) -> bytes:
    """The bytes of ``found``, read once, when they are the ones its id names.

    Raises:
        DownloadRefusedError: the name is one never served, the file is not there, is a link at
            its last name, is not a regular file, has a second name on disk, is over ``most``
            bytes (by default :data:`MAX_FILE_BYTES`), does not hash to its id, or is not a
            plain drawing where it must be one.
    """
    data = _read_once(found.path, found.relative, MAX_FILE_BYTES if most is None else most)
    if hashlib.sha256(data).hexdigest() != found.sha256:
        msg = "the file is not the one the screen listed: it changed since"
        raise DownloadRefusedError(msg, file=found.relative)
    if found.judge is not None:
        judged = found.judge(data)
        if judged is not None:
            msg = f"the file is more than a plain drawing, so it is not served: {judged}"
            raise DownloadRefusedError(msg, file=found.relative)
    return data


def _read_once(path: Path, relative: str, most: int) -> bytes:
    """The bytes at ``path``, read once: never a name refused, a link, or a file of two names.

    Raises:
        DownloadRefusedError: as :func:`take` says, but for the hash and the drawing rule.
    """
    why = refusal(relative)
    if why is not None:
        raise DownloadRefusedError(f"the file is never served: {why}", file=relative)
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
    except OSError as exc:
        msg = f"the file cannot be opened: {exc.strerror}"
        raise DownloadRefusedError(msg, file=relative) from None
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1:
            msg = "the file is not a regular file of one name on disk"
            raise DownloadRefusedError(msg, file=relative)
        pieces: list[bytes] = []
        size = 0
        while size <= most and (piece := os.read(fd, min(1 << 20, most + 1 - size))):
            pieces.append(piece)
            size += len(piece)
    finally:
        os.close(fd)
    data = b"".join(pieces)
    if len(data) > most:
        msg = f"the file is over {most} bytes"
        raise DownloadRefusedError(msg, file=relative)
    return data


# -- the set, from the screens' own readers ------------------------------------------------------


def _drawing_parts(context: Context, run_dir: Path) -> list[str]:
    """The parts the drawings screen lists: a part's folder holding its drawing's record."""
    folder = run_dir / drawings.DRAWINGS_DIR
    real = context.allowlist.resolve(folder)
    if real != folder or os.path.islink(folder) or not folder.is_dir():
        return []
    with os.scandir(folder) as entries:
        parts = sorted(
            entry.name
            for entry in entries
            if PARAMETERS["part"].fullmatch(entry.name) is not None
            and entry.is_dir(follow_symlinks=False)
        )
    return [p for p in parts if (folder / p / f"{p}.drawing.json").is_file()]


def _drawing_files(context: Context, run_dir: Path, part: str) -> list[BuildFile]:
    """A part's drawing as the drawings screen offers it: record, sheet, and the STEP file.

    The record as the screen reads it, once; the sheet where the screen shows it (the bytes the
    record names, and a plain drawing); the STEP file where the record names one and the bytes
    are the ones it names. A record the screen cannot read offers nothing.
    """
    name = f"{part}.drawing.json"
    path = drawings._held(context, run_dir, part, name)
    data = drawings._read(path, MAX_RECORD_BYTES, name)
    try:
        record = drawings._record_of(data, name)
    except RecordError:
        return []
    if str(record.part) != part:
        return []
    found = [
        BuildFile(
            hashlib.sha256(data).hexdigest(),
            "/".join((drawings.DRAWINGS_DIR, part, name)),
            path,
            kind="drawing",
        )
    ]
    sheet = record.files.svg
    try:
        drawings._sheet(context, run_dir, part, sheet)
        found.append(
            _named(context, run_dir, part, str(sheet.file), str(sheet.sha256), drawings.svg_refusal)
        )
    except GuardRefusedError:
        raise
    except UIError:
        pass
    model = getattr(record, "pmi", None)
    if model is not None:
        try:
            step = _named(context, run_dir, part, str(model.file.file), str(model.file.sha256))
            if len(take(step)) == model.file.size.value:
                found.append(step)
        except GuardRefusedError:
            raise
        except UIError:
            pass
    return found


def _named(
    context: Context,
    run_dir: Path,
    part: str,
    name: str,
    sha256: str,
    judge: Callable[[bytes], str | None] | None = None,
) -> BuildFile:
    """A file of a part's drawing folder, held as the drawings screen holds it."""
    path = drawings._held(context, run_dir, part, name)
    return BuildFile(
        sha256, "/".join((drawings.DRAWINGS_DIR, part, name)), path, judge, kind="drawing"
    )


def _module_files(context: Context, run_dir: Path) -> list[BuildFile]:
    """Every module's files as the design-files screen offers them.

    Every file it lists with its bytes measured, each part's result record it reads, each
    schematic's picture where it shows one, and a firmware module's ELF and HEX where it serves
    them. A module the screen refuses offers nothing.
    """
    found: list[BuildFile] = []
    for planned in design_files._planned(context, run_dir):
        module = design_files._Module(context, run_dir, planned.module_dir)
        try:
            shown = design_files._shown(context, run_dir, planned, verdicts=False)
        except GuardRefusedError:
            raise
        except UIError:
            continue
        if shown is None:
            continue
        found += _shown_files(module, shown)
    return found


def _shown_files(module: design_files._Module, shown: Mapping[str, Any]) -> list[BuildFile]:
    """The files of one module the screen shows with their bytes: as the screen holds them."""
    found: list[BuildFile] = []
    listed: list[tuple[str, str]] = [
        (str(row["file"]), str(row["sha256"]))
        for row in shown["files"]
        if row["sha256"] is not None
    ]
    listed += [
        (str(part["record_file"]), str(part["record_sha256"]))
        for part in shown["parts"]
        if part["state"] == "read"
    ]
    for name, sha256 in listed:
        try:
            path = module.file(*name.split("/"))
        except GuardRefusedError:
            raise
        except UIError:
            continue
        if path is not None:
            found.append(BuildFile(sha256, module.shown(*name.split("/")), path))
    for circuit in shown["circuits"]:
        image = circuit["image"]
        if image["state"] != "served" or image["sha256"] is None:
            continue
        where = str(image["file"])
        try:
            path = module.held(tuple(where.split("/")), where)
        except GuardRefusedError:
            raise
        except UIError:
            continue
        if path is not None:
            found.append(
                BuildFile(
                    str(image["sha256"]), where, path, design_files.svg_refusal, kind="picture"
                )
            )
    firmware = shown.get("firmware")
    image = None if firmware is None else firmware["image"]
    if image is not None and image["state"] == "served":
        for told in (image["elf"], image["hex"]):
            where = str(told["file"])
            try:
                path = module.held(tuple(where.split("/")), where)
            except GuardRefusedError:
                raise
            except UIError:
                continue
            if path is not None:
                found.append(BuildFile(str(told["sha256"]), where, path, kind="firmware_image"))
    return found


def _manual_files(context: Context, run_dir: Path) -> list[BuildFile]:
    """The assembly manual in the run's ``manual`` folder: its document and its inputs' record.

    Each by its own name in that folder, as built from the run: the folder and the file must be
    their own real paths (never a link) and pass the allowlist, and the bytes are read once to
    give the id. A file that is not there, or not readable so, is not offered; nothing else in
    the folder is.
    """
    folder = run_dir / MANUAL_DIR
    try:
        real = context.allowlist.resolve(folder)
    except GuardRefusedError:
        raise
    except UIError:
        return []
    if real != folder or os.path.islink(folder) or not folder.is_dir():
        return []
    found: list[BuildFile] = []
    for name in MANUAL_FILES:
        path = folder / name
        relative = f"{MANUAL_DIR}/{name}"
        try:
            if context.allowlist.resolve(path) != path or not path.is_file():
                continue
            data = _read_once(path, relative, MAX_FILE_BYTES)
        except GuardRefusedError:
            raise
        except UIError:
            continue
        found.append(BuildFile(hashlib.sha256(data).hexdigest(), relative, path, kind="manual"))
    return found


def build_files(context: Context, run_dir: Path) -> list[BuildFile]:
    """Every build file the run's screens offer, drawings first, each file once.

    A file the screens list twice (two records naming one file) is offered once; one never
    served by name is left out.
    """
    found: list[BuildFile] = []
    try:
        parts = _drawing_parts(context, run_dir)
    except GuardRefusedError:
        raise
    except UIError:
        parts = []
    for part in parts:
        try:
            found += _drawing_files(context, run_dir, part)
        except GuardRefusedError:
            raise
        except UIError:
            continue
    found += _module_files(context, run_dir)
    found += _manual_files(context, run_dir)
    seen: set[str] = set()
    kept: list[BuildFile] = []
    for one in found:
        if one.relative in seen or refusal(one.relative) is not None:
            continue
        seen.add(one.relative)
        kept.append(one)
    return kept


# -- the routes -------------------------------------------------------------------------------


def listing(context: Context, params: Mapping[str, str]) -> Response:
    """Every build file the run's screens offer: where it lies, its sha256, and what it is.

    Raises:
        NotFoundError: the run is not there.
    """
    run_dir = run_dir_of(context, params)
    return json_response(
        {
            "files": [
                {"file": found.relative, "sha256": found.sha256, "kind": found.kind}
                for found in build_files(context, run_dir)
            ]
        }
    )


def one(context: Context, params: Mapping[str, str]) -> Response:
    """One build file of the run, by the sha256 the screen shows beside it, as an attachment.

    Raises:
        NotFoundError: the run is not there, or no file the screens offer has that sha256.
        DownloadRefusedError: the file is not the one listed any longer, or is never served.
    """
    run_dir = run_dir_of(context, params)
    wanted = params["file"]
    for found in build_files(context, run_dir):
        if found.sha256 == wanted:
            data = take(found)
            return Response(200, data, content_type(found.relative), download_name(found.relative))
    msg = "no build file of the run has that sha256"
    raise NotFoundError(msg, file=wanted)


def everything(context: Context, params: Mapping[str, str]) -> Response:
    """Every build file of the run in one zip, made in memory, each under its place in the run.

    Raises:
        NotFoundError: the run is not there, or its screens offer no build file.
        DownloadRefusedError: the files come to more than the cap, or one changed since it was
            listed: no zip is made, rather than one that lacks a file the screens offer.
    """
    run_dir = run_dir_of(context, params)
    found = build_files(context, run_dir)
    if not found:
        msg = "the run's screens offer no build file"
        raise NotFoundError(msg, name=params["name"])
    if len(found) > MAX_ZIP_FILES:
        msg = f"the run has more than {MAX_ZIP_FILES} build files, so no zip is made"
        raise DownloadRefusedError(msg)
    # A run's name may be as long as a download's whole name may be: cut so the zip's name fits.
    top = download_name(params["name"])[:MAX_TOP]
    buffer = io.BytesIO()
    total = 0
    with zipfile.ZipFile(buffer, mode="w", compression=zipfile.ZIP_DEFLATED) as archive:
        for one_file in found:
            data = take(one_file)
            total += len(data)
            if total > MAX_ZIP_BYTES:
                msg = f"the build files come to more than {MAX_ZIP_BYTES} bytes: no zip is made"
                raise DownloadRefusedError(msg)
            entry = zipfile.ZipInfo(f"{top}/{one_file.relative}", date_time=ZIP_TIME)
            entry.compress_type = zipfile.ZIP_DEFLATED
            entry.external_attr = 0o644 << 16
            archive.writestr(entry, data)
    return Response(200, buffer.getvalue(), ZIP_TYPE, f"{top}-build-files.zip")
