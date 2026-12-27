"""A dimension of a run's part is changed: the next scan says stale, and the drawing is made again.

The injected change of ARCH-111. The chassis fixture's plate, in a finished run's merged module,
is drawn; its length is then changed, so its record holds another geometry hash. One scan later
(``physgate drawing run stale``) the drawing reads STALE and the line names both hashes. Made
again (``physgate drawing run``), the drawing has a new record of the new hash and other bytes;
the older drawing is moved aside whole, with the release file that lay beside it, and is not
patched: no folder ever holds files of two makings. A release is of a record's bytes, so the
file that named the older record is not beside the new one.

The scan only reads, unless ``--mark`` is given, which puts the part's current record beside a
stale drawing and writes nothing else.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import pytest
from drawing_helpers import PLATE_HASH
from run_helpers import LONGER_HASH, MODULE, FixtureRun, merged, planned, tree_digests

from physgate.build.drawings import run as run_module
from physgate.build.drawings.check import EXIT_FAILS, EXIT_PASSES, EXIT_REFUSED, EXIT_STALE
from physgate.cli import main

pytestmark = pytest.mark.injected


@pytest.fixture
def run(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> FixtureRun:
    """The fixture run with its plate drawn once."""
    made = FixtureRun(tmp_path)
    assert main(made.argv()) == EXIT_PASSES
    capsys.readouterr()
    return made


def _scan(run: FixtureRun, capsys: pytest.CaptureFixture[str], *more: str) -> tuple[int, Any]:
    capsys.readouterr()
    status = main(["drawing", "run", "stale", str(run.run), "--json", *more])
    return status, json.loads(capsys.readouterr().out)


def _release(run: FixtureRun) -> Path:
    """A release file beside the plate's drawing, naming the record's bytes as they are now."""
    path = run.drawings / "plate" / "plate.release.json"
    claim = {
        "drawing_sha256": run.record_sha256(),
        "item": "run-1-DRAWING-plate",
        "decision": "approve",
    }
    path.write_text(json.dumps(claim) + "\n", encoding="utf-8")
    return path


# --- the injected change ----------------------------------------------------------------------


def test_a_fresh_drawing_reads_current(run: FixtureRun, capsys: pytest.CaptureFixture[str]) -> None:
    status, told = _scan(run, capsys)
    assert status == EXIT_PASSES
    [row] = told["parts"]
    assert (row["part"], row["state"]) == ("plate", "current")
    assert row["drawn_from"] == row["now"] == PLATE_HASH
    assert row["record_sha256"] == run.record_sha256()


def test_one_scan_after_a_dimension_changes_the_drawing_reads_stale_and_both_hashes_are_named(
    run: FixtureRun, capsys: pytest.CaptureFixture[str]
) -> None:
    run.longer_plate()
    status, told = _scan(run, capsys)
    assert status == EXIT_STALE
    [row] = told["parts"]
    assert row["state"] == "stale"
    assert (row["drawn_from"], row["now"]) == (PLATE_HASH, LONGER_HASH)
    assert PLATE_HASH in row["message"] and LONGER_HASH in row["message"]
    assert {c["check"]: c["verdict"] for c in row["checks"]}["part"] == "stale"
    # As a person reads it.
    assert main(["drawing", "run", "stale", str(run.run)]) == EXIT_STALE
    said = capsys.readouterr().out
    line = next(ln for ln in said.splitlines() if ln.startswith("plate"))
    assert "STALE" in line and PLATE_HASH in line and LONGER_HASH in line


def test_the_drawing_made_again_has_a_new_hash_and_new_bytes_and_reads_current(
    run: FixtureRun, capsys: pytest.CaptureFixture[str]
) -> None:
    older = run.record_sha256()
    run.longer_plate()
    assert main(run.argv()) == EXIT_PASSES
    assert "plate: made again, from " + LONGER_HASH in capsys.readouterr().out
    assert run.record()["geometry_hash"] == LONGER_HASH
    assert run.record()["overall"]["length_x"] == {"value": 120.0, "unit": "mm"}
    assert run.record_sha256() != older
    status, told = _scan(run, capsys)
    assert status == EXIT_PASSES
    assert told["parts"][0]["state"] == "current" and told["older_drawings_kept"] == 1
    [made] = run.index()["drawings"]
    assert (made["geometry_hash"], made["record"]["sha256"]) == (LONGER_HASH, run.record_sha256())


def test_the_older_drawing_is_kept_whole_and_unchanged_and_no_folder_mixes_two_makings(
    run: FixtureRun, capsys: pytest.CaptureFixture[str]
) -> None:
    older = tree_digests(run.drawings / "plate")
    older_record = run.record_sha256()
    run.longer_plate()
    assert main(run.argv()) == EXIT_PASSES
    capsys.readouterr()
    kept = run.drawings / "_superseded" / f"plate.{older_record[:16]}"
    assert tree_digests(kept) == older
    newer = tree_digests(run.drawings / "plate")
    assert sorted(newer) == sorted(older)
    # Every file of the drawing differs from the older one's: none was carried over.
    for name in ("plate.drawing.json", "plate.projection.json", "plate.svg", "plate.result.json"):
        assert newer[name] != older[name], name
    assert run.index()["superseded"] == [
        {
            "part": "plate",
            "folder": f"_superseded/plate.{older_record[:16]}",
            "record_sha256": older_record,
            "geometry_hash": PLATE_HASH,
        }
    ]


def test_a_release_of_the_older_record_is_not_beside_the_drawing_made_again(
    run: FixtureRun, capsys: pytest.CaptureFixture[str]
) -> None:
    release = _release(run)
    claimed = release.read_bytes()
    older_record = run.record_sha256()
    _, told = _scan(run, capsys)
    assert told["parts"][0]["release_file"] is True
    run.longer_plate()
    assert main(run.argv()) == EXIT_PASSES
    # The release names bytes that are no longer the drawing's record, and it went with them.
    assert not release.exists()
    kept = run.drawings / "_superseded" / f"plate.{older_record[:16]}"
    assert (kept / "plate.release.json").read_bytes() == claimed
    kept_record = hashlib.sha256((kept / "plate.drawing.json").read_bytes()).hexdigest()
    assert json.loads(claimed)["drawing_sha256"] == kept_record != run.record_sha256()
    _, told = _scan(run, capsys)
    assert told["parts"][0]["release_file"] is False
    assert told["parts"][0]["record_sha256"] == run.record_sha256()


def test_a_release_stays_beside_a_drawing_that_made_again_is_the_same_bytes(
    run: FixtureRun, capsys: pytest.CaptureFixture[str]
) -> None:
    release = _release(run)
    assert main(run.argv()) == EXIT_PASSES
    assert "plate: unchanged" in capsys.readouterr().out
    assert release.is_file() and not (run.drawings / "_superseded").exists()


def test_a_drawing_superseded_twice_with_the_same_record_keeps_both_older_folders(
    run: FixtureRun, capsys: pytest.CaptureFixture[str]
) -> None:
    first = run.record_sha256()
    for change in (run.longer_plate, run.plate, run.longer_plate):
        change()
        assert main(run.argv()) == EXIT_PASSES
    capsys.readouterr()
    names = sorted(p.name for p in (run.drawings / "_superseded").iterdir())
    assert f"plate.{first[:16]}" in names and f"plate.{first[:16]}-2" in names
    assert len(names) == 3


# --- a making that fails or is cut leaves the older drawing as it was -------------------------


def test_a_part_that_cannot_be_drawn_again_keeps_its_older_drawing_untouched_and_stale(
    run: FixtureRun, capsys: pytest.CaptureFixture[str]
) -> None:
    before = tree_digests(run.drawings / "plate")
    run.longer_plate()
    (run.module / "exports" / "plate.step").write_bytes(b"not the bytes the record names\n")
    assert main(run.argv()) == EXIT_FAILS
    capsys.readouterr()
    assert tree_digests(run.drawings / "plate") == before
    assert sorted(p.name for p in run.drawings.iterdir()) == ["drawings.json", "plate"]
    index = run.index()
    assert [left["part"] for left in index["not_drawn"]] == ["plate"]
    assert {c["check"]: c["verdict"] for c in index["drawings"][0]["checks"]}["part"] == "stale"
    status, _ = _scan(run, capsys)
    assert status == EXIT_STALE


def test_a_folder_left_by_a_making_that_was_cut_is_removed_by_the_next(
    run: FixtureRun, capsys: pytest.CaptureFixture[str]
) -> None:
    cut = run.drawings / (".plate.new-" + "0" * 16)
    cut.mkdir()
    (cut / "plate.svg").write_text("half a drawing", encoding="utf-8")
    other = run.drawings / ".notes"
    other.mkdir()
    assert main(run.argv()) == EXIT_PASSES
    capsys.readouterr()
    assert not cut.exists() and other.is_dir()


def test_a_part_s_record_that_changes_while_its_drawing_is_made_leaves_nothing_of_that_drawing(
    run: FixtureRun, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    before = tree_digests(run.drawings / "plate")
    make = run_module._make

    def changed_meanwhile(part_record: Path, out: Path, tree: Path) -> str | None:
        refused = make(part_record, out, tree)
        run.part("plate", "sha256:" + "3" * 64, length_mm=130.0)
        return refused

    run.longer_plate()
    monkeypatch.setattr(run_module, "_make", changed_meanwhile)
    assert main(run.argv()) == EXIT_FAILS
    capsys.readouterr()
    assert tree_digests(run.drawings / "plate") == before
    assert "changed while its drawing was made" in run.index()["not_drawn"][0]["reason"]
    assert [p.name for p in run.drawings.iterdir() if p.name.startswith(".")] == []


# --- every state the scan gives ---------------------------------------------------------------


def test_a_part_with_no_drawing_a_drawing_with_no_part_and_an_unreadable_one_are_each_said(
    run: FixtureRun, capsys: pytest.CaptureFixture[str]
) -> None:
    run.part("bracket", "sha256:" + "4" * 64)
    gone = run.drawings / "lever"
    gone.mkdir()
    (gone / "lever.drawing.json").write_bytes(
        (run.drawings / "plate" / "plate.drawing.json").read_bytes().replace(b'"plate"', b'"lever"')
    )
    broken = run.drawings / "wheel"
    broken.mkdir()
    (broken / "wheel.drawing.json").write_text("{", encoding="utf-8")
    status, told = _scan(run, capsys)
    assert status == EXIT_FAILS
    assert {row["part"]: row["state"] for row in told["parts"]} == {
        "bracket": "not drawn",
        "lever": "no part",
        "plate": "current",
        "wheel": "unreadable",
    }


def test_a_current_drawing_whose_svg_was_edited_is_not_stale_and_is_not_a_pass(
    run: FixtureRun, capsys: pytest.CaptureFixture[str]
) -> None:
    svg = run.drawings / "plate" / "plate.svg"
    svg.write_text(svg.read_text(encoding="utf-8").replace("110.0", "111.0"), encoding="utf-8")
    status, told = _scan(run, capsys)
    assert status == EXIT_FAILS
    [row] = told["parts"]
    assert row["state"] == "current" and "it fails: file" in row["message"]


def test_what_of_the_run_cannot_be_drawn_is_said_by_the_scan_too(
    run: FixtureRun, capsys: pytest.CaptureFixture[str]
) -> None:
    (run.module / "exports" / "filleted.step").write_bytes(b"ISO-10303-21; a blend\n")
    status, told = _scan(run, capsys)
    assert status == EXIT_FAILS
    assert [(n["module"], n["file"]) for n in told["cannot_be_drawn"]] == [
        (MODULE, "exports/filleted.step")
    ]


def test_the_scan_says_when_the_run_s_log_has_grown_since_the_drawings_were_made(
    run: FixtureRun, capsys: pytest.CaptureFixture[str]
) -> None:
    _, told = _scan(run, capsys)
    assert told["log"] is None
    run.lines.append(merged(3, "s1"))
    run.write_log()
    _, told = _scan(run, capsys)
    # Said in words: a scan that said nothing of the grown log would leave the field empty.
    assert isinstance(told["log"], str), told["log"]
    assert "the run went on" in told["log"]


# --- the scan reads, and --mark writes one file -----------------------------------------------


def test_the_scan_writes_nothing(run: FixtureRun, capsys: pytest.CaptureFixture[str]) -> None:
    run.longer_plate()
    before = tree_digests(run.run)
    names = sorted(str(p.relative_to(run.run)) for p in run.run.rglob("*"))
    assert _scan(run, capsys)[0] == EXIT_STALE
    assert main(["drawing", "run", "stale", str(run.run)]) == EXIT_STALE
    capsys.readouterr()
    assert tree_digests(run.run) == before
    assert sorted(str(p.relative_to(run.run)) for p in run.run.rglob("*")) == names


def test_mark_puts_the_part_s_current_record_beside_a_stale_drawing_and_writes_nothing_else(
    run: FixtureRun, capsys: pytest.CaptureFixture[str]
) -> None:
    current = run.longer_plate().read_bytes()
    before = tree_digests(run.run)
    status, told = _scan(run, capsys, "--mark")
    assert status == EXIT_STALE and told["marked"] == ["plate"]
    after = tree_digests(run.run)
    changed = sorted(name for name in after if after[name] != before.get(name))
    assert changed == ["drawings/plate/plate.result.json"] and sorted(after) == sorted(before)
    assert (run.drawings / "plate" / "plate.result.json").read_bytes() == current


def test_mark_writes_nothing_beside_a_current_drawing(
    run: FixtureRun, capsys: pytest.CaptureFixture[str]
) -> None:
    before = tree_digests(run.run)
    status, told = _scan(run, capsys, "--mark")
    assert status == EXIT_PASSES and told["marked"] == []
    assert tree_digests(run.run) == before


# --- refusals, and the words ------------------------------------------------------------------


def test_a_drawings_folder_that_is_a_link_is_not_scanned(
    run: FixtureRun, capsys: pytest.CaptureFixture[str]
) -> None:
    real = run.root / "moved"
    run.drawings.rename(real)
    run.drawings.symlink_to(real)
    assert main(["drawing", "run", "stale", str(run.run)]) == EXIT_REFUSED
    assert "is a link" in json.loads(capsys.readouterr().err)["error"]


def test_a_run_with_no_part_and_no_drawing_is_not_a_pass(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    empty = FixtureRun(tmp_path)
    (empty.module / "plate.result.json").unlink()
    (empty.module / "exports" / "plate.step").unlink()
    status, told = _scan(empty, capsys)
    assert status == EXIT_FAILS and told["parts"] == []


def test_the_scan_s_help_says_which_hash_is_the_part_s_and_that_a_release_does_not_carry_over(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit) as stopped:
        main(["drawing", "run", "stale", "--help"])
    assert stopped.value.code == 0
    said = " ".join(capsys.readouterr().out.split())
    for words in (
        "its line names both hashes",
        "Reads only, runs nothing and needs no kernel, unless --mark is given",
        "never patched",
        "an approval of the older record is none of it",
        "a graph node's geometry_hash is not read",
    ):
        assert words in said, words


def test_a_drawing_of_a_name_two_modules_hold_is_said_to_be_of_both_and_not_of_none(
    run: FixtureRun, capsys: pytest.CaptureFixture[str]
) -> None:
    run.part("plate", "sha256:" + "4" * 64, module=run.integration / "modules" / "second")
    run.lines += [planned(9, "s2", "mechanical", "modules/second"), merged(10, "s2")]
    run.write_log()
    status, told = _scan(run, capsys)
    assert status == EXIT_FAILS
    [row] = [row for row in told["parts"] if row["part"] == "plate"]
    assert row["state"] == "no part"
    assert "no merged module" not in row["message"]
    assert "modules/chassis/plate.result.json, modules/second/plate.result.json" in row["message"]
    assert "two modules of the run hold a part of this name" in row["message"]


def test_a_drawing_whose_part_is_gone_is_still_said_to_be_of_no_module(
    run: FixtureRun, capsys: pytest.CaptureFixture[str]
) -> None:
    (run.module / "plate.result.json").unlink()
    _, told = _scan(run, capsys)
    [row] = [row for row in told["parts"] if row["part"] == "plate"]
    assert row["state"] == "no part"
    assert "no merged module of the run holds a part of this name now" in row["message"]
