"""The kit's own 3D model, named at start and read once: one GLB file and its record, from memory.

``physgate ui --kit-model FILE`` names one GLB file made from a kit maker's published model (the
robot as its maker models it), with its record ``FILE.json`` beside it as the converter writes
it (:mod:`physgate.build.models3d.record`). Without the option there is no kit model and the
screen shows a run's own parts alone.

Both files are read here, once, before the server listens, and held in memory: no request opens
a file for them, names one, or lists the folder, so the folder's other files (the STEP file it
was made from) are never served. The folder is held to the checks a run root is held to (a real
directory, no credential, nothing held out, no corpus); the file and its record must be plain
files in it, not links; the bytes must be the size and sha256 the record names, within the cap,
and a self-contained GLB file (:func:`physgate.build.models3d.glb.read_glb`). Any of these
failing refuses the start, with its reason, rather than serving a model nobody can vouch for.
"""

from __future__ import annotations

import hashlib
import os
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from physgate.build.models3d.glb import MAX_GLB_BYTES, GlbError, read_glb
from physgate.build.models3d.record import (
    GLB_SUFFIX,
    MAX_RECORD_BYTES,
    ModelRecord,
    ModelRecordError,
    read_record,
)
from physgate.ui.exceptions import StartupRefusedError
from physgate.ui.paths import Allowlist


@dataclass(frozen=True)
class KitModel:
    """The kit's GLB file's bytes and its record, as read at start."""

    glb: bytes
    record: ModelRecord


class KitAbsentError(StartupRefusedError):
    """The kit model's folder, or its file, is not there: the server starts with no kit model."""


def _bytes(path: Path, most: int, what: str) -> bytes:
    if os.path.islink(path) or not path.is_file():
        msg = f"the kit model's {what} is a link or not a plain file"
        raise StartupRefusedError(msg, kit_model=str(path))
    # A file with a second name on disk is refused, as a run's files are: its bytes could be
    # changed through a name nobody checked.
    if os.stat(path).st_nlink != 1:
        msg = f"the kit model's {what} has another name on disk (a hard link)"
        raise StartupRefusedError(msg, kit_model=str(path))
    with path.open("rb") as handle:
        data = handle.read(most + 1)
    if len(data) > most:
        msg = f"the kit model's {what} is over {most} bytes"
        raise StartupRefusedError(msg, kit_model=str(path))
    return data


def load(
    named: str,
    *,
    held_out: Sequence[str],
    answer_keys: Sequence[str],
    harness: Path | None,
) -> KitModel:
    """The kit model at ``named``, read once, or refuse to start.

    Raises:
        KitAbsentError: the folder, or the file in it, is not there.
        StartupRefusedError: the folder fails a root's check; the file is not a ``.glb`` plain
            file with its record beside it; or the bytes are not the record's, or not a
            self-contained GLB file within the cap.
    """
    path = Path(named)
    if not path.is_absolute():
        msg = "the kit model is named by an absolute path"
        raise StartupRefusedError(msg, kit_model=named)
    if not path.parent.is_dir():
        msg = f"the kit model's folder {path.parent} is not there"
        raise KitAbsentError(msg, kit_model=named)
    if not os.path.lexists(path):
        msg = f"the kit model's folder holds no {path.name}"
        raise KitAbsentError(msg, kit_model=named)
    if not path.name.endswith(GLB_SUFFIX) or path.name.startswith("."):
        msg = "the kit model is a GLB file, named <name>.glb"
        raise StartupRefusedError(msg, kit_model=named)
    # The folder is held to every check a run root is held to, by the allowlist's own code.
    (folder,) = Allowlist.build(
        [str(path.parent)], held_out=held_out, answer_keys=answer_keys, harness=harness
    ).roots
    if folder.path != path.parent:
        msg = "the kit model's folder is reached through a link"
        raise StartupRefusedError(msg, kit_model=named)
    glb = _bytes(path, MAX_GLB_BYTES, "file")
    try:
        record = read_record(_bytes(path.parent / f"{path.name}.json", MAX_RECORD_BYTES, "record"))
    except ModelRecordError as exc:
        raise StartupRefusedError(str(exc), kit_model=named) from None
    if record.glb.file != path.name:
        msg = f"the kit model's record names {record.glb.file}, not this file"
        raise StartupRefusedError(msg, kit_model=named)
    if hashlib.sha256(glb).hexdigest() != record.glb.sha256 or len(glb) != record.glb.size.value:
        msg = "the kit model's file is not the bytes its record names"
        raise StartupRefusedError(msg, kit_model=named)
    try:
        read_glb(glb)
    except GlbError as exc:
        msg = f"the kit model's file is not one the screen may draw: {exc}"
        raise StartupRefusedError(msg, kit_model=named) from None
    return KitModel(glb=glb, record=record)


def load_or_none(
    named: str | None,
    *,
    held_out: Sequence[str],
    answer_keys: Sequence[str],
    harness: Path | None,
) -> tuple[KitModel | None, str | None]:
    """The kit model at ``named``, or none and why.

    A kit model that is not there is no reason to refuse the whole screen, so the server starts
    without one and says so.

    Raises:
        StartupRefusedError: the kit model is there and fails a check (see :func:`load`).
    """
    if named is None:
        return None, None
    try:
        return load(named, held_out=held_out, answer_keys=answer_keys, harness=harness), None
    except KitAbsentError as exc:
        return None, f"no kit model is shown: {exc}"
