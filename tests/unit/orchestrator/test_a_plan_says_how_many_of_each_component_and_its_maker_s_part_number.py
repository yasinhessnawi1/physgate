"""A plan says how many of each component the design needs, and a bought part's maker's number.

ARCH-122, ARCH-120. A run that asks which parts a person has lists the design's components in
its plan. Each entry now also says how many the design needs, as a value and a unit like every
quantity (a whole number of pieces, unit ``1``), and may give the maker's part number. The
bill of materials' lines are read from that list, so a line has a count to judge a minimum
order against and a number to look the part up by.

- A plan answered now is refused without a component's count: by the schema the binary holds
  the answer to, and by the plan check, since the answer is untrusted input.
- A count is never a bare number, and never a fraction, zero, a truth value or another unit.
- The part number is the plan's to give or leave out: a plan cannot know which parts a person
  will make, since that is decided after it.
- A list recorded before a plan said either still reads, is written back with the bytes it
  had, and leaves its plan's digest where it was: such a run resumes, and its lines are the
  same ones, without a count or a number, never with a guessed one.
- A run that does not ask is sent nothing of this.
"""

from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
from types import MappingProxyType
from typing import Any

import pytest
from parts_bom_fixture import EVENT_LOG
from parts_rig import COMPONENTS, log_of, started
from pydantic import ValidationError

from physgate import roles
from physgate.build.bom.check import lines_of
from physgate.orchestrator import parts as parts_module
from physgate.orchestrator import plan as plan_module
from physgate.orchestrator.decompose import (
    judge,
    parts_sentence,
    plan_problems,
    plan_schema,
    plan_sha256,
    prompt_for,
)
from physgate.orchestrator.events import Decomposed, parse_events
from physgate.orchestrator.parts import Choice, PartChoice, parts_choices
from physgate.orchestrator.plan import Component, PartsPlan, component_list_problems
from physgate.orchestrator.replay import replay

ROLES = ("control", "firmware", "integration", "sizing")
DOMAIN_ONLY = ("control", "firmware")
MODEL = "claude-opus-5-5"
BRIEF = "Build a robot.\n\n## Acceptance criteria\n\n1. It stands.\n"
NOT_BUILT = "not built"


@pytest.fixture(autouse=True)
def sizing_registered(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(roles.ROLES, roles.SIZING.name, roles.SIZING)


def _module(name: str, role: str) -> dict[str, str]:
    return {"name": name, "role": role, "module_dir": f"modules/{name}", "spec": "Do the work."}


def _interface() -> dict[str, Any]:
    return {
        "id": "iface.drive",
        "kind": "interface",
        "domain": "control",
        "owner_role": "control",
        "quantities": {"v": {"value": 12, "unit": "V", "source": "brief", "written_by": "control"}},
        "requirements": [],
        "constrains": [],
        "model": None,
        "geometry_hash": "sha256:0",
        "updated": "2026-11-12T00:00:00Z",
    }


#: A component as a plan listed it before a plan said how many or which maker's part.
OLD_MOTOR: dict[str, Any] = {
    "node": "control.motor_left",
    "domain": "control",
    "role": "control",
    "label": "Left drive motor",
    "own": ["mass"],
    "shared": [],
}
OLD_IMU: dict[str, Any] = {
    "node": "firmware.imu",
    "domain": "firmware",
    "role": "firmware",
    "label": "IMU",
    "own": [],
    "shared": [],
}
#: The same two as a plan lists them now: two motors by a maker's number, and one board made.
MOTOR: dict[str, Any] = {
    **OLD_MOTOR,
    "quantity": {"value": 2, "unit": "1"},
    "part_number": "JGA25-370",
}
IMU: dict[str, Any] = {**OLD_IMU, "quantity": {"value": 1, "unit": "1"}}

#: The digest of the plan below with the two old components, taken on the code before a
#: component could say how many: a recorded plan's digest must stay what its record says.
OLD_PLAN_SHA256 = "14b965605ce535ef627a94a88d944465093f83023e6214452087db7f182e423f"
OLD_PLAN_BYTES = 727


def answer(*components: dict[str, Any]) -> dict[str, Any]:
    return {
        "modules": [_module("drive", "control"), _module("fw", "firmware")],
        "interface_nodes": [_interface()],
        "components": copy.deepcopy(list(components)),
    }


def judged(structured: dict[str, Any]) -> Any:  # noqa: ANN401 - the judge's five answers
    result = {
        "type": "result",
        "subtype": "success",
        "is_error": False,
        "terminal_reason": "completed",
        "num_turns": 2,
        "structured_output": structured,
    }
    return judge(
        result,
        exit_code=0,
        timed_out=False,
        model=MODEL,
        roles=DOMAIN_ONLY,
        answered=frozenset({MODEL}),
        brief=BRIEF,
        parts=True,
    )


def _with_quantity(quantity: object) -> dict[str, Any]:
    return answer({**OLD_MOTOR, "quantity": quantity}, IMU)


def _field(name: str) -> Any:  # noqa: ANN401 - the field, or that the form has none
    return Component.model_fields.get(name)


# --- a plan answered now ---------------------------------------------------------------------


def test_a_component_s_count_and_part_number_are_read_from_the_answer() -> None:
    cause, detail, plan, _, _ = judged(answer(MOTOR, IMU))
    assert (cause, detail) == (None, "a plan")
    motor, imu = plan.components
    assert (motor.quantity.value, motor.quantity.unit) == (2, "1")
    assert motor.part_number == "JGA25-370"
    assert (imu.quantity.value, imu.part_number) == (1, None)


def test_a_plan_whose_component_does_not_say_how_many_is_refused() -> None:
    cause, detail, plan, _, _ = judged(answer(OLD_MOTOR, IMU))
    assert (cause, plan) == ("invalid_plan", None)
    assert detail == "component 'control.motor_left' does not say how many the design needs"


def test_each_component_without_a_count_is_named() -> None:
    _, detail, _, _, _ = judged(answer(OLD_MOTOR, OLD_IMU))
    assert "'control.motor_left' does not say how many" in detail
    assert "'firmware.imu' does not say how many" in detail


def test_the_plan_check_itself_refuses_a_missing_count() -> None:
    # The check, apart from the judge: a form that reads the list without a count is refused
    # by the rule, whatever the schema the binary was sent.
    plan = PartsPlan.model_validate_json(json.dumps(answer(OLD_MOTOR, IMU)))
    found = plan_problems(plan, DOMAIN_ONLY, BRIEF)
    assert any("does not say how many the design needs" in one for one in found), found


@pytest.mark.parametrize(
    "quantity",
    [
        2,
        "2",
        {"value": 2},
        {"unit": "1"},
        {"value": 2, "unit": ""},
        {"value": 2, "unit": "kg"},
        {"value": 2, "unit": "pcs"},
        {"value": 0, "unit": "1"},
        {"value": -1, "unit": "1"},
        {"value": 2.0, "unit": "1"},
        {"value": 2.5, "unit": "1"},
        {"value": True, "unit": "1"},
        {"value": "2", "unit": "1"},
        {"value": 10_001, "unit": "1"},
        {"value": 2, "unit": "1", "source": "brief"},
    ],
    ids=str,
)
def test_a_count_that_is_not_a_whole_number_of_pieces_with_its_unit_is_refused(
    quantity: object,
) -> None:
    assert _field("quantity") is not None, NOT_BUILT
    cause, detail, plan, _, _ = judged(_with_quantity(quantity))
    assert (cause, plan) == ("invalid_plan", None)
    assert "quantity" in detail, detail


def test_the_largest_count_a_plan_may_ask_for_is_taken() -> None:
    cause, _, plan, _, _ = judged(_with_quantity({"value": 10_000, "unit": "1"}))
    assert cause is None and plan.components[0].quantity.value == 10_000


@pytest.mark.parametrize(
    "number",
    [
        "",
        " 3073",
        "3073 ",
        "-3073",
        "ab\ncd",
        "3073\n",
        "ab\u200bcd",
        "mot\u00f6r",
        "a" * 65,
        "a;b",
        'a"b',
        "a<b",
        3073,
    ],
    ids=repr,
)
def test_a_part_number_that_is_not_plain_printable_text_is_refused(number: object) -> None:
    assert _field("part_number") is not None, NOT_BUILT
    cause, detail, plan, _, _ = judged(answer({**MOTOR, "part_number": number}, IMU))
    assert (cause, plan) == ("invalid_plan", None)
    assert "part_number" in detail, detail


@pytest.mark.parametrize(
    "number",
    [
        "3073",
        "JGA25-370",
        # Real maker's numbers, each with a mark a path rule could wrongly refuse.
        # Texas Instruments LM2596 data sheet (SNVS124), orderable parts: a dot and a slash.
        "LM2596S-5.0/NOPB",
        # Texas Instruments LM1117 data sheet (SNOS412), orderable parts: a dot and a slash.
        "LM1117MPX-3.3/NOPB",
        # Microchip MCP1700 data sheet (DS20001826), product identification: a slash.
        "MCP1700-3302E/TO",
        # Analog Devices (Maxim) MAX485 data sheet, ordering information: a lead-free plus.
        "MAX485CSA+",
        # J.S.T. PH connector catalogue, side-entry header of three ways: brackets.
        "S3B-PH-K-S(LF)(SN)",
        # Sharp GP2Y0A21YK0F data sheet, the distance sensor's own number.
        "GP2Y0A21YK0F",
        # The form alone: an underscore, and single spaces inside.
        "AB_12",
        "MPU-6050",
        "GP2Y0A21YK0F",
        "a" * 64,
        "NEMA 17 (42x40)",
    ],
)
def test_a_maker_s_part_number_is_taken_as_written(number: str) -> None:
    cause, _, plan, _, _ = judged(answer({**MOTOR, "part_number": number}, IMU))
    assert cause is None and plan.components[0].part_number == number


@pytest.mark.parametrize(
    "word",
    ["n/a", "N/A", "none", "None", "NONE", "tbd", "TBD", "Tbd", "unknown", "Unknown", "-", "?"],
)
def test_a_word_that_stands_for_no_number_is_refused_as_a_part_number(word: str) -> None:
    assert _field("part_number") is not None, NOT_BUILT
    cause, detail, plan, _, _ = judged(answer({**MOTOR, "part_number": word}, IMU))
    assert (cause, plan) == ("invalid_plan", None)
    assert "part_number" in detail, detail


@pytest.mark.parametrize("word", ["none", "TBD", "Unknown"])
def test_a_placeholder_is_refused_by_name_whatever_the_pattern_takes(word: str) -> None:
    # These three are plain letters, which the pattern takes: the rule alone refuses them.
    with pytest.raises(ValidationError, match="a placeholder is no part number"):
        Component.model_validate_json(json.dumps({**MOTOR, "part_number": word}))


@pytest.mark.parametrize(
    "number",
    ["/3073", "~3073", "~/3073", "A/../../x", "a\\b", "a..b", "..", "3073..", "a//b", "a  b"],
    ids=repr,
)
def test_a_part_number_no_maker_writes_is_refused(number: str) -> None:
    assert _field("part_number") is not None, NOT_BUILT
    cause, detail, plan, _, _ = judged(answer({**MOTOR, "part_number": number}, IMU))
    assert (cause, plan) == ("invalid_plan", None)
    assert "part_number" in detail, detail


@pytest.mark.parametrize("number", ["a..b", "3073..", "a//b", "A/../x", "a  b"], ids=repr)
def test_a_doubled_mark_is_refused_by_name_whatever_the_pattern_takes(number: str) -> None:
    with pytest.raises(ValidationError, match="no two dots, two slashes or two spaces"):
        Component.model_validate_json(json.dumps({**MOTOR, "part_number": number}))


def test_a_part_number_that_ends_with_space_is_refused_by_name() -> None:
    with pytest.raises(ValidationError, match="neither begins nor ends with space"):
        Component.model_validate_json(json.dumps({**MOTOR, "part_number": "3073 "}))


def test_a_part_with_no_number_leaves_the_field_out_or_null_and_none_is_recorded() -> None:
    assert _field("part_number") is not None, NOT_BUILT
    absent = {key: value for key, value in MOTOR.items() if key != "part_number"}
    for given in (absent, {**absent, "part_number": None}):
        cause, _, plan, _, _ = judged(answer(given, IMU))
        assert cause is None, given
        motor = plan.components[0]
        assert motor.part_number is None
        # Written without the key either way, so the two answers are one plan.
        assert "part_number" not in motor.model_dump(mode="json")
    one = judged(answer(absent, IMU))[2]
    other = judged(answer({**absent, "part_number": None}, IMU))[2]
    assert plan_sha256(one) == plan_sha256(other)


def test_a_plan_s_digest_covers_the_count_and_the_part_number() -> None:
    _, _, one, _, _ = judged(answer(MOTOR, IMU))
    _, _, more, _, _ = judged(answer({**MOTOR, "quantity": {"value": 3, "unit": "1"}}, IMU))
    _, _, other, _, _ = judged(answer({**MOTOR, "part_number": "JGA25-371"}, IMU))
    assert None not in (one, more, other)
    assert len({plan_sha256(one), plan_sha256(more), plan_sha256(other)}) == 3


# --- what is sent ----------------------------------------------------------------------------


@pytest.mark.parametrize("run_roles", [ROLES, DOMAIN_ONLY], ids=", ".join)
def test_the_schema_sent_requires_the_count_and_offers_the_part_number(
    run_roles: tuple[str, ...],
) -> None:
    sent = json.loads(plan_schema(run_roles, BRIEF, parts=True))
    entry = sent["$defs"]["Component"]
    assert "quantity" in entry["required"]
    assert "part_number" in entry["properties"] and "part_number" not in entry["required"]
    # A count is the count's own form and nothing looser: no null stands in for it.
    assert entry["properties"]["quantity"] == {"$ref": "#/$defs/PieceCount"}
    count = sent["$defs"]["PieceCount"]
    assert sorted(count["required"]) == ["unit", "value"]
    assert count["additionalProperties"] is False
    # The one unit is named as a choice of one, and the value as a whole number: its bounds
    # are held by the form the answer is read into, not by the schema.
    assert count["properties"]["unit"] == {"enum": ["1"], "title": "Unit", "type": "string"}
    assert count["properties"]["value"] == {"title": "Value", "type": "integer"}
    number = entry["properties"]["part_number"]["anyOf"][0]
    assert number["pattern"] == r"^[A-Za-z0-9][A-Za-z0-9 ._/+#()_-]{0,63}$"
    assert "how many" in entry["description"] and "part number" in entry["description"]


def _keywords(schema: object, found: set[str], *, names: bool = False) -> set[str]:
    """Every schema keyword in ``schema``: the keys, but for the names of properties and forms."""
    if isinstance(schema, dict):
        for key, value in schema.items():
            if not names:
                found.add(key)
            _keywords(value, found, names=key in ("properties", "$defs", "patternProperties"))
    elif isinstance(schema, list):
        for value in schema:
            _keywords(value, found)
    return found


NUMBERED_BRIEF = "Build a robot.\n\n## Acceptance criteria\n\n1. It stands.\n"


@pytest.mark.parametrize("run_roles", [ROLES, DOMAIN_ONLY], ids=", ".join)
@pytest.mark.parametrize("brief", ["Build a robot.", NUMBERED_BRIEF], ids=["plain", "numbered"])
def test_the_schema_a_run_that_asks_is_sent_uses_no_keyword_a_run_that_does_not_is_sent(
    run_roles: tuple[str, ...], brief: str
) -> None:
    # The binary holds the answer to the schema, and has been sent only the keywords of the
    # schema of a run that does not ask: one it has never read could fail the run's one call.
    asked = _keywords(json.loads(plan_schema(run_roles, brief, parts=True)), set())
    before = _keywords(json.loads(plan_schema(run_roles, brief, parts=False)), set())
    assert asked - before == set()
    assert not {"const", "minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum"} & asked


@pytest.mark.parametrize("run_roles", [ROLES, DOMAIN_ONLY], ids=", ".join)
def test_a_run_that_does_not_ask_is_sent_no_word_of_either(run_roles: tuple[str, ...]) -> None:
    for sent in (plan_schema(run_roles, BRIEF, parts=False), prompt_for(BRIEF, run_roles)):
        assert "part_number" not in sent and "PieceCount" not in sent
        assert "how many the design needs" not in sent


#: The one sentence the prompt gains in a run that asks, per set of roles: its length and
#: digest. The words that ask for the count and the part number are in it and nowhere else,
#: so a change to how they are asked moves these, and what a run is sent with them.
PARTS_SENTENCE_PINS: dict[tuple[str, ...], tuple[int, str]] = {
    DOMAIN_ONLY: (993, "c699b18a6867d7a251e0ce4a5d7348a69b2dee714370237ec9204115d852b932"),
    ROLES: (1042, "a8fbd7ee86a1d320229c121e48061b06dc64b6f6f893930202f63eafda2e94f7"),
}
#: The schema a run that asks is sent, per set of roles and brief: length and digest. A brief
#: that numbers its criteria changes the schema of a run with the integration role alone.
PARTS_SCHEMA_PINS: dict[tuple[tuple[str, ...], str], tuple[int, str]] = {
    (DOMAIN_ONLY, "Build a robot."): (
        5880,
        "addf5849e4ad9b375b287ff765c912f9eb293be9f5ab04913bb7455dca5ad4be",
    ),
    (ROLES, "Build a robot."): (
        7897,
        "9cc22ca0a48cac07329a2c011c480f29660817d197c4ff4c929912ee8c2e8b1a",
    ),
    (ROLES, NUMBERED_BRIEF): (
        7915,
        "5e97520bb3b8ca9954c6fb208438849fc78f8a4c45ca5dc0f0291c8367909518",
    ),
}
ASKED = (
    "how many the design needs, as `quantity` with a whole `value` of at least 1 and the unit "
    "`1`; the maker's part number as `part_number` only where the brief names the part or you "
    "are certain of the number, and otherwise left out, never a guess or a placeholder; "
)


@pytest.mark.parametrize("run_roles", list(PARTS_SENTENCE_PINS), ids=", ".join)
def test_the_sentence_that_asks_for_the_components_is_the_one_pinned(
    run_roles: tuple[str, ...],
) -> None:
    sentence = parts_sentence(run_roles)
    taken = (len(sentence.encode()), hashlib.sha256(sentence.encode()).hexdigest())
    assert taken == PARTS_SENTENCE_PINS[run_roles]


@pytest.mark.parametrize(("run_roles", "brief"), list(PARTS_SCHEMA_PINS), ids=str)
def test_the_schema_a_run_that_asks_is_sent_is_the_one_pinned(
    run_roles: tuple[str, ...], brief: str
) -> None:
    sent = plan_schema(run_roles, brief, parts=True).encode()
    assert (len(sent), hashlib.sha256(sent).hexdigest()) == PARTS_SCHEMA_PINS[(run_roles, brief)]


@pytest.mark.parametrize("run_roles", [ROLES, DOMAIN_ONLY], ids=", ".join)
def test_the_prompt_asks_for_the_count_and_the_part_number_once_in_its_one_sentence(
    run_roles: tuple[str, ...],
) -> None:
    sentence = parts_sentence(run_roles)
    assert sentence.count(ASKED) == 1
    on, off = prompt_for(BRIEF, run_roles, parts=True), prompt_for(BRIEF, run_roles)
    assert on.count(ASKED) == 1
    # The sentence is all the prompt gains: with it taken out, the prompt is the one of a run
    # that does not ask.
    assert on.replace(f"{sentence}\n\n", "") == off
    # What a part on hand states is still asked by name alone, and said to be so of those.
    assert sentence.endswith(
        "Of those quantities give names only, never values: the person states them."
    )


# --- a list recorded before ------------------------------------------------------------------


def test_a_component_recorded_before_reads_and_is_written_back_as_it_was() -> None:
    for old in (OLD_MOTOR, OLD_IMU):
        read = Component.model_validate_json(json.dumps(old))
        assert getattr(read, "quantity", NOT_BUILT) is None
        assert getattr(read, "part_number", NOT_BUILT) is None
        assert read.model_dump(mode="json") == old
        # The very text: the same keys in the same order, and no key for what is absent.
        assert read.model_dump_json() == json.dumps(old, separators=(",", ":"))


def test_a_plan_recorded_before_keeps_its_digest() -> None:
    assert _field("quantity") is not None, NOT_BUILT
    plan = PartsPlan.model_validate_json(json.dumps(answer(OLD_MOTOR, OLD_IMU)))
    assert len(plan_module.plan_bytes(plan)) == OLD_PLAN_BYTES
    assert plan_sha256(plan) == OLD_PLAN_SHA256


def test_a_list_recorded_before_has_no_problem_as_a_recorded_list() -> None:
    assert _field("quantity") is not None, NOT_BUILT
    old = _components(OLD_MOTOR, OLD_IMU)
    # The rules a recorded line is held to on its way back in never ask for a count.
    assert component_list_problems(("iface.drive",), old) == []


def _decomposed(run_dir: Path) -> dict[str, Any]:
    return next(one for one in log_of(run_dir) if one["kind"] == "decomposed")


def test_a_decomposition_s_line_written_before_reads_and_is_written_back_as_it_was(
    tmp_path: Path,
) -> None:
    assert _field("quantity") is not None, NOT_BUILT
    # The rig's components are as a plan listed them before: no count, no part number.
    line = _decomposed(started(tmp_path / "run").run_dir)
    assert all("quantity" not in one and "part_number" not in one for one in line["components"])
    read = Decomposed.model_validate_json(json.dumps(line))
    assert read.components == COMPONENTS
    assert all(one.quantity is None and one.part_number is None for one in read.components)
    assert json.loads(read.model_dump_json()) == line


def test_a_decomposition_s_line_carries_the_count_and_the_part_number(tmp_path: Path) -> None:
    assert _field("quantity") is not None, NOT_BUILT
    motor, imu, bracket = COMPONENTS
    listed = (
        motor.model_copy(
            update={
                "quantity": plan_module.PieceCount(value=2, unit="1"),
                "part_number": "JGA25-370",
            }
        ),
        imu.model_copy(update={"quantity": plan_module.PieceCount(value=1, unit="1")}),
        bracket,
    )
    line = _decomposed(started(tmp_path / "run", components=listed).run_dir)
    first, second, third = line["components"]
    assert first["quantity"] == {"value": 2, "unit": "1"} and first["part_number"] == "JGA25-370"
    assert second["quantity"] == {"value": 1, "unit": "1"} and "part_number" not in second
    assert "quantity" not in third and "part_number" not in third
    read = Decomposed.model_validate_json(json.dumps(line))
    assert read.components == listed
    assert json.loads(read.model_dump_json()) == line


@pytest.mark.parametrize(
    "quantity", [2, {"value": 0, "unit": "1"}, {"value": 2, "unit": "kg"}], ids=str
)
def test_a_recorded_line_s_count_is_held_to_the_same_form(tmp_path: Path, quantity: object) -> None:
    assert _field("quantity") is not None, NOT_BUILT
    line = _decomposed(started(tmp_path / "run").run_dir)
    line["components"][0]["quantity"] = quantity
    with pytest.raises(ValidationError, match="quantity"):
        Decomposed.model_validate_json(json.dumps(line))


# --- the bill of materials' lines ------------------------------------------------------------


def _lines(components: tuple[Component, ...], choices: dict[str, PartChoice]) -> Any:  # noqa: ANN401
    reader = getattr(parts_module, "planned_bom_lines", None)
    assert reader is not None, NOT_BUILT
    held = MappingProxyType(
        {
            node: Choice(choice=choice, declared=MappingProxyType({}))
            for node, choice in choices.items()
        }
    )
    return reader(components, held)


def _components(*entries: dict[str, Any]) -> tuple[Component, ...]:
    return tuple(Component.model_validate_json(json.dumps(one)) for one in entries)


BATTERY: dict[str, Any] = {
    "node": "electrical.battery",
    "domain": "electrical",
    "role": "electrical",
    "label": "Battery pack",
    "own": [],
    "shared": [],
    "quantity": {"value": 1, "unit": "1"},
    "part_number": "NCR18650B",
}
BRACKET: dict[str, Any] = {
    "node": "mechanical.bracket",
    "domain": "mechanical",
    "role": "mechanical",
    "label": "Motor bracket",
    "own": [],
    "shared": [],
    "quantity": {"value": 2, "unit": "1"},
}


def test_the_lines_of_a_plan_with_components_carry_each_count_and_part_number() -> None:
    listed = _components(MOTOR, IMU, BATTERY, BRACKET)
    lines = _lines(
        listed,
        {
            "control.motor_left": "find",
            "firmware.imu": "find",
            "electrical.battery": "find",
            "mechanical.bracket": "find",
        },
    )
    assert [
        (one.node, one.domain, one.label, one.quantity and one.quantity.value, one.part_number)
        for one in lines
    ] == [
        ("control.motor_left", "control", "Left drive motor", 2, "JGA25-370"),
        ("firmware.imu", "firmware", "IMU", 1, None),
        ("electrical.battery", "electrical", "Battery pack", 1, "NCR18650B"),
        ("mechanical.bracket", "mechanical", "Motor bracket", 2, None),
    ]
    assert all(one.quantity.unit == "1" for one in lines)


def test_a_part_a_person_has_or_makes_is_no_line_and_neither_is_one_not_decided() -> None:
    listed = _components(MOTOR, IMU, BATTERY, BRACKET)
    lines = _lines(
        listed,
        {"control.motor_left": "have", "electrical.battery": "find", "mechanical.bracket": "make"},
    )
    assert [one.node for one in lines] == ["electrical.battery"]
    assert _lines(listed, {}) == ()


def test_the_lines_are_in_the_plan_s_order_whatever_the_order_of_the_choices() -> None:
    listed = _components(BRACKET, BATTERY, MOTOR)
    choices: dict[str, PartChoice] = {"control.motor_left": "find", "electrical.battery": "find"}
    assert [one.node for one in _lines(listed, choices)] == [
        "electrical.battery",
        "control.motor_left",
    ]
    backwards = dict(reversed(list(choices.items())))
    assert _lines(listed, backwards) == _lines(listed, choices)


def test_the_lines_of_a_plan_recorded_before_are_the_same_lines_without_a_count_or_a_number() -> (
    None
):
    old = _components(OLD_MOTOR, OLD_IMU)
    lines = _lines(old, {"control.motor_left": "find", "firmware.imu": "have"})
    assert [(one.node, one.domain, one.label) for one in lines] == [
        ("control.motor_left", "control", "Left drive motor")
    ]
    # Never a guessed count: a line the plan gave none for says so by holding none.
    assert lines[0].quantity is None and lines[0].part_number is None


def test_a_run_recorded_before_replays_and_its_lines_are_the_ones_the_check_reads_today() -> None:
    # A whole recorded log, decomposed before a plan said how many, replayed to its release.
    state = replay(parse_events(EVENT_LOG, log="fixture"))
    assert state.components and all(one.quantity is None for one in state.components)
    reader = getattr(parts_module, "planned_bom_lines", None)
    assert reader is not None, NOT_BUILT
    lines = reader(state.components, parts_choices(state))
    checked = lines_of(state)
    assert checked, "the fixture's run leaves a part to find"
    assert [(one.node, one.domain, one.label) for one in lines] == [
        (one.node, one.domain, one.label) for one in checked
    ]
    assert all(one.quantity is None and one.part_number is None for one in lines)
