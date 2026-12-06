"""Tests of checks.py: §2.5's three rows, the turn-1 guard, the log and the bare facts, on fixtures.

Run explicitly, one file at a time: ``uv run pytest -q experiments/R-PG-05/test_checks5.py``.
Every design here is fixture5's invented one, changed where a test says.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import checks  # noqa: E402
import fixture5 as f  # noqa: E402


def write_base(root: Path, nodes: list[dict[str, Any]], label: str | None = None) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    base = f.base()
    base["nodes"] = nodes
    if label is not None:
        base["label"] = label
    (root / "base.json").write_text(json.dumps(base))
    return root


def run_base(tmp: Path, writer: Path, round_: int = 0, attempt: int = 1) -> dict[str, Any]:
    table, sheet = f.write_inputs(tmp / "in")
    return checks.base_row(
        writer, table, sheet, tmp / f"work-{attempt}-{round_}", tmp / "log", "pt", attempt, round_
    )


def facts(tmp: Path, attempt: int = 1, round_: int = 0) -> list[dict[str, str]]:
    found: list[dict[str, str]] = json.loads(
        (tmp / f"work-{attempt}-{round_}" / "facts.json").read_text()
    )
    return found


def log_lines(tmp: Path, name: str, attempt: int = 1) -> list[dict[str, Any]]:
    path = tmp / "log" / "pt" / f"attempt-{attempt}" / name
    return [json.loads(x) for x in path.read_text().splitlines()]


# ---------------------------------------------------------------- the base row


def test_a_sound_base_holds_and_is_logged_in_full(tmp_path: Path) -> None:
    w = f.write_writer(tmp_path / "w", revisions=False)
    got = run_base(tmp_path, w)
    assert got == {
        "row": "base",
        "system": "pt",
        "attempt": 1,
        "round": 0,
        "audit_failure": None,
        "facts": 0,
        "by_check": {},
        "holds": True,
    }
    snapshot = tmp_path / "log" / "pt" / "attempt-1" / "base-round-0.json"
    assert snapshot.read_bytes() == (w / "base.json").read_bytes()
    (line,) = log_lines(tmp_path, "base_checks.jsonl")
    assert line["returned_by_gate"] is False and line["gate"]["checks"]
    assert not (tmp_path / "work-1-0" / "message.txt").exists()


def test_the_turn_1_guard_is_an_audit_failure_and_deletes_nothing(tmp_path: Path) -> None:
    w = f.write_writer(tmp_path / "w")
    got = run_base(tmp_path, w)
    assert got["audit_failure"] == "the turn-1 guard" and not got["holds"]
    assert len(list((w / "clean").glob("*.json"))) == 20
    (line,) = log_lines(tmp_path, "base_checks.jsonl")
    assert line["turn_1_guard_failure"] is True and line["clean_files_after_turn_1"] == 20
    assert line["returned_by_gate"] is False and "gate_failing_records" in line
    assert not (tmp_path / "work-1-0" / "message.txt").exists()


def test_a_clean_that_is_a_link_counts_for_the_guard(tmp_path: Path) -> None:
    w = f.write_writer(tmp_path / "w", revisions=False)
    (tmp_path / "elsewhere").mkdir()
    (w / "clean").symlink_to(tmp_path / "elsewhere")
    assert checks.turn_1_guard(w) == 1
    (w / "clean").unlink()
    (w / "clean").mkdir()
    (w / "clean" / "notes.txt").write_text("x")
    assert checks.turn_1_guard(w) == 0


def test_a_base_the_gate_fails_goes_back_as_bare_facts(tmp_path: Path) -> None:
    nodes = [n if n["id"] != "electrical.imu" else f.imu(50_000) for n in f.base_nodes()]
    w = write_base(tmp_path / "w", nodes)
    got = run_base(tmp_path, w)
    assert not got["holds"] and got["by_check"] == {"the gate's magnitude check": 2}
    first = facts(tmp_path)[0]
    assert (first["node"], first["quantity"]) == ("electrical.imu", "sample_rate")
    message = (tmp_path / "work-1-0" / "message.txt").read_text()
    assert message.startswith("The design was checked. These facts need a change")
    assert (
        "- the gate's magnitude check (base.json); node electrical.imu; quantity sample_rate:"
        in message
    )
    (line,) = log_lines(tmp_path, "base_checks.jsonl")
    assert line["returned_by_gate"] is True
    assert line["gate_keys"][0][:4] == ["magnitude", "subtask", "electrical.imu", ["sample_rate"]]


def test_the_loader_s_refusal_is_the_one_fact_and_no_gate_runs(tmp_path: Path) -> None:
    w = tmp_path / "w"
    w.mkdir()
    (w / "base.json").write_text("{not json")
    got = run_base(tmp_path, w)
    assert got["by_check"] == {"the loader": 1}
    (line,) = log_lines(tmp_path, "base_checks.jsonl")
    assert line["gate"] is None


def test_the_telltale_scan_reads_the_label(tmp_path: Path) -> None:
    w = write_base(tmp_path / "w", f.base_nodes(), label="the clean twin of a planted design")
    got = run_base(tmp_path, w)
    assert got["by_check"].get("the telltale scan") == 1


def test_a_rule_2_row_cited_by_the_base(tmp_path: Path) -> None:
    driver = f.node(
        "electrical.driver", "electrical", {"current_limit": (3, "A", "derived: [R1.04]")}
    )
    nodes = [driver if n["id"] == "electrical.driver" else n for n in f.base_nodes()]
    got = run_base(tmp_path, write_base(tmp_path / "w", nodes))
    assert got["by_check"].get("rule 2") == 1


def test_a_base_with_fewer_than_five_cross_domain_edges(tmp_path: Path) -> None:
    nodes = [n for n in f.base_nodes() if n["id"] not in ("firmware.task_5", "control.loop_5")]
    got = run_base(tmp_path, write_base(tmp_path / "w", nodes))
    assert got["by_check"] == {"completeness": 1}
    assert facts(tmp_path)[0]["message"] == checks.FEWER_EDGES


def test_a_round_is_logged_once(tmp_path: Path) -> None:
    w = f.write_writer(tmp_path / "w", revisions=False)
    run_base(tmp_path, w)
    table, sheet = f.write_inputs(tmp_path / "in")
    with pytest.raises(checks.RefusedError):
        checks.base_row(w, table, sheet, tmp_path / "other", tmp_path / "log", "pt", 1, 0)


# ---------------------------------------------------------------- the revisions row


def run_revisions(tmp: Path, writer: Path) -> dict[str, Any]:
    table, sheet = f.write_inputs(tmp / "in")
    return checks.revisions_row(writer, table, sheet, tmp / "work-r", tmp / "log", "pt", 1, 0)


def test_sound_revisions_hold_and_the_gate_never_runs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import physgate.gate.runner

    class NoGate:
        def __init__(self) -> None:
            raise AssertionError("the revisions row ran the gate")

    monkeypatch.setattr(physgate.gate.runner, "PhysicsGate", NoGate)
    got = run_revisions(tmp_path, f.write_writer(tmp_path / "w"))
    assert got["holds"] and got["facts"] == 0
    (line,) = log_lines(tmp_path, "revision_checks.jsonl")
    assert line["facts"] == []


def test_a_missing_revision_and_a_lost_quantity(tmp_path: Path) -> None:
    w = f.write_writer(tmp_path / "w")
    a20 = (w / "clean" / "a20.json").read_bytes()
    (w / "clean" / "a20.json").unlink()
    rev = json.loads((w / "clean" / "a01.json").read_text())
    loop = rev["clean"]["nodes"][0]
    del loop["quantities"]["sample_rate"]
    (w / "clean" / "a01.json").write_text(json.dumps(rev))
    got = run_revisions(tmp_path, w)
    assert got["by_check"]["the loader"] == 1
    assert "the revision does not load" in facts_r(tmp_path)[0]["message"]
    # The rules run on the revisions that loaded, so one round reports both.
    assert got["by_check"]["rule 3"] == 1
    (w / "clean" / "a20.json").write_bytes(a20)
    got = run_revisions(tmp_path / "again", w)
    assert got["by_check"] == {"rule 3": 1}


def facts_r(tmp: Path) -> list[dict[str, str]]:
    found: list[dict[str, str]] = json.loads((tmp / "work-r" / "facts.json").read_text())
    return found


def test_revisions_that_leave_no_room_for_five_edges(tmp_path: Path) -> None:
    w = f.write_writer(tmp_path / "w")
    for rid in ("a04", "a08", "a12", "a16", "a20"):
        rev = json.loads((w / "clean" / f"{rid}.json").read_text())
        rev["clean"]["nodes"] = rev["clean"]["nodes"][:1]  # the task alone, its loop not written
        (w / "clean" / f"{rid}.json").write_text(json.dumps(rev))
    got = run_revisions(tmp_path, w)
    assert got["by_check"].get("completeness") == 1


# ---------------------------------------------------------------- the injections row


def make_pair(tmp: Path) -> tuple[Path, Path, Path, Path]:
    w = f.write_writer(tmp / "w")
    table, sheet = f.write_inputs(tmp / "in")
    checks.record_passed(w, tmp / "passed", "base")
    checks.record_passed(w, tmp / "passed", "revisions")
    return tmp / "passed", f.write_injections(tmp / "e"), table, sheet


def test_a_complete_blind_batch_passes_and_its_set_is_recorded(tmp_path: Path) -> None:
    passed, e, table, sheet = make_pair(tmp_path)
    got = checks.injections_row(
        "pt", 1, passed, e, table, sheet, tmp_path / "gen-v1-pt", tmp_path / "wk", tmp_path / "log"
    )
    assert got["holds"] and got["manifest_sha256"]
    said = json.loads((tmp_path / "log" / "pt" / "attempt-1" / "set.json").read_text())
    assert said["manifest_sha256"] == got["manifest_sha256"]
    assert (tmp_path / "gen-v1-pt" / "parts_sheet.md").read_text() == f.table_text()


def test_an_incomplete_batch_is_recorded_never_returned(tmp_path: Path) -> None:
    passed, e, table, sheet = make_pair(tmp_path)
    inj = json.loads((e / "injections" / "a01.json").read_text())
    inj["error_class"] = "magnitude"
    inj["expected_check"] = "magnitude"
    (e / "injections" / "a01.json").write_text(json.dumps(inj))
    got = checks.injections_row(
        "pt", 1, passed, e, table, sheet, tmp_path / "gen-v1-pt", tmp_path / "wk", tmp_path / "log"
    )
    assert not got["holds"] and got["problems"] == {"the loader or completeness: CorpusError": 1}
    assert not (tmp_path / "log" / "pt" / "attempt-1" / "set.json").exists()


def test_a_passed_copy_changed_in_the_record_is_refused(tmp_path: Path) -> None:
    passed, e, table, sheet = make_pair(tmp_path)
    target = passed / "clean" / "a03.json"
    target.chmod(0o644)
    target.write_text("{}")
    got = checks.injections_row(
        "pt", 1, passed, e, table, sheet, tmp_path / "gen-v1-pt", tmp_path / "wk", tmp_path / "log"
    )
    assert not got["holds"] and "the assembly" in next(iter(got["problems"]))


def test_a_passed_copy_is_recorded_once_with_its_bytes(tmp_path: Path) -> None:
    w = f.write_writer(tmp_path / "w")
    checks.record_passed(w, tmp_path / "passed", "base")
    (w / "base.json").write_text("{}")
    with pytest.raises(checks.RefusedError):
        checks.record_passed(w, tmp_path / "passed", "base")


def test_injected_nodes_follow_r_pg_02_s_rule() -> None:
    clean = [{"id": "x"}, {"id": "y"}]
    assert checks.injected_nodes("a", clean, {"drop": ["y"]}) == [{"id": "x"}]
    with pytest.raises(checks.RefusedError):
        checks.injected_nodes("a", clean, {"replace": [], "drop": []})
    with pytest.raises(checks.RefusedError):
        checks.injected_nodes("a", clean, {"drop": ["z"]})


# ---------------------------------------------------------------- the command


def test_the_cli_prints_counts_only(tmp_path: Path) -> None:
    nodes = [n if n["id"] != "electrical.imu" else f.imu(50_000) for n in f.base_nodes()]
    w = write_base(tmp_path / "w", nodes)
    table, sheet = f.write_inputs(tmp_path / "in")
    argv = [sys.executable, "-I", str(HERE / "checks.py"), "base", "--dir", str(w)]
    argv += ["--table", str(table), "--sheet", str(sheet), "--work", str(tmp_path / "wk")]
    argv += ["--log", str(tmp_path / "log"), "--system", "pt", "--attempt", "1", "--round", "0"]
    done = subprocess.run(argv, capture_output=True, text=True, check=False)
    assert done.returncode == 1, done.stdout + done.stderr
    printed = json.loads(done.stdout)
    assert printed["facts"] == 2 and "imu" not in done.stdout and "sample_rate" not in done.stdout


def test_a_work_path_that_would_fail_every_packet_is_refused(tmp_path: Path) -> None:
    w = f.write_writer(tmp_path / "w")
    table, sheet = f.write_inputs(tmp_path / "in")
    for bad in ("planted-work", "work-a07"):
        with pytest.raises(checks.RefusedError):
            checks.revisions_row(w, table, sheet, tmp_path / bad, tmp_path / "log", "pt", 1, 0)
        assert not (tmp_path / bad).exists()


def test_an_unknown_system_is_refused(tmp_path: Path) -> None:
    with pytest.raises(checks.RefusedError):
        checks.attempt_log(tmp_path, "xx", 1)
