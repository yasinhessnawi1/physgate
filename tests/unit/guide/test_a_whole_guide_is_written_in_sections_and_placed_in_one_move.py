"""One guide from start to end, over a scripted session: written, judged, mended, and placed.

Held here: a guide of a run that finished passes the page's own rules; a refused answer sends
back only its own section, with the reasons; a section no answer passes for is left out and said;
a run that did not finish takes no call; mains takes the steps away; and the command
changes nothing of the run but its guide's folder, which is there whole or as it was before.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import zipfile
from datetime import timedelta
from pathlib import Path
from typing import Any

import guide_writer_rig as rig
import pytest
import whole_run_rig as whole
from scripted_session import LIMITED, SETTINGS, Clock, Say, ScriptedSession

from physgate.build.guide.folder import GUIDE_FILE, guide_of
from physgate.build.guide.progress import (
    GONE,
    STATUS_FILE,
    Progress,
    Stage,
    TimeLimit,
    as_seen,
    read_progress,
    stamp,
)
from physgate.build.guide.schema import Guide
from physgate.build.guide.writer import attempt as attempt_module
from physgate.build.guide.writer import cli, folder_in
from physgate.build.guide.writer import work as work_module
from physgate.build.guide.writer.attempt import (
    LEFT_OUT,
    PROGRAM,
    GuideRefusedError,
    Made,
    StoppedError,
    attempt,
)
from physgate.build.guide.writer.call import Writer, limits, open_work
from physgate.build.guide.writer.fixed import BY_CODE
from physgate.build.guide.writer.record import read_cost
from physgate.build.guide.writer.sections import About, schema_of
from physgate.collaborator import call as one_turn
from physgate.orchestrator.canaries import CanaryCheck
from physgate.orchestrator.waiting import EXIT_WAITING_FOR_LIMIT

NONE = CanaryCheck(held_out=frozenset(), review_material=frozenset())


@pytest.fixture(autouse=True)
def no_real_call(monkeypatch: pytest.MonkeyPatch) -> None:
    """No row here can reach a binary, whatever it breaks."""

    def refuse(*_: object, **__: object) -> str:
        pytest.fail("the real binary was asked for")

    monkeypatch.setattr(one_turn, "claude_binary", refuse)


def _good() -> dict[str, Say]:
    return {
        "places": Say(answer=whole.places()),
        "assembly": Say(answer=whole.assembly()),
        "texts": Say(answer=whole.texts()),
    }


def _attempt(
    tmp_path: Path,
    *script: Say,
    changed: dict[str, bytes | None] | None = None,
    finished: bool = True,
) -> tuple[Made, ScriptedSession, Writer, list[Stage]]:
    folder = tmp_path / "work" / "lamp-guide"
    folder.parent.mkdir()
    open_work(folder)
    clock = Clock()
    session = ScriptedSession(clock, *script)
    writer = Writer(folder, session, SETTINGS, limits(100_000), 7, NONE, clock)
    stages: list[Stage] = []
    log = whole.log_of(tmp_path / "made", finished=finished)
    made = attempt(whole.work(changed), log, writer, stages.append)
    return made, session, writer, stages


def _sections(writer: Writer) -> list[tuple[str, str]]:
    return [(one.section, one.state) for one in writer.made]


# -- a guide from start to end -------------------------------------------------------------------


def test_three_good_answers_make_a_guide_that_passes(tmp_path: Path) -> None:
    made, session, writer, stages = _attempt(tmp_path, *_good().values())
    assert made.failed == ()
    assert _sections(writer) == [(name, "accepted") for name in _good()]
    assert stages == ["reading", "places", "assembly", "texts", "checking"]
    guide = made.guide
    assert [one.title for one in guide.assembly] == ["Lay the plate down", "Set the block down"]
    assert guide.wiring_checks is not None
    assert guide.missing == ()
    # The facts and the lines an answer may cite were in what was sent.
    assert "3| The plate is 4 mm thick." in session.prompts[2]
    assert '"id": "block_1"' in session.prompts[1]
    assert guide_of(made.files[GUIDE_FILE])[0] == guide


def test_the_program_is_offered_as_one_file_of_its_own_sources(tmp_path: Path) -> None:
    made, *_ = _attempt(tmp_path, *_good().values())
    assert made.guide.program[0].steps[0].file == PROGRAM
    with zipfile.ZipFile(io.BytesIO(made.files[PROGRAM])) as packed:
        assert packed.namelist() == ["platformio.ini", "src/main.cpp"]


# -- the repair loop -----------------------------------------------------------------------------


def _invented() -> Any:  # noqa: ANN401
    return whole.assembly(
        whole.step("Lay the plate down", "plate", text="Turn it by 12 mm."),
        whole.step("Set it down", "block"),
    )


@pytest.mark.parametrize(
    ("answer", "said"),
    [
        (whole.assembly(whole.step("All", "plate")), "no step brings block_1"),
        (whole.assembly(whole.step("All", "plate", "block", "wheel")), "wheel, which is no part"),
        (
            whole.assembly(whole.step("A", "plate_1", "block"), whole.step("B", "plate_1")),
            "a second time",
        ),
        (_invented(), "no plain letter: 1 2"),
        ({"steps": []}, "steps"),
    ],
)
def test_a_refused_section_alone_goes_back_with_its_reasons(
    tmp_path: Path, answer: object, said: str
) -> None:
    good = _good()
    script = (
        good["places"],
        Say(answer=answer),
        *(good[n] for n in ("assembly", "texts")),
    )
    made, session, writer, _ = _attempt(tmp_path, *script)
    assert made.failed == ()
    assert _sections(writer) == [
        ("places", "accepted"), ("assembly", "refused"), ("assembly", "accepted"),
        ("texts", "accepted"),
    ]  # fmt: skip
    assert said in session.prompts[2].partition("refused your last answer")[2]


def test_steps_whose_order_holds_and_whose_words_do_not_stand_in_the_program_s_own_words(
    tmp_path: Path,
) -> None:
    good, bad = _good(), Say(answer=_invented())
    made, _, writer, _ = _attempt(tmp_path, good["places"], bad, bad, bad, good["texts"])
    assert made.failed == ()
    first, second = made.guide.assembly
    assert first.source == BY_CODE
    assert first.title.startswith("Put in place: ")
    assert first.text[0].startswith("Put each of these in its place, as the picture shows")
    assert (second.title, second.source.kind) == ("Set it down", "written_after_the_run_by_an_ai")
    assert "12 mm" not in made.files[GUIDE_FILE].decode()
    assert len(writer.made) == 5


def test_steps_in_no_order_that_holds_are_left_out_and_said(tmp_path: Path) -> None:
    good, bad = _good(), Say(answer=whole.assembly(whole.step("All", "secret_name")))
    made, _, writer, _ = _attempt(tmp_path, good["places"], bad, bad, bad, good["texts"])
    (failed,) = made.failed
    assert (failed.section, failed.why) == ("assembly", (LEFT_OUT["assembly"],))
    assert [one.section for one in made.guide.missing] == ["assembly"]
    assert made.guide.assembly == ()
    assert made.guide.shopping
    assert made.guide.wiring
    # The answer's own words stay in the record of the calls, and reach no page.
    assert "secret_name" in str(writer.made[1].refusals)
    assert "secret_name" not in made.files[GUIDE_FILE].decode()


def test_a_reference_the_run_does_not_bear_out_goes_back_and_the_run_s_own_fault_does_not(
    tmp_path: Path,
) -> None:
    good = _good()
    wrong = whole.places()
    wrong["bought"][0]["at"]["named"] = "wheel"
    made, session, _, _ = _attempt(tmp_path, Say(answer=wrong), *good.values())
    assert "block: " in session.prompts[1].partition("refused your last answer")[2]
    assert [one.id for one in made.guide.instances] == ["plate_1", "block_1"]


def test_the_same_refusal_twice_is_the_run_s_own_and_stands_as_an_open_point(
    tmp_path: Path,
) -> None:
    good = _good()
    # The run has the block 40 mm over the plate, and no answer can bring it down.
    changed: dict[str, bytes | None] = {whole.SPOTS: b"what,x,y,z\nfoam block,5,5,40\n"}
    alone = Say(answer=whole.assembly(whole.step("Lay the plate down", "plate")))
    script = (good["places"], good["places"], alone, good["texts"])
    made, _, writer, _ = _attempt(tmp_path, *script, changed=changed)
    assert _sections(writer)[:2] == [("places", "refused"), ("places", "accepted")]
    assert made.failed == ()
    assert "block" in [one.part for one in made.guide.unplaced]


def test_an_answer_cut_off_is_asked_for_again(tmp_path: Path) -> None:
    good = _good()
    made, _, writer, _ = _attempt(tmp_path, Say(cut_off=True), *good.values())
    assert made.failed == ()
    assert _sections(writer)[0] == ("places", "no_answer")


@pytest.mark.parametrize(
    ("changed", "said"),
    [
        ({"program": []}, "program"),
        ({"tests": []}, "tests"),
        ({"print_settings": ["plate_thick_mm"]}, "nothing of this design is"),
        ({"figures": ["other"]}, "names the fact other"),
        ({"summary": "Nobody has built it yet."}, "not allowed: nobody"),
        ({"summary": "It has {fact:width}."}, "points at the fact width"),
        ({"facts": [whole.fact(line=1)]}, "does not state the one number"),
        ({"facts": [{**whole.fact(), "value": 4}]}, "value"),
    ],
)
def test_the_rest_of_the_words_are_held_to_the_design(
    tmp_path: Path, changed: dict[str, Any], said: str
) -> None:
    good = _good()
    first = Say(answer=whole.texts(**changed))
    made, session, _, _ = _attempt(tmp_path, *list(good.values())[:2], first, good["texts"])
    assert made.failed == ()
    assert said in session.prompts[3].partition("refused your last answer")[2]
    assert made.guide.summary.endswith("stands on a plate: 4 mm (plate thick).")
    assert [(one.label, one.value.value) for one in made.guide.facts] == [("Plate thick", 4.0)]


# -- runs that get less --------------------------------------------------------------------------


def test_a_run_that_did_not_finish_takes_no_call_and_shows_no_steps(tmp_path: Path) -> None:
    made, _, writer, _ = _attempt(tmp_path, finished=False)
    assert (made.failed, writer.made, made.guide.assembly) == ((), [], ())
    assert made.guide.run is not None
    assert made.guide.run.state == "unfinished"
    assert all(one.text for one in made.guide.wiring)
    assert (made.guide.program, made.guide.tests) == ((), ())


def test_mains_in_the_wiring_takes_every_step_away_and_asks_only_what_it_is(
    tmp_path: Path,
) -> None:
    about = {name: whole.texts()[name] for name in ("title",)}
    script = (Say(answer=whole.texts()), Say(answer={**about, "summary": "A lamp on a plate."}))
    changed: dict[str, bytes | None] = {rig.NETLIST: whole.MAINS_NETLIST.encode()}
    made, session, writer, _ = _attempt(tmp_path, *script, changed=changed)
    guide = made.guide
    assert (guide.assembly, guide.wiring, guide.program, guide.tests) == ((), (), (), ())
    assert (guide.troubles, guide.notes, guide.wiring_checks) == ((), (), None)
    assert guide.summary == "A lamp on a plate."
    assert any(one.rule == "mains" for one in guide.rule_warnings)
    assert _sections(writer) == [("texts", "refused"), ("texts", "accepted")]
    assert "troubles" not in str(schema_of(About))


def test_the_usage_limit_ends_the_guide(tmp_path: Path) -> None:
    with pytest.raises(StoppedError, match="usage_limit"):
        _attempt(tmp_path, _good()["places"], LIMITED)


# -- the command ---------------------------------------------------------------------------------


def _write(
    tmp_path: Path, run_dir: Path, *script: Say, again: str = ""
) -> tuple[int, ScriptedSession]:
    parser = argparse.ArgumentParser()
    cli.add_parser(parser.add_subparsers())
    work = tmp_path / "guide-work" / f"lamp{again}"
    args = parser.parse_args(
        ["build-guide", "write", "--run-dir", str(run_dir), "--work-dir", str(work),
         "--tokens", "100000", "--seed", "7"]
    )  # fmt: skip
    clock = Clock()
    session = ScriptedSession(clock, *script)
    (tmp_path / "guide-work").mkdir(exist_ok=True)
    return cli.write(args, {}, (session, SETTINGS), clock), session


def _bytes(root: Path) -> dict[str, str]:
    """Every file of the run but its guide's, by digest."""
    return {
        str(path.relative_to(root)): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(root.rglob("*"))
        if path.is_file() and path.relative_to(root).parts[0] != "build_guide"
    }


def _status(run_dir: Path) -> Progress:
    found = read_progress((run_dir / "build_guide" / STATUS_FILE).read_bytes())
    assert found is not None
    return found


def _guide(run_dir: Path) -> Guide:
    guide, why = guide_of((run_dir / "build_guide" / GUIDE_FILE).read_bytes())
    assert guide is not None, why
    return guide


def test_the_command_writes_the_guide_s_folder_and_nothing_else_of_the_run(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run_dir = whole.plant(tmp_path)
    before, head = _bytes(run_dir), whole.head_of(run_dir)
    code, _ = _write(tmp_path, run_dir, *_good().values())
    assert code == 0, capsys.readouterr().err
    assert _bytes(run_dir) == before
    assert whole.head_of(run_dir) == head
    assert _guide(run_dir).title == "Lamp on a stand"
    status = _status(run_dir)
    assert (status.state, status.commit) == ("ready", head)
    cost = read_cost(tmp_path / "guide-work" / "lamp")
    assert cost.tokens.value == 3 * 46
    assert json.loads(capsys.readouterr().out)["cost_usd"] == 0.75


@pytest.mark.parametrize("stop", range(3))
def test_a_guide_that_stops_at_any_section_leaves_the_one_before_whole(
    tmp_path: Path, stop: int
) -> None:
    run_dir = whole.plant(tmp_path)
    assert _write(tmp_path, run_dir, *_good().values())[0] == 0
    (run_dir / "build_guide" / "components").mkdir()
    (run_dir / "build_guide" / "components" / "mine.step").write_bytes(b"added")
    was = (run_dir / "build_guide" / GUIDE_FILE).read_bytes()
    script = (*list(_good().values())[:stop], LIMITED)
    code, _ = _write(tmp_path, run_dir, *script, again="-2")
    assert code == EXIT_WAITING_FOR_LIMIT
    assert (run_dir / "build_guide" / GUIDE_FILE).read_bytes() == was
    status = _status(run_dir)
    assert status.state == "waiting"
    assert status.resets is not None
    # And a new one takes its place with what a person added kept.
    assert _write(tmp_path, run_dir, *_good().values(), again="-3")[0] == 0
    assert (run_dir / "build_guide" / "components" / "mine.step").read_bytes() == b"added"


def test_a_guide_with_a_section_missing_is_placed_and_says_so(tmp_path: Path) -> None:
    run_dir = whole.plant(tmp_path)
    good, bad = _good(), Say(answer={"steps": []})
    code, _ = _write(tmp_path, run_dir, good["places"], bad, bad, bad, good["texts"])
    assert code == 1
    status = _status(run_dir)
    assert status.state == "failed"
    assert [one.section for one in status.failed] == ["assembly"]
    assert _guide(run_dir).shopping


def test_a_folder_that_cannot_be_moved_in_puts_the_old_one_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    run_dir = whole.plant(tmp_path)
    assert _write(tmp_path, run_dir, *_good().values())[0] == 0
    was = (run_dir / "build_guide" / GUIDE_FILE).read_bytes()
    real = Path.rename

    def breaks(self: Path, target: Path) -> Path:
        if self.name == folder_in.NEW:
            raise OSError(28, "no room")
        return real(self, target)

    monkeypatch.setattr(Path, "rename", breaks)
    assert _write(tmp_path, run_dir, *_good().values(), again="-2")[0] == 2
    assert (run_dir / "build_guide" / GUIDE_FILE).read_bytes() == was
    assert _status(run_dir).state == "failed"


def test_a_file_git_cannot_read_now_ends_the_guide_and_is_no_gap_of_the_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    run_dir = whole.plant(tmp_path)
    real = work_module.git_blob

    def fails(repo: Path, name: str) -> bytes:
        if name.endswith(whole.NOTES):
            raise BlockingIOError(35, "fork failed")
        return real(repo, name)

    monkeypatch.setattr(work_module, "git_blob", fails)
    assert _write(tmp_path, run_dir, *_good().values())[0] == 2
    assert "git cannot read the file" in capsys.readouterr().err
    assert _status(run_dir).state == "failed"
    assert not (run_dir / "build_guide" / GUIDE_FILE).exists()


def test_an_unfinished_run_needs_no_credential_and_a_finished_one_is_refused_without(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    parser = argparse.ArgumentParser()
    cli.add_parser(parser.add_subparsers())
    (tmp_path / "guide-work").mkdir()
    for name, finished, wanted in (("a", False, 0), ("b", True, 2)):
        run_dir = whole.plant(tmp_path / name, finished=finished)
        args = parser.parse_args(
            ["build-guide", "write", "--run-dir", str(run_dir), "--tokens", "1", "--seed", "7",
             "--work-dir", str(tmp_path / "guide-work" / name)]
        )  # fmt: skip
        assert cli.write(args, {}) == wanted, capsys.readouterr().err
        assert (run_dir / "build_guide" / GUIDE_FILE).exists() is not finished


def test_what_a_killed_call_left_of_its_login_is_removed_first(tmp_path: Path) -> None:
    run_dir = whole.plant(tmp_path)
    left = tmp_path / "guide-work" / "killed" / "calls" / "01" / "config"
    left.mkdir(parents=True)
    (left / ".credentials.json").write_text("{}")
    other = tmp_path / "guide-work" / "not-ours" / "calls" / "01" / "config"
    other.mkdir(parents=True)
    (other / ".credentials.json").write_text("{}")
    (tmp_path / "guide-work" / "not-ours" / "notes.txt").write_text("mine")
    assert _write(tmp_path, run_dir, *_good().values())[0] == 0
    assert not (left / ".credentials.json").exists()
    assert (other / ".credentials.json").exists()


def test_a_second_writer_is_refused_until_the_first_one_s_time_is_up(tmp_path: Path) -> None:
    run_dir = whole.plant(tmp_path)
    now = folder_in.now_utc()
    first = Progress(
        schema_version=1,
        kind="guide_progress",
        state="writing",
        stage="texts",
        started=stamp(now),
        limit=TimeLimit(value=3600.0, unit="s"),
    )
    folder_in.tell(run_dir, first)
    assert _write(tmp_path, run_dir)[0] == 2
    assert as_seen(first, now) == first
    late = as_seen(first, now + timedelta(hours=2))
    assert (late.state, late.failed[0].why) == ("failed", (GONE,))
    folder_in.tell(run_dir, first.model_copy(update={"started": stamp(now - timedelta(hours=2))}))
    assert _write(tmp_path, run_dir, *_good().values(), again="-2")[0] == 0


def test_a_work_folder_beside_runs_is_refused(tmp_path: Path) -> None:
    run_dir = whole.plant(tmp_path)
    parser = argparse.ArgumentParser()
    cli.add_parser(parser.add_subparsers())
    args = parser.parse_args(
        ["build-guide", "write", "--run-dir", str(run_dir), "--tokens", "9", "--seed", "7",
         "--work-dir", str(run_dir.parent / "guide")]
    )  # fmt: skip
    session = ScriptedSession(Clock())
    assert cli.write(args, {}, (session, SETTINGS)) == 2
    assert not (run_dir / "build_guide").exists()


def test_a_guide_that_does_not_pass_is_never_handed_on(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def bare(guide: Guide) -> Guide:
        return guide.model_copy(update={"wiring_rule_warnings": ()})

    monkeypatch.setattr(attempt_module, "warned", bare)
    with pytest.raises(GuideRefusedError, match="lacks the warning"):
        _attempt(tmp_path, *_good().values())
