"""Only a run that is over is put on the cost trend.

The trend keeps one line per run at a sheet's prices and names the run by its manifest, which a
resume does not change. A halted run's cost put on it stayed, too low, and the whole cost was
then refused as a repeat. A run whose plan call failed is over, except where the account's usage
limit stopped the call: that plan is made again when the limit resets, and a plan made again with
the same run id and inputs is the same run to the trend.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from knowledge_fixture import build_fixture_library
from observe_rig import config, drive, start, target_repo

from physgate.cli import main
from physgate.evaluation.observe.cost import read_trend
from physgate.orchestrator.decompose import Outcome, start_run
from physgate.orchestrator.protocols import MessageUsage, Usage
from physgate.orchestrator.usage_limit import UsageLimit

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


def _plan_failed(root: Path, where: str, repo: Path, cause: str) -> Path:
    """A run named ``run-a`` in the directory ``where``, whose plan call ended for ``cause``."""
    spent = Usage(
        input_tokens=10, output_tokens=5, cache_read_input_tokens=0, cache_creation_input_tokens=0
    )
    failed = Outcome.model_validate(
        {
            "session_id": f"plan-{where}",
            "ok": False,
            "cause": cause,
            "detail": "the call ended with no plan",
            "plan": None,
            "usage": (MessageUsage(message_id="m1", usage=spent),),
            "model": "claude-sonnet-5",
            "num_turns": 1,
            "usage_limit": UsageLimit(resets=None) if cause == "usage_limit" else None,
        }
    )
    library = root / "library"
    start_run(
        failed,
        config=config("run-a", repo),
        run_dir=root / where,
        target_repo=repo,
        library=library if library.exists() else build_fixture_library(library),
    ).close()
    return root / where


def _append_to(trend: Path, run: Path) -> list[str]:
    return ["cost", "--run-dir", str(run), "--prices", NEW, "--append", str(trend)]


def test_a_run_whose_plan_call_failed_is_over_and_put_on_the_trend_once(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    repo = target_repo(tmp_path)
    trend = tmp_path / "trend.jsonl"
    argv = _append_to(trend, _plan_failed(tmp_path, "first", repo, "no_result"))
    capsys.readouterr()
    assert main(argv) in (0, 1), capsys.readouterr().err
    (line,) = read_trend(trend)
    assert line.usd > 0
    # The trend still takes a run once.
    assert main(argv) == 2
    # The plan made again under the same run id is the same run to it, wherever it was made.
    again = _plan_failed(tmp_path, "again", repo, "no_result")
    capsys.readouterr()
    assert main(_append_to(trend, again)) == 2
    assert "already holds this run" in json.loads(capsys.readouterr().err)["error"]


@pytest.mark.parametrize("limit_on_the_line", [True, False])
def test_a_plan_the_usage_limit_stopped_waits_and_leaves_its_place_to_the_plan_made_again(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], limit_on_the_line: bool
) -> None:
    repo = target_repo(tmp_path)
    trend = tmp_path / "trend.jsonl"
    stopped = _plan_failed(tmp_path, "stopped", repo, "usage_limit")
    if not limit_on_the_line:
        # The line may leave the limit out; its words name the cause all the same.
        log = stopped / "events.jsonl"
        lines = [json.loads(raw) for raw in log.read_bytes().splitlines()]
        assert lines[-1].pop("usage_limit") is not None
        log.write_text("".join(json.dumps(line) + "\n" for line in lines))
    capsys.readouterr()
    assert main(_append_to(trend, stopped)) == 2
    assert "usage limit" in json.loads(capsys.readouterr().err)["error"]
    assert not trend.exists()
    # Its cost is printed without a trend, and the plan made again has the run's place on it.
    assert main(["cost", "--run-dir", str(stopped), "--prices", NEW]) in (0, 1)
    again = _plan_failed(tmp_path, "again", repo, "no_result")
    assert main(_append_to(trend, again)) in (0, 1)
    assert len(read_trend(trend)) == 1
