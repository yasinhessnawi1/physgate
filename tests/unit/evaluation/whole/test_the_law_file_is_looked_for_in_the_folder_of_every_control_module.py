"""The export looks for the law file in the folder of every control module of the design.

A plan may hold two control modules, an estimator and a balance controller say, and nothing says
the law lies in the first one's folder. The recorded log here plans two, ``c1`` and ``c3``, and
both merged. One file is the design's law wherever it lies, and it is held to its vectors and the
run's interface as it always was. Two files say two things about what the firmware runs, so the
answer is ambiguous and both are named. None is ``law_missing``. A module that a restart replaced,
or that a person took out of the plan, is no part of the design.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from test_a_recorded_design_s_law_is_exported_when_it_reproduces_its_own_vectors import (
    _LAW,
    COEFFICIENTS,
    SETTINGS,
    Values,
    _bytes,
    _file,
    _git,
    _node,
    _nothing_written,
    _out,
)

from physgate.evaluation.whole.export import _control_directories, export_whole_run
from physgate.orchestrator.events import Merged, parse_events
from physgate.state.store import Store

_RECORDED = Path(__file__).resolve().parent / "recorded_runs" / "records_two_sign_offs_owed.jsonl"
FIRST, SECOND = "modules/c1/law.json", "modules/c3/law.json"
LAW = _LAW.read_bytes()


def _export(tmp_path: Path, files: dict[str, bytes], stated: Values | None = None) -> Any:
    """The export of a finished run of two control modules whose last merge holds ``files``."""
    base = Path(os.path.realpath(tmp_path))
    repo = base / "target"
    repo.mkdir()
    _git(repo, "init", "-q")
    for name, body in {"README": b"x", **files}.items():
        (repo / name).parent.mkdir(parents=True, exist_ok=True)
        (repo / name).write_bytes(body)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "v0")
    log = _RECORDED.read_bytes()
    last = [e.merge_commit for e in parse_events(log, log="log") if isinstance(e, Merged)][-1]
    run = base / "run"
    (run / "store").mkdir(parents=True)
    (run / "events.jsonl").write_bytes(
        log.replace(last.encode(), _git(repo, "rev-parse", "HEAD").encode())
    )
    nodes = [
        _node(
            "control.balance_controller", {**COEFFICIENTS, **(stated or {})}, "control", "control"
        ),
        _node("firmware.loop_timing", SETTINGS, "firmware", "firmware"),
        _node("interface.imu", {"output_data_rate": (208, "Hz")}, "firmware", "cross", "interface"),
    ]
    store = Store(run / "store")
    try:
        for node in nodes:
            assert store.write_node(node, node["owner_role"]).accepted
    finally:
        store.close()
    return export_whole_run(run, _out(tmp_path), repository=repo)


@pytest.mark.parametrize("path", [FIRST, SECOND])
def test_the_law_is_exported_from_whichever_control_module_holds_it(
    tmp_path: Path, path: str
) -> None:
    record = _export(tmp_path, {path: LAW})
    assert record.status == "exported", (record.law_reason, record.law_detail)
    assert record.law_path == path
    assert record.vector_rows == 30
    answer = json.loads(_out(tmp_path).read_bytes())
    assert answer["controller"]["structure"] == "sampled_law"


def test_no_law_file_in_any_control_module_s_folder_is_law_missing(tmp_path: Path) -> None:
    # A file in a module of another role is no control module's statement.
    record = _export(tmp_path, {"modules/s2/law.json": LAW, "law.json": LAW})
    assert record.status == "law_missing"
    _nothing_written(_out(tmp_path))


@pytest.mark.parametrize(
    "second",
    [_bytes({**_file(), "command": "other"}), b"{ not a law", LAW],
    ids=["another law", "no law", "the same bytes"],
)
def test_two_law_files_are_ambiguous_and_both_are_named(tmp_path: Path, second: bytes) -> None:
    record = _export(tmp_path, {FIRST: LAW, SECOND: second})
    assert record.status == "ambiguous"
    assert record.law_reason == "two_law_files"
    assert FIRST in record.law_detail and SECOND in record.law_detail
    _nothing_written(_out(tmp_path))


def test_a_law_in_the_second_module_is_still_held_to_its_vectors(tmp_path: Path) -> None:
    law = _file()
    law["vectors"][0]["rows"][-1]["duty"] = 0.123
    record = _export(tmp_path, {SECOND: _bytes(law)})
    assert record.status == "law_unverified"
    assert record.law_reason == "vector_not_reproduced"
    _nothing_written(_out(tmp_path))


def test_a_law_in_the_second_module_is_still_held_to_the_run_s_interface(tmp_path: Path) -> None:
    law = {**_file(), "sensor_delay": {"quantity": "sensor_age"}}
    record = _export(tmp_path, {SECOND: _bytes(law)}, {"sensor_age": (0.001, "s")})
    assert record.status == "law_unverified"
    assert record.law_reason == "delay_or_limit_not_stated_by_the_interface"
    _nothing_written(_out(tmp_path))


def _state(*subtasks: tuple[str, str, str, str]) -> Any:
    """A run's state as the export reads it: ``(id, role, directory, status)`` in plan order."""
    return SimpleNamespace(
        order=[one[0] for one in subtasks if one[3] != "superseded"],
        subtasks={
            name: SimpleNamespace(
                plan=SimpleNamespace(assigned_role=role, module_dir=directory), status=status
            )
            for name, role, directory, status in subtasks
        },
    )


def test_a_folder_a_restart_or_a_second_pass_repeats_counts_once() -> None:
    state = _state(
        ("c1", "control", "modules/c1", "superseded"),
        ("c1-r1", "control", "modules/c1", "done"),
        ("c3", "control", "modules/c3", "done"),
        ("c3-again", "control", "modules/c3", "done"),
        ("s2", "electrical", "modules/s2", "done"),
    )
    assert _control_directories(state) == ("modules/c1", "modules/c3")


def test_a_replaced_module_and_one_taken_out_of_the_plan_are_no_part_of_the_design() -> None:
    state = _state(
        ("c0", "control", "modules/c0", "superseded"),
        ("c1", "control", "modules/c1", "done"),
        ("c3", "control", "modules/c3", "removed"),
    )
    assert _control_directories(state) == ("modules/c1",)
