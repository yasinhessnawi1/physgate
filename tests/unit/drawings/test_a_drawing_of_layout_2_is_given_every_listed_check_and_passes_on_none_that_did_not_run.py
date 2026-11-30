"""A drawing of layout 2 is given every listed check module, and passes on none that did not run.

The checker gives a record of layout 1 its five checks and nothing else. A record of layout 2
gets those five and then the lines of every check module the checker lists by name. Every module
is asked whatever another found; one that is not in this version, or that answers with lines
that are not its own, fails each of its lines. The exit status is as it was: stale is answered
first, a failing line is 1, and only every line passing is 0.
"""

from __future__ import annotations

import importlib
import json
from pathlib import Path
from typing import Any

import pytest
from drawing_helpers import FIXTURE, Copy, all_pass_but
from layout_2_helpers import PACKAGE, StandIns, as_layout_2

from physgate.build.drawings import check as checker
from physgate.build.drawings.check import (
    CHECKS,
    CHECKS_V2,
    EXIT_FAILS,
    EXIT_PASSES,
    EXIT_STALE,
    FEATURE_CHECKS,
    Context,
    Finding,
    digest_problem,
    exit_status,
    read_beside,
)
from physgate.build.drawings.record import DrawingRecordV2, entry_of
from physgate.cli import main

LISTED = ("datum", "holes", "fits", "pmi")
OTHER_HASH = "sha256:" + "0" * 64


def _verdicts(findings: tuple[Finding, ...]) -> dict[str, str]:
    return {finding.check: finding.verdict for finding in findings}


def _all_nine(**changed: str) -> dict[str, str]:
    held = all_pass_but() | dict.fromkeys(LISTED, "passes")
    return held | {name.replace("_", " "): verdict for name, verdict in changed.items()}


def test_the_lines_of_layout_2_are_layout_1_s_five_and_then_each_module_s_own() -> None:
    assert CHECKS == ("part", "file", "views", "title block", "dimensions")
    assert FEATURE_CHECKS == (
        ("check_features", ("datum", "holes")),
        ("check_fits", ("fits",)),
        ("check_pmi", ("pmi",)),
    )
    assert (*CHECKS, *LISTED) == CHECKS_V2
    assert len(set(CHECKS_V2)) == len(CHECKS_V2)


def test_a_drawing_of_layout_1_is_given_its_five_checks_and_no_listed_module(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    stand_ins = StandIns(monkeypatch)
    stand_ins.put_all(check_fits=("fits",))
    held = Copy(tmp_path / "drawing")
    findings = held.check()
    assert tuple(finding.check for finding in findings) == CHECKS
    assert _verdicts(findings) == all_pass_but()
    assert stand_ins.asked == []
    assert exit_status(findings) == EXIT_PASSES


def test_a_listed_module_that_is_not_in_this_version_fails_its_lines_in_words(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    stand_ins = StandIns(monkeypatch)
    stand_ins.put("check_features")
    stand_ins.put("check_pmi")
    monkeypatch.setitem(__import__("sys").modules, f"{PACKAGE}.check_fits", None)
    held = as_layout_2(Copy(tmp_path / "drawing"))
    findings = held.check()
    assert tuple(finding.check for finding in findings) == CHECKS_V2
    assert _verdicts(findings) == _all_nine(fits="fails")
    assert stand_ins.asked == ["check_features", "check_pmi"]
    assert held.message("fits") == (
        "the check_fits module is not built in this version, so this is not checked"
    )
    assert exit_status(findings) == EXIT_FAILS


def test_with_no_listed_module_a_drawing_of_layout_2_fails_all_four_and_keeps_its_five(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for module, _lines in FEATURE_CHECKS:
        monkeypatch.setitem(__import__("sys").modules, f"{PACKAGE}.{module}", None)
    held = as_layout_2(Copy(tmp_path / "drawing"))
    findings = held.check()
    assert _verdicts(findings) == all_pass_but() | dict.fromkeys(LISTED, "fails")
    assert exit_status(findings) == EXIT_FAILS


def test_a_drawing_of_layout_2_passes_when_every_line_of_every_module_passes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    stand_ins = StandIns(monkeypatch)
    stand_ins.put_all()
    held = as_layout_2(Copy(tmp_path / "drawing"))
    findings = held.check()
    assert _verdicts(findings) == _all_nine()
    assert [finding.message for finding in findings[len(CHECKS) :]] == [
        f"{line} as stood in" for line in LISTED
    ]
    assert exit_status(findings) == EXIT_PASSES


@pytest.mark.parametrize(
    ("module", "line"),
    [("check_features", "datum"), ("check_features", "holes"), ("check_fits", "fits")],
)
def test_one_failing_line_fails_alone_and_every_module_after_it_is_still_asked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, module: str, line: str
) -> None:
    stand_ins = StandIns(monkeypatch)
    stand_ins.put_all(**{module: (line,)})
    held = as_layout_2(Copy(tmp_path / "drawing"))
    findings = held.check()
    assert _verdicts(findings) == _all_nine(**{line: "fails"})
    assert stand_ins.asked == ["check_features", "check_fits", "check_pmi"]
    assert exit_status(findings) == EXIT_FAILS


def test_a_failing_first_check_does_not_keep_the_listed_modules_from_being_asked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    stand_ins = StandIns(monkeypatch)
    stand_ins.put_all()
    held = as_layout_2(Copy(tmp_path / "drawing"))
    held.svg.unlink()
    findings = held.check()
    assert _verdicts(findings) == _all_nine(
        file="fails", views="fails", title_block="fails", dimensions="fails"
    )
    assert stand_ins.asked == ["check_features", "check_fits", "check_pmi"]


def test_a_stale_drawing_of_layout_2_is_answered_stale_whatever_a_module_found(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    stand_ins = StandIns(monkeypatch)
    stand_ins.put_all(check_pmi=("pmi",))
    held = as_layout_2(Copy(tmp_path / "drawing"))
    held.part_record(lambda part: part.update(geometry_hash=OTHER_HASH))
    findings = held.check()
    assert _verdicts(findings) == _all_nine(part="stale", pmi="fails")
    assert exit_status(findings) == EXIT_STALE


def test_a_module_is_handed_the_records_as_read_and_where_the_drawing_s_files_are(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    stand_ins = StandIns(monkeypatch)
    stand_ins.put_all()
    held = as_layout_2(Copy(tmp_path / "drawing"))
    held.check()
    assert len(stand_ins.handed) == len(FEATURE_CHECKS)
    for context in stand_ins.handed:
        assert isinstance(context, Context)
        assert type(context.record) is DrawingRecordV2
        assert [hole.id for hole in context.record.holes] == ["h1", "h2", "h3", "h4"]
        assert context.part.part == "plate"
        assert (context.drawing, context.part_record) == (held.drawing, held.part)
        assert context.svg.data == held.svg.read_bytes()
        assert context.svg.root is not None
        assert context.svg.problem is None
        assert context.projection.told is not None
        assert context.projection.told.geometry_hash == context.record.geometry_hash


WRONG_ANSWERS: dict[str, tuple[dict[str, Any], str]] = {
    "names other lines than its own": (
        {"names": ("fits", "more")},
        "the check_fits module's lines are fits, and it names the lines fits, more",
    ),
    "names no line": (
        {"names": ()},
        "the check_fits module's lines are fits, and it names the lines none",
    ),
    "answers nothing": (
        {"answer": lambda _context: ()},
        "the check_fits module's lines are fits, and it answered nothing",
    ),
    "answers another module's line": (
        {"answer": lambda _context: (Finding("pmi", "passes", "said"),)},
        "the check_fits module's lines are fits, and it answered pmi",
    ),
    "answers its line twice": (
        {
            "answer": lambda _context: (
                Finding("fits", "passes", "a"),
                Finding("fits", "fails", "b"),
            )
        },
        "the check_fits module's lines are fits, and it answered fits, fits",
    ),
    "answers stale": (
        {"answer": lambda _context: (Finding("fits", "stale", "said"),)},
        "the check_fits module's lines are fits, and it answered fits stale, and only the part "
        "check reads stale",
    ),
    "answers a verdict nobody has": (
        {"answer": lambda _context: (Finding("fits", "fine", "said"),)},  # type: ignore[arg-type]
        "it answered fits fine, and only the part check reads stale",
    ),
    "answers a list": (
        {"answer": lambda _context: [Finding("fits", "passes", "said")]},
        "it did not answer with a verdict for each line",
    ),
    "answers words": (
        {"answer": lambda _context: ("passes",)},
        "it did not answer with a verdict for each line",
    ),
    "answers true": (
        {"answer": lambda _context: True},
        "it did not answer with a verdict for each line",
    ),
}


@pytest.mark.parametrize("case", sorted(WRONG_ANSWERS))
def test_a_module_that_answers_anything_but_its_own_lines_fails_them(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, case: str
) -> None:
    how, said = WRONG_ANSWERS[case]
    stand_ins = StandIns(monkeypatch)
    stand_ins.put_all()
    stand_ins.put("check_fits", **how)
    held = as_layout_2(Copy(tmp_path / "drawing"))
    findings = held.check()
    assert tuple(finding.check for finding in findings) == CHECKS_V2
    assert _verdicts(findings) == _all_nine(fits="fails")
    assert said in held.message("fits")
    assert exit_status(findings) == EXIT_FAILS


def test_a_module_that_is_there_and_lacks_something_else_is_a_fault_not_a_module_not_built(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    stand_ins = StandIns(monkeypatch)
    stand_ins.put_all()
    real = importlib.import_module

    def lacking(name: str, package: str | None = None) -> object:
        if name == f"{PACKAGE}.check_fits":
            raise ModuleNotFoundError("No module named 'something_else'", name="something_else")
        return real(name, package)

    monkeypatch.setattr(importlib, "import_module", lacking)
    held = as_layout_2(Copy(tmp_path / "drawing"))
    with pytest.raises(ModuleNotFoundError, match="something_else"):
        held.check()


def test_only_a_listed_name_is_ever_looked_for(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    looked_for: list[str] = []
    real = importlib.import_module

    def watched(name: str, package: str | None = None) -> object:
        looked_for.append(name)
        return real(name, package)

    stand_ins = StandIns(monkeypatch)
    stand_ins.put_all()
    monkeypatch.setattr(importlib, "import_module", watched)
    as_layout_2(Copy(tmp_path / "drawing")).check()
    assert [name for name in looked_for if name.startswith(PACKAGE)] == [
        f"{PACKAGE}.check_features",
        f"{PACKAGE}.check_fits",
        f"{PACKAGE}.check_pmi",
    ]


def test_the_command_prints_a_line_for_each_of_the_nine_and_exits_as_the_lines_say(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    stand_ins = StandIns(monkeypatch)
    stand_ins.put_all(check_features=("datum",))
    held = as_layout_2(Copy(tmp_path / "drawing"))
    assert main(["drawing", "check", str(held.drawing), str(held.part)]) == EXIT_FAILS
    lines = capsys.readouterr().out.splitlines()
    table = [line for line in lines if line.split("  ")[0].strip() in CHECKS_V2]
    assert [line[:19] for line in table] == [
        "part         PASSES",
        "file         PASSES",
        "views        PASSES",
        "title block  PASSES",
        "dimensions   PASSES",
        "datum        FAILS ",
        "holes        PASSES",
        "fits         PASSES",
        "pmi          PASSES",
    ]
    assert "9 checks: a check fails." in lines
    assert main(["drawing", "check", str(held.drawing), str(held.part), "--json"]) == EXIT_FAILS
    data = json.loads(capsys.readouterr().out)
    assert [entry["check"] for entry in data["checks"]] == list(CHECKS_V2)
    assert data["exit_status"] == EXIT_FAILS


def test_the_committed_drawing_s_check_prints_what_it_printed_before_layout_2(
    capsys: pytest.CaptureFixture[str],
) -> None:
    drawing, part = FIXTURE / "plate.drawing.json", FIXTURE / "plate.result.json"
    assert main(["drawing", "check", str(drawing), str(part)]) == EXIT_PASSES
    lines = capsys.readouterr().out.splitlines()
    assert lines[4:9] == [
        "part         PASSES  made from the part as its record now stands: "
        "sha256:ff88fca266977bd1de7ea23c66e94b95492e4b3d1f976f49ca4521dac68dd151, from "
        "exports/plate.step",
        "file         PASSES  plate.svg and plate.projection.json are the files the record names, "
        "by sha256; the projection is of the record's hash, libraries and lines",
        "views        PASSES  front, top, side, isometric: each draws its lines",
        "title block  PASSES  part, units, scale, geometry_hash, drawn_from, projection, "
        "generator: each shown as recorded",
        "dimensions   PASSES  each the part's bounding box rounded half up to 0.1 mm: length_x "
        "110.0 mm (part 110.0 mm), width_y 60.0 mm (part 60.0 mm), height_z 3.0 mm (part 3.0 mm)",
    ]
    assert lines[9:11] == ["", "5 checks: every check passes."]
    assert len(lines) == 12


def test_a_file_beside_the_record_is_read_whole_and_never_through_a_link(tmp_path: Path) -> None:
    held = Copy(tmp_path / "drawing")
    (held.root / "beside.step").write_bytes(b"ISO-10303-21;")
    assert read_beside(held.drawing, "beside.step").data == b"ISO-10303-21;"
    assert read_beside(held.drawing, "beside.step").problem is None

    missing = read_beside(held.drawing, "absent.step")
    assert (missing.data, missing.problem) == (
        None,
        "the file absent.step is not there beside the record",
    )

    (tmp_path / "outside.step").write_bytes(b"outside")
    (held.root / "linked.step").symlink_to(tmp_path / "outside.step")
    linked = read_beside(held.drawing, "linked.step")
    assert (linked.data, linked.problem) == (
        None,
        "the file linked.step is not there beside the record",
    )

    (held.root / "folder.step").mkdir()
    assert read_beside(held.drawing, "folder.step").data is None

    at_limit = read_beside(held.drawing, "beside.step", limit=13)
    assert at_limit.data == b"ISO-10303-21;"
    over = read_beside(held.drawing, "beside.step", limit=12)
    assert (over.data, over.problem) == (None, "the file beside.step is over 12 bytes")


def test_a_file_s_bytes_are_held_to_the_size_and_digest_the_record_names() -> None:
    named = entry_of(b"the bytes", "beside.step")
    assert digest_problem(named, b"the bytes") is None
    said = digest_problem(named, b"the bytez")
    assert said is not None
    assert said.startswith("beside.step is not the file the record names: it holds 9 bytes")
    assert digest_problem(named, b"the bytes and more") is not None
    assert checker.SvgRead is checker._Svg  # noqa: SLF001 - the name a check module is handed
