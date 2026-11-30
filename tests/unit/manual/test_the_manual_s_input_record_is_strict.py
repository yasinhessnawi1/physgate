"""The record of the manual's inputs is strict: its reader takes only what the assembler writes.

The record is a closed layout: a field it does not name (a time, a host), a bare number where a
size goes, a name that leaves the folder, an input named twice or out of order, another
statement or another manual file are each refused by its reader. What the assembler writes it
reads back equal.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from manual_helpers import FIXTURE, assemble

from physgate.build.manual.errors import ManualError
from physgate.build.manual.record import RECORD_FILE, load_record, render


@pytest.fixture
def written(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> Path:
    out = tmp_path / "out"
    assert assemble(FIXTURE, out, capsys) == (0, None)
    return out / RECORD_FILE


def test_what_the_assembler_writes_reads_back_equal(written: Path) -> None:
    assert render(load_record(written)) == written.read_bytes()


def _first_input(change: Callable[[dict[str, Any]], None]) -> Callable[[dict[str, Any]], None]:
    def apply(data: dict[str, Any]) -> None:
        change(data["inputs"][0])

    return apply


CHANGES: dict[str, Callable[[dict[str, Any]], None]] = {
    "a time of writing": lambda d: d.update(written_at="2026-11-30T12:00:00Z"),
    "a machine's name": lambda d: d["generator"].update(host="a-laptop"),
    "a bare number for a size": _first_input(lambda i: i.update(size=235)),
    "an absolute path": _first_input(lambda i: i.update(file="/tmp/closeouts/x.json")),
    "a path out of the folder": _first_input(lambda i: i.update(file="../x.json")),
    "a role the manual does not read": _first_input(lambda i: i.update(role="photo")),
    "a size in another unit": _first_input(lambda i: i["size"].update(unit="kB")),
    "a digest that is not sha256": _first_input(lambda i: i.update(sha256="abc")),
    "an input named twice": lambda d: d["inputs"].append(dict(d["inputs"][0])),
    "inputs out of name order": lambda d: d["inputs"].reverse(),
    "no input": lambda d: d.update(inputs=[]),
    "another statement": lambda d: d.update(statement="Validated by a build."),
    "another manual file": lambda d: d["manual"].update(file="other.md"),
    "another layout": lambda d: d.update(schema=2),
    "another generator": lambda d: d["generator"].update(name="a model"),
}


@pytest.mark.parametrize("change", sorted(CHANGES))
def test_the_reader_refuses_a_record_the_assembler_could_not_have_written(
    change: str, written: Path
) -> None:
    data = json.loads(written.read_text(encoding="utf-8"))
    CHANGES[change](data)
    written.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ManualError, match="not one this version writes"):
        load_record(written)


def test_the_reader_refuses_what_is_not_json(written: Path) -> None:
    written.write_bytes(b"\xff\xfe not json")
    with pytest.raises(ManualError, match="not one this version writes"):
        load_record(written)
