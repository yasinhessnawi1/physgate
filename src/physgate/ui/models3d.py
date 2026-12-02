"""The operator UI's read routes over 3D views: a run's parts' GLB files, and the kit's model.

**A run's parts.** The converter (:mod:`physgate.build.models3d.convert`) writes, beside each STEP
file in a part's folder of the run's ``drawings`` folder, a GLB file and its record
``<name>.glb.json``. The listing names every such record and whether its model is served; one
model is served only as a file a record lists: the request names the part and the GLB file's
name, and the record of that name beside it must name exactly that file.

**Served only as the bytes its record names, made from the STEP file that lies there now.** The
GLB file is read once; its bytes must be the size and sha256 the record names, within the cap,
and a self-contained GLB file (:func:`physgate.build.models3d.glb.read_glb`): every buffer in the
file, no image, no extension a viewer would fetch code for, so a browser draws it from its own
bytes and asks for nothing. The STEP file beside it must still be the bytes the record names; a
drawing made again since (its folder replaced whole) leaves a model of the older part, which is
said, not served. Nothing is mended and nothing is written.

**Of a part, nothing is read outside its folder**, as the drawings routes hold it: every file is
built from the run's directory, ``drawings``, the part and one plain file name; held to the
allowlist; and required to be exactly the path as built, so a link, even to another file of the
same run, is refused and never followed.

**The kit's model** is the one GLB file named at start with ``--kit-model`` and read then
(:mod:`physgate.ui.kit`): its record, and its bytes, from memory. When none was named, both are
answered 404 and the screen shows a run's parts alone.

**No path of the machine.** Every file is named relative to the run, in every answer and refusal.
"""

from __future__ import annotations

import hashlib
import os
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from physgate.build.models3d.glb import MAX_GLB_BYTES, GlbError, read_glb
from physgate.build.models3d.record import (
    GLB_SUFFIX,
    MAX_RECORD_BYTES,
    MAX_STEP_BYTES,
    RECORD_SUFFIX,
    ModelRecord,
    ModelRecordError,
    read_record,
)
from physgate.ui.exceptions import GuardRefusedError, NotFoundError, PathRefusedError, UIError
from physgate.ui.kit import KitModel
from physgate.ui.readers import run_dir_of
from physgate.ui.routes import PARAMETERS, Context, Response, json_response

#: The folder of a run its drawings, and so its parts' STEP files, lie in.
DRAWINGS_DIR = "drawings"
#: The media type a GLB file is served as, and no other (glTF 2.0, appendix: media types).
GLB_TYPE = "model/gltf-binary"
#: The file name the kit's model is served under, so a viewer that reads a model's kind from
#: its address reads a GLB file.
KIT_FILE = "model.glb"


class ModelRefusedError(UIError):
    """A model in a run's drawings folder that is not served: why, and which, from the run."""


def _relative(*parts: str) -> str:
    return "/".join((DRAWINGS_DIR, *parts))


def _held(context: Context, run_dir: Path, *parts: str) -> Path:
    """The path ``drawings/<parts>`` of the run, as built: never through a link.

    Raises:
        ModelRefusedError: a name is not plain, or the path as built is not its own real path.
        PathRefusedError: the allowlist refuses it; said relative to the run.
    """
    where = _relative(*parts)
    for name in parts:
        if "/" in name or "\\" in name or name in ("", ".", "..") or name.startswith("."):
            msg = "a model's file is named by a plain file name in the part's own folder"
            raise ModelRefusedError(msg, file=where)
    built = run_dir.joinpath(DRAWINGS_DIR, *parts)
    try:
        real = context.allowlist.resolve(built)
    except PathRefusedError as exc:
        raise PathRefusedError(str(exc), file=where) from None
    if real != built or os.path.islink(built):
        msg = "a link in a run's drawings folder is not followed"
        raise ModelRefusedError(msg, file=where)
    return built


def _read(path: Path, most: int, where: str) -> bytes:
    try:
        with path.open("rb") as handle:
            data = handle.read(most + 1)
    except OSError as exc:
        msg = f"the file cannot be read: {exc.strerror}"
        raise ModelRefusedError(msg, file=where) from None
    if len(data) > most:
        msg = f"the file is over {most} bytes"
        raise ModelRefusedError(msg, file=where)
    return data


def _record(context: Context, run_dir: Path, part: str, name: str) -> ModelRecord:
    """The record ``name`` in the part's folder.

    Raises:
        NotFoundError: there is no such record.
        ModelRefusedError: it is a link, or not a record this version writes.
    """
    path = _held(context, run_dir, part, name)
    if not path.is_file():
        msg = "the run has no model of that name for that part"
        raise NotFoundError(msg, part=part, file=name)
    try:
        return read_record(_read(path, MAX_RECORD_BYTES, _relative(part, name)))
    except ModelRecordError as exc:
        raise ModelRefusedError(str(exc), file=_relative(part, name)) from None


def _matches(data: bytes, sha256: str, size: int) -> bool:
    return hashlib.sha256(data).hexdigest() == sha256 and len(data) == size


def _model(context: Context, run_dir: Path, part: str, record: ModelRecord) -> bytes:
    """The GLB bytes ``record`` names, once they are its bytes, of the STEP file there now.

    Raises:
        ModelRefusedError: the file is not there, a link, not the record's bytes, made from a
            STEP file that is not the one beside it now, or not a self-contained GLB file.
        PathRefusedError: the allowlist refuses a file.
    """
    where = _relative(part, record.glb.file)
    path = _held(context, run_dir, part, record.glb.file)
    if not path.is_file():
        msg = "the model file its record names is not there"
        raise ModelRefusedError(msg, file=where)
    data = _read(path, MAX_GLB_BYTES, where)
    if not _matches(data, record.glb.sha256, record.glb.size.value):
        msg = "the model file is not the one its record names, so it is not served"
        raise ModelRefusedError(msg, file=where)
    step = _held(context, run_dir, part, record.step.file)
    made_from = record.step
    if not step.is_file() or not _matches(
        _read(step, MAX_STEP_BYTES, _relative(part, made_from.file)),
        made_from.sha256,
        made_from.size.value,
    ):
        msg = (
            "the STEP file beside it is not the one this model was made from: the part was "
            "drawn again since, so its model is made again after the run"
        )
        raise ModelRefusedError(msg, file=where)
    try:
        read_glb(data)
    except GlbError as exc:
        msg = f"the model file is not one the screen may draw, so it is not served: {exc}"
        raise ModelRefusedError(msg, file=where) from None
    return data


def _told(record: ModelRecord) -> dict[str, Any]:
    """What the page is told of a model: its record, as written."""
    return record.model_dump(mode="json", by_alias=True, exclude_none=True)


def _row(context: Context, run_dir: Path, part: str, name: str) -> dict[str, Any]:
    """One model's line of the listing: served, or why not."""
    try:
        record = _record(context, run_dir, part, name)
    except GuardRefusedError:
        raise
    except UIError as exc:
        return {
            "part": part,
            "record_file": _relative(part, name),
            "state": "refused",
            "reason": str(exc),
            "record": None,
        }
    row: dict[str, Any] = {
        "part": part,
        "record_file": _relative(part, name),
        "file": record.glb.file,
        "record": _told(record),
    }
    try:
        _model(context, run_dir, part, record)
    except GuardRefusedError:
        raise
    except UIError as exc:
        return {**row, "state": "refused", "reason": str(exc)}
    return {**row, "state": "served", "reason": None}


def listing(context: Context, params: Mapping[str, str]) -> Response:
    """The run's models, one line per record in a part's folder; a run with none lists none.

    Raises:
        NotFoundError: the run is not there.
        ModelRefusedError: the run's drawings folder is a link.
        PathRefusedError: the allowlist refuses the run's drawings folder.
    """
    run_dir = run_dir_of(context, params)
    folder = run_dir / DRAWINGS_DIR
    try:
        real = context.allowlist.resolve(folder)
    except PathRefusedError as exc:
        raise PathRefusedError(str(exc), file=DRAWINGS_DIR) from None
    if real != folder or os.path.islink(folder):
        msg = "a link in a run's drawings folder is not followed"
        raise ModelRefusedError(msg, file=DRAWINGS_DIR)
    rows: list[dict[str, Any]] = []
    if folder.is_dir():
        with os.scandir(folder) as entries:
            parts = sorted(
                e.name
                for e in entries
                if PARAMETERS["part"].fullmatch(e.name) is not None
                and e.is_dir(follow_symlinks=False)
            )
        for part in parts:
            with os.scandir(folder / part) as entries:
                names = sorted(
                    e.name
                    for e in entries
                    if e.name.endswith(RECORD_SUFFIX) and not e.name.startswith(".")
                )
            rows += [_row(context, run_dir, part, name) for name in names]
    return json_response({"folder": DRAWINGS_DIR, "models": rows})


def model(context: Context, params: Mapping[str, str]) -> Response:
    """One part's GLB file, as a file its record lists and names the bytes of.

    Raises:
        NotFoundError: the run is not there, or no record beside the part's file lists it.
        ModelRefusedError: the record or the file is refused (see :func:`_model`).
        PathRefusedError: the allowlist refuses a file.
    """
    run_dir = run_dir_of(context, params)
    part, name = params["part"], params["file"]
    if not name.endswith(GLB_SUFFIX):
        msg = "a model is served only as a GLB file a record lists"
        raise NotFoundError(msg, part=part, file=name)
    record = _record(context, run_dir, part, name + ".json")
    if record.glb.file != name:
        msg = "the record beside it does not list this file"
        raise ModelRefusedError(msg, file=_relative(part, name))
    return Response(200, _model(context, run_dir, part, record), GLB_TYPE)


def _kit(context: Context) -> KitModel:
    if context.kit is None:
        msg = "no kit model was named when the server started"
        raise NotFoundError(msg)
    return context.kit


def kit_record(context: Context, params: Mapping[str, str]) -> Response:
    """The kit's model's record, as read at start, and the address its bytes are served at.

    Raises:
        NotFoundError: no kit model was named at start.
    """
    kit = _kit(context)
    return json_response({"file": KIT_FILE, "record": _told(kit.record)})


def kit_model(context: Context, params: Mapping[str, str]) -> Response:
    """The kit's model's bytes, as read and checked at start.

    Raises:
        NotFoundError: no kit model was named at start.
    """
    return Response(200, _kit(context).glb, GLB_TYPE)
