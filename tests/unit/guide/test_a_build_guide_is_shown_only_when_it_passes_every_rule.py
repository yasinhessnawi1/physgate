"""A build guide passes every rule or is refused with the reason, each rule shown to refuse.

The guide is a small made-up one (``ui_guide_rig``) that passes; every row below makes one
mistake in it and names the words the refusal must say. The rules are code alone: no kernel, no
network and no model.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any, get_args

import pytest
from ui_guide_rig import at, deg, guide_data, mm, pieces, plant_guide

from physgate.build.guide.check import VIEW_DEGREES
from physgate.build.guide.components import main, reader
from physgate.build.guide.folder import Loaded, guide_of, load
from physgate.build.guide.schema import Drawing, WireColour

UI = Path(__file__).resolve().parents[3] / "ui" / "src"
Edit = Callable[[dict[str, Any]], None]


def _loaded(run_dir: Path, edit: Edit | None = None) -> Loaded:
    loaded = load(reader(plant_guide(run_dir, edit)))
    assert loaded is not None
    return loaded


def _one(held: list[dict[str, Any]], name: str) -> dict[str, Any]:
    (found,) = [one for one in held if one["id"] == name]
    return found


def test_the_made_up_guide_passes(tmp_path: Path) -> None:
    loaded = _loaded(tmp_path)
    assert loaded.checked.reasons == ()
    assert loaded.guide is not None
    # The printed part is the run's own file; the sensor's maker's model was never added.
    assert set(loaded.models) == {"plate"}


def test_a_folder_with_no_guide_has_none(tmp_path: Path) -> None:
    assert load(reader(tmp_path)) is None


def _nudge(name: str, *by: float) -> Edit:
    def edit(guide: dict[str, Any]) -> None:
        held = _one(guide["instances"], name)["position"]["value"]
        for i, one in enumerate(by):
            held[i] += one

    return edit


def _drop_arrival(guide: dict[str, Any]) -> None:
    guide["assembly"][2]["arrivals"][0]["instances"].remove("plug")


def _arrive_twice(guide: dict[str, Any]) -> None:
    guide["assembly"][2]["arrivals"][0]["instances"].append("plate")


def _move_early(guide: dict[str, Any]) -> None:
    guide["assembly"][0]["moves"] = [{"instances": ["sensor"], "start": at(0, 0, 9)}]


def _aside_early(guide: dict[str, Any]) -> None:
    guide["assembly"][0]["aside"] = ["sensor"]


def _count(guide: dict[str, Any]) -> None:
    _one(guide["parts"], "screw")["count"] = pieces(3)


def _too_few_bought(guide: dict[str, Any]) -> None:
    guide["shopping"][0]["gives"][0]["count"] = pieces(1)


def _too_many_printed(guide: dict[str, Any]) -> None:
    guide["prints"][0]["count"] = pieces(2)


def _unknown_part(guide: dict[str, Any]) -> None:
    _one(guide["instances"], "plug")["part"] = "socket"


def _unknown_step(guide: dict[str, Any]) -> None:
    guide["cables"][0]["step"] = "later"


def _same_name(guide: dict[str, Any]) -> None:
    _one(guide["instances"], "plug")["id"] = "sensor"


def _other_bytes(guide: dict[str, Any]) -> None:
    guide["files"][1]["sha256"] = "0" * 64


def _unused_file(guide: dict[str, Any]) -> None:
    guide["program"][0]["steps"][0]["file"] = None


def _no_fit(guide: dict[str, Any]) -> None:
    guide["fits"] = []


def _tight_fit(guide: dict[str, Any]) -> None:
    guide["fits"][0]["most"]["value"] = 2


def _idle_fit(guide: dict[str, Any]) -> None:
    guide["fits"].append(guide["fits"][0] | {"parts": ["plug", "sensor"]})


def _floating_plug(guide: dict[str, Any]) -> None:
    _one(guide["instances"], "plug")["hangs"] = None


def _look_away(guide: dict[str, Any]) -> None:
    guide["assembly"][2]["camera"]["target"] = at(400, 0, 0)


def _look_down(guide: dict[str, Any]) -> None:
    guide["assembly"][2]["camera"]["elevation"] = deg(90)


def _from_below(guide: dict[str, Any]) -> None:
    """The sensor lands on the plate and hardly moves: from below the plate hides all of it."""
    step = guide["assembly"][2]
    step["arrivals"][0]["start"] = at(0, 0, 0.5)
    step["camera"] |= {"elevation": deg(-60)}


FAULTS: dict[str, tuple[Edit, str]] = {
    "a part named by no part": (_unknown_part, "names the part socket"),
    "a cable of no step": (_unknown_step, "names the step later"),
    "two parts of one name": (_same_name, "the placed part sensor is named twice"),
    "a part that never arrives": (_drop_arrival, "plug arrives in no step"),
    "a part that arrives twice": (_arrive_twice, "plate arrives in 2 steps"),
    "a part that moves too early": (_move_early, "sensor moves in the step plate_down before"),
    "a part laid aside too early": (_aside_early, "sensor is laid aside in the step plate_down"),
    "more on the list than placed": (_count, "the parts list says 3 of screw, and 2 are placed"),
    "too few bought": (_too_few_bought, "the shopping list gives 1"),
    "too many printed": (_too_many_printed, "1 of plate are used, and 2 are printed"),
    "a file that changed": (_other_bytes, "print/plate.stl is not the one the guide names"),
    "a file nothing uses": (_unused_file, "programs/check.ino is listed and used by nothing"),
    "a part sunk into another": (_nudge("sensor", 0, 0, -1), "plate and sensor share"),
    "a screw off its hole": (_nudge("screw_left", 2, 0, 0), "plate and screw_left share"),
    "a fit nobody declared": (_no_fit, "the guide declares no fit of them"),
    "a fit past its volume": (_tight_fit, "more than the 2 mm^3 their fit allows"),
    "a fit nothing needs": (_idle_fit, "the fit of plug and sensor is declared"),
    "a part in the air": (_nudge("sensor", 0, 0, 2), "sensor floats"),
    "a plug that does not say it hangs": (_floating_plug, "plug floats"),
    "a part outside the picture": (_look_away, "sensor arrives outside the picture"),
    "a camera straight down": (_look_down, "looks straight down"),
    "a part never seen": (_from_below, "sensor arrives in the step sensor_on and is hidden"),
}


@pytest.mark.parametrize("name", FAULTS)
def test_one_mistake_refuses_the_guide_and_says_which(name: str, tmp_path: Path) -> None:
    edit, words = FAULTS[name]
    loaded = _loaded(tmp_path, edit)
    assert loaded.guide is None
    assert loaded.models == {}
    assert any(words in reason for reason in loaded.checked.reasons), loaded.checked.reasons


def test_a_named_file_that_is_not_there_refuses_the_guide(tmp_path: Path) -> None:
    folder = plant_guide(tmp_path)
    (folder / "print" / "plate.stl").unlink()
    loaded = load(reader(folder))
    assert loaded is not None
    assert loaded.checked.reasons == ("the file print/plate.stl is not there",)


def test_a_file_that_is_a_link_refuses_the_guide(tmp_path: Path) -> None:
    folder = plant_guide(tmp_path)
    kept = tmp_path / "elsewhere.stl"
    (folder / "print" / "plate.stl").rename(kept)
    (folder / "print" / "plate.stl").symlink_to(kept)
    loaded = load(reader(folder))
    assert loaded is not None
    assert loaded.checked.reasons == ("print/plate.stl: a link is not followed",)


def _bare(guide: dict[str, Any]) -> None:
    guide["cables"][0]["width"] = 1.2


def _more(guide: dict[str, Any]) -> None:
    guide["instances"][0]["colour"] = "red"


def _no_source(guide: dict[str, Any]) -> None:
    del guide["instances"][0]["source"]


def _climbing_file(guide: dict[str, Any]) -> None:
    guide["prints"][0]["file"] = "../run.json"


def _printed_and_drawn(guide: dict[str, Any]) -> None:
    guide["parts"][0]["drawn"] = {"name": "washer", "sizes": {}}


def _other_picture(guide: dict[str, Any]) -> None:
    guide["parts"][1]["drawn"]["name"] = "teapot"


def _other_version(guide: dict[str, Any]) -> None:
    guide["schema"] = 2


@pytest.mark.parametrize(
    "edit",
    [
        _bare,
        _more,
        _no_source,
        _climbing_file,
        _printed_and_drawn,
        _other_picture,
        _other_version,
    ],
)
def test_a_guide_outside_its_closed_layout_is_not_read(edit: Edit) -> None:
    held = guide_data()
    edit(held)
    guide, reasons = guide_of(json.dumps(held).encode())
    assert guide is None
    assert reasons[0] == "the guide is not one this version reads"


def test_a_number_is_never_bare_in_the_guide() -> None:
    """Every number sits under a ``value`` beside its unit; only the layout's version does not."""
    bare: list[str] = []

    def walk(held: object, where: str) -> None:
        if isinstance(held, dict):
            for key, value in held.items():
                if not (key == "value" and "unit" in held):
                    walk(value, f"{where}.{key}")
        elif isinstance(held, list):
            for one in held:
                walk(one, where)
        elif isinstance(held, int | float) and not isinstance(held, bool):
            bare.append(where)

    walk(guide_data(), "guide")
    assert bare == ["guide.schema"]


def _listed(text: str, name: str) -> list[str]:
    found = re.search(rf"export const {name} = \[(.*?)\] as const;", text, re.S)
    assert found is not None
    return re.findall(r'"([a-z0-9_]+)"', found.group(1))


def test_the_app_draws_every_picture_and_wire_the_layout_names() -> None:
    text = (UI / "api" / "buildGuide.ts").read_text(encoding="utf-8")
    assert _listed(text, "DRAWINGS") == list(get_args(Drawing))
    assert _listed(text, "WIRE_COLOURS") == list(get_args(WireColour))


def test_the_app_s_camera_opens_as_wide_as_the_rules_judge_by() -> None:
    text = (UI / "guide3d" / "stage.ts").read_text(encoding="utf-8")
    found = re.search(r"export const VIEW_DEGREES = ([\d.]+);", text)
    assert found is not None
    assert float(found.group(1)) == VIEW_DEGREES


def test_the_command_says_what_the_rules_found(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    plant_guide(tmp_path)
    assert main(["check", str(tmp_path)]) == 0
    assert "passed: 1 parts have a model file, 5 are drawn by the app" in capsys.readouterr().out
    plant_guide(tmp_path, _count)
    assert main(["check", str(tmp_path)]) == 1
    assert "refused: the parts list says 3 of screw" in capsys.readouterr().out
    assert main(["check", str(tmp_path / "nowhere")]) == 2


def test_a_length_is_read_in_millimetres_only() -> None:
    held = guide_data()
    held["cables"][0]["width"] = mm(1.2) | {"unit": "m"}
    assert guide_of(json.dumps(held).encode())[0] is None
