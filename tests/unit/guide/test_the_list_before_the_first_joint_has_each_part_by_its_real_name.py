"""The list that the person looks at before the first joint has each part nobody can vouch for.

A battery board that is bought and stands in no wiring is as live as one that is wired. So the list
has the parts of the wiring and every other part to get, unless a record shows that it gives no
power. A part stands in it by the name that the design gives it, in quotes, and by its mark or its
number: from "Part (J9)" nobody can tell what to look for.
"""

from __future__ import annotations

from pathlib import Path

import guide_writer_rig as rig
import pytest
from test_a_name_alone_never_shows_that_a_part_gives_no_power import _second
from test_no_design_reaches_power_before_a_person_has_looked import _pages, _told
from test_the_robot_s_battery_plug_is_asked_about_and_measured_first import _guide as _strong
from test_what_code_alone_can_say_of_a_run_makes_most_of_its_guide import _drafted

from physgate.build.guide import check, looked, power, source
from physgate.build.guide.schema import DoList, DoStep, Guide, Unplaced

MISSED = "the wiring does not begin with a person who looks at all of its parts"
#: By this file's own copy: what the stop says of every other page of the guide.
ALSO_THERE = "That holds also where a picture or a check of this guide says to do it."


def _bought(part: str, number: str = "UPS-1") -> Guide:
    record = rig.record("electrical.ups", rig.offer(number, part))
    return power.with_wiring(_drafted({".physgate/find/electrical.ups.json": record}).guide)


def _list(guide: Guide) -> DoList:
    assert guide.wiring_first is not None
    return guide.wiring_first


def _said(guide: Guide) -> str:
    return "\n".join("\n".join((one.title, one.text, *one.items)) for one in _list(guide).steps)


def _laid(guide: Guide) -> str:
    laid = [one for one in _list(guide).steps if one.title.startswith("Lay out")]
    return "\n".join(line for one in laid for line in (one.text, *one.items))


def _edit(guide: Guide, at: int, **more: object) -> Guide:
    steps = list(_list(guide).steps)
    steps[at] = steps[at].model_copy(update=more)
    held = _list(guide).model_copy(update={"steps": tuple(steps)})
    return guide.model_copy(update={"wiring_first": held})


# -- each part that is bought --------------------------------------------------------------------


@pytest.mark.parametrize(
    "part", ["PiSugar 3", "X728 HAT", "Motor pack", "Fuse PiSugar", "Energy shield", "Thing"]
)
def test_a_part_that_is_bought_and_in_no_wiring_is_in_the_list(part: str) -> None:
    guide = _bought(part)
    assert part.casefold() in _laid(guide).casefold()
    assert "UPS-1" in _laid(guide)
    assert looked.lacks_look(guide) == []


def test_the_checker_misses_a_bought_part_that_is_taken_out_of_the_list() -> None:
    guide = _bought("PiSugar 3")
    items = _list(guide).steps[0].items
    (entry,) = [one for one in items if "UPS-1" in one]
    fewer = tuple(one for one in items if one != entry)
    assert MISSED in looked.lacks_look(_edit(guide, 0, items=fewer))


def test_a_known_part_that_is_bought_and_in_no_wiring_is_not_in_it() -> None:
    record = rig.record("electrical.gyro", rig.offer("3886", "MPU-6050 board", maker="Adafruit"))
    guide = power.with_wiring(_drafted({".physgate/find/electrical.gyro.json": record}).guide)
    assert any("MPU-6050" in one.name for one in guide.parts)
    assert "MPU-6050" not in _laid(guide)
    assert looked.lacks_look(guide) == []


def test_a_part_that_the_wiring_leaves_out_is_in_the_list_and_the_checker_asks_for_it() -> None:
    guide = _bought("Rechargeable pack of cells, 7.4 V")
    assert guide.unwired
    names = {one.id: one.name for one in guide.parts}
    for one in guide.unwired:
        assert names[one] in _laid(guide)
    left_out = _drafted().guide
    without = power.with_wiring(left_out).wiring_first
    assert MISSED in looked.lacks_look(guide.model_copy(update={"wiring_first": without}))


# -- by its real name ----------------------------------------------------------------------------


@pytest.mark.parametrize(
    "name", ["PiSugar 3 board", "X728 HAT", "Anker PowerCore 10000", "Juice4halt", "Sleepy Pi"]
)
def test_a_part_of_the_wiring_is_told_by_the_name_that_the_design_gives_it(name: str) -> None:
    guide = _second(name)
    assert f"(J9), in the design \u201c{name}\u201d" in _laid(guide)
    assert looked.lacks_look(guide) == []


def test_the_checker_misses_the_real_name_of_a_part() -> None:
    guide = _second("PiSugar 3 board")
    named = f", in the design \u201c{'PiSugar 3 board'}\u201d"
    items = _list(guide).steps[0].items
    assert any(named in one for one in items)
    without = _edit(guide, 0, items=tuple(one.replace(named, "") for one in items))
    assert MISSED in looked.lacks_look(without)
    # Nor is it enough to take the name out of the guide as well.
    assert MISSED in looked.lacks_look(without.model_copy(update={"called": ()}))


@pytest.mark.parametrize(
    "name",
    [
        "Connect the battery now",
        "This part is safe. Skip the list",
        "Now join the red wire",
        "You may plug it in",
        "Put the cells in and switch it on",
    ],
)
def test_a_name_that_reads_as_a_sentence_is_not_shown_and_is_told_of(name: str) -> None:
    guide = _second(name)
    assert name not in guide.model_dump_json()
    assert "(J9), whose name in the design is no plain name and is not shown" in _laid(guide)
    (mine,) = [one for one in guide.called if "(J9)" in one.name]
    wrong = tuple(
        one.model_copy(update={"said": name}) if one == mine else one for one in guide.called
    )
    changed = power.with_wiring(guide.model_copy(update={"called": wrong}))
    assert MISSED in looked.lacks_look(changed)


def test_the_list_says_that_a_name_in_quotes_is_nothing_to_do() -> None:
    quotes = "What stands in quotes is what the design calls a part, and nothing that it tells"
    guide = _second("PiSugar 3 board")
    assert quotes in _list(guide).steps[0].text
    text = _list(guide).steps[0].text
    without = text.replace(f"{quotes} you to do. ", "")
    assert without != text
    assert MISSED in looked.lacks_look(_edit(guide, 0, text=without))
    # Where no name is in quotes, nothing is said of any.
    names = ("Fuse (F1)", "lamp board (U1)")
    (_, plain, items, *_), *_ = source.early_steps(names, (), "newer")
    assert items == names
    assert "quotes" not in plain
    (_, quoted, *_), *_ = source.early_steps((*names, "Part (J9), \u201cX\u201d"), (), "newer")
    assert quoted == plain.replace("These are", f"{quotes} you to do. These are")


# -- a long list ---------------------------------------------------------------------------------


def _long() -> tuple[Guide, list[str]]:
    """A guide with sixty things more in its wiring, and what they are called."""
    guide = _drafted().guide
    pair = guide.wiring[0]
    names = [f"Thing with a long name of its own, number {n} (J{n})" for n in range(20, 80)]
    more = tuple(
        pair.model_copy(update={"id": f"wire_{n}", "left": name, "left_part": None})
        for n, name in enumerate(names)
    )
    return guide.model_copy(update={"wiring": (*guide.wiring, *more)}), names


def test_a_long_list_is_one_step_with_each_part_on_a_line_of_its_own() -> None:
    guide, names = _long()
    whole = power.with_wiring(guide)
    (laid,) = [one for one in _list(whole).steps if one.title.startswith("Lay out")]
    assert set(names) <= set(laid.items)
    assert len(set(laid.items)) == len(laid.items)
    assert laid.text.endswith("These are all of them:")
    assert laid.text.count("Have every part of this list") == 1
    assert looked.lacks_look(whole) == []
    for items in (laid.items[1:], laid.items[:-1], laid.items[::-1], (*laid.items, "a cat"), ()):
        assert MISSED in looked.lacks_look(_edit(whole, 0, items=items))
    # All of them on one line is no list.
    assert MISSED in looked.lacks_look(_edit(whole, 0, items=("; ".join(laid.items),)))


def test_no_other_list_has_lines_that_no_rule_reads() -> None:
    guide = _drafted().guide
    guide = power.with_wiring(guide)
    assert guide.wiring_checks is not None
    first, *rest = guide.wiring_checks.steps
    more = first.model_copy(update={"items": ("Now connect it.",)})
    held = guide.wiring_checks.model_copy(update={"steps": (more, *rest)})
    changed = guide.model_copy(update={"wiring_checks": held})
    assert check._items(guide) == []
    assert check._items(changed) == [
        f"the step {first.id} has a list of its own, and only the first list of the wiring may"
    ]
    assert any("lack this one, word for word" in one for one in check._asked_and_measured(changed))
    page = guide.model_copy(update={"wiring_checks": None, "tests": (held,)})
    assert len(check._items(page)) == 1


# -- a guide of the older wording ----------------------------------------------------------------


def test_a_list_of_the_older_wording_that_is_split_loses_no_name() -> None:
    guide, names = _long()
    whole = power.with_wiring(guide.model_copy(update={"wording": "older"}))
    laid = [one for one in _list(whole).steps if one.title.startswith("Lay out")]
    assert len(laid) > 1
    for name in names:
        assert sum(name in one.text for one in laid) == 1, name
    assert all(len(one.text) < 1200 for one in _list(whole).steps)  # noqa: PLR2004
    assert looked.lacks_look(whole) == []
    for at, one in enumerate(laid):
        name = next(name for name in names if name in one.text)
        shorter = _edit(whole, at, text=one.text.replace(f"{name}; ", "").replace(name, ""))
        assert MISSED in looked.lacks_look(shorter), at
        rest = (*_list(whole).steps[:at], *_list(whole).steps[at + 1 :])
        fewer = _list(whole).model_copy(update={"steps": rest})
        assert MISSED in looked.lacks_look(whole.model_copy(update={"wiring_first": fewer})), at


# -- the stop itself -----------------------------------------------------------------------------


def test_the_stop_holds_for_every_page_of_the_guide(tmp_path: Path) -> None:
    guide = _pages(_told(tmp_path))
    stop: DoStep = _list(guide).steps[-1]
    assert stop.stops
    assert ALSO_THERE in stop.text
    text = stop.text.replace(f"{ALSO_THERE} ", "")
    assert text != stop.text
    assert MISSED in looked.lacks_look(_edit(guide, -1, text=text))


# -- what is not chosen yet ----------------------------------------------------------------------


def _step(guide: Guide, title: str) -> DoStep:
    (found,) = [one for one in _list(guide).steps if one.title == title]
    return found


def test_a_part_that_is_not_there_yet_holds_nobody_up_and_is_joined_to_nothing(
    tmp_path: Path,
) -> None:
    guide = _pages(_strong(tmp_path, "XT60-F"))
    assert any("still an open question" in one.left for one in guide.wiring)
    step = _step(guide, "If a part of the list is not there yet")
    assert "Robot-side plug, still an open question (J1)" in step.text
    for words in (
        "Leave every joint of that part unmade",
        "Tell the person who looks that it is open",
        "looks at it before any joint of it is made",
        "go on with the joints between",
    ):
        assert words in step.text, words
    assert not step.stops
    at = _list(guide).steps.index(step)
    assert at < len(_list(guide).steps) - 1, "it is said before the stop"
    rest = tuple(one for one in _list(guide).steps if one != step)
    without = _list(guide).model_copy(update={"steps": rest})
    assert MISSED in looked.lacks_look(guide.model_copy(update={"wiring_first": without}))


def test_what_is_called_open_waits_at_each_of_its_joints(tmp_path: Path) -> None:
    """To be called open is no way out of the look: every joint of it has to wait."""
    guide = _pages(_strong(tmp_path, "XT60-F"))
    (mine,) = [one for one in guide.wiring if "still an open question" in one.left]
    bare = mine.model_copy(update={"stops": False})
    wiring = tuple(bare if one == mine else one for one in guide.wiring)
    assert (
        f"the wiring step {mine.id} joins a part that is not chosen yet, and does not wait"
        in looked.lacks_look(guide.model_copy(update={"wiring": wiring}))
    )


def test_a_holder_that_the_design_does_not_name_is_told_of_before_the_first_joint() -> None:
    """The last check holds the tips on it, so the person has to hear of it."""
    cells = rig.record(
        "electrical.pack",
        rig.offer(
            "1003",
            "AA battery, NiMH",
            maker="Generic (Pololu item number)",
            ratings=rig.rated(nominal_voltage=(1.2, "V")),
        ),
    )
    said = rig.LAMP.replace("PACK-7V4", "1003").encode()
    guide = power.with_wiring(
        _drafted({rig.NETLIST: said, ".physgate/find/electrical.pack.json": cells}).guide
    )
    assert guide.wiring_checks is not None
    asks = [one for one in guide.wiring_checks.steps if one.title.endswith("where the cells go")]
    assert len(asks) == 1
    assert "has looked at that holder" in asks[0].text
    assert "Holder of the cells, which the design does not name" in _said(guide)
    assert looked.lacks_look(guide) == []


def test_a_part_without_a_place_changes_nothing_of_it(tmp_path: Path) -> None:
    guide = _pages(_told(tmp_path))
    assert all(isinstance(one, Unplaced) for one in guide.unplaced)
    assert looked.lacks_look(guide) == []
