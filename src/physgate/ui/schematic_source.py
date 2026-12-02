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
headed ``kicad_sch``; anything else is refused whole. It must also be cheap enough to draw: the
page's viewer draws in one task on the page's own thread, so a file whose drawing would freeze the
operator's tab (:data:`MAX_DRAWN_ITEMS`, :data:`MAX_TEXT_CHARACTERS`, counted from the tree, a
placed symbol costing its library symbol's drawing each time) is refused, and the page shows
KiCad's picture instead. It is sent as ``text/plain`` with the
server's ``nosniff`` header, so a browser that opens the route shows text and runs nothing, and
the page hands it to the viewer as text.
"""

from __future__ import annotations

import hashlib
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from physgate.ui import design_files as files
from physgate.ui.exceptions import NotFoundError
from physgate.ui.routes import Context, Response

#: The most of a schematic that is read; a longer one is refused. A run's schematic is tens of
#: kilobytes (the show run's is 19 KB). Bytes do not bound what drawing it costs the page (a symbol
#: placed many times repeats its drawing, not its bytes): the work budget below does.
MAX_SCHEMATIC_BYTES = 512 << 10
#: The most drawn items and the most characters of text a schematic may hold for the page to draw
#: it. The viewer draws in one task on the page's own thread, so a file over these would freeze
#: the operator's tab for seconds to minutes (measured: one library symbol of 2800 lines placed
#: 935 times, in 512 KiB, froze it for 39 s; a single text of 250 000 characters for 0.9 s). The
#: show run's schematic costs a few hundred items and a few thousand characters.
MAX_DRAWN_ITEMS = 100_000
MAX_TEXT_CHARACTERS = 100_000
#: What a library symbol draws, each counted as one item of work every time the symbol is placed.
DRAWN_KINDS = frozenset(
    {"rectangle", "polyline", "circle", "arc", "bezier", "pin", "text", "text_box", "property"}
)
#: The media type the schematic is served as: text, said to be UTF-8.
SCHEMATIC_TYPE = "text/plain; charset=utf-8"
#: The standings of a file against its module's records under which its bytes are served.
SERVED_STANDINGS = frozenset({"matches", "not_recorded"})


@dataclass(frozen=True)
class DrawingWork:
    """What drawing a schematic costs the page: items drawn, and characters of text drawn."""

    items: int
    characters: int


def _lists_within(found: list[Any]) -> list[list[Any]]:
    """Every list beneath ``found``, itself included, walked with a stack."""
    seen: list[list[Any]] = []
    stack = [found]
    while stack:
        one = stack.pop()
        seen.append(one)
        stack.extend(child for child in one if isinstance(child, list))
    return seen


def _drawn(found: list[Any]) -> int:
    """How many items beneath ``found`` are drawn."""
    return sum(1 for one in _lists_within(found)[1:] if one[:1] and one[0] in DRAWN_KINDS)


def _named(found: list[Any], head: str) -> str | None:
    """The text after ``head`` in the first list of ``found`` so headed, or ``None``."""
    for one in found[1:]:
        if isinstance(one, list) and len(one) > 1 and one[0] == head and isinstance(one[1], str):
            return one[1]
    return None


def drawing_work(whole: list[Any]) -> DrawingWork:
    """What drawing the schematic ``whole`` (as :func:`files.read_lists` reads it) costs the page.

    A library symbol's drawn items are counted once for the library and again for every symbol
    placed from it, since the page draws a placed symbol's lines anew each time; every other item
    of the sheet counts once with what it draws. Every text of the file counts by its characters.
    """
    library: dict[str, int] = {}
    items = 0
    for one in whole[1:]:
        if not isinstance(one, list) or not one:
            continue
        if one[0] == "lib_symbols":
            for symbol in one[1:]:
                if isinstance(symbol, list) and len(symbol) > 1 and isinstance(symbol[1], str):
                    library[symbol[1]] = _drawn(symbol)
            items += sum(library.values())
        elif one[0] == "symbol":
            name = _named(one, "lib_name") or _named(one, "lib_id") or ""
            items += 1 + _drawn(one) + library.get(name, 0)
        else:
            items += 1 + _drawn(one)
    characters = sum(
        len(text) for one in _lists_within(whole) for text in one if isinstance(text, str)
    )
    return DrawingWork(items=items, characters=characters)


def schematic_refusal(data: bytes) -> str | None:
    """Why ``data`` is not a KiCad schematic the page may draw, or ``None`` when it is one."""
    if b"\x00" in data:
        return "it is not a KiCad schematic: it holds a NUL byte, so it is not plain text"
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        return "it is not a KiCad schematic: it is not UTF-8 text"
    try:
        whole = files.read_lists(data)
    except files._NotReadError as exc:
        return f"it is not a KiCad schematic: {exc}"
    if whole[:1] != ["kicad_sch"]:
        return "it is not a KiCad schematic: its outermost list is not a KiCad schematic's"
    work = drawing_work(whole)
    if work.items > MAX_DRAWN_ITEMS:
        return (
            f"it would take the page too long to draw: {work.items} items to draw, where at "
            f"most {MAX_DRAWN_ITEMS} are drawn"
        )
    if work.characters > MAX_TEXT_CHARACTERS:
        return (
            f"it would take the page too long to draw: {work.characters} characters of text, "
            f"where at most {MAX_TEXT_CHARACTERS} are drawn"
        )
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
        # Defensive: the row above measured the file a moment ago, so only a removal in between
        # reaches here; it is refused as a file that is not there.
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
        msg = f"the schematic is not served: {refusal}"
        raise files.DesignFileRefusedError(msg, file=held.shown(name))
    return Response(200, data, SCHEMATIC_TYPE)
