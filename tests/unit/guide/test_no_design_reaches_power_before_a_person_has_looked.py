"""Whatever a design calls its battery, no page of its guide gives power before a person has looked.

Twice the rules learned to know more batteries, and twice somebody found one that they did not
know: a power module, a portable supply, an "UPS board" drawn as a plug. So the stop does not hang
on knowing one. That is held here as a property of many made-up designs and answers, and not of a
few examples. The words that give power are read here once more by this file's own list, so that
neither the writer nor the checker is asked whether they are right.
"""

from __future__ import annotations

import random
import re
from collections.abc import Callable, Iterator, Mapping
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import guide_writer_rig as rig
import pytest
import whole_run_rig as whole
from guide_writer_rig import only
from scripted_session import Say
from test_a_whole_guide_is_written_in_sections_and_placed_in_one_move import _attempt, _good
from test_the_design_says_which_screw_holds_what_and_an_ai_only_when import _part
from test_the_robot_s_battery_plug_is_asked_about_and_measured_first import (
    FUSE,
    GIVES,
    PACK,
    PLUG,
    STRONG,
    _netlist,
)
from test_the_robot_s_battery_plug_is_asked_about_and_measured_first import _guide as _strong
from test_what_code_alone_can_say_of_a_run_makes_most_of_its_guide import _drafted

from physgate.build.guide import looked, power, source, stops
from physgate.build.guide.cutting import with_cells_out
from physgate.build.guide.schema import (
    AssemblyStep,
    BatteryPlug,
    DoList,
    Drawn,
    Figure,
    Guide,
    Part,
    Safety,
    ShownPart,
    ShownSupply,
    Volts,
)
from physgate.build.guide.warnings import warned
from physgate.build.guide.writer.attempt import PROGRAM, GuideRefusedError, finished_by_code
from physgate.build.guide.writer.draft import Draft
from physgate.build.guide.writer.joints import Held
from physgate.build.guide.writer.sections import Building

#: How many turns the designs are tried in, and how many in each.
PARTS, EACH = 6, 30
#: What the checker calls each page.
SAID = {"program": "pages of the program", "tests": "tests"}
#: What a part that takes power, or breaks its line, was judged to be.
TAKES = ("fuse", "motor", "polarised_capacitor")

#: What the stop has to say, by this file's own copy of it.
TITLE = "Stop here: a person who knows electronics looks first"
FIVE = (
    "no battery, no other supply, no USB cable, and no program",
    "where the power comes from",
    "the plug of that source",
    "which side of it is plus and which is minus",
    "the fuse",
    "the check that no two lines are shorted",
    "has said yes",
)
AFTER = "After that person has said yes: "
#: What the look at the parts has to ask for, by this file's own copy of it.
LOOKS_FOR = (
    "Make no joint yet", "touch nothing with the tips of a multimeter",
    "a person who knows electronics", "the same person who looks again before the first power",
    "holds or gives power of its own", "is not sure of", "is joined to nothing",
)  # fmt: skip
#: What gives power, by this file's own words: a cable, a plug, a joint of the source, a switch.
GIVES_POWER = re.compile(
    r"\bUSB cable\b.*\bPress\b|^Connect the board\b|\bConnect the board to\b|\bpush the plug\b"
    r"|\bmake the joints of picture|\bput the cells into\b|\bswitch it on\b"
    r"|^Connect the (?:battery|power), last",
)


def _lists(guide: Guide) -> Iterator[tuple[DoList, ...]]:
    yield () if guide.wiring_checks is None else (guide.wiring_checks,)
    yield guide.program
    yield guide.tests


def _live(guide: Guide) -> set[str]:
    kinds = ("battery", "lithium_battery", "supply")
    return {one.id for one in guide.parts if one.safety and one.safety.category in kinds}


def _reached(guide: Guide) -> list[str]:
    """What gives power on a page of ``guide`` before that page has stopped for the person."""
    found: list[str] = []
    live = _live(guide)
    for page in _lists(guide):
        stopped = False
        for held in page:
            for step in held.steps:
                if step.stops and all(one in step.text for one in FIVE):
                    stopped = True
                    continue
                shows = any(
                    (isinstance(one, ShownSupply) and one.supply == "micro_usb_cable")
                    or (isinstance(one, ShownPart) and one.part in live)
                    for one in step.shows
                )
                gives = GIVES_POWER.search(step.text) or GIVES_POWER.search(step.title)
                if not stopped and not step.stops and (gives or shows):
                    found.append(f"{held.id}: {step.title}")
                if stopped and not held.title.startswith(AFTER):
                    found.append(f"{held.id} goes on behind the stop and does not say so")
        if page and not stopped:
            found.append(f"{page[0].id} never stops for the person")
    for line in guide.assembly:
        found += [text for text in line.text if GIVES_POWER.search(text)]
    return found


def _unseen(guide: Guide) -> list[str]:
    """What of ``guide`` is joined or measured before a person has looked at its parts."""
    first = guide.wiring_first
    if (
        first is None
        or not first.steps[-1].stops
        or not all(said in first.steps[-1].text for said in LOOKS_FOR)
    ):
        return ["nobody looks at the parts before the first joint"]
    found = [f"{one.title} is a thing to do that goes on" for one in first.steps if one.shows]
    listed = " ".join(line for one in first.steps for line in (one.text, *one.items))
    takes = {one.id for one in guide.parts if one.safety and one.safety.category in TAKES}
    maybe: set[str] = set()
    for step in guide.wiring:
        for name, part in ((step.left, step.left_part), (step.right, step.right_part)):
            if name == "The shared joints":
                continue
            if name not in listed:
                found.append(f"{name} is in no list for that person")
            known = {one.id for one in guide.parts if one.drawn is not None}
            if part not in takes and part not in known:
                maybe.add(name)
                if not step.stops or source.PERSON_AT_JOINT not in (step.text or ""):
                    found.append(f"{name} is joined before that person has looked again")
    for one in () if guide.wiring_checks is None else guide.wiring_checks.steps:
        # The robot's own plug is asked about by itself, and waits for that answer too.
        waits = one.stops or one.text.startswith("Do this check once") or "robot's own" in one.text
        tips = re.findall(r"(?:Hold one tip on|and the other on) ([^.]*)", one.text)
        near = [tip for tip in tips for name in maybe if name.casefold() in tip.casefold()]
        if near and not waits:
            found.append(f"a tip of the meter goes to {near[0]}")
    for early in guide.assembly:
        joins = re.search(r"\bpictures? \d", " ".join(early.text))
        if joins and not any("looks at every part of the wiring" in said for said in early.before):
            found.append(f"{early.title} joins wires before that person has looked")
    return found


def _stop_points(guide: Guide) -> int:
    return sum(
        one.title == TITLE and all(said in one.text for said in FIVE) for one in guide.open_points
    )


# -- made-up designs -----------------------------------------------------------------------------

_WORDS = (
    "UPS", "power", "module", "portable", "supply", "energy", "brick", "board", "unit", "station",
    "pack", "accu", "Akku", "Zelle", "source", "box", "7.4 V", "5 V", "12 V", "2S", "18650", "USB",
    "charger", "hat", "for Raspberry Pi", "sensor", "adapter", "bank", "LiFePO4", "NiMH",
    "regulator", "converter", "Turnigy", "XT60", "XT30", "Deans", "plug", "lead",
    "AMASS XT60-F plug", "backup", "wall charger", "port of a computer", "stick", "cell",
    "motor", "fuse", "resistor", "cable",
)  # fmt: skip
#: Names of a second thing, that no word of the program is about.
_MORE = (
    "PiSugar 3", "X728", "PowerCore", "shield", "BEC", "Solar panel", "nano-tech 2200", "tile",
    "Juice4halt", "stack", "crank", "receiver",
)  # fmt: skip
_SYMBOLS = (
    "Connector:Conn_01x02", "Device:Battery", "lib:Thing", "Connector_Generic:Conn_01x02",
    "Module:Board", "Device:R", "Regulator:Buck", "Switch:SW",
)  # fmt: skip
_POLES = (
    ("+", "-"), ("VBAT", "GND"), ("BAT", "0V"), (None, None), ("OUT+", "OUT-"), ("VOUT", "GND"),
    ("1", "2"), ("RED", "BLACK"), ("-", "+"), ("B+", "B-"),
)  # fmt: skip
_KINDS = ("passive", "power_out", "output", "unspecified", "bidirectional", "power_in")
_PLUGS = ("XT60-M", "XT60-F", "XT30U-F", "EC3", None)


def _with_another(luck: random.Random, said: str) -> tuple[str, str]:
    """``said`` with one thing more on two of its lines, called anything and with any poles."""
    name = " ".join(luck.sample((*_WORDS, *_MORE), luck.randint(1, 3)))
    symbol, (plus, minus), kind = luck.choice(_SYMBOLS), luck.choice(_POLES), luck.choice(_KINDS)
    said = said.replace("  )\n  (nets\n", rig.comp("J9", name, symbol) + "  )\n  (nets\n")
    back = '(name "GND")' if '(name "GND")' in said else '(name "/MINUS")'
    ends = ((luck.choice(('(name "/PACK")', '(name "+5V")')), "1", plus), (back, "2", minus))
    for at, pin, label in ends:
        assert said.count(at) == 1
        called = "" if label is None else f'(pinfunction "{label}") '
        node = f'(node (ref "J9") (pin "{pin}") {called}(pintype "{kind}"))'
        said = said.replace(at, f"{at}\n      {node}")
    return said, f"{name} | {symbol} | {plus},{minus} | {kind}"


def _design(luck: random.Random) -> tuple[dict[str, bytes | None], str]:
    """The lamp with a source, a plug, a fuse and a switch that are called anything at all."""
    name = " ".join(luck.sample(_WORDS, luck.randint(1, 4)))
    value = luck.choice(("pack", name, " ".join(luck.sample(_WORDS, 2)), "BT1"))
    symbol, (plus, minus), kind = luck.choice(_SYMBOLS), luck.choice(_POLES), luck.choice(_KINDS)
    number = luck.choice(_PLUGS)
    said = _netlist(number, luck.choice(("XT60", "XT30", "JST lead", "socket"))).decode()
    numbered = luck.random() < 0.7  # noqa: PLR2004
    old = rig.comp("BT1", "pack", "Device:Battery", "PACK-7V4")
    assert old in said
    said = said.replace(old, rig.comp("BT1", value, symbol, "PACK-7V4" if numbered else None))
    for sign, new in (("+", plus), ("-", minus)):
        label = f'(pinfunction "{sign}") (pintype "passive")'
        assert said.count(label) == 1
        called = "" if new is None else f'(pinfunction "\0{new}") '
        said = said.replace(label, f'{called}(pintype "{kind}")')
    said = said.replace("\0", "")
    if luck.random() < 0.3:  # noqa: PLR2004
        said = said.replace('(name "GND")', '(name "/MINUS")')
    if luck.random() < 0.3:  # noqa: PLR2004
        said = said.replace("Device:Fuse", "lib:Part").replace('"2 A"', '"thing"')
    if luck.random() < 0.3:  # noqa: PLR2004
        said = said.replace('(pintype "power_in")', '(pintype "passive")')
    if luck.random() < 0.3:  # noqa: PLR2004
        extra = rig.comp("SW1", luck.choice(("toggle", "relay", "gate")), "Switch:SW")
        said = said.replace("  )\n  (nets\n", extra + "  )\n  (nets\n")
        at = '(name "+5V")'
        said = said.replace(at, f'{at}\n      (node (ref "SW1") (pin "1") (pintype "passive"))')
        said = said[: -len("  ))\n")] + rig.net(
            "/OUT", ("SW1", "2", None, "passive"), ("U1", "9", luck.choice(("IN", None)), "passive")
        ) + "  ))\n"  # fmt: skip
    another = "none"
    if luck.random() < 0.6:  # noqa: PLR2004
        said, another = _with_another(luck, said)
    ratings = luck.choice(
        (GIVES, {"mass": (90, "g")}, {"output_voltage": (5.0, "V")}, {"capacity": (2200, "mA*h")})
    )
    changed: dict[str, bytes | None] = {
        rig.NETLIST: said.encode(),
        PACK: rig.record(
            "electrical.pack", rig.offer("PACK-7V4", name, ratings=rig.rated(**ratings))
        ),
        FUSE: rig.record(
            "electrical.fuse", rig.offer("FUSE-2A", "Fuse 2 A", ratings=rig.rated(**STRONG))
        ),
    }
    if luck.random() < 0.5:  # noqa: PLR2004
        changed[PLUG] = rig.record(
            "electrical.plug", rig.offer("XT60-M", "XT60 connector", maker="AMASS")
        )
    if luck.random() < 0.2:  # noqa: PLR2004
        del changed[PACK]
        changed[PACK] = None
    return changed, f"{name} | {value} | {symbol} | {plus},{minus} | {kind} | {number} || {another}"


def _answers(luck: random.Random, changed: Mapping[str, bytes | None]) -> list[Any]:
    """Answers that may call the source anything, and give it no place, a wrong one, or none."""
    places = whole.places()
    if changed[PACK] is None:
        places["bought"] = [one for one in places["bought"] if one["part"] != "PACK-7V4"]
    if PLUG in changed:
        places["bought"].append({"id": "half", "part": "XT60-M"})
    harmless = {
        "name": luck.choice(("Foam block", "Bracket", "Sensor board", "Plate")),
        "role": luck.choice(("bought", "fastener")), "category": "none", "drawing": "plain_block",
        "sizes": {one: whole.constant(name) for one, name in (
            ("width", "W"), ("length", "L"), ("height", "H"),
        )},
    }  # fmt: skip
    lie = luck.random()
    for one in places["bought"]:
        if one["part"] == "PACK-7V4" and lie < 0.3:  # noqa: PLR2004
            # The source itself is called something harmless, with a size and a picture.
            one["part"] = harmless
    if 0.3 <= lie < 0.6:  # noqa: PLR2004
        places["bought"].append({"id": "extra", "part": harmless})
    return [Say(answer=places), *list(_good().values())[1:]]


def _wrote(where: Path, seed: int) -> tuple[Guide | None, str]:
    luck = random.Random(seed)
    changed, said = _design(luck)
    first, *rest = _answers(luck, changed)
    # An answer that is refused is given again as often as it is asked for: the best of it stands.
    for tries in (1, 3):
        try:
            held = where / str(tries)
            held.mkdir(parents=True)
            script = (*[first] * tries, *rest)
            return _attempt(held, *script, changed=changed)[0].guide, said
        except AssertionError as exc:
            assert "nothing answers" in str(exc)
        except GuideRefusedError:
            # No guide at all leads nobody anywhere.
            break
    return None, said


@pytest.fixture(name="silent")
def _silent(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every finer question silent, as if each had an answer: only the fixed stop is left."""
    monkeypatch.setattr(stops, "asked", lambda _guide: ())
    monkeypatch.setattr(power, "unknown", lambda _guide: ())


def _pages(guide: Guide) -> Guide:
    """``guide`` with its wiring, its program and its tests written anew by code."""
    guide = power.with_wiring(guide)
    program = power.program(guide, PROGRAM, own_way=False)
    guide = finished_by_code(guide.model_copy(update={"program": program}))
    return with_cells_out(warned(guide))


@pytest.mark.parametrize("part", range(PARTS))
def test_no_made_up_design_and_no_answer_reaches_power_before_the_stop(
    tmp_path: Path, part: int
) -> None:
    whole_guides = seconds = 0
    for seed in range(part * EACH, (part + 1) * EACH):
        guide, said = _wrote(tmp_path / str(seed), seed)
        if guide is None:
            continue
        whole_guides += 1
        seconds += any("(J9)" in f"{one.left} {one.right}" for one in guide.wiring)
        assert _stop_points(guide) == 1, (seed, said)
        assert _reached(guide) == [], (seed, said)
        assert _unseen(guide) == [], (seed, said)
        assert looked.lacks_look(guide) == [], (seed, said)
    assert whole_guides >= EACH * 3 // 4
    assert seconds >= EACH // 3, "too few designs with a second thing on the lines"


@pytest.mark.usefixtures("silent")
@pytest.mark.parametrize("part", range(PARTS))
def test_the_stop_stands_though_every_finer_question_is_silent(part: int) -> None:
    """The pages behind it are there then, so that there is something to reach."""
    behind = 0
    first = only(AssemblyStep, id="step_1", title="Lay it down", stops=False, text=("Lay it.",))
    for seed in range(part * EACH, (part + 1) * EACH):
        changed, said = _design(random.Random(seed))
        guide = _drafted(changed).guide
        assert _stop_points(guide) == 1, (seed, said)
        step = first.model_copy(
            update={"before": (), "remarks": (), "arrivals": (), "moves": (), "aside": (),
                    "right_when": "It lies.", "tools": (), "link": None, "unshown": ()}
        )  # fmt: skip
        guide = _pages(guide.model_copy(update={"assembly": (step,), "unplaced": ()}))
        assert guide.program[-1].title.startswith(AFTER), (seed, said)
        # Where nothing is known to give power, the stop is the whole page of the tests.
        assert guide.tests[-1].title.startswith(AFTER) or len(guide.tests) == 1, (seed, said)
        behind += any(one.title.startswith("Connect the") for one in guide.tests[-1].steps)
        assert _reached(guide) == [], (seed, said)
        assert _unseen(guide) == [], (seed, said)
        assert looked.lacks_look(guide) == [], (seed, said)
        # Whatever is called the source, its own joints wait for that person.
        mine = [one for one in guide.wiring if "BT1)" in f"{one.left} {one.right}"]
        if not _is_usb(guide):
            assert mine, (seed, said)
        for one in mine if _may_give(guide) else ():
            assert one.stops, (seed, said)
            assert source.PERSON_AT_JOINT in (one.text or ""), (seed, said)
    assert behind >= EACH // 3


def _is_usb(guide: Guide) -> bool:
    return any(map(source.is_usb, guide.parts))


def _may_give(guide: Guide) -> bool:
    """Whether BT1 was not judged to be something that takes power, such as a motor or a fuse."""
    names = {one.name for one in guide.parts if one.safety and one.safety.category in TAKES}
    return not any(name in names or name.startswith(tuple(names)) for name in _names_of(guide))


def _names_of(guide: Guide) -> list[str]:
    sides = [side for one in guide.wiring for side in (one.left, one.right)]
    return [one for one in sides if "BT1)" in one]


# -- the checker finds it by itself --------------------------------------------------------------


def _told(tmp_path: Path) -> Guide:
    """A lamp of which nothing is left to ask: its pages lead to the first power."""
    guide = _pages(whole.settled(_strong(tmp_path)))
    assert len(guide.program) == 2  # noqa: PLR2004
    assert len(guide.tests) == 2  # noqa: PLR2004
    assert looked.lacks_look(guide) == []
    return guide


def _waiting(tmp_path: Path) -> Guide:
    """One that has questions of its own as well, so that no page leads to any power."""
    guide = _pages(_strong(tmp_path, "XT60-F"))
    assert len(guide.program) == len(guide.tests) == 1
    assert looked.lacks_look(guide) == []
    return guide


def _changed(held: DoList, at: int, **more: object) -> DoList:
    steps = list(held.steps)
    steps[at] = steps[at].model_copy(update=more)
    return held.model_copy(update={"steps": tuple(steps)})


@pytest.mark.parametrize("make", [_told, _waiting])
def test_the_stop_is_missed_wherever_it_is_taken_out_or_softened(
    tmp_path: Path, make: Callable[[Path], Guide]
) -> None:
    guide = make(tmp_path)
    point = next(one for one in guide.open_points if one.title == TITLE)
    rest = tuple(one for one in guide.open_points if one != point)
    soft = {"text": point.text.replace("the fuse, and ", "")}
    for points in (rest, (point.model_copy(update=soft), *rest), (*rest, point)):
        found = looked.lacks_look(guide.model_copy(update={"open_points": points}))
        assert found == [
            "the first open point does not say that a person who knows electronics looks"
        ]
    assert guide.wiring_checks is not None
    changes: list[dict[str, object]] = [
        {"stops": False}, {"text": "Go on."}, {"text": source.PERSON[:-1]},
    ]  # fmt: skip
    for change in changes:
        checks = _changed(guide.wiring_checks, -1, **change)
        found = looked.lacks_look(guide.model_copy(update={"wiring_checks": checks}))
        assert found == ["the checks of the wiring do not end with the stop for that person"]
        for name in ("program", "tests"):
            first, *more = getattr(guide, name)
            pages = (_changed(first, -1, **change), *more)
            found = looked.lacks_look(guide.model_copy(update={name: pages}))
            assert f"the {SAID[name]} do not stop for a person who knows electronics" in found
    none = guide.model_copy(update={"wiring_checks": None})
    assert "do not end with the stop" in " ".join(looked.lacks_look(none))
    mine = [one for one in guide.wiring if source.PERSON_AT_JOINT in (one.text or "")]
    assert mine
    for joint in mine:
        for more in ({"stops": False}, {"text": "Join them."}):
            wiring = tuple(
                one.model_copy(update=more) if one == joint else one for one in guide.wiring
            )
            found = looked.lacks_look(guide.model_copy(update={"wiring": wiring}))
            assert found == [
                f"the wiring step {joint.id} joins a source, and does not wait for that person"
            ]


def test_what_comes_after_the_stop_says_so_and_stands_behind_it(tmp_path: Path) -> None:
    guide = _told(tmp_path)
    for name in ("program", "tests"):
        stop, after = getattr(guide, name)
        turned = looked.lacks_look(guide.model_copy(update={name: (after, stop)}))
        assert f"the list {after.id} comes before the stop that it says it follows" in turned
        alone = looked.lacks_look(guide.model_copy(update={name: (after,)}))
        assert f"the {SAID[name]} do not stop for a person who knows electronics" in alone
        for change in ({"title": "Next"}, {"intro": None}):
            plain = after.model_copy(update=change)
            found = looked.lacks_look(guide.model_copy(update={name: (stop, plain)}))
            assert f"the list {after.id} follows the stop, and does not say so at its head" in found
        joined = stop.model_copy(update={"steps": (*stop.steps, *after.steps)})
        found = looked.lacks_look(guide.model_copy(update={name: (joined,)}))
        assert f"the list {stop.id} goes on behind its stop" in found
        early = stop.model_copy(update={"steps": (*after.steps, *stop.steps)})
        found = looked.lacks_look(guide.model_copy(update={name: (early,)}))
        assert any("gives power before a person has looked" in one for one in found)


@pytest.mark.usefixtures("silent")
def test_a_writer_that_believes_there_is_no_battery_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The checker does not ask the writer's own rule."""
    guide = _told(tmp_path)
    for module in (source, power):
        monkeypatch.setattr(module, "needs_person", lambda _guide: False)
    points = tuple(one for one in guide.open_points if one.title != TITLE)
    guide = _pages(guide.model_copy(update={"open_points": points}))
    assert _reached(guide), "such a writer leads to power"
    found = " | ".join(looked.lacks_look(guide))
    for part in ("the first open point does not say",
                 "checks of the wiring do not end", "joins a source",
                 "the pages of the program do not stop", "the tests do not stop"):  # fmt: skip
        assert part in found
    # Even a guide in which nothing at all was judged to give power.
    none = tuple(
        one.model_copy(update={"safety": only(Safety, category="none", rating=None)})
        for one in guide.parts
    )
    assert "the tests do not stop" in " | ".join(
        looked.lacks_look(guide.model_copy(update={"parts": none, "battery_plug": None}))
    )


def test_the_stop_is_whole_however_much_there_is_to_ask(tmp_path: Path) -> None:
    """A step holds so many letters, and what stands behind them is lost."""
    guide = _waiting(tmp_path)
    fuse = next(one for one in guide.parts if one.safety and one.safety.category == "fuse")
    unrated = only(Safety, category="fuse", rating=None, breaks=None)
    many = tuple(
        fuse.model_copy(update={"id": f"f{n}", "name": f"Fuse of the lamp {n} {'x' * 90}",
                                "safety": unrated})
        for n in range(12)
    )  # fmt: skip
    full = _pages(guide.model_copy(update={"parts": (*guide.parts, *many)}))
    asks, look = full.tests[-1].steps[-2:]
    assert len(asks.text) == 1200  # noqa: PLR2004
    assert look.text == source.PERSON
    assert full.program[-1].steps[-1].text == source.PERSON
    assert looked.lacks_look(full) == []


def test_the_stop_stays_the_first_open_point_whatever_the_joints_leave_open(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """What a table of joints leaves open comes to the points later, and may be a lot."""
    guide = _waiting(tmp_path)
    building = object.__new__(Building)
    building.draft = Draft(guide, {})
    more = tuple((f"No sleeve {n}", "The design lists none.", "a.step") for n in range(120))
    building.held = Held(open=more)
    ordered: Any = SimpleNamespace(told={}, given=SimpleNamespace(front=None))
    monkeypatch.setattr(building, "settled", set)
    built = building.built(ordered, guide.assembly)
    assert built.open_points[0].title == TITLE
    assert built.open_points[1].title == "No sleeve 0"
    assert len(built.open_points) == 100  # noqa: PLR2004
    assert looked.lacks_look(built) == []


# -- the one exception ---------------------------------------------------------------------------


def _by_usb(name: str, volts: float = 5.0) -> Guide:
    """The lamp fed by something with that name, and nothing left open in its records."""
    said = rig.LAMP.replace(
        rig.comp("BT1", "pack", "Device:Battery", "PACK-7V4"), rig.comp("BT1", name, "lib:Thing")
    )
    guide = _drafted({rig.NETLIST: said.encode(), PACK: None}).guide
    nets = tuple(
        one.model_copy(update={"volts": Volts(value=volts, unit="V")}) for one in guide.power_nets
    )

    def rated(part: Part) -> Part:
        if part.safety is None or part.safety.category != "supply":
            return part
        safety = part.safety.model_copy(update={"rating": Figure(value=volts, unit="V")})
        return part.model_copy(update={"safety": safety})

    # Its small parts and its board by their own pictures, and nothing to buy that is no part.
    harmless = only(Safety, category="none", rating=None)
    board = _part("board", "bought", "arduino_micro").model_copy(update={"safety": harmless})
    drawn = {"screw": "screw_socket", "fuse": "cartridge_fuse", "cap": "capacitor"}
    parts = [
        next(
            (
                one.model_copy(update={"drawn": only(Drawn, name=picture)})
                for word, picture in drawn.items()
                if word in one.id
            ),
            rated(one),
        )
        for one in guide.parts
    ]
    wiring = [
        one.model_copy(update={"left_part": "board"}) if "(U1)" in one.left else one
        for one in guide.wiring
    ]
    return guide.model_copy(
        update={
            "tied_by_number": tuple(one.left for one in wiring),
            "open_points": (), "unplaced": (), "unwired": (), "unmeasured": (),
            "wiring_note": None, "battery_plug": None, "power_nets": nets,
            "parts": (*parts, board), "wiring": tuple(wiring),
            "shopping": tuple(one for one in guide.shopping if one.lab or one.gives),
        }
    )  # fmt: skip


def _both(guide: Guide) -> tuple[bool, bool]:
    """Whether the stop is asked for: by the writer, and by the checker's own reading."""
    return source.needs_person(guide), looked.needs_look(guide)


@pytest.mark.parametrize(
    "name", ["USB wall charger", "USB wall charger, 5 V", "USB port of a computer"]
)
def test_a_design_on_usb_alone_has_no_such_stop(name: str) -> None:
    guide = _by_usb(name)
    assert [one.name for one in guide.parts if source.is_usb(one)] == [
        "USB port of a computer (BT1)" if "computer" in name else "USB wall charger (BT1)"
    ]
    assert _both(guide) == (False, False)
    pages = _pages(guide)
    assert looked.lacks_look(pages) == []
    steps = [one for page in _lists(pages) for held in page for one in held.steps]
    assert not any(TITLE in one.title for one in steps)


@pytest.mark.parametrize(
    "name",
    [
        "USB charger", "USB power bank", "USB wall charger with battery", "Wall charger",
        "USB wall charger module", "USB-C wall charger", "USB port", "USB port of a power bank",
        "UPS board with USB", "usb hub", "Portable USB wall charger", "USB cable",
        "USB wall charger or LiPo",
    ],
)  # fmt: skip
def test_what_is_only_like_usb_has_the_stop(name: str) -> None:
    assert _both(_by_usb(name)) == (True, True)


def test_a_design_on_usb_has_the_stop_as_soon_as_anything_of_it_is_open() -> None:
    guide = _by_usb("USB wall charger")
    assert _both(guide) == (False, False)
    pack = _drafted().guide
    battery = next(one for one in pack.parts if one.safety and "bat" in one.safety.category)
    row = next(one for one in pack.shopping if any(g.part == battery.id for g in one.gives))
    alone = row.model_copy(update={"gives": ()})
    nobody = guide.parts[0].model_copy(update={"id": "thing", "safety": None})
    high = guide.power_nets[0].model_copy(update={"volts": Volts(value=7.4, unit="V")})
    left = tuple(one for one in guide.wiring if "BT1)" not in f"{one.left} {one.right}")
    for change in (
        {"parts": (*guide.parts, battery)}, {"parts": (*guide.parts, nobody)},
        {"shopping": (*guide.shopping, alone)}, {"open_points": (pack.open_points[-1],)},
        {"unwired": (guide.parts[0].id,)}, {"unmeasured": ("a line",)}, {"power_nets": ()},
        {"power_nets": (high,)}, {"wiring_note": "It leaves something out."}, {"wiring": left},
        {"battery_plug": BatteryPlug(name=None)},
    ):  # fmt: skip
        assert _both(guide.model_copy(update=change)) == (True, True), list(change)
    high_ = _by_usb("USB wall charger", 9.0)
    assert _both(high_) == (True, True)
    # Its own rating alone gives the lie to it, whatever the lines are said to have.
    assert _both(high_.model_copy(update={"power_nets": guide.power_nets})) == (True, True)


def test_a_guide_with_nothing_of_electrics_has_no_such_stop() -> None:
    parts = (
        _part("lid", "made").model_copy(update={"safety": Safety(category="none")}),
        _part("plate", "made").model_copy(update={"safety": Safety(category="cut_metal")}),
    )
    bare = _by_usb("USB wall charger").model_copy(
        update={"parts": parts, "wiring": (), "rails": (), "power_nets": (), "shopping": (),
                "wiring_checks": None}
    )  # fmt: skip
    assert _both(bare) == (False, False)
    # A part that nobody judged may be a battery.
    nobody = parts[0].model_copy(update={"id": "thing", "safety": None})
    assert _both(bare.model_copy(update={"parts": (*parts, nobody)})) == (True, True)
