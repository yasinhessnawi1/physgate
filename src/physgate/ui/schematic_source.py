"""The operator UI's read route over a module's schematic as KiCad wrote it, for the page to draw.

The Design files view draws a module's schematic in the page, where a person can move it, zoom
into it and click a part for its fields. What it draws is the module's own ``.kicad_sch`` file in
the run's merged work, as the run left it: this route serves those bytes and nothing else.

**The file is named by the run and the module's subtask id, never by a path.** The module's
directory is the run's own plan line's; the schematic is the one file the module's folder lists
under the schematic's suffix, reached one exact name at a time with no link followed and the path
held to the allowlist, the same way the design-files routes reach every file (see
:mod:`physgate.ui.design_files`, whose readers this route reuses). A module that holds more than
one schematic, or none, is refused: there is no one file to serve.

**The bytes served are the ones the module's records allow.** Where a result record of the module
names the schematic, the file must still be the bytes it names; a file that changed, or that two
records name differently, is refused with the reason. Where no record names it, the file is served
as the run left it, and the Design files view says beside it that no record names its bytes. The
bytes are read once, measured against what the listing measured, and judged before they are sent.

**What is served is a KiCad schematic and is sent as text.** The file must be UTF-8 text with no
NUL byte that reads, by the same bounded reader the netlist is read with, as one s-expression
headed ``kicad_sch``; anything else is refused whole. It is sent as ``text/plain`` with the
server's ``nosniff`` header, so a browser that opens the route shows text and runs nothing, and
the page hands it to the viewer as text.
"""

from __future__ import annotations

import hashlib
from collections.abc import Mapping

from physgate.ui import design_files as files
from physgate.ui.exceptions import NotFoundError
from physgate.ui.routes import Context, Response

#: The most of a schematic that is read; a longer one is refused. A run's schematic is tens of
#: kilobytes (the show run's is 19 KB); a hierarchy's root sheet with many symbols stays far under.
MAX_SCHEMATIC_BYTES = 4 << 20
#: The media type the schematic is served as: text, said to be UTF-8.
SCHEMATIC_TYPE = "text/plain; charset=utf-8"
#: The standings of a file against its module's records under which its bytes are served.
SERVED_STANDINGS = frozenset({"matches", "not_recorded"})


def schematic_refusal(data: bytes) -> str | None:
    """Why ``data`` is not a KiCad schematic to hand the page, or ``None`` when it is one."""
    if b"\x00" in data:
        return "it holds a NUL byte, so it is not plain text"
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        return "it is not UTF-8 text"
    try:
        whole = files.read_lists(data)
    except files._NotReadError as exc:
        return str(exc)
    if whole[:1] != ["kicad_sch"]:
        return "its outermost list is not a KiCad schematic"
    return None


def _why_not_served(row: Mapping[str, object]) -> str:
    """Why a schematic that stands as ``row`` against its module's records is not served."""
    if row["state"] == "changed":
        return "its bytes are not the ones a record of the module names"
    return str(row["reason"] or row["state"])


def schematic_source(context: Context, params: Mapping[str, str]) -> Response:
    """The module's one schematic, as the bytes the run left, when they may be served.

    Raises:
        NotFoundError: the run is not there, plans no such module, or the module holds no
            schematic.
        PathRefusedError: the allowlist refuses a file of the module.
        DesignFileRefusedError: the module holds more than one schematic; or the schematic is a
            link, is not the bytes a record of the module names, is too large, or is not a KiCad
            schematic.
    """
    run_dir, planned = files._one(context, params)
    held = files._Module(context, run_dir, planned.module_dir)
    stems = [
        matched.group(1)
        for name in held.listing()
        if (matched := files._SCHEMATIC_FILE.fullmatch(name)) is not None
    ]
    if len(stems) > 1:
        msg = "the module holds more than one schematic, so no one file is its schematic"
        raise files.DesignFileRefusedError(msg, file=held.shown())
    # Every file of the module is measured, as the listing measures it, before any is served:
    # the schematic is held to what the module's records name, and a link among them refuses.
    named, _ = files._recorded(held)
    rows = {one["file"]: one for one in files._files(held, named)}
    if not stems:
        msg = "the module holds no schematic"
        raise NotFoundError(msg, subtask=planned.subtask)
    name = f"{stems[0]}{files.SCHEMATIC_SUFFIX}"
    row = rows.get(name)
    if row is None or row["state"] not in SERVED_STANDINGS:
        why = "it is not there" if row is None else _why_not_served(row)
        msg = f"the schematic is not served: {why}"
        raise files.DesignFileRefusedError(msg, file=held.shown(name))
    path = held.file(name)
    if path is None:
        msg = "the schematic is not there"
        raise files.DesignFileRefusedError(msg, file=held.shown(name))
    try:
        data = files._read(path, MAX_SCHEMATIC_BYTES)
    except files._NotReadError as exc:
        raise files.DesignFileRefusedError(str(exc), file=held.shown(name)) from None
    if hashlib.sha256(data).hexdigest() != row["sha256"]:
        msg = "the schematic changed while it was being read"
        raise files.DesignFileRefusedError(msg, file=held.shown(name))
    refusal = schematic_refusal(data)
    if refusal is not None:
        msg = f"the file is not a KiCad schematic, so it is not served: {refusal}"
        raise files.DesignFileRefusedError(msg, file=held.shown(name))
    return Response(200, data, SCHEMATIC_TYPE)
