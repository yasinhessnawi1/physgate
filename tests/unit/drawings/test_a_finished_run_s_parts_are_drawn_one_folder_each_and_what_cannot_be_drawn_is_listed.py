"""``physgate drawing run``: every part of a finished run is drawn, into one folder each.

The run is the chassis fixture's module placed as a run holds a merged module (no run has
produced a part yet), and the kernel is a stand-in that prints the committed plate's projection.
Each drawing is made by the package's own ``drawing make``; the index beside the folders says
what this version could not put on the drawing and lists what could not be drawn, with the
reason, while the other parts are still drawn. Nothing of the run but its drawings folder is
written, a run a command is driving is refused, and so is a folder for the drawings anywhere
else inside the run.
"""

from __future__ import annotations

import errno
import fcntl
import importlib.util
import json
import os
from pathlib import Path

import pytest
from drawing_helpers import LAYOUT_2, PLATE_HASH
from run_helpers import MODULE, FixtureRun, merged, planned, tree_digests

from physgate.build.drawings.check import EXIT_FAILS, EXIT_PASSES, EXIT_REFUSED
from physgate.build.drawings.run import driven
from physgate.cli import main

FILES = [
    "plate.drawing.json",
    "plate.features.json",
    "plate.pmi.step",
    "plate.projection.json",
    "plate.result.json",
    "plate.svg",
]
OTHER_HASH = "sha256:" + "2" * 64


@pytest.fixture
def run(tmp_path: Path) -> FixtureRun:
    return FixtureRun(tmp_path)


def _refusal(capsys: pytest.CaptureFixture[str]) -> str:
    out, err = capsys.readouterr()
    assert "Traceback" not in out + err
    error = json.loads(err.strip().splitlines()[-1])["error"]
    assert isinstance(error, str)
    return error


def _reasons(run: FixtureRun) -> dict[str, str]:
    return {
        str(left["file"] or left["module"]): left["reason"] for left in run.index()["not_drawn"]
    }


# --- what is made, and where ------------------------------------------------------------------


def test_the_part_s_drawing_is_made_whole_in_a_folder_named_for_the_part(
    run: FixtureRun, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(run.argv()) == EXIT_PASSES
    folder = run.drawings / "plate"
    assert sorted(p.name for p in folder.iterdir()) == FILES
    assert sorted(p.name for p in run.drawings.iterdir()) == ["drawings.json", "plate"]
    # The drawing is the one ``drawing make`` composes from that projection.
    assert (folder / "plate.svg").read_bytes() == (LAYOUT_2 / "plate.svg").read_bytes()
    # The part's record beside it is the module's, byte for byte.
    assert (folder / "plate.result.json").read_bytes() == (
        run.module / "plate.result.json"
    ).read_bytes()
    assert not folder.is_symlink() and not run.drawings.is_symlink()
    assert "plate: made, from " + PLATE_HASH in capsys.readouterr().out


def test_the_index_names_the_record_s_bytes_the_part_s_record_and_every_check(
    run: FixtureRun, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(run.argv()) == EXIT_PASSES
    capsys.readouterr()
    index = run.index()
    assert (index["schema"], index["kind"], index["run_id"]) == (1, "run_drawings", "run-1")
    log = (run.run / "events.jsonl").read_bytes()
    assert index["log"]["size"] == {"value": len(log), "unit": "byte"}
    [made] = index["drawings"]
    assert (made["part"], made["module"], made["folder"]) == ("plate", MODULE, "plate")
    assert made["geometry_hash"] == PLATE_HASH
    assert made["record"]["sha256"] == run.record_sha256()
    assert made["part_record"]["file"] == f"{MODULE}/plate.result.json"
    assert made["fits_declared"]["file"] == f"{MODULE}/plate.fits.json"
    assert [(c["check"], c["verdict"]) for c in made["checks"]] == [
        ("part", "passes"),
        ("file", "passes"),
        ("views", "passes"),
        ("title block", "passes"),
        ("dimensions", "passes"),
        ("datum", "passes"),
        ("holes", "passes"),
        ("fits", "passes"),
        ("pmi", "passes"),
    ]
    assert index["not_drawn"] == [] and index["superseded"] == []
    # No path of the machine and no time: made twice, the index's bytes are the same.
    text = (run.drawings / "drawings.json").read_text(encoding="utf-8")
    assert str(run.root) not in text


def test_the_index_says_plainly_what_this_version_could_not_put_on_the_drawing(
    run: FixtureRun, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(run.argv()) == EXIT_PASSES
    said = capsys.readouterr().out
    [made] = run.index()["drawings"]
    assert made["layout"] == run.record()["schema"]
    assert sorted(made["features"]) == ["datum and holes", "fits", "pmi"]
    for name, module in (("datum and holes", "features"), ("fits", "fits"), ("pmi", "pmi")):
        present = importlib.util.find_spec(f"physgate.build.drawings.{module}") is not None
        assert made["features"][name]["module_in_this_version"] is present, name
    if made["layout"] == 1:
        # A drawing of the first layout carries none of the three, whatever modules there are.
        assert [f["on_the_drawing"] for f in made["features"].values()] == [False] * 3
        assert "not on this drawing: datum and holes, fits, pmi" in said


def test_a_part_s_declared_fits_file_is_named_in_the_index_by_its_bytes(
    run: FixtureRun, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(run.argv()) == EXIT_PASSES
    capsys.readouterr()
    declared = run.index()["drawings"][0]["fits_declared"]
    assert declared["file"] == f"{MODULE}/plate.fits.json"
    assert declared["size"] == {"value": 27, "unit": "byte"}


def test_a_part_whose_role_declared_nothing_of_its_holes_is_still_drawn_and_its_fits_line_fails(
    run: FixtureRun, capsys: pytest.CaptureFixture[str]
) -> None:
    (run.module / "plate.fits.json").unlink()
    assert main(run.argv()) == EXIT_FAILS
    capsys.readouterr()
    [made] = run.index()["drawings"]
    assert made["fits_declared"] is None
    assert {c["check"]: c["verdict"] for c in made["checks"]} == {
        "part": "passes",
        "file": "passes",
        "views": "passes",
        "title block": "passes",
        "dimensions": "passes",
        "datum": "passes",
        "holes": "passes",
        "fits": "fails",
        "pmi": "passes",
    }
    assert (run.drawings / "plate" / "plate.svg").is_file()


def test_a_drawing_that_names_no_fit_table_is_not_said_to_carry_fits(
    run: FixtureRun, capsys: pytest.CaptureFixture[str]
) -> None:
    # The plate's role declares none of its holes, so no fit is looked up and the record names
    # no fit table: the index says the fits are not on this drawing, while its datum and holes
    # and the STEP file's PMI are.
    assert main(run.argv()) == EXIT_PASSES
    capsys.readouterr()
    [made] = run.index()["drawings"]
    record = run.record()
    assert record["schema"] == 2 and record["fit_table"] is None
    assert record["datum"] is not None and record["pmi"]["entities"]
    assert {name: f["on_the_drawing"] for name, f in made["features"].items()} == {
        "datum and holes": True,
        "fits": False,
        "pmi": True,
    }


def test_making_the_drawings_writes_nothing_of_the_run_but_its_drawings_folder(
    run: FixtureRun, capsys: pytest.CaptureFixture[str]
) -> None:
    before = tree_digests(run.run)
    names = sorted(p.name for p in run.run.iterdir())
    assert main(run.argv()) == EXIT_PASSES
    capsys.readouterr()
    after = {k: v for k, v in tree_digests(run.run).items() if not k.startswith("drawings/")}
    assert after == before
    assert sorted(p.name for p in run.run.iterdir()) == sorted([*names, "drawings"])


def test_drawings_made_twice_from_the_same_parts_change_nothing_the_second_time(
    run: FixtureRun, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(run.argv()) == EXIT_PASSES
    first = tree_digests(run.drawings)
    assert main(run.argv()) == EXIT_PASSES
    assert "plate: unchanged" in capsys.readouterr().out
    assert tree_digests(run.drawings) == first
    assert not (run.drawings / "_superseded").exists()


def test_out_names_another_folder_and_the_run_s_directory_gains_nothing(
    run: FixtureRun, capsys: pytest.CaptureFixture[str]
) -> None:
    before = tree_digests(run.run)
    out = run.root / "elsewhere"
    assert main(run.argv("--out", str(out))) == EXIT_PASSES
    capsys.readouterr()
    assert sorted(p.name for p in (out / "plate").iterdir()) == FILES
    assert tree_digests(run.run) == before and not run.drawings.exists()


# --- what cannot be drawn is listed, and the others are still drawn ---------------------------


def test_a_part_make_refuses_is_listed_with_make_s_sentence_and_the_other_is_still_drawn(
    run: FixtureRun, capsys: pytest.CaptureFixture[str]
) -> None:
    run.part("bracket", PLATE_HASH)
    (run.module / "exports" / "bracket.step").write_bytes(b"not the bytes the record names\n")
    assert main(run.argv()) == EXIT_FAILS
    said = capsys.readouterr().out
    assert [made["part"] for made in run.index()["drawings"]] == ["plate"]
    reason = _reasons(run)[f"{MODULE}/bracket.result.json"]
    assert "exports/bracket.step is not the file the part's record names" in reason
    assert "not drawn: " in said and reason in said
    assert sorted(p.name for p in run.drawings.iterdir()) == ["drawings.json", "plate"]


def test_a_shape_read_back_with_another_hash_is_listed_and_leaves_no_folder(
    run: FixtureRun, capsys: pytest.CaptureFixture[str]
) -> None:
    # The stand-in kernel answers with the plate's hash, as a blend's STEP would answer with none.
    run.part("bracket", OTHER_HASH)
    assert main(run.argv()) == EXIT_FAILS
    capsys.readouterr()
    assert "it is not the part's shape" in _reasons(run)[f"{MODULE}/bracket.result.json"]
    assert not (run.drawings / "bracket").exists()
    assert [p.name for p in run.drawings.iterdir() if p.name.startswith(".")] == []


def test_a_step_file_no_part_s_record_names_is_listed_as_a_shape_with_no_record(
    run: FixtureRun, capsys: pytest.CaptureFixture[str]
) -> None:
    (run.module / "exports" / "filleted.step").write_bytes(b"ISO-10303-21; a blend\n")
    assert main(run.argv()) == EXIT_FAILS
    capsys.readouterr()
    assert "no part's record names this STEP file" in _reasons(run)["exports/filleted.step"]
    assert [made["part"] for made in run.index()["drawings"]] == ["plate"]


def test_a_result_file_of_another_kind_is_no_part_and_is_not_listed(
    run: FixtureRun, capsys: pytest.CaptureFixture[str]
) -> None:
    pair = {"schema": 1, "kind": "pair", "parts": ["plate", "motor_mount"]}
    (run.module / "plate-motor_mount-resting.result.json").write_text(json.dumps(pair))
    assert main(run.argv()) == EXIT_PASSES
    capsys.readouterr()
    assert run.index()["not_drawn"] == []


@pytest.mark.parametrize(
    ("write", "said"),
    [
        (lambda m: (m / "odd.result.json").write_text("{not json"), "is not JSON"),
        (
            lambda m: (m / "odd.result.json").write_text('{"kind": "geometry", "schema": 1}'),
            "is not one the geometry helper writes",
        ),
        (
            lambda m: (m / "odd.result.json").symlink_to(m / "plate.result.json"),
            "is a link or no file",
        ),
        (
            lambda m: (m / "odd.result.json").write_bytes((m / "plate.result.json").read_bytes()),
            "a record is named for its part",
        ),
    ],
)
def test_what_looks_like_a_part_s_record_and_is_none_is_listed_with_its_reason(
    run: FixtureRun, capsys: pytest.CaptureFixture[str], write: object, said: str
) -> None:
    assert callable(write)
    write(run.module)
    assert main(run.argv()) == EXIT_FAILS
    capsys.readouterr()
    reasons = _reasons(run)
    # Listed with its reason, never taken for a part: the file is named before it is read.
    assert sorted(reasons) == ["odd.result.json"], reasons
    assert said in reasons["odd.result.json"]
    assert [made["part"] for made in run.index()["drawings"]] == ["plate"]


def test_a_part_two_modules_hold_is_drawn_from_neither(
    run: FixtureRun, capsys: pytest.CaptureFixture[str]
) -> None:
    other = run.integration / "modules" / "arm"
    run.part("plate", PLATE_HASH, module=other)
    run.lines += [planned(3, "s2", "mechanical", "modules/arm"), merged(4, "s2")]
    run.write_log()
    assert main(run.argv()) == EXIT_FAILS
    capsys.readouterr()
    index = run.index()
    assert index["drawings"] == []
    assert [left["reason"] for left in index["not_drawn"]] == [
        "two modules of the run hold a part of this name, and a drawing's folder is one"
    ] * 2


# --- which modules are the run's --------------------------------------------------------------


def test_only_a_module_the_run_merged_is_read_for_parts(
    run: FixtureRun, capsys: pytest.CaptureFixture[str]
) -> None:
    run.part("arm", OTHER_HASH, module=run.integration / "modules" / "arm")
    run.lines.append(planned(3, "s2", "mechanical", "modules/arm"))
    run.write_log()
    assert main(run.argv()) == EXIT_PASSES
    capsys.readouterr()
    index = run.index()
    assert [made["part"] for made in index["drawings"]] == ["plate"]
    assert index["not_drawn"] == []


def test_a_module_directory_that_leaves_the_merged_tree_is_listed_and_never_read(
    run: FixtureRun, capsys: pytest.CaptureFixture[str]
) -> None:
    outside = run.root / "outside"
    run.part("stray", OTHER_HASH, module=outside)
    (run.integration / "modules" / "linked").symlink_to(outside)
    run.lines += [
        planned(3, "s2", "mechanical", "modules/linked"),
        merged(4, "s2"),
        planned(5, "s3", "mechanical", "modules/../../../../outside"),
        merged(6, "s3"),
    ]
    run.write_log()
    assert main(run.argv()) == EXIT_FAILS
    capsys.readouterr()
    index = run.index()
    assert [made["part"] for made in index["drawings"]] == ["plate"]
    assert [(left["module"], left["file"]) for left in index["not_drawn"]] == [
        ("modules/linked", None),
        ("modules/../../../../outside", None),
    ]


def test_a_module_directory_the_plan_may_name_is_read_whatever_its_first_character(
    run: FixtureRun, capsys: pytest.CaptureFixture[str]
) -> None:
    run.part("arm", PLATE_HASH, module=run.integration / "_mods" / ".arm")
    run.lines += [planned(3, "s2", "mechanical", "_mods/.arm"), merged(4, "s2")]
    run.write_log()
    assert main(run.argv()) == EXIT_PASSES
    capsys.readouterr()
    index = run.index()
    assert [made["part"] for made in index["drawings"]] == ["arm", "plate"]
    assert index["drawings"][0]["part_record"]["file"] == "_mods/.arm/arm.result.json"
    assert main(["drawing", "run", "stale", str(run.run)]) == EXIT_PASSES
    capsys.readouterr()


def test_a_last_log_line_cut_mid_write_is_left_out_as_the_run_s_reader_leaves_it(
    run: FixtureRun, capsys: pytest.CaptureFixture[str]
) -> None:
    whole = (run.run / "events.jsonl").read_bytes()
    run.write_log(torn=b'{"seq":3,"kind":"merg')
    assert main(run.argv()) == EXIT_PASSES
    capsys.readouterr()
    assert run.index()["log"]["size"] == {"value": len(whole), "unit": "byte"}


# --- refusals ---------------------------------------------------------------------------------


def test_a_run_a_command_is_driving_is_refused_and_nothing_is_written(
    run: FixtureRun, capsys: pytest.CaptureFixture[str]
) -> None:
    assert driven(run.run) is False
    # A driving command holds the run directory's lock, shared, for as long as it drives.
    held = os.open(run.run, os.O_RDONLY | os.O_DIRECTORY)
    try:
        fcntl.flock(held, fcntl.LOCK_SH)
        assert driven(run.run) is True
        assert main(run.argv()) == EXIT_REFUSED
        assert "a command is driving this run now" in _refusal(capsys)
        assert not run.drawings.exists()
    finally:
        os.close(held)
    assert driven(run.run) is False
    assert main(run.argv()) == EXIT_PASSES
    capsys.readouterr()


def test_where_the_lock_cannot_be_asked_the_parts_are_drawn_and_the_output_says_so(
    run: FixtureRun, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    assert main(run.argv()) == EXIT_PASSES
    assert "lock:" not in capsys.readouterr().out

    def refuses(descriptor: int, operation: int) -> None:
        raise OSError(errno.ENOLCK, "no locks on this filesystem")

    monkeypatch.setattr(fcntl, "flock", refuses)
    assert driven(run.run) is None
    assert main(run.argv()) == EXIT_PASSES
    assert "whether a command is driving the run could not be asked" in capsys.readouterr().out
    assert main(run.argv("--json")) == EXIT_PASSES
    assert json.loads(capsys.readouterr().out)["lock_asked"] is False


@pytest.mark.parametrize(
    "inside", ["worktrees/_integration/modules/chassis/drawings", "store", "store/drawings", "."]
)
def test_a_folder_inside_the_run_other_than_its_drawings_folder_is_refused(
    run: FixtureRun, capsys: pytest.CaptureFixture[str], inside: str
) -> None:
    before = tree_digests(run.run)
    assert main(run.argv("--out", str(run.run / inside))) == EXIT_REFUSED
    assert "nothing is written into a module" in _refusal(capsys)
    assert tree_digests(run.run) == before


def test_a_drawings_folder_that_is_a_link_is_refused_and_nothing_is_written_through_it(
    run: FixtureRun, capsys: pytest.CaptureFixture[str]
) -> None:
    victim = run.root / "victim"
    victim.mkdir()
    run.drawings.symlink_to(victim)
    assert main(run.argv()) == EXIT_REFUSED
    assert "symbolic link" in _refusal(capsys)
    assert list(victim.iterdir()) == []


def test_a_part_s_folder_that_is_a_link_is_not_replaced_and_the_part_is_listed(
    run: FixtureRun, capsys: pytest.CaptureFixture[str]
) -> None:
    victim = run.root / "victim"
    victim.mkdir()
    run.drawings.mkdir()
    (run.drawings / "plate").symlink_to(victim)
    assert main(run.argv()) == EXIT_FAILS
    capsys.readouterr()
    assert list(victim.iterdir()) == []
    assert "is a link or no directory" in _reasons(run)[f"{MODULE}/plate.result.json"]


@pytest.mark.parametrize(
    ("spoil", "said"),
    [
        (lambda r: (r / "events.jsonl").unlink(), "the run's event log is a link or no file"),
        (lambda r: (r / "events.jsonl").write_bytes(b""), "holds no whole line"),
        (lambda r: (r / "events.jsonl").write_bytes(b"{}\n"), "names no kind"),
        (lambda r: (r / "events.jsonl").write_bytes(b"nothing\n"), "is not JSON"),
        (
            lambda r: (r / "events.jsonl").write_bytes(b'{"kind":"merged","run_id":"r"}\n'),
            "does not start a run",
        ),
        (
            lambda r: (r / "worktrees" / "_integration").rename(r / "gone"),
            "no integration worktree",
        ),
    ],
)
def test_a_directory_that_is_no_finished_run_is_refused_in_a_sentence(
    run: FixtureRun, capsys: pytest.CaptureFixture[str], spoil: object, said: str
) -> None:
    assert callable(spoil)
    spoil(run.run)
    assert main(run.argv()) == EXIT_REFUSED
    assert said in _refusal(capsys)
    assert not run.drawings.exists()


def test_with_no_tool_environment_named_the_command_refuses(
    run: FixtureRun, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("PHYSGATE_TOOL_ENVIRONMENT", raising=False)
    assert main(["drawing", "run", str(run.run)]) == EXIT_REFUSED
    assert "name the tool environment" in _refusal(capsys)


def test_a_run_with_no_part_draws_nothing_and_is_not_a_pass(
    run: FixtureRun, capsys: pytest.CaptureFixture[str]
) -> None:
    (run.module / "plate.result.json").unlink()
    (run.module / "exports" / "plate.step").unlink()
    assert main(run.argv()) == EXIT_FAILS
    capsys.readouterr()
    index = run.index()
    assert index["drawings"] == [] and index["not_drawn"] == []


def test_the_help_says_what_is_not_read_and_where_nothing_is_written(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit) as stopped:
        main(["drawing", "run", "--help"])
    assert stopped.value.code == 0
    said = " ".join(capsys.readouterr().out.split())
    for words in (
        "Refused while a command is driving the run",
        "a halted or waiting run that no command is driving is drawn from what it merged so far",
        "Nothing is written into a module, the graph or any other record of the run",
        "never patched",
        "shown, not measured",
    ):
        assert words in said, words
