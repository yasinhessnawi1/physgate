"""A set of alternatives is no run: the run list does not find it, and no register reads it.

The operator UI lists a run by the run configuration in its directory, and so does the evidence
screen; the exposure register reads a directory as a run's, a raw trial's or a decomposition's by
three record names. A set's folder holds none of them anywhere, at any depth, and nothing a
decomposition leaves at a fresh run directory's top, so given as a run root or lying beneath one
it is passed over. A real run directory beside it is still found: the row is not vacuous.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from concepts_rig import FIRST, SECOND, made, stream

from physgate.concepts.record import ALTERNATIVES_DIR, RECORD_NAME
from physgate.orchestrator.decompose import DECOMPOSITION_LEFTOVERS, REGISTER_RECORDS
from physgate.ui.paths import Allowlist
from physgate.ui.readers import RUN_CONFIG
from physgate.ui.routes import run_directories


def _listed(*roots: Path) -> list[str]:
    allowlist = Allowlist.build([str(r) for r in roots], held_out=[], answer_keys=[], harness=None)
    return [name for _, name, _ in run_directories(allowlist)]


def test_the_run_list_finds_no_set_as_a_root_or_beneath_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "runs"
    root.mkdir()
    _, _, request = made(root, monkeypatch, stream(FIRST), stream(SECOND))
    run = root / "a-run"
    run.mkdir()
    (run / RUN_CONFIG).write_text("{}\n")
    assert (request.folder / RECORD_NAME).is_file()
    assert _listed(root) == ["a-run"], "the set was listed as a run, or the run was not found"
    assert _listed(request.folder) == []
    assert _listed(request.folder / ALTERNATIVES_DIR) == []


def test_a_set_s_folder_holds_no_record_a_register_reads_at_any_depth(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, _, request = made(tmp_path, monkeypatch, stream(FIRST), stream(None))
    names = {path.name for path in request.folder.rglob("*")}
    assert RUN_CONFIG == "run.json" and RUN_CONFIG in REGISTER_RECORDS
    assert names.isdisjoint(REGISTER_RECORDS), sorted(names & REGISTER_RECORDS)
    top = {path.name for path in request.folder.iterdir()}
    assert top == {RECORD_NAME, ALTERNATIVES_DIR}
    assert top.isdisjoint(DECOMPOSITION_LEFTOVERS)
    assert RECORD_NAME not in REGISTER_RECORDS and ALTERNATIVES_DIR not in DECOMPOSITION_LEFTOVERS
