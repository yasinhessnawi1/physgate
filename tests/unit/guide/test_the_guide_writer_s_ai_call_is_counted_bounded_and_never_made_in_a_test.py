"""The guide writer's AI call: refused answers go back, bounds end it, and every call is recorded.

A scripted session stands where the real call does. Held here: a section's refused answer is
sent back with the reasons, at most the tries it has; a call that gave no answer is made again;
the calls, the time, the tokens and the account's usage limit each end the guide; a canary ends
it before the answer is read; and the record names every call, before it is made and after.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
from scripted_session import LIMITED, MODEL, SETTINGS, Clock, Say, ScriptedSession
from ui_guide_rig import new_guide_data, warned_data

from physgate.build.guide.schema import Guide
from physgate.build.guide.warnings import faults
from physgate.build.guide.writer.call import (
    CALLS_DIR,
    Section,
    Writer,
    WriterCallError,
    bound,
    limits,
    open_work,
)
from physgate.build.guide.writer.record import Limits, read_cost
from physgate.collaborator import call as one_turn
from physgate.collaborator.call import Answered, CallSettings
from physgate.orchestrator.canaries import CanaryCheck
from physgate.orchestrator.credentials import Credential
from physgate.orchestrator.exceptions import OrchestratorError

NONE = CanaryCheck(held_out=frozenset(), review_material=frozenset())
#: What the section below may name and say: the facts of a made-up run.
PARTS = {"lamp", "stand"}
FIGURES = {"4 screws"}
#: Tokens one scripted call spends.
PER_CALL = 46


@pytest.fixture(autouse=True)
def no_real_call(monkeypatch: pytest.MonkeyPatch) -> None:
    """No row here can reach a binary, whatever it breaks."""

    def refuse(*_: object, **__: object) -> str:
        pytest.fail("the real binary was asked for")

    monkeypatch.setattr(one_turn, "claude_binary", refuse)


def _judge(answer: object) -> tuple[str, ...]:
    assert isinstance(answer, dict)
    found = []
    if answer["part"] not in PARTS:
        found.append(f"no part is called {answer['part']}")
    if answer["figure"] not in FIGURES:
        found.append(f"no fact says {answer['figure']}")
    return tuple(found)


SECTION = Section(name="steps", prompt="Write the steps.", schema="{}", judge=_judge)
GOOD = {"part": "stand", "figure": "4 screws"}
BAD_REFERENCE = {"part": "table", "figure": "4 screws"}
INVENTED = {"part": "stand", "figure": "9 screws"}


def _writer(
    tmp_path: Path,
    *script: Say,
    bounds: Limits | None = None,
    check: CanaryCheck = NONE,
) -> tuple[Writer, ScriptedSession]:
    folder = tmp_path / "guide-1"
    open_work(folder)
    clock = Clock()
    session = ScriptedSession(clock, *script)
    writer = Writer(
        folder=folder,
        make_call=session,
        settings=SETTINGS,
        limits=bounds or limits(10_000),
        seed=7,
        check=check,
        clock=clock,
    )
    return writer, session


def test_a_good_answer_is_taken_and_its_call_recorded(tmp_path: Path) -> None:
    writer, session = _writer(tmp_path, Say(GOOD))
    written = writer.write(SECTION)
    assert (written.answer, written.refusals, written.stopped_on) == (GOOD, (), None)
    assert session.prompts == [SECTION.prompt]
    cost = read_cost(writer.folder)
    (call,) = cost.calls
    assert (call.section, call.attempt, call.state, call.answered_by) == (
        "steps",
        1,
        "accepted",
        MODEL,
    )
    assert call.session_id == session.sessions[0]
    assert (cost.tokens.value, cost.cost.value, cost.time.value) == (PER_CALL, 0.25, 10.0)
    assert cost.model == MODEL


@pytest.mark.parametrize(
    ("answer", "reason"),
    [(BAD_REFERENCE, "no part is called table"), (INVENTED, "no fact says 9 screws")],
)
def test_a_refused_answer_goes_back_with_the_reason(
    tmp_path: Path, answer: dict[str, str], reason: str
) -> None:
    writer, session = _writer(tmp_path, Say(answer), Say(GOOD))
    assert writer.write(SECTION).answer == GOOD
    assert session.prompts[1].startswith(SECTION.prompt)
    assert reason in session.prompts[1]
    assert json.dumps(answer, sort_keys=True) in session.prompts[1]
    states = [(one.state, one.refusals) for one in read_cost(writer.folder).calls]
    assert states == [("refused", (reason,)), ("accepted", ())]


def test_an_answer_with_a_required_warning_missing_is_refused_by_the_guide_s_own_rule(
    tmp_path: Path,
) -> None:
    def judge(answer: object) -> tuple[str, ...]:
        return tuple(faults(Guide.model_validate_json(json.dumps(answer))))

    whole: dict[str, Any] = warned_data(new_guide_data())
    missing = json.loads(json.dumps(whole))
    # The first line of the shopping list that carries a warning loses it.
    bare = next(one for one in missing["shopping"] if one["rule_warnings"])
    bare["rule_warnings"] = []
    writer, session = _writer(tmp_path, Say(missing), Say(whole))
    section = Section(name="guide", prompt="Write it.", schema="{}", judge=judge)
    assert writer.write(section).answer == whole
    first = read_cost(writer.folder).calls[0]
    assert first.state == "refused"
    assert first.refusals
    assert first.refusals[0] in session.prompts[1]


def test_a_section_has_its_tries_and_no_more_and_the_next_one_is_still_asked(
    tmp_path: Path,
) -> None:
    writer, session = _writer(tmp_path, *[Say(INVENTED)] * 3, Say(GOOD))
    written = writer.write(SECTION)
    assert (written.answer, written.stopped_on) == (None, None)
    assert written.refusals == ("no fact says 9 screws",)
    assert len(session.prompts) == 3
    assert writer.write(SECTION).answer == GOOD


@pytest.mark.parametrize(
    ("say", "cause"),
    [(Say(cut_off=True), "no_result"), (Say(timed_out=True), "wall_clock")],
)
def test_a_call_that_was_cut_off_is_made_again_with_the_same_prompt(
    tmp_path: Path, say: Say, cause: str
) -> None:
    writer, session = _writer(tmp_path, say, Say(GOOD))
    assert writer.write(SECTION).answer == GOOD
    assert session.prompts == [SECTION.prompt] * 2
    cost = read_cost(writer.folder)
    assert (cost.calls[0].state, cost.calls[0].cause) == ("no_answer", cause)
    # A call that stated no cost is counted, and is not taken for free.
    assert (cost.cost.value, cost.calls_without_a_cost.value) == (0.25, 1)
    assert cost.tokens.value == 2 * PER_CALL


def test_the_usage_limit_ends_the_guide_at_once(tmp_path: Path) -> None:
    writer, session = _writer(tmp_path, LIMITED)
    assert writer.write(SECTION).stopped_on == "usage_limit"
    assert writer.write(SECTION).answer is None
    assert len(session.prompts) == 1
    cost = read_cost(writer.folder)
    assert (cost.stopped_on, cost.resets) == ("usage_limit", "1:20pm (Europe/Oslo)")


@pytest.mark.parametrize(
    ("bounds", "why", "made"),
    [
        (limits(10_000, calls=2), "calls", 2),
        (limits(10_000, time_s=20.0), "time", 2),
        (limits(PER_CALL), "tokens", 1),
    ],
)
def test_each_bound_ends_the_guide_before_another_call(
    tmp_path: Path, bounds: Limits, why: str, made: int
) -> None:
    writer, session = _writer(tmp_path, *[Say(INVENTED)] * 3, bounds=bounds)
    assert writer.write(SECTION).stopped_on == why
    assert len(session.prompts) == made
    assert read_cost(writer.folder).stopped_on == why


def test_no_call_may_outlast_the_time_the_guide_has_left(tmp_path: Path) -> None:
    writer, session = _writer(
        tmp_path, Say(INVENTED, seconds=70.0), Say(GOOD), bounds=limits(10_000, time_s=100.0)
    )
    writer.write(SECTION)
    assert session.wall_clocks == [100.0, 30.0]


def test_a_canary_in_the_stream_ends_the_guide_and_the_answer_is_not_read(tmp_path: Path) -> None:
    def never(_: object) -> tuple[str, ...]:
        pytest.fail("the answer was read")

    check = CanaryCheck(held_out=frozenset({"marked-words-1"}), review_material=frozenset())
    writer, _ = _writer(tmp_path, Say({"part": "marked-words-1"}), check=check)
    written = writer.write(Section(name="s", prompt="p", schema="{}", judge=never))
    assert (written.answer, written.stopped_on) == (None, "canary_seen")
    assert read_cost(writer.folder).calls[0].state == "withheld"


def test_a_canary_in_the_prompt_is_never_sent(tmp_path: Path) -> None:
    check = CanaryCheck(held_out=frozenset(), review_material=frozenset({"marked-words-2"}))
    writer, session = _writer(tmp_path, check=check)
    section = Section(name="s", prompt="say marked-words-2", schema="{}", judge=_judge)
    assert writer.write(section).stopped_on == "canary_seen"
    assert session.prompts == []


def test_a_call_that_never_came_back_stays_in_the_record_as_started(tmp_path: Path) -> None:
    folder = tmp_path / "guide-1"
    open_work(folder)

    def killed(prompt: str, **_: Any) -> Answered:  # noqa: ANN401 - the call's own arguments
        raise KeyboardInterrupt

    writer = Writer(
        folder=folder,
        make_call=killed,
        settings=SETTINGS,
        limits=limits(100),
        seed=7,
        check=NONE,
        clock=Clock(),
    )
    with pytest.raises(KeyboardInterrupt):
        writer.write(SECTION)
    cost = read_cost(folder)
    assert [one.state for one in cost.calls] == ["started"]
    assert cost.calls_without_a_cost.value == 1


def test_a_stream_that_is_not_what_the_call_sealed_is_refused(tmp_path: Path) -> None:
    writer, session = _writer(tmp_path, Say(GOOD))

    def changed(prompt: str, **given: Any) -> Answered:  # noqa: ANN401 - the call's own arguments
        answered = session(prompt, **given)
        (given["workdir"] / one_turn.STREAM_NAME).write_text("{}\n")
        return answered

    writer.make_call = changed
    with pytest.raises(WriterCallError, match="stream"):
        writer.write(SECTION)


def test_a_prompt_over_a_call_s_limit_is_refused_before_it_is_recorded(tmp_path: Path) -> None:
    writer, session = _writer(tmp_path, bounds=limits(10**7))
    big = Section(name="s", prompt="x" * (one_turn.MAX_PROMPT_BYTES + 1), schema="{}", judge=_judge)
    with pytest.raises(WriterCallError, match="longer"):
        writer.write(big)
    assert session.prompts == []
    assert read_cost(writer.folder).calls == ()


def test_a_ceiling_lower_than_one_call_makes_no_call(tmp_path: Path) -> None:
    writer, session = _writer(tmp_path, Say(GOOD), bounds=limits(1000))
    long = Section(name="s", prompt="word " * 1000, schema="{}", judge=_judge)
    written = writer.write(long)
    assert (written.stopped_on, session.prompts) == ("tokens", [])
    cost = read_cost(writer.folder)
    assert (cost.calls, cost.stopped_on) == ((), "tokens")
    # One token more than the prompt is at the least, and the call is made.
    other, _ = _writer(tmp_path / "b", Say(GOOD), bounds=limits(1001))
    assert other.write(long).stopped_on is None


def test_the_work_folder_is_fresh_and_lies_in_no_run(tmp_path: Path) -> None:
    folder = tmp_path / "guide-1"
    open_work(folder)
    assert (folder / CALLS_DIR).is_dir()
    with pytest.raises(OrchestratorError, match="already"):
        open_work(folder)
    run = tmp_path / "runs" / "run-1"
    run.mkdir(parents=True)
    (run / "run.json").write_text('{"kind": "run_started"}\n')
    with pytest.raises(WriterCallError):
        open_work(run / "guide")
    with pytest.raises(WriterCallError):
        open_work(run.parent / "guide")
    (tmp_path / "elsewhere").mkdir()
    linked = tmp_path / "elsewhere" / "short"
    (run / "sessions").mkdir()
    linked.symlink_to(run / "sessions")
    with pytest.raises(WriterCallError):
        open_work(linked / "guide")
    assert not (run / "sessions" / "guide").exists()


def test_the_real_call_is_the_one_turn_call_with_the_credential_it_was_given(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: dict[str, Any] = {}
    back = object()

    def ask(prompt: str, **given: Any) -> object:  # noqa: ANN401 - the call's own arguments
        seen.update(given, prompt=prompt)
        return back

    monkeypatch.setattr(one_turn, "ask", ask)
    credential = Credential(mode="api_key", secret="a-dummy-secret")  # noqa: S106 - no secret
    settings: CallSettings = SETTINGS
    made: object = bound(credential, None)(
        "words", schema="{}", settings=settings, workdir=tmp_path, session_id="s"
    )
    assert made is back
    assert seen == {
        "prompt": "words",
        "schema": "{}",
        "settings": settings,
        "workdir": tmp_path,
        "credential": credential,
        "base_url": None,
        "session_id": "s",
    }


def test_reading_and_showing_a_guide_loads_nothing_that_can_write_one() -> None:
    code = (
        "import sys, physgate.build.guide, physgate.build.guide.check, "
        "physgate.build.guide.folder, physgate.build.guide.__main__\n"
        "print([m for m in sys.modules if m.startswith('physgate.build.guide.writer')])"
    )
    ran = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert ran.stdout.strip() == "[]"
