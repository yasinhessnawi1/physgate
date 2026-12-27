"""An ordinary run that ended complete gets one build guide by itself, and nothing of it changes.

Held here: which runs get one; that the person's no holds, also for a later command; that a second
end, two at once or one after a crash starts no second writer; that the page is told why where no
guide could be begun; and that the run's log, configuration, exit status and output are as without
it. The AI is a scripted session, or a stand-in program that is never a model.
"""

from __future__ import annotations

import contextlib
import dataclasses
import fcntl
import hashlib
import json
import os
import signal
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import whole_run_rig as whole
from scripted_session import SETTINGS, Clock, Say, ScriptedSession

from physgate import cli as command
from physgate.build.drawings import run as drawings
from physgate.build.firmware import run as firmware
from physgate.build.guide.folder import GUIDE_FILE, guide_of
from physgate.build.guide.progress import GONE, STATUS_FILE, Progress, as_seen, read_progress
from physgate.build.guide.writer import after_run, cli
from physgate.build.guide.writer import status as status_module
from physgate.build.guide.writer.call import CALLS_DIR, TIME_S
from physgate.build.guide.writer.folder_in import now_utc, tell
from physgate.build.guide.writer.status import Ended
from physgate.build.models3d import convert
from physgate.build.schematics import run as schematics
from physgate.collaborator import call as one_turn
from physgate.orchestrator import cli as orchestrator_cli
from physgate.orchestrator import queue, stop_signals
from physgate.orchestrator.autopilot import STOPS_FILE
from physgate.orchestrator.events import read_events
from physgate.orchestrator.exceptions import QueueError
from physgate.orchestrator.processes import started_at
from physgate.orchestrator.replay import replay
from physgate.orchestrator.run_config import load_run_config, write_run_config
from physgate.orchestrator.stop_signals import RunDrivenError

DUMMY = "sk-ant-oat-dummy-not-a-credential"
_NO_TOKENS = '{"schema_version": 1, "kind": "build_guide_choice", "wanted": true, "tokens": 0}'
RECORDED = Path(__file__).parents[1] / "orchestrator" / "recorded"


@pytest.fixture(autouse=True)
def no_real_call(monkeypatch: pytest.MonkeyPatch) -> None:
    """No row here can reach a binary, whatever it breaks."""

    def refuse(*_: object, **__: object) -> str:
        pytest.fail("the real binary was asked for")

    monkeypatch.setattr(one_turn, "claude_binary", refuse)


def _run(root: Path, *, finished: bool = True, **changed: Any) -> Path:  # noqa: ANN401
    """The whole made-up run, as an ordinary one: its gate refuses."""
    run_dir = whole.plant(root, finished=finished)
    config = load_run_config(run_dir / "run.json")
    (run_dir / "run.json").unlink()
    write_run_config(run_dir / "run.json", config.model_copy(update={"gate_mode": "on", **changed}))
    return run_dir


class _Begun:
    """What stands where the writer's process is started: it only counts."""

    def __init__(self) -> None:
        self.given: list[tuple[Path, Path, int]] = []

    def __call__(self, run_dir: Path, folder: Path, tokens: int) -> int:
        self.given.append((run_dir, folder, tokens))
        return 1


def _after(run_dir: Path, name: str = "run", code: int = 0, **more: Any) -> _Begun:  # noqa: ANN401
    begun = _Begun()
    home = run_dir.parent.parent / "home"
    home.mkdir(exist_ok=True)
    after_run.after(run_dir, name, code, begin=begun, home=home, **more)
    return begun


def _status(run_dir: Path) -> Progress:
    assert (run_dir / "build_guide" / STATUS_FILE).is_file(), "the page was told nothing"
    found = read_progress((run_dir / "build_guide" / STATUS_FILE).read_bytes())
    assert found is not None
    return found


def _bytes(run_dir: Path) -> dict[str, str]:
    return {
        str(path.relative_to(run_dir)): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(run_dir.rglob("*"))
        if path.is_file() and path.relative_to(run_dir).parts[0] != "build_guide"
    }


def _scripted(session: ScriptedSession, clock: Clock) -> Callable[..., int]:
    def write(args: Any, environ: Any, **more: Any) -> int:  # noqa: ANN401
        return cli.write(args, environ, (session, SETTINGS), clock, **more)

    return write


def _good(clock: Clock) -> ScriptedSession:
    answers = (whole.places(), whole.assembly(), whole.texts())
    return ScriptedSession(clock, *(Say(answer=one) for one in answers))


# -- which runs ----------------------------------------------------------------------------------


@pytest.mark.parametrize("name", ["run", "resume"])
def test_a_complete_run_gets_its_guide_and_the_page_is_told_at_once(
    tmp_path: Path, name: str, capsys: pytest.CaptureFixture[str]
) -> None:
    run_dir = _run(tmp_path)
    before = _bytes(run_dir)
    begun = _after(run_dir, name).given
    assert len(begun) == 1
    ((given, folder, tokens),) = begun
    assert (given, tokens) == (run_dir.resolve(), after_run.TOKENS)
    assert folder.parent == tmp_path.resolve() / after_run.WORK
    assert (_status(run_dir).state, _status(run_dir).stage) == ("writing", "reading")
    said = capsys.readouterr()
    # The run's own result is read from the output: nothing is added there.
    assert said.out == ""
    assert json.loads(said.err)["pid"] == 1
    # And what is refused meanwhile, which a person may want to do next.
    for words in ("resume", "drawings", "queue"):
        assert words in json.loads(said.err).get("until_it_ends", "")
    assert _bytes(run_dir) == before


@pytest.mark.parametrize("code", [1, 2, 75, 76, -15])
def test_a_run_that_ended_any_other_way_gets_none(tmp_path: Path, code: int) -> None:
    run_dir = _run(tmp_path)
    assert _after(run_dir, code=code).given == []
    assert not (run_dir / "build_guide").exists()


def test_a_run_whose_log_does_not_say_that_the_design_passed_gets_none(tmp_path: Path) -> None:
    run_dir = _run(tmp_path, finished=False)
    assert _after(run_dir).given == []
    assert not (run_dir / "build_guide").exists()


@pytest.mark.parametrize(
    ("state", "wanted"),
    [("finished", 1), ("finished_with_open_points", 1), ("unfinished", 0)],
)
def test_a_design_that_is_whole_gets_its_guide_also_with_open_points(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, state: str, wanted: int
) -> None:
    run_dir = _run(tmp_path)
    real = status_module.ended

    def ended(log: bytes, commit: str) -> Ended:
        found = real(log, commit)
        status = found.status.model_copy(update={"state": state})
        return dataclasses.replace(found, status=status)

    monkeypatch.setattr(after_run, "ended", ended)
    assert len(_after(run_dir).given) == wanted


@pytest.mark.parametrize("name", ["decompose", "restart-role", "queue"])
def test_no_other_command_asks_for_one(tmp_path: Path, name: str) -> None:
    assert _after(_run(tmp_path), name).given == []


@pytest.mark.parametrize(
    "marked",
    [
        {"reportable": True},
        {"ablation": True},
        {"held_out": (Path("/nowhere/held"),)},
        {"held_out_canaries": ("canary-0123456789abcdef",)},
        {"withheld_whole": (Path("/nowhere/runs"),)},
        {"gate_mode": "observe"},
        {"gate_mode": "off"},
    ],
)
def test_a_run_whose_record_says_that_it_is_measured_is_never_given_one(
    tmp_path: Path, marked: dict[str, Any]
) -> None:
    config = load_run_config(_run(tmp_path) / "run.json")
    assert not after_run.measured(config)
    assert after_run.measured(config.model_copy(update=marked))


@pytest.mark.parametrize("wanted", [None, True])
def test_a_measured_run_gets_none_also_where_one_is_asked_for(
    tmp_path: Path, wanted: bool | None
) -> None:
    run_dir = _run(tmp_path, gate_mode="observe")
    assert _after(run_dir, wanted=wanted).given == []
    assert not (run_dir / "build_guide").exists()


def test_a_run_an_autopilot_drove_gets_one_only_when_asked(tmp_path: Path) -> None:
    run_dir = _run(tmp_path)
    assert _after(run_dir, "autopilot").given == []
    # Nor when a person later takes that run up by hand.
    (run_dir / STOPS_FILE).write_text("{}\n")
    assert _after(run_dir, "resume").given == []
    assert len(_after(run_dir, "autopilot", wanted=True).given) == 1


# -- the person's choice -------------------------------------------------------------------------


def test_a_no_holds_for_this_command_and_for_later_ones(tmp_path: Path) -> None:
    run_dir = _run(tmp_path)
    assert _after(run_dir, wanted=False).given == []
    after_run.choose(run_dir, wanted=False)
    after_run.choose(run_dir, wanted=None)
    assert _after(run_dir, "resume").given == []
    assert not (run_dir / "build_guide").exists()
    after_run.choose(run_dir, wanted=True)
    assert len(_after(run_dir, "resume").given) == 1


@pytest.mark.parametrize("held", ["", "{}", '{"wanted": true}', _NO_TOKENS, "large", "link"])
def test_a_choice_that_cannot_be_read_is_a_no(tmp_path: Path, held: str) -> None:
    run_dir = _run(tmp_path)
    if held == "link":
        after_run.choose(run_dir, wanted=True)
        (run_dir / after_run.CHOICE).rename(tmp_path / "elsewhere")
        (run_dir / after_run.CHOICE).symlink_to(tmp_path / "elsewhere")
    elif held == "large":
        after_run.choose(run_dir, wanted=True)
        with (run_dir / after_run.CHOICE).open("a") as out:
            out.write(" " * after_run.MAX_CHOICE_BYTES)
    else:
        (run_dir / after_run.CHOICE).write_text(held)
    assert _after(run_dir).given == []


def test_a_choice_is_never_written_into_a_run_that_another_command_drives(tmp_path: Path) -> None:
    run_dir = _run(tmp_path)
    before = _bytes(run_dir)
    fd = os.open(run_dir, os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        after_run.choose(run_dir, wanted=False)
        assert _bytes(run_dir) == before
    finally:
        os.close(fd)
    after_run.choose(run_dir, wanted=False)
    assert after_run.kept(run_dir).wanted is False


def test_a_choice_is_never_written_into_a_measured_run(tmp_path: Path) -> None:
    run_dir = _run(tmp_path, gate_mode="observe")
    before = _bytes(run_dir)
    after_run.choose(run_dir, wanted=False)
    assert _bytes(run_dir) == before


def test_the_most_tokens_a_person_gave_hold_when_a_later_command_names_none(tmp_path: Path) -> None:
    run_dir = _run(tmp_path)
    after_run.choose(run_dir, wanted=None, tokens=5000)
    # The run stopped for the usage limit, and is taken up again without the number.
    assert _after(run_dir, code=75, tokens=5000).given == []
    after_run.choose(run_dir, wanted=None)
    assert [tokens for _, _, tokens in _after(run_dir, "resume").given] == [5000]


def test_the_most_tokens_named_last_are_the_ones_that_hold(tmp_path: Path) -> None:
    run_dir = _run(tmp_path)
    after_run.choose(run_dir, wanted=None, tokens=5000)
    after_run.choose(run_dir, wanted=None, tokens=7000)
    assert after_run.kept(run_dir).tokens == 7000
    # Where the number of this command could not be kept, it still holds for this command.
    ((_, _, tokens),) = _after(run_dir, tokens=9000).given
    assert tokens == 9000


def test_the_yes_or_no_and_the_most_tokens_are_kept_beside_each_other(tmp_path: Path) -> None:
    run_dir = _run(tmp_path)
    after_run.choose(run_dir, wanted=False)
    after_run.choose(run_dir, wanted=None, tokens=5000)
    assert after_run.kept(run_dir).wanted is False
    after_run.choose(run_dir, wanted=True)
    assert (after_run.kept(run_dir).wanted, after_run.kept(run_dir).tokens) == (True, 5000)


def test_a_number_added_to_a_choice_that_cannot_be_read_leaves_it_a_no(tmp_path: Path) -> None:
    run_dir = _run(tmp_path)
    (run_dir / after_run.CHOICE).write_text("{}")
    after_run.choose(run_dir, wanted=None, tokens=5000)
    assert after_run.kept(run_dir).wanted is False


def test_an_autopilot_that_was_killed_outright_leaves_its_no(tmp_path: Path) -> None:
    run_dir = _run(tmp_path)
    after_run.choose(run_dir, wanted=None, command="autopilot")
    # Killed before it could say that it stopped; a person then takes the run up by hand.
    assert not (run_dir / STOPS_FILE).exists()
    assert _after(run_dir, "resume").given == []


def test_an_autopilot_leaves_a_yes_that_was_given_before(tmp_path: Path) -> None:
    run_dir = _run(tmp_path)
    after_run.choose(run_dir, wanted=True)
    after_run.choose(run_dir, wanted=None, command="autopilot")
    assert after_run.kept(run_dir).wanted is True


@pytest.mark.parametrize("name", ["run", "resume"])
def test_an_ordinary_command_without_a_choice_keeps_nothing(tmp_path: Path, name: str) -> None:
    run_dir = _run(tmp_path)
    after_run.choose(run_dir, wanted=None, command=name)
    assert not (run_dir / after_run.CHOICE).exists()


# -- one for each run ----------------------------------------------------------------------------


def test_a_second_end_starts_no_second_writer(tmp_path: Path) -> None:
    run_dir = _run(tmp_path)
    assert len(_after(run_dir).given) == 1
    assert _after(run_dir, "resume").given == []


def test_nothing_is_started_where_the_run_has_a_guide_or_a_word_on_one(tmp_path: Path) -> None:
    run_dir = _run(tmp_path)
    (run_dir / "build_guide").mkdir()
    assert _after(run_dir).given == []
    assert list((run_dir / "build_guide").iterdir()) == []


def test_the_work_folder_is_the_claim_and_stands_after_a_crash(tmp_path: Path) -> None:
    run_dir = _run(tmp_path)
    ((_, folder, _),) = _after(run_dir).given
    # A crash between the claim and the first word to the page leaves the claim alone.
    (run_dir / "build_guide" / STATUS_FILE).unlink()
    (run_dir / "build_guide").rmdir()
    assert folder.is_dir()
    assert _after(run_dir).given == []
    assert not (run_dir / "build_guide").exists()


def test_a_writer_killed_halfway_leaves_no_guide_and_is_shown_as_stopped(tmp_path: Path) -> None:
    run_dir = _run(tmp_path)
    _after(run_dir)
    status = _status(run_dir)
    assert status.limit.value == TIME_S
    later = as_seen(status.model_copy(update={"started": "2026-01-01T00:00:00Z"}), now_utc())
    assert (later.state, later.failed[0].why) == ("failed", (GONE,))
    assert not (run_dir / "build_guide" / GUIDE_FILE).exists()


def test_what_a_killed_writer_left_of_its_login_goes_at_the_next_run_s_end(tmp_path: Path) -> None:
    left = tmp_path.resolve() / after_run.WORK / "other-run" / CALLS_DIR / "01" / "config"
    left.mkdir(parents=True)
    (left / ".credentials.json").write_text(DUMMY)
    _after(_run(tmp_path))
    assert not (left / ".credentials.json").exists()


# -- the writer that was started -----------------------------------------------------------------


def test_the_claimed_guide_is_written_and_only_the_guide_s_folder_changes(tmp_path: Path) -> None:
    run_dir = _run(tmp_path)
    before = _bytes(run_dir)
    (given,) = _after(run_dir).given
    clock = Clock()
    session = _good(clock)
    assert after_run.write(*given, writer=_scripted(session, clock), environ={}) == 0
    assert len(session.prompts) == 3
    assert _status(run_dir).state == "ready"
    guide, why = guide_of((run_dir / "build_guide" / GUIDE_FILE).read_bytes())
    assert guide is not None, why
    assert _bytes(run_dir) == before
    # And the run that has it starts no other.
    assert _after(run_dir, "resume").given == []


def test_another_writer_s_word_is_never_taken_for_the_claim(tmp_path: Path) -> None:
    run_dir = _run(tmp_path)
    (given,) = _after(run_dir).given
    claim = _status(run_dir)
    other = claim.model_copy(update={"stage": "wiring"})
    clock = Clock()
    session = _good(clock)
    scripted = _scripted(session, clock)

    def late(args: Any, environ: Any, **more: Any) -> int:  # noqa: ANN401
        # The other one spoke after this one had read its own claim.
        tell(run_dir, other)
        return scripted(args, environ, **more)

    assert after_run.write(*given, writer=late, environ={}) == cli.EXIT_REFUSED
    assert session.prompts == []
    assert _status(run_dir) == other


def test_a_writer_without_a_login_says_so_on_the_page(tmp_path: Path) -> None:
    run_dir = _run(tmp_path)
    (given,) = _after(run_dir).given
    assert after_run.write(*given, environ={}) == cli.EXIT_REFUSED
    status = _status(run_dir)
    assert status.state == "failed"
    assert status.failed[0].why == (after_run.WHY["login"],)


def test_a_run_taken_up_again_says_so_on_the_page(tmp_path: Path) -> None:
    run_dir = _run(tmp_path)
    (given,) = _after(run_dir).given

    session = _good(Clock())
    fd = os.open(run_dir, os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        writer = _scripted(session, Clock())
        assert after_run.write(*given, writer=writer, environ={}) == cli.EXIT_REFUSED
    finally:
        os.close(fd)
    assert session.prompts == []
    assert _status(run_dir).failed[0].why == (after_run.WHY["driven"],)


def test_a_command_refused_while_the_guide_is_written_says_that_it_may_be_the_guide(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    run_dir = _run(tmp_path)
    monkeypatch.setattr(stop_signals, "DRIVER_WAIT_S", 0.0)
    review_root = tmp_path / "reviews"
    review_root.mkdir()
    with cli.nobody_drives(run_dir):
        for makes in (drawings, schematics, firmware, convert):
            assert makes.driven(run_dir) is True
        said = "or writing its build guide, so nothing is listed"
        with (
            pytest.raises(QueueError, match=said),
            queue._undriven(run_dir, "nothing is listed"),
        ):
            pass
        said = "that writes the run's build guide"
        with (
            pytest.raises(RunDrivenError, match=said),
            stop_signals.driving_alone(run_dir, review_root),
        ):
            pass


def test_a_process_that_cannot_be_started_is_said_and_is_none_of_the_run_s(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run_dir = _run(tmp_path)

    def broken(*_: object) -> int:
        raise OSError("no process can be made")

    reached = False
    try:
        after_run.after(run_dir, "run", 0, begin=broken, home=tmp_path)
    except OSError:
        reached = True
    assert not reached, "the run's command was reached by what went wrong"
    assert _status(run_dir).failed[0].why == (after_run.WHY["not_started"],)
    # The page was told, so the try is used up: its claim stands.
    assert len(list((tmp_path / after_run.WORK).iterdir())) == 1
    assert "no process can be made" in json.loads(capsys.readouterr().err)["why"]


def _broken(*_: object, **__: object) -> int:
    raise OSError("it cannot be read")


def test_work_that_cannot_be_read_is_said_on_the_page(tmp_path: Path) -> None:
    run_dir = _run(tmp_path)
    (run_dir / "events.jsonl").rename(tmp_path / "events.jsonl")
    assert _after(run_dir).given == []
    assert _status(run_dir).failed[0].why == (after_run.WHY["unread"],)


def test_nothing_is_said_of_a_run_that_cannot_be_told_from_a_measured_one(tmp_path: Path) -> None:
    run_dir = _run(tmp_path)
    (run_dir / "run.json").write_text("{}")
    assert _after(run_dir).given == []
    assert not (run_dir / "build_guide").exists()


def test_what_a_killed_writer_left_and_cannot_be_looked_through_is_said_on_the_page(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    run_dir = _run(tmp_path)
    monkeypatch.setattr(after_run, "sweep", _broken)
    assert _after(run_dir).given == []
    assert _status(run_dir).failed[0].why == (after_run.WHY["not_started"],)


def test_a_try_the_page_could_not_be_told_of_is_not_used_up(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    run_dir = _run(tmp_path)
    with monkeypatch.context() as full:
        full.setattr(after_run, "tell", _broken)
        assert _after(run_dir).given == []
    assert not (run_dir / "build_guide").exists()
    assert len(_after(run_dir, "resume").given) == 1


def test_a_try_that_asked_for_a_writer_is_used_up_whatever_the_page_was_told(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    run_dir = _run(tmp_path)

    def begin(*_: object) -> int:
        # A writer may be at work by now, and the disk is full from here on.
        monkeypatch.setattr(after_run, "tell", _broken)
        raise OSError("no word came back from the process")

    after_run.after(run_dir, "run", 0, begin=begin, home=tmp_path)
    assert len(list((tmp_path / after_run.WORK).iterdir())) == 1


def test_the_writer_is_started_apart_and_its_files_are_the_person_s_alone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    run_dir = _run(tmp_path)
    ((_, folder, _),) = _after(run_dir).given
    started: list[tuple[list[str], dict[str, Any]]] = []

    class Popen:
        pid = 41

        def __init__(self, argv: list[str], **how: Any) -> None:  # noqa: ANN401
            started.append((argv, how))

    monkeypatch.setattr(subprocess, "Popen", Popen)
    assert after_run.start(run_dir, folder, 5000) == 41
    ((argv, how),) = started
    # ``-P``: a module that lies in the folder the command was given in is not taken.
    assert argv[:4] == [sys.executable, "-P", "-m", after_run.__name__]
    assert argv[4:] == [str(run_dir), str(folder), "5000"]
    assert how["start_new_session"] is True
    assert how["stdin"] == subprocess.DEVNULL
    log = folder.with_name(folder.name + ".log")
    modes = [one.stat().st_mode & 0o777 for one in (folder.parent, folder, log)]
    assert modes == [0o700, 0o700, 0o600]


def test_where_no_work_folder_will_do_the_page_says_so(tmp_path: Path) -> None:
    run_dir = _run(tmp_path)
    (tmp_path / after_run.WORK).write_text("a file stands here")
    begun = _Begun()
    # The home folder is the one the runs are in: that is no place either.
    after_run.after(run_dir, "run", 0, begin=begun, home=run_dir.parent)
    assert begun.given == []
    assert _status(run_dir).failed[0].why == (after_run.WHY["no_place"],)
    assert not (run_dir.parent / after_run.WORK).exists()


@pytest.mark.parametrize("wrong", ["a run lies there", "a link", "another disk"])
def test_a_work_folder_of_the_wrong_kind_is_not_taken(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, wrong: str
) -> None:
    run_dir = _run(tmp_path)
    first = tmp_path.resolve() / after_run.WORK
    if wrong == "a run lies there":
        (first / "other").mkdir(parents=True)
        (first / "other" / "run.json").write_text("{}")
    elif wrong == "a link":
        (tmp_path / "elsewhere").mkdir()
        first.symlink_to(tmp_path / "elsewhere")
    else:
        monkeypatch.setattr(after_run, "same_disk", lambda _run, where: where != first)
    # The next place is taken: the one in the home folder.
    ((_, folder, _),) = _after(run_dir).given
    assert folder.parent == tmp_path.resolve() / "home" / after_run.WORK


def test_no_report_is_named_and_the_seed_is_the_run_s(tmp_path: Path) -> None:
    args = after_run.arguments(_run(tmp_path, seed=41), tmp_path / "w", 5)
    assert (args.fit_report, args.simulation_report) == (None, None)
    assert (args.seed, args.tokens, args.auth) == (41, 5, None)


# -- the command ---------------------------------------------------------------------------------


def _given(run_dir: Path, *more: str, name: str = "run") -> list[str]:
    words = [name, "--run-dir", str(run_dir), "--target", str(run_dir)]
    if name != "autopilot":
        words += ["--install", str(run_dir), "--review-root", str(run_dir)]
    return [*words, *more]


@pytest.fixture(name="asked")
def _asked(monkeypatch: pytest.MonkeyPatch) -> list[tuple[Any, ...]]:
    """The command with its drive replaced; what it asked for after it."""
    asked: list[tuple[Any, ...]] = []

    def after(run_dir: Path, name: str, code: int, **more: Any) -> None:  # noqa: ANN401
        asked.append((run_dir, name, code, more["wanted"], more["tokens"]))

    monkeypatch.setattr(after_run, "after", after)
    monkeypatch.setattr(orchestrator_cli, "_drive", lambda *_a, **_k: 7)
    monkeypatch.setattr(orchestrator_cli, "_autopilot", lambda *_a, **_k: 7)
    return asked


@pytest.mark.parametrize("name", ["run", "resume", "autopilot"])
def test_only_the_command_a_person_starts_asks_for_a_guide(
    tmp_path: Path, asked: list[tuple[Any, ...]], monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    # A round, a repeated run and an experiment's runner call the function with its arguments.
    assert command.main(_given(tmp_path, name=name)) == 7
    assert asked == []
    monkeypatch.setattr(sys, "argv", ["physgate", *_given(tmp_path, name=name)])
    assert command.main() == 7
    assert asked == [(tmp_path, name, 7, None, None)]


def test_the_choice_is_kept_before_the_run_is_driven(
    tmp_path: Path, asked: list[tuple[Any, ...]], monkeypatch: pytest.MonkeyPatch
) -> None:
    run_dir = _run(tmp_path)
    seen: list[tuple[bool | None, int | None]] = []

    def drive(*_a: object, **_k: object) -> int:
        seen.append((after_run.kept(run_dir).wanted, after_run.kept(run_dir).tokens))
        return 0

    monkeypatch.setattr(orchestrator_cli, "_drive", drive)
    words = _given(run_dir, "--no-build-guide", "--build-guide-tokens", "9")
    monkeypatch.setattr(sys, "argv", ["physgate", *words])
    assert command.main() == 0
    assert seen == [(False, 9)]
    assert asked == [(run_dir, "run", 0, False, 9)]


def test_a_choice_that_cannot_be_kept_does_not_stop_the_run(
    tmp_path: Path, asked: list[tuple[Any, ...]], monkeypatch: pytest.MonkeyPatch
) -> None:
    run_dir = _run(tmp_path)

    def full(*_: object) -> None:
        raise OSError("the disk is full")

    monkeypatch.setattr(after_run, "write_whole", full)
    assert command.main(_given(run_dir, "--no-build-guide")) == 7
    assert asked == []


@pytest.mark.parametrize("name", ["run", "resume", "autopilot"])
@pytest.mark.parametrize("tokens", ["0", "-1"])
def test_a_limit_of_no_tokens_is_refused_before_the_run_is_driven(
    tmp_path: Path, asked: list[tuple[Any, ...]], name: str, tokens: str
) -> None:
    ended: object = None
    try:
        command.main(_given(tmp_path, f"--build-guide-tokens={tokens}", name=name))
    except SystemExit as exc:
        ended = exc.code
    assert ended == 2
    assert asked == []


def test_an_autopilot_s_no_is_kept_by_the_command_before_it_drives(
    tmp_path: Path, asked: list[tuple[Any, ...]]
) -> None:
    run_dir = _run(tmp_path)
    assert command.main(_given(run_dir, name="autopilot")) == 7
    assert after_run.kept(run_dir).wanted is False
    assert asked == []


def test_the_help_says_the_account_the_cost_and_the_bound(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit):
        command.main(["run", "--help"])
    said = " ".join(capsys.readouterr().out.split())
    for words in ("AI account", "4 calls and 2.98 USD", f"default: {after_run.TOKENS}"):
        assert words in said


# -- older logs, and the real process ------------------------------------------------------------


def _state(log: Path) -> tuple[object, ...]:
    found = replay(read_events(log))
    subtasks = {name: (one.status, len(one.attempts)) for name, one in found.subtasks.items()}
    return subtasks, found.order, found.run_head, found.halted, found.integration, found.completed


@pytest.mark.parametrize("name", sorted(one.name for one in RECORDED.iterdir() if one.is_dir()))
def test_a_recorded_log_is_left_as_it_is_and_replays_to_the_same_state(
    tmp_path: Path, name: str
) -> None:
    run_dir = _run(tmp_path)
    log = run_dir / "events.jsonl"
    log.write_bytes((RECORDED / name / "events.jsonl").read_bytes())
    before, state = _bytes(run_dir), _state(log)
    # The work there is not the work that log merged, so nothing says that it is whole.
    assert _after(run_dir).given == []
    assert not (run_dir / "build_guide").exists()
    assert _bytes(run_dir) == before
    assert _state(log) == state


_BINARY = """#!{python}
import sys, time
if "--version" in sys.argv:
    print("2.1.322 (Claude Code)")
    sys.exit()
sys.stdin.read()
time.sleep(120)
"""
_ENDS = (
    "import sys; from pathlib import Path; from physgate.build.guide.writer import after_run; "
    "print('the result'); after_run.after(Path(sys.argv[1]), 'run', 0, home=Path(sys.argv[2])); "
    "sys.exit(0)"
)


def _waited(true: Callable[[], bool]) -> bool:
    deadline = time.monotonic() + 60
    while not true():
        if time.monotonic() > deadline:
            return False
        time.sleep(0.05)
    return True


def test_the_run_s_command_ends_while_its_writer_works_and_no_login_is_left(tmp_path: Path) -> None:
    run_dir = _run(tmp_path, auth="subscription")
    binary = tmp_path / "binary"
    binary.write_text(_BINARY.format(python=sys.executable))
    binary.chmod(0o755)
    env = {k: v for k, v in os.environ.items() if not k.startswith(("ANTHROPIC", "CLAUDE"))}
    env |= {"PHYSGATE_CLAUDE_BIN": str(binary), "CLAUDE_CODE_OAUTH_TOKEN": DUMMY}
    # Both streams are read to their end: a writer that held one would keep this waiting.
    done = None
    try:
        done = subprocess.run(
            [sys.executable, "-c", _ENDS, str(run_dir), str(tmp_path)],
            env=env, capture_output=True, text=True, timeout=60, check=False,
        )  # fmt: skip
    except subprocess.TimeoutExpired as exc:
        # Its line says which process still works: that one is not left behind.
        line = next(one for one in (exc.stderr or b"").splitlines() if b'"pid"' in one)
        os.kill(json.loads(line)["pid"], signal.SIGTERM)
    assert done is not None, "the run's command waited for its writer"
    assert (done.returncode, done.stdout) == (0, "the result\n"), done.stderr
    said = json.loads(done.stderr)
    pid, work = said["pid"], Path(said["work"])
    try:
        assert os.getsid(pid) == pid
        assert _waited(lambda: any(work.glob(f"{CALLS_DIR}/*/config")))
        assert _status(run_dir).state == "writing"
        os.kill(pid, signal.SIGTERM)
        assert _waited(lambda: _status(run_dir).state == "failed")
        assert _waited(lambda: started_at(pid) is None)
    finally:
        with contextlib.suppress(ProcessLookupError):
            os.kill(pid, signal.SIGKILL)
    held = [one for one in tmp_path.rglob("*") if one.is_file() and one != binary]
    assert [one for one in held if DUMMY.encode() in one.read_bytes()] == []
    assert not (run_dir / "build_guide" / GUIDE_FILE).exists()
