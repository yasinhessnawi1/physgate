"""The pieces a run made files of, from the records their geometry was measured in.

A run's ``<piece>.result.json`` of the kind ``geometry`` names one piece, the digest of its shape
and each file exported of it. Every other kind of result (two pieces held together, a reference
that was measured) is no piece to make. A row of any table of the run that holds the digest of a
piece's shape is about that piece, whatever the run called its columns.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import posixpath
import re

from physgate.build.guide.writer.facts import Export, Gap, MadePiece, PlacedRow
from physgate.build.guide.writer.work import Work, WorkError

RESULT = ".result.json"
_HASH = re.compile(r"sha256:[0-9a-f]{64}")
#: The most rows one table is read to.
MAX_ROWS = 5000


def _unreadable(work: Work, name: str, why: str) -> Gap:
    return Gap(kind="unreadable", about=name, text=why, places=work.places(name))


def line_of(data: bytes, words: bytes) -> int | None:
    """The line ``words`` first stand on."""
    at = data.find(words)
    return None if at < 0 else data.count(b"\n", 0, at) + 1


def pieces_of(work: Work) -> tuple[tuple[MadePiece, ...], tuple[Gap, ...]]:
    """Every piece the run made files of, in the order of their names, and what cannot be read."""
    found: dict[str, MadePiece] = {}
    gaps: list[Gap] = []
    for name in work.names:
        if not name.startswith("modules/") or not name.endswith(RESULT):
            continue
        try:
            data = work.read(name)
            held = json.loads(data)
            if not isinstance(held, dict) or held.get("kind") != "geometry":
                continue
            piece, digest = str(held["part"]), str(held["geometry_hash"])
            exports = [(str(one["file"]), str(one["sha256"])) for one in held["exports"]]
            if _HASH.fullmatch(digest) is None or not exports:
                msg = "no digest of the shape, or no file"
                raise ValueError(msg)
        except (WorkError, ValueError, KeyError, TypeError, RecursionError):
            gaps.append(_unreadable(work, name, "the record of a piece is not as one is written"))
            continue
        kept: list[Export] = []
        for file, sha256 in exports:
            at = posixpath.normpath(posixpath.join(posixpath.dirname(name), file))
            if at not in work.names:
                gaps.append(_unreadable(work, name, f"it names {file}, which was not committed"))
                continue
            try:
                same = hashlib.sha256(work.read(at)).hexdigest() == sha256
            except WorkError as exc:
                gaps.append(_unreadable(work, name, str(exc)))
                continue
            if same:
                kept.append(Export(file=at, sha256=sha256))
            else:
                gaps.append(_unreadable(work, name, f"{file} is not the file it was measured from"))
        if piece in found:
            gaps.append(_unreadable(work, name, f"a second record is of the piece {piece}"))
            continue
        found[piece] = MadePiece(
            name=piece,
            geometry_hash=digest,
            exports=tuple(kept),
            how=None,
            quotes=(),
            place=work.place(name, line_of(data, b'"geometry_hash"')),
        )
    return tuple(found[one] for one in sorted(found)), tuple(gaps)


def placed_of(work: Work, made: tuple[MadePiece, ...]) -> tuple[PlacedRow, ...]:
    """The rows of the run's tables that name a made piece by the digest of its shape.

    The cells are given as the run wrote them, by its own column names: what a column means is for
    a reader who can say so, and nothing here turns one into a position.
    """
    known = {one.geometry_hash: one.name for one in made}
    found: list[PlacedRow] = []
    for name in work.names:
        if not name.startswith("modules/") or not name.endswith((".tsv", ".csv")):
            continue
        try:
            text = work.read(name).decode("utf-8")
        except (WorkError, UnicodeDecodeError):
            continue
        if _HASH.search(text) is None:
            continue
        table = csv.reader(
            io.StringIO(text), delimiter="\t" if name.endswith(".tsv") else ",", strict=True
        )
        try:
            header = next(table)
            for row in table:
                about = {known[cell] for cell in row if cell in known}
                if len(about) == 1 and len(row) == len(header) and len(found) < MAX_ROWS:
                    found.append(
                        PlacedRow(
                            piece=about.pop(),
                            cells=dict(zip(header, row, strict=True)),
                            place=work.place(name, table.line_num),
                        )
                    )
        except (csv.Error, StopIteration):
            continue
    return tuple(found)
