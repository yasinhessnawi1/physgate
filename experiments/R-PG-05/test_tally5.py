"""Tests of tally5.py: every definition, label, criterion and reading, on fixtures only.

Run explicitly, one file at a time: ``uv run pytest -q experiments/R-PG-05/test_tally5.py``.
Every record here is invented, or made by the gate on fixture5's invented design.
"""

from __future__ import annotations

import json
import random
import sys
from pathlib import Path
from typing import Any

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import fixture5  # noqa: E402
import tally5 as t  # noqa: E402


def rec(name: str, outcome: str = "fail", scope: str = "system", **kw: Any) -> dict[str, Any]:
    out: dict[str, Any] = {
        "name": name,
        "scope": scope,
        "outcome": outcome,
        "node": kw.pop("node", "electrical.driver"),
        "module": kw.pop("module", None),
        "message": kw.pop("message", "a message"),
        "details": kw.pop("details", {}),
    }
    out.update(kw)
    return out


# ---------------------------------------------------------------- §2.1's frozen vectors


def test_the_first_counts_that_label_are_section_2_1_s() -> None:
    rows = t.first_label_counts()
    got = [(r["higher_at"], r["lower_at"]) for r in rows]
    # §2.1: "higher" at 11/20/31/45 of 60; 8/14/21 of 40; 5/8/12 of 20; non-propagation 4 and
    # 21 of 45 against 16 of 60, 3 and 26 of 45 against 4 of 15; one class "lower" at 0 and 2 of
    # 15; one class one system "lower" at 0 of 5, "higher" at 5 of 5.
    assert [g[0] for g in got[:4]] == [11, 20, 31, 45]
    assert [g[0] for g in got[4:7]] == [8, 14, 21]
    assert [g[0] for g in got[7:10]] == [5, 8, 12]
    assert got[10] == (21, 4) and got[11] == (26, 3)
    assert [g[1] for g in got[12:14]] == [0, 2]
    assert got[14] == (5, 0)
    assert [r["points_higher"] for r in rows[:4]] == [18, 23, 27, 25]
    assert [r["points_higher"] for r in rows[4:7]] == [20, 25, 28]
    assert [r["points_higher"] for r in rows[7:10]] == [25, 30, 35]


@pytest.mark.parametrize(
    ("k", "n", "interval"),
    [
        (0, 20, [0.0, 0.161]),
        (2, 20, [0.028, 0.301]),
        (0, 60, [0.0, 0.060]),
        (10, 20, [0.299, 0.701]),
        (16, 45, [0.232, 0.502]),
        (10, 15, [0.417, 0.848]),
        (2, 5, [0.118, 0.769]),
        (20, 20, [0.839, 1.0]),
    ],
)
def test_the_wilson_rows_are_section_2_1_s(k: int, n: int, interval: list[float]) -> None:
    assert [round(x, 3) for x in t.wilson(k, n)] == interval


@pytest.mark.parametrize(
    ("k", "n", "verdict"),
    [(17, 20, "met"), (16, 20, "not met"), (13, 15, "met"), (12, 15, "not met"), (9, 10, "met")],
)
def test_g4_s_bound_at_each_n(k: int, n: int, verdict: str) -> None:
    prop = {"pt": (k, n), "he": (0, 0)}
    assert t.g4(prop, {"rb", "pt", "he"})["verdict"] == verdict


def test_g4_needs_two_systems_other_than_rb() -> None:
    assert t.g4({"pt": (5, 5)}, {"rb", "pt"})["verdict"] == "not decided"


def test_g1_and_g2() -> None:
    tf = {"pt": (0, 20), "wi": (1, 20), "he": (0, 20), "rb": (3, 20)}
    assert t.g1(tf, {"rb", "pt"})["verdict"] == "met"
    assert t.g1(tf, {"rb", "pt", "wi"})["verdict"] == "not met"
    assert t.g1(tf, {"rb", "he"})["verdict"] == "not decided"
    assert t.g2(tf, {"rb", "he"})["verdict"] == "met"
    assert t.g2(tf, {"rb"})["verdict"] == "not decided"


def test_the_labels() -> None:
    assert t.label(11, 60, 0, 20) == "higher"
    assert t.label(10, 60, 0, 20) == "not resolved"
    assert t.label(0, 5, 10, 20) == "lower"
    assert t.label(1, 5, 10, 20) == "not resolved"
    assert t.compared(0, 0, 1, 20)["label"] == "not resolved"


def test_the_bootstrap_draws_at_seed_103() -> None:
    assert t.BOOTSTRAP_SEED == 103
    seen: list[float] = []

    def stat(rng: random.Random) -> float:
        value = rng.random()
        seen.append(value)
        return value

    t.boot(stat, 5)
    rng = random.Random(103)
    assert seen == [rng.random() for _ in range(5)]
    assert seen[0] != random.Random(13).random()


def test_j_gate_s_interval_is_seeded_and_repeats() -> None:
    pairs = [(1, 1), (0, 1), (1, 0), (1, 1), (0, 0)] * 4
    assert t.j_interval(pairs, 300) == t.j_interval(pairs, 300)
    assert t.j_of(pairs) == pytest.approx(0.6 + 0.6 - 1)


def test_r_pg_02_s_tally_is_held_to_its_digest(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delitem(sys.modules, "rpg02_tally", raising=False)
    monkeypatch.setattr(t, "RPG02_TALLY_SHA256", "0" * 64)
    with pytest.raises(t.TallyError):
        t.rpg02()


def test_only_the_six_functions_are_taken_from_r_pg_02() -> None:
    source = (HERE / "tally5.py").read_text()
    used = {
        m
        for m in ("check_counts", "unknown_names", "boot(", "set_facts")
        if f"rpg02().{m}" in source
    }
    assert used == set()


# ---------------------------------------------------------------- the record key


def test_the_key_ignores_values_and_holds_a_propagation_s_unwritten() -> None:
    q = {"firmware.task_1": {"sample_rate"}}
    a = rec(
        "propagation",
        node="firmware.task_1",
        message="firmware.task_1 changed (sample_rate) and ...",
        details={"form": "propagation", "unwritten": ["control.loop_2", "control.loop_1"]},
        value={"value": 200, "unit": "Hz"},
    )
    b = {**a, "value": {"value": 400, "unit": "Hz"}}
    assert t.record_key(a, q) == t.record_key(b, q)
    assert t.record_key(a, q)[-1] == ("control.loop_1", "control.loop_2")
    c = {**a, "details": {"form": "propagation", "unwritten": ["control.loop_3"]}}
    assert t.record_key(a, q) != t.record_key(c, q)


def test_names_are_read_from_details_and_from_the_message_in_words() -> None:
    q = {
        "electrical.driver": {"current_limit", "mass"},
        "electrical.motor": {"stall_current", "power_draw"},
    }
    r = rec(
        "power",
        message="electrical.motor stalls at 2 A, more than the 1.8 A current limit of "
        "electrical.driver by 0.2 A: at stall a motor draws its stall current",
        details={"form": "power", "contributing": ["electrical.driver", "electrical.motor"]},
    )
    assert t.record_names(r, q) == ("current_limit", "stall_current")
    u = rec("units", outcome="unchecked", details={"form": "unchecked", "quantities": ["zeta"]})
    assert t.record_names(u, {}) == ("zeta",)


@pytest.mark.parametrize(
    ("record", "limits"),
    [
        (rec("magnitude", scope="subtask", details={"quantities": ["sample_rate"]}), ["L1"]),
        (
            rec("thermal", details={"quantities": ["heat_dissipation", "heat_rejection_capacity"]}),
            ["L2"],
        ),
        (
            rec(
                "thermal",
                details={
                    "quantities": [
                        "ambient_temperature",
                        "thermal_resistance",
                        "heat_dissipation",
                        "max_temperature",
                    ]
                },
            ),
            ["L3"],
        ),
        (
            rec(
                "thermal",
                scope="module",
                details={"quantities": ["heat_dissipation", "heat_rejection_capacity"]},
            ),
            [],
        ),
        (rec("power", details={"quantities": ["current_limit", "stall_current"]}), ["L4"]),
        (rec("power", details={"quantities": ["power_draw"]}), []),
    ],
    ids=["L1", "L2", "L3", "L2-module-scope-only-warns", "L4", "none"],
)
def test_every_known_limit_key(record: dict[str, Any], limits: list[str]) -> None:
    assert t.known_limits(record, t.record_names(record, {})) == limits


def test_the_vocabulary_relations_by_key() -> None:
    c = rec("conservation", details={"terms": [{"name": "wheel_mass", "node_id": "x"}]})
    assert t.vocabulary_relations(c, t.record_names(c, {})) == [
        "conservation, a name ending in _mass"
    ]
    plain = rec("conservation", details={"terms": [{"name": "mass", "node_id": "x"}]})
    assert t.vocabulary_relations(plain, t.record_names(plain, {})) == []
    e = rec("equilibrium", node="m", message="mount m: torque_peak exceeds reaction_moment")
    assert t.vocabulary_relations(e, t.record_names(e, {"m": {"torque_peak"}})) == [
        "equilibrium, torque_peak or reaction_moment"
    ]
    s = rec("equilibrium", node="m", message="supported_mass of m")
    assert t.vocabulary_relations(s, t.record_names(s, {"m": {"supported_mass"}})) == [
        "equilibrium, supported_mass"
    ]


# ---------------------------------------------------------------- keys on the gate's own records


URL = "https://example.invalid/x"


def gated(tmp: Path, *nodes: dict[str, Any]) -> list[tuple[dict[str, Any], dict[str, set[str]]]]:
    """The failing and warning records the gate at ``G`` writes on a small invented graph."""
    from physgate.evaluation.inject.corpus import Base
    from physgate.evaluation.inject.runner import check_base

    base = Base.model_validate({"label": "x", "nodes": list(nodes)}, strict=False)
    result = check_base(base, tmp / "g").model_dump(mode="json")
    q = t.graph_quantities(nodes)
    return [(r, q) for r in result["checks"] if r["outcome"] in ("fail", "warn")]


def gnode(
    nid: str, domain: str, kind: str = "component", edges: tuple[str, ...] = (), **q: Any
) -> dict[str, Any]:
    payload = fixture5.node(nid, domain, {k: (v, u, URL) for k, (v, u) in q.items()}, edges)
    payload["kind"] = kind
    return payload


def matched(found: list[tuple[dict[str, Any], dict[str, set[str]]]]) -> dict[tuple[str, str], Any]:
    return {(r["scope"], r["outcome"]): t.known_limits(r, t.record_names(r, q)) for r, q in found}


def test_l2_on_the_gate_s_heat_budget_record_across_two_nodes(tmp_path: Path) -> None:
    found = gated(
        tmp_path,
        gnode("mechanical.box", "mechanical", "module", heat_rejection_capacity=(1, "W")),
        gnode(
            "electrical.heater", "electrical", edges=("mechanical.box",), heat_dissipation=(5, "W")
        ),
    )
    got = matched(found)
    assert got[("system", "fail")] == ["L2"]
    assert got[("module", "warn")] == []  # module scope only warns, and L2's key is system scope


def test_l3_on_the_gate_s_junction_record(tmp_path: Path) -> None:
    found = gated(
        tmp_path,
        gnode(
            "electrical.fet",
            "electrical",
            ambient_temperature=(25, "degC"),
            thermal_resistance=(10, "K/W"),
            heat_dissipation=(5, "W"),
            max_temperature=(50, "degC"),
        ),
    )
    assert matched(found)[("system", "fail")] == ["L3"]


def test_l4_on_both_wordings_of_the_gate_s_stall_record(tmp_path: Path) -> None:
    across = gated(
        tmp_path / "a",
        gnode("electrical.driver", "electrical", current_limit=(1, "A")),
        gnode(
            "electrical.motor", "electrical", edges=("electrical.driver",), stall_current=(1.5, "A")
        ),
    )
    own = gated(
        tmp_path / "b",
        gnode("electrical.motor", "electrical", stall_current=(1.5, "A"), current_limit=(1, "A")),
    )
    assert matched(across)[("system", "fail")] == ["L4"]
    assert matched(own)[("system", "fail")] == ["L4"]
    # R-PG-02's stated-headroom marker is in the first wording only.
    r_across = next(r for r, _ in across if r["scope"] == "system")
    r_own = next(r for r, _ in own if r["scope"] == "system")
    assert t.is_stated_headroom(r_across, frozenset({"electrical.driver"}))
    assert not t.is_stated_headroom(r_own, frozenset({"electrical.motor"}))


def test_l1_on_the_gate_s_magnitude_record(tmp_path: Path) -> None:
    found = gated(tmp_path, gnode("electrical.imu", "electrical", sample_rate=(50_000, "Hz")))
    assert matched(found)[("system", "fail")] == ["L1"]


def test_a_mass_balance_is_no_vocabulary_relation(tmp_path: Path) -> None:
    found = gated(
        tmp_path,
        gnode("mechanical.frame", "mechanical", "module", mass=(1, "kg")),
        gnode("mechanical.bar", "mechanical", edges=("mechanical.frame",), mass=(0.2, "kg")),
    )
    for r, q in found:
        assert r["name"] == "conservation" and t.record_names(r, q) == ("mass",)
        assert t.vocabulary_relations(r, t.record_names(r, q)) == []


# ---------------------------------------------------------------- one item


def result(*records: dict[str, Any]) -> dict[str, Any]:
    return {"checks": list(records)}


def test_r_gate_needs_no_key_equal_failure_on_the_twin_and_r_02_does_not() -> None:
    q = {"electrical.imu": {"sample_rate"}}
    fail = rec("magnitude", node="electrical.imu", message="sample_rate of electrical.imu is 5 Hz")
    changed = frozenset({"electrical.imu"})
    same = t.score_item(result(fail), result(fail), changed, q, q, "magnitude")
    assert (same["R_gate"], same["R_02"], same["caught"]) == (0, 1, 1)
    clean = t.score_item(result(fail), result(), changed, q, q, "magnitude")
    assert (clean["R_gate"], clean["R_02"], clean["expected_check_failed"]) == (1, 1, 1)
    elsewhere = t.score_item(result(fail), result(), frozenset({"other"}), q, q, "units")
    assert (elsewhere["R_gate"], elsewhere["caught_elsewhere"]) == (0, 1)


def test_warn_and_unchecked_are_never_a_catch_or_a_twin_failure() -> None:
    w = rec("laws", outcome="warn", details={"law_id": "ohm"})
    u = rec("units", outcome="unchecked", details={"quantities": ["zeta"]})
    item = t.score_item(result(w, u), result(), frozenset({"electrical.driver"}), {}, {}, "laws")
    assert (item["caught"], item["warned"], item["caught_or_warned"]) == (0, 1, 1)
    twin = t.score_twin(result(w, u), frozenset(), {})
    assert twin["TF"] == 0 and twin["warn"] == {"laws:ohm": 1}


def test_tf_without_stated_headroom() -> None:
    headroom = rec(
        "power", node="electrical.driver", message="x, more than the 1 A current limit of y"
    )
    twin = t.score_twin(result(headroom), frozenset({"electrical.driver"}), {})
    assert (twin["TF"], twin["TF_without_stated_headroom"]) == (1, 0)
    twin = t.score_twin(result(headroom), frozenset(), {})
    assert (twin["TF"], twin["TF_without_stated_headroom"]) == (1, 1)


def test_the_per_check_table_counts_every_outcome_and_each_law() -> None:
    table = t.check_table(
        [
            result(
                rec("equilibrium", outcome="pass", details={"evaluated": 2}),
                rec("units", outcome="pass", details={"evaluated": 0}),
                rec("laws", outcome="pass", details={"evaluated": 3, "law_id": "ohm"}),
                rec("laws", outcome="unchecked", message="no R", details={"law_id": "ohm"}),
                rec("equilibrium"),
            )
        ]
    )
    assert table["per_check"]["units"]["nothing_in_scope"] == 1
    assert table["laws"]["ohm"] == {"evaluated": 3, "unchecked": 1, "reasons": {"no R": 1}}
    assert table["equilibrium_judged_instances"] == 3
    assert set(table["per_check"]) == set(t.CHECKS) and len(t.CHECKS) == 9


# ---------------------------------------------------------------- the catch reading


@pytest.mark.parametrize(
    ("labels", "start"),
    [
        (("lower", "lower", "x"), "lower than the robot's, under the same protocol and against"),
        (("lower", "higher", "x"), "lower than the robot's under the same protocol"),
        (("not resolved", "lower", "x"), "lower than the robot's published sets at the same gate"),
        (("not resolved", "not resolved", "x"), "no difference shown at this size"),
        (("higher", "not resolved", "x"), "higher than rb"),
        (("not resolved", "higher", "x"), "higher than the anchor at G"),
    ],
)
def test_each_pattern_has_its_fixed_words(labels: tuple[str, str, str], start: str) -> None:
    assert t.catch_words(*labels, 20).startswith(start)


def test_a_catch_reading_over_no_in_class_system_is_not_measured() -> None:
    """§7: with no in-class system measured there is no figure, never "no difference shown"."""
    reading = t.catch_reading((0, 0), (3, 15), (16, 60))
    assert reading["words"] == "not measured" and reading["in_class_pooled"] == "not measured"
    assert "L_rb" not in reading and reading["L_p"]["label"] == "not resolved"
    pooled = t.catch_reading((5, 15), (3, 15), (16, 60), ["pt"])["in_class_pooled"]
    assert pooled["note"] == "assuming independent twins" and pooled["systems"] == ["pt"]


def test_the_protocol_clause_and_the_fall_size() -> None:
    words = t.catch_words("not resolved", "lower", "lower", None)
    assert words.endswith("the protocol lowers the robot's own rate")
    assert "about 20 points" in t.catch_words("not resolved", "not resolved", "x", 20)
    assert t.smallest_fall(45, 4, 15) == 20


# ---------------------------------------------------------------- base returns


def test_base_returns_count_each_attempt_s_base_once(tmp_path: Path) -> None:
    for attempt, rounds in ((1, [True, True, False]), (2, [False])):
        where = tmp_path / "pt" / f"attempt-{attempt}"
        where.mkdir(parents=True)
        lines = [
            {"round": k, "returned_by_gate": r, "facts": [], "gate_keys": []}
            for k, r in enumerate(rounds)
        ]
        (where / "base_checks.jsonl").write_text("".join(json.dumps(x) + "\n" for x in lines))
    br = t.base_returns(tmp_path, "pt")
    assert (br["base_designs"], br["returned"]) == (2, 1)
    assert [a["rounds"] for a in br["attempts"]] == [3, 1]


# ---------------------------------------------------------------- a whole tally on the fixture


def fixture_pass(tmp_path: Path, systems: tuple[str, ...]) -> tuple[Path, dict[str, str]]:
    import checks
    import gate_pass

    from physgate.evaluation.inject.corpus import load_corpus

    w = fixture5.write_writer(tmp_path / "w")
    table, sheet = fixture5.write_inputs(tmp_path / "in")
    checks.record_passed(w, tmp_path / "passed", "base")
    checks.record_passed(w, tmp_path / "passed", "revisions")
    e = fixture5.write_injections(tmp_path / "e")
    filled = {}
    for s in systems:
        found = checks.injections_row(
            s, 1, tmp_path / "passed", e, table, sheet, tmp_path / "sets" / f"gen-v1-{s}",
            tmp_path / f"work-{s}", tmp_path / "log",
        )  # fmt: skip
        assert found["holds"], found
        filled[s] = load_corpus(tmp_path / "sets" / f"gen-v1-{s}").manifest_sha256
        (tmp_path / "log" / s / "attempt-1" / "base-round-0.json").write_bytes(
            (w / "base.json").read_bytes()
        )
    facts = {
        "scripts": {"under": "fixture", **gate_pass.script_digests()},
        "anchor_filled": {
            "date": "2026-12-07",
            **gate_pass.script_digests(),
            "anchor_sha256": "a" * 64,
        },
    }
    gate_pass.run(tmp_path / "sets", filled, tmp_path / "pass", facts)
    return tmp_path / "pass", filled


ANCHOR = {
    "corpora": {
        name: {
            "R_gate_non_propagation": {"k": 8, "n": 30},
            "R_gate_per_class": {c: {"k": 3, "n": 10} for c in t.CLASSES},
        }
        for name in ("v1", "fresh-v1")
    }
}


@pytest.fixture(scope="module")
def made(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, Path, dict[str, str]]:
    root = tmp_path_factory.mktemp("whole")
    pass_dir, filled = fixture_pass(root, ("rb", "pt"))
    return root, pass_dir, filled


def sheet_records(root: Path, systems: tuple[str, ...]) -> dict[str, dict[str, Any]]:
    """Each set's "Sheets filled" record, in ``sheet_check.py --record``'s fields."""
    import sheet_check

    out = {}
    for k, s in enumerate(systems):
        sheet = (root / "sets" / f"gen-v1-{s}" / t.SHEET_NAME).read_bytes()
        counts = {"rows_with_a_number": 60 + k, "roles_with_two_or_more_alternatives": 5 + k}
        out[s] = {"system": s, "sources_sha256": t.sha256_bytes(sheet), "counts": counts}
        assert set(out[s]) <= set(sheet_check.RECORD_FIELDS)
    return out


def test_a_whole_tally_on_the_fixture(made: tuple[Path, Path, dict[str, str]]) -> None:
    root, pass_dir, filled = made
    clock = [{"utc": "2026-12-08T10:00:00Z", "event": "decision", "decision": "launch"}]
    out = t.tally(
        pass_dir, root / "sets", filled, root / "log", ANCHOR, 200, root / "tw",
        sheet_records=sheet_records(root, ("rb", "pt")), runs=root / "runs", clock_lines=clock,
    )  # fmt: skip
    size = {"rows_with_a_number": 61, "roles_with_two_or_more_alternatives": 6}
    assert out["systems"]["pt"]["sheet_size"] == size
    assert out["sheet_sizes"]["rb"]["rows_with_a_number"] == 60
    assert out["criteria"]["G1"]["sheet_sizes"] == {"pt": size}
    assert set(out["catch_reading"]["unit"]["sheet_sizes"]) == {"rb", "pt"}
    assert out["control_reading"]["sheet_sizes"]["pt"] == size
    assert out["J_gate_pooled_in_class"]["sheet_sizes"] == {"pt": size}
    assert out["coverage_reading"]["sheet_sizes"]["pt"] == size
    reading = out["R-PG-02's reading, older gate"]["unknown_names"]
    assert (reading["fresh"], reading["old"]) == (44, 15)
    assert out["clock"]["decisions"] == {"launch": 1}
    assert out["systems"]["pt"]["authoring_record"]["sessions"] == 0
    assert out["outcome"] == "measured" and out["measured"] == ["rb", "pt"]
    pt = out["systems"]["pt"]
    assert pt["figures"]["TF"]["k"] == 0 and pt["figures"]["R_gate"]["k"] == 20
    assert pt["figures"]["A_gate"] == 1.0 and pt["figures"]["J_gate"] == 1.0
    assert out["criteria"]["G1"]["verdict"] == "met"
    assert out["criteria"]["G2"]["verdict"] == "not decided"
    assert out["criteria"]["G4"]["verdict"] == "not decided"
    assert out["systems"]["he"]["status"] == "not measured"
    assert pt["coverage"]["first_base"]["K_share"] == 1.0
    assert out["catch_reading"]["non-propagation"]["anchor"]["n"] == 60
    assert out["systems"]["pt"]["base_returns"]["base_designs"] == 1
    assert out["criteria"]["G4"]["beside"]["anchor_at_G"]["n"] == 20
    assert out["coverage_reading"]["K_share"]["pt"]["first_base"] == 1.0
    assert out["drift"]["v1"]["published"]["caught"] == [17, 40]
    assert pt["twin_warn"] == {} or isinstance(pt["twin_warn"], dict)
    assert "base_matches" in pt


def test_the_command_line_reads_every_input_it_names(
    made: tuple[Path, Path, dict[str, str]], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """``main``: the sheets' records in ``<fills>/sheets/``, the runs, the clock's record."""
    root, pass_dir, filled = made
    records = tmp_path / "fills" / t.SHEETS_DIR  # where fills.py puts them; never in the log
    records.mkdir(parents=True)
    for s, record in sheet_records(root, ("rb", "pt")).items():
        (records / f"{s}.json").write_text(json.dumps(record))
    (tmp_path / "filled.json").write_text(json.dumps(filled))
    (tmp_path / "anchor.json").write_text(json.dumps(ANCHOR))
    clock = {"utc": "2026-12-08T10:00:00Z", "event": "host", "line": {"host": "found"}}
    (tmp_path / "clock.jsonl").write_text(json.dumps(clock) + "\n")
    argv = [
        "--pass", str(pass_dir), "--sets", str(root / "sets"),
        "--set-filled", str(tmp_path / "filled.json"), "--authoring", str(root / "log"),
        "--anchor", str(tmp_path / "anchor.json"), "--fills", str(tmp_path / "fills"),
        "--runs", str(tmp_path / "runs"), "--clock-record", str(tmp_path / "clock.jsonl"),
        "--work", str(tmp_path / "work"), "--draws", "50",
    ]  # fmt: skip
    assert t.main(argv) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["sheet_sizes"]["pt"]["rows_with_a_number"] == 61
    assert out["clock"]["host_findings"] == 1
    (tmp_path / "clock.jsonl").unlink()
    assert t.main([*argv[:-4], "--work", str(tmp_path / "work-2")]) == 2
    assert "refused" in json.loads(capsys.readouterr().out)


def test_no_rb_is_registered_not_run(made: tuple[Path, Path, dict[str, str]]) -> None:
    """§2.6 rule 8: no figure is claimed, so none is computed; the record is printed only."""
    root, pass_dir, filled = made
    only = {"pt": filled["pt"]}
    out = t.tally(pass_dir, root / "no-sets", only, root / "log", ANCHOR, 50, root / "nr")
    assert out["outcome"] == "registered, not run"
    assert "criteria" not in out and "catch_reading" not in out
    assert "items" not in out and "sheet_sizes" not in out and out["measured"] == []
    for system in t.SYSTEMS:
        assert set(out["systems"][system]) == {"base_returns", "authoring_record", "status"}
    assert out["systems"]["pt"]["base_returns"]["base_designs"] == 1
    assert not (root / "nr").exists()


def test_the_tally_runs_only_as_the_tally5_py_the_pass_ran_under(
    made: tuple[Path, Path, dict[str, str]], tmp_path: Path
) -> None:
    """R1: the pass records the admitted tally5.py's sha256; another tally5.py refuses."""
    import shutil

    root, pass_dir, filled = made
    assert json.loads((pass_dir / "pass.json").read_text())["scripts"]["tally5.py"] == (
        t.own_sha256()
    )
    for scripts in ({"under": "fixture", "tally5.py": "0" * 64}, {"under": "fixture"}, None):
        other = tmp_path / f"pass-{len(scripts or {})}"
        shutil.copytree(pass_dir, other)
        said = json.loads((other / "pass.json").read_text())
        (other / "pass.json").write_text(json.dumps({**said, "scripts": scripts}))
        with pytest.raises(t.TallyError, match="R1"):
            t.tally(other, root / "sets", filled, root / "log", ANCHOR, 50, None)


def test_every_pooled_bound_assumes_independent_twins_and_none_pools_nothing(
    made: tuple[Path, Path, dict[str, str]],
) -> None:
    """§6.2: every pooled bound with its words; with no in-class system, "not measured"."""
    root, pass_dir, filled = made
    out = t.tally(pass_dir, root / "sets", filled, root / "log", ANCHOR, 50, None)
    words = "assuming independent twins"
    assert out["criteria"]["G1"]["TF_pooled"]["note"] == words
    assert out["criteria"]["G1"]["TF_pooled"]["wilson"] == t.wilson(0, 20)
    assert out["criteria"]["G4"]["R_gate_pooled"]["note"] == words
    assert out["criteria"]["G4"]["beside"]["R_02"]["note"] == words
    assert out["control_reading"]["pooled_in_class_TF"]["note"] == words
    assert words in out["J_gate_pooled_in_class"]["note"]
    for reading in out["catch_reading"].values():
        assert reading["in_class_pooled"]["note"] == words
        assert reading["anchor"]["note"] == words
    assert out["criteria"]["G4"]["beside"]["anchor_at_G"]["note"] == words
    rb_only = t.tally(pass_dir, root / "sets", {"rb": filled["rb"]}, root / "log", ANCHOR, 50, None)
    for reading in rb_only["catch_reading"].values():
        assert reading["words"] == "not measured"
        assert reading["in_class_pooled"] == "not measured"
    assert rb_only["control_reading"]["pooled_in_class_TF"] == "not measured"
    assert rb_only["J_gate_pooled_in_class"]["J"] == "not measured"
    assert rb_only["criteria"]["G1"]["verdict"] == "not decided"
    assert rb_only["criteria"]["G4"]["R_gate_pooled"] == "not measured"
    assert rb_only["criteria"]["G4"]["beside"]["R_02"] == "not measured"


def test_a_sheet_record_of_another_sheet_or_none_is_refused(
    made: tuple[Path, Path, dict[str, str]],
) -> None:
    """A measured system's sheet record must be given, and taken on its set's own sheet."""
    root, pass_dir, filled = made
    records = sheet_records(root, ("rb", "pt"))
    other = {**records, "pt": {**records["pt"], "sources_sha256": "0" * 64}}
    for given in (other, {"rb": records["rb"]}):
        with pytest.raises(t.TallyError):
            t.tally(
                pass_dir, root / "sets", filled, root / "log", ANCHOR, 50, None,
                sheet_records=given,
            )  # fmt: skip


def test_the_first_base_is_the_lowest_round_logged(tmp_path: Path) -> None:
    """``commands.md`` counts base rounds from 1: the first base is the lowest round's."""
    where = tmp_path / "pt" / "attempt-1"
    where.mkdir(parents=True)
    (where / "set.json").write_text(json.dumps({"manifest_sha256": "m"}))
    for k in (2, 1, 10):
        (where / f"base-round-{k}.json").write_bytes(f"round {k}".encode())
    assert t.first_base(tmp_path, "pt", "m") == b"round 1"
    assert t.first_base(tmp_path, "pt", "other") is None


def outcome_line(turn: int, message: str, cut: str | None, tokens: int | None) -> dict[str, Any]:
    """One turn's outcome in ``session.run_turn``'s fields, half an hour long."""
    return {
        "turn": turn,
        "label": "x",
        "message": message,
        "cut": cut,
        "tokens": tokens,
        "num_turns": 2,
        "started_utc": f"2026-12-08T1{turn}:00:00Z",
        "ended_utc": f"2026-12-08T1{turn}:30:00Z",
    }


def test_the_authoring_record_reads_the_turns_session_py_wrote(tmp_path: Path) -> None:
    """§6.4 item 10 from the turns' outcomes and audits and the checks' log, by kind."""
    runs, log = tmp_path / "runs", tmp_path / "runs" / "log"
    turns = [
        outcome_line(1, "launch.txt", "usage_limit", 100),
        outcome_line(2, "resume.txt", None, 50),
        outcome_line(3, "facts-pt-1-base-1.txt", "infrastructure", None),
        outcome_line(4, "resume.txt", None, 7),
    ]
    for attempt, sessions in ((1, ("W-1",)), (2, ("W-1", "E-1", "E-2"))):
        for name in sessions:
            d = runs / "pt" / f"attempt-{attempt}" / name / "turns"
            d.mkdir(parents=True)
    w = runs / "pt" / "attempt-2" / "W-1" / "turns"
    for line in turns:
        stem = w / f"{line['turn']:02d}-x"
        stem.with_suffix(".outcome.json").write_text(json.dumps(line))
        failed = ["a model other than the pinned one"] if line["turn"] == 4 else []
        stem.with_suffix(".audit.json").write_text(json.dumps({"failed": failed}))
    (log / "pt" / "attempt-1").mkdir(parents=True)
    guard = {"round": 1, "turn_1_guard_failure": True, "utc": "2026-12-08T11:40:00Z"}
    (log / "pt" / "attempt-1" / "base_checks.jsonl").write_text(json.dumps(guard) + "\n")
    (log / "pt" / "attempt-2").mkdir(parents=True)
    last = {"utc": "2026-12-08T15:10:00Z", "holds": True}
    (log / "pt" / "attempt-2" / "injection_checks.jsonl").write_text(json.dumps(last) + "\n")
    rec = t.authoring_record(runs, log, "pt")
    assert (rec["attempts"], rec["restarts"], rec["sessions"], rec["replacements"]) == (2, 1, 4, 1)
    assert (rec["turns"], rec["model_turns"], rec["fact_rounds"]) == (4, 8, 1)
    assert rec["resumes_by_kind"] == {"usage_limit": 1, "infrastructure": 1}
    assert rec["cuts_by_kind"] == {"usage_limit": 1, "infrastructure": 1}
    assert rec["audit_failures_by_kind"] == {"a model other than the pinned one": 1}
    assert rec["turn_1_guard_failures"] == 1
    assert (rec["tokens"], rec["turns_reporting_no_tokens"]) == (157, 1)
    clock = rec["wall_clock"]
    assert (clock["started_utc"], clock["ended_utc"]) == ("2026-12-08T11:00:00Z", last["utc"])
    assert clock["ended_by"] == "the last check"
    assert clock["last_turn_ended_utc"] == "2026-12-08T14:30:00Z"
    assert clock["hours"] == 4.1667 and clock["hours_turns_ran"] == 2.0


def test_the_wall_clock_ends_at_the_last_turn_when_no_check_follows_it() -> None:
    """A pair cut before its checks: its wall clock ends at its last turn's end."""
    turns = [outcome_line(1, "launch.txt", "window_end", 1)]
    clock = t.wall_clock(turns, ["2026-12-08T10:00:00Z"])
    assert clock is not None and clock["ended_by"] == "the last turn"
    assert clock["ended_utc"] == "2026-12-08T11:30:00Z" and clock["hours"] == 0.5


def test_a_set_not_at_its_filled_digest_is_refused(made: tuple[Path, Path, dict[str, str]]) -> None:
    root, pass_dir, _ = made
    with pytest.raises(t.TallyError):
        t.tally(pass_dir, root / "sets", {"rb": "0" * 64}, root / "log", ANCHOR, 50, None)
