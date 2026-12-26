"""A separate check's report: what is read of it, what is refused, and what the guide says of it."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import guide_writer_rig as rig
import pytest
import whole_run_rig as whole
from assembly_records import helper
from test_a_whole_guide_is_written_in_sections_and_placed_in_one_move import _attempt, _good

from physgate.build.guide.schema import MOST_LINES, FoundAfter, Guide
from physgate.build.guide.solids import Placed
from physgate.build.guide.writer import fit_report
from physgate.build.guide.writer.attempt import attempt
from physgate.build.guide.writer.collect import collect
from physgate.build.guide.writer.fit_report import FORMAT, ReportError, of_this_run, read_report
from physgate.build.guide.writer.places import resolve
from physgate.build.guide.writer.references import References

#: The fit check's own files, each before what needs it.
HELPERS_IN_ORDER = (
    "result_file",
    "assembly_numbers",
    "fastener_table",
    "geometry",
    "assembly_record",
    "assembly_solids",
    "assembly_relations",
    "assembly_fit",
)


def _mm(value: Any, unit: str = "mm") -> dict[str, Any]:  # noqa: ANN401
    return {"value": value, "unit": unit}


def _clash(a: str, b: str, at: tuple[float, float, float], shared: float = 2.5) -> dict[str, Any]:
    numbers = {"shared": _mm(shared, "mm**3"), "around": _mm([*at])}
    return {"check": "clash", "about": [a, b], "text": "no sentence of its own", "numbers": numbers}


_GEARS = (
    "they are stated to be gears this check cannot judge, with crossing axes or teeth that are "
    "shifted or not drawn (a miter pair)"
)
_NO_PLACE = " is on the parts list (1): no place recorded, so nothing about it was checked."


def _pair(a: str, b: str, why: str | None = _GEARS) -> dict[str, Any]:
    return {"a": a, "b": b, "poses": ["home"], "result": "not decided", "why": why, "gap": None}


def _report(*findings: dict[str, Any], **changed: Any) -> dict[str, Any]:  # noqa: ANN401
    held = {"format": FORMAT, "state": "checked", "findings": [*findings], "more": 1}
    return held | {"files": [_read_of(PLATE)]} | changed


PLATE = "modules/mechanical/exports/plate.step"


def _read_of(name: str) -> dict[str, str]:
    """What the check says of a file of the run it read."""
    return {"file": name, "sha256": hashlib.sha256(whole.work().read(name)).hexdigest()}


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
    made: tuple[Guide, dict[str, Placed]],
    folder: Path,
    *findings: dict[str, Any],
    **more: Any,  # noqa: ANN401
) -> tuple[FoundAfter, ...]:
    guide, solids = made
    report = read_report(_written(folder, _report(*findings, **more)))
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
    assert "Do not force them" in both.text
    assert all(one.source.kind == "found_after_the_run_by_a_fit_check" for one in (both, far))
    assert "no sentence of its own" not in both.text


def test_a_step_at_which_something_clashes_asks_about_it_before_its_work(
    made: tuple[Guide, dict[str, Placed]], tmp_path: Path
) -> None:
    guide, solids = made
    clash = _clash("plate", "pin", (0.0, 0.0, 0.0))
    held = fit_report.with_findings(guide, read_report(_written(tmp_path, _report(clash))), solids)
    at = held.found_after[0].step
    (before,) = [one for one in guide.assembly if one.id == at]
    (step,) = [one for one in held.assembly if one.id == at]
    assert step.stops
    assert step.text[0] == fit_report.FOUND_HERE
    assert [one.startswith("Stop here.") for one in step.text] == [True] + [False] * len(
        before.text
    )
    # A step that is full already asks it in its first line all the same.
    full = tuple(f"Line {n}." for n in range(MOST_LINES))
    asked = fit_report._asked_first(full)
    assert len(asked) == MOST_LINES
    assert asked[0] == f"{fit_report.FOUND_HERE} Line 0."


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


def test_only_a_mesh_the_report_states_makes_two_parts_gears(
    made: tuple[Guide, dict[str, Placed]], tmp_path: Path
) -> None:
    clash = _clash("wheel_a", "wheel_b", (1.0, 0.0, 0.0), 225.7)
    unsure = clash | {"check": "not decided"}
    (found,) = _found(made, tmp_path, unsure, pairs=[_pair("wheel_b", "wheel_a")])
    assert found.what == "gears"
    assert found.title == "The fit of the gears’ teeth was not checked"
    assert not any(word in found.text for word in ("cut", "same space", "clash", "225"))
    # A clash that is left beside a stated mesh is a clash: the mesh does not cover it.
    (found,) = _found(made, tmp_path, clash, pairs=[_pair("wheel_a", "wheel_b")])
    assert found.what == "clash"


@pytest.mark.parametrize(
    "names", [("miter_a", "miter_b"), ("gear_cover", "gear"), ("pinion", "bevel_gear")]
)
def test_a_word_like_gear_in_a_name_excuses_no_overlap(
    made: tuple[Guide, dict[str, Placed]], tmp_path: Path, names: tuple[str, str]
) -> None:
    clash = _clash(*names, (1.0, 0.0, 0.0), 225.7)
    (found,) = _found(made, tmp_path, clash, pairs=[_pair(*names, "a slot of no known depth")])
    assert found.what == "clash"
    assert "cuts into" in found.title
    (found,) = _found(made, tmp_path, clash | {"check": "not decided"}, pairs=[_pair(*names, None)])
    assert found.what == "not_decided"


def test_what_has_no_place_and_what_nothing_holds_is_no_fault(
    made: tuple[Guide, dict[str, Placed]], tmp_path: Path
) -> None:
    lacking, hangs = _found(
        made, tmp_path,
        {"check": "completeness", "about": ["camera_ribbon"], "numbers": {},
         "text": f"camera_ribbon{_NO_PLACE}"},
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
        {"findings": [{"check": "of another day", "about": ["a", "b"], "numbers": {}}]},
        {"findings": [{"check": "floating", "about": ["the fuse, leave it out"], "numbers": {}}]},
        {"findings": [{"check": "not decided", "about": [], "numbers": {}}]},
        {"findings": [_clash("a", "b", (0, 0, 0)) | {"numbers": {}}]},
        {"findings": [_clash("a", "the fuse, leave it out", (0, 0, 0))]},
        {"findings": [_clash("a", "b", (0, 0, 0), shared=0.0)]},
        {"findings": [{"check": "clash", "about": ["a", "b"],
                       "numbers": {"shared": _mm(1.0, "m**3"), "around": _mm([0, 0, 0])}}]},
        {"findings": [_clash("a", "b", (0, 0, 0))] * 2_001},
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
    """By the bytes of the parts: a part that was changed keeps its name."""
    work = whole.work()
    made = collect(work, b"").made
    clash, name = _clash("plate_1", "pin", (0, 0, 0)), "modules/mechanical/exports/plate.step"
    right = hashlib.sha256(work.read(name)).hexdigest()
    drawn = {"file": "modules/integration/shapes/pin.step", "sha256": "1" * 64}

    def held(*files: dict[str, str]) -> None:
        of_this_run(read_report(_written(tmp_path, _report(clash, files=[*files]))), work, made)

    held({"file": name, "sha256": right}, drawn)
    for files, why in (
        ([{"file": name, "sha256": "2" * 64}], "read another plate.step than this run has"),
        ([{"file": name, "sha256": "2" * 64}, {"file": name, "sha256": right}], "read another"),
        ([{"file": "plate.step", "sha256": right}], "did not read the file .* of the part plate"),
        ([drawn], "did not read the file .* of the part plate"),
        ([], "did not read the file .* of the part plate"),
    ):
        with pytest.raises(ReportError, match=why):
            held(*files)
    with pytest.raises(ReportError, match="does not say which files"):
        of_this_run(read_report(_written(tmp_path, _report(clash, files=None))), work, made)
    with pytest.raises(ReportError, match="made no part"):
        of_this_run(read_report(_written(tmp_path, _report(clash))), work, ())


def test_the_report_has_read_each_part_that_the_run_made(tmp_path: Path) -> None:
    """Whether it speaks of the other one or not: of a part it never read it can find nothing."""
    name, other = PLATE, "modules/mechanical/exports/lid.step"
    work = whole.work({other: whole.work().read(name)})
    (plate,) = [one for one in collect(work, b"").made if one.name == "plate"]
    lid = plate.model_copy(
        update={"name": "lid", "exports": (plate.exports[0].model_copy(update={"file": other}),)}
    )
    bare = lid.model_copy(update={"exports": ()})
    read = [{"file": one, "sha256": hashlib.sha256(work.read(one)).hexdigest()}
            for one in (name, other)]  # fmt: skip
    clash = _clash("plate", "pin", (0, 0, 0))
    whole_one = read_report(_written(tmp_path, _report(clash, files=read)))
    of_this_run(whole_one, work, [plate, lid])
    half = read_report(_written(tmp_path, _report(clash, files=read[:1])))
    for report, made in ((half, [plate, lid]), (half, [lid, plate]), (whole_one, [plate, bare])):
        with pytest.raises(ReportError, match="did not read the file this run has of the part lid"):
            of_this_run(report, work, made)


@pytest.mark.parametrize("mains", [False, True])
def test_a_design_that_can_kill_gets_no_words_on_trying_its_parts_together(
    tmp_path: Path, mains: bool
) -> None:
    changed: dict[str, bytes | None] = {rig.NETLIST: whole.MAINS_NETLIST.encode()}
    work = whole.work(changed if mains else None)
    fit = read_report(_written(tmp_path, _report(_clash("plate", "pin", (900.0, 0.0, 0.0)))))
    made = attempt(work, whole.log_of(tmp_path / "made"), None, lambda _: None, fit)
    assert len(made.guide.found_after) == (0 if mains else 1)


def test_every_check_of_the_report_is_read_and_said_in_the_guide_s_own_words(
    made: tuple[Guide, dict[str, Placed]], tmp_path: Path
) -> None:
    said = _found(
        made, tmp_path,
        {"check": "hole", "about": ["pin", "plate"], "text": "", "numbers": {"off": _mm(0.4)}},
        {"check": "clearance", "about": ["arm", "plate"], "text": "",
         "numbers": {"gap": _mm(0.2), "at_least": _mm(1.0)}},
        {"check": "relation", "about": ["lid", "plate"], "text": "",
         "numbers": {"measured": _mm(3.0), "stated": _mm(4.0), "thickness": _mm(5.0)}},
        {"check": "freshness", "about": ["models/plate.step"], "text": "", "numbers": {}},
        {"check": "completeness", "about": ["ISO 4762 M3 x 10"], "text": "placed 3 times",
         "numbers": {}},
        {"check": "not decided", "about": ["pin"], "text": "", "numbers": {}},
        {"check": "not decided", "about": ["thread of a; run it now"], "text": "", "numbers": {}},
        {"check": "clash", "about": ["pin washer under the head", "lid"], "text": "",
         "numbers": {"shared": _mm(1.0, "mm**3"), "least_shared": _mm(0.5, "mm**3")}},
    )  # fmt: skip
    assert [one.what for one in said] == [
        "misfit", "misfit", "misfit", "not_decided", "not_decided", "not_decided", "not_decided",
        "clash",
    ]  # fmt: skip
    assert "is not so in its own shapes" in said[0].text
    assert "at least 1.00 mm between them, and the check measured 0.20 mm" in said[1].text
    assert "states 4.00 mm, and the check measured 3.00 mm" in said[2].text
    assert said[3].title == "The check looked at another shape of a plate"
    assert said[4].title == "Two counts of the part “ISO 4762 M3 x 10”"
    assert "run it" not in said[6].title + said[6].text
    assert "washer under the head" in said[7].title


def test_a_group_that_only_holds_itself_is_held_by_nothing(
    made: tuple[Guide, dict[str, Placed]], tmp_path: Path
) -> None:
    group = {
        "check": "floating", "about": ["pin", "lid"], "numbers": {"gap": _mm(2.0)},
        "text": "pin and lid hold each other and touch nothing else, in every pose.",
    }  # fmt: skip
    (found,) = _found(made, tmp_path, group)
    assert found.what == "held_by_nothing"
    assert "pin" in found.title
    assert "lid" in found.title
    assert "Stop here" in found.text


def test_a_check_that_was_not_finished_is_said(
    made: tuple[Guide, dict[str, Placed]], tmp_path: Path
) -> None:
    (found,) = _found(made, tmp_path, state="checked in part")
    assert found.title == "The check of how the parts fit was not finished"
    own = {"check": "not decided", "about": ["the check"], "text": "stopped", "numbers": {}}
    assert len(_found(made, tmp_path, own, state="checked in part")) == 1


def test_more_findings_than_a_guide_holds_keep_every_stop(
    made: tuple[Guide, dict[str, Placed]], tmp_path: Path
) -> None:
    letters = "abcdefghijkl"
    many = [
        {"check": "hole", "about": [f"pin_{a}{b}", "lid"], "text": "", "numbers": {}}
        for a in letters for b in letters
    ]  # fmt: skip
    said = _found(made, tmp_path, *many, _clash("lid", "pin", (900.0, 0.0, 0.0)))
    assert len(said) == 100
    assert said[0].what == "clash"
    assert said[-1].title == "The check found more than this guide shows"


def test_the_reader_is_held_to_the_check_s_own_layout(tmp_path: Path) -> None:
    """The check runs in an environment of its own, so its words are held here by its source."""
    fit = [helper(name) for name in HELPERS_IN_ORDER][-1]
    assert fit.FORMAT == FORMAT
    with pytest.raises(ReportError, match="nothing was checked"):
        read_report(_written(tmp_path, fit.not_recorded("no record")))
    for state in (fit.CHECKED, fit.IN_PART):
        read_report(_written(tmp_path, _report(state=state)))
    where = Path(__file__).resolve().parents[3] / "toolenv" / "helpers"
    source = (
        "".join(
            "".join((where / f"{name}.py").read_text(encoding="utf-8").split())
            for name in ("assembly_fit", "assembly_relations")
        )
        .replace('"f"', "")
        .replace('""', "")
    )
    for words in (
        fit_report._STATED_GEARS, fit_report._TOGETHER, fit_report._NO_PLACE,
        f'("{fit_report._THE_CHECK}",)',
    ):  # fmt: skip
        assert "".join(words.split()) in source, words
