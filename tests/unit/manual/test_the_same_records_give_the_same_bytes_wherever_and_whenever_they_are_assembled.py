"""The same records give the same bytes, wherever and whenever they are assembled.

The manual and its record carry no time, no absolute path and no machine's name, and every
listing in them is in a fixed order: assembled a second time, from a copy of the folder at
another path with other file times, both files are byte for byte the same.
"""

from __future__ import annotations

import json
import os
import platform
from pathlib import Path

import pytest
from manual_helpers import FIXTURE, assemble, copy_fixture


def _assembled(folder: Path, out: Path, capsys: pytest.CaptureFixture[str]) -> dict[str, bytes]:
    assert assemble(folder, out, capsys) == (0, None)
    return {p.name: p.read_bytes() for p in sorted(out.iterdir())}


def test_a_second_assembly_from_a_copy_elsewhere_gives_the_same_bytes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    first = _assembled(FIXTURE, tmp_path / "first", capsys)
    copy = copy_fixture(tmp_path / "some" / "other" / "place")
    for path in sorted(copy.rglob("*")):
        os.utime(path, (1_000_000_000, 1_000_000_000))
    second = _assembled(copy, tmp_path / "second", capsys)
    assert list(first) == ["manual.inputs.json", "manual.md"]
    assert second == first


def test_neither_file_names_a_path_a_machine_or_a_time_of_its_own(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    copy = copy_fixture(tmp_path / "in")
    files = _assembled(copy, tmp_path / "out", capsys)
    for name, data in files.items():
        written = data.decode("utf-8")
        for own in filter(None, (str(tmp_path), str(Path.home()), str(FIXTURE), platform.node())):
            assert own not in written, (name, own)
    record = json.loads(files["manual.inputs.json"])
    assert set(record) == {
        "generator",
        "inputs",
        "kind",
        "manual",
        "queue",
        "schema",
        "statement",
    }
    assert record["queue"] is None
    assert all(set(one) == {"file", "role", "sha256", "size"} for one in record["inputs"])
    assert [one["file"] for one in record["inputs"]] == sorted(o["file"] for o in record["inputs"])
