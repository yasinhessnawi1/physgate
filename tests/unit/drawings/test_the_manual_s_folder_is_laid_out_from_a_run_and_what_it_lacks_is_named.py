"""``physgate drawing run bundle``: the folder an assembly manual is assembled from, laid out.

From a finished run, read only: its event log, each current drawing's record, SVG and release
file, and every netlist among its merged modules' exports. From a person: the price sheet, the
quantities and, where there is one, a folder of close-outs, copied as given. No step of a run
writes a close-out and the manual is assembled without them, so a bundle with none named lacks
nothing for that: it says what the manual will print in their place, and makes none up. The
price sheet has no stand-in, so a bundle without it is not a pass. A stale drawing is left out
and said, and so is every part that has no drawing at all; a plan that lists no components, and
one with an electrical component and no netlist, are named too, since the manual refuses both.
A netlist whose name another module's has too is written with its module's name in front, and
said to be; one that has no name of its own then either is refused.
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
from physgate.build.manual import netlist as manual_netlist
from physgate.cli import main

NET = b"(export (version D) (nets))\n"
OTHER_NET = b"(export (version D) (nets ))\n"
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


def _module(run: FixtureRun, place: str, *names: str, data: bytes = NET) -> None:
    """One more module of the run, merged, with netlists of these names among its exports."""
    exports = run.integration.joinpath(*place.split("/")) / "exports"
    exports.mkdir(parents=True)
    for name in names:
        (exports / name).write_bytes(data)
    seq = len(run.lines) + 5
    subtask = f"s{seq}"
    run.lines += [planned(seq, subtask, "control", place), merged(seq + 1, subtask)]
    run.write_log()


def _second_netlist(run: FixtureRun, name: str) -> None:
    _module(run, "modules/second", name, data=OTHER_NET)


def _wiring(out: Path) -> dict[str, bytes]:
    return {path.name: path.read_bytes() for path in sorted((out / "wiring").iterdir())}


def _renamed(said: str) -> list[str]:
    return [one for one in said.splitlines() if one.startswith("renamed: ")]


def test_two_netlists_of_one_name_are_each_written_with_their_module_s_name_in_front_and_said(
    run: FixtureRun, capsys: pytest.CaptureFixture[str]
) -> None:
    _second_netlist(run, "board.net")
    (run.module / "exports" / "alone.net").write_bytes(NET)
    sheet, _, _ = _given(run.root)
    out = run.root / "manual-inputs"
    assert _bundle(run, out, "--sheet", str(sheet)) == EXIT_PASSES
    # The one whose name is its alone keeps it.
    assert _wiring(out) == {
        "alone.net": NET,
        "chassis--board.net": NET,
        "second--board.net": OTHER_NET,
    }
    assert _renamed(capsys.readouterr().out) == [
        "renamed: wiring/chassis--board.net: exports/board.net of the module modules/chassis",
        "renamed: wiring/second--board.net: exports/board.net of the module modules/second",
    ]


def test_no_netlist_is_said_to_be_renamed_where_each_has_a_name_of_its_own(
    run: FixtureRun, capsys: pytest.CaptureFixture[str]
) -> None:
    _second_netlist(run, "other.net")
    out = run.root / "manual-inputs"
    assert _bundle(run, out) == EXIT_FAILS
    assert _wiring(out) == {"board.net": NET, "other.net": OTHER_NET}
    assert _renamed(capsys.readouterr().out) == []


def test_two_netlists_whose_names_differ_only_in_case_are_both_renamed_where_the_disk_reads_one(
    run: FixtureRun, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(run_module, "_ignores_case", lambda _out: True)
    _second_netlist(run, "Board.net")
    out = run.root / "manual-inputs"
    assert _bundle(run, out) == EXIT_FAILS
    assert _wiring(out) == {"chassis--board.net": NET, "second--Board.net": OTHER_NET}
    assert _renamed(capsys.readouterr().out) == [
        "renamed: wiring/chassis--board.net: exports/board.net of the module modules/chassis",
        "renamed: wiring/second--Board.net: exports/Board.net of the module modules/second",
    ]


#: More modules, whether the disk reads two cases as one, and what the refusal says.
STILL_ONE: dict[str, tuple[list[tuple[str, str]], bool, list[str]]] = {
    "the modules' last names are one": (
        [("modules/left/drive", "main.net"), ("modules/right/drive", "main.net")],
        False,
        [
            "two modules of the run export a netlist named main.net: modules/left/drive and "
            "modules/right/drive",
            "drive--main.net",
        ],
    ),
    "the modules' last names are one but for their case": (
        [("modules/drive", "main.net"), ("modules/Drive2/DRIVE", "main.net")],
        True,
        ["main.net: modules/drive and modules/Drive2/DRIVE", "DRIVE--main.net"],
    ),
    "a third module's netlist has the new name already": (
        [("modules/second", "board.net"), ("modules/third", "chassis--board.net")],
        False,
        ["board.net of modules/chassis and chassis--board.net of modules/third"],
    ),
    "the new name is longer than the manual reads": (
        [("modules/one", "n" * 120 + ".net"), ("modules/a-long-name", "n" * 120 + ".net")],
        False,
        ["modules/one and modules/a-long-name", "no name the manual reads"],
    ),
    "the name holds what the manual reads no name with": (
        [("modules/one", "main board.net"), ("modules/two", "main board.net")],
        False,
        ["modules/two and modules/one", "no name the manual reads"],
    ),
    "the name is the ending alone": (
        [("modules/one", ".net"), ("modules/two", ".net")],
        False,
        ["modules/two and modules/one", "no name the manual reads"],
    ),
}


@pytest.mark.parametrize("case", STILL_ONE)
def test_netlists_whose_new_names_still_clash_or_are_not_plain_are_refused_with_nothing_written(
    case: str,
    run: FixtureRun,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    more, one_case, says = STILL_ONE[case]
    monkeypatch.setattr(run_module, "_ignores_case", lambda _out: one_case)
    for place, name in more:
        _module(run, place, name)
    out = run.root / "manual-inputs"
    assert _bundle(run, out) == EXIT_REFUSED
    said = json.loads(capsys.readouterr().err)["error"]
    assert "nothing was laid out" in said
    for one in says:
        assert one in said
    assert not out.exists()


def _closed_out(run: FixtureRun, *netlists: str) -> tuple[str, ...]:
    """The arguments that name a price sheet and a close-out which names these netlists."""
    sheet, _, closeouts = _given(run.root)
    told = {"component": DRIVER[0], "drawings": [], "netlists": list(netlists)}
    (closeouts / f"{DRIVER[0]}.json").write_text(json.dumps(told), encoding="utf-8")
    return "--sheet", str(sheet), "--closeouts", str(closeouts)


def test_a_close_out_that_gives_the_name_two_modules_share_is_named_and_the_bundle_is_no_pass(
    run: FixtureRun, capsys: pytest.CaptureFixture[str]
) -> None:
    _second_netlist(run, "board.net")
    assert _bundle(run, run.root / "manual-inputs", *_closed_out(run, "board")) == EXIT_FAILS
    said = capsys.readouterr().out.splitlines()
    assert [one for one in said if one.startswith("missing: ")] == [
        "missing: closeouts/electrical.motor_driver.json: names the netlist board, which more "
        "than one module exports: name chassis--board or second--board"
    ]


@pytest.mark.parametrize(
    ("place", "says"),
    [
        ("modules/Second", "name chassis--board; no close-out can name Second--board ("),
        ("modules/" + "s" * 58, f"name chassis--board; no close-out can name {'s' * 58}--board ("),
        ("modules/" + "s" * 57, f"name chassis--board or {'s' * 57}--board"),
    ],
)
def test_a_close_out_is_not_told_to_give_a_new_name_no_close_out_can(
    place: str, says: str, run: FixtureRun, capsys: pytest.CaptureFixture[str]
) -> None:
    _module(run, place, "board.net")
    assert _bundle(run, run.root / "manual-inputs", *_closed_out(run, "board")) == EXIT_FAILS
    [said] = [one for one in capsys.readouterr().out.splitlines() if one.startswith("missing: ")]
    assert f"which more than one module exports: {says}" in said


def test_a_close_out_is_told_no_name_where_no_close_out_can_give_either(
    run: FixtureRun, capsys: pytest.CaptureFixture[str]
) -> None:
    for place in ("modules/Left", "modules/Right"):
        _module(run, place, "main.net")
    assert _bundle(run, run.root / "manual-inputs", *_closed_out(run, "main")) == EXIT_FAILS
    [said] = [one for one in capsys.readouterr().out.splitlines() if one.startswith("missing: ")]
    assert "module exports: no close-out can name Left--main or Right--main (" in said


#: More modules with their netlists, more folders of the plan that merged nothing, and what the
#: command says the manual will take a netlist's name for.
MISREAD: dict[str, tuple[list[tuple[str, tuple[str, ...]]], list[str]]] = {
    "one module's own names look like two other modules'": (
        [
            ("modules/a", ("main.net",)),
            ("modules/b", ("other.net",)),
            ("modules/c", ("a--x.net", "b--x.net")),
        ],
        [
            "wiring/a--x.net is the netlist a--x of the module modules/c, and by its name the "
            "manual will say it is the netlist x of the module modules/a",
            "wiring/b--x.net is the netlist b--x of the module modules/c, and by its name the "
            "manual will say it is the netlist x of the module modules/b",
        ],
    ),
    "one of them is a folder that merged nothing": (
        [("modules/c", ("unmerged--x.net", "removed--x.net"))],
        [
            "wiring/removed--x.net is the netlist removed--x of the module modules/c, and by its "
            "name the manual will say it is the netlist x of the module modules/removed",
            "wiring/unmerged--x.net is the netlist unmerged--x of the module modules/c, and by its "
            "name the manual will say it is the netlist x of the module modules/unmerged",
        ],
    ),
    "a third name joins two that were renamed": (
        [("modules/c", ("board.net", "unmerged--board.net"))],
        [
            "wiring/unmerged--board.net is the netlist unmerged--board of the module modules/c, "
            "and by its name the manual will say it is the netlist board of the module "
            "modules/unmerged",
        ],
    ),
    "each name is read as it is": ([("modules/c", ("board.net", "a--x.net"))], []),
}


@pytest.mark.parametrize("case", MISREAD)
def test_a_name_the_manual_would_take_for_another_module_s_is_said_as_the_manual_reads_it(
    case: str, run: FixtureRun, capsys: pytest.CaptureFixture[str]
) -> None:
    more, says = MISREAD[case]
    seq = len(run.lines) + 5
    run.lines += [
        planned(seq, "u1", "control", "modules/unmerged"),
        planned(seq + 1, "u2", "control", "modules/removed"),
        {"seq": seq + 2, "kind": "subtask_removed", "subtask_id": "u2"},
    ]
    for place, names in more:
        _module(run, place, *names)
    sheet, _, _ = _given(run.root)
    out = run.root / "manual-inputs"
    # The folder is still one the manual takes, so it is said and is no lack.
    assert _bundle(run, out, "--sheet", str(sheet)) == EXIT_PASSES
    printed = capsys.readouterr().out.splitlines()
    assert sorted(one for one in printed if "by its name" in one) == [f"note: {s}" for s in says]
    # Held to the manual's own reading of the folder laid out, with every folder of the plan.
    directories = tuple(
        dict.fromkeys(one["module_dir"] for one in run.lines if one["kind"] == "subtask_planned")
    )
    assert {"modules/unmerged", "modules/removed"} < set(directories)
    whose = {
        one.split()[1].split("/")[1]: one.rpartition(" ")[2] for one in _renamed("\n".join(printed))
    }
    wrong = {
        name
        for name, one in manual_netlist.exported(list(_wiring(out)), directories).items()
        if whose.get(f"{name}.net:") not in one.modules
    }
    assert wrong == {one.split()[0].removeprefix("wiring/").removesuffix(".net") for one in says}


@pytest.mark.parametrize("named", [("chassis--board",), ("chassis--board", "second--board"), ()])
def test_a_close_out_that_gives_the_new_name_lacks_nothing(
    named: tuple[str, ...], run: FixtureRun, capsys: pytest.CaptureFixture[str]
) -> None:
    _second_netlist(run, "board.net")
    assert _bundle(run, run.root / "manual-inputs", *_closed_out(run, *named)) == EXIT_PASSES
    assert "missing: " not in capsys.readouterr().out


def test_a_close_out_may_name_the_one_netlist_that_has_the_shared_name_in_another_case_alone(
    run: FixtureRun, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    # On a disk that tells cases apart, board.net is one module's alone beside two Board.net.
    monkeypatch.setattr(run_module, "_ignores_case", lambda _out: False)
    _module(run, "modules/second", "Board.net")
    _module(run, "modules/third", "Board.net")
    out = run.root / "manual-inputs"
    assert _bundle(run, out, *_closed_out(run, "board")) == EXIT_PASSES
    assert "missing: " not in capsys.readouterr().out
    assert sorted(_wiring(out)) == ["board.net", "second--Board.net", "third--Board.net"]


def test_the_manual_maps_each_new_name_back_to_the_module_the_folder_s_command_took_it_from(
    run: FixtureRun, capsys: pytest.CaptureFixture[str]
) -> None:
    _module(run, "modules/second", "board.net")
    _module(run, "modules/deep/third-one", "board.net")
    out = run.root / "manual-inputs"
    assert _bundle(run, out) == EXIT_FAILS
    said = {
        one.split("/")[1].split(".net:")[0]: one.rpartition(" ")[2]
        for one in _renamed(capsys.readouterr().out)
    }
    directories = ("modules/chassis", "modules/second", "modules/deep/third-one")
    read = manual_netlist.exported(list(_wiring(out)), directories)
    assert {name: one.modules for name, one in read.items()} == {
        name: (module,) for name, module in said.items()
    }
    assert sorted(said.values()) == sorted(directories)
    assert {one.own for one in read.values()} == {"board"}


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
