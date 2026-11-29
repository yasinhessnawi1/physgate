"""The raw record holds the sha256 and the byte length of the prompt its session was given.

Beside the pins' ``brief_sha256``, which is computed again from the task, the record carries
``prompt_sha256`` and ``prompt_bytes``, taken from the very text passed to the session, so a
reader can tell that the session was given the bytes the harness trial's brief file holds, and
not only that the task would give them. They lie outside the pins, which the comparison with
the harness arm holds to an exact list; a record written before them is read as it always was.
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path
from typing import Any

import pytest
from test_the_two_arms_differ_in_the_harness_alone import TASK, _harness_run, _raw_dir

BASELINE_TESTS = Path(__file__).resolve().parents[1] / "baseline"
if str(BASELINE_TESTS) not in sys.path:
    sys.path.insert(0, str(BASELINE_TESTS))

from baseline_fixtures import config, setup_for, stand_in_store  # noqa: E402

from physgate.evaluation.per_role.arms import raw  # noqa: E402
from physgate.evaluation.per_role.arms.compare import differences  # noqa: E402
from physgate.evaluation.tiers.issued import issued_bytes  # noqa: E402

#: A prompt no task gives, with characters of more than one byte each, so its length in bytes
#: is not its length in characters.
SENT = "Hold the arm: G(s) = 1 / (s² + 2 s + 3), within ±2.5 V; answer in answer.json.\n"


class Session:
    """``run_session`` as the raw arm calls it: what it was given, kept; no binary."""

    def __init__(self) -> None:
        self.given: list[str] = []

    def __call__(
        self,
        prompt: str,
        _setup: Any,  # noqa: ANN401
        work: Path,
        *,
        cap: int,  # noqa: ARG002
        identity: list[tuple[int, int]],
    ) -> dict[str, Any]:
        self.given.append(prompt)
        (work / "worktree").mkdir(parents=True)
        identity.extend((i.st_dev, i.st_ino) for i in (work.stat(), (work / "worktree").stat()))
        return {"end": "ended", "held_out_seen": False}


def _ran(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[dict[str, Any], Path, str]:
    made = stand_in_store(tmp_path / "s")
    task = made.tasks["visible"][0]
    session = Session()
    monkeypatch.setattr(raw, "run_session", session)
    harness = tmp_path / "trial" / "harness"
    harness.mkdir(parents=True)
    setup = setup_for(config(task, made), "control")
    record = raw.run_raw(task, setup, tmp_path / "trial" / "place", cap=1, harness=harness)
    (given,) = session.given
    assert issued_bytes(task) == given.encode()
    return record, harness / "raw.json", given


def test_the_record_holds_the_digest_and_length_of_the_prompt_as_sent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    record, written, given = _ran(tmp_path, monkeypatch)
    sent = given.encode()
    for found in (record, json.loads(written.read_text())):
        assert found.get("prompt_sha256") == hashlib.sha256(sent).hexdigest()
        assert found.get("prompt_bytes") == len(sent)
        # The task's brief file holds these bytes: the recomputed digest is the same.
        assert found["pins"]["brief_sha256"] == found.get("prompt_sha256")
        assert "prompt_sha256" not in found["pins"] and "prompt_bytes" not in found["pins"]


def test_the_digest_is_of_the_bytes_sent_never_of_the_task_computed_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    made = stand_in_store(tmp_path / "s")
    task = made.tasks["visible"][0]
    session = Session()
    monkeypatch.setattr(raw, "run_session", session)
    # Whatever builds the prompt, the record holds what the session was given.
    monkeypatch.setattr(raw, "issued_text", lambda _task: SENT)
    harness = tmp_path / "trial" / "harness"
    harness.mkdir(parents=True)
    setup = setup_for(config(task, made), "control")
    record = raw.run_raw(task, setup, tmp_path / "trial" / "place", cap=1, harness=harness)
    assert session.given == [SENT]
    assert len(SENT.encode()) > len(SENT)
    assert record.get("prompt_sha256") == hashlib.sha256(SENT.encode()).hexdigest()
    assert record.get("prompt_bytes") == len(SENT.encode())
    assert record["pins"]["brief_sha256"] != record.get("prompt_sha256")


def test_a_raw_record_with_or_without_the_prompt_s_digest_is_compared_alike(
    tmp_path: Path,
) -> None:
    run_dir = _harness_run(tmp_path)
    raw_dir = _raw_dir(tmp_path)
    kept = json.loads((raw_dir / "raw.json").read_text())
    assert "prompt_sha256" not in kept  # as a record written before the fields
    before = differences(run_dir, raw_dir, role="control", task=TASK)
    data = issued_bytes(TASK)
    kept.update(prompt_sha256=hashlib.sha256(data).hexdigest(), prompt_bytes=len(data))
    (raw_dir / "raw.json").write_text(json.dumps(kept))
    assert before == differences(run_dir, raw_dir, role="control", task=TASK) == []
