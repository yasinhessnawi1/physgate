"""A tip beside a step comes from the program's fixed list, by what the guide holds of the step.

The lines of the steps here are the writer's own, so a change of its words that would silence a tip
fails here. The checker works the tips out again, and a guide of an earlier wording has none.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
import test_the_design_says_which_screw_holds_what_and_an_ai_only_when as cart
import whole_run_rig as whole
from guide_writer_rig import only
from pydantic import ValidationError
from test_a_whole_guide_is_written_in_sections_and_placed_in_one_move import _attempt, _good
from test_what_the_design_records_of_a_joint_reaches_the_reader import _held
from ui_guide_rig import first_guide_data

from physgate.build.guide import tips as tips_module
from physgate.build.guide.cutting import cuts
from physgate.build.guide.folder import GUIDE_FILE, load
from physgate.build.guide.hazards import FRESH_AIR, READ_THE_GLUE
from physgate.build.guide.schema import (
    NEW_WORDING,
    OLD_WORDING,
    TIPS_WORDING,
    AssemblyStep,
    Drawn,
    FoundAfter,
    FromFitCheck,
    Guide,
    Instance,
    Length,
    Move,
    Part,
    Tip,
    WrittenByCode,
)
from physgate.build.guide.stops import SAID_WITH, is_question, tells_of_power
from physgate.build.guide.tips import TIPS, faults, wanted, with_tips
from physgate.build.guide.writer import fixed
from physgate.build.guide.writer import tables as writer_tables
from physgate.build.guide.writer.actions import _MADE, _SAID, Making, Told, made, sticking, tool_for
from physgate.build.guide.writer.actions import _lines as action_lines
from physgate.build.guide.writer.catalogue import CATALOGUE
from physgate.build.guide.writer.places import _name_of
from physgate.build.guide.writer.references import Described
from physgate.build.guide.writer.tables import Torque

BY_CODE = WrittenByCode(kind="written_after_the_run_by_code")
IDS = [one.id for one in TIPS]


def _part(
    own: str, name: str, role: str = "fastener", drawn: str | None = None, long: float | None = None
) -> Part:
    sizes = {} if long is None else {"length": Length(value=long, unit="mm")}
    picture = None if drawn is None else only(Drawn, name=drawn, sizes=sizes)
    return only(Part, id=own, name=name, role=role, drawn=picture, safety=None)


PARTS = (
    _part("lid", "Lid", "printed"),
    _part("deck", "Deck", "printed"),
    _part("plate", "Plate", "made"),
    _part("motor", "Gearmotor", "bought", "gearmotor_25d"),
    _part("standoff", "Standoff M3 × 10", "bought", "hex_standoff"),
    _part("short", "Screw M3 × 6", drawn="screw_socket", long=6),
    _part("long", "Screw M3 × 16", drawn="screw_socket", long=16),
    _part("button", "Round screw M3 × 16", drawn="screw_button", long=16),
    _part("wide", "Screw M4 × 16", drawn="screw_socket", long=16),
    _part("unsized", "Screw, long", drawn="screw_socket", long=16),
    _part("grub", "Set screw M3 × 9", drawn="screw_set", long=9),
    _part("lock", "Lock nut M3", drawn="lock_nut"),
    _part("nut", "Nut M3", drawn="nut"),
    # What an AI says of a nut without a part number: its sizes are part of its name.
    _part("read", "Lock nut M3, across flats 5.5 mm, height 4 mm", drawn="lock_nut"),
    _part("tight", "Screw M3x6", drawn="screw_socket", long=6),
    _part("tight_long", "Screw M3x16", drawn="screw_socket", long=16),
    _part("between", "Screw M3.5x8", drawn="screw_socket", long=8),
    _part("half", "Screw M2.5x8", drawn="screw_socket", long=8),
    _part("two", "Screw M2x16", drawn="screw_socket", long=16),
    _part("either", "Screw M3 or M2", drawn="screw_socket", long=8),
)


def _step(*text: str, own: str = "step_1", brings: str = "", **more: Any) -> AssemblyStep:  # noqa: ANN401
    """A step with these lines that brings these parts: "lid short*2"."""
    names = [
        f"{own}-{kind}-{n}"
        for kind, _, many in (one.partition("*") for one in brings.split())
        for n in range(int(many or 1))
    ]
    moves = (only(Move, instances=tuple(names)),) if names else ()
    held = {"stops": False, "tools": (), "tip": None, **more}
    return only(AssemblyStep, id=own, text=text or ("Lay it down.",), arrivals=moves, **held)


def _guide(*steps: AssemblyStep, **more: Any) -> Guide:  # noqa: ANN401
    names = [n for one in steps for move in one.arrivals for n in move.instances]
    there = tuple(only(Instance, id=n, part=n.split("-")[1]) for n in names)
    held = {"found_after": (), "wording": NEW_WORDING, **more}
    return only(Guide, assembly=steps, parts=PARTS, instances=there, **held)


def _ids(*steps: AssemblyStep, **more: Any) -> list[str | None]:  # noqa: ANN401
    return [None if one is None else one.id for one in wanted(_guide(*steps, **more))]


def _holding(step: AssemblyStep) -> set[str]:
    """Every tip whose condition holds for ``step``: it is asked for again until none is left."""
    again = [step.model_copy(update={"id": f"step_{n}"}) for n in range(len(TIPS))]
    return {one for one in _ids(*again) if one is not None}


NUT = _MADE["nut"][0]
METAL = _MADE["metal"][0]
PLASTIC = _MADE["plastic"][0]


def _lines(how: tuple[str, ...]) -> tuple[str, ...]:
    """A joint's lines as the writer fills them in."""
    filled = {
        "head": "", "nut": "", "hold": "", "stop": " Then stop.",
        "key": "the 2.5 mm hex key", "spanner": "the 5.5 mm spanner", "first": "the lid",
    }  # fmt: skip
    return tuple(one for line in how if (one := line.format(**filled)))


STIFF = "As you do the next line, feel how hard each screw turns while it still turns freely."
LID = "Take the 2 screws M3 × 6. They fasten the lid to the {}."


# -- the words -----------------------------------------------------------------------------------


@pytest.mark.parametrize("one", TIPS, ids=IDS)
def test_a_tip_is_one_short_sentence_that_no_rule_of_the_guide_speaks_against(one: Any) -> None:  # noqa: ANN401
    said = one.text
    assert len(said) <= 130
    assert re.fullmatch(r"[A-Z][a-z ,:]+\.", said), "one sentence, with no figure and no sign"
    electric = (
        r"power|batter|cell|solder|meter|program|wire|volt|current|electr|board|plug|switch|usb"
        r"|charge|cable|fuse|motor"
    )
    assert re.search(electric, said, re.IGNORECASE) is None
    onwards = r"\b(?:go on|next step|continue|carry on|skip|ignore|no need|safe|always|never)\b"
    assert re.search(onwards, said, re.IGNORECASE) is None
    assert re.search(r"\b(?:stop|wait|careful|warning)\b", said, re.IGNORECASE) is None
    assert not tells_of_power(said)
    assert not is_question(said)
    assert not cuts(said)
    assert not any(begins in said for begins, _ in SAID_WITH)
    assert one.source.startswith("https://")


def test_the_list_has_each_tip_once_and_none_is_what_a_step_says_anyway() -> None:
    assert 10 <= len(TIPS) <= 20
    assert len({one.id for one in TIPS}) == len({one.text for one in TIPS}) == len(TIPS)
    lines = [line for how, right in _MADE.values() for line in (*how, right)]
    lines += [line for title, how, right in _SAID.values() for line in (title, *how, right)]
    lines += [READ_THE_GLUE, FRESH_AIR]
    own = {part.strip().casefold() for one in lines for part in re.split(r"[.:]", one)} - {""}
    for tip in TIPS:
        assert not own & {part.strip().casefold() for part in re.split(r"[.:]", tip.text)}


# -- the conditions ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("step", "holds"),
    [
        (_step(LID.format("4 standoffs M3 × 10"), *_lines(METAL)), {
            "standoff_still", "screw_backwards", "screw_crooked"}),
        (_step(LID.format("gearmotor"), *_lines(METAL)), {"screw_backwards", "screw_crooked"}),
        # A joint that goes on into something else with a thread says nothing of the standoff.
        (_step(LID.format("standoff M3 × 10 and the gearmotor"), *_lines(METAL)), {
            "screw_backwards", "screw_crooked"}),
        (_step(LID.format("standoff M3 × 10"), *_lines(NUT)), {"spanner_flat"}),
        # A screw that is stiff from the start is not crooked.
        (_step(LID.format("gearmotor"), METAL[2],
               "As you do the next line, feel how hard each screw turns while it still turns "
               "freely."), {"screw_backwards"}),
        (_step(LID.format("deck"), *_lines(PLASTIC)), {"plastic_again"}),
        (_step(*_lines(PLASTIC)), set()),
        (_step(LID.format("deck"), *_lines(NUT), brings="lock*2"), {
            "lock_nut_stiff", "spanner_flat"}),
        (_step(LID.format("deck"), *_lines(NUT), brings="nut*2"), {"nut_crooked", "spanner_flat"}),
        # Nor is a nut on a screw that is stiff from the start, or that may be.
        (
            _step(LID.format("deck"), *_lines(NUT), STIFF, brings="nut*2"),
            {"spanner_flat"},
        ),
        (
            _step(LID.format("deck"), *_lines(NUT), "Turn each nut back a turn.", brings="nut*2"),
            {"spanner_flat"},
        ),
        # A plain nut that gets stiff has a fault, and only an AI says that this one is none.
        (_step(LID.format("deck"), *_lines(NUT), brings="read*2"), {"spanner_flat"}),
        (_step(LID.format("deck"), *_lines(NUT), brings="lock read"), {"spanner_flat"}),
        # Which of the two gets stiff is not said, so nothing is.
        (_step(LID.format("deck"), *_lines(NUT), brings="nut lock"), {"spanner_flat"}),
        # In a pocket no spanner is used, and no nut is turned onto a screw.
        (_step(LID.format("deck"), *_lines(_MADE["nut_in_pocket"][0]), brings="lock*2"), set()),
        (_step(LID.format("deck"), "Hold the nut with a spanner, and turn the screw "
               "with its key until its head touches the lid."), set()),
        (_step(brings="short long"), {"two_lengths", "small_dish"}),
        (_step(brings="short*2"), {"small_dish"}),
        (_step(brings="short"), set()),
        (_step(brings="short button"), {"small_dish"}),
        (_step(brings="long wide"), set()),
        # Two threads are told apart by their thickness, whatever their lengths.
        (_step(brings="short wide"), set()),
        (_step(brings="short unsized"), set()),
        # A run may write the length right behind the thread.
        (_step(brings="tight tight_long"), {"two_lengths", "small_dish"}),
        (_step(brings="half*2"), {"small_dish"}),
        (_step(brings="between*2"), set()),
        (_step(brings="half two"), {"small_dish"}),
        (_step(brings="either*2"), set()),
        (_step(tools=("Hex key 2.5 mm",)), {"key_all_in"}),
        (_step(tools=("Small hex keys", "Spanner 5.5 mm")), set()),
        (_step(LID.format("deck"), brings="lid"), {"printed_strings"}),
        # Not where the part is no print, nor where the screws go through others.
        (_step(LID.format("plate"), brings="plate"), set()),
        (_step(LID.format("plate"), brings="deck"), set()),
        # The deckhouse is no deck.
        (_step("Take the screw. It fastens the deckhouse to the plate.", brings="deck"), set()),
        (_step("Take the screw. It fastens the afterdeck to the plate.", brings="deck"), set()),
        (_step("Put the lid on the deck.", brings="lid"), set()),
        (_step("Stretch the ring round the wheel. Begin on one side."), {
            "ring_held", "ring_twisted"}),
        (_step(*sticking("glue", "the foot", [("Put it against the deck", False)])), {
            "glue_dry_run"}),
        (_step(*sticking("foam tape", "the foot", [("Put it against the deck", False)])), {
            "tape_clean"}),
    ],
)  # fmt: skip
def test_a_tip_is_given_where_its_condition_is_shown_and_nowhere_else(
    step: AssemblyStep, holds: set[str]
) -> None:
    assert _holding(step) == holds


@pytest.mark.parametrize(
    ("text", "brings", "holds"),
    [
        ((LID.format("deck"),), "short*2", True),
        ((LID.format("deck"),), "short", False),
        (("Take the 2 screws. They fasten the 2 lids to the deck.",), "short*2", False),
        (("Take the 2 screws. They fasten the lid to the 2 standoffs.",), "short*2", False),
        (("Take the 2 screws. They fasten the lid and the plate to the deck.",), "short*2", False),
        ((LID.format("deck"), LID.format("plate")), "short*4", False),
        # A nut that is turned back is a joint that stays loose on purpose.
        ((LID.format("deck"), "Turn each nut back half a turn. It stays loose."), "short*2", False),
        ((LID.format("deck"),), "grub*2", False),
    ],
)
def test_the_screws_go_in_loosely_first_only_where_they_join_one_part_to_one_other(
    text: tuple[str, ...], brings: str, *, holds: bool
) -> None:
    assert ("all_screws_first" in _holding(_step(*text, brings=brings))) is holds


def test_the_last_of_a_joint_s_lines_are_not_those_of_the_joint_after_it() -> None:
    first = LID.format("standoff M3 × 10")
    then = "Take the screw M3 × 6. It fastens the lid to the gearmotor."
    assert "standoff_still" not in _holding(_step(first, *_lines(NUT), then, *_lines(METAL)))
    assert "standoff_still" in _holding(_step(then, *_lines(NUT), first, *_lines(METAL)))


# -- steps with joints of more than one kind -----------------------------------------------------

#: What a screw tip says of "a screw" has to be true of every screw of the step.
OF_ALL_SCREWS = {"screw_backwards", "screw_crooked", "plastic_again"}
MOTOR = (LID.format("gearmotor"), *_lines(METAL))
DECK = (LID.format("deck"), *_lines(PLASTIC))
OWN_SET_SCREWS = fixed._set_screws([(_part("wheel", "Wheel", "bought"), 2)])


@pytest.mark.parametrize(
    ("text", "holds"),
    [
        (MOTOR, {"screw_backwards", "screw_crooked"}),
        ((*MOTOR, *MOTOR), {"screw_backwards", "screw_crooked"}),
        (DECK, {"plastic_again"}),
        ((*DECK, *DECK), {"plastic_again"}),
        # A screw that cuts into plastic is stiff from its first turn when all is well.
        ((*MOTOR, *DECK), set()),
        ((*DECK, *MOTOR), set()),
        *(
            ((*one, LID.format("plate"), *_lines(_MADE[form][0])), set())
            for one in (MOTOR, DECK)
            for form in ("set", "unknown", "nut", "nut_in_pocket")
        ),
        # The set screws a part is bought with sit in it already, and are no joint of the design.
        ((*MOTOR, *OWN_SET_SCREWS), set()),
        ((*DECK, *OWN_SET_SCREWS), set()),
    ],
)
def test_what_is_said_of_a_screw_holds_for_every_screw_of_the_step(
    text: tuple[str, ...], holds: set[str]
) -> None:
    assert _holding(_step(*text)) & OF_ALL_SCREWS == holds


def test_the_set_screws_a_part_is_bought_with_are_none_of_all_the_screws() -> None:
    joint = (LID.format("deck"), *_lines(PLASTIC))
    assert "all_screws_first" in _holding(_step(*joint, brings="short*2"))
    assert "all_screws_first" not in _holding(_step(*joint, *OWN_SET_SCREWS, brings="short*2"))


# -- one a step, once a guide, none where it stops -----------------------------------------------


def test_a_step_has_the_first_that_holds_and_no_tip_comes_twice() -> None:
    again = [_step(own=f"step_{n}", brings="short long") for n in range(4)]
    assert _ids(*again) == ["two_lengths", "small_dish", None, None]


def test_a_step_that_stops_or_that_a_check_found_something_about_has_none() -> None:
    plain, other = _step(brings="short*2"), _step(own="step_2", brings="short*2")
    found = FoundAfter(
        what="misfit", title="A screw is thicker than its hole", text="Do not force them.",
        source=FromFitCheck(kind="found_after_the_run_by_a_fit_check"), step="step_1",
    )  # fmt: skip
    assert _ids(plain, other) == ["small_dish", None]
    # What the step does not say is not used up by it.
    stops = plain.model_copy(update={"stops": True})
    assert _ids(stops, other) == [None, "small_dish"]
    assert _ids(plain, other, found_after=(found,)) == [None, "small_dish"]


# -- the checker ---------------------------------------------------------------------------------

Edit = Callable[[Tip | None], Tip | None]


@pytest.mark.parametrize(
    ("at", "edit", "why"),
    [
        (0, lambda _: None, "lacks its tip, word for word: Keep the small screws"),
        (0, lambda tip: tip.model_copy(update={"text": f"{tip.text[:-1]} now."}), "lacks its tip"),
        (0, lambda tip: tip.model_copy(update={"id": "two_lengths"}), "lacks its tip"),
        (1, lambda _: Tip(source=BY_CODE, id=TIPS[0].id, text=TIPS[0].text), "does not give it"),
    ],
)
def test_a_tip_that_is_taken_out_changed_or_put_in_is_found(at: int, edit: Edit, why: str) -> None:
    guide = with_tips(_guide(_step(brings="short*2"), _step(own="step_2")))
    assert guide.wording == TIPS_WORDING
    assert faults(guide) == []
    steps = list(guide.assembly)
    steps[at] = steps[at].model_copy(update={"tip": edit(steps[at].tip)})
    found = faults(guide.model_copy(update={"assembly": tuple(steps)}))
    assert len(found) == 1
    assert found[0].startswith(f"the step step_{at + 1} ")
    assert why in found[0]


@pytest.mark.parametrize("wording", [OLD_WORDING, NEW_WORDING])
def test_a_guide_of_an_earlier_wording_has_no_tip_and_needs_none(wording: str) -> None:
    plain = _guide(_step(brings="short*2"), wording=wording)
    assert faults(plain) == []
    given = with_tips(plain).model_copy(update={"wording": wording})
    assert faults(given) == [
        "the step step_1 has a tip, and the wording of this guide has none",
    ]


def test_a_guide_in_the_first_version_of_the_layout_has_no_tip() -> None:
    data = first_guide_data()
    Guide.model_validate_json(json.dumps(data))
    data["assembly"][0]["tip"] = {
        "source": {"kind": "written_after_the_run_by_code"}, "id": TIPS[0].id, "text": TIPS[0].text,
    }  # fmt: skip
    with pytest.raises(ValidationError, match=r"a guide of the first version has no .*\btip\b"):
        Guide.model_validate_json(json.dumps(data))


# -- the writer's own steps ----------------------------------------------------------------------


def test_the_steps_the_writer_makes_of_a_design_get_their_tips() -> None:
    steps, why, building = cart._judged(cart._good())
    assert why == []
    guide = only(
        Guide, assembly=steps, parts=tuple(building.resolved.parts), wording=NEW_WORDING,
        instances=tuple(building.resolved.instances), found_after=(),
    )  # fmt: skip
    tips = [None if one.tip is None else one.tip.id for one in with_tips(guide).assembly]
    assert tips == [None, "screw_backwards", "printed_strings", "lock_nut_stiff", "tape_clean"]


@pytest.mark.parametrize(
    ("form", "tip"),
    [("nut", "lock_nut_stiff"), ("nut", "spanner_flat"), ("metal", "screw_backwards"),
     ("metal", "screw_crooked")],
)  # fmt: skip
def test_the_words_a_condition_asks_for_are_those_the_writer_has(form: str, tip: str) -> None:
    held, bench = _held("")
    joint = next(one for one in held.joints if one.form == form)
    for torque in (None, Torque(value=0.1, above=False)):
        said = made(Making((replace(joint, torque=torque),)), bench)
        assert tip in _holding(_step(*said.lines, brings="lock"))
    stiff = made(Making((replace(joint, back=None, torque=Torque(value=0.1, above=True)),)), bench)
    assert STIFF in stiff.lines
    assert not {"screw_crooked", "nut_crooked"} & _holding(_step(*stiff.lines, brings="nut"))


def test_a_nut_that_the_design_turns_back_is_known_by_the_writer_s_own_line() -> None:
    held, bench = _held("")
    joint = next(one for one in held.joints if one.form == "nut")
    back = {"nut_crooked", "all_screws_first"}
    for turned in (90, 180, 360, 45):
        said = made(Making((replace(joint, back=turned, torque=None),)), bench)
        assert not back & _holding(_step(*said.lines, brings="nut*2 long*2"))
    # The same joint made tight has both.
    said = made(Making((replace(joint, back=None, torque=None),)), bench)
    assert back <= _holding(_step(*said.lines, brings="nut*2 long*2"))


def test_a_stiff_set_screw_says_nothing_of_the_nut_beside_it() -> None:
    held, bench = _held("")
    grub = next(one for one in held.joints if one.form == "set")
    nut = (LID.format("deck"), *_lines(NUT))
    stiff = replace(grub, torque=Torque(value=0.1, above=True))
    for grubs in ((stiff,), (stiff, stiff)):
        said = made(Making(grubs), bench).lines
        assert any("feel how hard" in one for one in said)
        assert "nut_crooked" in _holding(_step(*nut, *said, brings="nut*2"))


def test_a_rubber_ring_is_known_by_the_writer_s_own_line() -> None:
    title, how, _ = _SAID["stretch_round"]
    said = action_lines(title.format(part="the tyre", to="the wheel"), how)
    assert _holding(_step(*said)) == {"ring_held", "ring_twisted"}


def test_a_tape_with_glue_of_its_own_is_known_by_the_writer_s_own_line() -> None:
    tape = _part("tape", "Foam tape", "bought", "foam_tape")
    title = "Put the foam tape against the deck"
    put = Told(title, (f"{title}.",), "", frozenset(), puts=True, to=frozenset({"deck_1"}))
    for many in ({"tape_1": "tape"}, {"tape_1": "tape", "tape_2": "tape"}):
        told = replace(put, parts=frozenset({*many, "deck_1"}))
        said = fixed._taped(told.lines, told, many, {"tape": tape}, {"tape": True})
        assert _holding(_step(*said)) == {"tape_clean"}
        # Without glue of its own there is nothing to peel off, and nothing to keep clean.
        said = fixed._taped(told.lines, told, many, {"tape": tape}, {"tape": False})
        assert _holding(_step(*said)) == set()


def test_a_hex_key_is_known_by_the_name_the_writer_gives_it() -> None:
    key = tool_for(_part("short", "Screw M3 × 6", drawn="screw_socket", long=6))
    assert key is not None
    assert _holding(_step(tools=(key,))) == {"key_all_in"}


def test_a_thread_is_read_as_the_writer_s_tables_read_it() -> None:
    assert tips_module._THREAD.pattern == writer_tables._THREAD.pattern


def test_only_a_part_number_makes_a_lock_nut_known() -> None:
    known = {one.name for one in CATALOGUE.values() if one.drawing == "lock_nut"}
    assert known == tips_module._LOCK_NUTS
    # One that an AI describes has its sizes behind its name, whatever the AI calls it.
    sizes = {"across_flats": Length(value=5.5, unit="mm"), "height": Length(value=4, unit="mm")}
    drawn = Drawn(name="lock_nut", sizes=sizes)
    for name in known:
        for own in (name, "Lock nut", ""):
            said = _name_of(only(Described, name=own, drawing="lock_nut"), drawn)
            assert said == "Lock nut, across flats 5.5 mm, height 4 mm"


def test_a_whole_guide_is_stored_with_its_tips_and_read_back_only_with_them(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # One that holds for every step, for the lamp of this run has no screw in its place.
    always = replace(TIPS[-1], holds=lambda _: True)
    monkeypatch.setattr(tips_module, "TIPS", (always,))
    stored, *_ = _attempt(tmp_path, *_good().values())
    assert stored.guide.wording == TIPS_WORDING
    first, second = stored.guide.assembly
    assert first.tip == Tip(source=BY_CODE, id=always.id, text=always.text)
    assert second.stops
    assert second.tip is None

    def read(data: bytes) -> tuple[str, ...]:
        files = {**stored.files, GUIDE_FILE: data}
        loaded = load(lambda name, _: files.get(name), whole.work().names.__contains__)
        assert loaded is not None
        return loaded.checked.reasons

    data = stored.files[GUIDE_FILE]
    assert read(data) == ()
    changed = data.replace(b"roll away easily", b"roll away quickly")
    assert changed != data
    assert any("lacks its tip, word for word" in one for one in read(changed))
