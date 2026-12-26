"""The decomposition's answer is read, judged and validated by code, never trusted."""

from __future__ import annotations

import json
from typing import Any

import pytest

from physgate.orchestrator.decompose import (
    SPEC_MAX_CHARS,
    Plan,
    judge,
    mint_id,
    plan_problems,
    plan_schema,
    prompt_for,
    read_stream,
    schema_refusal,
)

NODE: dict[str, Any] = {
    "id": "power.bus",
    "kind": "interface",
    "domain": "electrical",
    "owner_role": "electrical",
    "quantities": {"v": {"value": 12, "unit": "V", "source": "brief", "written_by": "electrical"}},
    "requirements": [],
    "constrains": [],
    "model": None,
    "geometry_hash": "sha256:0",
    "updated": "2026-09-26T00:00:00Z",
}


def module(name: str, module_dir: str, role: str = "electrical") -> dict[str, str]:
    return {"name": name, "role": role, "module_dir": module_dir, "spec": "do it"}


def plan(modules: list[dict[str, str]], nodes: list[dict[str, Any]] | None = None) -> Plan:
    return Plan.model_validate_json(
        json.dumps({"modules": modules, "interface_nodes": nodes or [NODE]})
    )


def result(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "type": "result",
        "subtype": "success",
        "is_error": False,
        "terminal_reason": "completed",
        "num_turns": 2,
        "modelUsage": {"claude-sonnet-5": {}},
        "structured_output": {
            "modules": [module("power", "modules/power")],
            "interface_nodes": [NODE],
        },
    }
    base.update(overrides)
    return base


PINNED = frozenset({"claude-sonnet-5"})
#: The brief every answer here was planned from; it numbers no criteria.
BRIEF = "Build a robot."


def test_a_valid_answer_is_a_plan() -> None:
    cause, _, got, model, turns = judge(
        result(),
        exit_code=0,
        timed_out=False,
        model="claude-sonnet-5",
        roles=["electrical"],
        answered=PINNED,
        brief=BRIEF,
    )
    assert cause is None and got is not None and model == "claude-sonnet-5" and turns == 2


@pytest.mark.parametrize(
    ("overrides", "exit_code", "cause"),
    [
        ({"structured_output": None}, 0, "no_structured_output"),
        ({"answered": frozenset({"claude-haiku-4-5-20251001"})}, 0, "model_mismatch"),
        ({"answered": frozenset()}, 0, "model_mismatch"),
        (
            {"answered": frozenset({"claude-sonnet-5", "claude-haiku-4-5-20251001"})},
            0,
            "model_mismatch",
        ),
        ({"terminal_reason": "max_turns", "is_error": True}, 1, "turn_limit"),
        ({"terminal_reason": "api_error", "is_error": True}, 1, "api_error"),
        (
            {"terminal_reason": "api_error", "is_error": True, "api_error_status": 401},
            1,
            "credential_refused",
        ),
        ({"structured_output": {"modules": []}}, 0, "invalid_plan"),
        (
            {
                "structured_output": {
                    "modules": [module("p", "modules/p")],
                    "interface_nodes": [{**NODE, "quantities": {"v": {"value": 12}}}],
                }
            },
            0,
            "invalid_plan",
        ),
    ],
    ids=[
        "success with no plan",
        "answered by another model",
        "no model named",
        "answered partly by another model",
        "the turn limit",
        "an API error",
        "a refused credential",
        "an empty plan",
        "a bare number in an interface",
    ],
)
def test_an_answer_that_is_not_a_usable_plan_fails(
    overrides: dict[str, Any], exit_code: int, cause: str
) -> None:
    fields = dict(overrides)
    answered = fields.pop("answered", PINNED)
    got = judge(
        result(**fields),
        exit_code=exit_code,
        timed_out=False,
        model="claude-sonnet-5",
        roles=["electrical"],
        answered=answered,
        brief=BRIEF,
    )
    assert got[0] == cause and got[2] is None


def test_no_result_and_the_wall_clock_are_failures_with_their_cause() -> None:
    none: frozenset[str] = frozenset()
    got = judge(
        None, exit_code=-9, timed_out=False, model="m-1", roles=[], answered=none, brief=BRIEF
    )
    assert got[0] == "no_result"
    got = judge(
        None, exit_code=None, timed_out=True, model="m-1", roles=[], answered=none, brief=BRIEF
    )
    assert got[0] == "wall_clock"


@pytest.mark.parametrize(
    ("modules", "nodes", "problem"),
    [
        ([module("a", "modules/a"), module("a", "modules/b")], None, "share a name"),
        ([module("a", "modules/a", role="control")], None, "no model for"),
        ([module("a", "modules/../../outside")], None, "outside"),
        ([module("a", "modules/a"), module("b", "modules/a/b")], None, "overlap"),
        ([module("a", "modules/power"), module("b", "modules/Power")], None, "overlap"),
        ([module("a", "modules/a"), module("b", "MODULES/a/b")], None, "overlap"),
        ([module("a", "Modules/A"), module("b", "modules/a/b")], None, "overlap"),
        ([module("a", "modules/a"), module("b", "modules/./a/")], None, "overlap"),
        ([module("a", "modules/a")], [NODE, NODE], "share an id"),
        ([module("a", "modules/a")], [{**NODE, "kind": "component"}], "not an interface"),
        ([module("a", "modules/a")], [{**NODE, "owner_role": "control"}], "no module has"),
    ],
    ids=[
        "two modules, one name",
        "a role with no model",
        "a directory leaving the repository",
        "nested module directories",
        "two directories that differ only in case",
        "a directory nested in one that differs only in case",
        "a directory in capitals holding one in lower case",
        "one directory spelled two ways",
        "two nodes, one id",
        "a node that is no interface",
        "an interface owned by nobody's role",
    ],
)
def test_what_the_schema_cannot_say_is_checked_by_code(
    modules: list[dict[str, str]], nodes: list[dict[str, Any]] | None, problem: str
) -> None:
    found = plan_problems(plan(modules, nodes), ["electrical"], BRIEF)
    assert any(problem in p for p in found), found


@pytest.mark.parametrize(
    ("first", "second"),
    [
        ("modules/Power", "modules/Brake"),
        ("modules/a/x", "modules/A/y"),
        ("modules/power", "modules/power_stage"),
        ("modules/Power", "modules/power-stage"),
    ],
    ids=[
        "different names",
        "siblings under one directory spelled two ways",
        "one name beginning with the other",
        "one name beginning with the other, in other case",
    ],
)
def test_directories_that_differ_in_more_than_case_are_still_apart(first: str, second: str) -> None:
    found = plan_problems(plan([module("a", first), module("b", second)]), ["electrical"], BRIEF)
    assert not any("overlap" in p for p in found), found


@pytest.mark.parametrize(
    "module_dir", ["modules/.git", "modules/x/.GIT", "modules/.Git/hooks", "modules/a/.git/b"]
)
def test_a_directory_with_a_git_component_is_refused(module_dir: str) -> None:
    # Git records no path with a component named .git, in any case: what a session wrote
    # there would never reach its commit, and the module's work would be lost unseen.
    found = plan_problems(plan([module("a", module_dir)]), ["electrical"], BRIEF)
    assert any(p.startswith("module 'a' ") and "a .git component" in p for p in found), found


@pytest.mark.parametrize("module_dir", ["modules/x.git", "modules/git"])
def test_a_directory_whose_name_only_holds_git_is_not(module_dir: str) -> None:
    assert plan_problems(plan([module("a", module_dir)]), ["electrical"], BRIEF) == []


@pytest.mark.parametrize("module_dir", ["modules/.github", "modules/.gitkeep/a"])
def test_a_hidden_directory_is_refused_as_hidden_and_not_as_git_s_own(module_dir: str) -> None:
    # Git would record it; the readers of a run's design files take no hidden name, and would
    # leave the module out.
    (found,) = plan_problems(plan([module("a", module_dir)]), ["electrical"], BRIEF)
    assert "begins with a dot" in found and "a .git component" not in found


def test_usage_is_counted_once_per_message_and_garbage_lines_are_skipped() -> None:
    usage = {"input_tokens": 10, "output_tokens": 5}
    lines = [
        json.dumps({"type": "assistant", "message": {"id": "m1", "usage": usage, "model": "m-1"}}),
        json.dumps({"type": "assistant", "message": {"id": "m1", "usage": usage, "model": "m-1"}}),
        "not json at all",
        json.dumps(["a", "list"]),
        json.dumps({"type": "result", "num_turns": 2}),
    ]
    got_result, got_usage, got_models = read_stream("\n".join(lines))
    assert got_models == frozenset({"m-1"})
    assert got_result == {"type": "result", "num_turns": 2}
    assert [(u.message_id, u.usage.input_tokens) for u in got_usage] == [("m1", 10)]


def test_ids_are_minted_from_the_seed_not_chosen_by_the_model() -> None:
    assert mint_id(7, 0, "power") == mint_id(7, 0, "power")
    assert mint_id(7, 0, "power") != mint_id(8, 0, "power")
    assert mint_id(7, 0, "power") != mint_id(7, 1, "power")
    assert mint_id(7, 0, "power").startswith("power-")


def test_the_prompt_is_a_template_around_the_brief() -> None:
    text = prompt_for("Build a robot.", ["electrical", "control"])
    assert text.endswith("Brief:\nBuild a robot.\n")
    assert "Roles available: control, electrical." in text
    assert prompt_for("Build a robot.", ["control", "electrical"]) == text


def test_the_schema_the_binary_holds_the_answer_to_is_the_plans() -> None:
    schema = json.loads(plan_schema(["electrical"]))
    assert set(schema["properties"]) == {"modules", "interface_nodes"}
    assert schema["additionalProperties"] is False


@pytest.mark.parametrize("module_dir", ["../outside", ".physgate/specs", "/abs", ""])
def test_the_schema_itself_refuses_a_directory_that_starts_outside(module_dir: str) -> None:
    with pytest.raises(ValueError):
        plan([module("a", module_dir)])


def test_a_specification_is_bounded_but_takes_a_reviewable_one_whole() -> None:
    reviewable = {**module("control", "modules/control"), "spec": "x" * 22_285}
    assert plan([reviewable]).modules[0].spec == "x" * 22_285
    assert SPEC_MAX_CHARS == 32_768
    at_limit = {**reviewable, "spec": "x" * SPEC_MAX_CHARS}
    assert len(plan([at_limit]).modules[0].spec) == SPEC_MAX_CHARS
    with pytest.raises(ValueError, match="32768"):
        plan([{**reviewable, "spec": "x" * (SPEC_MAX_CHARS + 1)}])
    schema = json.loads(plan_schema(["electrical"]))
    planned = schema["$defs"]["PlannedModule"]["properties"]["spec"]
    assert planned["maxLength"] == SPEC_MAX_CHARS  # the binary holds the model to it too


# The refusal event as the real binary wrote it (2.1.272, real API, 26.09.2026),
# with its ids shortened.
REAL_REFUSAL = json.dumps(
    {
        "type": "user",
        "message": {
            "role": "user",
            "content": [
                {
                    "type": "tool_result",
                    "content": "Output does not match required schema: root: must have required "
                    "property 'modules', root: must have required property "
                    "'interface_nodes', root: must NOT have additional properties ('Plan' is "
                    "not allowed)",
                    "is_error": True,
                    "tool_use_id": "toolu_x",
                }
            ],
        },
        "session_id": "s",
    }
)


def test_the_schema_sent_to_the_binary_is_unnamed_at_its_root() -> None:
    schema = json.loads(plan_schema(["electrical"]))
    assert not {"title", "description", "$id", "$comment"} & set(schema)
    assert set(schema["required"]) == {"modules", "interface_nodes"}


def test_a_schema_refusal_is_its_own_cause_not_the_turn_limit() -> None:
    refused = schema_refusal(REAL_REFUSAL)
    assert refused is not None and refused.startswith("Output does not match required schema")
    ran_out = result(
        subtype="error_max_turns",
        is_error=True,
        terminal_reason="max_turns",
        structured_output=None,
    )
    got = judge(
        ran_out,
        exit_code=1,
        timed_out=False,
        model="claude-sonnet-5",
        roles=["electrical"],
        answered=PINNED,
        brief=BRIEF,
        refused=refused,
    )
    assert got[0] == "schema_refused" and "'Plan' is not allowed" in got[1]
    without = judge(
        ran_out,
        exit_code=1,
        timed_out=False,
        model="claude-sonnet-5",
        roles=["electrical"],
        answered=PINNED,
        brief=BRIEF,
    )
    assert without[0] == "turn_limit"
    assert schema_refusal('{"type": "user", "message": {"content": "plain"}}\nnot json') is None


def _naming(name: str, unit: str) -> dict[str, Any]:
    return {
        **NODE,
        "quantities": {
            name: {"value": 1, "unit": unit, "source": "brief", "written_by": "electrical"}
        },
    }


def test_an_interface_node_naming_a_quantity_that_shadows_a_relation_s_is_a_problem() -> None:
    # The plan is written straight into the store, past the hook, so the same rule the hook
    # and the apply step hold a session's proposal to is held here: a misspelling of a
    # relation's quantity is refused, and named.
    modules = [module("power", "modules/power")]
    for name, shadowed in (
        ("stall_currnt", "stall_current"),
        ("currentlimit", "current_limit"),
        ("supported_mas", "supported_mass"),
        ("mas", "mass"),
        ("mess", "mass"),
        ("moss", "mass"),
        ("mask", "mass"),
    ):
        found = plan_problems(plan(modules, [_naming(name, "A")]), ["electrical"], BRIEF)
        assert any(f"'{name}'" in p and f"shadows '{shadowed}'" in p for p in found), found
    # Every other uncatalogued name is written, and the gate records it as unchecked.
    for name in ("motor_current", "standby_current", "idle_current", "max", "dry_mass", "zeta"):
        assert plan_problems(plan(modules, [_naming(name, "A")]), ["electrical"], BRIEF) == [], name


def test_a_plan_with_more_interface_nodes_than_a_session_can_read_first_is_a_problem() -> None:
    # Every role session must read every interface contract of its run before any other
    # tool, so the number of interface nodes is bounded; the bound itself is not on the
    # schema the model is sent.
    from physgate.orchestrator.decompose import MAX_INTERFACE_NODES  # noqa: PLC0415

    modules = [module("power", "modules/power")]
    nodes = [{**NODE, "id": f"power.bus_{i}"} for i in range(MAX_INTERFACE_NODES + 1)]
    found = plan_problems(plan(modules, nodes), ["electrical"], BRIEF)
    assert any("interface nodes" in p and str(MAX_INTERFACE_NODES) in p for p in found), found
    assert plan_problems(plan(modules, nodes[:MAX_INTERFACE_NODES]), ["electrical"], BRIEF) == []
    assert str(MAX_INTERFACE_NODES) not in json.dumps(
        json.loads(plan_schema(["electrical"]))["properties"]
    )
