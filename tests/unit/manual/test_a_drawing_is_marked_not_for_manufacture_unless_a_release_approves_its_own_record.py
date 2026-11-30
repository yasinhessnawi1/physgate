"""A drawing is marked not for manufacture unless a release approves its own record.

The release record beside a drawing names the sha256 of the drawing record's bytes it releases,
the queue item and the decision. Only an approve of exactly this record's bytes releases it; no
release, a reject and a release of another version each leave it marked, with the reason.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest
from manual_helpers import copy_fixture, manual_of, section

from physgate.build.manual.record import load_record
from physgate.build.manual.release_state import NOT_RELEASED

RECORD = "drawings/plate/plate.drawing.json"
RELEASE = "drawings/plate/plate.release.json"


def _release(folder: Path, decision: str, sha256: str | None = None, **more: str) -> None:
    named = sha256 or hashlib.sha256((folder / RECORD).read_bytes()).hexdigest()
    data = {"drawing_sha256": named, "item": "run-1-drawing-plate", "decision": decision, **more}
    (folder / RELEASE).write_text(json.dumps(data), encoding="utf-8")


def _drawings(folder: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> str:
    return section(manual_of(folder, tmp_path / "out", capsys), "## Drawings")


def test_a_drawing_with_no_release_is_marked_not_released(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    drawings = _drawings(copy_fixture(tmp_path / "in"), tmp_path, capsys)
    assert f"- release: **{NOT_RELEASED}** (no release record is beside the drawing)" in drawings


def test_an_approve_of_the_drawing_s_own_record_releases_it_and_is_an_input(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = copy_fixture(tmp_path / "in")
    # A field the release command's writer adds is no concern of the manual's.
    _release(folder, "approve", decided_by="the operator")
    drawings = _drawings(folder, tmp_path, capsys)
    line = "- release: released (released by an approve on item run-1-drawing-plate)"
    assert line in drawings
    assert NOT_RELEASED not in drawings.split("### Drawing plate", 1)[1]
    roles = {one.file: one.role for one in load_record(tmp_path / "out/manual.inputs.json").inputs}
    assert roles[RELEASE] == "drawing release"


def test_a_reject_leaves_the_drawing_marked(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = copy_fixture(tmp_path / "in")
    _release(folder, "reject")
    drawings = _drawings(folder, tmp_path, capsys)
    assert f"**{NOT_RELEASED}** (item run-1-drawing-plate rejected it)" in drawings


def test_an_approve_of_another_version_of_the_record_leaves_the_drawing_marked(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = copy_fixture(tmp_path / "in")
    _release(folder, "approve", sha256="0" * 64)
    drawings = _drawings(folder, tmp_path, capsys)
    assert f"**{NOT_RELEASED}** (its release names another version of the drawing)" in drawings
