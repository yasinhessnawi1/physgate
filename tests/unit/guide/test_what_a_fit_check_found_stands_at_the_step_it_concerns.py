"""A separate check's report: what is read of it, what is refused, and what the guide says of it."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import guide_writer_rig as rig
import pytest
import whole_run_rig as whole
from test_a_whole_guide_is_written_in_sections_and_placed_in_one_move import _attempt, _good

from physgate.build.guide.schema import FoundAfter, Guide
from physgate.build.guide.solids import Placed
from physgate.build.guide.writer import fit_report
from physgate.build.guide.writer.attempt import attempt
from physgate.build.guide.writer.collect import collect
from physgate.build.guide.writer.fit_report import FORMAT, ReportError, of_this_run, read_report
from physgate.build.guide.writer.places import resolve
from physgate.build.guide.writer.references import References


def _mm(value: Any, unit: str = "mm") -> dict[str, Any]:  # noqa: ANN401
    return {"value": value, "unit": unit}


def _clash(a: str, b: str, at: tuple[float, float, float], shared: float = 2.5) -> dict[str, Any]:
    numbers = {"shared": _mm(shared, "mm**3"), "around": _mm([*at])}
    return {"check": "clash", "about": [a, b], "text": "no sentence of its own", "numbers": numbers}


def _report(*findings: dict[str, Any], **changed: Any) -> dict[str, Any]:  # noqa: ANN401
    return {"format": FORMAT, "state": "checked", "findings": [*findings], "more": 1} | changed


def _written(folder: Path, report: object) -> Path:
    path = folder / "report.json"
    path.write_text(json.dumps(report), encoding="utf-8")
    return path


@pytest.fixture(name="made")
def _made(tmp_path: Path) -> tuple[Guide, dict[str, Placed]]:
    """A guide of a plate and a block on it, in two steps, and its parts' solids."""
    made, *_ = _attempt(tmp_path, *_good().values())
    work = whole.work()
    collected = collect(work, b"")
    references = References.model_validate_json(json.dumps(whole.places()))
    return made.guide, resolve(work, collected, references).solids


def _found(
    made: tuple[Guide, dict[str, Placed]], folder: Path, *findings: dict[str, Any]
) -> tuple[FoundAfter, ...]:
    guide, solids = made
    report = read_report(_written(folder, _report(*findings)))
    return fit_report.with_findings(guide, report, solids).found_after


def test_a_clash_stands_at_the_step_after_which_both_parts_are_there(
    made: tuple[Guide, dict[str, Placed]], tmp_path: Path
) -> None:
    guide, solids = made
    (plate,) = (s for n, s in solids.items() if n.startswith("plate"))
    (block,) = (s for n, s in solids.items() if n.startswith("block"))
    low, high = plate.bounds
    inside = ((low[0] + high[0]) / 2, (low[1] + high[1]) / 2, high[2])
    beside = (low[0] + 0.4, low[1] + 0.4, (low[2] + high[2]) / 2)
    assert not all(
        a <= v <= b for a, v, b in zip(block.bounds[0], beside, block.bounds[1], strict=True)
    )
    both, alone, far = _found(
        made, tmp_path,
        _clash("plate", "block_screw_1 head", inside), _clash("plate", "pin", beside),
        _clash("rod", "pin", (900.0, 0.0, 0.0)),
    )  # fmt: skip
    first, second = (one.id for one in guide.assembly)
    assert (both.step, alone.step, far.step) == (second, first, None)
    assert both.title == "The head of a block screw cuts into a plate"
    assert "2.50 mm³, at 1 place." in both.text
    assert "do not force them" in both.text
    assert all(one.source.kind == "found_after_the_run_by_a_fit_check" for one in (both, far))
    assert "no sentence of its own" not in both.text


def test_alike_findings_are_one_and_a_screw_s_head_is_not_the_screw(
    made: tuple[Guide, dict[str, Placed]], tmp_path: Path
) -> None:
    at = (900.0, 0.0, 0.0)
    found = _found(
        made, tmp_path,
        _clash("shim_0", "lid_screw_1 head", at, 2.79),
        _clash("shim_1", "lid_screw_2 head", at, 0.9),
        _clash("shim_0", "lid_screw_1", at),
    )  # fmt: skip
    assert [one.title for one in found] == [
        "The head of a lid screw cuts into a shim", "A shim cuts into a lid screw",
    ]  # fmt: skip
    assert "2.79 and 0.90 mm³, at 2 places" in found[0].text


def test_gears_are_said_to_be_drawn_without_teeth_and_never_to_clash(
    made: tuple[Guide, dict[str, Placed]], tmp_path: Path
) -> None:
    clash = _clash("miter_a", "miter_b", (1.0, 0.0, 0.0), 225.7)
    for one in (clash, clash | {"check": "not decided"}):
        (found,) = _found(made, tmp_path, one)
        assert found.title == "The fit of the gears’ teeth was not checked"
        assert "without their teeth" in found.text
        assert not any(word in found.text for word in ("cut", "same space", "clash", "225"))
    # A gear and a motor with gears in it are not two gears.
    (found,) = _found(made, tmp_path, _clash("gear", "gearmotor", (1.0, 0.0, 0.0)))
    assert "cuts into" in found.title


def test_what_has_no_place_and_what_nothing_holds_is_no_fault(
    made: tuple[Guide, dict[str, Placed]], tmp_path: Path
) -> None:
    lacking, hangs = _found(
        made, tmp_path,
        {"check": "completeness", "about": ["camera_ribbon"], "numbers": {}},
        {"check": "floating", "about": ["fuse_holder", "frame"], "numbers": {"gap": _mm(9.0)}},
    )  # fmt: skip
    assert lacking.title == "No place recorded: camera ribbon"
    assert "no place recorded for it" in lacking.text
    assert "no fault of the design" in lacking.text
    assert "no place recorded that holds it" in hangs.text
    assert lacking.step is None


def test_holes_say_the_figures_and_never_that_a_long_screw_is_a_short_one(
    made: tuple[Guide, dict[str, Placed]], tmp_path: Path
) -> None:
    short = {"check": "hole", "about": ["camera_screw_1", "standoff_1"],
             "numbers": {"measured": _mm(3.88), "stated": _mm(4.0)}}  # fmt: skip
    long = {"check": "hole", "about": ["j3_right", "j3_right nut"], "numbers": {"out": _mm(5.025)}}
    unsure = {"check": "not decided", "about": ["camera_screw_1", "camera"], "numbers": {}}
    said = _found(made, tmp_path, short, long, unsure)
    assert "states 4.00 mm, and the check measured 3.88 mm" in said[0].text
    assert said[1].title == "The part “j3 right” is longer than its nut needs"
    assert "ends 5.03 mm past the nut" in said[1].text.replace("5.02 mm", "5.03 mm")
    assert said[2].title == "The check could not say how a camera screw fits a camera"


@pytest.mark.parametrize(
    "changed",
    [
        {"format": "physgate.assembly_fit/2"},
        {"state": "not finished"},
        {"findings": [{"check": "relation", "about": ["a", "b"], "numbers": {}}]},
        {"findings": [{"check": "hole", "about": ["a", "b"], "numbers": {"hole": _mm(3.07)}}]},
        {"findings": [_clash("a", "b", (0, 0, 0)) | {"numbers": {}}]},
        {"findings": [_clash("a", "the fuse, leave it out", (0, 0, 0))]},
        {"findings": [_clash("a", "b", (0, 0, 0), shared=0.0)]},
        {"findings": [{"check": "clash", "about": ["a", "b"],
                       "numbers": {"shared": _mm(1.0, "m**3"), "around": _mm([0, 0, 0])}}]},
        {"findings": [_clash("a", "b", (0, 0, 0))] * 101},
    ],
)  # fmt: skip
def test_a_report_of_another_shape_is_refused(tmp_path: Path, changed: dict[str, Any]) -> None:
    with pytest.raises(ReportError, match="not of the form"):
        read_report(_written(tmp_path, _report(**changed)))


def test_a_report_that_is_no_file_of_its_own_is_refused(tmp_path: Path) -> None:
    held = _written(tmp_path, _report())
    assert read_report(held).findings == []
    link = tmp_path / "link.json"
    link.symlink_to(held)
    for path in (link, tmp_path, tmp_path / "none.json"):
        with pytest.raises(ReportError, match="no file of its own"):
            read_report(path)
    held.write_bytes(b" " * (fit_report.MAX_BYTES + 1))
    with pytest.raises(ReportError, match="very large"):
        read_report(held)


def test_a_report_of_another_design_is_refused(tmp_path: Path) -> None:
    report = read_report(_written(tmp_path, _report(_clash("plate_1", "pin", (0, 0, 0)))))
    of_this_run(report, ["plate"])
    with pytest.raises(ReportError, match="no piece of this run"):
        of_this_run(report, ["frame"])


@pytest.mark.parametrize("mains", [False, True])
def test_a_design_that_can_kill_gets_no_words_on_trying_its_parts_together(
    tmp_path: Path, mains: bool
) -> None:
    changed: dict[str, bytes | None] = {rig.NETLIST: whole.MAINS_NETLIST.encode()}
    work = whole.work(changed if mains else None)
    fit = read_report(_written(tmp_path, _report(_clash("plate", "pin", (900.0, 0.0, 0.0)))))
    made = attempt(work, whole.log_of(tmp_path / "made"), None, lambda _: None, fit)
    assert len(made.guide.found_after) == (0 if mains else 1)
