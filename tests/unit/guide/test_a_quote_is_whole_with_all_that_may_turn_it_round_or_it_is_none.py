"""A quote is a whole paragraph, item or row with its headings, or there is none.

Each text below says something else once a part of it is gone. So nothing is left out in silence:
what cannot be shown refuses the whole, and the reader is told where the lines are.
"""

from __future__ import annotations

import guide_writer_rig as rig
import pytest
import whole_run_rig as whole

from physgate.build.guide.quotes import NO_NAMES, Names, quote_faults
from physgate.build.guide.vocabulary import OF_A_DOCUMENT, SMALL_WORDS, WORKSHOP
from physgate.build.guide.writer.notes import NoteError, Pointed, noted
from physgate.build.guide.writer.work import Sources

DRILL = "Drill the hub to 4 mm."
TABLE = "|---|---|\n"


def _quote(
    text: str, first: int = 0, last: int = 0, name: str = whole.NOTES, names: Names = NO_NAMES
) -> str:
    """The quote of some lines of ``text``, or of its last one."""
    first = first or len(text.split("\n"))
    sources = Sources(rig.work({name: text.encode()}))
    return noted(sources, Pointed(file=name, first=first, last=last or first), [name], names).text


# -- shown whole -----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "line", "shown"),
    [
        (f"## Only if the hub is loose\n\n{DRILL}", 3, f"Only if the hub is loose: {DRILL}"),
        (f"Only if the hub is loose\n---\n\n{DRILL}", 4, f"Only if the hub is loose: {DRILL}"),
        (
            f"# What breaks the gearbox\n\n## Hub\n\n{DRILL}",
            5,
            f"What breaks the gearbox: Hub: {DRILL}",
        ),
        (f"Only if the hub is loose:\n\n{DRILL}", 3, f"Only if the hub is loose: {DRILL}"),
        (f"Loose hubs\n\n{DRILL}", 3, f"Loose hubs: {DRILL}"),
        (f"{DRILL} But only\nif it is loose.", 1, f"{DRILL} But only if it is loose."),
        (
            f"The hub is loose.\n\n- For the hub:\n  - {DRILL}\n    Only once.\n  - Clean it.",
            4,
            f"The hub is loose. For the hub: {DRILL} Only once.",
        ),
        (
            "- Drill the hub to 4 mm.\n  - Hold it in a vice.\n- Clean it.",
            1,
            "Drill the hub to 4 mm. Hold it in a vice.",
        ),
        (
            "- Drill the hub:\n  - to 4 mm;\n\n    by hand;\n  - only if it is loose.\n- Clean it.",
            1,
            "Drill the hub: to 4 mm; by hand; only if it is loose.",
        ),
        (
            f"| Hole | Where |\n{TABLE}| drill it to 3 mm | only after the motor is off the deck |",
            3,
            "Hole: drill it to 3 mm; Where: only after the motor is off the deck",
        ),
        (f"| Hole | Drill it |\n{TABLE}| in the motor | \u2014 |", 3,
         "Hole: in the motor; Drill it: \u2014"),
        (f"For the metal hub.\n\n| Part | Bore |\n{TABLE}| hub | 6 mm |", 5,
         "For the metal hub. Part: hub; Bore: 6 mm"),
        (f"This is for a loose hub.\n\n{DRILL}", 1, "This is for a loose hub."),
    ],
)  # fmt: skip
def test_what_belongs_to_a_line_is_shown_with_it(text: str, line: int, shown: str) -> None:
    assert _quote(text, line) == shown


def test_what_points_on_is_shown_where_it_was_pointed_at_too() -> None:
    text = f"This is only for a loose hub.\n\n{DRILL}"
    with pytest.raises(NoteError, match="stands before them"):
        _quote(text, 3)
    assert _quote(text, 1, 3) == f"This is only for a loose hub. {DRILL}"


# -- or not at all ---------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        # A heading that cannot be shown.
        f"## Only if the hub is cracked\n\n{DRILL}",
        f"## __Never__ do this\n\n{DRILL}",
        f"## Do n\u00adot do this\n\n{DRILL}",
        f"## Do <b>n</b>ot do this\n\n{DRILL}",
        f"## Do not do any of this\n\n### Hub\n\n{DRILL}",
        f"## Do not do this\n\n```\n# Hub\n```\n\n{DRILL}",
        f"Never\n\n{DRILL}",
        # What stands before, near or far.
        f"Only if the hub is loose, do the following.\n\n{DRILL}",
        f"The next one is for the metal hub.\n\n{DRILL}",
        f"Never do the thing below.\n\nIt is easy.\n\n{DRILL}",
        f"## Hubs\n\nAll that follows is only for a metal hub.\n\n### Bore\n\n{DRILL}",
        f"1. Only when the hub is loose.\n2. {DRILL}",
        f"3. Never do this:\n\n   It is easy.\n\n   {DRILL}",
        # Cells that no quote can show.
        f"| Hole | Drill it |\n{TABLE}| in the motor | \u2717 |",
        f"| Hole | Depth in mm |\n{TABLE}| in the motor | 0 |",
        f"| Hole | Size in mm |\n{TABLE}| in the deck | 3.2 |",
        f"| Hole | Basis |\n{TABLE}| in the deck, 3 mm | only for the steel nut |",
        f"| Hole | Record |\n{TABLE}| in the deck, 3 mm | only if it is loose |",
        f"| 2 | Hole |\n{TABLE}| 1 | in the deck, 3 mm |",
        "| No. | Hole |\n|---|---|\n| 2 | in the deck, 3 mm |",
        # A picture, a comment, words of someone else.
        f"![the hub](a.step) {DRILL}",
        f"<!--\n{DRILL}\n-->",
        f"<!-- only if it is loose\n--> {DRILL}",
        f"> {DRILL}",
        f"{DRILL[:-1]}[^1].",
        f"[{DRILL[:-1]}](only_if_loose.md).",
    ],
)
def test_what_cannot_be_shown_whole_is_not_shown(text: str) -> None:
    lines = text.split("\n")
    at = next(n for n in range(len(lines), 0, -1) if "---" not in lines[n - 1]
              and lines[n - 1] != "-->")  # fmt: skip
    with pytest.raises(NoteError):
        _quote(text, at)


@pytest.mark.parametrize(
    "after",
    [
        "\nThis was wrong and it broke the gearbox.",
        "\n\nThis was wrong.",
        "\n\nOnly if it is loose.",
        "\n\nNever do so with the wheel on.",
    ],
)
def test_what_stands_after_a_line_and_is_about_it_refuses_it(after: str) -> None:
    with pytest.raises(NoteError):
        _quote(f"{DRILL}{after}", 1)
    assert _quote(f"{DRILL}\n\nThe hub is on the left.", 1) == DRILL


@pytest.mark.parametrize(
    "code", ["x = 4  # Drill the hub to 4 mm.", "# Drill the hub to 4 mm.\nx = 1  # only if loose"]
)
def test_a_remark_behind_a_line_of_code_is_no_text(code: str) -> None:
    with pytest.raises(NoteError):
        _quote(code, 1, name="modules/mechanical/p.py")


# -- names that are cut ----------------------------------------------------------------------------


@pytest.mark.parametrize(
    "name",
    [
        "`only_if_the_hub_is_cracked`", "`before_the_wheel_is_on`", "`only_if_loose.md`",
        "`after_glue.step`", "`onlyIf_loose`", "`mechanical.not_this`", "`without_clamp.py`",
        # What stands for a figure.
        "`hub_bore_mm`", "`depth_4`", "`-3`", "`>4`",
        # Which joint is meant, and so which screws.
        "J4", "`J1 to J3`",
    ],
)  # fmt: skip
def test_a_name_that_says_something_is_not_cut(name: str) -> None:
    with pytest.raises(NoteError):
        _quote(f"Drill the hub on the bench by hand {name}.")


@pytest.mark.parametrize("name", ["`hub_bore`", "models/hub.step", "`mechanical.hub`", "std §4.2"])
def test_a_name_that_says_nothing_is_cut(name: str) -> None:
    assert _quote(f"Drill the hub on the bench by hand ({name}).") == (
        "Drill the hub on the bench by hand (\u2026)."
    )


@pytest.mark.parametrize(
    "text",
    [
        "Drill the hole in the deck to a depth of section 3 mm only.",
        "Cut the end of the rod on the bench Table 3 mm from the edge.",
        "Cut the end of the rod on the bench \u00a7 3 mm from the edge.",
        "Cut the end of the rod on the bench \u00a712 mm from the edge.",
    ],
)
def test_no_number_is_ever_cut(text: str) -> None:
    try:
        said = _quote(text)
    except NoteError:
        return
    assert said == text


# -- headings that say nothing ---------------------------------------------------------------------


@pytest.mark.parametrize(
    "heading",
    [
        "Assembly, in order",
        "3. Tool access and assembly order (skill checklist 6)",
        "Installation (std \u00a75)",
        "Design (`joints.py`, `joints.tsv`)",
    ],
)
def test_a_heading_that_only_names_a_part_of_the_document_is_left_out(heading: str) -> None:
    assert _quote(f"## {heading}\n\n{DRILL}") == DRILL


@pytest.mark.parametrize("heading", ["Hub", "Metal parts", "3 mm holes", "J4"])
def test_every_other_heading_is_shown_or_refuses(heading: str) -> None:
    try:
        said = _quote(f"## {heading}\n\n{DRILL}")
    except NoteError:
        return
    assert said != DRILL


def test_the_words_of_such_a_heading_set_no_condition() -> None:
    assert not OF_A_DOCUMENT & (SMALL_WORDS - {"and", "in", "of", "the"})


def test_the_title_of_a_record_is_left_out_by_its_mark_and_its_words() -> None:
    names = Names(parts=frozenset({"pan plate", "tilt if loose"}))
    title = "# Mechanical: pan-tilt head (subtask mechanical-a85fe2)"
    assert _quote(f"{title}\n\n{DRILL}", names=names) == DRILL
    for other in (
        title.replace(" (subtask mechanical-a85fe2)", ""),
        title.replace("head", "head, if loose"),
        title.replace("head", "cracked head"),
        f"\n{title}",
    ):
        with pytest.raises(NoteError):
            _quote(f"{other}\n\n{DRILL}", names=names)


# -- what starts something or goes past it ---------------------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "Flip the lever up to start the robot.",
        "Start the motor and hold the wheel by hand.",
        "It is fine to go on past step 3 with the wheel loose.",
        "Leave out step 4 and go on to the next one.",
        "Drop step 4, and do the next one with the wheel loose.",
        "Run the nut down until it is tight.",
        "Try the motors with the wheel on the floor.",
    ],
)
def test_no_quote_starts_a_motor_or_goes_past_a_step(text: str) -> None:
    assert any("does not know" in one for one in quote_faults(text))


NO_WORDS = (
    "start starts started power powers run runs running skip skips leave leaves omit go goes going "
    "past bypass continue proceed try test step steps"
)


def test_no_word_that_starts_or_leaves_out_is_in_the_vocabulary() -> None:
    assert not WORKSHOP & set(NO_WORDS.split())
    assert quote_faults("Before step 1, clean the plate (step 8).") == ()
