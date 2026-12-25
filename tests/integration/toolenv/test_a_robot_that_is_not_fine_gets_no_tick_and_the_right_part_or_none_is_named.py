"""What a report may say of a run: when it gets a tick, and when a part is named.

The runs are written here as what a run says of itself, so each rule is asked alone: a whole
run, nothing reset, the thing done to a sound robot, no trace out of its limits unseen, and no
part named that a broken part has not shown to be named rightly.
"""

from __future__ import annotations

import json
from typing import Any

import pytest
from robotsim_rig import ask

pytestmark = pytest.mark.integration

STAND = {"outcome": "stood", "because": "a"}
OFF = {"motors": "off", "because": "a"}
SIGNALS, ELECTRICAL = "firmware, a sensor or its wiring", "electrical"
CUT = "cut short at 0.300 s of 8.000 s: it broke"


def at(value: float) -> dict[str, Any]:
    return {"value": value, "unit": "s"}


def ran(outcome: str, asked: dict[str, Any] | None = None, **change: Any) -> dict[str, Any]:
    """A robot pushed at 1 s that fell at 2 s and let its motors go at 2.5 s, but for ``change``."""
    push = {"after_let_go": at(1)}
    return {
        "asked": {"pushes": [push], "pack": [], "laid_down": None, **(asked or {})},
        "outcome": {"value": outcome, "reason": "so it was"},
        "spoiled_by": [],
        "let_go_after_power_on": at(0.1),
        "motors_at_the_end": "off",
        "motors_last_went_off": at(2.5),
        "body_first_touched_the_floor": at(2) if outcome == "fell" else None,
        **change,
    }


def left(key: str, when: float, role: str = SIGNALS, points: bool = True) -> dict[str, Any]:
    return {"key": key, "role": role, "what": key, "points": points,
            "left_its_limit_after_let_go": at(when)}  # fmt: skip


JUDGE = """
from verdict import crossed, judge
expect, measured, left = json.loads(sys.argv[2])
seen = crossed(expect, measured, left)
lacking = json.loads(sys.argv[3]) if sys.argv[3].startswith("[") else []
verdict = judge(expect, measured, seen, drift_seen=sys.argv[3] != "unseen", no_limit=lacking)
out([*verdict, [[c["made_to"], c["unsound"]] for c in seen]])
"""


def judged(expect: Any, measured: Any, *traces: Any) -> tuple[bool | None, Any, Any]:
    verdict, why, seen = ask(JUDGE, json.dumps([expect, measured, traces]), "[]")
    return verdict, why, seen


LAID = {"after_let_go": at(1), "given": True, "on_the_floor_in_the_hand": True}
PACK = {"pushes": [], "pack": [{"after_let_go": at(1)}]}


@pytest.mark.parametrize(
    ("expect", "measured", "verdict"),
    [
        (OFF, ran("fell"), True),
        (STAND, ran("stood"), True),
        (STAND, ran("fell"), False),
        (None, ran("stood"), None),
        # Every tick needs the whole run, no reset and no failed self-check.
        (OFF, ran("fell", spoiled_by=[CUT]), None),
        (OFF, ran("not decided", spoiled_by=["the chip reset itself during the run"]), None),
        (STAND, ran("stood", spoiled_by=["the firmware's own self-check failed"]), None),
        ({"outcome": "fell", "because": "a"}, ran("fell"), True),
        ({"outcome": "fell", "because": "a"}, ran("fell", spoiled_by=[CUT]), None),
        # A fall that was seen is a fall whatever came after it.
        (STAND, ran("fell", spoiled_by=[CUT]), False),
        (OFF, ran("fell", motors_at_the_end="on", motors_last_went_off=None), False),
        # No command just now is not switched off, and not left on either.
        (OFF, ran("fell", motors_at_the_end="no command", motors_last_went_off=None), None),
        ({"motors": "on", "because": "a"},
         ran("fell", motors_at_the_end="no command", motors_last_went_off=None), None),
        (OFF, ran("not decided", let_go_after_power_on=None, motors_at_the_end=None,
                  motors_last_went_off=None), None),
        (OFF, ran("not decided", let_go_after_power_on=None), None),
        # What the scenario does must have been done, and done to a robot that ran till then.
        (OFF, ran("fell", body_first_touched_the_floor=at(0.5)), None),
        (OFF, ran("fell", motors_last_went_off=at(0.5)), None),
        (OFF, ran("stood"), None),
        (OFF, ran("not decided", {"pushes": [], "laid_down": LAID}), True),
        (OFF, ran("not decided", {"pushes": [], "laid_down":
                                  {**LAID, "on_the_floor_in_the_hand": False}}), None),
        # An empty pack is to switch the motors off before the robot falls, not after.
        (OFF, ran("fell", PACK, motors_last_went_off=at(1.8)), True),
        (OFF, ran("fell", PACK), None),
    ],
)  # fmt: skip
def test_a_run_gets_a_tick_only_when_nothing_speaks_against_it(
    expect: Any, measured: Any, verdict: bool | None
) -> None:
    found, why, _ = judged(expect, measured)
    assert found is verdict, why
    assert why or found is not None or expect is None, "an open question says why it is open"


def test_a_robot_that_stood_with_a_trace_out_of_its_limits_gets_a_cross() -> None:
    drifts = left("drift", 5.8, "control", points=False)
    assert judged(STAND, ran("stood"), drifts)[:2] == (False, "it stood, but not as it should")


@pytest.mark.parametrize(
    ("expect", "measured", "verdict"),
    [
        (STAND, ran("stood"), None),
        (OFF, ran("fell"), None),
        ({"outcome": "fell", "because": "a"}, ran("fell"), None),
        # What was seen to go wrong went wrong, whatever else nobody could judge.
        (STAND, ran("fell"), False),
        (OFF, ran("fell", motors_at_the_end="on", motors_last_went_off=None), False),
    ],
)
def test_a_missing_limit_costs_the_tick_and_takes_back_no_cross(
    expect: Any, measured: Any, verdict: bool | None
) -> None:
    whole = ask(JUDGE, json.dumps([expect, measured, []]), "[]")
    lacking = ask(JUDGE, json.dumps([expect, measured, []]), '["floor_force", "tilt"]')
    assert whole[0] is (verdict is None) and lacking[0] is verdict
    if verdict is None:
        assert lacking[1] == "no limit was given for floor force, tilt, so nobody checked it"


def test_a_robot_whose_drift_was_not_seen_is_not_said_to_stand_as_it_should() -> None:
    verdict, why, _ = ask(JUDGE, json.dumps([STAND, ran("stood"), []]), "unseen")
    assert (verdict, why) == (None, "how fast it rolled away was not seen")


IN_PART = "from verdict import in_part; out(in_part(json.loads(sys.argv[2])))"
TOO_HARD = "motors went off as they should; the pads take more than they are made for"


@pytest.mark.parametrize("where", ["usually", "otherwise"])
def test_a_floor_that_hits_harder_than_the_pads_bear_costs_the_tick(where: str) -> None:
    force = [left("force", 2.1, "mechanical", points=False)]
    given = {
        "as_the_design_wants": True, "why": None, "measured": ran("fell"),
        "left": force if where == "usually" else [],
        "modelled_otherwise_too": [{"left": {"force": "a"} if where == "otherwise" else {}}],
    }  # fmt: skip
    told = ask(IN_PART, json.dumps(given))
    assert (told["as_the_design_wants"], told["as_wanted_in_part"]) == (None, True)
    assert told["why"] == TOO_HARD
    sound = ask(IN_PART, json.dumps({**given, "left": [], "modelled_otherwise_too": []}))
    assert (sound["as_the_design_wants"], sound["as_wanted_in_part"]) == (True, False)
    crossed = ask(IN_PART, json.dumps({**given, "as_the_design_wants": False}))
    assert (crossed["as_the_design_wants"], crossed["as_wanted_in_part"]) == (False, False)


@pytest.mark.parametrize(
    ("measured", "trace", "seen", "verdict"),
    [
        # Leaning and lying on the floor is what a push over is for, after the push.
        (ran("fell"), left("tilt", 1.5, "control", points=False), [True, False], True),
        (ran("fell"), left("tilt", 0.5, "control", points=False), [False, True], None),
        # A part that was wrong before the robot was down says the robot was not sound.
        (ran("fell"), left("count left", 1.5), [False, True], None),
        (ran("fell"), left("count left", 2.4), [False, False], True),
        # In the same instant as the fall it was still before anything hit the robot.
        (ran("fell"), left("count left", 2.0), [False, True], None),
        (ran("not decided", {"pushes": [], "laid_down": LAID}), left("count left", 1.2),
         [False, False], True),
        (ran("fell"), left("force", 2.1, "mechanical", points=False), [False, False], True),
        (ran("fell", PACK, motors_last_went_off=at(1.8)), left("pack", 1.6, ELECTRICAL),
         [True, False], True),
        (ran("fell"), left("pack", 1.6, ELECTRICAL), [False, True], None),
    ],
)  # fmt: skip
def test_what_the_scenario_made_the_robot_do_is_told_from_a_robot_that_was_not_sound(
    measured: Any, trace: Any, seen: list[bool], verdict: bool | None
) -> None:
    found, _, marks = judged(OFF, measured, trace)
    assert (marks, found) == ([seen], verdict)


def run(verdict: bool | None = False, *traces: Any, **more: Any) -> dict[str, Any]:
    return {
        "as_the_design_wants": verdict,
        "left": [{"unsound": True, "made_to": False, **trace} for trace in traces],
        "look_first_at": None,
        "firmware_did_what_is_not_modelled": [],
        **more,
    }


COUNT, MOTOR = left("count left", 0.2), left("motor left", 0.1, ELECTRICAL)
POINT = """
from verdict import may_point, pointer
faults, one = json.loads(sys.argv[2])
may = may_point(faults)
out([may, (pointer(one, may) or {}).get("key")])
"""


@pytest.mark.parametrize("used", [["mpu6050:0x06"], None])
def test_a_run_whose_firmware_was_not_wholly_modelled_names_no_part_and_vouches_for_no_trace(
    used: list[str] | None,
) -> None:
    broken, one = run(False, COUNT, whose=SIGNALS), run(None, COUNT)
    assert ask(POINT, json.dumps([[broken], one])) == [["count left"], "count left"]
    not_so = {"firmware_did_what_is_not_modelled": used}
    assert ask(POINT, json.dumps([[broken], one | not_so])) == [["count left"], None]
    assert ask(POINT, json.dumps([[broken | not_so], one])) == [[], None]
    # Nor does it take from a trace what a run that counts has shown.
    other = run(False, COUNT, whose=ELECTRICAL) | not_so
    assert ask(POINT, json.dumps([[broken, other], one])) == [["count left"], "count left"]


@pytest.mark.parametrize(
    ("faults", "one", "may", "named"),
    [
        # A trace names a part once a part broken on purpose has shown it right.
        ([run(False, COUNT, whose=SIGNALS)], run(False, COUNT), ["count left"], "count left"),
        ([], run(False, COUNT), [], None),
        ([run(False, MOTOR, whose=ELECTRICAL)], run(False, COUNT), ["motor left"], None),
        # And never again once it spoke for another role's fault.
        ([run(False, COUNT, whose=SIGNALS), run(False, COUNT, whose=ELECTRICAL)],
         run(False, COUNT), [], None),
        # Two roles named at once name nobody.
        ([run(False, COUNT, whose=SIGNALS), run(False, MOTOR, whose=ELECTRICAL)],
         run(False, MOTOR, COUNT), ["count left", "motor left"], None),
        # A trace that shows a robot going wrong, and not why, names nobody.
        ([run(False, left("tilt", 0.1, SIGNALS, points=False), whose=SIGNALS)],
         run(False, left("tilt", 0.1, SIGNALS, points=False)), [], None),
        ([run(False, COUNT, whose=SIGNALS)], run(False, {**COUNT, "unsound": False}),
         ["count left"], None),
        ([run(False, COUNT, whose=SIGNALS)], run(True, COUNT), ["count left"], None),
        ([run(False, COUNT, whose=SIGNALS)], run(None, COUNT), ["count left"], "count left"),
    ],
)  # fmt: skip
def test_a_part_is_named_only_by_a_trace_that_broken_parts_have_shown_right(
    faults: Any, one: Any, may: list[str], named: str | None
) -> None:
    assert ask(POINT, json.dumps([faults, one])) == [may, named]


NOTICES = """
from verdict import felled, notices
runs = json.loads(sys.argv[2])
out([notices(runs), len(felled(runs))])
"""


def test_every_broken_part_is_noticed_only_where_its_own_role_was_named() -> None:
    def broken(name: str, verdict: bool | None, says: Any) -> dict[str, Any]:
        return run(verdict, whose=SIGNALS, faults=[name]) | {"look_first_at": says}

    good = [broken("a", False, COUNT), broken("b", None, COUNT)]
    assert ask(NOTICES, json.dumps(good)) == [
        {"ticked": [], "pointed_wrong": [], "cause_not_clear": [], "all_found": True}, 2,
    ]  # fmt: skip
    for name, verdict, says, where in (
        ("ticked", True, None, "ticked"),
        ("other role", False, MOTOR, "pointed_wrong"),
        ("nobody named", None, None, "cause_not_clear"),
    ):
        found, felled = ask(NOTICES, json.dumps([*good, broken(name, verdict, says)]))
        assert (found[where], found["all_found"]) == ([name], False)
        assert felled == (2 if verdict else 3), "no answer is no tick"
    assert ask(NOTICES, "[]")[0]["all_found"] is False


def test_front_and_back_are_exchanged_only_where_both_wheels_roll_against_their_firmware() -> None:
    script = "from verdict import turned_round; out(turned_round(json.loads(sys.argv[2])))"

    def stood(*keys: str, outcome: str = "stood") -> dict[str, Any]:
        return run(False, *(left(key, 1) for key in keys), measured=ran(outcome))

    both = stood("drive left", "drive right", "mounting")
    for runs, turned in (
        ([both], True),
        ([both, both], True),
        ([stood("drive left")], False),
        ([both, stood("drive right")], False),
        ([both, stood(outcome="fell")], True),
        ([stood("drive left", "drive right", outcome="fell")], False),
        ([], False),
    ):
        assert ask(script, json.dumps(runs)) is turned


def test_a_trace_that_only_some_ways_of_modelling_push_out_of_its_limits_is_told_as_such() -> None:
    script = "from verdict import shared; out(shared(*json.loads(sys.argv[2])))"
    force, late = ({**left(key, 2, points=False), "made_to": False} for key in ("force", "late"))
    others = [{"left": {"force": "a", "late": "b"}}, {"left": {"late": "b", "drift": "c"}}]
    marked, only = ask(script, json.dumps([[force, late], others]))
    assert [check["in_every_way"] for check in marked] == [False, True]
    assert only == ["c"]
    made = {**force, "made_to": True}
    assert ask(script, json.dumps([[made], others[1:]])) == [[made], ["b", "c"]]


def test_a_verdict_that_only_a_choice_of_the_model_decides_is_not_decided() -> None:
    script = "from verdict import agreed; out(agreed(*json.loads(sys.argv[2])))"
    same = {"what": "one", "as_the_design_wants": True}
    other = {"what": "two", "as_the_design_wants": False}
    unsure = {"what": "three", "as_the_design_wants": None}
    for asked, found in (
        ([True, [same, same]], [True, []]),
        ([True, [same, other]], [None, ["two"]]),
        ([True, [unsure]], [None, ["three"]]),
        ([False, [same]], [None, ["one"]]),
        ([None, [same]], [None, []]),
    ):
        assert ask(script, json.dumps(asked)) == found
