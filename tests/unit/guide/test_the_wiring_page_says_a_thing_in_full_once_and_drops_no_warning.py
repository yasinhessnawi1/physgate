"""The wiring page is shorter than it was, and nothing that keeps a person safe is gone from it.

Its first real guide said the same sentences nine times over. A check for a short is told in full
at the first of them, and after that in fewer words that ask the same of the reader. Every sentence
that the newer wording leaves out stands below, by this file's own copy: one more is a mistake.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from test_the_robot_s_battery_plug_is_asked_about_and_measured_first import _guide as _strong
from test_what_code_alone_can_say_of_a_run_makes_most_of_its_guide import _drafted

from physgate.build.guide import check, power
from physgate.build.guide.schema import DoStep, Guide

SHORT = "Listen for a short between "
FULL = (
    "The multimeter is silent. A short sound that stops by itself is a capacitor filling up, and "
    "is right too.",
    "If it goes on sounding, stop. Something is joined that must not be: find it first.",
)
AGAIN = (
    "The multimeter is silent, or makes one short sound that stops by itself.",
    "If it goes on sounding, stop, and find the fault first.",
)
#: All that the newer wording may leave out of the page of the older one.
LEFT_OUT = re.compile(
    r"On the left is .*, on the right .*\."
    r"|What stands in quotes is what the design calls a part, and nothing that it tells you to do\."
    r"|These are (?:all|some) of them: .*"
    r"|Hold one tip on .*, on the line .*, and the other on .*, on the line .*\."
)


def _of(wording: str) -> Guide:
    guide = _drafted().guide.model_copy(update={"wording": wording})
    return power.with_wiring(guide)


def _shorts(guide: Guide) -> list[DoStep]:
    assert guide.wiring_checks is not None
    return [one for one in guide.wiring_checks.steps if one.title.startswith(SHORT)]


def _page(guide: Guide) -> list[str]:
    """Every sentence of the wiring page, in the order in which it is read."""
    first, checks = guide.wiring_first, guide.wiring_checks
    assert first is not None
    assert checks is not None
    texts: list[str | None] = []
    for one in first.steps:
        texts += [one.title, one.text, one.right_when, one.warning, *one.items]
    texts += [
        guide.wiring_note,
        guide.wiring_warning,
        *(one.text for one in guide.wiring_rule_warnings),
    ]
    for joint in guide.wiring:
        texts += [joint.title, joint.warning, joint.text]
    texts += [checks.warning, *(one.text for one in checks.rule_warnings)]
    for one in checks.steps:
        texts += [one.title, one.text, one.warning, one.right_when]
    return [s for text in texts if text for s in re.split(r"(?<=[.]) (?=[A-Z])", text)]


def test_what_is_right_at_a_check_for_a_short_is_told_in_full_first() -> None:
    first, *rest = _shorts(_of("newer"))
    assert rest
    assert (first.right_when, first.warning) == FULL
    assert {(one.right_when, one.warning) for one in rest} == {AGAIN}
    assert "on the line" in first.text
    for one in rest:
        # Its heading has both lines, so the text has the two places alone.
        assert one.text.count("\u201c") <= one.title.count("\u201c")
        assert re.search(r"Hold one tip on .+, and the other on .+\.", one.text)


def test_the_newer_page_leaves_out_nothing_but_what_stands_here() -> None:
    older, newer = _page(_of("older")), _page(_of("newer"))
    gone = [one for one in older if one not in newer]
    assert gone
    assert [one for one in gone if not LEFT_OUT.fullmatch(one)] == []
    # What is left is read in the same order, so that no warning comes later than it did.
    kept = [one for one in older if one in newer]
    places = [newer.index(one) for one in dict.fromkeys(kept)]
    assert places == sorted(places)
    assert len(" ".join(newer).split()) < len(" ".join(older).split())


def test_a_joint_names_its_two_sides_in_its_heading_and_not_again() -> None:
    newer, older = _of("newer"), _of("older")
    for one, was in zip(newer.wiring, older.wiring, strict=True):
        assert "On the left is" in (was.text or "") or "battery" in one.title.casefold()
        assert "On the left is" not in (one.text or "")
        assert one.stops == was.stops


@pytest.mark.parametrize(("wording", "other"), [("newer", "older"), ("older", "newer")])
def test_the_checker_holds_a_guide_whole_to_its_own_wording(wording: str, other: str) -> None:
    mine, theirs = _of(wording), _of(other)
    assert check._asked_and_measured(mine) == check._asked_and_measured(theirs)
    checks = mine.model_copy(update={"wiring_checks": theirs.wiring_checks})
    lacks = [one for one in check._asked_and_measured(checks) if "word for word" in one]
    assert len(lacks) == len(_shorts(mine)) - 1
    joints = mine.model_copy(update={"wiring": theirs.wiring})
    assert len(check._stops(joints)) > len(check._stops(mine))


def test_the_checker_misses_the_full_words_at_the_first_check() -> None:
    guide = _of("newer")
    assert guide.wiring_checks is not None
    first = _shorts(guide)[0]
    for change in (
        {"warning": AGAIN[1]}, {"right_when": AGAIN[0]}, {"warning": None}, {"right_when": None},
    ):  # fmt: skip
        steps = tuple(
            one.model_copy(update=change) if one == first else one
            for one in guide.wiring_checks.steps
        )
        held = guide.wiring_checks.model_copy(update={"steps": steps})
        assert any(
            "word for word" in one and first.title in one
            for one in check._asked_and_measured(guide.model_copy(update={"wiring_checks": held}))
        ), change


def test_a_guide_that_waits_for_its_plug_keeps_what_each_check_waits_for(tmp_path: Path) -> None:
    guide = _strong(tmp_path, "XT60-F")
    older = power.with_wiring(guide.model_copy(update={"wording": "older"}))
    newer = power.with_wiring(guide.model_copy(update={"wording": "newer"}))
    waits = [one.text.startswith("Do this check once") for one in _shorts(older)]
    assert any(waits)
    assert [one.text.startswith("Do this check once") for one in _shorts(newer)] == waits
    assert [one.stops for one in _shorts(newer)] == [one.stops for one in _shorts(older)]
