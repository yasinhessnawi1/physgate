"""``physgate drawing run bundle``: the folder an assembly manual is assembled from, laid out.

From a finished run, read only: its event log, each current drawing's record, SVG and release
file, and every netlist among its merged modules' exports. From a person: the price sheet, the
quantities and, where there is one, a folder of close-outs, copied as given. No step of a run
writes a close-out and the manual is assembled without them, so a bundle with none named lacks
nothing for that: it says what the manual will print in their place, and makes none up. The
price sheet has no stand-in, so a bundle without it is not a pass. A stale drawing is left out
and said, and so is every part that has no drawing at all; a plan that lists no components, and
one with an electrical component and no netlist, are named too, since the manual refuses both.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from run_helpers import FixtureRun, merged, planned, tree_digests

from physgate.build.drawings import run as run_module
from physgate.build.drawings.check import EXIT_FAILS, EXIT_PASSES, EXIT_REFUSED
from physgate.build.drawings.stale import RunError
from physgate.build.manual import inputs as manual_inputs
from physgate.cli import main

NET = b"(export (version D) (nets))\n"
#: Two components of a plan, each its node and its domain.
PLATE = ("mechanical.chassis_plate", "mechanical")
DRIVER = ("electrical.motor_driver", "electrical")


@pytest.fixture
def run(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> FixtureRun:
    """The fixture run with its plate drawn and a netlist among its module's exports."""
    made = FixtureRun(tmp_path)
    made.lists_components(PLATE, DRIVER)
    (made.module / "exports" / "board.net").write_bytes(NET)
    assert main(made.argv()) == EXIT_PASSES
    capsys.readouterr()
    return made


def _bundle(run: FixtureRun, out: Path, *more: str) -> int:
    return main(["drawing", "run", "bundle", str(run.run), "--out", str(out), *more])


def _given(root: Path) -> tuple[Path, Path, Path]:
    sheet, quantities, closeouts = root / "sheet.json", root / "q.json", root / "closeouts"
    sheet.write_text('{"a": "price sheet"}\n', encoding="utf-8")
    quantities.write_text('{"quantities": {}}\n', encoding="utf-8")
    closeouts.mkdir()
    (closeouts / "mechanical.chassis_plate.json").write_text('{"drawings": ["plate"]}\n')
    return sheet, quantities, closeouts


def test_the_run_s_log_its_current_drawing_and_its_netlist_are_laid_out_by_their_bytes(
    run: FixtureRun, capsys: pytest.CaptureFixture[str]
) -> None:
    out = run.root / "manual-inputs"
    assert _bundle(run, out) == EXIT_FAILS
    capsys.readouterr()
    assert sorted(tree_digests(out)) == [
        "drawings/plate/plate.drawing.json",
        "drawings/plate/plate.svg",
        "events.jsonl",
        "wiring/board.net",
    ]
    folder = run.drawings / "plate"
    assert (out / "events.jsonl").read_bytes() == (run.run / "events.jsonl").read_bytes()
    assert (out / "wiring" / "board.net").read_bytes() == NET
    for name in ("plate.drawing.json", "plate.svg"):
        assert (out / "drawings" / "plate" / name).read_bytes() == (folder / name).read_bytes()
    # Copies, never second names of the run's files.
    assert (out / "events.jsonl").stat().st_nlink == 1
    assert (run.run / "events.jsonl").stat().st_nlink == 1


def test_what_the_manual_needs_and_the_run_does_not_hold_is_named_and_never_made_up(
    run: FixtureRun, capsys: pytest.CaptureFixture[str]
) -> None:
    out = run.root / "manual-inputs"
    assert _bundle(run, out) == EXIT_FAILS
    said = capsys.readouterr().out
    assert [one for one in said.splitlines() if one.startswith("missing:")] == [
        "missing: price_sheet.json: name the price sheet with --sheet"
    ]
    assert not (out / "closeouts").exists() and not (out / "price_sheet.json").exists()


def test_with_the_sheet_given_and_no_close_outs_named_nothing_is_missing_and_none_is_made_up(
    run: FixtureRun, capsys: pytest.CaptureFixture[str]
) -> None:
    sheet, _, _ = _given(run.root)
    out = run.root / "manual-inputs"
    assert _bundle(run, out, "--sheet", str(sheet)) == EXIT_PASSES
    said = capsys.readouterr().out
    assert "missing:" not in said
    assert (
        "note: no close-outs were named: the manual prints each component with no notes recorded"
        in said
    )
    assert sorted(tree_digests(out)) == [
        "drawings/plate/plate.drawing.json",
        "drawings/plate/plate.svg",
        "events.jsonl",
        "price_sheet.json",
        "wiring/board.net",
    ]


def test_the_places_laid_out_are_the_places_the_manual_reads() -> None:
    assert (manual_inputs.EVENTS, manual_inputs.SHEET, manual_inputs.QUANTITIES) == (
        "events.jsonl",
        "price_sheet.json",
        "quantities.json",
    )
    assert (manual_inputs.DRAWINGS, manual_inputs.WIRING, manual_inputs.CLOSEOUTS) == (
        "drawings",
        "wiring",
        "closeouts",
    )


def test_with_the_sheet_and_the_close_outs_given_nothing_is_missing(
    run: FixtureRun, capsys: pytest.CaptureFixture[str]
) -> None:
    sheet, quantities, closeouts = _given(run.root)
    out = run.root / "manual-inputs"
    given = ("--sheet", str(sheet), "--quantities", str(quantities), "--closeouts", str(closeouts))
    assert _bundle(run, out, *given) == EXIT_PASSES
    said = capsys.readouterr().out
    assert "missing:" not in said and "note:" not in said
    assert (out / "price_sheet.json").read_bytes() == sheet.read_bytes()
    assert (out / "quantities.json").read_bytes() == quantities.read_bytes()
    assert sorted(p.name for p in (out / "closeouts").iterdir()) == [
        "mechanical.chassis_plate.json"
    ]


def test_a_release_file_beside_a_current_drawing_goes_with_it(
    run: FixtureRun, capsys: pytest.CaptureFixture[str]
) -> None:
    release = run.drawings / "plate" / "plate.release.json"
    release.write_text(json.dumps({"drawing_sha256": run.record_sha256()}), encoding="utf-8")
    out = run.root / "manual-inputs"
    _bundle(run, out)
    capsys.readouterr()
    assert (out / "drawings" / "plate" / "plate.release.json").read_bytes() == release.read_bytes()


def test_a_stale_drawing_is_left_out_of_the_bundle_and_said(
    run: FixtureRun, capsys: pytest.CaptureFixture[str]
) -> None:
    run.longer_plate()
    out = run.root / "manual-inputs"
    assert _bundle(run, out) == EXIT_FAILS
    assert "missing: drawings/plate: left out, its drawing is stale" in capsys.readouterr().out
    assert not (out / "drawings").exists()


def test_the_bundle_only_reads_the_run(run: FixtureRun, capsys: pytest.CaptureFixture[str]) -> None:
    before = tree_digests(run.run)
    names = sorted(str(p.relative_to(run.run)) for p in run.run.rglob("*"))
    _bundle(run, run.root / "manual-inputs")
    capsys.readouterr()
    assert tree_digests(run.run) == before
    assert sorted(str(p.relative_to(run.run)) for p in run.run.rglob("*")) == names


@pytest.mark.parametrize("where", ["inside", "full", "link"])
def test_a_folder_inside_the_run_one_that_holds_something_and_a_link_are_refused(
    run: FixtureRun, capsys: pytest.CaptureFixture[str], where: str
) -> None:
    out = run.root / "manual-inputs"
    if where == "inside":
        out = run.run / "manual-inputs"
    elif where == "full":
        out.mkdir()
        (out / "kept.txt").write_text("a person's file\n", encoding="utf-8")
    else:
        (run.root / "victim").mkdir()
        out.symlink_to(run.root / "victim")
    before = tree_digests(run.root)
    assert _bundle(run, out) == EXIT_REFUSED
    said = json.loads(capsys.readouterr().err)["error"]
    wanted = {
        "inside": "inside the run's directory",
        "full": "not an empty folder",
        "link": "symbolic link",
    }
    assert wanted[where] in said
    assert tree_digests(run.root) == before


def test_a_netlist_that_is_a_link_is_refused_and_not_followed(
    run: FixtureRun, capsys: pytest.CaptureFixture[str]
) -> None:
    secret = run.root / "outside.txt"
    secret.write_text("not the run's\n", encoding="utf-8")
    (run.module / "exports" / "other.net").symlink_to(secret)
    assert _bundle(run, run.root / "manual-inputs") == EXIT_REFUSED
    assert "a netlist is a link or no file" in json.loads(capsys.readouterr().err)["error"]


def _missing(run: FixtureRun, capsys: pytest.CaptureFixture[str]) -> tuple[int, list[str]]:
    """The bundle's status with a price sheet given, and what it says is missing."""
    sheet, _, _ = _given(run.root)
    capsys.readouterr()
    status = _bundle(run, run.root / "manual-inputs", "--sheet", str(sheet))
    said = capsys.readouterr().out.splitlines()
    return status, [one.removeprefix("missing: ") for one in said if one.startswith("missing: ")]


def test_a_part_with_no_record_is_named_with_its_file_and_the_bundle_is_no_pass(
    run: FixtureRun, capsys: pytest.CaptureFixture[str]
) -> None:
    (run.module / "exports" / "motor_bracket.step").write_bytes(b"a part with a blend\n")
    status, missing = _missing(run, capsys)
    assert status == EXIT_FAILS
    [only] = missing
    assert only.startswith("drawings: no drawing of modules/chassis/exports/motor_bracket.step: ")
    assert "no part's record names this STEP file" in only


def test_a_part_whose_record_cannot_be_read_and_one_held_twice_are_each_named(
    run: FixtureRun, capsys: pytest.CaptureFixture[str]
) -> None:
    (run.module / "lever.result.json").write_text("{", encoding="utf-8")
    second = run.integration / "modules" / "second"
    run.part("plate", "sha256:" + "4" * 64, module=second)
    run.lines += [planned(9, "s2", "mechanical", "modules/second"), merged(10, "s2")]
    run.write_log()
    status, missing = _missing(run, capsys)
    assert status == EXIT_FAILS
    assert (
        "drawings: no drawing of modules/chassis/lever.result.json: the result file is not JSON"
        in missing
    )  # noqa: E501 - one line of the output
    for module in ("modules/chassis", "modules/second"):
        assert any(
            one.startswith(f"drawings: no drawing of {module}/plate.result.json: two modules")
            for one in missing
        ), missing


def test_an_electrical_component_and_no_netlist_is_named_and_the_bundle_is_no_pass(
    run: FixtureRun, capsys: pytest.CaptureFixture[str]
) -> None:
    (run.module / "exports" / "board.net").unlink()
    status, missing = _missing(run, capsys)
    assert (status, missing) == (
        EXIT_FAILS,
        [
            "wiring: the plan has electrical components (electrical.motor_driver) and no merged "
            "module exports a netlist"
        ],
    )


def test_a_plan_with_no_electrical_component_needs_no_netlist(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    made = FixtureRun(tmp_path)
    made.lists_components(PLATE)
    assert main(made.argv()) == EXIT_PASSES
    assert _missing(made, capsys) == (EXIT_PASSES, [])


def test_a_run_that_lists_no_components_is_said_to_and_the_bundle_is_no_pass(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    made = FixtureRun(tmp_path)
    assert main(made.argv()) == EXIT_PASSES
    status, missing = _missing(made, capsys)
    assert status == EXIT_FAILS
    [only] = missing
    assert only == (
        "events.jsonl: the run's log lists no components (the run did not ask which parts a "
        "person has, or has no decomposition yet), and the manual is assembled per component"
    )


def test_two_netlists_of_one_name_are_refused_by_both_modules_before_anything_is_written(
    run: FixtureRun, capsys: pytest.CaptureFixture[str]
) -> None:
    second = run.integration / "modules" / "second" / "exports"
    second.mkdir(parents=True)
    (second / "board.net").write_bytes(NET)
    run.lines += [planned(9, "s2", "control", "modules/second"), merged(10, "s2")]
    run.write_log()
    out = run.root / "manual-inputs"
    assert _bundle(run, out) == EXIT_REFUSED
    said = json.loads(capsys.readouterr().err)["error"]
    assert "two modules of the run export a netlist named board.net" in said
    assert "modules/chassis and modules/second" in said
    assert not out.exists()


def _second_netlist(run: FixtureRun, name: str) -> None:
    """A second module of the run, merged, with one netlist of this name among its exports."""
    second = run.integration / "modules" / "second" / "exports"
    second.mkdir(parents=True)
    (second / name).write_bytes(NET)
    run.lines += [planned(9, "s2", "control", "modules/second"), merged(10, "s2")]
    run.write_log()


def test_two_netlists_whose_names_differ_only_in_case_are_refused_whole_where_the_disk_reads_one(
    run: FixtureRun, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(run_module, "_ignores_case", lambda _out: True)
    _second_netlist(run, "Board.net")
    out = run.root / "manual-inputs"
    assert _bundle(run, out) == EXIT_REFUSED
    said = json.loads(capsys.readouterr().err)["error"]
    assert "differ only in letter case" in said
    assert "board.net of modules/chassis and Board.net of modules/second" in said
    assert not out.exists()


def test_two_netlists_whose_names_differ_only_in_case_are_both_kept_where_the_disk_holds_both(
    run: FixtureRun, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(run_module, "_ignores_case", lambda _out: False)
    _second_netlist(run, "Board.net")
    modules = ("modules/chassis", "modules/second")
    refusal, found = None, {}
    try:
        found = run_module._netlists(run.run, modules, run.root / "manual-inputs")
    except RunError as exc:
        refusal = str(exc)
    assert refusal is None
    assert sorted(found) == ["Board.net", "board.net"]


@pytest.mark.parametrize("inside", ["Folder", "Folder/new/deeper", "Folder/12/new"])
def test_whether_a_disk_reads_two_cases_as_one_name_is_asked_of_the_disk_and_writes_nothing(
    inside: str, tmp_path: Path
) -> None:
    (tmp_path / "Folder" / "12").mkdir(parents=True)
    reads_one = (tmp_path / "fOLDER").exists()
    before = sorted(tmp_path.rglob("*"))
    assert run_module._ignores_case(tmp_path / inside) is reads_one
    assert sorted(tmp_path.rglob("*")) == before


def test_another_folder_named_in_the_other_case_does_not_make_a_disk_one_that_ignores_case(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Both names are there on a disk that tells them apart; on one that does not, the answer
    # that they are two places is given here in the disk's stead.
    for name in ("Folder", "fOLDER"):
        (tmp_path / name).mkdir(exist_ok=True)
    monkeypatch.setattr(Path, "samefile", lambda _one, _other: False)
    assert run_module._ignores_case(tmp_path / "Folder") is False
