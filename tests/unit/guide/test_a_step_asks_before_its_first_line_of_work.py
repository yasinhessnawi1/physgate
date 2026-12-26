"""What a step asks stands before the first thing it tells to do.

Two gears were to be made tight on a shaft, and the line after that asked for a ring that goes on
the same shaft: whoever found one had to undo the gears again. What is glued cannot be undone.
"""

from __future__ import annotations

import json

import pytest
import test_the_design_says_which_screw_holds_what_and_an_ai_only_when as cart
from ui_guide_rig import new_guide_data, warned_data

from physgate.build.guide.check import _stops
from physgate.build.guide.schema import Guide
from physgate.build.guide.stops import is_question
from physgate.build.guide.writer import fixed
from physgate.build.guide.writer.joints import Held

ASKS = "Stop here. Ask someone who knows the design where the ring goes, before you go on: why."
OTHER = "Stop here. Ask someone who knows the design what holds it, before you go on: why."


def test_gears_are_not_tightened_before_the_ring_on_their_shaft_is_asked_for() -> None:
    parts = {
        "gear": cart._part("gear", "bought", "miter_gear_20", name="Miter gear"),
        "ring": cart._part("ring", "bought", name="Spacer ring"),
    }
    said = fixed.step_words(
        parts, {"g1": "gear", "g2": "gear"}, (), [parts["ring"]], Held(),
        clamped={"g1": True, "g2": True},
    )  # fmt: skip
    assert said.stops
    assert "where the spacer ring goes" in said.text[0]
    assert [is_question(one) for one in said.text] == [True, *[False] * (len(said.text) - 1)]
    assert any("turn its set screw" in one for one in said.text[1:])


@pytest.mark.parametrize(
    ("text", "said"),
    [
        (["Lay it down.", "Glue it."], ["Lay it down.", "Glue it."]),
        (["Lay it down.", ASKS, "Glue it."], [ASKS, "Lay it down.", "Glue it."]),
        (
            ["Lay it down.", ASKS, "Glue it.", OTHER],
            [ASKS, OTHER.removeprefix("Stop here. "), "Lay it down.", "Glue it."],
        ),
        ([], []),
    ],
)
def test_the_lines_keep_their_order_but_for_the_questions(text: list[str], said: list[str]) -> None:
    assert fixed.questions_first(text) == said
    assert fixed.questions_first(said) == said


@pytest.mark.parametrize(
    ("text", "refused"),
    [
        ((ASKS, "Lay it down."), False),
        ((ASKS, OTHER, "Lay it down."), False),
        (("Lay it down.", ASKS), True),
        ((ASKS, "Lay it down.", OTHER), True),
    ],
)
def test_the_checker_refuses_a_question_after_work(text: tuple[str, ...], refused: bool) -> None:
    good = Guide.model_validate_json(json.dumps(warned_data(new_guide_data())))
    step = good.assembly[-1].model_copy(update={"text": text, "stops": True})
    guide = good.model_copy(update={"assembly": (*good.assembly[:-1], step)})
    assert any("asks its question after work" in one for one in _stops(guide)) is refused
