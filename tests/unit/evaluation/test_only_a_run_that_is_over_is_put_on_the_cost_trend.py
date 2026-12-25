"""Only a run that is over is put on the cost trend.

The trend keeps one line per run at a sheet's prices and names the run by its manifest, which a
resume does not change. A halted run's cost put on it stayed, too low, and the whole cost was
then refused as a repeat.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from observe_rig import drive, start, target_repo

from physgate.cli import main
from physgate.evaluation.observe.cost import read_trend

NEW = "2026-10-16"


def _cut(whole: bytes, *, halted: bool) -> bytes:
    """The run as far as its first session's end: killed there, or halted on spent retries."""
    kept = whole.splitlines(keepends=True)
    ended = next(i for i, raw in enumerate(kept) if json.loads(raw)["kind"] == "session_ended")
    if not halted:
        return b"".join(kept[: ended + 1])
    last = json.loads(kept[ended])
    shared = {k: last[k] for k in ("ts", "run_id", "gate_mode")}
    halt = {
        **shared,
        "seq": last["seq"] + 1,
        "kind": "halted",
        "reason": "infrastructure_exhausted",
        "detail": "the retries are spent",
    }
    return b"".join(kept[: ended + 1]) + json.dumps(halt).encode() + b"\n"


@pytest.mark.parametrize(("halted", "step"), [(True, "halted"), (False, "attempt")])
def test_a_run_that_is_not_over_is_priced_and_never_put_on_the_trend(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], halted: bool, step: str
) -> None:
    repo = target_repo(tmp_path)
    cfg = start(tmp_path, "run-a", repo, "electrical")
    run, trend = tmp_path / "run-a", tmp_path / "trend.jsonl"
    drive(tmp_path, cfg, repo)
    log = run / "events.jsonl"
    whole = log.read_bytes()
    log.write_bytes(_cut(whole, halted=halted))
    argv = ["cost", "--run-dir", str(run), "--prices", NEW]
    capsys.readouterr()
    assert main([*argv, "--append", str(trend)]) == 2
    said = json.loads(capsys.readouterr().err)
    assert "not over" in said["error"] and said["next_step"] == step
    assert not trend.exists()
    # Its cost so far is still printed, and once the run is over its line is taken.
    assert main(argv) in (0, 1)
    log.write_bytes(whole)
    assert main([*argv, "--append", str(trend)]) in (0, 1)
    assert len(read_trend(trend)) == 1
