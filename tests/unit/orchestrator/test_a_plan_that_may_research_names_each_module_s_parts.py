"""A plan that may research names, for every module, the parts and standards it rests on.

ARCH-021: research is triggered where a module rests on a component or a standard the
knowledge layer does not cover, and code decides which: so the plan must name them. Only a run
that may research is asked to, and only its plan carries the names (``named_parts``): one entry
for every module of the plan, each with the module's name and the names it gives, each by the
maker's part number, the product name or the standard's designation.

- The request grows by exactly one sentence and by the field in the schema, required, and by
  nothing else; each of the four forms a plan has gains the field and stays the form it was.
- The answer is untrusted input: an entry for a module the plan does not have, a module with
  no entry or two, a name given twice in one module, more names than the bounds allow, a name
  that is empty, too long, more than one line or spaced at an end, and a name that is a bare
  number (every quantity is a value with its unit, so a number alone is never a name) are each
  refused before anything is dispatched.
- The names are covered by the plan's digest, so the plan reviewed is the plan that names them.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import plan_call_rig
import pytest
from knowledge_fixture import build_fixture_library
from pydantic import ValidationError

from physgate import roles
from physgate.orchestrator.decompose import (
    NAMED_PARTS_SENTENCE,
    PLANNER_LIBRARY_BEGIN,
    IntegratedPartsPlan,
    IntegratedPartsResearchPlan,
    IntegratedPlan,
    IntegratedResearchPlan,
    ModuleParts,
    Outcome,
    PartsPlan,
    PartsResearchPlan,
    Plan,
    ReplanFindings,
    ResearchPlan,
    judge,
    plan_model,
    plan_problems,
    plan_schema,
    plan_sha256,
    prompt_a_run_sends,
    prompt_for,
    replan_prompt,
    retry_prompt,
)
from physgate.orchestrator.plan import (
    named_part_problems,
    part_key,
    plan_bytes,
)

pytestmark = pytest.mark.usefixtures("no_law_table")

BRIEF = (
    "Build a two-wheeled balancing robot.\n\n"
    "## Acceptance criteria\n\n"
    "1. It stands upright for 60 s.\n"
    "2. It recovers from a 5 N push.\n"
    "3. It reports its tilt at 100 Hz.\n"
)
DOMAIN = ("control", "firmware")
INTEGRATED = ("control", "firmware", "integration")
MODEL = "claude-opus-5-5"
#: The bounds, written here and not read from the code: the longest name, the most names one
#: module gives, and the most names a plan gives.
NAME_MOST = 120
MODULE_MOST = 12
PLAN_MOST = 40


def _module(name: str, role: str) -> dict[str, str]:
    lines = "".join(f"{i}. Criterion {i} holds.\n" for i in range(1, 4))
    spec = f"Do the work.\n\n## Acceptance criteria\n\n{lines}"
    return {"name": name, "role": role, "module_dir": f"modules/{name}", "spec": spec}


NODE: dict[str, Any] = {
    "id": "iface.drive",
    "kind": "interface",
    "domain": "control",
    "owner_role": "control",
    "quantities": {"v": {"value": 12, "unit": "V", "source": "brief", "written_by": "control"}},
    "requirements": [],
    "constrains": [],
    "model": None,
    "geometry_hash": "sha256:0",
    "updated": "2026-10-23T00:00:00Z",
}
ANSWER: dict[str, Any] = {
    "modules": [_module("drive", "control"), _module("fw", "firmware")],
    "interface_nodes": [NODE],
}
LISTS: dict[str, Any] = {
    "interface_consumers": [{"interface": "iface.drive", "consumers": ["fw"]}],
    "system_requirements": [
        {"requirement": "2", "contributing": [{"module": "fw", "criterion": "2"}]},
    ],
}
COMPONENTS: list[dict[str, Any]] = [
    {
        "node": "parts.motor",
        "domain": "electrical",
        "role": "control",
        "label": "Drive motor",
        "own": ["mass"],
        "shared": [],
        "quantity": {"value": 2, "unit": "1"},
        "part_number": "MG996R",
    }
]
NAMED: list[dict[str, Any]] = [
    {"module": "drive", "parts": ["DRV8833", "MG996R", "IEC 61800-5-1"]},
    {"module": "fw", "parts": []},
]

#: Each form: the roles, the parts flag, the answer without the names, the form a run that does
#: not research reads it as, and the form a run that researches reads it as.
FORMS: dict[str, tuple[tuple[str, ...], bool, dict[str, Any], type[Plan], type[Plan]]] = {
    "plain": (DOMAIN, False, ANSWER, Plan, ResearchPlan),
    "integrated": (INTEGRATED, False, {**ANSWER, **LISTS}, IntegratedPlan, IntegratedResearchPlan),
    "parts": (DOMAIN, True, {**ANSWER, "components": COMPONENTS}, PartsPlan, PartsResearchPlan),
    "integrated and parts": (
        INTEGRATED,
        True,
        {**ANSWER, **LISTS, "components": COMPONENTS},
        IntegratedPartsPlan,
        IntegratedPartsResearchPlan,
    ),
}


@pytest.fixture(autouse=True)
def sizing_registered(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(roles.ROLES, roles.SIZING.name, roles.SIZING)


def _named(answer: dict[str, Any], named: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    return {
        **copy.deepcopy(answer),
        "named_parts": copy.deepcopy(NAMED if named is None else named),
    }


#: How the form refuses a name: its length, its pattern, or a number where a name goes.
REFUSED_NAME = frozenset(
    {"string_too_short", "string_too_long", "string_pattern_mismatch", "value_error"}
)


def _entry(given: dict[str, Any]) -> ModuleParts:
    """An entry read as the answer is read: from its JSON, strictly."""
    return ModuleParts.model_validate_json(json.dumps(given))


def _read(form: str, named: list[dict[str, Any]] | None = None) -> Plan:
    run_roles, parts, answer, _, _ = FORMS[form]
    model = plan_model(run_roles, parts=parts, research=True)
    return model.model_validate_json(json.dumps(_named(answer, named)))


def _result(answer: dict[str, Any]) -> dict[str, Any]:
    return {
        "type": "result",
        "subtype": "success",
        "is_error": False,
        "terminal_reason": "completed",
        "num_turns": 2,
        "structured_output": answer,
    }


def _judged(form: str, answer: dict[str, Any]) -> tuple[str | None, str, Plan | None]:
    run_roles, parts, _, _, _ = FORMS[form]
    cause, detail, plan, _, _ = judge(
        _result(answer),
        exit_code=0,
        timed_out=False,
        model=MODEL,
        roles=run_roles,
        answered=frozenset({MODEL}),
        brief=BRIEF,
        parts=parts,
        research=True,
    )
    return cause, detail, plan


# --- The form ---------------------------------------------------------------------------------


@pytest.mark.parametrize("form", sorted(FORMS))
def test_each_form_gains_the_named_parts_and_stays_the_form_it_was(form: str) -> None:
    run_roles, parts, _, before, after = FORMS[form]
    model = plan_model(run_roles, parts=parts, research=True)
    assert model is after
    assert issubclass(model, before) and issubclass(model, ResearchPlan)
    plan = _read(form)
    assert isinstance(plan, before)
    assert isinstance(plan, ResearchPlan) and plan.named_parts[0].parts[0] == "DRV8833"


@pytest.mark.parametrize("form", sorted(FORMS))
def test_the_schema_is_the_one_without_research_and_the_one_required_field(form: str) -> None:
    run_roles, parts, _, _, _ = FORMS[form]
    before = json.loads(plan_schema(run_roles, BRIEF, parts=parts))
    after = json.loads(plan_schema(run_roles, BRIEF, parts=parts, research=True))
    assert "named_parts" in after["required"]
    entry = after["$defs"].pop("ModuleParts")
    after["properties"].pop("named_parts")
    after["required"].remove("named_parts")
    assert after == before
    assert entry["required"] == ["module", "parts"]
    assert entry["additionalProperties"] is False
    names = entry["properties"]["parts"]
    assert names["maxItems"] == MODULE_MOST
    assert names["items"]["type"] == "string"
    assert names["items"]["maxLength"] == NAME_MOST
    assert names["items"]["minLength"] == 1


@pytest.mark.parametrize("form", sorted(FORMS))
def test_the_names_are_names_and_hold_no_quantity(form: str) -> None:
    # Every quantity of the design is a value with its unit (a bare number is a schema error):
    # the entry holds names only, so it has no number anywhere to give without a unit.
    run_roles, parts, _, _, _ = FORMS[form]
    schema = json.loads(plan_schema(run_roles, BRIEF, parts=parts, research=True))
    entry = json.dumps(schema["$defs"]["ModuleParts"])
    assert '"number"' not in entry and '"integer"' not in entry
    assert set(ModuleParts.model_fields) == {"module", "parts"}


# --- The prompt -------------------------------------------------------------------------------


@pytest.mark.parametrize("form", sorted(FORMS))
def test_the_prompt_gains_the_one_sentence_and_nothing_else(form: str) -> None:
    run_roles, parts, _, _, _ = FORMS[form]
    before = prompt_for(BRIEF, list(run_roles), parts=parts)
    after = prompt_for(BRIEF, list(run_roles), parts=parts, research=True)
    added = [p for p in after.split("\n\n") if p not in before.split("\n\n")]
    assert added == [NAMED_PARTS_SENTENCE]
    assert after.replace(NAMED_PARTS_SENTENCE + "\n\n", "", 1) == before
    # Last of the added sentences, before the closing instruction and the brief.
    assert after.index(NAMED_PARTS_SENTENCE) < after.index("Answer by calling StructuredOutput")


def test_the_sentence_is_one_sentence_that_names_the_field_and_both_kinds_of_name() -> None:
    assert NAMED_PARTS_SENTENCE.count(". ") == 0 and NAMED_PARTS_SENTENCE.endswith(".")
    for words in ("`named_parts`", "`parts`", "part number", "standard", "designation", "empty"):
        assert words in NAMED_PARTS_SENTENCE, words


def test_the_prompt_a_run_sends_holds_the_sentence_before_its_library_section(
    tmp_path: Path,
) -> None:
    library = build_fixture_library(tmp_path / "library")
    before = prompt_a_run_sends(BRIEF, list(DOMAIN), library=library, token_ceiling=None)
    after = prompt_a_run_sends(
        BRIEF, list(DOMAIN), library=library, token_ceiling=None, research=True
    )
    assert NAMED_PARTS_SENTENCE in after and PLANNER_LIBRARY_BEGIN in after
    assert after.index(NAMED_PARTS_SENTENCE) < after.index(PLANNER_LIBRARY_BEGIN)
    assert after.replace(NAMED_PARTS_SENTENCE + "\n\n", "", 1) == before


def test_a_re_plan_and_a_retry_ask_for_the_names_as_the_first_call_did() -> None:
    plan = _read("plain")
    findings = ReplanFindings(text="The review's finding: too coarse.", lacks_input=False)
    told = replan_prompt(BRIEF, list(DOMAIN), plan, findings, research=True)
    assert told.startswith(prompt_for(BRIEF, list(DOMAIN), research=True))
    assert "named_parts" in told.split(NAMED_PARTS_SENTENCE, 1)[1]  # the quoted plan's names
    refused = Outcome(
        session_id="s",
        ok=False,
        cause="schema_refused",
        detail="interface node 'iface.drive''s v: write it as V",
        plan=None,
        usage=(),
        model=None,
        num_turns=1,
    )
    again = retry_prompt(BRIEF, list(DOMAIN), None, refused, research=True)
    assert again is not None
    assert again.startswith(prompt_for(BRIEF, list(DOMAIN), research=True))


@pytest.mark.parametrize("parts", [False, True], ids=["parts not asked", "parts asked"])
def test_the_call_sends_the_sentence_and_the_field_and_reads_the_names_with_one_switch(
    parts: bool, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    form = "parts" if parts else "plain"
    called = plan_call_rig.call(
        monkeypatch, tmp_path, BRIEF, DOMAIN, _named(FORMS[form][2]), parts=parts, research=True
    )
    assert called.stdin == prompt_for(BRIEF, list(DOMAIN), parts=parts, research=True)
    assert called.schema == plan_schema(DOMAIN, BRIEF, parts=parts, research=True)
    assert called.outcome.ok, called.outcome.detail
    assert type(called.outcome.plan) is FORMS[form][4]


# --- The answer -------------------------------------------------------------------------------


@pytest.mark.parametrize("form", sorted(FORMS))
def test_an_answer_with_the_names_is_a_plan_of_the_researching_form(form: str) -> None:
    cause, detail, plan = _judged(form, _named(FORMS[form][2]))
    assert cause is None, detail
    assert type(plan) is FORMS[form][4]


@pytest.mark.parametrize("form", sorted(FORMS))
def test_an_answer_without_the_names_is_refused_where_research_asked_for_them(form: str) -> None:
    cause, detail, plan = _judged(form, copy.deepcopy(FORMS[form][2]))
    assert (cause, plan) == ("invalid_plan", None)
    assert "named_parts" in detail


@pytest.mark.parametrize("form", sorted(FORMS))
def test_the_plan_s_digest_covers_the_names(form: str) -> None:
    plan = _read(form)
    changed = copy.deepcopy(NAMED)
    changed[0]["parts"][0] = "DRV8835"
    other = _read(form, changed)
    assert plan_sha256(plan) != plan_sha256(other)
    assert json.loads(plan_bytes(plan))["named_parts"] == NAMED
    run_roles, parts, answer, _, _ = FORMS[form]
    without = plan_model(run_roles, parts=parts).model_validate_json(json.dumps(answer))
    assert plan_sha256(plan) != plan_sha256(without)


def _problems(form: str, named: list[dict[str, Any]]) -> list[str]:
    return plan_problems(_read(form, named), FORMS[form][0], BRIEF)


@pytest.mark.parametrize("form", sorted(FORMS))
def test_a_valid_list_has_no_problem_and_one_name_may_serve_two_modules(form: str) -> None:
    assert _problems(form, NAMED) == []
    both = [{"module": "drive", "parts": ["MG996R"]}, {"module": "fw", "parts": ["MG996R"]}]
    assert _problems(form, both) == []


@pytest.mark.parametrize("form", sorted(FORMS))
@pytest.mark.parametrize(
    ("named", "said"),
    [
        (
            [*NAMED, {"module": "steer", "parts": []}],
            "named_parts names 'steer', which is no module of the plan",
        ),
        ([NAMED[0]], "module 'fw' has no named_parts entry"),
        (
            [*NAMED, {"module": "fw", "parts": []}],
            "module 'fw' has more than one named_parts entry",
        ),
        (
            [{"module": "drive", "parts": ["DRV8833", "drv8833"]}, NAMED[1]],
            "module 'drive' names 'drv8833' more than once",
        ),
        (
            [{"module": "drive", "parts": ["IEC  61800", "iec 61800"]}, NAMED[1]],
            "module 'drive' names 'iec 61800' more than once",
        ),
        (
            # The full-width form of the same letters and digits.
            [{"module": "drive", "parts": ["DRV8833", "ＤＲＶ８８３３"]}, NAMED[1]],
            "module 'drive' names 'drv8833' more than once",
        ),
    ],
    ids=["unknown module", "module left out", "module twice", "case", "space", "width"],
)
def test_a_list_that_does_not_fit_the_plan_is_refused(
    form: str, named: list[dict[str, Any]], said: str
) -> None:
    assert said in _problems(form, named)


def test_the_plan_names_no_more_than_its_bound_in_all() -> None:
    full = [f"PART-{i:03d}" for i in range(MODULE_MOST)]
    modules = [_module(f"m{i}", "control") for i in range(4)]
    answer = {"modules": modules, "interface_nodes": [NODE]}
    at_most = [{"module": f"m{i}", "parts": full[: PLAN_MOST // 4]} for i in range(4)]
    over = [*at_most[:-1], {"module": "m3", "parts": full[: PLAN_MOST // 4 + 1]}]
    assert sum(len(e["parts"]) for e in at_most) == PLAN_MOST
    model = plan_model(DOMAIN, research=True)
    fits = model.model_validate_json(json.dumps({**answer, "named_parts": at_most}))
    assert plan_problems(fits, DOMAIN, BRIEF) == []
    past = model.model_validate_json(json.dumps({**answer, "named_parts": over}))
    assert plan_problems(past, DOMAIN, BRIEF) == [
        f"the plan names {PLAN_MOST + 1} parts and standards; at most {PLAN_MOST} are allowed"
    ]


@pytest.mark.parametrize(
    "name",
    [
        "",
        "x" * (NAME_MOST + 1),
        " DRV8833",
        "DRV8833 ",
        "DRV\n8833",
        "DRV\t8833",
        "DRV8833\u007f",
        "5",
        "-12",
        "3.3",
        "0,5",
        ".5",
        "1e3",
        "+2.5E-3",
    ],
    ids=[
        "empty",
        "too long",
        "space before",
        "space after",
        "two lines",
        "tab",
        "delete",
        "a whole number",
        "a negative number",
        "a decimal",
        "a decimal comma",
        "a leading point",
        "an exponent",
        "a signed exponent",
    ],
)
def test_a_name_that_is_no_name_is_refused_by_the_form(name: str) -> None:
    with pytest.raises(ValidationError) as caught:
        _entry({"module": "drive", "parts": [name]})
    (error,) = caught.value.errors()
    # A name's own bounds are held per name; a bare number by the list's check of each name.
    assert error["loc"] in {("parts", 0), ("parts",)}
    assert error["type"] in REFUSED_NAME, error
    given = _named(ANSWER, [{"module": "drive", "parts": [name]}, NAMED[1]])
    cause, _, plan = _judged("plain", given)
    assert (cause, plan) == ("invalid_plan", None)


@pytest.mark.parametrize(
    "name",
    [
        "1N4148",
        "DRV8833PWPR",
        "IEC 61800-5-1:2016",
        "ISO 4762 M3x8",
        "ESP32-S3-WROOM-1",
        "Raspberry Pi Pico W",
        "10 kΩ NTC thermistor",
        "x" * NAME_MOST,
        "2N2222",
    ],
)
def test_a_name_a_part_or_a_standard_is_known_by_is_taken(name: str) -> None:
    assert _entry({"module": "drive", "parts": [name]}).parts == (name,)


def test_one_module_gives_no_more_names_than_its_bound() -> None:
    names = [f"PART-{i}" for i in range(MODULE_MOST + 1)]
    with pytest.raises(ValidationError) as caught:
        _entry({"module": "drive", "parts": names})
    assert [e["type"] for e in caught.value.errors()] == ["too_long"]
    _entry({"module": "drive", "parts": names[:-1]})


def test_the_module_is_named_as_the_plan_names_a_module() -> None:
    with pytest.raises(ValidationError) as caught:
        _entry({"module": "Drive", "parts": []})
    assert [e["type"] for e in caught.value.errors()] == ["string_pattern_mismatch"]


def test_names_are_compared_by_width_case_and_spacing_and_nothing_else() -> None:
    assert part_key("  IEC 61800 ") == "iec 61800"
    assert part_key("ＤRV") == "drv"
    assert part_key("DRV8833") != part_key("DRV-8833")
    assert part_key("DRV8833") != part_key("DRV8833PWPR")


def test_the_list_s_rules_are_checked_without_the_plan_too() -> None:
    entries = [_entry(e) for e in NAMED]
    assert named_part_problems(["drive", "fw"], entries) == []
    assert named_part_problems(["drive"], entries) == [
        "named_parts names 'fw', which is no module of the plan"
    ]
