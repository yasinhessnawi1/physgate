"""The escalation decision changes nothing that reaches a person (ARCH-131).

ARCH-131 asks the question "does this subtask go to the approval queue" through one
interface. With the default binding, the deterministic rules, the approval queue must
receive exactly the items it receives with no interface at all. This test holds that
by building every way a subtask reaches the queue (``escalation_paths``) and
comparing the run's records with the ones the loop produced before the interface
existed (``escalation_paths.golden.json``, committed before any change to the loop).

What is compared, per run: the configuration, every event line, the task ledger, the
queue and its decisions, the graph journal and the trees of every commit, normalised
as an exact rerun comparison normalises them. Two things are set aside, and only
these: the sequence number of an event line, since a line the interface adds moves
every later one; and the lines and fields named below, each added on purpose after
the golden file was written. The real gate's own records are compared as the gate now
writes them: where the gate's coverage changed after the golden file was written, the
recorded result is rewritten by the one rule that change states (``_as_the_gate_now_judges``),
and nothing else in it. Anything else that differs is a change in what the loop did.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from escalation_paths import (
    GOLDEN,
    MODES,
    RECORDS,
    STAND_INS,
    build,
    records,
    scenario_names,
)
from sign_off_rig import before_the_sign_off_rule  # noqa: F401 - the fixture, by name
from stand_in_drive_plan import DRIVE_MODULE, POWER_BUS

from physgate.gate import check_laws, check_power, check_thermal, check_timing
from physgate.gate.catalogue import catalogue_digest
from physgate.gate.laws import load_laws
from physgate.gate.registry import CADENCE
from physgate.orchestrator import decompose
from physgate.orchestrator.protocols import (
    CHECK_NUMBERS,
    CheckRecord,
    PassDetails,
    RunningGateMode,
    Scope,
    UncheckedDetails,
)

#: The two comparisons with the golden file hold a run to the records the loop wrote before the
#: escalation interface existed, recorded before the sign-off rule table did too: so each of those
#: runs starts as a run recorded before the table, which owes no sign-off and writes no line of it.
#: What a sign-off writes is held by its own tests, with the rule in force.
BEFORE_THE_TABLE = pytest.mark.usefixtures("before_the_sign_off_rule")

#: Event kinds the escalation interface writes, absent from the golden file by
#: construction: one decision line at every attempt end that did not merge.
ADDED_LINES: frozenset[str] = frozenset({"escalation_decided"})

#: Fields added to an existing record after the golden file was written, per event
#: kind (or ``config`` for the run configuration), each with the value that means
#: "as before": a line or record that carries exactly that value is compared without
#: it.
ADDED_FIELDS: dict[str, dict[str, Any]] = {
    # The run's escalation binding, recorded in its configuration and on its first line.
    # Every run before the interface was, by construction, the rules binding.
    "config": {
        "escalation_backend": "rules",
        # The rig's loops run over fakes with no OS-layer line recorded, so its runs allow
        # the layer's absence, as every run the golden file recorded went on without it.
        "os_layer_absent": "allow",
        "reviewers": "paired",
        "skills": "on",
        "hooks": "on",
        "ablation": False,
        "design_review": "off",
        # The rig's runs record what a run records today, the search tool denied; the golden
        # file's sessions were fakes, which no search tool reaches, and the queue reads none.
        "tool_search": "denied",
        "python_bytecode": "not_written",
        "parts_on_hand": "off",
        "review_compaction": "off",
        "assumptions": "off",
    },
    "run_started": {"escalation_backend": "rules"},
    # The series records a session left: none, in every session the golden file recorded.
    # Policy limits recorded and not judged: none, as every session it recorded was judged.
    "session_ended": {
        "series": {"records": [], "refused": [], "discarded": []},
        "policy_limits_unjudged": None,
    },
    # The proposed quantities held to the records they name: none, in every run recorded. The
    # sets of exports the check made again: none, as no run it recorded committed a source.
    "proposals_checked": {"series_checks": [], "exports_regenerated": 0},
}

#: Fields added inside a record a line carries, after the golden file was written, per
#: event kind and record, each with the value that means "as before".
ADDED_WITHIN: dict[str, dict[str, dict[str, Any]]] = {
    # A review's result counts the session's repair resumes: ``None`` where repair resumes
    # are off, as they were in every run the golden file recorded.
    "review_ran": {"result": {"repair_resumes": None}},
}

#: Fields added after the golden file was written that carry new information, not a
#: default, so they are set aside whatever their value; their content is held by tests of
#: their own. ``proposed`` on the change check names the nodes an attempt proposed, which
#: the escalation decision's state reports (its tests check it against the proposals).
#: ``plan_sha256`` on the decomposition line is the digest of the run's own plan, which
#: decomposition's tests check against the plan. ``journal_sha256`` on it and on a landed
#: write is the fingerprint of the graph journal up to it, which its own tests take again from
#: the journal.
SET_ASIDE: dict[str, frozenset[str]] = {
    "proposals_checked": frozenset({"proposed"}),
    "decomposed": frozenset({"plan_sha256", "journal_sha256"}),
    "write_done": frozenset({"journal_sha256"}),
    "parts_write_done": frozenset({"journal_sha256"}),
}

#: Every source the loop could put on an item before the interface: the golden file
#: must show each of them, or it does not cover what it claims to.
SOURCES = {"repair_budget_exhausted", "review_blocked", "review_unavailable", "gate_escalation"}


@pytest.fixture(autouse=True)
def _runs_as_the_golden_file_was_recorded(monkeypatch: pytest.MonkeyPatch) -> None:
    """Build every run without the series writer or the interface contracts in its run branch.

    The golden file was recorded before decomposition put the series writer into the run
    branch, and every tree compared here is a hash, so the one added file changes every tree
    of every run. What this file holds is the escalation binding, which the writer does not
    touch; the writer's copy into the run branch is held by the series tests. Nothing else
    about the runs is changed, and they are compared exactly as before.
    """
    monkeypatch.setattr(decompose, "series_library", dict)
    # The same holds for the interface contracts decomposition later put beside the
    # specifications: one added file per interface node, and every tree hash changes with it.
    # Their writing and their reading are held by the dispatch tests.
    monkeypatch.setattr(decompose, "contracts_of", lambda nodes: {})


#: The stand-in plan's nodes, by id, as the real gate reads them.
PLAN = {n["id"]: n for n in (POWER_BUS, *DRIVE_MODULE)}


def _without_a_bound(node_id: str) -> list[str]:
    """The plan node's quantities with a kind that the gate now has no range or envelope for."""
    from physgate.gate.bounds_table import load_bounds
    from physgate.gate.catalogue import kind_of

    bounds = load_bounds()
    found = []
    for name in PLAN[node_id]["quantities"]:
        kind = kind_of(name)
        if kind is not None and bounds.lookup(PLAN[node_id]["domain"], name, kind.name) is None:
            found.append(name)
    return sorted(found)


def _the_motors_together(scope: Scope, mode: RunningGateMode) -> dict[str, Any]:
    """What the power check now writes of the plan's two motors on their one driver."""
    return CheckRecord(
        check=CHECK_NUMBERS["power"],
        name="power",
        scope=scope,
        outcome="unchecked",
        blocking=CADENCE["power"][scope] == "block",
        node="electrical.driver",
        module="electrical.drive",
        value=None,
        expected=None,
        tool=check_power.TOOL,
        message=(
            "the stall currents on electrical.driver cannot be judged together: "
            "electrical.motor_left 2.4 A, electrical.motor_right 2.4 A come to 4.8 A, more than "
            "its 3 A current limit, which covers each of them alone; the graph does not say "
            "whether that limit is for each or for all of them"
        ),
        gate_mode=mode,
        details=UncheckedDetails(quantities=("current_limit", "stall_current")),
    ).model_dump(mode="json")


def _the_drive_s_heat(scope: Scope, mode: RunningGateMode) -> dict[str, Any]:
    """What the thermal check now writes of the plan's module, whose members give heat."""
    return CheckRecord(
        check=CHECK_NUMBERS["thermal"],
        name="thermal",
        scope=scope,
        outcome="unchecked",
        blocking=CADENCE["thermal"][scope] == "block",
        node="electrical.drive",
        module="electrical.drive",
        value=None,
        expected=None,
        tool=check_thermal.TOOL,
        message=(
            "the thermal margin of electrical.drive cannot be computed: it declares no "
            "heat_rejection_capacity"
        ),
        gate_mode=mode,
        details=UncheckedDetails(quantities=("heat_rejection_capacity",)),
    ).model_dump(mode="json")


def _as_the_gate_now_judges(event: dict[str, Any]) -> dict[str, Any]:
    """A recorded gate result as the gate's later coverage rules write it, and nothing else.

    What changed after the golden file was written, all in the gate: its catalogue (so its
    digest); the stall-current headroom, which the unit check recorded as a relation no check
    judged and the power check now judges (each of the plan's motors fits their driver, so it
    refuses neither); the two motors' stalls together, which exceed that driver's limit, so the
    power check names them in one unchecked record after its others at each scope it ran at;
    the heat of the drive's members, for which the drive gives no limit, so the thermal check
    says so in one unchecked record before its others at each scope it ran at;
    and which quantities the magnitude check has a bound for. The stall current's
    range is gone, so it joins the quantities with no range; the temperature envelope holds
    the driver's two temperatures, so they leave that list. A quantity that leaves the list
    joins the count of those evaluated, and one that joins it leaves that count; the unchecked
    record itself is dropped when its list is empty. Which quantities have a bound is read
    from the gate's own tables, so the rule is the one sentence above, not a list of names.

    The closed-form laws check runs after propagation, at module and system scope. The test
    holds the law table empty, so at each of those scopes the gate ran at it writes one pass that
    judged nothing, after every other record: what a law writes is the laws check's tests'
    business, and this test's is the loop. The timing check likewise writes one empty pass at
    each scope it ran at, after the laws check's: the plan declares no timing figure.
    """
    if event.get("kind") not in ("gate_ran", "integration_gate_ran"):
        return event
    result = {**event["result"], "catalogue_sha256": catalogue_digest(load_laws())}
    checks: list[dict[str, Any]] = []
    moved: dict[str, int] = {}
    for record in result["checks"]:
        if record["name"] == "units" and "is not one of the gate's checks" in record["message"]:
            continue
        unranged = record["name"] == "magnitude" and record["outcome"] == "unchecked"
        if unranged and record["node"] in PLAN and "no sourced range" in record["message"]:
            names = _without_a_bound(record["node"])
            was = list(record["details"]["quantities"])
            moved[record["scope"]] = moved.get(record["scope"], 0) + len(was) - len(names)
            if not names:
                continue
            record = {
                **record,
                "details": {**record["details"], "quantities": names},
                "message": f"{', '.join(names)} of {record['node']} have no sourced range "
                "for their domain and no envelope for their kind",
            }
        checks.append(record)
    for k, record in enumerate(checks):
        if record["name"] == "magnitude" and record["outcome"] == "pass":
            count = record["details"]["evaluated"] + moved.get(record["scope"], 0)
            checks[k] = {
                **record,
                "details": {**record["details"], "evaluated": count},
                "message": f"the magnitude check found nothing wrong ({count} evaluated)",
            }
    # A check that judged nothing and left a record unchecked no longer writes a pass.
    unchecked = {(r["name"], r["scope"]) for r in checks if r["outcome"] == "unchecked"}
    checks = [
        r
        for r in checks
        if not (
            r["outcome"] == "pass"
            and r["details"].get("evaluated") == 0
            and (r["name"], r["scope"]) in unchecked
        )
    ]
    ran_at = {r["scope"] for r in checks}
    for scope in CADENCE["power"]:
        own = [k for k, r in enumerate(checks) if (r["name"], r["scope"]) == ("power", scope)]
        if own:
            checks.insert(own[-1] + 1, _the_motors_together(scope, result["mode"]))
    for scope in CADENCE["thermal"]:
        own = [k for k, r in enumerate(checks) if (r["name"], r["scope"]) == ("thermal", scope)]
        if own:
            checks.insert(own[0], _the_drive_s_heat(scope, result["mode"]))
    checks.extend(
        CheckRecord(
            check=CHECK_NUMBERS["laws"],
            name="laws",
            scope=scope,
            outcome="pass",
            blocking=on_failure == "block",
            node=None,
            module=None,
            value=None,
            expected=None,
            tool=check_laws.TOOL,
            message="the laws check found nothing wrong (0 evaluated)",
            gate_mode=result["mode"],
            details=PassDetails(evaluated=0),
        ).model_dump(mode="json")
        for scope, on_failure in CADENCE["laws"].items()
        if scope in ran_at
    )
    checks.extend(
        CheckRecord(
            check=CHECK_NUMBERS["timing"],
            name="timing",
            scope=scope,
            outcome="pass",
            blocking=on_failure == "block",
            node=None,
            module=None,
            value=None,
            expected=None,
            tool=check_timing.TOOL,
            message="the timing check found nothing wrong (0 evaluated)",
            gate_mode=result["mode"],
            details=PassDetails(evaluated=0),
        ).model_dump(mode="json")
        for scope, on_failure in CADENCE["timing"].items()
        if scope in ran_at
    )
    return {**event, "result": {**result, "checks": checks}}


def _golden() -> dict[str, dict[str, list[Any]]]:
    loaded: dict[str, dict[str, list[Any]]] = json.loads(GOLDEN.read_text())
    return loaded


def _without_added(kind: str, line: dict[str, Any]) -> dict[str, Any]:
    added = ADDED_FIELDS.get(kind, {})
    within = ADDED_WITHIN.get(kind, {})
    aside = SET_ASIDE.get(kind, frozenset())
    out: dict[str, Any] = {}
    for k, v in line.items():
        if k in aside or (k in added and added[k] == v):
            continue
        if k in within and isinstance(v, dict):
            v = {f: w for f, w in v.items() if not (f in within[k] and within[k][f] == w)}
        out[k] = v
    return out


def comparable(run: dict[str, list[Any]]) -> dict[str, list[Any]]:
    """A run's records with only the differences the interface is allowed removed."""
    out = {name: run[name] for name in RECORDS}
    out["config"] = [_without_added("config", c) for c in run["config"]]
    out["events"] = [
        _without_added(str(e["kind"]), {k: v for k, v in e.items() if k != "seq"})
        for e in run["events"]
        if e["kind"] not in ADDED_LINES
    ]
    return out


def differences(golden: dict[str, list[Any]], now: dict[str, list[Any]]) -> list[str]:
    """Where ``now`` departs from ``golden``: one line per record, the first index that differs."""
    found = []
    for name in RECORDS:
        before, after = golden[name], now[name]
        if before == after:
            continue
        index = next(
            (i for i, (b, a) in enumerate(zip(before, after, strict=False)) if b != a),
            min(len(before), len(after)),
        )
        b = before[index] if index < len(before) else "<absent>"
        a = after[index] if index < len(after) else "<absent>"
        found.append(f"{name}[{index}]: before {json.dumps(b)[:400]} now {json.dumps(a)[:400]}")
    return found


#: The paths whose runs no longer reproduce the golden file, on purpose, each with why. The file
#: itself is never rewritten: it stays the record of what the loop did before.
CHANGED_ON_PURPOSE: dict[str, str] = {
    "review_unavailable_after_its_retry": (
        "a review the machine ended is no longer sent to a person after one immediate retry: "
        "it is retried along the run's retry ladder after that, and then the run halts for the "
        "machine's cause, the review still owed"
    ),
}

STAND_IN_NAMES = [
    n
    for n in scenario_names()
    if not n.startswith("real_gate") and n.split("/")[0] not in CHANGED_ON_PURPOSE
]


def test_only_the_one_path_changed_on_purpose_is_set_aside() -> None:
    # Held by name, so the list cannot grow unseen: every other path, the review retried once and
    # then passing among them, is still compared with the golden file exactly.
    assert set(CHANGED_ON_PURPOSE) == {"review_unavailable_after_its_retry"}
    assert "review_retried_then_passes/on" in STAND_IN_NAMES
    assert all(CHANGED_ON_PURPOSE.values())


def test_the_golden_file_covers_every_scenario_every_mode_and_every_source() -> None:
    golden = _golden()
    assert sorted(golden) == sorted(scenario_names())
    assert len(STAND_IN_NAMES) >= len(STAND_INS)
    sources = {item["source"] for run in golden.values() for item in run["queue"]}
    assert sources == SOURCES
    modes = {run["config"][0]["gate_mode"] for run in golden.values()}
    assert modes == set(MODES)
    # A run with nothing in it would compare equal to anything empty.
    assert all(run["events"] and run["ledger"] for run in golden.values())


@BEFORE_THE_TABLE
@pytest.mark.parametrize("name", STAND_IN_NAMES)
def test_every_path_reaches_the_queue_exactly_as_before(name: str, tmp_path: Path) -> None:
    golden = _golden()[name]
    now = build(name, tmp_path)
    assert differences(comparable(golden), comparable(now)) == []


@BEFORE_THE_TABLE
@pytest.mark.usefixtures("no_law_table")
def test_the_real_gate_s_three_modes_reach_the_queue_exactly_as_before(tmp_path: Path) -> None:
    from ui_three_mode_rig import three_mode_runs  # noqa: PLC0415 - real git and gate

    golden = _golden()
    built = three_mode_runs(tmp_path, tmp_path / "runs")
    assert len(built) == len(MODES)
    for run_dir in built:
        name = f"real_gate_three_modes/{run_dir.name.removeprefix('drive-')}"
        recorded = {
            **golden[name],
            "events": [_as_the_gate_now_judges(e) for e in golden[name]["events"]],
        }
        assert differences(comparable(recorded), comparable(records(run_dir))) == [], name


def test_the_comparison_sees_one_changed_queue_item_and_one_extra_event() -> None:
    golden = _golden()["review_rejects_three_times/on"]
    item = dict(golden["queue"][0])
    item["source"] = "review_blocked"
    changed = {**golden, "queue": [item]}
    assert [d.split(":")[0] for d in differences(comparable(golden), comparable(changed))] == [
        "queue[0]"
    ]
    extra = {**golden, "events": [*golden["events"], {**golden["events"][-1], "seq": 999}]}
    assert differences(comparable(golden), comparable(extra)) != []
