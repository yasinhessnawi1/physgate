"""A stopped round's two records files are written from its ledger, with the round's own bytes.

An R-ROLE-02 slot stopped with places left never reached ``_outputs``, so its round wrote no
records files. ``gather_stopped_round.py`` writes ``visible.trials.jsonl`` and
``ablation.<arm>.trials.jsonl`` from the ledger's assembled places, each line made by the
round's own ``_record_line``, in the round's order. It refuses, writing nothing, where a file
exists, the round ended, a place is of a protected tier, or the ledger is not the round's; it
leaves the ledger's bytes as they were, and what it prints names no record's content.
"""

from __future__ import annotations

import hashlib
import json
import sys
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

SCRIPTS = Path(__file__).resolve().parents[3] / "scripts" / "experiment" / "r_role_02"

ROUND_TESTS = Path(__file__).resolve().parent / "harness_round"
for _where in (ROUND_TESTS, SCRIPTS):
    if str(_where) not in sys.path:
        sys.path.insert(0, str(_where))

import gather_stopped_round  # noqa: E402
import test_an_ablation_arm_runs_beside_its_reference_and_is_never_read_as_the_harness as arm_round  # noqa: E402
from round_rig import make_rig  # noqa: E402

from physgate.evaluation.harness_round import ROUND_RECORD, _record_line  # noqa: E402
from physgate.evaluation.per_role.assemble import ExcludedTrial  # noqa: E402
from physgate.evaluation.per_role.report import (  # noqa: E402
    ControlFlags,
    Cost,
    GateCatches,
    ReviewCatches,
    TrialRecord,
)

ROUND = "abc123"
ARM = "skills_off"
MARK = "skills=off"
SENTINEL = "t.sentinel_never_shown"


def _record(task: str, trial: int, outcome: str, *, mark: str | None = None) -> dict[str, Any]:
    record = TrialRecord(
        suite="control_visible",
        task=task,
        arm="harness",
        trial=trial,
        outcome=outcome,  # type: ignore[arg-type]
        cost=Cost(tokens=1234, usd=Decimal("0.75"), basis="list_price", lower_bound=False),
        wall_clock_s=12.5,
        gate=GateCatches(checks_run=3, artefacts_caught=1, caught_after_reviewer_passed=0),
        review=ReviewCatches(reviews=2, failed=1, blocked=0),
        control=ControlFlags(no_gain_crossover=False),
        ablation=mark,
    )
    return record.model_dump(mode="json")


def _excluded(task: str, trial: int, *, mark: str | None = None) -> dict[str, Any]:
    record = ExcludedTrial(
        suite="control_visible",
        task=task,
        arm="harness",
        trial=trial,
        reason="unscored: the run's records say not to take its answer",
        ablation=mark,
    )
    return record.model_dump(mode="json")


def _place(index: int, tier: str = "visible", arm: str | None = None) -> dict[str, Any]:
    line: dict[str, Any] = {
        "index": index,
        "tier": tier,
        "brief_sha256": f"{index:064x}",
        "trial": index % 2,
        "seed": 100 + index % 2,
    }
    if arm is not None:
        line["arm"] = arm
    return line


def _header(order: list[dict[str, Any]], *, arm: str | None = ARM) -> dict[str, Any]:
    inputs: dict[str, Any] = {"role": "control", "tiers": ["visible"], "order_seed": "s"}
    if arm is not None:
        inputs["ablation"] = {"arm": arm, "params_sha256": "0" * 64}
    return {"kind": "round", "format": 1, "round": ROUND, "inputs": inputs, "order": order}


def _assembled(index: int, record: dict[str, Any], *, arm: str | None = None) -> dict[str, Any]:
    line: dict[str, Any] = {
        "kind": "assembled",
        "index": index,
        "attempt": 1,
        "run_dir": f"/runs/{ROUND}-{index:04d}-1",
        "outcome": record.get("outcome", "excluded"),
        "record": record,
        "harness_total": None,
    }
    if arm is not None:
        line["arm"] = arm
    return line


def _lay_out(tmp_path: Path, lines: list[dict[str, Any]], *, cut: bytes = b"") -> tuple[Path, Path]:
    """A ledger beneath a withheld root, and a slot's round directory naming the round."""
    place = tmp_path / "withheld" / "harness" / ROUND
    place.mkdir(parents=True)
    ledger = place / "ledger.jsonl"
    ledger.write_bytes(b"".join(json.dumps(x).encode() + b"\n" for x in lines) + cut)
    out = tmp_path / "slot" / "round"
    out.mkdir(parents=True)
    (out / "round.json").write_text(json.dumps({"format": 1, "round": ROUND, "done": False}))
    return ledger, out


def _run(
    ledger: Path, out: Path, capsys: pytest.CaptureFixture[str]
) -> tuple[int, dict[str, Any], str]:
    code = gather_stopped_round.main(["--ledger", str(ledger), "--out", str(out)])
    captured = capsys.readouterr()
    printed = captured.out + captured.err
    lines = captured.out.splitlines()
    assert len(lines) == 1, "one JSON line, whatever happened"
    return code, json.loads(lines[0]), printed


def _stopped_round() -> list[dict[str, Any]]:
    """Six places of harness and arm units; place 5 never assembled, place 0 assembled twice."""
    order = [
        _place(0),
        _place(1, arm=ARM),
        _place(2, arm=ARM),
        _place(3),
        _place(4),
        _place(5, arm=ARM),
    ]
    return [
        _header(order),
        _assembled(3, _record("t.two", 1, "fail")),
        _assembled(1, _record("t.one", 0, "pass", mark=MARK), arm=ARM),
        _assembled(0, _record("t.one", 0, "fail")),
        {"kind": "superseded", "index": 0, "attempt": 1},
        _assembled(0, _record("t.one", 0, "pass")),
        _assembled(4, _excluded("t.three", 0)),
        _assembled(2, _excluded("t.two", 1, mark=MARK), arm=ARM),
    ]


def test_the_harness_and_arm_files_hold_record_line_s_bytes_in_the_round_s_order(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    lines = _stopped_round()
    # A last line cut off by a kill: left out, and the ledger left as it was.
    ledger, out = _lay_out(tmp_path, lines, cut=b'{"kind": "assembled", "ind')
    before = ledger.read_bytes()
    withheld = sorted(p.name for p in ledger.parent.iterdir())

    code, said, _ = _run(ledger, out, capsys)

    assert code == 0
    by_index = {x["index"]: x for x in lines if x["kind"] == "assembled"}
    harness = b"".join(_record_line(by_index[i]) for i in (0, 3, 4))
    arm = b"".join(_record_line(by_index[i], arm=ARM) for i in (1, 2))
    assert (out / "visible.trials.jsonl").read_bytes() == harness
    assert (out / f"ablation.{ARM}.trials.jsonl").read_bytes() == arm
    # Place 0's last assembled line is the one taken, as the round takes it.
    first = json.loads((out / "visible.trials.jsonl").read_bytes().splitlines()[0])
    assert first["outcome"] == "pass"
    assert said == {
        "files": {
            "visible.trials.jsonl": {"sha256": hashlib.sha256(harness).hexdigest(), "lines": 3},
            f"ablation.{ARM}.trials.jsonl": {"sha256": hashlib.sha256(arm).hexdigest(), "lines": 2},
        }
    }
    assert ledger.read_bytes() == before
    assert sorted(p.name for p in ledger.parent.iterdir()) == withheld
    assert sorted(p.name for p in out.iterdir()) == sorted(
        ["round.json", "visible.trials.jsonl", f"ablation.{ARM}.trials.jsonl"]
    )


def test_a_round_without_an_arm_writes_the_visible_file_alone(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    lines = [
        _header([_place(0), _place(1), _place(2)], arm=None),
        _assembled(1, _record("t.one", 1, "pass")),
        _assembled(0, _record("t.one", 0, "fail")),
    ]
    ledger, out = _lay_out(tmp_path, lines)

    code, said, _ = _run(ledger, out, capsys)

    assert code == 0
    expected = _record_line(lines[2]) + _record_line(lines[1])
    assert (out / "visible.trials.jsonl").read_bytes() == expected
    assert list(said["files"]) == ["visible.trials.jsonl"]
    assert not list(out.glob("ablation.*"))


def test_a_set_with_no_assembled_place_is_not_written(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    lines = [_header([_place(0), _place(1, arm=ARM)]), _assembled(0, _record("t.one", 0, "pass"))]
    ledger, out = _lay_out(tmp_path, lines)

    code, said, _ = _run(ledger, out, capsys)

    assert code == 0
    assert said["files"][f"ablation.{ARM}.trials.jsonl"] is None
    assert not (out / f"ablation.{ARM}.trials.jsonl").exists()


@pytest.mark.parametrize("existing", ["visible.trials.jsonl", f"ablation.{ARM}.trials.jsonl"])
def test_either_file_already_there_refuses_and_nothing_is_written(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], existing: str
) -> None:
    ledger, out = _lay_out(tmp_path, _stopped_round())
    (out / existing).write_bytes(b"theirs\n")

    code, said, _ = _run(ledger, out, capsys)

    assert code != 0
    assert said == {"refused_because": "file_exists"}
    assert (out / existing).read_bytes() == b"theirs\n"
    assert sorted(p.name for p in out.iterdir()) == sorted(["round.json", existing])


def test_a_round_that_ended_is_refused(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    ledger, out = _lay_out(tmp_path, [*_stopped_round(), {"kind": "ended", "register_after": {}}])

    code, said, _ = _run(ledger, out, capsys)

    assert (code, said) == (1, {"refused_because": "round_ended"})
    assert sorted(p.name for p in out.iterdir()) == ["round.json"]


def test_a_protected_tier_s_assembled_place_is_refused_and_nothing_written(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    lines = [
        _header([_place(0), _place(1, tier="held_out")], arm=None),
        _assembled(0, _record("t.one", 0, "pass")),
        _assembled(1, _record(SENTINEL, 0, "pass")),
    ]
    ledger, out = _lay_out(tmp_path, lines)

    code, said, printed = _run(ledger, out, capsys)

    assert (code, said) == (1, {"refused_because": "protected_tier"})
    assert sorted(p.name for p in out.iterdir()) == ["round.json"]
    assert SENTINEL not in printed


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        (lambda h: {**h, "kind": "assembled"}, "not_a_round_header"),
        (lambda h: {**h, "round": "other1"}, "not_a_round_header"),
        (lambda h: {**h, "format": 2}, "not_a_round_header"),
    ],
)
def test_a_ledger_not_beginning_with_the_round_s_header_is_refused(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    change: Any,  # noqa: ANN401 - a header's change
    reason: str,
) -> None:
    lines = _stopped_round()
    ledger, out = _lay_out(tmp_path, [change(lines[0]), *lines[1:]])

    code, said, _ = _run(ledger, out, capsys)

    assert (code, said) == (1, {"refused_because": reason})
    assert sorted(p.name for p in out.iterdir()) == ["round.json"]


def test_an_output_directory_of_another_round_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    ledger, out = _lay_out(tmp_path, _stopped_round())
    (out / "round.json").write_text(json.dumps({"format": 1, "round": "other1"}))

    code, said, _ = _run(ledger, out, capsys)

    assert (code, said) == (1, {"refused_because": "out_not_the_round_s"})
    assert sorted(p.name for p in out.iterdir()) == ["round.json"]


def test_an_output_directory_beneath_the_withheld_root_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    ledger, _ = _lay_out(tmp_path, _stopped_round())
    inside = ledger.parent.parent.parent / "out"
    inside.mkdir()
    (inside / "round.json").write_text(json.dumps({"round": ROUND}))

    code, said, _ = _run(ledger, inside, capsys)

    assert (code, said) == (1, {"refused_because": "out_beneath_withheld_root"})
    assert sorted(p.name for p in inside.iterdir()) == ["round.json"]


def test_what_it_prints_names_no_record_s_content(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    order = [_place(0), _place(1, arm=ARM), _place(2)]
    lines = [
        _header(order),
        _assembled(0, _record(SENTINEL, 0, "pass")),
        _assembled(1, _record(SENTINEL, 0, "fail", mark=MARK), arm=ARM),
        _assembled(2, _excluded(SENTINEL, 1)),
    ]
    ledger, out = _lay_out(tmp_path, lines)

    code, said, printed = _run(ledger, out, capsys)

    assert code == 0
    for word in (SENTINEL, "pass", "fail", "excluded", "unscored", "outcome", "task", "/runs/"):
        assert word not in printed
    assert set(said) == {"files"}
    for summary in said["files"].values():
        assert set(summary) == {"sha256", "lines"}


def test_a_record_that_does_not_read_is_refused_without_its_text(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    broken = {**_record("t.one", 0, "pass"), "outcome": SENTINEL}
    lines = [_header([_place(0), _place(1)], arm=None), _assembled(0, broken)]
    ledger, out = _lay_out(tmp_path, lines)

    code, said, printed = _run(ledger, out, capsys)

    assert (code, said) == (1, {"refused_because": "record_unreadable"})
    assert SENTINEL not in printed
    assert sorted(p.name for p in out.iterdir()) == ["round.json"]


def test_a_harness_place_s_record_carrying_an_arm_s_mark_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    lines = [
        _header([_place(0), _place(1, arm=ARM)]),
        _assembled(0, _record(SENTINEL, 0, "pass", mark=MARK)),
    ]
    ledger, out = _lay_out(tmp_path, lines)

    code, said, printed = _run(ledger, out, capsys)

    assert (code, said) == (1, {"refused_because": "record_not_the_arm_s"})
    assert SENTINEL not in printed
    assert sorted(p.name for p in out.iterdir()) == ["round.json"]


def test_on_a_real_round_the_files_are_those_the_round_itself_writes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A round with an arm, taken one place at a time: stopped, then gathered, then ended.

    Gathered from the stopped round's own ledger, the ledger's bytes are left as they were and
    nothing beneath the round's directory changes; gathered from the ended round's ledger with
    its ``ended`` line taken away, the two files are the round's own, byte for byte.
    """
    rig = make_rig(tmp_path / "rig")
    for place in range(7):
        status, _ = arm_round._call(rig, place, resume=place > 0)
        assert status == "trial_assembled"
    ledger = arm_round._place(rig) / "ledger.jsonl"
    before = {p: p.read_bytes() for p in arm_round._place(rig).rglob("*") if p.is_file()}
    stopped = tmp_path / "stopped"
    stopped.mkdir()
    (stopped / ROUND_RECORD).write_bytes((rig.root / "out" / ROUND_RECORD).read_bytes())

    code, said, _ = _run(ledger, stopped, capsys)

    assert code == 0
    assert {p: p.read_bytes() for p in arm_round._place(rig).rglob("*") if p.is_file()} == before
    assert sum(f["lines"] for f in said["files"].values()) == 7

    status, _ = arm_round._call(rig, 7, resume=True)
    assert status == "done"
    ended = tmp_path / "copy" / "withheld" / "harness" / ledger.parent.name / ledger.name
    ended.parent.mkdir(parents=True)
    kept = [x for x in ledger.read_bytes().splitlines(keepends=True) if b'"ended"' not in x]
    ended.write_bytes(b"".join(kept))
    whole = tmp_path / "whole"
    whole.mkdir()
    (whole / ROUND_RECORD).write_bytes((rig.root / "out" / ROUND_RECORD).read_bytes())

    code, said, _ = _run(ended, whole, capsys)

    assert code == 0
    for name in ("visible.trials.jsonl", f"ablation.{arm_round.ARM}.trials.jsonl"):
        assert (whole / name).read_bytes() == (rig.root / "out" / name).read_bytes()
        assert said["files"][name]["lines"] == 4
