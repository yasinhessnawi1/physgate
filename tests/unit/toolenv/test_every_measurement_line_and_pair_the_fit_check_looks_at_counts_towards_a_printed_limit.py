"""A small record cannot make the fit check work without end: what it does is counted.

A record of a few kilobytes can ask for millions of measurements: every screw in every pose, every
gear in every pose, every place of a pressed face, every pair of two groups. Each is counted, and
where a printed limit is reached the report says that it was checked in part and what was not
reached. No kernel is needed: what would measure is replaced by something that counts.
"""

from __future__ import annotations

import json
import math
import sys
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from assembly_records import box, count, deg, helper, mm, piece, record, screw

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
MOST = 50


class Counted:
    """Something that is called instead of the kernel, and how often it was."""

    def __init__(self, answer: Any) -> None:
        self.answer, self.calls = answer, 0

    def __call__(self, *_: Any, **__: Any) -> Any:
        self.calls += 1
        return self.answer


@pytest.fixture
def fit() -> ModuleType:
    return [helper(name) for name in HELPERS_IN_ORDER][-1]


def _poses(name: str, many: int) -> list[dict[str, Any]]:
    return [{"id": f"p{i}", "joints": {name: deg(i / 10)}} for i in range(many)]


TURN = {"id": "turn", "parent": None, "kind": "turn", "point": mm([0, 0, 0]), "axis": [0, 0, 1]}


@pytest.fixture
def built(fit: ModuleType, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Callable[..., Any]:
    """Make a check of a record whose bodies are shapes of nothing, a metre from each other."""
    solids = fit.solids

    def body(of: Any, name: str, part: str) -> Any:
        return solids.Body(name, of.id, part, object(), None, of.moves_with)

    monkeypatch.setattr(solids, "piece_body", lambda one, shape: body(one, one.id, solids.PIECE))
    monkeypatch.setattr(
        solids, "fastener_bodies", lambda one: [body(one, f"{one.id} shank", solids.SHANK)]
    )
    monkeypatch.setattr(solids.Motion, "shape", lambda *_: object())
    monkeypatch.setattr(solids, "bounds", lambda _: ((0.0, 0.0, 0.0), (1.0, 1.0, 1.0)))
    monkeypatch.setattr(fit, "MEASUREMENTS", MOST)
    monkeypatch.setattr(fit, "LOOKS", MOST)
    monkeypatch.setattr(fit, "LINES_DRAWN", MOST, raising=False)

    def make(**parts: Any) -> Any:
        read = fit.assembly_record.parse(json.dumps(record(**parts)))
        return fit.Fit(read, tmp_path)

    return make


def _only(monkeypatch: pytest.MonkeyPatch, check: Any, *wanted: str) -> None:
    """Leave of the check's stages the ``wanted`` ones."""
    for name in ("place_all", "measure_near", "islands", "floating", "groups", "clearances"):
        if name not in wanted:
            monkeypatch.setattr(check, name, lambda: None)


def _in_part(check: Any, stage: str) -> None:
    assert check.not_reached[0] == stage
    said = [one for one in check.findings if one.about == ("the check",)]
    assert len(said) == 1, "the report does not say that the check stopped"
    stopped = said[0]
    assert stopped.check == "not decided" and stage in stopped.text


def test_every_place_a_screw_takes_in_the_poses_is_counted(
    fit: ModuleType, built: Callable[..., Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(fit, "LOOKS", 10**6)
    check = built(
        joints=[TURN],
        poses=_poses("turn", 40),
        pieces=[piece("lid", box(9, 9, 9), moves_with="turn")],
        fasteners=[screw(f"s{i}", "M3", 8, "lid") for i in range(5)],
    )
    held = Counted(None)
    monkeypatch.setattr(fit.Relations, "_in_hole", held)
    _only(monkeypatch, check)
    check.run()
    assert 0 < held.calls <= MOST
    _in_part(check, "screws in their holes")


def test_every_way_two_gears_stand_to_each_other_is_counted(
    fit: ModuleType, built: Callable[..., Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(fit, "LOOKS", 10**6)
    mesh = {
        "kind": "gear_mesh",
        "a": "wheel",
        "b": "pinion",
        "axis": [0, 0, 1],
        "centre_a": mm([0, 0, 0]),
        "centre_b": mm([20, 0, 0]),
        "module": mm(1),
        "teeth_a": count(20),
        "teeth_b": count(20),
        "reason": "the drive",
    }
    check = built(
        joints=[TURN],
        poses=_poses("turn", 200),
        pieces=[piece("wheel", box(9, 9, 9), moves_with="turn"), piece("pinion", box(9, 9, 9))],
        relations=[mesh],
    )
    held = Counted(sys.modules["assembly_relations"].Teeth("is not looked at", "not decided"))
    monkeypatch.setattr(fit.Relations, "_held_to", held)
    _only(monkeypatch, check)
    check.run()
    assert 0 < held.calls <= MOST
    _in_part(check, "gear meshes")


def test_every_line_through_a_soft_piece_is_counted(
    fit: ModuleType, built: Callable[..., Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    class Shared:
        def faces(self) -> list[object]:
            return [object()] * 10

    drawn, place = Counted([(-0.1, 1.0)]), ((0.0, 0.0, 0.0), (0.0, 0.0, 1.0))
    monkeypatch.setattr(fit.solids, "solids_of", lambda _: [object()])
    monkeypatch.setattr(fit.solids, "common", lambda *_: Shared())
    monkeypatch.setattr(fit.solids, "extent", lambda *_: (0.0, 1.0))
    monkeypatch.setattr(fit.solids, "places_on", lambda *_: [place] * 100)
    monkeypatch.setattr(fit.solids, "stretches_on", drawn)
    check = built(pieces=[piece("tape", box(9, 9, 9))])
    with pytest.raises(fit.NotReachedError, match="lines"):
        check.relations._pressed(object(), object(), (0.0, 0.0, 1.0))
    assert 0 < drawn.calls <= MOST


@contextmanager
def _stopped(limit: type[Exception]) -> Iterator[None]:
    """What runs inside must raise ``limit``; to reach past the stand-ins is to have gone on."""
    with pytest.raises(limit):
        try:
            yield
        except limit:
            raise
        except Exception as exc:  # whatever a stand-in, or the code around it, raises
            pytest.fail(f"it went on past the place where its limit is reached: {exc}")


def _pairs(fit: ModuleType, monkeypatch: pytest.MonkeyPatch, apart: float = 9.0) -> Counted:
    """Count each pair whose boxes are looked at, and call each pair a gap."""
    looked = Counted(apart)
    monkeypatch.setattr(fit.solids, "box_gap", looked)
    monkeypatch.setattr(fit, "MEASUREMENTS", 10**6)
    monkeypatch.setattr(
        fit.Fit, "_pair", lambda _, a, b, pose, alike: fit.Pair(a, b, "gap", alike, apart)
    )
    return looked


def test_every_pair_of_two_groups_is_counted(
    fit: ModuleType, built: Callable[..., Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    looked = _pairs(fit, monkeypatch)
    check = built(pieces=[piece(f"a{i}", box(9, 9, 9)) for i in range(40)])
    pose = check.record.poses[0]
    group, rest = check.bodies[:20], check.bodies[20:]
    with pytest.raises(fit.NotReachedError, match="looks"):
        check._apart(group, rest, pose)
    assert looked.calls <= MOST


@pytest.mark.parametrize(
    ("stage", "said"),
    [("floating", "what touches nothing"), ("groups", "groups that touch nothing")],
)
def test_every_pair_looked_at_for_what_touches_nothing_is_counted(
    fit: ModuleType,
    built: Callable[..., Any],
    monkeypatch: pytest.MonkeyPatch,
    stage: str,
    said: str,
) -> None:
    looked = _pairs(fit, monkeypatch)
    hold = {"kind": "held", "gap": mm(9), "reason": "a strap"}
    check = built(
        joints=[TURN],
        poses=_poses("turn", 30),
        pieces=[piece(f"a{i}", box(9, 9, 9)) for i in range(8)],
        relations=[hold | {"a": f"a{i}", "b": f"a{i + 1}"} for i in range(0, 8, 2)],
    )
    _only(monkeypatch, check, stage)
    check.run()
    assert looked.calls <= MOST
    _in_part(check, said)


def test_every_pose_of_a_stated_distance_is_counted(
    fit: ModuleType, built: Callable[..., Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    _pairs(fit, monkeypatch)
    poses = _poses("turn", 200)
    check = built(
        joints=[TURN],
        poses=poses,
        pieces=[piece("arm", box(9, 9, 9)), piece("post", box(9, 9, 9))],
        relations=[
            {
                "kind": "clearance",
                "a": "arm",
                "b": "post",
                "at_least": mm(3),
                "poses": [pose["id"] for pose in poses],
            }
        ],
    )
    _only(monkeypatch, check, "clearances")
    check.run()
    _in_part(check, "stated distances")


@pytest.mark.parametrize(("near", "limit"), [(0.0, "measurements"), (9.0, "looks")])
def test_every_pair_of_the_solids_of_one_piece_is_counted(
    fit: ModuleType, monkeypatch: pytest.MonkeyPatch, near: float, limit: str
) -> None:
    measured, looked = Counted(9.0), Counted(near)
    monkeypatch.setattr(fit.solids, "solids_of", lambda _: [object() for _ in range(40)])
    monkeypatch.setattr(fit.solids, "bounds", lambda _: None)
    monkeypatch.setattr(fit.solids, "distance", measured)
    monkeypatch.setattr(fit.solids, "box_gap", looked)
    monkeypatch.setitem(sys.modules, "build123d", ModuleType("build123d"))
    monkeypatch.setattr(sys.modules["build123d"], "Compound", object, raising=False)
    most = {"measurements": 10**6, "looks": 10**6} | {limit: MOST}
    with pytest.raises(fit.NotReachedError, match=limit):
        fit.solids.pieces_of(object(), fit.Work(most["measurements"], most["looks"], 0))
    assert (measured if limit == "measurements" else looked).calls <= MOST


class _Shape:
    """A shape, face or edge of nothing, that is whatever is asked of it."""

    volume = area = 1.0

    def __init__(self, *_: Any) -> None: ...

    def __mul__(self, _: Any) -> _Shape:
        return self

    def faces(self) -> list[_Shape]:
        return [_Shape()]

    def moved(self, _: Any) -> _Shape:
        return self

    def make_line(self, *_: Any) -> _Shape:
        return self


POINT = (0.0, 0.0, 0.0)
UP = (0.0, 0.0, 1.0)
DRIVE = {
    "kind": "gear_mesh",
    "a": "a0",
    "b": "a1",
    "axis": [0, 0, 1],
    "centre_a": mm([0, 0, 0]),
    "centre_b": mm([20, 0, 0]),
    "module": mm(1),
    "teeth_a": count(20),
    "teeth_b": count(20),
    "reason": "the drive",
}
RELATIONS = [
    {"kind": "held", "a": "a0", "b": "a1", "gap": mm(5), "reason": "a strap"},
    {
        "kind": "crush",
        "a": "a0",
        "b": "a1",
        "depth": mm(1),
        "direction": [0, 0, 1],
        "reason": "soft",
    },
    {"kind": "press_fit", "a": "a0", "b": "a1", "interference": mm(0.01), "reason": "pressed"},
    DRIVE,
    {"kind": "thread", "a": "s0", "b": "a0", "engagement": mm(5)},
]


def _asked(check: Any, solids: Any, place: str) -> Any:
    """What each counted place is called with."""
    a, b = check.bodies[:2]
    pose, shape = check.record.poses[0], _Shape()
    stated = {relation.kind: relation for relation in check.record.relations}
    cover = sys.modules["assembly_relations"].Cover(shape)
    relations, work = check.relations, check.work
    return {
        "placed": lambda: check.placed(a, pose),
        "measure": lambda: check.measure(a, b, pose),
        "_between": lambda: check._between("a0", "a1", pose),
        "measure_near": check.measure_near,
        "_islands": lambda: check._islands(a),
        "_joined": lambda: check._joined(pose),
        "_held": lambda: check._held(a, pose),
        "holes": lambda: relations.holes(check.record.fasteners[0], check.bodies),
        "gears": lambda: relations.gears(check.bodies),
        "cover": lambda: relations.cover(a, b, pose, ["home"], shape),
        "_crush": lambda: relations._crush(stated["crush"], a, pose, ["home"], shape, cover),
        "_press_fit": lambda: relations._press_fit(stated["press_fit"], ["home"], shape, cover),
        "_pressed": lambda: relations._pressed(shape, shape, UP),
        "_thread": lambda: relations._thread(stated["thread"], pose, ["home"], shape, cover),
        "_not_those_teeth": lambda: relations._not_those_teeth(
            shape, POINT, UP, stated["gear_mesh"], "a"
        ),
        "_around": lambda: relations._around(check.record.fasteners[0], shape, pose),
        "thick": lambda: solids.thick(shape, work),
        "chords": lambda: solids.chords(shape, shape, 1.0, 0.0, 1.0, work),
    }[place]


@pytest.mark.parametrize(
    ("place", "limit", "most"),
    [
        ("placed", "MEASUREMENTS", 0),
        ("measure", "MEASUREMENTS", 0),
        ("measure", "LOOKS", 0),
        ("_between", "LOOKS", 0),
        ("measure_near", "LOOKS", 0),
        ("_islands", "MEASUREMENTS", 0),
        ("_islands", "MEASUREMENTS", 2),
        ("_islands", "LOOKS", 0),
        ("_joined", "LOOKS", 0),
        ("_held", "LOOKS", 0),
        ("holes", "LOOKS", 0),
        ("holes", "MEASUREMENTS", 0),
        ("gears", "LOOKS", 0),
        ("gears", "MEASUREMENTS", 0),
        ("cover", "MEASUREMENTS", 0),
        ("_crush", "MEASUREMENTS", 0),
        ("_press_fit", "MEASUREMENTS", 0),
        ("_pressed", "MEASUREMENTS", 0),
        ("_pressed", "LINES_DRAWN", 0),
        ("_thread", "MEASUREMENTS", 0),
        ("_not_those_teeth", "LINES_DRAWN", 0),
        ("_around", "LINES_DRAWN", 0),
        ("thick", "LINES_DRAWN", 0),
        ("chords", "LINES_DRAWN", 0),
    ],
)
def test_no_place_that_measures_or_looks_goes_on_where_its_limit_is_reached(
    fit: ModuleType,
    built: Callable[..., Any],
    monkeypatch: pytest.MonkeyPatch,
    place: str,
    limit: str,
    most: int,
) -> None:
    solids, said = fit.solids, sys.modules["assembly_relations"]
    _pairs(fit, monkeypatch, math.inf if (place, most) == ("_islands", 0) else 9.0)
    for name in ("MEASUREMENTS", "LOOKS", "LINES_DRAWN"):
        monkeypatch.setattr(fit, name, 10**6)
    monkeypatch.setattr(fit, limit, most)
    kernel = ModuleType("build123d")
    for name, made in (
        ("Compound", _Shape),
        ("Vertex", _Shape),
        ("Location", _Shape),
        ("Vector", _Shape),
        ("Edge", _Shape()),
    ):
        setattr(kernel, name, made)
    monkeypatch.setitem(sys.modules, "build123d", kernel)
    for name, answer in (
        ("pieces_of", [_Shape()] * 2),
        ("solids_of", [_Shape()]),
        ("distance", 9.0),
        ("common", None),
        ("less", None),
        ("along", _Shape()),
        ("ring", _Shape()),
        ("extent", (0.0, 1.0)),
        ("volume_of", 1.0),
        ("arcs", (0, 0.0)),
        ("places_on", [(POINT, UP)]),
        ("stretches_on", [(-0.1, 1.0)]),
        ("_inside", []),
    ):
        monkeypatch.setattr(solids, name, lambda *_, answer=answer, **__: answer)
    if place != "chords":
        monkeypatch.setattr(solids, "chords", lambda *_: [5.0])
    if place == "_pressed":
        monkeypatch.setattr(solids, "common", lambda *_: _Shape())
    if place == "thick":
        monkeypatch.setattr(solids, "volume_of", lambda _: 0.001)
    monkeypatch.setattr(said, "_stretches", lambda *_: [(0.0, 5.0)])
    if place == "_around":
        # One round face about the screw.
        face = type(
            "Face", (), {"axis_of_rotation": type("Axis", (), dict(position=0, direction=0))}
        )
        faces: tuple[tuple[str, Any], ...] = (
            ("_cylinders", [face]),
            ("_vec", UP),
            ("_radius", 2),
            ("_outward", -1),
        )
        for name, given in faces:
            monkeypatch.setattr(said, name, lambda *_, given=given: given)
    others: tuple[tuple[str, Any], ...] = (
        ("_in_hole", None),
        ("_held_to", said.Teeth("is not looked at", "not decided")),
        ("_crush", {}),
        ("_press_fit", {}),
        ("_mesh", None),
        ("_pressed", (0.0, 1.0)),
    )
    for name, given in others:
        if name != place:
            monkeypatch.setattr(fit.Relations, name, lambda *_, given=given: given)
    check = built(
        pieces=[piece("a0", box(9, 9, 9)), piece("a1", box(9, 9, 9))],
        fasteners=[screw("s0", "M3", 8, "a0")],
        relations=RELATIONS,
    )
    if place != "placed":
        monkeypatch.setattr(check, "placed", lambda *_: _Shape())
    if place in ("_between", "measure_near", "_held"):
        apart = fit.Pair(*check.bodies[:2], "gap", ["home"], 9.0)
        monkeypatch.setattr(check, "measure", lambda *_: apart)
    with _stopped(fit.NotReachedError):
        _asked(check, solids, place)()


def test_a_piece_is_not_said_to_float_where_something_nearer_could_not_be_measured(
    fit: ModuleType, built: Callable[..., Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    check = built(pieces=[piece(name, box(9, 9, 9)) for name in ("one", "two", "three")])
    one, two, three = check.bodies
    apart = fit.Pair(one, two, "gap", ["home"], 9.0)
    failed = fit.Pair(one, three, "not decided", ["home"], why="the kernel gave up")
    monkeypatch.setattr(check, "_resting", lambda: [one])
    monkeypatch.setattr(check, "nearest", lambda *_: (apart, [failed]))
    check.floating()
    assert [(found.check, found.about) for found in check.findings] == [
        ("not decided", ("one", "three"))
    ]


def test_a_long_check_says_now_and_then_what_it_is_doing_and_not_in_its_report(
    fit: ModuleType, capsys: pytest.CaptureFixture[str]
) -> None:
    now = [100.0]
    work = fit.Work(99, 99, 99, clock=lambda: now[0])
    work.stage = "gear meshes"
    for second in range(61):
        now[0] = 100.0 + second
        work.measure()
        work.look()
    said = capsys.readouterr()
    assert said.out == "" and len(said.err.splitlines()) == 60 // fit.solids.TELL_EVERY_S == 4
    assert all("gear meshes" in line for line in said.err.splitlines())
    assert "16 solids" in said.err.splitlines()[0]


def test_each_stage_of_the_check_is_named_while_it_runs(
    fit: ModuleType,
    built: Callable[..., Any],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _pairs(fit, monkeypatch)
    monkeypatch.setattr(fit.solids, "TELL_EVERY_S", 0)
    built(pieces=[piece(name, box(9, 9, 9)) for name in ("one", "two")]).run()
    said = capsys.readouterr().err
    assert "where the pieces stand" in said and "what touches nothing" in said


def test_what_is_counted_never_passes_its_limit_and_the_limit_itself_is_reached(
    fit: ModuleType,
) -> None:
    work = fit.Work(2, 3, 4)
    for count_one, most in ((work.measure, 2), (work.look, 3), (work.line, 4)):
        count_one(most)
        with pytest.raises(fit.NotReachedError, match=str(most)):
            count_one()
    assert list(work.done.values()) == [2, 3, 4]


def test_a_record_s_relations_are_not_all_read_again_for_every_pair(
    fit: ModuleType, built: Callable[..., Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(fit, "LOOKS", 10**6)
    hold = {"kind": "held", "gap": mm(5), "reason": "a strap", "a": "a0", "b": "a1"}
    check = built(pieces=[piece(f"a{i}", box(9, 9, 9)) for i in range(4)], relations=[hold])
    read = check.record.relations

    class Once(tuple[Any, ...]):
        def __iter__(self) -> Any:
            raise AssertionError("every relation is read again for one pair")

    object.__setattr__(check.relations, "record", type("R", (), {"relations": Once(read)}))
    one, other, third = check.bodies[:3]
    assert check.relations.reaches(one, other, 4.0) == "hold of a0 and a1"
    assert check.relations.reaches(one, other, 6.0) == ""
    assert check.relations.reaches(one, third, 0.0) == ""


def test_each_limit_on_the_work_is_in_the_printed_table(fit: ModuleType) -> None:
    from_table = {
        name: fit.TOLERANCES[name]["value"] for name in ("measurements", "looks", "lines")
    }
    assert from_table == {
        "measurements": fit.MEASUREMENTS,
        "looks": fit.LOOKS,
        "lines": fit.LINES_DRAWN,
    }


@pytest.mark.parametrize(
    ("most", "state", "code"), [(MOST, "checked", 0), (1, "checked in part", 0)]
)
def test_the_program_writes_its_whole_report_whether_or_not_a_limit_is_reached(
    fit: ModuleType,
    built: Callable[..., Any],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    most: int,
    state: str,
    code: int,
) -> None:
    _pairs(fit, monkeypatch)
    monkeypatch.setattr(fit, "MEASUREMENTS", most)
    monkeypatch.setattr(fit.geometry, "library_versions", dict)
    given = record(pieces=[piece("one", box(9, 9, 9)), piece("two", box(9, 9, 9))])
    (tmp_path / "modules" / "integration").mkdir(parents=True)
    (tmp_path / fit.assembly_record.PLACE).write_text(json.dumps(given), encoding="utf-8")
    out = tmp_path / "fit.json"
    assert fit.main([str(tmp_path), "--out", str(out)]) == code
    report, text = json.loads(out.read_text(encoding="utf-8")), capsys.readouterr().out
    assert report["state"] == state and "findings" in report
    assert 0 < report["measured"]["value"] <= most
    stopped = [one for one in report["findings"] if one["about"] == ["the check"]]
    assert len(stopped) == len(report["not_reached"][:1])
    assert ("Not finished. Not reached: " in text) == (state == "checked in part")


def test_a_chain_of_joints_is_worked_out_once_and_not_at_every_look(
    fit: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    joints = [TURN | {"id": f"j{i}", "parent": f"j{i - 1}" if i else None} for i in range(9)]
    poses = [{"id": "home", "joints": {"j4": deg(5), "j8": deg(3)}}]
    read = fit.assembly_record.parse(
        json.dumps(record(joints=joints, poses=poses, pieces=[piece("one", box(9, 9, 9))]))
    )
    motion, (pose,) = fit.Motion(read.joints), read.poses
    first = motion.between("j8", "j2", pose)
    assert first == (("j3", 0.0), ("j4", 5.0), ("j5", 0.0), ("j6", 0.0), ("j7", 0.0), ("j8", 3.0))
    assert [joint.id for joint in motion.chain("j2")] == ["j2", "j1", "j0"]

    def again(*_: Any) -> Any:
        raise AssertionError("the chain is walked again")

    monkeypatch.setattr(fit.Motion, "chain", again)
    assert motion.between("j8", "j2", pose) == first


def test_a_chain_or_a_stack_of_washers_longer_than_any_design_s_is_refused(
    fit: ModuleType,
) -> None:
    refused = sys.modules["result_file"].HelperRefusedError

    def chain(many: int) -> str:
        joints = [TURN | {"id": f"j{i}", "parent": f"j{i - 1}" if i else None} for i in range(many)]
        return json.dumps(record(joints=joints, pieces=[piece("one", box(9, 9, 9))]))

    def washers(many: int) -> str:
        washer = {"standard": "ISO 7089", "under": "head"}
        fastener = screw("s", "M3", 30, "one", washers=[washer] * many)
        return json.dumps(record(pieces=[piece("one", box(9, 9, 9))], fasteners=[fastener]))

    read = fit.assembly_record
    assert len(read.parse(chain(read.MAX_CHAIN)).joints) == read.MAX_CHAIN
    with pytest.raises(refused, match="chain"):
        read.parse(chain(read.MAX_CHAIN + 1))
    assert len(read.parse(washers(read.MAX_WASHERS)).fasteners[0].washers) == read.MAX_WASHERS
    with pytest.raises(refused, match="washers"):
        read.parse(washers(read.MAX_WASHERS + 1))


def test_pairs_of_one_entry_s_own_parts_are_counted_too(
    fit: ModuleType, built: Callable[..., Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    check = built(pieces=[piece("one", box(9, 9, 9))])
    check.bodies = check.bodies * 20
    with pytest.raises(fit.NotReachedError, match="looks"):
        check.measure_near()


@pytest.mark.parametrize("many", [30, 200])
def test_the_places_on_a_face_are_counted_or_refused_before_any_is_looked_up(
    fit: ModuleType, monkeypatch: pytest.MonkeyPatch, many: int
) -> None:
    projected = Counted((0.0, POINT, POINT))

    class Vertex:
        def __init__(self, *_: Any) -> None:
            self.distance_to_with_closest_points = projected

    class Point:
        X = Y = Z = 0.0

    class Face:
        def tessellate(self, *_: Any) -> Any:
            return [Point()] * 3, [(0, 1, 2)] * many

    kernel = ModuleType("build123d")
    kernel.Vertex = Vertex  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "build123d", kernel)
    monkeypatch.setattr(fit.solids, "PLACES", 100)
    refused = fit.NotReachedError if many <= 100 else fit.KernelRefusedError
    with _stopped(refused):
        fit.solids.places_on(Face(), fit.Work(0, 0, 20 if many <= 100 else 10**6))
    assert projected.calls == 0


def test_a_hold_that_joins_a_group_is_not_called_unneeded(
    fit: ModuleType, built: Callable[..., Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(fit, "LOOKS", 10**6)
    hold = {"kind": "held", "a": "c", "b": "base", "gap": mm(1.5), "reason": "tape"}
    names = ("base", "boss", "c", "d")
    check = built(pieces=[piece(name, box(9, 9, 9)) for name in names], relations=[hold])
    # Two pairs that touch, and the hold alone between them.
    gaps = {("base", "boss"): 0.0, ("c", "d"): 0.0, ("base", "c"): 1.5}
    monkeypatch.setattr(fit.solids, "box_gap", lambda *_: 0.0)
    monkeypatch.setattr(
        fit.Fit,
        "_pair",
        lambda _, a, b, pose, alike: fit.Pair(a, b, "gap", alike, gaps.get((a.id, b.id), 9.0)),
    )
    monkeypatch.setattr(check, "islands", lambda: None)
    check.run()
    assert [one.text for one in check.findings] == []


@pytest.mark.parametrize(
    ("lost", "unneeded"),
    [
        (None, [("cap", "far"), ("s", "far")]),
        ("cap", [("s", "far")]),
        ("s head", [("cap", "far")]),
    ],
)
def test_a_relation_of_a_body_that_could_not_be_placed_is_not_called_unneeded(
    fit: ModuleType,
    built: Callable[..., Any],
    monkeypatch: pytest.MonkeyPatch,
    lost: str | None,
    unneeded: list[tuple[str, str]],
) -> None:
    solids = fit.solids
    # A screw has two bodies: where one of them is lost, it was not measured whole.
    monkeypatch.setattr(
        solids,
        "fastener_bodies",
        lambda one: [
            solids.Body(f"{one.id} {part}", one.id, part, object(), None, one.moves_with)
            for part in (solids.SHANK, solids.HEAD)
        ],
    )
    holds = [
        {"kind": "held", "a": a, "b": "far", "gap": mm(1.5), "reason": "tape"} for a in ("cap", "s")
    ]
    check = built(
        pieces=[piece(name, box(9, 9, 9)) for name in ("cap", "far")],
        fasteners=[screw("s", "M3", 8, "cap")],
        relations=holds,
    )
    place = fit.Fit.bounds

    def bounds(self: Any, body: Any, pose: Any) -> Any:
        if body.id == lost:
            raise fit.KernelRefusedError("the kernel failed")
        return place(self, body, pose)

    monkeypatch.setattr(fit.Fit, "bounds", bounds)
    check.place_all()
    check.unneeded()
    said = [one.about for one in check.relations.findings if "not needed" in one.text]
    assert said == unneeded
    assert [one.about for one in check.findings if "be placed" in one.text] == (
        [(lost,)] if lost else []
    )


@pytest.mark.parametrize("taken", [0.05, -0.5])
def test_two_ways_that_disagree_are_refused_however_large_the_parts(
    fit: ModuleType, monkeypatch: pytest.MonkeyPatch, taken: float
) -> None:
    # Ten litres, cut by a part that no way finds to share a thing with it but the volume left.
    volumes = {"whole": 1e7, "left": 1e7 - taken, None: 0.0}
    monkeypatch.setattr(fit.solids, "volume_of", volumes.__getitem__)
    monkeypatch.setattr(fit.solids, "common", lambda *_: None)
    monkeypatch.setattr(fit.solids, "less", lambda *_: "left")
    with pytest.raises(fit.KernelRefusedError, match="one way"):
        fit.solids.shared("whole", "whole")
