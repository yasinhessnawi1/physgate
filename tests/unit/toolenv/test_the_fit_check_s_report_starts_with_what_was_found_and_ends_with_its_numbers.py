"""The fit check's report as a person reads it: what to look at first, and the tables last.

Notes of one kind are one line with how many they are and the worst of them. The file beside the
report keeps every one, so here each must still be counted in the line that stands for it.
"""

from __future__ import annotations

from types import ModuleType
from typing import Any

import pytest
from assembly_records import helper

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


@pytest.fixture(scope="module")
def fit() -> ModuleType:
    return [helper(name) for name in HELPERS_IN_ORDER][-1]


def _note(kind: str, about: tuple[str, ...], text: str = "", **numbers: float) -> dict[str, Any]:
    return {
        "check": "note",
        "kind": kind,
        "about": list(about),
        "poses": [],
        "text": text or f"{kind} of {' and '.join(about)}.",
        "numbers": {name: {"value": value, "unit": "mm"} for name, value in numbers.items()},
    }


def _report(fit: ModuleType, *notes: dict[str, Any], **more: Any) -> dict[str, Any]:
    one = {"value": 1, "unit": "1"}
    covered = {
        "relation": "hold of lid and plate",
        "between": ["lid", "plate"],
        "amount": {"value": 0.4, "unit": "mm"},
        "poses": ["home"],
        "stated": {"gap": {"value": 0.5, "unit": "mm"}},
        "measured": {},
        "material": None,
        "reason": "a strap",
    }
    report: dict[str, Any] = fit.not_recorded("") | {
        "state": "checked",
        "not_reached": [],
        "poses": ["home"],
        "pieces": one,
        "fasteners": one,
        "results": {"clash": one},
        "measured": one,
        "smallest_gap": None,
        "parts_list": "compared",
        "findings": [{"check": "clash", "text": "a and b share 1.00 mm3."}],
        "covered": [covered],
        "notes": list(notes),
        "set_by_author": [{"set": "its colour", "for": ["lid"]}],
    }
    return report | more


#: One note of every kind there is, each with the numbers it comes with.
EVERY_KIND = (
    _note("teeth", ("ga", "gb"), together=3.0),
    _note("skin", ("frame", "sleeve_1"), shared=0.08, thickness=0.0018),
    _note("small", ("frame", "pin"), shared=0.015, thickness=0.2),
    _note("close", ("s1", "shim_1"), hole=3.07, play=0.07),
    _note("past", ("s1", "s1 nut"), out=3.03),
    _note("before", ("g1", "collar"), out=6.5),
    _note("length", ("s2",), length=35),
    _note("slot", ("s1", "rail"), room=0.2),
    _note("open", ("s3", "rail")),
    _note("near", ("board", "cell"), gap=0.16, out_by=0.2),
    _note("unasked", ("arm", "post"), gap=1.0, at_least=3.0),
)


def test_the_findings_come_first_and_the_tables_last(fit: ModuleType) -> None:
    text = fit.as_text(_report(fit, *EVERY_KIND))
    order = [
        "To look at (1):",
        "Notes, no fault by themselves (11)",
        "Set by whoever wrote the record",
        "Not covered by this check:",
        "Appendix",
        "Excused by what the record states",
        "The numbers this check decides with:",
        "The limits it takes from a source:",
    ]
    assert [text.count(one) for one in order] == [1] * len(order)
    assert sorted(order, key=text.index) == order
    # The appendix alone holds the tables, and the lines before the findings are few.
    assert text.index("a strap") > text.index("Appendix")
    assert len(text[: text.index("To look at")].splitlines()) <= 8


def test_notes_stand_in_groups_in_the_order_a_reader_needs_them(fit: ModuleType) -> None:
    text = fit.as_text(_report(fit, *EVERY_KIND))
    groups = [
        "Parts that may meet (2):",
        "Unusual openings (2):",
        "Screw lengths (3):",
        "Close holes (1):",
        "Overlaps too small to be a clash (2):",
        "Other notes (1):",
    ]
    assert [text.count(group) for group in groups] == [1] * len(groups)
    assert sorted(groups, key=text.index) == groups
    # A note that is alone of its kind keeps its own sentence.
    assert all(note["text"] in text for note in EVERY_KIND)


def test_many_notes_of_one_kind_are_one_line_with_their_number_and_the_worst(
    fit: ModuleType,
) -> None:
    skins = [
        _note("skin", (part, f"sleeve_{index}"), shared=0.08, thickness=0.0001 * index)
        for part, places in (("frame", range(1, 9)), ("motor_mount", range(9, 19)))
        for index in places
    ]
    holes = [_note("close", (f"s{i}", f"shim_{i}"), play=0.1 - 0.01 * i) for i in (1, 2, 3)]
    ends = [_note("past", (f"s{i}", f"s{i} nut"), out=3.0 + i) for i in (1, 2)]
    odd = [_note("slot", (f"s{i}", "rail"), room=0.2 * i) for i in (1, 2)]
    lines = fit.as_text(_report(fit, *skins, *holes, *ends, *odd)).splitlines()

    def line(start: str) -> str:
        (found,) = [one for one in lines if one.startswith(f"- {start}")]
        assert isinstance(found, str)
        return found

    skin = line("18 thin overlaps")
    assert "at most 0.0018 mm thick" in skin
    assert skin.endswith(": frame (8), motor_mount (10).")
    assert "at least 0.07 mm" in line("3 holes") and "s1 with shim_1" in line("3 holes")
    assert "at most 5 mm" in line("2 screws") and line("2 screws").endswith(": s1, s2.")
    assert "at least 0.2 mm" in line("2 openings") and "rail with s1, s2" in line("2 openings")


def test_a_note_of_a_kind_no_one_listed_is_still_printed(fit: ModuleType) -> None:
    given = [_note("something new", ("a", "b"), "The one."), _note("", ("c",), "The other.")]
    text = fit.as_text(_report(fit, *given))
    assert "Other notes (2):" in text and "- The one." in text and "- The other." in text


def test_one_of_a_thing_is_not_called_several(fit: ModuleType) -> None:
    assert "1 piece and 1 fastener, in 1 pose (home)." in fit.as_text(_report(fit))
    several = {name: {"value": 2, "unit": "1"} for name in ("pieces", "fasteners")}
    text = fit.as_text(_report(fit, poses=["home", "up"], **several))
    assert "2 pieces and 2 fasteners, in 2 poses (home, up)." in text
    assert fit.at_pose(["a"], 3) == "in pose a" and fit.at_pose(["a", "b"], 3) == "in poses a, b"
