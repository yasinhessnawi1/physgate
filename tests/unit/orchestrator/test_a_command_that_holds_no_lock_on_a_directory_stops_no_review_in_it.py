"""A command stops "a review a killed decompose left" only in a directory it holds.

The first thing ``decompose`` and ``run`` do with a plan's review they find recorded in a run
directory is stop it, as what a killed decompose left. A command whose directory was not there
when it began holds no lock on it; a review in it by the time the command looks is a live
decompose's, made since, so the command stops none and goes on to its own refusal. The round
harness deals with a directory the same way, and only while no other command holds it.
"""

from __future__ import annotations

import contextlib
import subprocess
from collections.abc import Iterator
from pathlib import Path

import pytest
from test_a_review_session_a_killed_decompose_left_is_stopped_by_the_next_command import (
    SESSION,
    _killed_in_the_review,
    _settled,
    _side_file,
    review,
)
from test_decompose_reviews_the_plan_before_it_writes_anything import (
    Calls,
    StandIn,
    _exit,
    _verdict,
    calls,
)
from test_the_physgate_command_starts_and_decides import _run_args

from physgate.cli import main
from physgate.evaluation import harness_round
from physgate.evaluation.harness_round import RoundError
from physgate.orchestrator import cli, stop_signals
from physgate.orchestrator.processes import started_at

__all__ = ["calls", "review"]  # the fixtures, used by name


@pytest.fixture
def reviewing(
    tmp_path: Path, calls: Calls, review: subprocess.Popen[bytes]
) -> tuple[list[str], subprocess.Popen[bytes]]:
    """A run directory with its plan's review recorded and that review's session running."""
    started = started_at(review.pid)
    assert started is not None
    args = _killed_in_the_review(tmp_path, (SESSION, review.pid, started))
    assert _side_file(tmp_path).exists()
    return args, review


@pytest.fixture
def began_before_the_directory(monkeypatch: pytest.MonkeyPatch) -> None:
    """The command's door as it was when the directory was not there: nothing held, and said so."""

    @contextlib.contextmanager
    def absent(*_args: object, **_kwargs: object) -> Iterator[bool]:
        yield False

    monkeypatch.setattr(cli, "driving_alone", absent)


def _still_runs(process: subprocess.Popen[bytes]) -> bool:
    return not _settled(lambda: process.poll() is not None, 1.0)


def test_a_decompose_that_began_before_the_directory_was_made_stops_no_review_in_it(
    tmp_path: Path,
    reviewing: tuple[list[str], subprocess.Popen[bytes]],
    began_before_the_directory: None,
    capsys: pytest.CaptureFixture[str],
) -> None:
    args, review = reviewing
    capsys.readouterr()
    # Refused, as a directory that is not fresh always was; the review is not this command's.
    assert _exit(args, StandIn(_verdict())) == 2
    assert _still_runs(review), "a decompose stopped the review of a directory it does not hold"
    assert _side_file(tmp_path).exists()
    err = capsys.readouterr().err
    assert "a decomposition is never resumed" in err
    assert SESSION not in err


def test_a_run_that_began_before_the_directory_was_made_stops_no_review_in_it(
    tmp_path: Path,
    reviewing: tuple[list[str], subprocess.Popen[bytes]],
    began_before_the_directory: None,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _args, review = reviewing
    capsys.readouterr()
    assert main(_run_args(tmp_path)) == 2
    assert _still_runs(review), "a run stopped the review of a directory it does not hold"
    assert _side_file(tmp_path).exists()
    err = capsys.readouterr().err
    assert "no run configuration" in err
    assert SESSION not in err


@pytest.mark.parametrize("held", ["driving_alone", "driving"], ids=["driven", "decomposing"])
def test_the_round_harness_stops_no_review_in_a_directory_another_command_holds(
    tmp_path: Path, reviewing: tuple[list[str], subprocess.Popen[bytes]], held: str
) -> None:
    _args, review = reviewing
    run_dir = (tmp_path / "run").resolve()
    with getattr(stop_signals, held)(run_dir), pytest.raises(RoundError) as refused:
        harness_round._deal_with(tmp_path / "place", 1, 1, run_dir)  # noqa: SLF001
    assert refused.value.context["refused_because"] == "directory_held"
    assert refused.value.context["run_dir"] == str(run_dir)
    assert _still_runs(review), "the round stopped a review in a directory another command holds"
    assert _side_file(tmp_path).exists()
    assert not (tmp_path / "place").exists(), "a refused look wrote in the round's place"
    (tmp_path / "place").mkdir()  # the round's own place, where it says what it stopped
    # Nothing holds it now: it is what a killed decompose left, and the round stops it.
    assert harness_round._deal_with(tmp_path / "place", 1, 1, run_dir) is False  # noqa: SLF001
    assert _settled(lambda: review.poll() is not None, 10.0), "the left review still runs"
    assert not _side_file(tmp_path).exists()
