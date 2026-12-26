"""One guide from start to end, over a scripted session: written, judged, mended, and placed.

Held here: a guide of a run that finished passes the page's own rules; a refused answer sends
back only its own section, with the reasons; a section no answer passes for is left out and said;
a run that did not finish takes no call; mains takes the steps away; and the command
changes nothing of the run but its guide's folder, which is there whole or as it was before.
"""

from __future__ import annotations

import argparse
import fcntl
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import zipfile
from datetime import timedelta
from pathlib import Path
from typing import Any

import guide_writer_rig as rig
import pytest
import whole_run_rig as whole
from scripted_session import LIMITED, SETTINGS, Clock, Say, ScriptedSession

from physgate.build.guide.folder import GUIDE_FILE, guide_of
from physgate.build.guide.power import BY_CODE
from physgate.build.guide.progress import (
    A_FOLDER,
    GONE,
    STATUS_FILE,
    Failed,
    Progress,
    Stage,
    TimeLimit,
    as_seen,
    cleaned,
    read_progress,
    stamp,
)
from physgate.build.guide.schema import Guide
from physgate.build.guide.stops import is_question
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
    finished_by_code,
)
from physgate.build.guide.writer.call import Writer, limits, open_work
from physgate.build.guide.writer.fixed import DOUBT
from physgate.build.guide.writer.prompts import DATA
from physgate.build.guide.writer.record import read_cost
from physgate.build.guide.writer.sections import About, Building, Telling, schema_of
from physgate.collaborator import call as one_turn
from physgate.orchestrator.canaries import CanaryCheck
from physgate.orchestrator.git import git_blob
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


#: What no guide may hold, in this file.
CANARY = "marked-words-3"


def _attempt(
    tmp_path: Path,
    *script: Say,
    changed: dict[str, bytes | None] | None = None,
    finished: bool = True,
    check: CanaryCheck = NONE,
) -> tuple[Made, ScriptedSession, Writer, list[Stage]]:
    folder = tmp_path / "work" / "lamp-guide"
    folder.parent.mkdir()
    open_work(folder)
    clock = Clock()
    session = ScriptedSession(clock, *script)
    writer = Writer(folder, session, SETTINGS, limits(100_000), 7, check, clock)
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
    assert [one.title for one in guide.assembly] == [
        "Lay the plate on the table",
        "Set the foam block on the plate",
    ]
    assert guide.wiring_checks is not None
    assert guide.missing == ()
    # The facts and the lines an answer may cite were in what was sent.
    assert "3| The plate is 4 mm thick." in session.prompts[2]
    assert '"id": "block_1"' in session.prompts[1]
    assert guide_of(made.files[GUIDE_FILE])[0] == guide
    # Before the first name of the run stands that what follows is no instruction.
    for prompt in session.prompts:
        task, _, data = prompt.partition(DATA)
        assert data
        assert not [one.name for one in guide.parts if one.name in task]


def test_the_program_is_offered_as_one_file_of_its_own_sources(tmp_path: Path) -> None:
    made, *_ = _attempt(tmp_path, *_good().values())
    assert made.guide.program[0].steps[0].file == PROGRAM
    with zipfile.ZipFile(io.BytesIO(made.files[PROGRAM])) as packed:
        assert packed.namelist() == ["platformio.ini", "src/main.cpp"]


# -- the repair loop -----------------------------------------------------------------------------


def _untrue() -> Any:  # noqa: ANN401
    """Steps in an order that holds, one of them with something the design does not show."""
    return whole.assembly(
        whole.step("plate", actions=[whole.action("lay_down", "plate")]),
        whole.step("block", actions=[whole.action("hold_under", "block", "plate")]),
    )


@pytest.mark.parametrize(
    ("answer", "said"),
    [
        (whole.assembly(whole.step("plate")), "no step brings block_1"),
        (whole.assembly(whole.step("plate", "block", "wheel")), "wheel, which is no part"),
        (
            whole.assembly(whole.step("plate_1", "block"), whole.step("plate_1")),
            "a second time",
        ),
        (_untrue(), "block does not lie under plate"),
        (
            whole.assembly(whole.step("block"), whole.step("plate")),
            "step 1 brings block_1, which stands on plate_1",
        ),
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


def test_steps_whose_order_holds_keep_the_actions_that_hold_and_say_the_rest_plainly(
    tmp_path: Path,
) -> None:
    good, bad = _good(), Say(answer=_untrue())
    made, _, writer, _ = _attempt(tmp_path, good["places"], bad, bad, bad, good["texts"])
    assert made.failed == ()
    first, second = made.guide.assembly
    assert (first.title, first.source.kind) == (
        "Lay the plate on the table", "written_after_the_run_by_an_ai",
    )  # fmt: skip
    assert second.source == BY_CODE
    assert second.title == "Put the foam block in place"
    assert second.text[0] == DOUBT
    work = [one for one in second.text if not is_question(one)]
    assert work[0] == "Put the foam block in its place, as the picture shows."
    assert len(writer.made) == 5


@pytest.mark.parametrize(
    ("judge", "section"), [(Building, "assembly"), (Telling, "texts")], ids=("assembly", "texts")
)
def test_a_rule_that_breaks_on_an_answer_refuses_its_section_and_ends_no_guide(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, judge: type, section: str
) -> None:
    def breaks(*_: object) -> None:
        raise TypeError("unhashable type")

    monkeypatch.setattr(judge, "judge", breaks)
    monkeypatch.setattr(judge, "plain", breaks)
    good = _good()
    script = [one for name in good for one in [good[name]] * (3 if name == section else 1)]
    made, _, writer, _ = _attempt(tmp_path, *script)
    assert [(one.section, one.why) for one in made.failed] == [(section, (LEFT_OUT[section],))]
    refused = [one.refusals for one in writer.made if one.state == "refused"]
    assert refused == [("the program's rules failed on this answer (TypeError)",)] * 3


def test_steps_in_no_order_that_holds_are_left_out_and_said(tmp_path: Path) -> None:
    good, bad = _good(), Say(answer=whole.assembly(whole.step("secret_name")))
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


def test_another_refusal_than_the_one_before_goes_back_as_well(tmp_path: Path) -> None:
    good = _good()
    first, second = whole.places(), whole.places()
    first["bought"][0]["at"]["named"] = "wheel"
    del second["bought"][1]
    script = (Say(answer=first), Say(answer=second), *good.values())
    made, _, writer, _ = _attempt(tmp_path, *script)
    assert [state for name, state in _sections(writer) if name == "places"] == [
        "refused", "refused", "accepted",
    ]  # fmt: skip
    assert made.failed == ()


def test_the_same_refusal_twice_is_the_run_s_own_and_stands_as_an_open_point(
    tmp_path: Path,
) -> None:
    good = _good()
    # The run has the block 40 mm over the plate, and no answer can bring it down.
    changed: dict[str, bytes | None] = {whole.SPOTS: b"what,x,y,z\nfoam block,5,5,40\n"}
    alone = Say(answer=whole.assembly(whole.step("plate")))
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
        ({"notes": []}, "notes"),
        ({"troubles": []}, "troubles"),
        ({"title": "Lamp, tested"}, "the title: not allowed: tested"),
        ({"summary": "Nobody has built it yet."}, "not allowed: nobody"),
        ({"figures": [whole.fact(line=1)]}, "does not state the one number"),
        ({"figures": [{**whole.fact(), "value": 6}]}, "value"),
    ],
)
def test_the_rest_of_the_words_are_held_to_the_design(
    tmp_path: Path, changed: dict[str, Any], said: str
) -> None:
    good = _good()
    first = Say(answer=whole.texts(**changed))
    made, session, _, _ = _attempt(tmp_path, *list(good.values())[:2], first, good["texts"])
    assert made.failed == ()
    assert len(session.prompts) == 4, "it is asked for again"
    assert said in session.prompts[3].partition("refused your last answer")[2]
    assert made.guide.summary == "A small lamp that stands on a flat side."
    assert [(one.label, one.value.value) for one in made.guide.facts] == [("Height", 6.0)]


def test_after_the_last_step_comes_the_wiring_and_not_the_program(tmp_path: Path) -> None:
    guide = whole.settled(_attempt(tmp_path, *_good().values())[0].guide)
    last = guide.assembly[-1].model_copy(update={"link": None})
    guide = guide.model_copy(update={"assembly": (*guide.assembly[:-1], last)})
    assert guide.wiring
    assert guide.program
    assert finished_by_code(guide).assembly[-1].link == "wire"
    assert finished_by_code(guide.model_copy(update={"wiring": ()})).assembly[-1].link == "program"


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
    script = (Say(answer=whole.texts()), Say(answer={**about, "summary": "A lamp on a stand."}))
    changed: dict[str, bytes | None] = {rig.NETLIST: whole.MAINS_NETLIST.encode()}
    made, session, writer, _ = _attempt(tmp_path, *script, changed=changed)
    guide = made.guide
    assert (guide.assembly, guide.wiring, guide.program, guide.tests) == ((), (), (), ())
    assert (guide.troubles, guide.notes, guide.wiring_checks) == ((), (), None)
    assert guide.summary == "A lamp on a stand."
    assert any(one.rule == "mains" for one in guide.rule_warnings)
    assert _sections(writer) == [("texts", "refused"), ("texts", "accepted")]
    assert "troubles" not in str(schema_of(About))


def test_the_usage_limit_ends_the_guide(tmp_path: Path) -> None:
    with pytest.raises(StoppedError, match="usage_limit"):
        _attempt(tmp_path, _good()["places"], LIMITED)


def test_a_canary_in_an_answer_ends_the_whole_guide(tmp_path: Path) -> None:
    """The next section is not asked for: what was shown once could be shown again."""
    planted = Say(answer=whole.texts(summary=f"A {CANARY}."))
    ended = ""
    try:
        _attempt(tmp_path, planted, check=CanaryCheck(frozenset({CANARY}), frozenset()))
    except StoppedError as exc:
        ended = str(exc)
    assert ended == "canary_seen"


# -- the command ---------------------------------------------------------------------------------


def _write(
    tmp_path: Path, run_dir: Path, *script: Say, again: str = "", more: tuple[str, ...] = ()
) -> tuple[int, ScriptedSession]:
    parser = argparse.ArgumentParser()
    cli.add_parser(parser.add_subparsers())
    work = tmp_path / "guide-work" / f"lamp{again}"
    args = parser.parse_args(
        ["build-guide", "write", "--run-dir", str(run_dir), "--work-dir", str(work),
         "--tokens", "100000", "--seed", "7", *more]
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


TOKEN = "sk-ant-dummy-not-a-credential"  # noqa: S105 - a dummy


@pytest.mark.parametrize(
    ("result", "why"),
    [
        ({"api_error_status": 401, "result": f"Invalid bearer token {TOKEN}"}, "login was refused"),
        ({"result": f"OAuth token has expired: {TOKEN}"}, "login was refused"),
        ({"result": f"Overloaded {TOKEN}", "num_turns": 401}, "service answered with an error"),
    ],
)
def test_a_failed_call_says_so_and_blames_no_design(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], result: dict[str, Any], why: str
) -> None:
    run_dir = whole.plant(tmp_path)
    failed = Say(result={"is_error": True, **result})
    code, session = _write(tmp_path, run_dir, *[failed] * 6)
    assert code == 2
    # A refused login refuses every call. A service that is busy may answer the next one.
    assert (len(session.prompts) == 1) is (why == "login was refused")
    status = _status(run_dir)
    assert status.state == "failed"
    assert [one.section for one in status.failed] == ["assembly", "texts"]
    said = " ".join(line for one in status.failed for line in one.why)
    assert said.count("The call of the AI failed") == 2
    assert why in said
    assert not any(line in said for line in LEFT_OUT.values())
    out = capsys.readouterr()
    assert why in out.err
    for text in (out.out, out.err, said, (run_dir / "build_guide" / GUIDE_FILE).read_text()):
        assert TOKEN not in text


def test_a_call_that_failed_before_answers_that_were_refused_is_not_the_reason(
    tmp_path: Path,
) -> None:
    run_dir = whole.plant(tmp_path)
    failed, bad = Say(result={"is_error": True}), Say(answer={"steps": []})
    good = _good()
    code, _ = _write(tmp_path, run_dir, good["places"], failed, bad, bad, good["texts"])
    assert code == 1
    assert _status(run_dir).failed[0].why == (LEFT_OUT["assembly"],)


def _anew(run_dir: Path, tmp_path: Path) -> tuple[int, bytes]:
    """A second good guide with another title over the first: how it ended, and the first."""
    assert _write(tmp_path, run_dir, *_good().values())[0] == 0
    was = (run_dir / "build_guide" / GUIDE_FILE).read_bytes()
    new = {**_good(), "texts": Say(answer=whole.texts(title="Small lamp"))}
    return _write(tmp_path, run_dir, *new.values(), again="-2")[0], was


def test_a_folder_that_cannot_be_moved_in_puts_the_old_one_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    run_dir = whole.plant(tmp_path)
    real = Path.rename

    def breaks(self: Path, target: Path) -> Path:
        if self.name == folder_in.NEW and (run_dir.parent / "breaks").exists():
            raise OSError(28, "no room")
        return real(self, target)

    monkeypatch.setattr(folder_in, "_swap", lambda one, other: False)
    monkeypatch.setattr(Path, "rename", breaks)
    assert _write(tmp_path, run_dir, *_good().values())[0] == 0
    (run_dir.parent / "breaks").touch()
    was = (run_dir / "build_guide" / GUIDE_FILE).read_bytes()
    new = {**_good(), "texts": Say(answer=whole.texts(title="Small lamp"))}
    assert _write(tmp_path, run_dir, *new.values(), again="-2")[0] == 2
    assert (run_dir / "build_guide" / GUIDE_FILE).read_bytes() == was
    assert _status(run_dir).state == "failed"
    # With room again it goes in, in two moves, and the one from before is beside the calls.
    (run_dir.parent / "breaks").unlink()
    assert _write(tmp_path, run_dir, *new.values(), again="-3")[0] == 0
    assert _guide(run_dir).title == "Small lamp"
    assert (tmp_path / "guide-work" / "lamp-3" / folder_in.OLD / GUIDE_FILE).read_bytes() == was


def test_two_folders_change_places_in_one_step(tmp_path: Path) -> None:
    one, other = tmp_path / "one", tmp_path / "other"
    for folder in (one, other):
        folder.mkdir()
        (folder / "name").write_text(folder.name)
    assert folder_in._swap(one, other)
    assert [(one / "name").read_text(), (other / "name").read_text()] == ["other", "one"]
    assert not folder_in._swap(one, tmp_path / "none")
    assert (one / "name").read_text() == "other"


def test_a_guide_that_is_in_place_is_never_reported_as_failed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """The one from before could not be put aside after the two had changed places."""
    run_dir = whole.plant(tmp_path)
    real = Path.rename

    def breaks(self: Path, target: Path) -> Path:
        if target.name == folder_in.OLD:
            raise OSError(28, "no room")
        return real(self, target)

    monkeypatch.setattr(Path, "rename", breaks)
    code, was = _anew(run_dir, tmp_path)
    assert (code, _status(run_dir).state) == (0, "ready")
    assert _guide(run_dir).title == "Small lamp"
    assert "error" not in capsys.readouterr().err
    # Nothing is lost: the one from before is where the new one was made.
    assert (tmp_path / "guide-work" / "lamp-2" / folder_in.NEW / GUIDE_FILE).read_bytes() == was


BAD = Say(answer={"steps": []})
PLAIN = Say(
    answer=whole.assembly(
        whole.step("plate", actions=[whole.action("lay_down", "plate")]),
        whole.step("block", actions=[whole.action("hold_under", "block", "plate")]),
    )
)
#: Attempts that end, each with less than a whole guide has.
LESS = {
    "no order of the steps": (_good()["places"], BAD, BAD, BAD, _good()["texts"]),
    "a step said plainly": (_good()["places"], PLAIN, PLAIN, PLAIN, _good()["texts"]),
    "no words of what it is": (_good()["places"], _good()["assembly"], BAD, BAD, BAD),
    "nothing placed": (BAD, BAD, BAD, _good()["texts"]),
}


@pytest.mark.parametrize("name", LESS)
def test_an_attempt_that_got_less_never_replaces_a_whole_guide(
    tmp_path: Path, name: str, capsys: pytest.CaptureFixture[str]
) -> None:
    run_dir = whole.plant(tmp_path)
    assert _write(tmp_path, run_dir, *_good().values())[0] == 0
    was = {
        path.name: path.read_bytes()
        for path in (run_dir / "build_guide").rglob("*")
        if path.is_file() and path.name != STATUS_FILE
    }
    assert _write(tmp_path, run_dir, *LESS[name], again="-2")[0] == 1
    now = {
        path.name: path.read_bytes()
        for path in (run_dir / "build_guide").rglob("*")
        if path.is_file() and path.name != STATUS_FILE
    }
    assert now == was
    status = _status(run_dir)
    assert (status.state, status.kept) == ("failed", True)
    assert status.failed[0].why == (cli.KEPT,)
    assert cli.KEPT in capsys.readouterr().err
    # It can be looked at, beside its calls.
    assert (tmp_path / "guide-work" / "lamp-2" / folder_in.NEW / GUIDE_FILE).is_file()


def test_a_guide_with_fewer_parts_placed_is_the_worse_one(tmp_path: Path) -> None:
    guide = _attempt(tmp_path, *_good().values())[0].guide
    fewer = guide.model_copy(update={"instances": guide.instances[:-1]})
    assert folder_in.worse(fewer, guide)
    assert not folder_in.worse(guide, fewer)
    assert not folder_in.worse(guide, guide)


def test_a_better_guide_replaces_a_lesser_one(tmp_path: Path) -> None:
    run_dir = whole.plant(tmp_path)
    assert _write(tmp_path, run_dir, *LESS["a step said plainly"])[0] == 0
    assert _write(tmp_path, run_dir, *_good().values(), again="-2")[0] == 0
    assert _guide(run_dir).assembly[1].title == "Set the foam block on the plate"


_SECOND = """
import os, sys
from pathlib import Path
from physgate.build.guide.writer import cli
with cli._alone(Path(sys.argv[1])):
    print("held", flush=True)
    sys.stdin.readline()
    if sys.argv[2] == "killed":
        os._exit(9)
"""


@pytest.mark.parametrize("ends", ["well", "killed"])
def test_two_writers_in_two_processes_are_never_at_one_run(
    tmp_path: Path, ends: str, capsys: pytest.CaptureFixture[str]
) -> None:
    run_dir = whole.plant(tmp_path)
    other = subprocess.Popen(
        [sys.executable, "-c", _SECOND, str(run_dir), ends],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
    )  # fmt: skip
    try:
        assert other.stdout is not None
        assert other.stdout.readline() == "held\n"
        code, session = _write(tmp_path, run_dir)
        assert (code, session.prompts) == (2, [])
        assert "another writer is at work" in capsys.readouterr().err
        # The refused one has written nothing, not even how it stands.
        assert not (run_dir / "build_guide").exists()
        assert not (tmp_path / "guide-work" / "lamp").exists()
    finally:
        other.communicate("\n", timeout=30)
    # The lock ends with its process, however that ended.
    assert _write(tmp_path, run_dir, *_good().values(), again="-2")[0] == 0


def test_no_guide_is_written_while_a_command_drives_the_run(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run_dir = whole.plant(tmp_path)
    fd = os.open(run_dir, os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        code, session = _write(tmp_path, run_dir)
        assert (code, session.prompts) == (2, []), "it went on"
        assert "a command is driving the run now" in capsys.readouterr().err
        assert not (run_dir / "build_guide").exists()
    finally:
        os.close(fd)


@pytest.mark.parametrize("name", ["../out.json", "models/../../out.json", "/out.json"])
def test_no_file_is_written_outside_the_guide_s_own_folder(tmp_path: Path, name: str) -> None:
    ready = Progress(
        schema_version=1, kind="guide_progress", state="ready", stage=None,
        started=stamp(folder_in.now_utc()), limit=TimeLimit(value=1.0, unit="s"),
    )  # fmt: skip
    named = name if name != "/out.json" else str(tmp_path / "out.json")
    refused = ""
    try:
        folder_in.built(tmp_path, {named: b"{}"}, ready)
    except folder_in.PlacingError as exc:
        refused = str(exc)
    assert "outside its folder" in refused
    assert not (tmp_path / "out.json").exists()


@pytest.mark.parametrize(
    "folder",
    ["/Users/someone/runs/x.json", "file:///home/me/a", "~/work/a", "~me/work/a", "/private/tmp/a",
     "C:\\Users\\me\\a", "/Volumes/Disk/a"],
)  # fmt: skip
def test_no_folder_of_the_computer_is_in_what_a_page_is_told(tmp_path: Path, folder: str) -> None:
    """A reason may quote what a file says; a guide and its status may be passed on."""
    why = f"the file “{folder}” cannot be read, see modules/a/b.md, 3/4 and /VBAT"
    said = cleaned(why)
    assert folder not in said
    assert "me" not in re.findall(r"\w+", said)
    assert said == why.replace(folder, A_FOLDER)
    (tmp_path / "build_guide").mkdir()
    folder_in.tell(tmp_path, Progress(
        schema_version=1, kind="guide_progress", state="failed", stage=None,
        started=stamp(folder_in.now_utc()), limit=TimeLimit(value=1.0, unit="s"),
        failed=(Failed(section="guide", why=(why,)),),
    ))  # fmt: skip
    assert _status(tmp_path).failed[0].why == (said,)


def test_a_file_git_cannot_read_now_ends_the_guide_and_is_no_gap_of_the_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    run_dir = whole.plant(tmp_path)
    real = git_blob

    def fails(repo: Path, name: str) -> bytes:
        if name.endswith(whole.NOTES):
            raise BlockingIOError(35, "fork failed")
        return real(repo, name)

    monkeypatch.setattr(work_module, "git_blob", fails)
    assert _write(tmp_path, run_dir, *_good().values())[0] == 2
    assert "git cannot read the file" in capsys.readouterr().err
    assert _status(run_dir).state == "failed"
    assert not (run_dir / "build_guide" / GUIDE_FILE).exists()


def test_whatever_breaks_the_writer_the_page_says_that_it_broke(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    run_dir = whole.plant(tmp_path)

    def breaks(*_: object) -> None:
        raise TypeError("unhashable type")

    monkeypatch.setattr(attempt_module, "finished_by_code", breaks)
    with pytest.raises(TypeError):
        _write(tmp_path, run_dir, *_good().values())
    assert _status(run_dir).failed[0].why == (cli.BROKE,)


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
