"""What a reader is told of power agrees from page to page, and a stop is never ticked off."""

from __future__ import annotations

from typing import Any

import guide_writer_rig as rig
import pytest
import whole_run_rig as whole
from guide_writer_rig import only
from test_a_whole_guide_is_written_in_sections_and_placed_in_one_move import _attempt, _good
from test_what_code_alone_can_say_of_a_run_makes_most_of_its_guide import _drafted, _wired

from physgate.build.guide import aside, check, plugs, power
from physgate.build.guide.schema import RATED, Count, Drawn, Figure, Guide, Part, Safety
from physgate.build.guide.source import AFTER_YES, PERSON, PERSON_TITLE
from physgate.build.guide.warnings import connects, gives_power, required, warned
from physgate.build.guide.writer import names
from physgate.build.guide.writer.attempt import PROGRAM, _look_first


@pytest.fixture(name="guide")
def _guide(tmp_path: Any) -> Guide:  # noqa: ANN401
    return whole.battery_known(whole.settled(_attempt(tmp_path, *_good().values())[0].guide))


def _written(guide: Guide, told: bool) -> Guide:  # noqa: FBT001
    """``guide`` with the fixed pages written anew, its power all stated or not."""
    battery = next(one.id for one in guide.parts if gives_power(one))
    held = guide.model_copy(update={"unwired": () if told else (battery,)})
    assert bool(power.unknown(held)) is not told
    held = power.with_wiring(held)
    program, tests = power.program(held, PROGRAM, own_way=False), power.tests(held)
    return held.model_copy(update={
        "program": program,
        "tests": tuple(one for one in (_look_first(held, tests), tests) if one is not None),
    })  # fmt: skip


def _live(guide: Guide) -> list[Any]:
    parts = {one.id for one in guide.parts if gives_power(one)}
    return [one for one in guide.wiring if parts & {one.left_part, one.right_part}]


@pytest.mark.parametrize("told", [True, False])
def test_every_page_says_the_same_of_when_the_power_is_connected(
    guide: Guide,
    told: bool,  # noqa: FBT001
) -> None:
    held = _written(guide, told)
    assert held.wiring_checks is not None
    promises = [
        *(one.text or "" for one in _live(held)),
        held.wiring_checks.steps[-2].text,
        *(
            one.text
            for where in required(held).values()
            for one in where
            if one.rule == "battery_unplugged"
        ),
    ]
    assert len(promises) >= 3  # noqa: PLR2004
    says_when = ("says when", "until the first power-up step")
    for text in promises:
        assert any(one in text for one in says_when) is told, text
        assert ("does not have the steps that must come" in text) is not told, text
    connects = [one for one in held.tests[-1].steps if one.title.startswith("Connect the battery")]
    assert bool(connects) is told
    asked = " ".join(one.text for one in held.program[-1].steps)
    assert ("Connect the board to the computer" in asked) is told
    assert any(one.stops for one in held.program[-1].steps) is not told
    # Told or not, a person looks before the board or the battery is connected.
    for page in (held.program, held.tests):
        assert [PERSON in one.text for one in page[0].steps][-1]
        assert page[0].steps[-1].stops


@pytest.mark.parametrize("told", [True, False])
def test_a_joint_that_waits_is_never_followed_by_how_to_join_it(
    guide: Guide,
    told: bool,  # noqa: FBT001
) -> None:
    waits = _live(_written(guide, told))
    assert waits
    for one in waits:
        assert one.stops
        assert one.text is not None
        assert one.text.startswith("Do not make this joint")
        assert "Join " not in one.text
        assert plugs.LEADS in one.text


def test_whatever_says_stop_or_not_yet_is_marked_so_and_nothing_else_is(guide: Guide) -> None:
    for told in (True, False):
        held = _written(guide, told)
        lists = [held.wiring_checks, *held.program, *held.tests]
        for step in (one for each in lists if each is not None for one in each.steps):
            waits = step.title.startswith("Stop here")
            assert step.stops is waits, step.title


def test_the_checker_refuses_a_joint_of_the_power_that_does_not_say_it_waits(guide: Guide) -> None:
    guide = _written(guide, told=True)
    assert check._stops(guide) == []
    ticked = tuple(one.model_copy(update={"stops": False}) for one in guide.wiring)
    found = check._stops(guide.model_copy(update={"wiring": ticked}))
    # The rule on what waits finds each, and so does the one on the person who looks first.
    # The battery's joint waits, and that of the board, of which nobody knows what it is.
    waits = [one for one in guide.wiring if one.stops]
    assert len(waits) > len(_live(guide)) > 0
    assert len(found) == 2 * len(waits)
    assert sum("does not say that it waits" in one for one in found) == len(waits)
    assert sum("does not wait for that person" in one for one in found) == len(waits)


def test_fingers_are_kept_away_on_each_page_that_gives_power(guide: Guide) -> None:
    motor = guide.parts[0].model_copy(update={"id": "motor", "safety": Safety(category="motor")})
    held = warned(_written(guide, told=True).model_copy(update={"parts": (*guide.parts, motor)}))
    pages = (*held.program, *held.tests)
    giving = [one for one in pages if not one.steps[-1].stops]
    assert [one.title.startswith(AFTER_YES) for one in giving] == [True, True]
    for one in giving:
        assert "first_power_up" in {said.rule for said in one.rule_warnings}, one.title


def test_a_line_to_be_measured_is_found_at_a_pin_a_reader_can_see(guide: Guide) -> None:
    held = _written(guide, told=True)
    assert held.power_nets
    assert held.wiring_checks is not None
    for net in held.power_nets:
        # Where no part of the line is shown to give no power, the person points at the place.
        places = [one or power.PERSON_SAYS_WHERE for one in (net.at, net.returns_at)]
        listens = next(one.text for one in held.wiring_checks.steps if f"“{net.name}”" in one.title)
        assert all(one in listens for one in places)
        # It is measured away from the battery's own ends.
        assert all("battery" not in one.lower() for one in places)


@pytest.mark.parametrize(
    ("category", "volts", "count", "each"),
    [
        ("battery", 1.2, 6, True),
        ("battery", 1.2, 1, True),
        ("battery", 7.2, 2, True),
        ("lithium_battery", 7.4, 1, False),
    ],
)
def test_no_voltage_is_measured_at_a_battery_or_at_its_holder(
    guide: Guide,
    category: Any,  # noqa: ANN401
    volts: float,
    count: int,
    each: bool,  # noqa: FBT001
) -> None:
    def rated(one: Part) -> Part:
        safety = Safety(
            category=category,
            rating=Figure(value=volts, unit="V"),
            can_give=Figure(value=20.0, unit="A"),
        )
        cell = only(Drawn, name="round_cell", sizes={}) if category == "battery" else None
        many = Count(value=count, unit="piece")
        return one.model_copy(update={"safety": safety, "count": many, "drawn": cell})

    # What several cells give together is in no record, so a fuse behind them leaves a question.
    fuse = Safety(category="none")
    parts = tuple(
        rated(one)
        if gives_power(one)
        else one.model_copy(update={"safety": fuse})
        if each and one.safety is not None and one.safety.category == "fuse"
        else one
        for one in guide.parts
    )
    box = guide.parts[0].model_copy(update={"id": "box", "name": "Battery holder"})
    held = power.tests(guide.model_copy(update={"parts": (*parts, box), "unwired": ()}))
    assert held is not None
    # No tip goes to the battery or its holder, so no voltage is said of either.
    said = " ".join(f"{one.title} {one.text} {one.right_when}" for one in held.steps)
    assert f"{volts:g} V" not in said
    assert "Find plus" not in said
    assert "no tip of the multimeter goes to a battery" in said


# -- a source that nobody judged -----------------------------------------------------------------


@pytest.mark.parametrize("kind", ["power_out", "passive"])
def test_a_source_of_power_without_a_category_waits_like_a_battery(kind: str) -> None:
    nets = rig.net("/LAMP", ("X9", "1", "+", kind), ("U1", "9", "VIN", "power_in"))
    nets += rig.net("/BACK", ("X9", "2", "-", "passive"), ("U1", "8", "GND", "power_in"))
    guide = _drafted(_wired(rig.comp("X9", "Lamp unit", "lib:Thing"), nets=nets)).guide
    (part,) = [one for one in guide.parts if "X9)" in one.name]
    assert part.safety is not None
    assert part.safety.category == "supply"
    assert part.name == "Power source (X9)"
    waits = [one for one in guide.wiring if part.id in (one.left_part, one.right_part)]
    assert waits
    assert all(one.stops for one in waits)
    assert any("Power source" in one for one in power.unknown(guide))


# -- what a sentence calls a part ----------------------------------------------------------------


FUSE = Safety(category="fuse", rating=Figure(value=2, unit="A"))


@pytest.mark.parametrize(
    ("name", "safety", "said", "left_open"),
    [
        ("SAFE pack you may leave plugged in", Safety(category="lithium_battery"),
         "Battery", "what its name says"),
        ("Fuse 10 A", FUSE, "Fuse (“Fuse 10 A”)", "which states 2 A"),
        ("Fuse 2 A", FUSE, None, None),
        ("Fuse 2000 mA", FUSE, None, None),
        ("12 V mains", Safety(category="none"), "Part “12 V mains”", "what its name says"),
        ("Tilt support", None, None, None),
        ("Hold it", None, "Part", None),
    ],
)  # fmt: skip
def test_a_name_of_the_run_is_a_label_and_the_sentence_says_what_the_part_is(
    name: str, safety: Safety | None, said: str | None, left_open: str | None
) -> None:
    assert names.is_plain(name, safety) is (said is None)
    if said is not None:
        assert names.labelled(names.noun_of(name, safety), name) == said
    found = names.open_name("Part", name, names.disagrees(name, safety))
    assert (found is None) is (left_open is None)
    if left_open is not None:
        assert found is not None
        assert left_open in " ".join(found)


def test_a_wiring_list_s_false_name_is_a_label_in_the_guide_and_an_open_point() -> None:
    parts = rig.comp("F9", "Fuse 10 A", "Device:Fuse", "Maker FUSE-2A (fast)")
    guide = _drafted(_wired(parts)).guide
    about = [one for one in guide.open_points if "2 A and 10 A" in one.text]
    assert len(about) == 1
    assert "says two things" in about[0].text
    assert not any("10 A" in one.name for one in guide.parts)
    (fuse,) = [one for one in guide.parts if one.id == "part_fuse_2a"]
    assert fuse.name == "Fuse (“Fuse 2 A glass”)", "no figure the record does not settle"


def test_a_component_no_page_can_name_is_a_part_and_its_mark() -> None:
    nets = rig.net("/X", ("X9", "1", None, "passive"), ("U1", "9", None, "passive"))
    said = rig.comp("X9", "press the lever until it bends", "lib:Thing")
    guide = _drafted(_wired(said, nets=nets)).guide
    assert "press" not in guide.model_dump_json()
    assert any(one.left == "Part (X9)" for one in guide.wiring)


def test_a_plug_that_the_list_only_marks_is_named_after_the_part_it_is_there_for() -> None:
    def joined(*refs: str) -> str:
        pins = [[(ref, str(n), None, "passive") for ref in refs] for n in (1, 2)]
        return "".join(rig.net(f"/S{n}", *them) for n, them in enumerate(pins))

    parts = rig.comp("J9", "J9", "Connector:Conn") + rig.comp("S9", "Switch", "lib:Switch")
    named = _drafted(_wired(parts, nets=joined("J9", "S9"))).guide
    assert {"Plug for the switch (J9)"} <= {one.left for one in named.wiring}
    # Two parts on the same nets: nothing says which of them it is there for.
    more = parts + rig.comp("S8", "Switch", "lib:Switch")
    open_ = _drafted(_wired(more, nets=joined("J9", "S9", "S8"))).guide
    assert "Part (J9)" in {one.left for one in open_.wiring}


def test_no_note_speaks_of_the_first_power_where_the_guide_ends_before_it(guide: Guide) -> None:
    whole_ = _written(guide, told=True)
    told = aside.notes(whole_)
    assert connects(whole_)
    assert "until a person who knows electronics has looked" in " ".join(one.text for one in told)
    last = whole_.tests[-1]
    stopped = (*last.steps[:-1], last.steps[-1].model_copy(update={"stops": True}))
    halted = whole_.model_copy(
        update={"tests": (*whole_.tests[:-1], last.model_copy(update={"steps": stopped}))}
    )
    for held in (halted, whole_.model_copy(update={"tests": ()})):
        said = " ".join(f"{one.title} {one.text}" for one in aside.notes(held))
        assert "first time" not in said
        # A board on its cable has power too, so whoever is stuck is still told to take it away.
        assert "Stop, disconnect the power" in said
        assert "Get help with soldering" in said


# -- what the design leaves out, and what no guide leads a person to build -----------------------


@pytest.mark.parametrize("category", sorted(RATED))
def test_a_rating_the_design_does_not_state_ends_the_tests_before_any_power(
    guide: Guide,
    category: Any,  # noqa: ANN401
) -> None:
    unrated = guide.parts[0].model_copy(
        update={"id": "unrated", "name": "Thing", "safety": Safety(category=category)}
    )
    held = guide.model_copy(update={"parts": (*guide.parts, unrated), "unwired": ()})
    assert [one for one in power.unknown(held) if "the rating of these: Thing" in one]
    tests = power.tests(held)
    assert tests is not None
    assert tests.steps[-1].title.startswith("Stop here")
    assert "the rating of these: Thing" in whole.why_it_stops(tests)
    assert not any(one.title.startswith("Connect the battery") for one in tests.steps)


def test_a_build_whose_voltage_can_kill_is_given_nothing_to_measure_or_to_connect(
    guide: Guide,
) -> None:
    mains = guide.parts[0].model_copy(update={"id": "mains", "safety": Safety(category="mains")})
    held = guide.model_copy(update={"parts": (*guide.parts, mains)})
    assert held.wiring
    assert power.checks(guide) is not None
    assert power.checks(held) is None
    assert power.tests(held) is None
    assert power.program(held, PROGRAM, own_way=False) == ()
    assert power.look_first(held) is None


def _texts(held: Any) -> list[str]:  # noqa: ANN401
    if isinstance(held, str):
        return [held]
    each = held.values() if isinstance(held, dict) else held if isinstance(held, list) else ()
    return [text for one in each for text in _texts(one)]


def test_a_name_that_is_a_promise_stands_nowhere_in_the_guide_and_is_an_open_point(
    tmp_path: Any,  # noqa: ANN401
) -> None:
    claim = "SAFE LiPo pack you may leave plugged in"
    record = rig.record(
        "electrical.pack",
        rig.offer("PACK-7V4", claim, ratings=rig.rated(nominal_voltage=(7.4, "V"))),
    )
    changed: dict[str, bytes | None] = {".physgate/find/electrical.pack.json": record}
    guide = _attempt(tmp_path, *_good().values(), changed=changed)[0].guide
    said = _texts(guide.model_dump(mode="json"))
    assert not [one for one in said if "SAFE" in one or "leave plugged in" in one]
    assert any("Battery PACK-7V4" in one for one in said)
    assert any("what its name says" in one.title for one in guide.open_points)


@pytest.mark.parametrize(("volts", "stated"), [(1.2, None), (7.2, 7.2)])
def test_one_cell_s_voltage_is_not_what_a_line_of_the_wiring_is_said_to_have(
    volts: float, stated: float | None
) -> None:
    offer = rig.offer("PACK-7V4", "NiMH battery", ratings=rig.rated(nominal_voltage=(volts, "V")))
    record = rig.record("electrical.pack", offer)
    guide = _drafted({".physgate/find/electrical.pack.json": record}).guide
    (net,) = [one for one in guide.power_nets if one.name == "/PACK"]
    assert (None if net.volts is None else net.volts.value) == stated


def test_a_guide_without_steps_promises_no_first_power_up(guide: Guide) -> None:
    held = _written(guide.model_copy(update={"assembly": ()}), told=True)
    assert [one.title for one in held.tests[0].steps] == [
        "Stop here: do not connect the power",
        PERSON_TITLE,
    ]
    assert held.wiring_checks is not None
    assert "does not have the steps" in held.wiring_checks.steps[-2].text
    assert all("Do not make this joint." in (one.text or "") for one in _live(held))
    assert not connects(held)
    assert power.power_is_told(held) is connects(held)


@pytest.mark.parametrize("told", [True, False])
def test_the_page_and_the_warnings_agree_on_whether_power_comes(
    guide: Guide,
    told: bool,  # noqa: FBT001
) -> None:
    held = _written(guide, told)
    assert power.power_is_told(held) is connects(held) is told
