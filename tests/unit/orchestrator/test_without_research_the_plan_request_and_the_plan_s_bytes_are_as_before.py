"""A run that does not research sends, and records, exactly what a run sent before it could.

A run may research what its knowledge layer does not cover (ARCH-021), and only such a run's
plan names each module's parts and standards. Every run made so far does not, and every run
made with the switch off must stay comparable with them, so for such a run nothing moves: the
planner's prompt (the template, and the prompt a run sends with its library section), the
schema the binary holds the answer to, a re-plan's and a retry's prompt, the form the answer is
read as, and a plan's canonical bytes and digest, for each of the four forms a plan has had.

Every digest below was taken from the code before the plan could name parts (the master tree
this branch started from), not from the code under test. Leaving the switch out and passing it
off are one and the same.
"""

from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
from typing import Any

import plan_call_rig
import pytest
from knowledge_fixture import build_fixture_library

from physgate import roles
from physgate.orchestrator import decompose
from physgate.orchestrator.decompose import (
    NAMED_PARTS_SENTENCE,
    IntegratedPartsPlan,
    IntegratedPlan,
    Outcome,
    PartsPlan,
    Plan,
    ReplanFindings,
    judge,
    plan_model,
    plan_schema,
    plan_sha256,
    prompt_a_run_sends,
    prompt_for,
    replan_prompt,
    retry_prompt,
)
from physgate.orchestrator.plan import plan_bytes

#: The bytes pinned here are the prompt with no law in the table, as every pin of it is.
pytestmark = pytest.mark.usefixtures("no_law_table")

BRIEF = "Build a robot.\n\nAcceptance criteria\n\n1. It balances.\n2. It drives.\n"
#: A brief that numbers its criteria under a heading that names them, for the re-plan rows.
NUMBERED_BRIEF = (
    "Build a two-wheeled balancing robot.\n\n"
    "## Acceptance criteria\n\n"
    "1. It stands upright for 60 s.\n"
    "2. It recovers from a 5 N push.\n"
    "3. It reports its tilt at 100 Hz.\n"
)
DOMAIN = ("control", "firmware")
INTEGRATED = ("control", "firmware", "integration")

#: For each set of roles and parts flag: the digest of the template prompt, of the schema and of
#: the prompt a run sends with the fixture library's section, as master's code gave them.
SENT: dict[tuple[tuple[str, ...], bool], tuple[str, str, str]] = {
    (("control", "firmware"), False): (
        "662182bdd3109a2a2395b41a57848022fc9995c45c0677fdb92af876cc7922d3",
        "fae5d012d4633b0f2650310ffbe62ad712a16bf7764dc7757e54aa72b21f3357",
        "07a2c985b1d83d14e6bd42c3ab76f98592ea5012e8699b4ad89f503841879d4c",
    ),
    (("control", "firmware"), True): (
        "664e71a429693b7650df54b15c39d79141e0210c5a253b4386705d26a18bc546",
        "addf5849e4ad9b375b287ff765c912f9eb293be9f5ab04913bb7455dca5ad4be",
        "561482b0fbd531d9c05c82b45ab9834d23b1fbeea685a37015ff8d18b671868a",
    ),
    (("control", "electrical", "firmware", "mechanical"), False): (
        "afb3296e1a23ba442cf7370fb8c381d2411173840747252b778a973866f2d1c4",
        "fae5d012d4633b0f2650310ffbe62ad712a16bf7764dc7757e54aa72b21f3357",
        "180b32653906a424efa9e9502f5363440bfdbc4f1d003e677215e1bf1e7fa86a",
    ),
    (("control", "electrical", "firmware", "mechanical"), True): (
        "cac6ab5056717b4c265c5c3cf9fc7d4f246d0c333deacf52015739e4aac34894",
        "addf5849e4ad9b375b287ff765c912f9eb293be9f5ab04913bb7455dca5ad4be",
        "8ba4f634a57b732126640b080ae7279250d67e004ea0a763fb5ae82ef7f3b5f0",
    ),
    (("control", "firmware", "integration", "sizing"), False): (
        "788c2cd86ff0251cc673dbe30bef68320e621b067912a8fa819e9230c88f4002",
        "6f531bcd22eb1d69b563acd763ca4f73d80ecccd3ccf973c32962ba410882e08",
        "ca2ef0a4f92ace9d2c143a05584cb86bebb135b837b210f156e261c87240df93",
    ),
    (("control", "firmware", "integration", "sizing"), True): (
        "8dc281d58bbb9c7389900c69aaa80ed0d666eac13c1c2d1441fd9a233e19194b",
        "9cc22ca0a48cac07329a2c011c480f29660817d197c4ff4c929912ee8c2e8b1a",
        "5c63d120ccb9f7cd339b565324663c76307ebd7d729d5ff9e1eb3bbf29c1655e",
    ),
}


def _spec() -> str:
    lines = "".join(f"{i}. Criterion {i} holds.\n" for i in range(1, 4))
    return f"Do the work.\n\n## Acceptance criteria\n\n{lines}"


def _module(name: str, role: str) -> dict[str, str]:
    return {"name": name, "role": role, "module_dir": f"modules/{name}", "spec": _spec()}


#: One plan of each form, as an answer: the same shapes the concept sets are made from.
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
        {
            "requirement": "2",
            "contributing": [
                {"module": "drive", "criterion": "1"},
                {"module": "fw", "criterion": "2"},
            ],
        },
        {"requirement": "3", "contributing": [{"module": "fw", "criterion": "3"}]},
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

#: Each form: the roles, the parts flag, the answer, the form it is read as, and the plan's
#: digest, a re-plan's prompt digest and a retry's prompt digest as master's code gave them.
FORMS: dict[str, tuple[tuple[str, ...], bool, dict[str, Any], type[Plan], str, str, str]] = {
    "plain": (
        DOMAIN,
        False,
        ANSWER,
        Plan,
        "a2830dbeaad1a8c13a7203310baab4cb0006371fd99482e7210832d69bd433b6",
        "352c099b8d74acb694ee302fc5375587604ce47019cd8425c1d3e63863ce9a31",
        "4277e1c7df5f1cce3a4366656e813d02944f2e9781d748d5bd8da02939deda4e",
    ),
    "integrated": (
        INTEGRATED,
        False,
        {**ANSWER, **LISTS},
        IntegratedPlan,
        "bacf5a8a91a594788dc4ead0e50ab0647e0cafaef4407ccf0ee4ace481ee59fb",
        "dc8330f5e7b00a036a9f79e8ec3380fddab26c5c4d7a5e993a2a177cf8c3a3ce",
        "c6c3f2a39ca3f0ae9d89faa6ab60ba995284d04aa7ebfd8f986879737d944b51",
    ),
    "parts": (
        DOMAIN,
        True,
        {**ANSWER, "components": COMPONENTS},
        PartsPlan,
        "1e36f597b29429811d2660882d3f50470ccb61a63f4ceb9a59f3059404751d54",
        "cc0a54c843875010c146c92ff1e020603d90bf69d7e1fff644c00a7fb4d54147",
        "db7a47e8d8d564cf0b3e34f7cd66d3642fb526f9e9347a36c493db73ec09653e",
    ),
    "integrated and parts": (
        INTEGRATED,
        True,
        {**ANSWER, **LISTS, "components": COMPONENTS},
        IntegratedPartsPlan,
        "8b0e021e70e890236fb2983b1b9b89608f507b1de663ad350c0c46215a91ca7e",
        "ab157ffa0bd7364a618adbccee9c7ab2fdaad4728ea2c49bfbd0412e522da36f",
        "6c027874a3c30b77d1ccfcea8c30c0db0d8bd28c51cfd57bde440c1930e7057e",
    ),
}

FINDINGS = ReplanFindings(text="The review's finding: too coarse.", lacks_input=True)
#: A refusal the retry is told of: the one retry's prompt is rebuilt from the brief for it.
REFUSED = Outcome(
    session_id="s",
    ok=False,
    cause="schema_refused",
    detail="interface node 'iface.drive''s v: write it as V",
    plan=None,
    usage=(),
    model=None,
    num_turns=1,
)


def _sha(data: bytes | str) -> str:
    return hashlib.sha256(data.encode() if isinstance(data, str) else data).hexdigest()


@pytest.fixture(autouse=True)
def sizing_registered(monkeypatch: pytest.MonkeyPatch) -> None:
    """The register with sizing in it, as the pins were taken."""
    monkeypatch.setitem(roles.ROLES, roles.SIZING.name, roles.SIZING)


@pytest.fixture(scope="module")
def library(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return build_fixture_library(tmp_path_factory.mktemp("library") / "library")


def _read(answer: dict[str, Any], run_roles: tuple[str, ...], parts: bool, **switch: Any) -> Plan:
    return plan_model(run_roles, parts=parts, **switch).model_validate_json(json.dumps(answer))


@pytest.mark.parametrize("switch", [{}, {"research": False}], ids=["left out", "off"])
@pytest.mark.parametrize(("run_roles", "parts"), sorted(SENT), ids=str)
def test_the_prompt_the_schema_and_the_prompt_a_run_sends_are_master_s(
    run_roles: tuple[str, ...], parts: bool, switch: dict[str, Any], library: Path
) -> None:
    template, schema, sent = SENT[(run_roles, parts)]
    assert _sha(prompt_for(BRIEF, list(run_roles), parts=parts, **switch)) == template
    assert _sha(plan_schema(list(run_roles), BRIEF, parts=parts, **switch)) == schema
    with_library = prompt_a_run_sends(
        BRIEF,
        list(run_roles),
        parts=parts,
        skills="on",
        library=library,
        token_ceiling=None,
        **switch,
    )
    assert _sha(with_library) == sent


@pytest.mark.parametrize("switch", [{}, {"research": False}], ids=["left out", "off"])
@pytest.mark.parametrize("form", sorted(FORMS))
def test_a_plan_of_each_form_reads_writes_and_is_digested_as_on_master(
    form: str, switch: dict[str, Any]
) -> None:
    run_roles, parts, answer, model, digest, _, _ = FORMS[form]
    assert plan_model(run_roles, parts=parts, **switch) is model
    plan = _read(answer, run_roles, parts, **switch)
    assert type(plan) is model
    assert _sha(plan_bytes(plan)) == digest == plan_sha256(plan)
    assert "named_parts" not in json.loads(plan_bytes(plan))


@pytest.mark.parametrize("switch", [{}, {"research": False}], ids=["left out", "off"])
@pytest.mark.parametrize("form", sorted(FORMS))
def test_a_re_plan_and_a_retry_are_sent_master_s_prompts(form: str, switch: dict[str, Any]) -> None:
    run_roles, parts, answer, _, _, replanned, retried = FORMS[form]
    plan = _read(answer, run_roles, parts)
    told = replan_prompt(NUMBERED_BRIEF, list(run_roles), plan, FINDINGS, parts=parts, **switch)
    assert _sha(told) == replanned
    again = retry_prompt(NUMBERED_BRIEF, list(run_roles), None, REFUSED, parts=parts, **switch)
    assert again is not None and _sha(again) == retried


@pytest.mark.parametrize(("run_roles", "parts"), sorted(SENT), ids=str)
def test_nothing_of_the_named_parts_is_sent_without_research(
    run_roles: tuple[str, ...], parts: bool
) -> None:
    prompt = prompt_for(BRIEF, list(run_roles), parts=parts)
    assert NAMED_PARTS_SENTENCE not in prompt and "named_parts" not in prompt
    schema = plan_schema(list(run_roles), BRIEF, parts=parts)
    assert "named_parts" not in schema and "ModuleParts" not in schema


def _result(answer: dict[str, Any]) -> dict[str, Any]:
    return {
        "type": "result",
        "subtype": "success",
        "is_error": False,
        "terminal_reason": "completed",
        "num_turns": 2,
        "structured_output": answer,
    }


@pytest.mark.parametrize("form", sorted(FORMS))
def test_an_answer_that_names_parts_in_a_run_that_does_not_research_is_refused(form: str) -> None:
    # The form of a run that does not research has no such field, and refuses one it was not
    # asked for: no name reaches a run that could not have asked for it.
    run_roles, parts, answer, _, _, _, _ = FORMS[form]
    named = {**copy.deepcopy(answer), "named_parts": [{"module": "drive", "parts": ["MG996R"]}]}
    model = "claude-opus-5-5"
    cause, detail, plan, _, _ = judge(
        _result(named),
        exit_code=0,
        timed_out=False,
        model=model,
        roles=run_roles,
        answered=frozenset({model}),
        brief=NUMBERED_BRIEF,
        parts=parts,
    )
    assert (cause, plan) == ("invalid_plan", None)
    assert "named_parts" in detail
    cause, _, plan, _, _ = judge(
        _result(answer),
        exit_code=0,
        timed_out=False,
        model=model,
        roles=run_roles,
        answered=frozenset({model}),
        brief=NUMBERED_BRIEF,
        parts=parts,
    )
    assert cause is None and plan is not None and type(plan) is FORMS[form][3]


@pytest.mark.parametrize("switch", [{}, {"research": False}], ids=["left out", "off"])
@pytest.mark.parametrize(("run_roles", "parts"), sorted(SENT), ids=str)
def test_the_call_gives_the_binary_master_s_prompt_and_schema(
    run_roles: tuple[str, ...],
    parts: bool,
    switch: dict[str, Any],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    template, schema, _ = SENT[(run_roles, parts)]
    answer = {**ANSWER, "components": COMPONENTS} if parts else ANSWER
    called = plan_call_rig.call(
        monkeypatch, tmp_path, BRIEF, run_roles, answer, parts=parts, **switch
    )
    assert (_sha(called.stdin), _sha(called.schema)) == (template, schema)
    assert called.outcome.prompt_sha256 == template
    if run_roles == DOMAIN:
        assert called.outcome.ok, called.outcome.detail
        assert type(called.outcome.plan) is (PartsPlan if parts else Plan)


def test_the_call_and_every_builder_of_the_request_leave_research_off_unless_told() -> None:
    # Whoever calls without saying (the concept sets, the raw trial, every run made so far)
    # gets the request of a run that does not research.
    import inspect

    for function in (
        decompose.call,
        decompose.judge,
        decompose.plan_model,
        decompose.plan_schema,
        decompose.planner_prompt,
        decompose.prompt_a_run_sends,
        decompose.prompt_for,
        decompose.replan_prompt,
        decompose.retry_prompt,
    ):
        parameter = inspect.signature(function).parameters["research"]
        assert parameter.kind is inspect.Parameter.KEYWORD_ONLY, function.__name__
        assert parameter.default is False, function.__name__
