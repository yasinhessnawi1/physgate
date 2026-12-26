"""A run's guide folder, read whole: the guide, its files, the makers' models, and the verdict.

``<run>/build_guide/guide.json`` names every file it uses by sha256. The makers' own 3D models
are different: their terms may not let a guide carry them, so the guide names the maker's STEP
file by its bytes and the person adds it (:mod:`.components`), into ``components``. One that is
not there is no fault: the app draws the part from its datasheet, and says so. One that is there
and is not the file the guide names, or whose GLB file is not the one made from it, refuses the
guide.

Reading is handed in (:data:`Read`), so the operator UI reads through its allowlist and the
command reads the folder it was given; both hold the folder to the same rules. So is whether a
file of the run is there (:data:`There`): an entry that says it comes from one must be right.

No file is read before the guide itself is one this version reads and names each thing once, and
all of them together are held to :data:`MAX_TOTAL_BYTES`. A guide that passed names the exact
bytes of its files, so one of them is then served by reading that one file (:func:`taken`): the
bytes are the named ones or nothing is served.
"""

from __future__ import annotations

import hashlib
import threading
from collections.abc import Callable, Mapping
from concurrent.futures import Future
from dataclasses import dataclass, field
from typing import Literal

from pydantic import ValidationError

from physgate.build.guide.check import MAX_REASONS, Checked, check, first_version, names, run_files
from physgate.build.guide.schema import MAX_GUIDE_BYTES, Guide, MakerModel
from physgate.build.models3d.glb import MAX_GLB_BYTES, GlbError, read_glb
from physgate.build.models3d.record import (
    GLB_SUFFIX,
    MAX_RECORD_BYTES,
    MAX_STEP_BYTES,
    RECORD_SUFFIX,
    ModelRecordError,
    read_record,
)

#: The folder of a run its build guide is written into after the run, and the guide in it.
GUIDE_DIR = "build_guide"
GUIDE_FILE = "guide.json"
#: The folder in it the makers' models are added to.
COMPONENTS = "components"
#: The most bytes one file of the guide may have.
MAX_FILE_BYTES = MAX_GLB_BYTES
#: The most bytes all the guide's files and the makers' models may have together.
MAX_TOTAL_BYTES = 256 * 1024 * 1024
#: The run's merged work, which a guide's run files are named in: the orchestrator's own
#: worktree on the run's branch.
MERGED_WORK = ("worktrees", "_integration")

#: Reads a file of the guide's folder by its name there, up to so many bytes; ``None`` when it is
#: not there. Raises :class:`GuideFileError` when it is there and may not be read.
Read = Callable[[str, int], bytes | None]
#: Whether a file, by its name in the run's merged work, is there and is no link.
There = Callable[[str], bool]


class GuideFileError(ValueError):
    """A file of the guide's folder that may not be read: why, in words."""


@dataclass(frozen=True)
class Loaded:
    """A guide as read: the guide when it passed, or why it did not.

    ``models`` is the GLB file of each part that has one, by the part's id: the run's own for a
    printed part, the maker's for a bought part a person added it for.
    """

    guide: Guide | None
    sha256: str
    checked: Checked
    files: dict[str, bytes]
    models: dict[str, bytes]


def guide_of(data: bytes) -> tuple[Guide | None, tuple[str, ...]]:
    """The guide ``data`` is, or why it is none."""
    try:
        return Guide.model_validate_json(data), ()
    except ValidationError as exc:
        reasons = [
            f"{'.'.join(str(at) for at in error['loc']) or 'the guide'}: {error['msg']}"
            for error in exc.errors()[:10]
        ]
        return None, ("the guide is not one this version reads", *reasons)


def maker_model(read: Read, maker: MakerModel) -> bytes | None:
    """The GLB file made from the maker's file the guide names; ``None`` when none was added.

    Raises:
        GuideFileError: something is there and it is not that.
    """
    stem = f"{COMPONENTS}/{maker.file.removesuffix('.step')}"
    held = read(stem + RECORD_SUFFIX, MAX_RECORD_BYTES)
    if held is None:
        return None
    try:
        record = read_record(held)
    except ModelRecordError as exc:
        raise GuideFileError(str(exc)) from None
    step = read(f"{COMPONENTS}/{maker.file}", MAX_STEP_BYTES)
    glb = read(stem + GLB_SUFFIX, MAX_GLB_BYTES)
    if step is None or glb is None:
        msg = "its record is there and the file it names is not"
        raise GuideFileError(msg)
    if not hashlib.sha256(step).hexdigest() == record.step.sha256 == maker.step_sha256:
        msg = "it is not the maker's file the guide names"
        raise GuideFileError(msg)
    if hashlib.sha256(glb).hexdigest() != record.glb.sha256:
        msg = "its GLB file is not the one its record names"
        raise GuideFileError(msg)
    try:
        read_glb(glb)
    except GlbError as exc:
        raise GuideFileError(str(exc)) from None
    return glb


_verdicts: dict[tuple[str, ...], Future[Checked]] = {}
_verdicts_lock = threading.Lock()
_KEPT = 8


def verdict(guide: Guide, sha256: str, files: dict[str, bytes]) -> Checked:
    """The rules' answer, kept in memory by the guide's bytes and every file's.

    The answer is a function of exactly those bytes, so it is worked out once for them; a file
    that changes is a new question. Nothing is written, so no stored verdict can be forged.

    The lock is held only to look an answer up or to say who works it out, never while the rules
    run: a request for the same bytes waits for that one answer, and one for another guide does
    not wait. Rules that broke off leave no answer, so the next request asks again.
    """
    key = (sha256, *(f"{n}:{hashlib.sha256(files[n]).hexdigest()}" for n in sorted(files)))
    with _verdicts_lock:
        answer = _verdicts.get(key)
        mine = answer is None
        if answer is None:
            answer = _verdicts[key] = Future()
            done = [k for k, held in _verdicts.items() if held.done()]
            for old in done[: max(len(_verdicts) - _KEPT, 0)]:
                del _verdicts[old]
    if mine:
        try:
            answer.set_result(check(guide, files, sha256))
        except BaseException as exc:
            with _verdicts_lock:
                _verdicts.pop(key, None)
            answer.set_exception(exc)
            raise
    return answer.result()


def _within(read: Read, most: int) -> Read:
    """``read``, for at most ``most`` bytes in all."""
    left = most

    def held(name: str, cap: int) -> bytes | None:
        nonlocal left
        data = None if left < 0 else read(name, cap)
        left -= len(data or b"")
        if left < 0:
            msg = f"the guide's files are over {most} bytes together"
            raise GuideFileError(msg)
        return data

    return held


@dataclass(frozen=True)
class _Passed:
    """A guide that passed, by its own bytes, and the makers' models seen with it."""

    guide: Guide
    #: The file of each maker's model that was held to its record, by its sha256.
    makers: Mapping[str, str] = field(default_factory=dict)


_passed: dict[str, _Passed] = {}


def _remember(sha256: str, guide: Guide, makers: dict[str, str]) -> None:
    with _verdicts_lock:
        before = _passed.pop(sha256, None)
        # The same guide may stand in two runs, and a maker's model be there in one of them.
        _passed[sha256] = _Passed(guide, {**(before.makers if before else {}), **makers})
        while len(_passed) > _KEPT:
            del _passed[next(iter(_passed))]


def _absent(guide: Guide, there: There) -> list[str]:
    return [
        f"an entry says it comes from the run's file {name}, which the run does not have"
        for name in sorted(run_files(guide))
        if not there(name)
    ]


def _refused(sha256: str, reasons: list[str] | tuple[str, ...]) -> Loaded:
    return Loaded(None, sha256, Checked(tuple(reasons[:MAX_REASONS]), ()), {}, {})


def load(read: Read, there: There) -> Loaded | None:
    """The guide in the folder ``read`` reads, held to every rule; ``None`` when there is none."""
    try:
        data = read(GUIDE_FILE, MAX_GUIDE_BYTES)
    except GuideFileError as exc:
        return _refused("", [f"{GUIDE_FILE}: {exc}"])
    if data is None:
        return None
    sha256 = hashlib.sha256(data).hexdigest()
    guide, reasons = guide_of(data)
    if guide is None:
        return _refused(sha256, reasons)
    # What needs no file is held before any is read: a guide that names one file a thousand
    # times is refused without reading it once.
    refused = first_version(guide, sha256) + names(guide) or _absent(guide, there)
    if refused:
        return _refused(sha256, refused)
    held = _within(read, MAX_TOTAL_BYTES)
    files: dict[str, bytes] = {}
    for one in guide.files:
        try:
            found = held(one.file, MAX_FILE_BYTES)
        except GuideFileError as exc:
            refused.append(f"{one.file}: {exc}")
            continue
        if found is not None:
            files[one.file] = found
    models: dict[str, bytes] = {}
    makers: dict[str, str] = {}
    for part in guide.parts:
        if part.maker is None:
            continue
        try:
            glb = maker_model(held, part.maker)
        except GuideFileError as exc:
            refused.append(f"the maker's model of {part.id}: {exc}")
            continue
        if glb is not None:
            models[part.id] = glb
            makers[hashlib.sha256(glb).hexdigest()] = _glb_of(part.maker)
    if refused:
        return _refused(sha256, refused)
    checked = verdict(guide, sha256, files)
    if not checked.passed:
        return Loaded(None, sha256, checked, {}, {})
    for part in guide.parts:
        if part.file is not None:
            models[part.id] = files[part.file]
    _remember(sha256, guide, makers)
    return Loaded(guide, sha256, checked, files, models)


def _glb_of(maker: MakerModel) -> str:
    return f"{COMPONENTS}/{maker.file.removesuffix('.step')}{GLB_SUFFIX}"


def taken(
    read: Read, there: There, sha256: str, kind: Literal["model", "file"]
) -> tuple[str, bytes] | None:
    """One file of a guide that passes, by its sha256: its name and its bytes, or ``None``.

    Once the guide's bytes are known to pass, only the guide and that one file are read. The
    verdict stands for the files the guide names by sha256, so bytes that are not those are not
    served.
    """
    try:
        data = read(GUIDE_FILE, MAX_GUIDE_BYTES)
    except GuideFileError:
        return None
    if data is None:
        return None
    with _verdicts_lock:
        known = _passed.get(hashlib.sha256(data).hexdigest())
    if known is None:
        loaded = load(read, there)
        if loaded is None or loaded.guide is None:
            return None
        with _verdicts_lock:
            known = _passed.get(loaded.sha256) or _Passed(loaded.guide)
    elif _absent(known.guide, there):
        return None
    shapes = {part.file for part in known.guide.parts if part.file is not None}
    listed = {one.sha256: one.file for one in reversed(known.guide.files)}
    if kind == "model":
        listed = {one.sha256: one.file for one in known.guide.files if one.file in shapes}
        listed |= known.makers
    name = listed.get(sha256)
    if name is None:
        return None
    try:
        found = read(name, MAX_FILE_BYTES)
    except GuideFileError:
        return None
    if found is None or hashlib.sha256(found).hexdigest() != sha256:
        return None
    return name, found
