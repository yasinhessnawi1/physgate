"""What an answer names is there, or the reader is told; and what a joint takes is the joint's.

A rehearsal of the prompts showed names that nothing has and that were dropped without a word, a
sleeve told of as a washer, and one part number that made four joints' screws 6 mm long.
"""

from __future__ import annotations

import re
from types import SimpleNamespace
from typing import Any

import guide_writer_rig as rig
import pytest
import test_the_design_says_which_screw_holds_what_and_an_ai_only_when as cart
import whole_run_rig as whole
from test_what_code_alone_can_say_of_a_run_makes_most_of_its_guide import _drafted

from physgate.build.guide.schema import DRAWN_SIZES
from physgate.build.guide.writer import prompts
from physgate.build.guide.writer.collect import collect
from physgate.build.guide.writer.joints import asked_of, held_together, named_by_joint
from physgate.build.guide.writer.references import Bought
from physgate.build.guide.writer.sections import Building, Placing
from physgate.build.guide.writer.tables import in_one, names_two, several_in
from physgate.build.guide.writer.work import Sources

# -- names in the answer about places ------------------------------------------------------------


@pytest.fixture
def placing(tmp_path: Any) -> Placing:  # noqa: ANN401
    work = whole.work()
    return Placing(work, collect(work, whole.log_of(tmp_path / "made")))


def _with_block(**changed: Any) -> dict[str, Any]:  # noqa: ANN401
    given = whole.places()
    given["bought"][0]["part"].update(changed)
    return given


def test_a_size_no_drawing_has_is_refused_with_the_names_it_has(placing: Placing) -> None:
    sizes = {**whole.places()["bought"][0]["part"]["sizes"], "thickness": whole.constant("H")}
    for _ in range(3):
        # However often it comes: what is dropped without a word is lost to the reader.
        assert (
            "block: the drawing plain_block has no size thickness: its sizes are height, length, "
            "width"
        ) in placing.judge(_with_block(sizes=sizes))


@pytest.mark.parametrize(
    ("held_by", "why"),
    [
        ({"blok": "p1"}, "held_by: there is no part blok"),
        ({"block_1": "p1"}, "held_by: there is no part block_1"),
        ({"block": "kit"}, "held_by: there is no part kit to hold block"),
        ({"plate": "block"}, "held_by: block has a place of its own"),
    ],
)
def test_a_name_in_held_by_that_nothing_has_is_told(
    placing: Placing, held_by: dict[str, str], why: str
) -> None:
    assert any(one.startswith(why) for one in placing.judge(whole.places(held_by=held_by)))


def test_held_by_takes_a_piece_that_was_made_or_an_id_of_the_answer(placing: Placing) -> None:
    assert placing.judge(whole.places(held_by={"plate": "p1", "block": "p1"})) == ()


def test_a_list_of_weights_that_is_not_there_is_told(placing: Placing) -> None:
    (why, *_) = placing.judge(whole.places(weighed="masses"))
    assert why == "weighed: there is no list masses among your centres"


def test_a_sleeve_gets_no_entry_and_the_record_says_so(placing: Placing) -> None:
    given = whole.places()
    sleeve = {**given["bought"][0]["part"], "name": "Steel sleeve", "drawing": "washer"}
    given["bought"].append({"id": "sleeve", "part": sleeve})
    assert placing.judge(given) == ()
    assert placing.left_out == ("sleeve: the program reads it from the row of its joint",)
    assert placing.best is not None
    assert "sleeve" not in {one.id for one in placing.best.parts}


@pytest.mark.parametrize(
    ("name", "why"),
    [
        # A rehearsal's entry for a row of wires was printed as "the block".
        ("Wiring", "wires, leads and headers are no part"),
        ("Wiring, headers and leads", "wires, leads and headers are no part"),
        ("Bypass capacitor and divider", "bypass capacitor, divider"),
        ("Divider/capacitor", "several things"),
    ],
)
def test_an_entry_that_is_no_one_part_is_refused_and_never_kept(
    placing: Placing, name: str, why: str
) -> None:
    given = whole.places(held_by={"plate": "block"})
    given["bought"][0]["part"]["name"] = name
    del given["bought"][0]["at"]
    for _ in range(3):
        # It is a slip however often it comes: the reader would look for a part that is not there.
        said = placing.judge(given)
        assert any(one.startswith("block: ") and why.lower() in one.lower() for one in said), said
    assert placing.best is not None
    assert "block" not in {one.id for one in placing.best.parts}


@pytest.mark.parametrize(
    "name",
    ["Foam block", "Screw terminal", "Fuse with holder", "Hook and loop strap",
     "Left and right cover", "Wire clamp", "Cable gland", "Lead screw", "Header board"],
)  # fmt: skip
def test_one_thing_with_two_words_is_one_part(placing: Placing, name: str) -> None:
    given = whole.places()
    given["bought"][0]["part"]["name"] = name
    assert not [one for one in placing.judge(given) if one.startswith("block: ")]


@pytest.mark.parametrize(
    ("row", "many"),
    [
        ("bypass capacitor and divider", 2),
        ("capacitor + resistor, on the wires", 2),
        ("fuse and holder and socket", 3),
        ("screw M3x16, lid and deck", 1),
        ("screw from tray to frame and deck", 1),
        ("motor driver TB6612/DRV8833", 1),
        ("ISO 4762 M3/16", 1),
        ("left and right wheel", 1),
    ],
)
def test_a_row_places_none_of_the_things_it_lumps_together(row: str, many: int) -> None:
    assert len(in_one(row)) == many


def test_the_prompt_says_which_rows_name_no_one_part() -> None:
    said = prompts.PLACES.replace("\\\n", "")
    for word in (
        "A row that lumps several things together",
        "records the place of none of them",
        "that its wires alone hold, such as a resistor",
        "needs no holder here",
        "Wires, leads and headers with no part number are never an entry",
    ):
        assert word in said


def test_the_prompt_lists_each_drawing_with_the_names_of_its_sizes(placing: Placing) -> None:
    said = prompts.places(placing.work, placing.collected, Sources(placing.work))
    for name, sizes in DRAWN_SIZES.items():
        assert f"- {name}: {', '.join(sizes)}\n" in said
    for word in ('"wired"', '"counted"', '"first"', '"other"'):
        assert word in prompts.PLACES
    # What has no place is not in the list, so that nobody has to guess whether to name it.
    assert "PLA-1" not in re.split("The pieces made", said.split("The parts to buy")[1])[0]


# -- a row that names two things -----------------------------------------------------------------


@pytest.mark.parametrize(
    ("row", "what", "many"),
    [
        ("sleeve and DIN 988 shims (2), mount to frame", "Sleeve plain cylinder", 1),
        ("sleeve and DIN 988 shims (2), mount to frame", "Steel shim ring washer", 2),
        ("sleeve and DIN 988 shims (2), mount to frame", "Thing", None),
        ("nuts (3) and washers (6), lid", "Washer", 6),
        ("nuts (3) and washers (6), lid", "Lock nut M3", 3),
        ("ISO 7089 M3 washers (2), lid", "Thing", 2),
        ("M3x6 with patch, lid", "Screw", 1),
        ("2 x shim, lid", "Washer", 2),
    ],
)
def test_a_number_in_a_row_is_that_of_the_thing_it_stands_with(
    row: str, what: str, many: int | None
) -> None:
    assert several_in(row, what) == many


def test_one_thing_with_a_patch_is_no_two_things() -> None:
    assert names_two("sleeve and shims (2), lid")
    assert not names_two("ISO 7380 M3x6 with patch, lid")


# -- the length of a screw is its joint's --------------------------------------------------------

JOINTS = """\
item\tquantity\tvalue\tunit\tbasis
J1_board\tfasteners\t2\t1\tM2 ISO 4762 x 12, DIN 439 thin nut: plate 1.5 + 2.0 spacer + nut 1.2
J2_pack\tfasteners\t4\t1\tM2 ISO 4762 x 5 (one side) and x 8 (other side) into four standoffs
J3_far_side\tfasteners\t2\t1\tM2 ISO 4762 x 8, ISO 4032 nut: arm 1.5 + nut 1.6
"""


def _small() -> tuple[Any, Sources]:
    screw = cart._part("tiny", "fastener", "screw_socket_m2", name="Screw M2 \u00d7 8, hex socket")
    said = {cart.TABLE: cart.SAID.encode(), cart.LIST: JOINTS.encode()}
    return screw, Sources(rig.work(dict(said)))


def test_one_number_for_three_lengths_names_no_length_for_all() -> None:
    screw, sources = _small()
    named = named_by_joint(screw, sources)
    assert named is not None
    assert named[0] == "Screw M2, hex socket, 5, 8 and 12 mm long"
    assert "8 mm long" in named[1]
    assert "5 and 12 mm long, and no list of the design has a number" in named[1]


def test_a_number_that_every_joint_takes_keeps_its_length() -> None:
    screw, _ = _small()
    only = JOINTS.splitlines(keepends=True)
    sources = Sources(rig.work({cart.LIST: (only[0] + only[3]).encode()}))
    assert named_by_joint(screw, sources) is None
    other = cart._part("x", "fastener", "screw_socket", name="Screw M3 \u00d7 10")
    assert named_by_joint(other, sources) is None


def test_the_guide_s_own_list_names_every_length_and_the_shopping_says_which_one_is_there() -> None:
    record = rig.record(
        "mechanical.screw",
        rig.offer("SSCS-M2-6-A2", "Socket head screw M2 (5, 8 and 12 mm)", maker="Accu"),
    )
    changed: dict[str, bytes | None] = {
        "modules/mechanical/find/mechanical.screw.json": record, cart.LIST: JOINTS.encode(),
    }  # fmt: skip
    guide = _drafted(changed, (Bought(id="tiny", part="SSCS-M2-6-A2"),)).guide
    (part,) = [one for one in guide.parts if one.id == "tiny"]
    assert part.name == "Screw M2, hex socket, 5, 8 and 12 mm long"
    assert not any("M2 \u00d7 6" in one.name for one in guide.parts)
    (line,) = [one for one in guide.shopping if part.id in {it.part for it in one.gives}]
    assert "is the screw that is 6 mm long" in (line.note or "")


def _held(called: str | None = None) -> tuple[Any, Building]:
    """What the table holds; ``called`` is its last joint by another name."""
    screw, sources = _small()
    if called is not None:
        row = JOINTS.replace("J3_far_side", called).encode()
        sources = Sources(rig.work({cart.LIST: row}))
    building = cart._building()
    resolved = SimpleNamespace(**{
        **vars(building.resolved), "parts": [*cart.PARTS, screw],
        "unplaced": (SimpleNamespace(part="tiny", count=None, why="none"),),
    })  # fmt: skip
    return held_together(resolved, sources), building  # type: ignore[arg-type]


def test_each_joint_says_its_own_screws_and_nobody_is_asked_twice() -> None:
    held, _ = _held()
    lengths = {piece: them[0].lengths for piece, them in held.listed.items()}
    assert lengths == {"board": ("12",), "pack": ("5", "8")}
    # No question is left for the screw itself: each of its joints asks its own.
    assert held.by_joint == {"tiny"}
    assert [one.label for one in held.unnamed] == ["J3 far side"]


def test_nuts_and_spacers_that_no_list_has_are_named_as_missing() -> None:
    held, _ = _held()
    said = {title: text for title, text, _ in held.open}
    assert "a nut on each of 4 screws M2" in said.get("Nuts M2: 4 to get", "")
    assert "Spacers for M2 screws, 2.0 mm long: 2 to get" in said
    unknown = said["2 screws M2 \u00d7 8 and a nut for each: what they hold"]
    assert "J3 far side" in unknown


@pytest.mark.parametrize(
    ("called", "said"),
    [
        ("J3_far_side", "J3 far side"),
        ("J3_deck_to_frame", "J3 deck to frame"),
        ("connect_the_battery_now", ""),
        ("J3_leave_out", ""),
        ("J3_not_this_side", ""),
        ("optional", ""),
    ],
)
def test_a_name_of_a_joint_is_repeated_only_where_it_names_parts(called: str, said: str) -> None:
    held, _ = _held(called)
    (last,) = held.unnamed
    assert last.label == said
    assert (f"\u201c{said}\u201d" in " ".join(asked_of(last))) is bool(said)
    if not said:
        assert called.replace("_", " ") not in " ".join(text for _, text, _ in held.open)
