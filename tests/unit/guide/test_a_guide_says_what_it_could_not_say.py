"""What a guide lacks is a part of it: a section nobody wrote, a wire nobody drew, a way shut."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from ui_guide_rig import new_guide_data, plant_new_guide

from physgate.build.guide.components import merged, reader
from physgate.build.guide.folder import guide_of, load
from physgate.build.guide.stops import NO_ASSEMBLY

Data = dict[str, Any]


def _reasons(run: Path, data: Data) -> tuple[str, ...]:
    folder = plant_new_guide(run, data)
    loaded = load(reader(folder), merged(folder))
    assert loaded is not None
    return loaded.checked.reasons


def _without_steps(data: Data) -> Data:
    for name in ("instances", "assembly", "cables", "unplaced", "fits", "facts", "found_after"):
        data[name] = []
    del data["front"]
    data["tests"][0]["steps"][0]["shows"].pop()
    for one in (*data["program"], *data["tests"]):
        one["steps"][-1]["text"] = NO_ASSEMBLY
    return data


NOT_WRITTEN = [{"section": "assembly", "why": ["The writer's answers did not pass the rules."]}]


def test_a_guide_whose_steps_nobody_could_write_says_so_and_shows_the_rest(tmp_path: Path) -> None:
    data = _without_steps(new_guide_data())
    assert any("has not an assembly step" in one for one in _reasons(tmp_path / "a", data))
    assert _reasons(tmp_path / "b", data | {"missing": NOT_WRITTEN}) == ()


def test_a_guide_that_says_its_steps_were_not_written_has_none(tmp_path: Path) -> None:
    reasons = _reasons(tmp_path, new_guide_data() | {"missing": NOT_WRITTEN})
    assert any("says that its steps were not written" in one for one in reasons)


def test_a_missing_section_says_why() -> None:
    data = new_guide_data() | {"missing": [{"section": "wiring", "why": []}]}
    guide, reasons = guide_of(json.dumps(data).encode())
    assert guide is None
    assert any("missing" in one for one in reasons)


def test_a_wiring_list_that_leaves_the_battery_out_warns_and_needs_no_net(tmp_path: Path) -> None:
    data = new_guide_data()
    data["power_nets"] = []
    assert any("names no net to check" in one for one in _reasons(tmp_path / "a", data))
    data["unwired"] = [one["id"] for one in data["parts"] if _powered(one)]
    assert data["unwired"]
    assert _reasons(tmp_path / "b", data) == ()
    held = plant_new_guide(tmp_path / "c", data) / "guide.json"
    text = held.read_text()
    assert text.count("does not say how") >= 2 * len(data["unwired"])


def _powered(part: Data) -> bool:
    safety = part.get("safety") or {}
    return safety.get("category") in ("battery", "lithium_battery", "supply")


def test_only_what_is_left_out_is_excused_from_a_net_to_check(tmp_path: Path) -> None:
    data = new_guide_data()
    data["power_nets"] = []
    other = next(one["id"] for one in data["parts"] if not _powered(one))
    data["unwired"] = [other]
    assert any("names no net to check" in one for one in _reasons(tmp_path, data))


@pytest.mark.parametrize(
    ("blocked", "words"), [(["bracket"], None), (["sensor"], "part that arrives in it sensor")]
)
def test_a_part_with_no_way_in_is_one_the_step_brings(
    blocked: list[str], words: str | None, tmp_path: Path
) -> None:
    data = new_guide_data()
    data["assembly"][-1]["blocked"] = blocked
    reasons = _reasons(tmp_path, data)
    assert (reasons == ()) if words is None else any(words in one for one in reasons)
