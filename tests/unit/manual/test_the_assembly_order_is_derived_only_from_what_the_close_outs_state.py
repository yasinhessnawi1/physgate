"""The assembly order is derived only from what the close-outs state, and never invented.

Where no close-out states a step, the document says the order is not stated by the design and
lists no step. Where steps are stated, each is staged by the steps it says it follows, steps of
one stage carry no number of their own, and the list's own order inside a close-out orders
nothing.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest
from manual_helpers import (
    BATTERY,
    DRIVER,
    ENCODER,
    PLATE,
    copy_fixture,
    edit_json,
    manual_of,
    section,
)

from physgate.build.manual.closeout import CloseOut
from physgate.build.manual.order import order_of


def _closeout(component: str, steps: list[dict[str, Any]] | None) -> CloseOut:
    return CloseOut.model_validate(
        {
            "schema": 1,
            "kind": "component close-out",
            "component": component,
            "drawings": (),
            "netlists": (),
            "steps": None
            if steps is None
            else tuple({**one, "after": tuple(one.get("after", ()))} for one in steps),
            "notes": (),
        }
    )


def test_no_step_stated_anywhere_gives_the_sentence_and_no_stage(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = copy_fixture(tmp_path / "in")
    for name in (BATTERY, DRIVER, ENCODER, PLATE):
        edit_json(folder / name, lambda d: d.update(steps=None))
    order = section(manual_of(folder, tmp_path / "out", capsys), "## Assembly order")
    assert order.strip() == "## Assembly order\n\nOrder not stated by the design."


def test_steps_that_follow_none_share_the_first_stage_whatever_their_place_in_the_list() -> None:
    order = order_of(
        (
            _closeout("a.one", [{"id": "b-step", "text": "B."}, {"id": "a-step", "text": "A."}]),
            _closeout("a.two", [{"id": "c-step", "text": "C.", "after": ["a-step"]}]),
        )
    )
    assert [[p.step.id for p in stage] for stage in order.stages] == [
        ["b-step", "a-step"],
        ["c-step"],
    ]
    assert order.unstated == ()


def test_a_step_s_stage_is_one_after_the_latest_it_follows() -> None:
    order = order_of(
        (
            _closeout(
                "a.one",
                [
                    {"id": "first", "text": "1."},
                    {"id": "second", "text": "2.", "after": ["first"]},
                    {"id": "last", "text": "3.", "after": ["first", "second"]},
                ],
            ),
            _closeout("a.two", None),
        )
    )
    assert [[p.step.id for p in stage] for stage in order.stages] == [
        ["first"],
        ["second"],
        ["last"],
    ]
    assert order.unstated == ("a.two",)


def test_no_step_is_numbered_within_its_stage(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    order = section(
        manual_of(copy_fixture(tmp_path / "in"), tmp_path / "out", capsys), "## Assembly order"
    )
    assert re.search(r"^\s*[0-9]+[.)] ", order, flags=re.MULTILINE) is None
    assert "have no order stated between them" in order
