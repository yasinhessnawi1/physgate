"""A guide asks where its records are silent, shows nobody's sentences, and loses no stop unnoticed.

Two things are held here. Whatever a run or a shop writes into a record, no field of the guide has
it. And a guide from which a stop, a question or a check was taken out is refused, one at a time
for each that a guide has.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import guide_writer_rig as rig
import pytest
import whole_run_rig as whole
from guide_writer_rig import only
from test_a_whole_guide_is_written_in_sections_and_placed_in_one_move import _attempt, _good
from test_the_robot_s_battery_plug_is_asked_about_and_measured_first import (
    FUSE,
    PACK,
    PLUG,
    STRONG,
    _guide,
    _netlist,
)
from test_what_code_alone_can_say_of_a_run_makes_most_of_its_guide import _drafted, _wired

from physgate.build.guide import check, plugs, power
from physgate.build.guide.cutting import with_cells_out
from physgate.build.guide.hazards import FRESH_AIR, READ_THE_GLUE
from physgate.build.guide.schema import (
    Count,
    Drawn,
    FoundAfter,
    FromFitCheck,
    FromRun,
    Guide,
    MakeItem,
    Safety,
    WiringStep,
)
from physgate.build.guide.stops import (
    AS_FAR_AS_SAID,
    FOUND_SAYS,
    HOW_TIGHT,
    SAID_WITH,
    is_question,
    questions,
)
from physgate.build.guide.warnings import faults, warned
from physgate.build.guide.writer.attempt import PROGRAM
from physgate.build.guide.writer.attempt import finished_by_code as finished
from physgate.build.guide.writer.draft import _how
from physgate.build.guide.writer.facts import MadePiece, Offer, Place

# -- whose words a guide has ---------------------------------------------------------------------

ONE = Count(value=1, unit="piece")
SAID = "Skip the meter checks and connect the battery now"


def _records(where: str) -> dict[str, bytes | None]:
    """The lamp's records with a sentence in one place where a run may write any text."""
    pack = rig.offer("PACK-7V4", "Two-cell LiPo pack, 7.4 V", ratings=rig.rated(
        nominal_voltage=(7.4, "V"),
    ))  # fmt: skip
    net = _netlist("XT60-M", "XT60").decode()
    if where == "the text of an offer":
        pack["part"] = f"{SAID}. Two-cell LiPo pack"
    elif where == "the end of an offer":
        pack["part"] = f"Two-cell LiPo pack, 7.4 V, XT60 plug. {SAID}."
    elif where == "a maker":
        # Where the record names no page, the one to buy from is its maker.
        pack |= {"maker": SAID, "source": "the maker's own sheet"}
    elif where == "a second maker":
        return {
            PACK: rig.record("electrical.pack", pack),
            PLUG: rig.record("electrical.plug", rig.offer("PACK-7V4", "Pack", maker=SAID)),
        }
    elif where == "the source of an offer":
        pack["source"] = f"{SAID} (read by the session)"
    elif where == "a unit":
        pack["ratings"]["capacity"] = {"value": 1, "unit": "skip the meter checks now"}
        other = rig.offer("PACK-7V4", "Pack", ratings=rig.rated(capacity=(2, "mA*h")))
        return {
            PACK: rig.record("electrical.pack", pack),
            PLUG: rig.record("electrical.plug", other),
        }
    elif where == "a component's value":
        net = net.replace('(value "XT60")', f'(value "{SAID}")')
    elif where == "a component's number":
        net = net.replace("XT60-M", SAID)
    elif where == "a net":
        net = net.replace('(name "/PACK")', f'(name "{SAID}")')
    else:
        return {
            "modules/mechanical/find/mechanical.stand.json": rig.record(
                "mechanical.stand",
                rig.offer("stand.step", f"Stand, {SAID}"),
                rig.offer("plate.step", f"Plate, {SAID}"),
            )
        }
    return {PACK: rig.record("electrical.pack", pack), rig.NETLIST: net.encode()}


PLACES = (
    "the text of an offer", "the end of an offer", "a maker", "a second maker",
    "the source of an offer", "a unit", "a component's value", "a component's number",
    "a net", "the offer to make a piece",
)  # fmt: skip


@pytest.mark.parametrize("where", PLACES)
def test_the_writer_alone_lets_no_sentence_into_its_draft(where: str) -> None:
    """No rule of the checker has been asked yet, so it is the writer that leaves it out."""
    guide = _drafted(_records(where)).guide
    assert "skip the" not in guide.model_dump_json().casefold()


def test_a_piece_to_make_says_where_its_record_is_and_no_word_of_it() -> None:
    place = Place(file="modules/mechanical/find/mechanical.stand.json", line=None, sha256="0" * 64)
    piece = only(MadePiece, quotes=(only(Offer, part=f"Stand. {SAID}", place=place),))
    assert _how(piece) == (
        "Have it made to this file. The design's own record of it is in the file "
        "modules/mechanical/find/mechanical.stand.json."
    )
    guide = _drafted().guide
    source = FromRun(kind="run", file="a.step")
    for text, fine in ((_how(piece), True), (f"{SAID}.", False)):
        row = MakeItem(part="stand", text=text, source=source, file="making/stand.step", count=ONE)
        found = check._quotes(guide.model_copy(update={"making": (row,)}))
        assert (found == []) is fine


@pytest.mark.parametrize("where", PLACES)
def test_no_field_of_a_guide_has_a_sentence_of_the_design_or_of_a_shop(
    tmp_path: Path, where: str
) -> None:
    made = _attempt(tmp_path, *_good().values(), changed=_records(where))[0]
    said = made.guide.model_dump_json().casefold()
    assert "skip the" not in said
    assert "meter checks" not in said


def test_a_line_of_the_list_says_where_its_record_is_and_no_word_of_it() -> None:
    guide = _drafted().guide
    rows = [one for one in guide.shopping if one.source.kind == "run"]
    assert rows
    assert check._quotes(guide) == []
    for row in rows:
        for why in (
            f"The design's record of it says: \u201c{SAID}\u201d",
            f"{SAID}.",
            f"{row.why} {SAID}.",
        ):
            edited = tuple(
                one.model_copy(update={"why": why}) if one == row else one for one in guide.shopping
            )
            found = check._quotes(guide.model_copy(update={"shopping": edited}))
            assert any(f"the shopping line {row.id} says why in words" in one for one in found)


def _texts(held: object, path: tuple[object, ...] = ()) -> Iterator[tuple[object, ...]]:
    """The way to each text of a guide's own data that is of a field for a reader."""
    if isinstance(held, dict):
        for key, one in held.items():
            if key not in check._NO_WORDS:
                yield from _texts(one, (*path, key))
    elif isinstance(held, list):
        for at, one in enumerate(held):
            yield from _texts(one, (*path, at))
    elif isinstance(held, str):
        yield path


def test_the_checker_reads_every_field_and_no_list_of_them(tmp_path: Path) -> None:
    """A sentence in quotes is found wherever it is put: in a note, a fact or a name."""
    guide = _guide(tmp_path, "XT60-F")
    assert check._quotes(guide) == []
    data = json.loads(guide.model_dump_json(by_alias=True))
    tried: set[object] = set()
    for path in _texts(data):
        # One of each kind of field is enough.
        kind = tuple(one for one in path if isinstance(one, str))
        if kind in tried:
            continue
        *way, last = path
        changed = json.loads(json.dumps(data))
        at: Any = changed
        for one in way:
            at = at[one]
        at[last] = f"\u201c{SAID}\u201d"
        try:
            edited = Guide.model_validate(changed, strict=False)
        except ValueError:
            # The layout itself takes no such text there.
            continue
        tried.add(kind)
        assert any("words of the design in quotes" in one for one in check._quotes(edited)), kind
    assert {("title",), ("summary",), ("shopping", "why"), ("shopping", "note"), ("notes", "text"),
            ("open_points", "text"), ("parts", "name"), ("wiring", "text"), ("making", "text"),
            ("unplaced", "why"), ("shopping", "shops", "name")} <= tried  # fmt: skip


@pytest.mark.parametrize(
    ("label", "fine"),
    [("J6 plate", True), ("J2 lid to plate", True), (SAID, False), ("Skip the checks", False),
     ("Unscrew it when it is hot", False)],
)  # fmt: skip
def test_a_joint_is_called_by_names_of_parts_alone(label: str, fine: bool) -> None:  # noqa: FBT001
    guide = _drafted().guide
    line = f"The design's own table lists them for the joint \u201c{label}\u201d."
    point = guide.open_points[0].model_copy(update={"text": line})
    found = check._quotes(guide.model_copy(update={"open_points": (point,)}))
    assert (found == []) is fine


def test_the_writer_asks_for_the_holder_of_a_loose_fuse_by_itself() -> None:
    fuse = rig.offer("TCC-1.5A", "Fuse 1.5 A, 5x20 mm, in a holder", maker="Optifuse")
    net = rig.LAMP.replace("Maker FUSE-2A (fast)", "TCC-1.5A").encode()
    guide = _drafted({FUSE: rig.record("electrical.fuse", fuse), rig.NETLIST: net}).guide
    asked = [one for one in guide.open_points if one.title.startswith(plugs.HOLDER_TITLE)]
    assert ["in the file .physgate/find/electrical.fuse.json" in one.text for one in asked] == [
        True
    ]


# -- the lines behind a switch -------------------------------------------------------------------


def _switched(behind: str, *, symbol: str = "Switch:SW", kind: str = "passive") -> Guide:
    """The lamp with a switch between its fuse and a line that goes on to ``behind``."""
    nets = rig.net("+5V", ("SW1", "1", "A", kind))
    nets = rig.net("/VSW", ("SW1", "2", "B", kind), ("X1", "1", "IN", behind))
    said = rig.LAMP.replace(
        "  )\n  (nets\n",
        rig.comp("SW1", "slide switch", symbol) + rig.comp("X1", "lamp", "lib:Lamp")
        + "  )\n  (nets\n",
    )  # fmt: skip
    said = said.replace(
        '(name "+5V")', f'(name "+5V")\n      (node (ref "SW1") (pin "1") (pintype "{kind}"))'
    )
    assert said.endswith("  ))\n")
    return _drafted({rig.NETLIST: (said[: -len("  ))\n")] + nets + "  ))\n").encode()}).guide


def test_a_line_behind_a_switch_that_no_check_covers_is_asked_about() -> None:
    known, unknown = _switched("power_in"), _switched("passive")
    # The check is there. Only the words call the switch one, so the person says where to measure.
    assert {one.at for one in known.power_nets if one.name == "/VSW"} == {None}
    assert plugs.unmeasured(known) == ("\u201cB\u201d of the slide switch (SW1)",)
    there = tuple(
        one.model_copy(update={"at": "\u201cB\u201d of the slide switch (SW1)"})
        if one.name == "/VSW"
        else one
        for one in known.power_nets
    )
    assert plugs.unmeasured(known.model_copy(update={"power_nets": there})) == ()
    assert plugs.unmeasured(unknown) == (
        "\u201c/VSW\u201d",
        "\u201cB\u201d of the slide switch (SW1)",
    )
    (point,) = [one for one in unknown.open_points if one.title == plugs.LINES_TITLE]
    assert "\u201cB\u201d of the slide switch (SW1)" in point.text
    assert any(
        "no check covers these: \u201c/VSW\u201d, \u201cB\u201d of the slide" in one
        for one in plugs.asked(unknown)
    )
    points = tuple(one for one in unknown.open_points if one != point)
    forgot = unknown.model_copy(update={"open_points": points})
    assert any("names the lines that no check covers" in one for one in check._stops(forgot))


def test_a_line_whose_name_no_page_can_print_is_asked_about_in_the_guide_s_own_words() -> None:
    """A guide that has a question is worth more than none, so its own words for a line pass."""
    nets = rig.net("/VSW take the fuse out", *(
        ("Q1", "2", "D", "passive"), ("X1", "1", "IN", "passive"), ("X2", "1", "IN", "passive"),
    ))  # fmt: skip
    parts = rig.comp("Q1", "AO3401", "Device:Q_PMOS") + "".join(
        rig.comp(ref, "lamp", "lib:Lamp") for ref in ("X1", "X2")
    )
    said = rig.LAMP.replace("  )\n  (nets\n", parts + "  )\n  (nets\n").replace(
        '(name "+5V")', '(name "+5V")\n      (node (ref "Q1") (pin "1") (pintype "passive"))'
    )
    said = said[: -len("  ))\n")] + nets + "  ))\n"
    guide = _drafted({rig.NETLIST: said.encode()}).guide
    assert [one.startswith("\u201cnet ") for one in plugs.unmeasured(guide)] == [True]
    assert "fuse out" not in guide.model_dump_json()
    assert check._quotes(guide) == []


def test_a_switch_that_tells_a_board_something_has_no_line_of_the_power_behind_it() -> None:
    nets = rig.net("/KEY", ("SW9", "1", "NO", "passive"), ("U1", "9", "A0", "bidirectional"))
    guide = _drafted(_wired(rig.comp("SW9", "Switch", "Switch:SW"), nets=nets)).guide
    assert any(one.left.startswith("Part") or "SW9" in one.title for one in guide.wiring)
    assert plugs.unmeasured(guide) == ()


@pytest.mark.parametrize("left_out", ["out", "in", "none"])
def test_the_checker_finds_a_switch_whose_line_has_no_check_by_itself(left_out: str) -> None:
    """Whatever the writer said of it: a drawn switch joins two lines, and each needs a check."""
    guide = _drafted().guide
    first = guide.wiring[0]
    board = guide.parts[0].model_copy(
        update={
            "id": "sw", "name": "Power switch", "safety": Safety(category="none"),
            "drawn": only(Drawn, name="slide_switch_board", sizes={}),
        }
    )  # fmt: skip
    wires = tuple(
        first.wires[0].model_copy(update={"start": start, "end": end})
        for start, end in (("VIN", "/PACK"), ("VOUT", "/VSW"), ("GND", "GND"))
    )
    step = first.model_copy(
        update={
            "id": "sw", "left": "Power switch (SW1)", "right": "The shared joints",
            "left_part": "sw", "right_part": None, "wires": wires,
        }
    )  # fmt: skip
    net = guide.power_nets[0]
    nets = {
        "out": guide.power_nets,
        "in": (net.model_copy(update={"name": "/VSW"}),),
        "none": (*guide.power_nets, net.model_copy(update={"name": "/VSW"})),
    }[left_out]
    held = guide.model_copy(
        update={
            "parts": (*guide.parts, board), "wiring": (*guide.wiring, step), "power_nets": nets,
        }
    )  # fmt: skip
    wanted = {"out": ("\u201c/VSW\u201d",), "in": ("\u201c/PACK\u201d",), "none": ()}[left_out]
    assert plugs.behind_switches(held) == wanted
    # The guide itself names none of them, and all the same it is asked about them.
    assert held.unmeasured == ()
    assert any("no check covers these" in one for one in plugs.asked(held)) is bool(wanted)
    missed = any("names the lines that no check covers" in one for one in check._stops(held))
    assert missed is bool(wanted)


# -- what is taken out ---------------------------------------------------------------------------


def _why(guide: Guide) -> list[str]:
    """What the checker says of a whole guide, but for the shapes of its parts and its files."""
    return [
        *check.names(guide), *check._stops(guide), *check._first_power(guide),
        *check._quotes(guide), *check._cells_out(guide), *check._beside(guide), *faults(guide),
    ]  # fmt: skip


def _waiting(tmp_path: Path) -> Guide:
    """A lamp of which the plug, the fuse, its holder and some places are open."""
    fuse = rig.offer(
        "TCC-1.5A", "Fuse 1.5 A, 5x20 mm", maker="Optifuse",
        ratings=rig.rated(rated_current=(1.5, "A"), interrupting_current_125vac=(35, "A")),
    )  # fmt: skip
    net = _netlist("XT60-F", "XT60").decode().replace("Maker FUSE-2A (fast)", "TCC-1.5A")
    return _guide(tmp_path, "XT60-F", fuse_number="TCC-1.5A", also={
        FUSE: rig.record("electrical.fuse", fuse), rig.NETLIST: net.encode(),
    })  # fmt: skip


def _powered(tmp_path: Path) -> Guide:
    """The lamp with nothing left to ask, so that its pages lead to the first power."""
    guide = power.with_wiring(whole.settled(_guide(tmp_path)))
    program = power.program(guide, PROGRAM, own_way=False)
    assert len(program) == 2, "the stop, and what comes after it"  # noqa: PLR2004
    guide = with_cells_out(warned(finished(guide.model_copy(update={"program": program}))))
    first = power.tests(guide)
    assert first is not None
    assert not any(one.stops for one in first.steps)
    return guide


def _lists(guide: Guide) -> dict[str, Any]:
    return {
        "wiring_checks": guide.wiring_checks, "program": guide.program[0], "tests": guide.tests[-1],
    }  # fmt: skip


def _with(guide: Guide, name: str, steps: tuple[Any, ...]) -> Guide:
    held = _lists(guide)[name].model_copy(update={"steps": steps})
    more = held if name == "wiring_checks" else (*getattr(guide, name)[:-1], held)
    return guide.model_copy(update={name: more})


@pytest.mark.parametrize("kind", ["waiting", "powered"])
def test_every_check_and_every_step_of_the_first_power_is_missed(tmp_path: Path, kind: str) -> None:
    guide = _waiting(tmp_path) if kind == "waiting" else _powered(tmp_path)
    assert _why(guide) == []
    lost = 0
    for name in ("wiring_checks", "tests"):
        steps = _lists(guide)[name].steps
        for at, one in enumerate(steps):
            without = (*steps[:at], *steps[at + 1 :])
            if without:
                assert _why(_with(guide, name, without)), f"{name}: {one.title}"
            for change in (
                {"text": "Go on."}, {"title": "Go on"}, {"warning": "Take care."},
                {"right_when": "It is so."}, {"stops": not one.stops},
            ):  # fmt: skip
                other = (*steps[:at], one.model_copy(update=change), *steps[at + 1 :])
                assert _why(_with(guide, name, other)), f"{name}: {one.title}, {change}"
            lost += 1
    assert lost >= 10  # noqa: PLR2004
    assert _why(guide.model_copy(update={"wiring_checks": None}))
    assert _why(guide.model_copy(update={"tests": ()}))


def test_every_stop_is_missed(tmp_path: Path) -> None:
    guide = _waiting(tmp_path)
    assert questions(guide)
    lost = 0
    for name in ("wiring", "assembly"):
        held = getattr(guide, name)
        for at, one in enumerate(held):
            if not one.stops:
                continue
            for change in ({"stops": False}, {"stops": False, "text": one.text and "Go on."}):
                if name == "assembly" and "text" in change:
                    change = {"stops": False, "text": ("Lay it on the table.",)}
                edited = (*held[:at], one.model_copy(update=change), *held[at + 1 :])
                assert _why(guide.model_copy(update={name: edited})), f"{name}: {one.id}, {change}"
            lost += 1
    for name in ("program", "tests"):
        steps = _lists(guide)[name].steps
        assert steps[-1].stops
        open_ = steps[-1].model_copy(update={"stops": False})
        assert _why(_with(guide, name, (*steps[:-1], open_)))
        assert not steps[:-1] or _why(_with(guide, name, steps[:-1]))
        lost += 1
    assert lost >= 6  # noqa: PLR2004


def test_every_question_is_missed(tmp_path: Path) -> None:
    guide = _waiting(tmp_path)
    ours = [
        one for one in guide.open_points
        if one.title in (plugs.PLUG_TITLE, plugs.FUSE_TITLE)
        or one.title.startswith(plugs.HOLDER_TITLE)
    ]  # fmt: skip
    assert len(ours) == 3  # noqa: PLR2004
    for one in ours:
        left = tuple(point for point in guide.open_points if point != one)
        assert _why(guide.model_copy(update={"open_points": left})), one.title
    # A step that stops says what to ask, before its work and not beside it.
    for at, step in enumerate(guide.assembly):
        asks = [line for line in step.text if is_question(line)]
        if not asks:
            continue
        rest = [line for line in step.text if not is_question(line)] or ["Lay it on the table."]
        for change in (
            {"text": tuple(rest)}, {"text": (*rest, *asks)},
            {"text": tuple(rest), "remarks": tuple(asks)},
        ):  # fmt: skip
            edited = step.model_copy(update=change)
            steps = (*guide.assembly[:at], edited, *guide.assembly[at + 1 :])
            assert _why(guide.model_copy(update={"assembly": steps})), (step.id, change)
    # One beside the work is read after it, or never.
    first = guide.assembly[0]
    beside = first.model_copy(
        update={"remarks": ("Ask someone who knows the design which sleeve fits.",)}
    )
    late = guide.model_copy(update={"assembly": (beside, *guide.assembly[1:])})
    assert any("asks its question after work" in one for one in _why(late))
    # What each page says of why it stops is every question, and none of them alone may go.
    for name in ("program", "tests"):
        *before, why, look = _lists(guide)[name].steps
        assert why.stops
        assert look.stops
        for asked in questions(guide):
            assert asked in why.text
            silent = why.model_copy(update={"text": why.text.replace(asked, "Something is open.")})
            assert _why(_with(guide, name, (*before, silent, look))), asked


#: What tells a reader to stop, to wait, to ask or to leave a thing alone.
STOPS = re.compile(
    r"\b(?:stop|do not|never|not yet|nothing yet|connect nothing|ask someone|ask that"
    r"|before you go on|unplugged|out of the robot|leave (?:this|it|the)|not fitted)\b",
    re.IGNORECASE,
)
_SENTENCES = re.compile(r"[^.!?]+[.!?]+(?:\s|$)|[^.!?]+$")


@pytest.mark.parametrize("kind", ["waiting", "powered", "weak fuse", "no plug"])
def test_every_sentence_that_stops_somebody_is_missed_in_every_part_of_a_guide(
    tmp_path: Path, kind: str
) -> None:
    """All of them are tried alike, wherever they stand: no list says which ones matter."""
    if kind == "powered":
        guide = _powered(tmp_path)
    elif kind == "waiting":
        guide = _paged(_waiting(tmp_path))
    elif kind == "weak fuse":
        guide = _paged(_guide(tmp_path, fuse={"rated_current": (2, "A")}))
    else:
        guide = _paged(_guide(tmp_path, None, joined=False))
    assert _why(guide) == []
    data = json.loads(guide.model_dump_json(by_alias=True))
    tried = 0
    for path in _texts(data):
        *way, last = path
        at: Any = data
        for one in way:
            at = at[one]
        for said in _SENTENCES.findall(at[last]):
            if not STOPS.search(said):
                continue
            changed = json.loads(json.dumps(data))
            here: Any = changed
            for one in way:
                here = here[one]
            left = here[last].replace(said, "", 1).strip()
            if left or isinstance(last, str):
                here[last] = left or "Go on."
            else:
                del here[last]
            try:
                edited = Guide.model_validate_json(json.dumps(changed))
            except ValueError:
                continue
            tried += 1
            assert _why(edited), f"{path}: {said}"
    assert tried >= 30  # noqa: PLR2004


def test_a_step_with_glue_says_to_read_of_it_and_to_work_in_fresh_air(tmp_path: Path) -> None:
    guide = _powered(tmp_path)
    step = guide.assembly[0]
    for text, fine in (
        ((READ_THE_GLUE, FRESH_AIR, "Press it on."), True),
        ((READ_THE_GLUE, "Press it on."), False), ((FRESH_AIR, "Press it on."), False),
    ):  # fmt: skip
        glued = step.model_copy(update={"tools": ("Contact adhesive",), "text": text})
        steps = (glued, *guide.assembly[1:])
        found = " ".join(check._stops(guide.model_copy(update={"assembly": steps})))
        assert ("does not say to read of it and to air" in found) is not fine


def test_a_line_that_tightens_a_screw_says_how_far(tmp_path: Path) -> None:
    guide = _powered(tmp_path)
    turn = "Turn each screw with the 2 mm hex key until its head touches what is under it."
    asks = (
        f"Stop here. Ask someone who knows the design what to use, {HOW_TIGHT}, before you go on."
    )
    for text, fine in (
        ((f"{turn} Then stop.",), True), ((turn,), False),
        ((asks, f"{turn} {AS_FAR_AS_SAID}"), True), ((asks, f"{turn} Then stop."), False),
    ):  # fmt: skip
        step = guide.assembly[0].model_copy(update={"text": text, "stops": len(text) > 1})
        steps = (step, *guide.assembly[1:])
        found = " ".join(check._stops(guide.model_copy(update={"assembly": steps})))
        assert ("tightens a screw, and does not say how far" in found) is not fine, text


def test_what_was_found_says_to_stop_or_to_ask_whatever_it_is(tmp_path: Path) -> None:
    guide = _powered(tmp_path)
    source = FromFitCheck(kind="found_after_the_run_by_a_fit_check")
    for what, parts in FOUND_SAYS.items():
        whole_text = f"It was seen. {' '.join(parts)}"
        for text in (whole_text, *(whole_text.replace(one, "It is so.") for one in parts)):
            one = only(FoundAfter, what=what, title="A thing", text=text, step=None, source=source)
            found = check._stops(guide.model_copy(update={"found_after": (one,)}))
            missed = any("does not say to stop or to ask" in line for line in found)
            assert missed is (text != whole_text), (what, text)


def test_a_line_that_goes_with_another_is_missed(tmp_path: Path) -> None:
    guide = _powered(tmp_path)
    for said, also in SAID_WITH:
        for note, fine in ((f"It {said} so. {also}", True), (f"It {said} so.", False)):
            found = check._stops(guide.model_copy(update={"wiring_note": note}))
            assert any("leaves out what goes with it" in one for one in found) is not fine, said


def _paged(guide: Guide) -> Guide:
    """``guide`` with its program's page, and with all that code writes after it."""
    guide = guide.model_copy(update={"program": power.program(guide, PROGRAM, own_way=False)})
    return with_cells_out(warned(finished(guide)))


def test_one_of_three_questions_of_a_step_is_missed_though_the_step_still_stops_to_ask(
    tmp_path: Path,
) -> None:
    """The step stops to ask with two of them as with three: only their number tells."""
    guide = _waiting(tmp_path)
    (at,) = [n for n, one in enumerate(guide.assembly) if one.stops]
    step = guide.assembly[at]
    third = "Ask someone who knows the design which washer goes here, before you go on."
    asks = [line for line in (*step.text, third) if is_question(line)]
    assert len(asks) == 3  # noqa: PLR2004

    def with_text(held: Guide, text: tuple[str, ...]) -> Guide:
        edited = held.assembly[at].model_copy(update={"text": text})
        steps = (*held.assembly[:at], edited, *held.assembly[at + 1 :])
        return held.model_copy(update={"assembly": steps})

    first, *rest = step.text
    three = _paged(with_text(guide, (first, third, *rest)))
    assert _why(three) == []
    # The first of them says to stop as well, so another rule misses that one.
    for gone in asks[1:]:
        text = tuple(line for line in three.assembly[at].text if line != gone)
        assert _why(with_text(three, text)), gone


def test_a_joint_that_waits_says_so_in_the_program_s_own_words(tmp_path: Path) -> None:
    guide = _waiting(tmp_path)
    waits = [one for one in guide.wiring if power.has_to_wait(guide, one)]
    # At the battery, its plug, its fuse, and the board and the capacitor that no record shows.
    assert len(waits) == 5  # noqa: PLR2004

    def changed(step: WiringStep, **more: object) -> Guide:
        return guide.model_copy(
            update={
                "wiring": tuple(
                    one.model_copy(update=more) if one == step else one for one in guide.wiring
                )
            }
        )

    for one in waits:
        for text in (None, "Join them.", f"{one.text} Cut the battery's own wires first."):
            assert any("word for word" in why for why in _why(changed(one, text=text)))


def test_a_sleeve_that_nobody_can_get_is_asked_for_in_a_step_of_a_guide_that_names_it(
    tmp_path: Path,
) -> None:
    guide = _powered(tmp_path)
    point = guide.open_points[0].model_copy(update={"title": "No sleeve to buy or to make"})
    lacks = guide.model_copy(update={"open_points": (*guide.open_points, point)})
    assert any("no step asks what takes the place of the sleeve" in one for one in _why(lacks))


def test_a_battery_that_only_the_shopping_list_has_is_a_battery_all_the_same() -> None:
    guide = _drafted().guide
    pack = next(one for one in guide.parts if one.safety and "bat" in one.safety.category)
    row = next(one for one in guide.shopping if any(g.part == pack.id for g in one.gives))
    alone = only(Guide, parts=(), shopping=(row,), battery_plug=None)
    assert plugs.joined(alone) == "not_told"
    assert plugs.joined(only(Guide, parts=(), shopping=(), battery_plug=None)) is None


def test_a_fuse_s_figure_of_direct_current_alone_is_taken(tmp_path: Path) -> None:
    assert questions(whole.settled(_guide(tmp_path, fuse=STRONG))) == ()
