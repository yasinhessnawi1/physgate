"""A build guide passes every rule or is refused with the reason, each rule shown to refuse.

The guide is a small made-up one (``ui_guide_rig``) that passes; every row below makes one
mistake in it and names the words the refusal must say. The rules are code alone: no kernel, no
network and no model.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any, get_args

import pytest
from ui_guide_rig import (
    FILES,
    Triangle,
    at,
    deg,
    guide_data,
    mesh_glb,
    mm,
    pieces,
    plant_guide,
    plate_triangles,
    stl_text,
)

from physgate.build.guide import folder as folder_module
from physgate.build.guide.check import VIEW_DEGREES, WAYS, left_of
from physgate.build.guide.components import main, merged, reader
from physgate.build.guide.folder import Loaded, Read, guide_of, load, taken
from physgate.build.guide.power import look_at_parts
from physgate.build.guide.schema import (
    DRAWN_SIZES,
    Drawing,
    Front,
    Guide,
    Supply,
    WayArrow,
    WireColour,
)

UI = Path(__file__).resolve().parents[3] / "ui" / "src"
#: The arrows that go along the build's own way, those that go round over it, and both.
WAYS_ALONG = ("tilt_forward", "drive_forward", "drive_back")
WAYS_ROUND = ("turn_left", "turn_right")
WAYS_TO_GO = get_args(WayArrow.model_fields["kind"].annotation)
Edit = Callable[[dict[str, Any]], None]


def _loaded(run_dir: Path, edit: Edit | None = None) -> Loaded:
    folder = plant_guide(run_dir, edit)
    loaded = load(reader(folder), merged(folder))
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


def test_a_build_with_no_front_has_a_guide_without_a_way_to_go(tmp_path: Path) -> None:
    def edit(guide: dict[str, Any]) -> None:
        _no_front(guide)
        _arrow(kind="points_at", at="sensor")(guide)

    assert _loaded(tmp_path, edit).checked.reasons == ()


@pytest.mark.parametrize("kind", WAYS_TO_GO)
def test_every_way_to_go_passes_where_the_build_has_a_front(kind: str, tmp_path: Path) -> None:
    assert _loaded(tmp_path, _arrow(kind=kind)).checked.reasons == ()


def test_left_is_up_turned_into_forward() -> None:
    for forward, (along, sign) in WAYS.items():
        x, y = (sign, 0) if along == 0 else (0, sign)
        axis, way = left_of(forward)
        # The cross product of up, (0, 0, 1), and forward, (x, y, 0).
        assert ((way, 0) if axis == 0 else (0, way)) == (-y, x)


@pytest.mark.parametrize(("azimuth", "elevation"), [(0, 20), (50, 20), (-50, 20), (0, 55)])
def test_a_wheel_on_its_side_seen_from_there_passes(
    azimuth: float, elevation: float, tmp_path: Path
) -> None:
    edit = _then(_wheeled(), _seen_at(azimuth, elevation))
    assert _loaded(tmp_path, edit).checked.reasons == ()


@pytest.mark.parametrize(
    ("kind", "azimuth", "elevation"),
    [
        *((kind, way, 5) for kind in WAYS_ALONG for way in (55, 125, 235, 305)),
        *((kind, way, 20) for kind in WAYS_ROUND for way in (0, 90, 270)),
    ],
)
def test_an_arrow_seen_well_aside_passes(
    kind: str, azimuth: float, elevation: float, tmp_path: Path
) -> None:
    edit = _then(_arrow(kind=kind), _seen_at(azimuth, elevation))
    assert _loaded(tmp_path, edit).checked.reasons == ()


@pytest.mark.parametrize(
    ("sides", "passes"), [(64, True), (24, True), (8, False), (6, False), (4, False)]
)
def test_a_printed_wheel_is_round_by_its_own_solid(
    sides: int, passes: bool, tmp_path: Path
) -> None:
    folder = plant_guide(tmp_path, _printed_wheel(sides))
    for name, data in _wheel_files(sides).items():
        (folder / name).write_bytes(data)
    loaded = load(reader(folder), merged(folder))
    assert loaded is not None
    refused = "wheel in the step wave is no wheel that rolls forward"
    assert loaded.checked.reasons == (() if passes else (refused,))


@pytest.mark.parametrize("turned", [0, 7, 13, 19, 25])
@pytest.mark.parametrize(
    ("sides", "passes"), [(8, False), (10, True), (11, True), (13, True), (15, True)]
)
def test_a_wheel_with_few_corners_is_judged_from_its_own_middle(
    sides: int, passes: bool, turned: float, tmp_path: Path
) -> None:
    def edit(guide: dict[str, Any]) -> None:
        _wheeled()(guide)
        wheel = _one(guide["parts"], "wheel")
        angles = [2 * math.pi * i / sides + math.radians(turned) for i in range(sides)]
        outline = [[10 * math.cos(a), 10 * math.sin(a)] for a in angles]
        prism = {"kind": "prism", "outline": outline, "unit": "mm", "length": mm(4)}
        wheel["shape"] = [prism | {"centre": at(0, 0, 0), "bore": mm(3)}]

    reasons = _loaded(tmp_path, edit).checked.reasons
    refused = "wheel in the step wave is no wheel that rolls forward"
    assert reasons == (() if passes else (refused,))


def test_a_folder_with_no_guide_has_none(tmp_path: Path) -> None:
    assert load(reader(tmp_path), merged(tmp_path)) is None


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
    for held in guide["program"]:
        for one in held["steps"]:
            one["file"] = None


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


def _two_bodies(guide: dict[str, Any]) -> None:
    """The plug lies on the sensor, so neither floats; both lie away from the plate."""
    sensor, plug = (_one(guide["instances"], name) for name in ("sensor", "plug"))
    plug["hangs"] = None
    sensor["position"], plug["position"] = at(0, 0, 14), at(0, 0, 23)


def _ghost_source(guide: dict[str, Any]) -> None:
    guide["instances"][0]["source"] = {"kind": "run", "file": "nowhere/nothing.py"}


def _prints_a_program(guide: dict[str, Any]) -> None:
    guide["prints"][0]["file"] = "programs/check.ino"
    del guide["files"][1]


def _far_camera(guide: dict[str, Any]) -> None:
    guide["assembly"][2]["camera"]["distance"] = mm(1500)


def _longer_picture(guide: dict[str, Any]) -> None:
    _one(guide["parts"], "screw")["drawn"]["sizes"]["length"] = mm(16)


def _wider_hole(guide: dict[str, Any]) -> None:
    _one(guide["parts"], "washer")["drawn"]["sizes"]["inner"] = mm(6.5)


def _test_pictures(guide: dict[str, Any]) -> list[dict[str, Any]]:
    shows: list[dict[str, Any]] = guide["tests"][-1]["steps"][0]["shows"]
    return shows


def _unknown_picture(guide: dict[str, Any]) -> None:
    _test_pictures(guide)[0]["part"] = "motor"


def _arrow(**arrow: Any) -> Edit:  # noqa: ANN401
    def edit(guide: dict[str, Any]) -> None:
        _test_pictures(guide)[1]["arrows"] = [arrow]

    return edit


def _front(forward: str, at_part: str = "plug") -> Edit:
    def edit(guide: dict[str, Any]) -> None:
        guide["front"] = {"forward": forward, "at": at_part}

    return edit


def _no_front(guide: dict[str, Any]) -> None:
    del guide["front"]


def _wheeled(side: str = "right", seen_from: float = 0, wide: float = 4, lies: float = 0) -> Edit:
    """A wheel beside the plate at x = 40, which is right of a build that goes along +y."""

    def edit(guide: dict[str, Any]) -> None:
        wheel = json.loads(json.dumps(_one(guide["parts"], "washer")))
        round_ = {"kind": "cylinder", "radius": mm(10), "length": mm(wide), "bore": mm(3)}
        wheel |= {
            "id": "wheel",
            "count": pieces(1),
            "shape": [round_ | {"centre": at(0, 0, 0)}],
            "drawn": {
                "name": "washer",
                "sizes": {"outer": mm(20), "inner": mm(3), "height": mm(wide)},
            },
        }
        guide["parts"].append(wheel)
        placed = json.loads(json.dumps(_one(guide["instances"], "plug")))
        turned = {"value": [0, 90 - lies, 0], "unit": "deg"}
        placed |= {"id": "wheel", "part": "wheel", "position": at(40, 0, 2), "rotation": turned}
        guide["instances"].append(placed)
        guide["assembly"][2]["arrivals"][0]["instances"].append("wheel")
        guide["shopping"][0]["gives"].append({"part": "wheel", "count": pieces(1)})
        picture = _test_pictures(guide)[1]
        picture["azimuth"] = deg(seen_from)
        picture["arrows"] = [{"kind": "wheel_forward", "wheel": "wheel", "side": side}]

    return edit


def _looked_at(guide: dict[str, Any]) -> None:
    """A plain block may be anything, so the list before the first joint has it as well."""
    listed = look_at_parts(Guide.model_validate_json(json.dumps(guide)))
    assert listed is not None
    guide["wiring_first"] = json.loads(listed.model_dump_json(exclude_none=True))


def _bar_for_a_wheel(guide: dict[str, Any]) -> None:
    _wheeled()(guide)
    bar = _one(guide["parts"], "wheel")
    bar["shape"] = [{"kind": "box", "size": at(20, 8, 4), "centre": at(0, 0, 2)}]
    sizes = {"width": mm(20), "length": mm(8), "height": mm(4)}
    bar["drawn"] = {"name": "plain_block", "sizes": sizes}
    _looked_at(guide)


def _square_plate_for_a_wheel(guide: dict[str, Any]) -> None:
    """As tall as it is long and as thin as a wheel, so the box round it is a wheel's."""
    _wheeled()(guide)
    plate = _one(guide["parts"], "wheel")
    plate["shape"] = [{"kind": "box", "size": at(20, 20, 4), "centre": at(0, 0, 2)}]
    sizes = {"width": mm(20), "length": mm(20), "height": mm(4)}
    plate["drawn"] = {"name": "plain_block", "sizes": sizes}
    _looked_at(guide)


def _lathe(sides: int) -> list[Triangle]:
    """A closed wheel about z with as many corners as ``sides``.

    It has a hub longer than the web, a hole for the axle, and a rim with a groove round it.
    """
    outline = [(2.0, -3.0), (4.0, -3.0), (4.0, -1.0), (8.0, -1.0), (8.0, -2.0), (10.0, -2.0)]
    outline += [(8.8, -0.6), (8.8, 0.6)]
    outline += [(10.0, 2.0), (8.0, 2.0), (8.0, 1.0), (4.0, 1.0), (4.0, 2.0), (2.0, 2.0)]
    turns = [2 * math.pi * i / sides for i in range(sides)]
    rings = [[(r * math.cos(a), r * math.sin(a), z) for r, z in outline] for a in turns]
    found: list[Triangle] = []
    for one, two in zip(rings, rings[1:] + rings[:1], strict=True):
        for i in range(len(outline)):
            j = (i + 1) % len(outline)
            found += [(one[i], two[i], two[j]), (one[i], two[j], one[j])]
    return found


def _wheel_files(sides: int) -> dict[str, bytes]:
    made = _lathe(sides)
    return {"parts/wheel.glb": mesh_glb(made, "wheel"), "print/wheel.stl": stl_text(made, "wheel")}


def _printed_wheel(sides: int) -> Edit:
    """The wheel of :func:`_wheeled` as a printed part, from its own mesh."""

    def edit(guide: dict[str, Any]) -> None:
        _wheeled()(guide)
        wheel = _one(guide["parts"], "wheel")
        del wheel["shape"], wheel["drawn"]
        wheel |= {"role": "printed", "file": "parts/wheel.glb"}
        guide["shopping"][0]["gives"].pop()
        printed = {"part": "wheel", "file": "print/wheel.stl"}
        guide["prints"].append(guide["prints"][0] | printed)
        for name, data in _wheel_files(sides).items():
            size = {"value": len(data), "unit": "byte"}
            sha256 = hashlib.sha256(data).hexdigest()
            guide["files"].append({"file": name, "sha256": sha256, "size": size, "what": "Wheel"})

    return edit


def _seen_at(azimuth: float, elevation: float) -> Edit:
    def edit(guide: dict[str, Any]) -> None:
        _test_pictures(guide)[1].update(azimuth=deg(azimuth), elevation=deg(elevation))

    return edit


def _then(*edits: Edit) -> Edit:
    def edit(guide: dict[str, Any]) -> None:
        for one in edits:
            one(guide)

    return edit


def _in_the_middle(guide: dict[str, Any]) -> None:
    """The wheel a hair right of the build's middle, which is on neither side of it."""
    _wheeled()(guide)
    _one(guide["instances"], "wheel")["position"] = at(0.5, 0, 40)


FAULTS: dict[str, tuple[Edit, str]] = {
    "a picture of a part that is not there": (_unknown_picture, "names the part motor"),
    "forward the wrong way round": (_front("-y"), "plug does not lie at the front, which is -y"),
    "forward to the side": (_front("+x"), "plug does not lie at the front, which is +x"),
    "a front that is the middle": (_front("+y", "sensor"), "sensor does not lie at the front"),
    "a front of nothing": (_front("+y", "nose"), "the front names the placed part nose"),
    "a way to go and no front": (_no_front, "has the arrow tilt_forward, and the build no front"),
    "an arrow at nothing": (_arrow(kind="points_at", at="nose"), "names the placed part nose"),
    "a wheel that is not there": (
        _arrow(kind="wheel_forward", wheel="nose", side="left"),
        "names the placed part nose",
    ),
    "a wheel on the other side": (_wheeled("left", 180), "wheel in the step wave is not on the le"),
    "a wheel seen from behind the build": (_wheeled(seen_from=180), "wheel from its other side"),
    "a square plate for a wheel": (_square_plate_for_a_wheel, "wave is no wheel that rolls"),
    "a wheel in the middle": (_in_the_middle, "wheel in the step wave is not on the right"),
    # Head-on, the cosine of 90 degrees is a hair over none, which is no side.
    "a wheel seen head-on": (_wheeled(seen_from=90), "wheel from its other side or edge on"),
    "a wheel seen nearly head-on": (_wheeled(seen_from=65), "from its other side or edge on"),
    "a wheel seen from above": (_then(_wheeled(), _seen_at(0, 65)), "other side or edge on"),
    **{
        f"{kind} seen from {way}": (
            _then(_arrow(kind=kind), _seen_at(way, 5)),
            f"the step wave shows its arrow {kind} {seen} on",
        )
        for kind, seen in zip(WAYS_ALONG, ("edge", "end", "end"), strict=True)
        for way in (90, 270, 65, 115)
    },
    # The tilting arrow is an arc: from in front and above, or straight above, it is a plain line.
    **{
        f"tilt_forward seen from {way} and {up} up": (
            _then(_arrow(kind="tilt_forward"), _seen_at(way, up)),
            "the step wave shows its arrow tilt_forward edge on",
        )
        for way, up in ((90, 40), (270, 40), (0, 80))
    },
    **{
        f"{kind} seen level": (
            _then(_arrow(kind=kind), _seen_at(40, 5)),
            f"the step wave shows its arrow {kind} edge on",
        )
        for kind in WAYS_ROUND
    },
    "a wheel that lies flat": (_wheeled(lies=90), "wheel in the step wave is no wheel that rolls"),
    "a bar for a wheel": (_bar_for_a_wheel, "wheel in the step wave is no wheel that rolls"),
    "a roller for a wheel": (_wheeled(wide=18), "wheel in the step wave is no wheel that rolls"),
    "two bodies, each part on another": (_two_bodies, "the finished build is 2 bodies, not one"),
    "a run's file that is not there": (_ghost_source, "the run's file nowhere/nothing.py"),
    "a program on the print list": (_prints_a_program, "programs/check.ino, which is no file to"),
    "a camera a room away": (_far_camera, "so far away that it shows a speck"),
    "a picture longer than its part": (_longer_picture, "picture of screw ends at z = -16 mm"),
    "a hole only the picture has": (_wider_hole, "the picture of washer has a hole"),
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


@pytest.mark.parametrize(
    "data", [b"", b"solid plate\nendsolid plate\n", b"\0" * 84, b"// a program\n" * 20]
)
def test_a_file_to_print_that_no_slicer_opens_refuses_the_guide(
    data: bytes, tmp_path: Path
) -> None:
    def edit(guide: dict[str, Any]) -> None:
        listed = guide["files"][1]
        listed["sha256"], listed["size"]["value"] = hashlib.sha256(data).hexdigest(), len(data)

    folder = plant_guide(tmp_path, edit)
    (folder / "print" / "plate.stl").write_bytes(data)
    loaded = load(reader(folder), merged(folder))
    assert loaded is not None
    assert loaded.checked.reasons == ("the file print/plate.stl is not a mesh a slicer opens",)


def test_an_stl_in_its_binary_form_is_a_file_to_print(tmp_path: Path) -> None:
    data = b"\0" * 80 + (1).to_bytes(4, "little") + b"\0" * 50

    def edit(guide: dict[str, Any]) -> None:
        listed = guide["files"][1]
        listed["sha256"], listed["size"]["value"] = hashlib.sha256(data).hexdigest(), len(data)

    folder = plant_guide(tmp_path, edit)
    (folder / "print" / "plate.stl").write_bytes(data)
    loaded = load(reader(folder), merged(folder))
    assert loaded is not None
    assert loaded.checked.reasons == ()


def test_a_printed_part_whose_surface_is_open_refuses_the_guide(tmp_path: Path) -> None:
    data = mesh_glb(plate_triangles()[:-2])

    def edit(guide: dict[str, Any]) -> None:
        listed = guide["files"][0]
        listed["sha256"], listed["size"]["value"] = hashlib.sha256(data).hexdigest(), len(data)

    folder = plant_guide(tmp_path, edit)
    (folder / "parts" / "plate.glb").write_bytes(data)
    loaded = load(reader(folder), merged(folder))
    assert loaded is not None
    assert len(loaded.checked.reasons) == 1
    assert loaded.checked.reasons[0].startswith("the file parts/plate.glb gives no solid: ")
    assert "not closed" in loaded.checked.reasons[0]


def _counted(folder: Path) -> tuple[Read, list[str]]:
    asked: list[str] = []
    given = reader(folder)

    def read(name: str, most: int) -> bytes | None:
        asked.append(name)
        return given(name, most)

    return read, asked


def test_a_file_named_many_times_is_refused_before_any_is_read(tmp_path: Path) -> None:
    folder = plant_guide(tmp_path, lambda guide: guide["files"].extend(guide["files"][:1] * 300))
    read, asked = _counted(folder)
    loaded = load(read, merged(folder))
    assert loaded is not None
    assert loaded.checked.reasons == ("the file parts/plate.glb is named twice",)
    assert asked == ["guide.json"]


def test_the_files_are_held_to_one_total(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    folder = plant_guide(tmp_path)
    sizes = [len(data) for data, _ in FILES.values()]
    monkeypatch.setattr(folder_module, "MAX_TOTAL_BYTES", sizes[0] + sizes[1])
    read, asked = _counted(folder)
    loaded = load(read, merged(folder))
    assert loaded is not None
    assert loaded.guide is None
    assert loaded.checked.reasons[0].startswith("programs/check.ino: the guide's files are over ")
    monkeypatch.setattr(folder_module, "MAX_TOTAL_BYTES", sizes[0] - 1)
    asked.clear()
    assert load(read, merged(folder)) is not None
    # Nothing more is read once the total is passed.
    assert asked == ["guide.json", "parts/plate.glb"]


def test_one_file_of_a_guide_known_to_pass_is_read_alone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(folder_module, "_passed", {})
    folder = plant_guide(tmp_path)
    read, asked = _counted(folder)
    there = merged(folder)
    data = FILES["programs/check.ino"][0]
    sha256 = hashlib.sha256(data).hexdigest()
    # Not known yet: the whole guide is held to its rules first.
    assert taken(read, there, sha256, "file") == ("programs/check.ino", data)
    assert "print/plate.stl" in asked
    asked.clear()
    assert taken(read, there, sha256, "file") == ("programs/check.ino", data)
    assert asked == ["guide.json", "programs/check.ino"]
    # A program is no model, and a file that changed is not served.
    assert taken(read, there, sha256, "model") is None
    (folder / "programs" / "check.ino").write_bytes(b"// another\n")
    assert taken(read, there, sha256, "file") is None
    # Nor is any file of a guide that changed into one that fails.
    plant_guide(tmp_path, _count)
    assert taken(read, there, sha256, "file") is None


def test_a_file_of_a_run_that_lost_what_the_guide_comes_from_is_not_served(tmp_path: Path) -> None:
    folder = plant_guide(tmp_path)
    there = merged(folder)
    sha256 = hashlib.sha256(FILES["programs/check.ino"][0]).hexdigest()
    assert load(reader(folder), there) is not None
    (tmp_path / "worktrees" / "_integration" / "modules" / "stand" / "assembly.py").unlink()
    assert taken(reader(folder), there, sha256, "file") is None


def test_a_named_file_that_is_not_there_refuses_the_guide(tmp_path: Path) -> None:
    folder = plant_guide(tmp_path)
    (folder / "print" / "plate.stl").unlink()
    loaded = load(reader(folder), merged(folder))
    assert loaded is not None
    assert loaded.checked.reasons == ("the file print/plate.stl is not there",)


def test_a_file_that_is_a_link_refuses_the_guide(tmp_path: Path) -> None:
    folder = plant_guide(tmp_path)
    kept = tmp_path / "elsewhere.stl"
    (folder / "print" / "plate.stl").rename(kept)
    (folder / "print" / "plate.stl").symlink_to(kept)
    loaded = load(reader(folder), merged(folder))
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
    guide["schema"] = 3


def _yes_for_a_version(guide: dict[str, Any]) -> None:
    guide["schema"] = True


def _of_plug(**solid: Any) -> Edit:  # noqa: ANN401
    def edit(guide: dict[str, Any]) -> None:
        given = {"centre": at(0, 0, 0), **solid}
        _one(guide["parts"], "plug")["shape"] = [given]

    return edit


def _prism(*corners: tuple[float, float], **more: Any) -> Edit:  # noqa: ANN401
    outline = [list(corner) for corner in corners]
    return _of_plug(kind="prism", outline=outline, unit="mm", length=mm(6), **more)


ELL = ((-30, -30), (30, -30), (30, -20), (-20, -20), (-20, 30), (-30, 30))
STAR = ((0, 10), (6, -8), (-10, 3), (10, 3), (-6, -8))
SQUARE = ((-5, -5), (5, -5), (5, 5), (-5, 5))


def _screw_drawn(**sizes: Any) -> Edit:  # noqa: ANN401
    def edit(guide: dict[str, Any]) -> None:
        _one(guide["parts"], "screw")["drawn"]["sizes"] = sizes

    return edit


def _many_notes(guide: dict[str, Any]) -> None:
    guide["notes"] = guide["notes"] * 101


def _camera_a_kilometre_away(guide: dict[str, Any]) -> None:
    guide["assembly"][0]["camera"]["distance"] = mm(1e6)


def _nothing_to_see(guide: dict[str, Any]) -> None:
    guide["shopping"][2]["supplies"] = []


def _no_such_tool(guide: dict[str, Any]) -> None:
    guide["shopping"][2]["supplies"] = ["left_handed_hammer"]


def _one_tool_twice(guide: dict[str, Any]) -> None:
    guide["shopping"][2]["supplies"] = ["multimeter", "multimeter"]


def _one_part_twice(guide: dict[str, Any]) -> None:
    guide["shopping"][0]["gives"].append({"part": "nut", "count": pieces(1)})


def _resistor(**more: Any) -> Edit:  # noqa: ANN401
    def edit(guide: dict[str, Any]) -> None:
        _one(guide["parts"], "plug")["drawn"] = {"name": "resistor", **more}

    return edit


def _ohm(value: float) -> dict[str, Any]:
    return {"value": value, "unit": "ohm"}


def _screw_with_rings(guide: dict[str, Any]) -> None:
    _one(guide["parts"], "screw")["drawn"]["resistance"] = _ohm(100)


def test_a_resistor_s_picture_says_a_value_its_rings_can() -> None:
    for value in (1, 4.75, 10_000, 20_000, 1e9):
        held = guide_data()
        _resistor(resistance=_ohm(value))(held)
        assert guide_of(json.dumps(held).encode())[1] == ()


def test_a_convex_outline_is_read_whichever_way_round_it_is_given() -> None:
    for corners in (SQUARE, SQUARE[::-1], (*SQUARE, (-5, 0))):
        held = guide_data()
        _prism(*corners, bore=mm(4))(held)
        assert guide_of(json.dumps(held).encode())[1] == ()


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
        _yes_for_a_version,
        _many_notes,
        _camera_a_kilometre_away,
        _prism(*ELL),
        _prism(*STAR),
        _prism((0, 0), (5, 0), (10, 0)),
        _prism((0, 0), (0, 0), (5, 0), (5, 5)),
        _prism(*SQUARE, bore=mm(10)),
        _of_plug(kind="box", size=at(-6, -6, -6)),
        _of_plug(kind="box", size=at(6, 0, 6)),
        _of_plug(kind="box", size=at(1e308, 6, 6)),
        _of_plug(kind="cylinder", radius=mm(-3), length=mm(6)),
        _of_plug(kind="cylinder", radius=mm(3), length=mm(0)),
        _of_plug(kind="cylinder", radius=mm(3), length=mm(6), bore=mm(6)),
        _nothing_to_see,
        _no_such_tool,
        _one_tool_twice,
        _one_part_twice,
        _front("up"),
        # Past straight up the camera is on the build's other side; under the ground, left is right.
        *(_seen_at(0, elevation) for elevation in (-20, 0, 90, 160)),
        _arrow(kind="drive_backwards"),
        _arrow(kind="wheel_forward", wheel="plug"),
        # An arrow says what it means, and has no direction that could be the other one.
        *(_arrow(kind=kind, end=at(0, 9, 0)) for kind in WAYS_TO_GO),
        *(_arrow(kind=kind, sweep=deg(-90)) for kind in WAYS_TO_GO),
        _arrow(kind="points_at", at="sensor", start=at(0, 9, 0)),
        _arrow(kind="straight", start=at(9, 0, 0), end=at(0, 0, 0)),
        _resistor(),
        _resistor(resistance=_ohm(0)),
        _resistor(resistance=_ohm(12345)),
        _screw_with_rings,
        _screw_drawn(),
        _screw_drawn(length=mm(-5)),
        _screw_drawn(length=mm(1e7)),
        _screw_drawn(length=mm(10), nonsense=mm(1)),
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
    return re.findall(r'"([^"]+)"', found.group(1))


def test_the_app_draws_every_picture_and_wire_the_layout_names() -> None:
    text = (UI / "api" / "buildGuide.ts").read_text(encoding="utf-8")
    assert _listed(text, "DRAWINGS") == list(get_args(Drawing))
    assert _listed(text, "WIRE_COLOURS") == list(get_args(WireColour))
    found = re.search(r"export const DRAWN_SIZES[^=]*= \{(.*?)\};", text, re.S)
    assert found is not None
    rows = re.findall(r"(\w+): \[([^\]]*)\]", found.group(1))
    assert {name: tuple(re.findall(r'"(\w+)"', sizes)) for name, sizes in rows} == DRAWN_SIZES
    assert _listed(text, "SUPPLIES") == list(get_args(Supply))
    assert set(DRAWN_SIZES) <= set(get_args(Drawing))


def test_the_app_knows_every_way_to_go_and_every_front_the_layout_names() -> None:
    text = (UI / "api" / "buildGuide.ts").read_text(encoding="utf-8")
    forwards = list(get_args(Front.model_fields["forward"].annotation))
    assert _listed(text, "WAYS_TO_GO") == list(WAYS_TO_GO)
    assert _listed(text, "FORWARDS") == forwards
    assert list(WAYS) == forwards
    assert sorted(WAYS_ALONG + WAYS_ROUND) == sorted(WAYS_TO_GO)


def test_the_app_s_camera_opens_as_wide_as_the_rules_judge_by() -> None:
    text = (UI / "guide3d" / "stage.ts").read_text(encoding="utf-8")
    found = re.search(r"export const VIEW_DEGREES = ([\d.]+);", text)
    assert found is not None
    assert float(found.group(1)) == VIEW_DEGREES


def test_the_command_follows_two_dots_and_not_a_link(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    run, beside = tmp_path / "run", tmp_path / "beside"
    plant_guide(run)
    beside.mkdir()
    monkeypatch.chdir(beside)
    assert main(["check", "../run"]) == 0
    linked = tmp_path / "linked"
    linked.symlink_to(run)
    capsys.readouterr()
    assert main(["check", str(linked)]) == 2
    assert "link" in capsys.readouterr().err
    # Two dots after a link lead to where the link goes, not to where it lies.
    far = tmp_path / "far" / "deep"
    far.mkdir(parents=True)
    (beside / "out").symlink_to(far)
    plant_guide(beside / "run")
    assert main(["check", "out/../run"]) == 2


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
