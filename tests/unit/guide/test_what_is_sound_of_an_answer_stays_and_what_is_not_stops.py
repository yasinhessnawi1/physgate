"""One faulty action, or a part in the wrong step, never costs a reader the assembly.

After the last try the best answer is mended: what holds of it stays, and each step of which
something did not hold stops with a question. The cart is the one of the joints' tests.
"""

from __future__ import annotations

import copy
import random
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
import test_the_design_says_which_screw_holds_what_and_an_ai_only_when as cart
import whole_run_rig as whole
from scripted_session import Say
from test_a_whole_guide_is_written_in_sections_and_placed_in_one_move import _attempt, _good

from physgate.build.guide.check import touching
from physgate.build.guide.schema import AssemblyStep
from physgate.build.guide.stops import is_question
from physgate.build.guide.writer.fixed import DOUBT
from physgate.build.guide.writer.sections import Building

Steps = list[dict[str, Any]]
#: What the answers bring: the screws come with their joints, and the battery in no step.
PIECES = {one for one in cart.AT if one != "pack_1"}


def _building(monkeypatch: pytest.MonkeyPatch, *hidden: str) -> Building:
    """The cart, whose picture hides each of ``hidden`` that shares its step."""
    building = cart._building()

    def built(_: object, steps: tuple[AssemblyStep, ...]) -> Any:  # noqa: ANN401
        instances = [
            SimpleNamespace(id=one.id, part=one.part, hangs=None)
            for one in building.resolved.instances
        ]
        return SimpleNamespace(
            assembly=steps, instances=instances, parts=cart.PARTS, tests=(), schema_="2"
        )

    def pictured(_: object, steps: tuple[AssemblyStep, ...]) -> Any:  # noqa: ANN401
        why = tuple(
            f"{kind} arrives in the step {one.id} and is hidden in its picture"
            for one in steps
            for kind in hidden
            if f"{kind}_1" in (come := one.arrivals[0].instances)
            and any(other[:-2] in {"deck", "hub", "board"} - {kind} for other in come)
        )
        return built(None, steps), why

    monkeypatch.setattr(building, "built", built)
    monkeypatch.setattr(building, "pictured", pictured)
    return building


def _mended(monkeypatch: pytest.MonkeyPatch, *tries: Steps, hidden: tuple[str, ...] = ()) -> Any:  # noqa: ANN401
    """The steps after answers none of which holds, held to what holds for any."""
    building = _building(monkeypatch, *hidden)
    for steps in tries:
        assert building.judge({"steps": steps}) != ()
    guide = building.plain()
    if guide is None:
        return None
    brought = [name for one in guide.assembly for move in one.arrivals for name in move.instances]
    assert sorted(brought) == sorted(PIECES)
    assert touching(guide, building.resolved.solids) == []
    for one in guide.assembly:
        assert one.stops == (DOUBT in one.text)
        assert one.stops == is_question(one.text[-1])
    return guide.assembly


def _changed(change: Callable[[Steps], object]) -> Steps:
    steps = copy.deepcopy(cart._good())
    change(steps)
    return steps


def test_a_faulty_action_is_left_out_and_its_step_alone_stops(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def wrong(steps: Steps) -> None:
        steps[3]["actions"].append(cart._act("push_through", "lid", "deck"))

    _, deck, _, lid, board = _mended(monkeypatch, _changed(wrong))
    assert [one.stops for one in (deck, lid, board)] == [False, True, False]
    assert lid.title == "Fasten the lid to the deck"
    assert any("nuts" in one for one in lid.text)
    assert not any("hrough" in one and "lid" in one for one in lid.text)


def test_a_part_that_no_step_brings_comes_at_the_end_with_a_question(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    steps = _mended(monkeypatch, _changed(lambda steps: steps.pop(4)))
    assert [one.stops for one in steps] == [False, False, False, False, True]
    assert steps[-1].arrivals[0].instances == ("board_1",)


def test_a_part_that_comes_before_what_it_stands_on_comes_with_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def early(steps: Steps) -> None:
        steps.insert(1, steps.pop(4))

    steps = _mended(monkeypatch, _changed(early))
    (at,) = [n for n, one in enumerate(steps) if "board_1" in one.arrivals[0].instances]
    assert "lid_1" in steps[at].arrivals[0].instances
    assert [one.stops for one in steps] == [n == at for n in range(len(steps))]


def test_the_try_with_the_least_that_is_wrong_is_the_one_that_is_kept(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def one(steps: Steps) -> None:
        steps[4]["actions"] = [cart._act("hold_under", "board", "lid")]

    def many(steps: Steps) -> None:
        one(steps)
        steps[1]["actions"] = [cart._act("slide_into", "deck", "hub")]
        steps[2]["actions"] = [cart._act("stretch_round", "hub", "motor")]

    # A form the answer does not have at all is no try to mend.
    building = _building(monkeypatch)
    assert building.judge({"steps": "none"}) != ()
    assert building.plain() is None
    steps = _mended(monkeypatch, _changed(one), _changed(many))
    assert [at for at, held in enumerate(steps) if held.stops] == [4]


def test_what_its_own_step_hides_gets_a_step_of_its_own(monkeypatch: pytest.MonkeyPatch) -> None:
    def together(steps: Steps) -> None:
        steps[3:5] = [cart._step("lid", "board", do=tuple(steps[3]["actions"]))]
        steps[2]["actions"][0]["do"] = "slide_into"

    steps = _mended(monkeypatch, _changed(together), hidden=("lid",))
    where = {name: at for at, one in enumerate(steps) for name in one.arrivals[0].instances}
    assert where["lid_1"] + 1 == where["board_1"]


def test_an_answer_that_brings_nothing_gives_no_assembly(monkeypatch: pytest.MonkeyPatch) -> None:
    assert _mended(monkeypatch, [cart._step("nothing")]) is None


def test_any_faulty_answer_that_brings_the_parts_is_mended(monkeypatch: pytest.MonkeyPatch) -> None:
    """Three faults at random places, over and over: the robot is whole, and what changed stops."""
    chance = random.Random(3)
    verbs = ("set_on", "hold_under", "slide_into", "push_through", "put_against", "fasten")
    names = ("motor", "deck", "hub", "lid", "board", "nothing")

    def spoil(steps: Steps) -> None:
        for _ in range(3):
            at = chance.randrange(len(steps))
            kind = chance.randrange(5)
            if kind == 0:
                steps[at]["actions"] = steps[at]["actions"][:-1]
            elif kind == 1:
                new = cart._act(chance.choice(verbs), chance.choice(names), chance.choice(names))
                steps[at]["actions"].insert(0, new)
            elif kind == 2:  # noqa: PLR2004
                steps.insert(chance.randrange(len(steps)), steps.pop(at))
            elif kind == 3:  # noqa: PLR2004
                steps[at]["brings"] = [chance.choice(names)]
            else:
                into = steps[chance.randrange(len(steps))]
                into["brings"] += steps[at]["brings"]
                steps[at]["brings"] = []

    held = 0
    for _ in range(24):
        steps = _changed(spoil)
        building = _building(monkeypatch)
        if building.judge({"steps": steps}) == ():
            continue
        held += _mended(monkeypatch, steps) is not None
    assert held >= 20  # noqa: PLR2004


def test_a_mended_step_keeps_all_power_off(tmp_path: Path) -> None:
    """From start to end: the step says that it was not checked, and no page gives power."""
    good = _good()
    first, second = whole.assembly()["steps"]
    second = {**second, "actions": [whole.action("push_through", "block", "plate")]}
    bad = Say(answer={"steps": [first, second]})
    guide = _attempt(tmp_path, good["places"], bad, bad, bad, good["texts"])[0].guide
    assert [one.stops for one in guide.assembly] == [False, True]
    assert DOUBT in guide.assembly[1].text
    assert guide.missing == ()
    assert guide.assembly[0].title == "Lay the plate on the table"
    for held in (*guide.program, *guide.tests):
        assert held.steps[-1].stops


def _bad() -> Any:  # noqa: ANN401
    """The good answer of the lamp's stand with one action that no shape bears out."""
    bad = copy.deepcopy(whole.assembly())
    bad["steps"][-1]["actions"].append(whole.action("slide_into", "nothing_here", "plate"))
    return bad


@pytest.mark.parametrize("before", [True, False])
def test_a_refused_answer_and_then_calls_that_fail_tell_why_they_failed(
    tmp_path: Path, before: bool
) -> None:
    """What is sound of the answer stands. That it was never asked again is told all the same."""
    good, late = _good(), Say(timed_out=True)
    script = [Say(answer=_bad()), late, late] if before else [late, Say(answer=_bad()), late]
    made = _attempt(tmp_path, good["places"], *script, good["texts"])[0]
    assert len(made.guide.assembly) == 2
    assert made.guide.assembly[-1].stops
    # The guide has its steps, so its page misses none.
    assert made.guide.missing == ()
    assert "took longer than one call may take" in (made.call_failed or "")
    (short,) = made.failed
    assert short.section == "assembly"
    assert "took longer" in " ".join(short.why)


def test_three_refused_answers_are_no_failed_call(tmp_path: Path) -> None:
    good, bad = _good(), Say(answer=_bad())
    made = _attempt(tmp_path, good["places"], bad, bad, bad, good["texts"])[0]
    assert (made.failed, made.call_failed) == ((), None)


# -- a step of which nothing is left --------------------------------------------------------------


@pytest.mark.parametrize(
    "act",
    [
        ("push_through", "lid", "deck"),
        ("slide_into", "board", "hub"),
        ("stretch_round", "hub", "motor"),
        ("fasten", "motor", "lid"),
        ("fasten", "board", "hub"),
    ],
)
@pytest.mark.parametrize("at", [2, 4, 5])
def test_a_step_with_nothing_but_a_faulty_action_leaves_a_stop_behind(
    monkeypatch: pytest.MonkeyPatch, act: tuple[str, str, str], at: int
) -> None:
    """The step itself is gone, and with it what would have said that something is not known."""
    steps = _mended(
        monkeypatch, _changed(lambda s: s.insert(at, cart._step(do=(cart._act(*act),))))
    )
    # The battery is in no step here, so that its own is gone too.
    assert len(steps) == len(cart._good()) - 1
    assert [one.stops for one in steps] == [n == at - 1 for n in range(len(steps))]


def test_such_a_step_before_all_others_stops_the_first_of_them(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    wrong = cart._step(do=(cart._act("push_through", "lid", "deck"),))
    steps = _mended(monkeypatch, _changed(lambda s: s.insert(0, wrong)))
    assert [one.stops for one in steps] == [n == 0 for n in range(len(steps))]


def test_the_notes_of_a_step_that_is_gone_stand_at_the_one_before(tmp_path: Path) -> None:
    good, text = _good(), "Press the block on for 30 s, with the plate on the bench."
    steps = copy.deepcopy(whole.assembly()["steps"])
    steps.append(
        whole.step(actions=[whole.action("push_through", "block", "plate")])
        | {"notes": [{"file": whole.NOTES, "first": 1, "last": 1}]}
    )
    bad = Say(answer={"steps": steps})
    made = _attempt(
        tmp_path, good["places"], bad, bad, bad, good["texts"], changed={whole.NOTES: text.encode()}
    )[0]
    assert len(made.guide.assembly) == 2
    assert made.guide.assembly[-1].stops
    assert [one.first.value for one in made.guide.assembly[-1].unshown] == [1]
