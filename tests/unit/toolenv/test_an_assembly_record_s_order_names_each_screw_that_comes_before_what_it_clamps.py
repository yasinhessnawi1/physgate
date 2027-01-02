"""The order an assembly record gives, step by step, without the CAD kernel.

A screw before a part it clamps is named, and no order is ever called right.
"""

from __future__ import annotations

import json
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from assembly_records import box, count, full, helper, mm, piece, record, screw


@pytest.fixture(scope="module")
def order() -> ModuleType:
    for name in ("result_file", "fastener_table", "assembly_record"):
        helper(name)
    return helper("assembly_order")


def _screwed(screw_step: int, lid_step: int = 3) -> dict[str, Any]:
    """A lid screwed to a plate: the plate comes in step 1."""
    return record(
        pieces=[
            piece("plate", box(20, 20, 3)),
            piece("lid", box(20, 20, 3), (0, 0, 3), step=lid_step),
        ],
        fasteners=[screw("sw_1", "M3", 10, "plate", through=["lid"], step=screw_step)],
    )


def _report(order: ModuleType, given: dict[str, Any]) -> dict[str, Any]:
    found = order.report_on(order.assembly_record.parse(json.dumps(given)))
    assert isinstance(found, dict)
    return found


def test_a_screw_one_step_before_a_part_it_goes_through_is_named_with_both_steps(
    order: ModuleType,
) -> None:
    assert _report(order, _screwed(screw_step=2))["too_early"] == [
        {"fastener": "sw_1", "step": 2, "pieces": [{"piece": "lid", "step": 3}]}
    ]
    assert _report(order, _screwed(screw_step=3))["too_early"] == []


def test_a_screw_before_the_part_it_goes_into_is_named_though_all_it_goes_through_is_there(
    order: ModuleType,
) -> None:
    given = _screwed(screw_step=2, lid_step=1)
    given["pieces"][0]["step"] = 3
    assert _report(order, given)["too_early"] == [
        {"fastener": "sw_1", "step": 2, "pieces": [{"piece": "plate", "step": 3}]}
    ]


def test_a_screw_after_all_it_clamps_is_listed_with_what_was_placed_since(
    order: ModuleType,
) -> None:
    given = _screwed(screw_step=5)
    given["pieces"] += [
        piece("cover", box(20, 20, 3), step=4),
        piece("base", box(20, 20, 3), step=3),
        piece("foot", box(20, 20, 3), step=5),
        piece("flag", box(20, 20, 3), step=6),
    ]
    found = _report(order, given)
    assert found["too_early"] == []
    # What comes in the screw's own step may come before it; what comes with the lid does not count.
    assert found["later"] == [
        {
            "fastener": "sw_1",
            "step": 5,
            "clamped_by_step": 3,
            "placed_since": ["cover", "foot"],
        }
    ]
    said = order.as_text(found)
    assert (
        "Screw sw_1 is in step 5. All it clamps is there by step 3. Placed since: cover, foot. "
        "See that the screw can still be reached."
    ) in said
    given["fasteners"][0]["step"] = 3
    assert _report(order, given)["later"] == []


def test_a_later_screw_with_nothing_placed_since_says_so(order: ModuleType) -> None:
    found = _report(order, _screwed(screw_step=4))
    assert [one["placed_since"] for one in found["later"]] == [[]]
    assert "All it clamps is there by step 3. No piece was placed since." in order.as_text(found)


def test_a_fastener_that_clamps_nothing_is_neither_early_nor_later(order: ModuleType) -> None:
    given = _screwed(screw_step=3)
    nut = {"standard": "ISO 4032", "at": mm(5), "flat": None}
    given["fasteners"].append(screw("sw_2", "M3", 10, None, nut=nut, step=9))
    found = _report(order, given)
    assert found["too_early"] == [] and found["later"] == []


@pytest.mark.parametrize(
    ("relation", "listed"),
    [
        ({"kind": "clearance", "at_least": mm(1), "poses": ["home"]}, ["lid", "plate"]),
        (
            {
                "kind": "gear_mesh",
                "axis": [0, 0, 1],
                "centre_a": mm([0, 0, 0]),
                "centre_b": mm([20, 0, 0]),
                "module": mm(1),
                "teeth_a": count(20),
                "teeth_b": count(20),
                "reason": "the drive",
            },
            ["lid", "plate"],
        ),
        ({"kind": "other_gears", "reason": "a bevel pair"}, ["lid", "plate"]),
        ({"kind": "held", "gap": mm(1), "reason": "a strap"}, []),
        ({"kind": "press_fit", "interference": mm(0.02), "reason": "a pin"}, []),
        (
            {"kind": "crush", "depth": mm(0.5), "direction": [0, 0, 1], "reason": "foam"},
            [],
        ),
    ],
)
def test_only_a_relation_that_holds_two_pieces_together_is_a_join(
    order: ModuleType, relation: dict[str, Any], listed: list[str]
) -> None:
    given = _screwed(screw_step=3) | {"fasteners": []}
    given |= {"relations": [{"a": "lid", "b": "plate", "not_from_run": []} | relation]}
    assert _report(order, given)["no_join_stated"] == listed


def test_a_piece_held_to_a_screw_has_a_join_and_the_screw_is_no_piece(order: ModuleType) -> None:
    given = _screwed(screw_step=3)
    given["pieces"].append(piece("ring", box(5, 5, 1)))
    assert _report(order, given)["no_join_stated"] == ["ring"]
    given["relations"] = [
        {
            "kind": "held",
            "a": "sw_1",
            "b": "ring",
            "gap": mm(1),
            "reason": "a clip",
            "not_from_run": [],
        }
    ]
    assert _report(order, given)["no_join_stated"] == []


def test_a_part_of_a_piece_counts_as_its_whole_and_one_in_another_step_is_told(
    order: ModuleType,
) -> None:
    given = _screwed(screw_step=3)
    given["pieces"] += [
        piece("kit", box(9, 9, 9), step=2),
        piece("kit_shaft", box(2, 2, 9), item="kit", part_of="kit", step=2),
    ]
    found = _report(order, given)
    assert found["no_join_stated"] == ["kit"] and found["split"] == []
    given["fasteners"][0]["through"] = ["lid", "kit_shaft"]
    given["pieces"][-1]["step"] = 3
    found = _report(order, given)
    assert found["no_join_stated"] == []
    assert found["split"] == [
        {"piece": "kit_shaft", "step": 3, "part_of": "kit", "part_of_step": 2}
    ]
    said = "kit_shaft is in step 3. kit, which it is part of, is in step 2."
    assert said in order.as_text(found)
    given["pieces"][-1]["step"] = 1
    assert [one["step"] for one in _report(order, given)["split"]] == [1]


def test_a_bought_item_with_no_number_is_there_once_with_its_places(order: ModuleType) -> None:
    pieces = [
        *(piece(f"sleeve_{n}", box(3, 3, 3), item="sleeve", quantity=count(3)) for n in "abc"),
        piece("sleeve_lip", box(1, 1, 1), item="sleeve", part_of="sleeve_a", quantity=count(3)),
        piece("motor", box(9, 9, 9), part_number="motor 12 V"),
        piece("frame", box(9, 9, 9), making="printed", print_face="-z"),
        piece("bracket", box(9, 9, 9), making="made"),
    ]
    found = _report(order, record(pieces=pieces))
    assert found["no_part_number"] == [{"item": "sleeve", "places": {"value": 3, "unit": "1"}}]
    assert "- sleeve, places: 3\n" in order.as_text(found)


def _many() -> dict[str, Any]:
    """Two entries or more in every list of the report, each named out of order."""
    given = record(
        pieces=[
            piece("plate", box(20, 20, 3), step=2),
            piece("lid", box(20, 20, 3), step=4),
            piece("cover", box(20, 20, 3), step=5),
            piece("arm", box(20, 20, 3), step=5),
            piece("kit", box(9, 9, 9), step=1),
            piece("kit_b", box(9, 9, 9), item="kit", part_of="kit", step=3),
            piece("kit_a", box(9, 9, 9), item="kit", part_of="kit", step=2),
            piece("strap", box(9, 9, 9)),
        ],
        fasteners=[
            screw("sw_b", "M3", 10, "plate", through=["lid"], step=1),
            screw("sw_a", "M3", 10, "lid", through=["plate"], step=1),
            screw("sw_d", "M3", 10, "plate", through=["lid"], step=5),
            screw("sw_c", "M3", 10, "plate", through=["lid"], step=5),
        ],
        relations=[
            {"kind": "held", "a": "arm", "b": "cover", "gap": mm(1), "reason": "a strap"},
            {"kind": "thread", "a": "sw_a", "b": "lid", "engagement": mm(4)},
        ],
    )
    return given


def test_the_order_of_a_record_s_entries_changes_nothing(order: ModuleType) -> None:
    given = _many()
    found = _report(order, given)
    turned = given | {name: given[name][::-1] for name in ("pieces", "fasteners", "relations")}
    assert _report(order, turned) == found
    assert [one["fastener"] for one in found["too_early"]] == ["sw_a", "sw_b"]
    assert found["too_early"][0]["pieces"] == [
        {"piece": "lid", "step": 4},
        {"piece": "plate", "step": 2},
    ]
    assert [one["fastener"] for one in found["later"]] == ["sw_c", "sw_d"]
    assert found["later"][0]["placed_since"] == ["arm", "cover"]
    assert found["no_join_stated"] == ["kit", "strap"]
    assert [one["piece"] for one in found["split"]] == ["kit_a", "kit_b"]
    assert [one["step"] for one in found["steps"]] == [1, 2, 3, 4, 5]
    assert found["steps"][0] == {
        "step": 1,
        "pieces": ["kit", "strap"],
        "fasteners": ["sw_a", "sw_b"],
    }
    assert found["steps"][4] == {
        "step": 5,
        "pieces": ["arm", "cover"],
        "fasteners": ["sw_c", "sw_d"],
    }


MANY_AS_TEXT = """\
Assembly order, as the record gives it. It advises only: it blocks nothing.

Screws in a step before a part they clamp (2):
- Screw sw_a is in step 1. lid, which it clamps, comes in step 4. \
plate, which it clamps, comes in step 2.
- Screw sw_b is in step 1. lid, which it clamps, comes in step 4. \
plate, which it clamps, comes in step 2.

Screws in a step after all they clamp is there, no fault by itself (2):
- Screw sw_c is in step 5. All it clamps is there by step 4. Placed since: arm, cover. \
See that the screw can still be reached.
- Screw sw_d is in step 5. All it clamps is there by step 4. Placed since: arm, cover. \
See that the screw can still be reached.

Bought items with no part number in the record (6):
- arm, places: 1
- cover, places: 1
- kit, places: 1
- lid, places: 1
- plate, places: 1
- strap, places: 1

Pieces with no join stated, no fault by itself (2):
- kit
- strap

Pieces in another step than the piece they are part of (2):
- kit_a is in step 2. kit, which it is part of, is in step 1.
- kit_b is in step 3. kit, which it is part of, is in step 1.

Steps (5):
- Step 1. Pieces: kit, strap. Screws: sw_a, sw_b.
- Step 2. Pieces: kit_a, plate. Screws: none.
- Step 3. Pieces: kit_b. Screws: none.
- Step 4. Pieces: lid. Screws: none.
- Step 5. Pieces: arm, cover. Screws: sw_c, sw_d.

Not covered by this report:
"""


def test_a_person_reads_every_entry_under_the_heading_that_says_what_it_is(
    order: ModuleType,
) -> None:
    found = _report(order, _many())
    assert found["advice"] == "for a person to read; it blocks nothing and proves no order right"
    left_open = "".join(f"- {line}\n" for line in order.NOT_COVERED)
    assert order.as_text(found) == MANY_AS_TEXT + left_open


def _placed(root: Path, given: dict[str, Any]) -> Path:
    path = root / "modules" / "integration" / "assembly.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(given), encoding="utf-8")
    return root


def test_the_command_prints_and_writes_what_it_found_and_ends_in_0(
    order: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "order.json"
    given = _screwed(screw_step=2)
    assert order.main([str(_placed(tmp_path, given)), "--out", str(out)]) == 0
    said, written = capsys.readouterr().out, out.read_text(encoding="utf-8")
    assert json.loads(written) == _report(order, given)
    assert written == json.dumps(json.loads(written), indent=2) + "\n"
    assert said.startswith(
        "Assembly order, as the record gives it. It advises only: it blocks nothing.\n"
    )
    assert "Screw sw_1 is in step 2. lid, which it clamps, comes in step 3." in said
    assert "Step 2. Pieces: none. Screws: sw_1." in said


def test_a_run_with_no_record_is_told_no_order_was_read(
    order: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "order.json"
    assert order.main([str(tmp_path), "--out", str(out)]) == 0
    report, said = json.loads(out.read_text(encoding="utf-8")), capsys.readouterr().out
    assert set(report) == {"format", "state", "reason", "not_covered"}
    assert report["state"] == "not recorded" and "assembly.json" in report["reason"]
    assert "Not recorded" in said and all(line in said for line in report["not_covered"])


def test_a_record_that_is_refused_ends_in_2_with_the_reason_in_both_places(
    order: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    given = full()
    del given["pieces"][0]["position"]["unit"]
    out = tmp_path / "order.json"
    assert order.main([str(_placed(tmp_path, given)), "--out", str(out)]) == 2
    report, told = json.loads(out.read_text(encoding="utf-8")), capsys.readouterr()
    assert set(report) == {"format", "state", "reason", "not_covered"}
    assert report["state"] == "not recorded" and "piece plate position" in report["reason"]
    assert "piece plate position" in told.err and "unit" in told.err


def test_a_report_that_breaks_down_says_so_and_ends_in_2(
    order: ModuleType,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def broken(*given: object) -> None:
        raise RuntimeError("something no one thought of")

    monkeypatch.setattr(order, "report_on", broken)
    out = tmp_path / "order.json"
    root = _placed(tmp_path, _screwed(screw_step=3))
    assert order.main([str(root), "--out", str(out)]) == 2
    report = json.loads(out.read_text(encoding="utf-8"))
    assert report["state"] == "not recorded" and "no one thought of" in report["reason"]
    assert "no one thought of" in capsys.readouterr().err


def test_a_report_that_cannot_be_written_is_still_printed_and_ends_in_2(
    order: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    given = _screwed(screw_step=2)
    out = tmp_path / "no_such_folder" / "order.json"
    assert order.main([str(_placed(tmp_path, given)), "--out", str(out)]) == 2
    told = capsys.readouterr()
    assert told.out == order.as_text(_report(order, given))
    assert told.err.startswith("not written: ") and "no_such_folder" in told.err


def test_a_report_that_lists_nothing_says_what_it_leaves_open_and_never_that_the_order_is_right(
    order: ModuleType,
) -> None:
    given = _screwed(screw_step=3)
    for one in given["pieces"]:
        one["part_number"] = "some number"
    found = _report(order, given)
    groups = ("too_early", "later", "no_part_number", "no_join_stated", "split")
    assert [found[name] for name in groups] == [[]] * 5
    said = order.as_text(found)
    assert said.count("(0):") == 5
    assert len(order.NOT_COVERED) == 5 and all(f"- {line}\n" in said for line in order.NOT_COVERED)
    words = said.lower().replace(".", " ").replace(":", " ").replace(",", " ").split()
    assert not {"correct", "passed", "ok"} & set(words) and "right order" not in said.lower()
