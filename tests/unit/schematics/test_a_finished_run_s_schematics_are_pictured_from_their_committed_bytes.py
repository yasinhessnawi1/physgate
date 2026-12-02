"""A finished run's schematics are pictured from their committed bytes, into a folder of its own.

The run is a real git repository with its integration worktree where a run keeps it, and the
schematic and KiCad's export of it are real files; only the program is a stand-in that writes
KiCad's own bytes, so no row here needs KiCad. Held:

- the picture is made from the bytes git holds at the module's merge commit, given to the
  program alone in a folder; a schematic that lies otherwise in the merged work, or that git
  does not hold, is not pictured, and says so;
- the picture and its record are written into the run's ``schematics`` folder and nowhere else,
  the same bytes every time; a second making changes nothing, and a schematic that changed is
  made again;
- nothing is written while a command drives the run, into a folder inside the run that is not
  that one, or through a link;
- whatever the program does other than leave the one picture is no picture; and a picture the
  screen would refuse is never written;
- a sheet with as much text as a real run's, whose export is over what the screen reads, is
  pictured within it once KiCad's strokes are joined into lines; one with twice as much is
  still refused, in words, by the screen's own bound.
"""

from __future__ import annotations

import fcntl
import json
import os
import re
from pathlib import Path

import pytest
from schematic_helpers import (
    KICAD_S_OWN,
    MODULE,
    PICTURE,
    REAL_RUN_EXPORT_BYTES,
    SCHEMATIC,
    STEM,
    VERSION,
    Run,
    StandIn,
    finished_run,
    kicad_shaped,
    stand_in_kicad,
    tree_of,
)

from physgate.build.schematics import kicad as kicad_module
from physgate.build.schematics import record, run
from physgate.build.schematics.kicad import Kicad
from physgate.build.schematics.run import RunError, exit_status, picture_run
from physgate.oslayer.containment import ContainmentError
from physgate.oslayer.regeneration import RegenerationBoundError
from physgate.ui import design_files


@pytest.fixture
def made(tmp_path: Path) -> Run:
    return finished_run(tmp_path)


@pytest.fixture
def kicad(tmp_path: Path) -> Kicad:
    return stand_in_kicad(tmp_path)


def _picture(made: Run) -> Path:
    return made.pictures / f"{STEM}.svg"


def _record(made: Run) -> Path:
    return made.pictures / f"{STEM}.picture.json"


def _run(made: Run, kicad: Kicad, runner: StandIn, out: Path | None = None) -> run.Outcome:
    return picture_run(made.run_dir, out or made.run_dir / "schematics", kicad, runner)


# -- what is made, and from what ----------------------------------------------------------------


def test_the_schematic_is_pictured_into_the_run_s_own_folder_with_its_record(
    made: Run, kicad: Kicad
) -> None:
    runner = StandIn()
    outcome = _run(made, kicad, runner)
    assert [(line.module, line.schematic, line.change, line.reason) for line in outcome.lines] == [
        (MODULE, f"{STEM}.kicad_sch", "made", None)
    ]
    assert outcome.lines[0].picture == f"{MODULE}/{STEM}.svg"
    assert (outcome.kicad_version, outcome.lock_asked) == (VERSION, True)
    assert exit_status(outcome) == run.EXIT_MADE
    assert _picture(made).read_bytes() == PICTURE
    told = record.parse(_record(made).read_bytes())
    assert told == record.record_of(
        module=MODULE,
        stem=STEM,
        schematic=SCHEMATIC,
        commit=made.commit,
        picture=PICTURE,
        kicad_version=VERSION,
    )
    assert sorted(os.listdir(made.pictures)) == [f"{STEM}.picture.json", f"{STEM}.svg"]
    # The record says nothing of when or where: no path of this run is in it.
    text = _record(made).read_text()
    assert str(made.run_dir.parent.parent) not in text and "2026" not in text


def test_the_program_is_given_the_committed_bytes_alone_in_a_folder(
    made: Run, kicad: Kicad
) -> None:
    runner = StandIn()
    _run(made, kicad, runner)
    ((argv, beside, given),) = runner.calls
    assert given == SCHEMATIC
    assert beside == [f"{STEM}.kicad_sch"]
    assert argv[:5] == [str(kicad.program), "sch", "export", "svg", "--output"]
    assert str(made.run_dir) not in " ".join(argv)


def test_nothing_else_of_the_run_is_written(made: Run, kicad: Kicad) -> None:
    before = tree_of(made.run_dir)
    _run(made, kicad, StandIn())
    after = tree_of(made.run_dir, without="schematics")
    assert after == before
    assert sorted(set(tree_of(made.run_dir)) - set(before)) == [
        "schematics",
        "schematics/modules",
        f"schematics/{MODULE}",
        f"schematics/{MODULE}/{STEM}.picture.json",
        f"schematics/{MODULE}/{STEM}.svg",
    ]


def test_a_second_making_gives_the_same_bytes_and_changes_nothing(made: Run, kicad: Kicad) -> None:
    _run(made, kicad, StandIn())
    first = tree_of(made.run_dir)
    stamps = (_picture(made).stat().st_mtime_ns, _record(made).stat().st_mtime_ns)
    # KiCad stamps another time of export on the second making.
    later = StandIn({f"{STEM}.svg": KICAD_S_OWN.replace(b"date 20", b"date 21", 1)})
    outcome = _run(made, kicad, later)
    assert [line.change for line in outcome.lines] == ["unchanged"]
    assert tree_of(made.run_dir) == first
    assert (_picture(made).stat().st_mtime_ns, _record(made).stat().st_mtime_ns) == stamps


def test_a_schematic_that_was_merged_again_is_pictured_again_from_the_later_commit(
    made: Run, kicad: Kicad
) -> None:
    _run(made, kicad, StandIn())
    earlier = made.commit
    made.schematic.write_bytes(SCHEMATIC + b"\n")
    later = made.commit_all("the module merged again")
    made.log({"kind": "merged", "subtask_id": "t2", "merge_commit": later})
    runner = StandIn()
    outcome = _run(made, kicad, runner)
    assert [line.change for line in outcome.lines] == ["made again"]
    assert runner.calls[0][2] == SCHEMATIC + b"\n"
    told = record.parse(_record(made).read_bytes())
    assert (told.commit, told.schematic.sha256) == (later, record.sha256_of(SCHEMATIC + b"\n"))
    assert told.commit != earlier


def test_a_schematic_that_lies_otherwise_than_its_commit_holds_it_is_not_pictured(
    made: Run, kicad: Kicad
) -> None:
    made.schematic.write_bytes(SCHEMATIC.replace(b"SENSOR_OUT", b"SENSOR_IN "))
    runner = StandIn()
    outcome = _run(made, kicad, runner)
    (line,) = outcome.lines
    assert line.change == "not pictured" and line.picture is None
    assert "not the bytes its module's merge committed" in (line.reason or "")
    assert runner.calls == []
    assert not (made.run_dir / "schematics").exists()
    assert exit_status(outcome) == run.EXIT_NOT_ALL


def test_a_schematic_git_does_not_hold_at_the_merge_commit_is_not_pictured(
    made: Run, kicad: Kicad
) -> None:
    """Put beside the committed one after the merge: nothing was committed of it."""
    (made.module / "added_later.kicad_sch").write_bytes(SCHEMATIC)
    runner = StandIn()
    outcome = _run(made, kicad, runner)
    by_name = {line.schematic: line for line in outcome.lines}
    assert by_name["added_later.kicad_sch"].change == "not pictured"
    assert "merge commit holds no such schematic" in (by_name["added_later.kicad_sch"].reason or "")
    # The other is still made.
    assert by_name[f"{STEM}.kicad_sch"].change == "made"
    assert [call[2] for call in runner.calls] == [SCHEMATIC]
    assert exit_status(outcome) == run.EXIT_NOT_ALL


def test_a_schematic_that_is_a_link_is_not_pictured(
    made: Run, kicad: Kicad, tmp_path: Path
) -> None:
    away = tmp_path / "away.kicad_sch"
    away.write_bytes(SCHEMATIC)
    made.schematic.unlink()
    made.schematic.symlink_to(away)
    runner = StandIn()
    (line,) = _run(made, kicad, runner).lines
    assert (line.change, runner.calls) == ("not pictured", [])
    assert "a link or no file" in (line.reason or "")


@pytest.mark.parametrize("linked", ["modules", MODULE])
def test_a_module_folder_reached_through_a_link_is_not_looked_in(
    made: Run, kicad: Kicad, tmp_path: Path, linked: str
) -> None:
    # The folder, or a folder on the way to it, is a link to a real directory that holds the
    # schematic with its committed bytes: what lies behind a link is no part of the merged work.
    place = made.integration / linked
    away = tmp_path / "away"
    place.rename(away)
    place.symlink_to(away, target_is_directory=True)
    assert (made.schematic).read_bytes() == SCHEMATIC
    assert run.schematics(made.run_dir) == ()
    runner = StandIn()
    outcome = _run(made, kicad, runner)
    assert (outcome.lines, runner.calls) == ((), [])


def test_only_the_modules_the_run_merged_are_looked_in(made: Run, kicad: Kicad) -> None:
    """A planned module that never merged, and a folder no plan line names, hold no schematic."""
    for folder in ("modules/unmerged", "modules/unplanned"):
        (made.integration / folder).mkdir()
        (made.integration / folder / "stray.kicad_sch").write_bytes(SCHEMATIC)
    assert [(one.module, one.name) for one in run.schematics(made.run_dir)] == [
        (MODULE, f"{STEM}.kicad_sch")
    ]


def test_a_plan_line_whose_module_directory_climbs_names_no_module(made: Run) -> None:
    made.log(
        {"kind": "subtask_planned", "subtask_id": "t9", "module_dir": "../../outside"},
        {"kind": "merged", "subtask_id": "t9", "merge_commit": made.commit},
        {"kind": "subtask_planned", "subtask_id": "t8", "module_dir": "modules/x"},
        {"kind": "merged", "subtask_id": "t8", "merge_commit": "HEAD; rm -rf x"},
    )
    assert run.merged_modules(made.run_dir) == {
        "modules/bracket": made.commit,
        MODULE: made.commit,
    }


def test_a_last_line_cut_mid_write_is_left_out_and_a_whole_line_that_is_no_json_refuses(
    made: Run,
) -> None:
    with (made.run_dir / "events.jsonl").open("a") as handle:
        handle.write('{"kind": "merged", "subtask_id": "t3", "merge_co')
    assert "modules/unmerged" not in run.merged_modules(made.run_dir)
    with (made.run_dir / "events.jsonl").open("a") as handle:
        handle.write("\n")
    with pytest.raises(RunError, match="is not JSON"):
        run.merged_modules(made.run_dir)


def test_a_directory_with_no_event_log_is_not_a_run(tmp_path: Path, kicad: Kicad) -> None:
    with pytest.raises(RunError, match=r"holds no events\.jsonl"):
        picture_run(tmp_path, tmp_path / "schematics", kicad, StandIn())


def test_a_run_with_no_schematic_is_not_a_pass(made: Run, kicad: Kicad) -> None:
    made.schematic.unlink()
    outcome = _run(made, kicad, StandIn())
    assert outcome.lines == ()
    assert exit_status(outcome) == run.EXIT_NOT_ALL


# -- after the run is over, and where -----------------------------------------------------------


def test_nothing_is_made_while_a_command_drives_the_run(made: Run, kicad: Kicad) -> None:
    runner = StandIn()
    descriptor = os.open(made.run_dir, os.O_RDONLY | os.O_DIRECTORY)
    try:
        # As every driving command holds it: shared, for as long as it drives.
        fcntl.flock(descriptor, fcntl.LOCK_SH)
        assert run.driven(made.run_dir) is True
        with pytest.raises(RunError, match="a command is driving this run now"):
            _run(made, kicad, runner)
    finally:
        os.close(descriptor)
    assert runner.calls == [] and not (made.run_dir / "schematics").exists()
    assert run.driven(made.run_dir) is False
    assert [line.change for line in _run(made, kicad, runner).lines] == ["made"]


def test_another_folder_is_written_when_named_and_the_run_is_left_as_it_was(
    made: Run, kicad: Kicad, tmp_path: Path
) -> None:
    before = tree_of(made.run_dir)
    out = tmp_path / "elsewhere" / "pictures"
    outcome = _run(made, kicad, StandIn(), out)
    assert [line.change for line in outcome.lines] == ["made"]
    assert (out / MODULE / f"{STEM}.svg").read_bytes() == PICTURE
    assert tree_of(made.run_dir) == before


@pytest.mark.parametrize(
    "inside", ["", "worktrees/_integration/modules/sensor-wiring", "store", "schematics/deeper"]
)
def test_a_folder_inside_the_run_that_is_not_its_pictures_folder_is_refused(
    made: Run, kicad: Kicad, inside: str
) -> None:
    runner = StandIn()
    before = tree_of(made.run_dir)
    with pytest.raises(RunError, match="inside the run's directory"):
        _run(made, kicad, runner, made.run_dir / inside if inside else made.run_dir)
    assert runner.calls == [] and tree_of(made.run_dir) == before


@pytest.mark.parametrize("inside", ["store", "worktrees", "", "schematics/deeper"])
def test_the_run_named_in_another_letter_case_is_the_same_run_where_the_volume_folds_case(
    made: Run, kicad: Kicad, inside: str
) -> None:
    """Judged by which directory it is: the spelling of a path is no part of the rule."""
    (made.run_dir / "store").mkdir()
    shouted = made.run_dir.parent.parent / "RUNS" / "RUN-1"
    if not shouted.is_dir() or not os.path.samefile(shouted, made.run_dir):
        pytest.skip("this volume tells letter case apart: another case is another folder")
    runner = StandIn()
    before = tree_of(made.run_dir)
    with pytest.raises(RunError, match="inside the run's directory"):
        _run(made, kicad, runner, shouted / inside if inside else shouted)
    assert runner.calls == [] and tree_of(made.run_dir) == before


def test_the_run_s_own_pictures_folder_is_written_however_the_run_is_spelt(
    made: Run, kicad: Kicad
) -> None:
    shouted = made.run_dir.parent.parent / "RUNS" / "RUN-1"
    if not shouted.is_dir() or not os.path.samefile(shouted, made.run_dir):
        pytest.skip("this volume tells letter case apart: another case is another folder")
    (made.run_dir / "schematics").mkdir()
    outcome = _run(made, kicad, StandIn(), shouted / "SCHEMATICS")
    assert [line.change for line in outcome.lines] == ["made"]
    assert _picture(made).read_bytes() == PICTURE


def test_the_run_s_own_pictures_folder_spelt_in_another_case_is_not_refused(made: Run) -> None:
    """Where the volume folds letter case, the run's own folder is told by what it is."""
    shouted = made.run_dir.parent.parent / "RUNS" / "RUN-1"
    if not shouted.is_dir() or not os.path.samefile(shouted, made.run_dir):
        pytest.skip(
            "this volume tells letter case apart: the folder spelt in capitals is another "
            "folder, so the run's own pictures folder has no second spelling to be judged by"
        )
    (made.run_dir / "schematics").mkdir()
    # Both spellings resolve to texts that differ only in case, and are one directory.
    assert str((shouted / "SCHEMATICS").resolve()) != str((made.run_dir / "schematics").resolve())
    assert run.out_refusal(made.run_dir, shouted / "SCHEMATICS") is None


def test_a_folder_reached_through_a_link_into_the_run_is_refused(
    made: Run, kicad: Kicad, tmp_path: Path
) -> None:
    (made.run_dir / "store").mkdir()
    door = tmp_path / "door"
    door.symlink_to(made.run_dir, target_is_directory=True)
    with pytest.raises(RunError, match="inside the run's directory"):
        _run(made, kicad, StandIn(), door / "store" / "pictures")


@pytest.mark.parametrize("inside", ["store", "store/pictures", ""])
def test_the_run_named_through_a_link_is_the_same_run_and_a_folder_inside_it_is_refused(
    made: Run, kicad: Kicad, tmp_path: Path, inside: str
) -> None:
    """The run given by a path through a link, the folder by its own: one directory all the same."""
    (made.run_dir / "store").mkdir()
    door = tmp_path / "door"
    door.symlink_to(made.run_dir, target_is_directory=True)
    runner = StandIn()
    before = tree_of(made.run_dir)
    out = made.run_dir / inside if inside else made.run_dir
    with pytest.raises(RunError, match="inside the run's directory"):
        picture_run(door, out, kicad, runner)
    assert runner.calls == [] and tree_of(made.run_dir) == before


def test_a_pictures_folder_that_is_a_link_or_another_run_is_refused(
    made: Run, kicad: Kicad, tmp_path: Path
) -> None:
    away = tmp_path / "away"
    away.mkdir()
    (made.run_dir / "schematics").symlink_to(away)
    with pytest.raises(RunError, match="is a symbolic link"):
        _run(made, kicad, StandIn())
    other = tmp_path / "other-run"
    other.mkdir()
    (other / "events.jsonl").write_text("")
    with pytest.raises(RunError, match="is a run's directory"):
        _run(made, kicad, StandIn(), other)
    assert os.listdir(away) == []


@pytest.mark.parametrize("linked", ["the module's folder", "the picture", "the record"])
def test_a_link_where_a_picture_would_go_is_never_written_through(
    made: Run, kicad: Kicad, tmp_path: Path, linked: str
) -> None:
    away = tmp_path / "away"
    away.mkdir()
    target = away / "kept"
    if linked == "the module's folder":
        made.pictures.parent.mkdir(parents=True)
        made.pictures.symlink_to(away)
    else:
        made.pictures.mkdir(parents=True)
        target.write_bytes(b"kept as it was")
        (_picture(made) if linked == "the picture" else _record(made)).symlink_to(target)
    (line,) = _run(made, kicad, StandIn()).lines
    assert line.change == "not pictured"
    assert "a link" in (line.reason or "")
    assert os.listdir(away) == ([] if linked == "the module's folder" else ["kept"])
    assert not target.exists() or target.read_bytes() == b"kept as it was"


def test_no_file_written_has_a_second_name(made: Run, kicad: Kicad) -> None:
    _run(made, kicad, StandIn())
    for path in (_picture(made), _record(made)):
        info = path.lstat()
        assert info.st_nlink == 1 and not path.is_symlink()
    assert [name for name in os.listdir(made.pictures) if name.startswith(".")] == []


# -- whatever the program does other than leave the one picture --------------------------------


def _not_pictured(made: Run, kicad: Kicad, runner: StandIn) -> str:
    (line,) = _run(made, kicad, runner).lines
    assert line.change == "not pictured"
    assert not (made.run_dir / "schematics").exists()
    return line.reason or ""


def test_a_program_that_ends_with_an_error_or_runs_out_of_time_makes_no_picture(
    made: Run, kicad: Kicad
) -> None:
    assert "ended with an error" in _not_pictured(made, kicad, StandIn(code=3))
    assert "ran out of its" in _not_pictured(made, kicad, StandIn(code=None))


def test_what_the_program_said_is_never_shown(made: Run, kicad: Kicad) -> None:
    assert "said on its error stream" not in _not_pictured(made, kicad, StandIn(code=3))


@pytest.mark.parametrize(
    ("raised", "said"),
    [
        (ContainmentError("no bubblewrap on this machine"), "cannot be contained on this machine"),
        (RegenerationBoundError("wrote too much"), "was ended"),
        (FileNotFoundError(2, "No such file or directory"), "could not be started"),
    ],
)
def test_a_program_that_cannot_be_contained_or_passes_a_bound_makes_no_picture(
    made: Run, kicad: Kicad, raised: Exception, said: str
) -> None:
    assert said in _not_pictured(made, kicad, StandIn(raises=raised))


@pytest.mark.parametrize(
    "leaves",
    [
        {},
        {f"{STEM}.svg": KICAD_S_OWN, f"{STEM}-sub.svg": KICAD_S_OWN},
        {"other.svg": KICAD_S_OWN},
        {f"{STEM}.svg": KICAD_S_OWN, "notes.txt": b"x"},
    ],
)
def test_anything_but_the_one_picture_of_the_one_sheet_is_no_picture(
    made: Run, kicad: Kicad, leaves: dict[str, bytes]
) -> None:
    assert "not the one picture of the one sheet" in _not_pictured(made, kicad, StandIn(leaves))


def test_a_picture_past_the_bound_is_no_picture(
    made: Run, kicad: Kicad, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(kicad_module, "MAX_PICTURE_BYTES", len(KICAD_S_OWN) - 1)
    assert "the picture is over" in _not_pictured(made, kicad, StandIn())


def test_a_picture_larger_than_the_screen_reads_is_never_written(
    made: Run, kicad: Kicad, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(run, "MAX_SVG_BYTES", len(PICTURE) - 1)
    assert "the screen reads at most" in _not_pictured(made, kicad, StandIn())


def test_the_bound_a_picture_is_held_to_is_the_one_the_screen_reads_by() -> None:
    """One number: never a bound of the command's own that the screen would then refuse."""
    assert run.MAX_SVG_BYTES == design_files.MAX_SVG_BYTES == 512 << 10


def test_a_sheet_with_as_much_text_as_a_real_run_s_is_pictured_within_what_the_screen_reads(
    made: Run, kicad: Kicad
) -> None:
    """KiCad writes every stroke of every glyph as a path; a real run's sheet came to 651 kB."""
    exported = kicad_shaped(REAL_RUN_EXPORT_BYTES)
    assert len(exported) >= REAL_RUN_EXPORT_BYTES > design_files.MAX_SVG_BYTES
    (line,) = _run(made, kicad, StandIn({f"{STEM}.svg": exported})).lines
    assert (line.change, line.reason) == ("made", None)
    picture = _picture(made).read_bytes()
    assert len(picture) <= design_files.MAX_SVG_BYTES
    assert design_files.svg_refusal(picture) is None
    assert record.expanded(picture).count(b"\nL") > 10 * picture.count(b"<path ")


def test_a_sheet_whose_joined_picture_is_still_over_what_the_screen_reads_is_refused_in_words(
    made: Run, kicad: Kicad
) -> None:
    exported = kicad_shaped(2 * REAL_RUN_EXPORT_BYTES + 100_000)
    said = _not_pictured(made, kicad, StandIn({f"{STEM}.svg": exported}))
    assert re.fullmatch(
        rf"the picture holds [0-9]+ bytes and the screen reads at most {512 << 10}, so it is "
        "not written",
        said,
    ), said


def test_bytes_that_are_not_as_kicad_writes_them_are_no_picture(made: Run, kicad: Kicad) -> None:
    assert "does not open as KiCad opens an SVG" in _not_pictured(
        made, kicad, StandIn({f"{STEM}.svg": PICTURE})
    )


@pytest.mark.parametrize(
    ("inserted", "said"),
    [
        (b"<script>window.x = 1</script>", "it holds the element script"),
        (b'<image xlink:href="data:image/png;base64,AAAA"/>', "it holds the element image"),
        (
            b'<g fill="url(https://example.invalid/x)"></g>',
            "the fill of its g element is not a plain value",
        ),
    ],
)
def test_a_picture_the_screen_would_refuse_is_never_written(
    made: Run, kicad: Kicad, inserted: bytes, said: str
) -> None:
    hostile = KICAD_S_OWN.replace(b"</svg>", inserted + b"</svg>")
    reason = _not_pictured(made, kicad, StandIn({f"{STEM}.svg": hostile}))
    assert "the screen would not show KiCad's picture, so it is not written" in reason
    assert said in reason


@pytest.mark.parametrize(
    ("styled", "said"),
    [
        (b'<g style="fill:url(https://example.invalid/x)"></g>', "export's fill is not a value"),
        (b'<g style="fill:none; background-image:none"></g>', "styles with 'background-image'"),
        (b'<path style="filter:none" d="M0 0"/>', "styles with 'filter'"),
    ],
)
def test_a_style_kicad_s_plotter_does_not_write_is_never_passed_through(
    made: Run, kicad: Kicad, styled: bytes, said: str
) -> None:
    """Refused in the command, before the screen's rule is asked: nothing is written."""
    hostile = KICAD_S_OWN.replace(b"</svg>", styled + b"</svg>")
    assert said in _not_pictured(made, kicad, StandIn({f"{STEM}.svg": hostile}))


def test_the_picture_written_carries_no_style(made: Run, kicad: Kicad) -> None:
    assert KICAD_S_OWN.count(b' style="') > 30
    _run(made, kicad, StandIn())
    assert b"style" not in _picture(made).read_bytes()


def test_a_picture_that_cannot_be_made_again_leaves_the_earlier_one_as_it_was(
    made: Run, kicad: Kicad
) -> None:
    _run(made, kicad, StandIn())
    kept = tree_of(made.run_dir)
    (line,) = _run(made, kicad, StandIn(code=1)).lines
    assert line.change == "not pictured"
    assert tree_of(made.run_dir) == kept


# -- the command --------------------------------------------------------------------------------


def _command(
    monkeypatch: pytest.MonkeyPatch, kicad: Kicad, runner: StandIn, argv: list[str]
) -> int:
    monkeypatch.setattr(run, "found", lambda root: kicad)
    monkeypatch.setattr(kicad_module, "default_runner", lambda: runner)
    return run.main(argv)


def test_the_command_says_what_it_made_and_ends_with_zero(
    made: Run, kicad: Kicad, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    status = _command(
        monkeypatch, kicad, StandIn(), [str(made.run_dir), "--kicad-root", str(kicad.root)]
    )
    said = capsys.readouterr().out
    assert status == 0
    assert f"made after the run by KiCad {VERSION}" in said
    assert f"{MODULE}/{STEM}.kicad_sch: made" in said and "1 pictured, 0 not pictured." in said
    assert _picture(made).read_bytes() == PICTURE


def test_a_run_whose_last_log_line_was_cut_mid_write_is_pictured_by_the_command(
    made: Run, kicad: Kicad, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    # A run killed while it wrote a line: the command reads the whole lines before it, as the
    # run's own reader does, and pictures what they merged; it does not refuse the run.
    with (made.run_dir / "events.jsonl").open("a") as handle:
        handle.write('{"kind": "merged", "subtask_id": "t3", "merge_co')
    status = _command(
        monkeypatch, kicad, StandIn(), [str(made.run_dir), "--kicad-root", str(kicad.root)]
    )
    said = capsys.readouterr()
    assert (status, said.err) == (0, "")
    assert f"{MODULE}/{STEM}.kicad_sch: made" in said.out
    assert _picture(made).read_bytes() == PICTURE


def test_the_command_s_data_names_each_schematic_and_ends_with_one_when_one_is_not_made(
    made: Run, kicad: Kicad, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    argv = [str(made.run_dir), "--kicad-root", str(kicad.root), "--json"]
    status = _command(monkeypatch, kicad, StandIn(code=1), argv)
    told = json.loads(capsys.readouterr().out)
    assert status == told["exit_status"] == 1
    assert told["kicad_version"] == VERSION and told["lock_asked"] is True
    (line,) = told["schematics"]
    assert (line["module"], line["change"], line["picture"]) == (MODULE, "not pictured", None)
    assert "ended with an error" in line["reason"]


def test_the_command_refuses_with_two_and_a_sentence(
    made: Run,
    kicad: Kicad,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    monkeypatch.delenv(kicad_module.ROOT_VARIABLE, raising=False)
    assert run.main([str(made.run_dir)]) == 2
    assert "name the provisioned KiCad root" in json.loads(capsys.readouterr().err)["error"]
    # A folder that is no provisioned KiCad root.
    assert run.main([str(made.run_dir), "--kicad-root", str(tmp_path)]) == 2
    assert "is not a provisioned KiCad root" in json.loads(capsys.readouterr().err)["error"]
    argv = [str(tmp_path), "--kicad-root", str(kicad.root)]
    assert _command(monkeypatch, kicad, StandIn(), argv) == 2
    assert "holds no events.jsonl" in json.loads(capsys.readouterr().err)["error"]
    assert not (made.run_dir / "schematics").exists()


def test_the_root_is_taken_from_the_variable_when_no_option_names_it(
    made: Run, kicad: Kicad, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked: list[Path] = []
    monkeypatch.setenv(kicad_module.ROOT_VARIABLE, str(kicad.root))

    def found(root: Path) -> Kicad:
        asked.append(root)
        return kicad

    monkeypatch.setattr(run, "found", found)
    monkeypatch.setattr(kicad_module, "default_runner", lambda: StandIn())
    assert run.main([str(made.run_dir)]) == 0
    assert asked == [kicad.root]


def test_the_module_is_run_by_its_name() -> None:
    """``python -m physgate.build.schematics`` reaches the command: the package has a main."""
    main_file = Path(run.__file__).with_name("__main__.py").read_text()
    assert "from physgate.build.schematics.run import main" in main_file
    assert "sys.exit(main(sys.argv[1:]))" in main_file
