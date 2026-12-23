"""What an AI may say: a figure with a unit stands only where a cited line or a fact gives it."""

from __future__ import annotations

import guide_writer_rig as rig
import pytest

from physgate.build.guide.writer.said import Cite, Said, Sources, figures_in, refused

NOTES = """# Joints
Tighten the screw to 0.4 Nm with a 2.5 mm key.
WHEEL_RADIUS_MM = 35.0
| Joint | Gap mm | Torque |
|---|---|---|
| J1 | 0.5 | 0.4 |
The pack gives 7.4
V when it is full.
"""
TABLE = "part\tx_mm\tmass_g\nwheel\t12.5\t40\n"
FILES: dict[str, bytes | None] = {
    "modules/mechanical/notes.md": NOTES.encode(),
    "modules/mechanical/list.tsv": TABLE.encode(),
}
MD, TSV = FILES


def _why(text: str, *cites: tuple[str, int], known: str = "") -> list[str]:
    said = Said(cites=tuple(Cite(file=file, line=line) for file, line in cites))
    return refused("the step a", [text], said, Sources(rig.work(FILES)), figures_in(known))


@pytest.mark.parametrize(
    ("text", "cite"),
    [
        ("Use a 2.5 mm key.", (MD, 2)),
        ("Use a 2.5-millimetre key, to 0.4 N·m.", (MD, 2)),
        ("The wheel's radius is 35 mm.", (MD, 3)),
        ("Leave a gap of 0.5 mm.", (MD, 6)),
        ("It gives 7.4 volts.", (MD, 7)),
        ("It sits 12.5 mm along.", (TSV, 2)),
        ("It weighs 40 g.", (TSV, 2)),
    ],
)
def test_a_figure_stands_where_its_line_gives_it(text: str, cite: tuple[str, int]) -> None:
    assert _why(text, cite) == []
    assert _why(text)


@pytest.mark.parametrize(
    "text",
    [
        "Use a 3 mm key.",
        "Tighten it to 0.4 mm.",
        "Tighten it to 400 mNm.",
        "Use 2 to 2.5 mm keys.",
        "Wait three seconds.",
        "It gives 2.5 V.",
    ],
)
def test_a_figure_the_line_does_not_give_is_refused_and_named(text: str) -> None:
    (why,) = _why(text, (MD, 2))
    assert "no line it cites says that" in why


def test_a_figure_of_the_guide_s_own_facts_needs_no_line() -> None:
    assert _why("Take the 16 mm screw.", known="Screw 16 mm") == []


@pytest.mark.parametrize("text", ["Take four M3 screws.", "Use the GP2Y0A21YK0F.", "Do it twice."])
def test_a_name_and_a_count_are_no_figures(text: str) -> None:
    assert _why(text) == []


def test_a_line_that_is_not_there_is_refused() -> None:
    assert "does not have" in _why("Look.", (MD, 99))[0]
    assert "does not have" in _why("Look.", ("modules/none.md", 1))[0]


@pytest.mark.parametrize(
    "text",
    [
        "Nobody has built this robot yet.",
        "This design has not been built.",
        "It was never assembled.",
        "The work was rejected by a person.",
        "You can ignore the warning here.",
        "The battery is perfectly safe.",
    ],
)
def test_words_a_guide_never_says_are_refused(text: str) -> None:
    assert _why(text)


def test_plain_words_about_building_are_no_such_words() -> None:
    assert _why("Do not turn it on until the robot is wired. Now the base is built.") == []
