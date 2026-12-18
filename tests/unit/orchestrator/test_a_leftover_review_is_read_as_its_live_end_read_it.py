"""A review a killed orchestrator left behind is read as its live end would have read it.

A resume reads a leftover review's streams, one per invocation, each result held to the lines of
every stream up to it. For a review that compacted and held a cut response the leftover reader
gives the same lines as the live end (``accounting.reconcile``) and finds nothing wrong. A stream
with no result has no totals to read its boundaries' calls from; the next stream's result,
whose totals are the whole session's, counts them, once.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from account_shapes import (
    ONE_CALL,
    ONE_CUT_LINE,
    ONE_LINES,
    ONE_TOTALS,
    THREE_CUT_LINE,
    THREE_LINES,
    THREE_TOTALS,
    _plus,
    _result,
    stream_of,
)
from orch_helpers import make_config

from physgate.orchestrator.accounting import reconcile
from physgate.orchestrator.credentials import Credential
from physgate.orchestrator.dispatch import ClaudeDispatcher
from physgate.orchestrator.merge import RunGit
from physgate.orchestrator.ports import Leftover


def _read(tmp_path: Path, streams: list[str]) -> Leftover:
    run_dir = tmp_path / "run"
    sdir = run_dir / "reviews" / "rv"
    sdir.mkdir(parents=True)
    names = ("stdout.jsonl", *(f"stdout-repair-{n}.jsonl" for n in range(1, len(streams))))
    for name, text in zip(names, streams, strict=True):
        (sdir / name).write_text(text)
    dispatcher = ClaudeDispatcher(
        config=make_config(),
        run=RunGit(repo=run_dir, run_dir=run_dir, run_id="run-1"),
        store_root=run_dir / "store",
        install_bin=Path("/nonexistent/install/bin/x"),
        binary="/nonexistent/claude",
        base_url=None,
        credential=Credential("api_key", "sk-ant-test-dummy-not-a-credential"),
        review_root=Path("/nonexistent/review-scratch"),
    )
    return dispatcher._read_leftover(  # noqa: SLF001 - the one reader of a leftover's streams
        sdir, "rv", 999_999, 0, False, "reviewer", streams=names
    )


@pytest.mark.parametrize(
    ("totals", "lines", "cut", "sizes", "terminal"),
    [
        pytest.param(ONE_TOTALS, ONE_LINES, ONE_CUT_LINE, (988_451,), "api_error", id="one"),
        pytest.param(
            THREE_TOTALS,
            THREE_LINES,
            THREE_CUT_LINE,
            (942_153, 1_078_589, 1_014_551),
            "completed",
            id="three",
        ),
    ],
)
def test_the_leftover_reader_gives_the_live_end_s_lines_and_finds_nothing(  # noqa: PLR0913
    tmp_path: Path,
    totals: object,
    lines: list[object],
    cut: object,
    sizes: tuple[int, ...],
    terminal: str,
) -> None:
    result = _result(totals, terminal=terminal)  # type: ignore[arg-type]
    left = _read(tmp_path, [stream_of([*lines, cut], sizes, result)])  # type: ignore[list-item]
    assert left.tampered is None, left.tampered
    live = reconcile(
        result,
        [*lines, cut],  # type: ignore[list-item]
        compactions=len(sizes),
        message_id="compaction-1",
        pre_tokens=sizes,
    )
    assert left.usage == live
    assert _plus(*(m.usage for m in left.usage if m.counted)) == totals


def test_a_stream_with_no_result_has_its_boundary_counted_by_the_next_once(
    tmp_path: Path,
) -> None:
    totals = _plus(*(m.usage for m in ONE_LINES), ONE_CALL, ONE_CALL)
    first = stream_of(ONE_LINES[:10], (988_451,), None)
    resumed = stream_of(ONE_LINES[10:], (988_451,), _result(totals, terminal="completed"))
    left = _read(tmp_path, [first, resumed])
    assert left.tampered is None, left.tampered
    calls = [m for m in left.usage if m.compaction]
    assert len(calls) == 1
    assert calls[0].usage == _plus(ONE_CALL, ONE_CALL)
    assert _plus(*(m.usage for m in left.usage if m.counted)) == totals
