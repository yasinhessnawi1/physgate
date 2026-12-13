"""``physgate drawing`` says what it leaves out, its check only reads, and make refuses early.

The help of each action says the drawing is shown, not measured, and names what is not in it.
``check`` prints a verdict per line (or the same as data), writes nothing, and refuses a record
it cannot read. ``make`` refuses a STEP file that is not the one the part's record names before
any kernel is asked, and refuses without a provisioned tool environment; ``example-part``
refuses a length outside its range. None of these rows needs the kernel.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest
from drawing_helpers import PLATE_HASH, Copy, module_with_step

from physgate.build.drawings import position
from physgate.build.drawings.check import EXIT_PASSES, EXIT_REFUSED, EXIT_STALE
from physgate.build.drawings.kernel import ENVIRONMENT_VARIABLE
from physgate.cli import main

OTHER_HASH = "sha256:" + "0" * 64
LEFT_OUT = ("AP242", "ISO 286", "geometric tolerances", "assembly manual", "a PDF")


def _help(capsys: pytest.CaptureFixture[str], action: str) -> str:
    with pytest.raises(SystemExit):
        main(["drawing", action, "--help"])
    return " ".join(capsys.readouterr().out.split())


@pytest.mark.parametrize("action", ["make", "check"])
def test_the_help_states_the_limit_of_the_fit_table_s_edition_and_of_the_position_rule(
    capsys: pytest.CaptureFixture[str], action: str
) -> None:
    said = _help(capsys, action)
    assert "values agree with the 2010 text in all 100 cells, read from an uploaded copy" in said
    assert "transcribed from a secondary source" in said
    # The help's lines are folded, at a hyphen too: the limit is held by its unhyphenated ends.
    limit = " ".join(position.LIMIT.split())
    assert limit[:120] in said and limit[-90:] in said
    assert "RUNOUT_ZONE_DEFINITION" in said and "they mean nothing here" in said
    assert "('7' for IT7)" in said and "no independent reader was tried" in said
    assert "is refused whole" in said
    assert "whether the drawing is released is the approval queue's to say" in said


@pytest.mark.parametrize("action", ["make", "check"])
def test_the_help_says_shown_not_measured_and_names_what_is_left_out(
    capsys: pytest.CaptureFixture[str], action: str
) -> None:
    said = _help(capsys, action)
    assert "shown, not measured" in said
    for left in LEFT_OUT:
        assert left in said, left
    assert "nothing here claims the drawing is fit to manufacture from" in said
    assert "never patched" in said


def test_the_check_help_says_what_check_defends_against_and_what_it_does_not(
    capsys: pytest.CaptureFixture[str],
) -> None:
    said = _help(capsys, "check")
    # What it holds the drawing to.
    for defended in (
        "a part that changed",
        "an SVG edited without its record",
        "a missing view or title field",
        "a dimension that does not match the part",
    ):
        assert defended in said, defended
    # The sheet is drawn again from the record and held to the SVG; the views are not projected
    # again, since that needs the kernel.
    assert "It draws the sheet again from the record and the projection file" in said
    assert "holds the SVG to it byte for byte" in said
    assert "does not project the views again" in said
    for undefended in (
        "a projection file and its record edited together and their digests written again",
        "a view of another part with the same numbers of lines",
        "a label or a title that says another projection than the lines are drawn in",
    ):
        assert undefended in said, undefended


def test_the_check_help_names_what_the_record_holds_and_check_does_not_read(
    capsys: pytest.CaptureFixture[str],
) -> None:
    said = _help(capsys, "check")
    assert (
        "recorded and not checked: the record's shown and left_out words and the sheet's name"
        in said
    )


def test_the_help_states_the_one_rounding_a_dimension_is_shown_and_checked_by(
    capsys: pytest.CaptureFixture[str],
) -> None:
    for action in ("make", "check"):
        said = _help(capsys, action)
        assert "rounded half up to 0.1 mm, so within 0.05 mm of it" in said, action


def test_check_prints_a_verdict_per_line_and_says_stale_plainly(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    copy = Copy(tmp_path / "d")
    assert main(["drawing", "check", str(copy.drawing), str(copy.part)]) == EXIT_PASSES
    said = capsys.readouterr().out.splitlines()
    rows = [line for line in said if line.split(" ")[0] in {"part", "file", "views", "title"}]
    rows += [line for line in said if line.startswith("dimensions ")]
    assert len(rows) == 5 and all("PASSES" in row for row in rows)

    copy.part_record(lambda part: part.update(geometry_hash=OTHER_HASH))
    assert main(["drawing", "check", str(copy.drawing), str(copy.part)]) == EXIT_STALE
    out = capsys.readouterr().out
    part = next(line for line in out.splitlines() if line.startswith("part "))
    assert "STALE" in part and PLATE_HASH in part and OTHER_HASH in part
    assert "the drawing is STALE" in out


def test_check_gives_the_same_verdicts_as_data(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    copy = Copy(tmp_path / "d")
    copy.part_record(lambda part: part.update(geometry_hash=OTHER_HASH))
    status = main(["drawing", "check", str(copy.drawing), str(copy.part), "--json"])
    told = json.loads(capsys.readouterr().out)
    assert status == told["exit_status"] == EXIT_STALE
    assert [c["verdict"] for c in told["checks"]] == ["stale", *["passes"] * 4]
    assert "fit to manufacture" in told["left_out"]


def _tree_of(root: Path) -> dict[str, tuple[str, int]]:
    return {
        str(p.relative_to(root)): (hashlib.sha256(p.read_bytes()).hexdigest(), p.stat().st_mtime_ns)
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }


def test_check_writes_nothing(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    copy = Copy(tmp_path / "d")
    before = _tree_of(tmp_path)
    main(["drawing", "check", str(copy.drawing), str(copy.part)])
    main(["drawing", "check", str(copy.drawing), str(copy.part), "--json"])
    capsys.readouterr()
    assert _tree_of(tmp_path) == before


def test_check_refuses_a_record_it_cannot_read(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    copy = Copy(tmp_path / "d")
    copy.part_record(lambda part: part.update(kind="pair"))
    assert main(["drawing", "check", str(copy.drawing), str(copy.part)]) == EXIT_REFUSED
    out, err = capsys.readouterr()
    assert out == "" and "not one the geometry helper writes" in json.loads(err)["error"]
    assert main(["drawing", "check", str(tmp_path / "none.json"), str(copy.part)]) == EXIT_REFUSED


def test_make_refuses_a_step_file_that_is_not_the_part_s_before_the_kernel_is_asked(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    part = module_with_step(tmp_path, b"ISO-10303-21; changed", b"ISO-10303-21; recorded")
    out = tmp_path / "out"
    # The tool environment named is no environment at all: the refusal comes before it is used.
    tree = tmp_path / "no-environment"
    argv = ["drawing", "make", str(part), "--out", str(out), "--tool-environment", str(tree)]
    status = main(argv)
    assert status == EXIT_REFUSED
    error = json.loads(capsys.readouterr().err)["error"]
    assert "is not the file the part's record names" in error and "sha256" in error
    assert not out.exists()


def test_make_refuses_without_a_provisioned_tool_environment(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    part = module_with_step(tmp_path, b"ISO-10303-21; same", b"ISO-10303-21; same")
    out = tmp_path / "out"
    monkeypatch.delenv(ENVIRONMENT_VARIABLE, raising=False)
    assert main(["drawing", "make", str(part), "--out", str(out)]) == EXIT_REFUSED
    assert "--tool-environment" in json.loads(capsys.readouterr().err)["error"]
    empty = tmp_path / "empty"
    empty.mkdir()
    monkeypatch.setenv(ENVIRONMENT_VARIABLE, str(empty))
    assert main(["drawing", "make", str(part), "--out", str(out)]) == EXIT_REFUSED
    assert "not a provisioned tool environment" in json.loads(capsys.readouterr().err)["error"]
    assert not out.exists()


@pytest.mark.parametrize("length", ["10", "500", "nan"])
def test_example_part_refuses_a_length_outside_its_range(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, length: str
) -> None:
    module = tmp_path / "module"
    argv = ["drawing", "example-part", str(module), "--length", length]
    assert main([*argv, "--tool-environment", str(tmp_path)]) == EXIT_REFUSED
    assert "the plate's length is from 20 to 400 mm" in json.loads(capsys.readouterr().err)["error"]
    assert not module.exists()


@pytest.mark.parametrize("action", ["make", "check"])
def test_the_help_states_what_is_not_drawn_not_dimensioned_and_not_held_and_the_stamp(
    capsys: pytest.CaptureFixture[str], action: str
) -> None:
    said = _help(capsys, action)
    # A stepped hole refuses the part, as a stated limit.
    assert "two holes on one axis is refused whole" in said
    assert "a stepped hole (counterbore, countersink or spotface) is not drawn by this" in said
    # Only the box and the holes are dimensioned; anything else is named, with the origin.
    assert "Only the part's box and its holes are dimensioned" in said
    assert "its sheet and record name what is given no dimension" in said
    assert "a corner of the part's box, marked on the sheet" in said
    assert "need not be a point of it" in said
    # What no tolerance holds.
    assert "the pattern's place from the part's edges is held by no tolerance" in said
    # The stamp, and where the release state is shown.
    assert "Every sheet carries the words NOT FOR MANUFACTURE in its title block" in said
    assert "the sheet cannot say which it is" in said
    assert "the operator's page and the assembly manual show that state beside the sheet" in said
    # The declared size, and how files of the part are read.
    assert "A fit is looked up at the diameter the role declared" in said
    assert "is no regular file or is over 64 MiB" in said


def test_the_check_help_states_the_limit_of_every_file_it_reads(
    capsys: pytest.CaptureFixture[str],
) -> None:
    said = _help(capsys, "check")
    assert "No file is read through a symbolic link" in said
    assert "8 MiB for a record, a declaration, a projection or an SVG, 64 MiB for a STEP file" in (
        said
    )
