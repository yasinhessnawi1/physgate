"""What a report may say of a run: whether it went as the design wants, and where to look.

A tick is the one word here that can hurt somebody, so it is the last thing said and not the
first: a run gets it only when it was simulated whole, nothing reset or failed its own check,
the firmware used nothing the simulated board does not model, what the scenario does was done to
a sound robot, every trace had a limit, and none left it without the scenario asking for it.
Everything short of that is a cross or "not decided", with its reason.

It imports nothing of the harness.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Collection
from typing import Any

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from loop import FELL, NO_COMMAND, NOT_DECIDED, OFF, STOOD  # noqa: E402 - the line above finds it

#: A robot pushed over or laid down leans and touches the floor because it was made to.
_MADE_TO = ("tilt", "contact")


def _when(entry: dict[str, Any] | None) -> float | None:
    return None if entry is None else float(entry["value"])


def begins(asked: dict[str, Any]) -> float | None:
    """When the scenario does the first thing to the robot; None where it does nothing."""
    done = [*asked["pushes"], *asked["pack"], *filter(None, [asked["laid_down"]])]
    return min((entry["after_let_go"]["value"] for entry in done), default=None)


def fell_before(measured: dict[str, Any]) -> bool:
    """Whether the robot fell before the scenario did the first thing to it."""
    first, fell = begins(measured["asked"]), _when(measured["body_first_touched_the_floor"])
    return fell is not None and first is not None and fell < first


def recovered(expect: dict[str, str] | None, measured: dict[str, Any]) -> bool:
    """Whether a robot pushed to see what follows a fall did not fall: nothing was seen of it."""
    asked = measured["asked"]
    return bool(
        expect is not None
        and "motors" in expect
        and asked["pushes"]
        and not asked["pack"]
        and asked["laid_down"] is None
        and measured["outcome"]["value"] == STOOD
    )


def never_acted(measured: dict[str, Any]) -> bool:
    """Whether a run shows that the motors never ran, in the hand or after it.

    A robot that was held to the end may still have had its motors running in the hand, and a run
    cut short there does not show what they would have done.
    """
    return bool(
        measured["simulated_whole"] and measured["motors_first_acted_after_power_on"] is None
    )


def crossed(
    expect: dict[str, str] | None, measured: dict[str, Any], left: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """The traces that left their limits, in order, each with whether the scenario made it.

    ``made_to`` is the scenario's own doing; ``unsound`` is a robot that was not fine before the
    scenario did anything to it, or a part that gave what it should not before the robot was down.
    """
    first, fell = begins(measured["asked"]), _when(measured["body_first_touched_the_floor"])
    down = min((t for t in (fell, _when(_laid(measured))) if t is not None), default=None)
    found = []
    for check in left:
        at = check["left_its_limit_after_let_go"]["value"]
        done = first is not None and at >= first
        made_to = bool(
            done
            and expect is not None
            and "motors" in expect
            and (check["key"] in _MADE_TO or check["key"] == "pack" and measured["asked"]["pack"])
        )
        early = down is None or at <= down
        unsound = not made_to and early and (not done or check["points"])
        found.append({**check, "made_to": made_to, "unsound": unsound})
    return found


def _laid(measured: dict[str, Any]) -> dict[str, Any] | None:
    laid = measured["asked"]["laid_down"]
    return laid["after_let_go"] if laid is not None and laid["given"] else None


def judge(
    expect: dict[str, str] | None,
    measured: dict[str, Any],
    left: list[dict[str, Any]],
    *,
    drift_seen: bool,
    no_limit: Collection[str],
) -> tuple[bool | None, str | None]:
    """Whether a run did what the design wants, and why not where it is no plain yes.

    ``no_limit`` are the limits the case does not give. Any of them could have shown that the
    robot was not as it should be, so without one a run gets no tick; a cross it got stays.
    The rest is :func:`_judged`'s.
    """
    verdict, why = _judged(expect, measured, left, drift_seen=drift_seen)
    if verdict and no_limit:
        names = ", ".join(name.replace("_", " ") for name in no_limit)
        return None, f"no limit was given for {names}, so nobody checked it"
    return verdict, why


def _judged(
    expect: dict[str, str] | None,
    measured: dict[str, Any],
    left: list[dict[str, Any]],
    *,
    drift_seen: bool,
) -> tuple[bool | None, str | None]:
    """Whether a run did what the design wants by the limits that were given.

    ``left`` is :func:`crossed`'s; ``drift_seen`` is whether how fast it rolled away was taken.
    A floor's force over what
    the pads are made for is no part of this (:func:`in_part`). None where the design wants
    nothing, or it cannot be said.
    """
    if expect is None:
        return None, None
    value = measured["outcome"]["value"]
    spoiled = measured["spoiled_by"]
    if expect.get("outcome") == STOOD:
        if value == FELL:
            return False, None
        if value == NOT_DECIDED or spoiled:
            return None, measured["outcome"]["reason"]
        if left:
            return False, "it stood, but not as it should"
        return (True, None) if drift_seen else (None, "how fast it rolled away was not seen")
    if spoiled:
        return None, spoiled[0]
    if measured["let_go_after_power_on"] is None:
        return None, measured["outcome"]["reason"]
    if fell_before(measured):
        return None, "it fell before anything was done to it"
    unsound = [check for check in left if check["unsound"]]
    if unsound:
        return None, f"the robot was not sound to begin with: {unsound[0]['what']}"
    if "motors" in expect:
        return _motors(expect, measured)
    return (None, measured["outcome"]["reason"]) if value == NOT_DECIDED else (value == FELL, None)


def _motors(expect: dict[str, str], measured: dict[str, Any]) -> tuple[bool | None, str | None]:
    """Whether the motors ended as the design wants, for the reason the scenario gives them."""
    asked, seen = measured["asked"], measured["motors_at_the_end"]
    laid, first = asked["laid_down"], begins(asked)
    if laid is not None and not laid["on_the_floor_in_the_hand"]:
        return None, "the hand did not get it onto the floor"
    if recovered(expect, measured):
        return None, "it did not fall, so what follows a fall was not seen"
    if seen is None or seen == NO_COMMAND:
        return None, (
            "the motors were given no command at the end, and nothing says whether the firmware "
            "had switched them off"
        )
    if seen != expect["motors"]:
        return False, None
    if seen == OFF:
        went, fell = (
            _when(measured[name])
            for name in ("motors_last_went_off", "body_first_touched_the_floor")
        )
        assert went is not None
        if first is not None and went < first:
            return None, "the motors were off before anything was done to it"
        only_pack = asked["pack"] and not asked["pushes"] and laid is None
        if only_pack and fell is not None and fell < went:
            return None, "it fell first, and the motors went off after the fall"
    return True, None


def in_part(run: dict[str, Any]) -> dict[str, Any]:
    """The run, its tick taken back where the floor hit the body harder than its pads bear.

    What was asked for did happen, so it is no cross; but nobody may read it as fine, and in one
    way of modelling it is enough. ``as_wanted_in_part`` marks it.
    """
    others = [other["left"] for other in run.get("modelled_otherwise_too", [])]
    hit = any("force" in keys for keys in ({check["key"] for check in run["left"]}, *others))
    if run["as_the_design_wants"] is not True or not hit:
        return {**run, "as_wanted_in_part": False}
    did = (
        "motors went off as they should"
        if run["measured"]["motors_at_the_end"] == OFF
        else "it did what was wanted"
    )
    return {
        **run,
        "as_the_design_wants": None,
        "as_wanted_in_part": True,
        "why": f"{did}; the pads take more than they are made for",
    }


def counts(run: dict[str, Any]) -> bool:
    """Whether the board gave an account of a run, and its firmware used nothing not modelled.

    Of any other run no trace says what is wrong with the robot. A run that says nothing of it was
    calculated by code that always gave the account.
    """
    return bool(run.get("firmware_did_what_is_not_modelled", []) == [])


def _signs(run: dict[str, Any]) -> list[dict[str, Any]]:
    """The traces of a run that hold one part against what it should have given, and did not."""
    if not counts(run):
        return []
    return [check for check in run["left"] if check["points"] and check["unsound"]]


def may_point(faults: list[dict[str, Any]]) -> list[str]:
    """The traces that may say where to look, from the runs with a part broken on purpose.

    A trace may where it spoke for a fault of its own role in at least one of them and never for
    one of another role. Where no fault was run, none may.
    """
    signs = [(check, run["whose"]) for run in faults for check in _signs(run)]
    right = {check["key"] for check, whose in signs if check["role"] == whose}
    wrong = {check["key"] for check, whose in signs if check["role"] != whose}
    return sorted(right - wrong)


def pointer(run: dict[str, Any], may: list[str]) -> dict[str, Any] | None:
    """The trace that says where to look first, or None where the cause is not clear.

    Only one of ``may`` (:func:`may_point`) says it, and only where all that do agree on the role.
    """
    if run["as_the_design_wants"] or run.get("as_wanted_in_part"):
        return None
    says = [check for check in _signs(run) if check["key"] in may]
    return says[0] if len({check["role"] for check in says}) == 1 else None


def notices(faults: list[dict[str, Any]]) -> dict[str, Any]:
    """What became of the runs with a part broken on purpose.

    ``ticked`` are the faults a run got a tick with; ``pointed_wrong`` those put down to another
    role than their own; ``all_found`` is that every fault was noticed and put down to its role.
    """
    ticked, wrong, unclear = [], [], []
    for run in faults:
        name, says = run["faults"][0], run["look_first_at"]
        if run["as_the_design_wants"]:
            ticked.append(name)
        elif says is None:
            unclear.append(name)
        elif says["role"] != run["whose"]:
            wrong.append(name)
    return {
        "ticked": ticked,
        "pointed_wrong": wrong,
        "cause_not_clear": unclear,
        "all_found": bool(faults) and not (ticked or wrong or unclear),
    }


def felled(runs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The runs of a sweep that got no tick: a fall, a robot not as it should be, or no answer."""
    return [run for run in runs if run["as_the_design_wants"] is not True]


def turned_round(runs: list[dict[str, Any]]) -> bool:
    """Whether the robot stood with each wheel rolling back where its firmware means forward."""
    standing = [run for run in runs if run["measured"]["outcome"]["value"] == STOOD]
    return bool(standing) and all(
        {"drive left", "drive right"} <= {check["key"] for check in run["left"]} for run in standing
    )


def shared(
    left: list[dict[str, Any]], others: list[dict[str, Any]]
) -> tuple[list[dict[str, Any]], list[str]]:
    """The traces that left their limits, each with whether they did in all ways of modelling.

    With them, what left its limit only in some of the other ways.
    """
    keys = {check["key"] for check in left}
    only: dict[str, str] = {}
    for other in others:
        only |= {key: what for key, what in other["left"].items() if key not in keys}
    marked = [
        {**c, "in_every_way": all(c["key"] in other["left"] for other in others)}
        if not c["made_to"]
        else c
        for c in left
    ]
    return marked, list(only.values())


def agreed(verdict: bool | None, others: list[dict[str, Any]]) -> tuple[bool | None, list[str]]:
    """The verdict all ways of modelling a run come to, and those that come to another.

    What only a choice of ours decides is not decided.
    """
    if verdict is None:
        return None, []
    differ = [other["what"] for other in others if other["as_the_design_wants"] != verdict]
    return (None if differ else verdict), differ
