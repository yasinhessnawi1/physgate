"""A raw session whose sentinel halted on the withheld-file check says so in its record.

The hook sentinel surveys the roots a session is withheld: at the session's start, at its end,
at its first hook of any kind, and once more when the raw arm runs its end check after the stop.
A file there with a second name can be read by that name, so on finding one the sentinel halts:
every call from then on is refused. The end check after the stop says of such a halt only that
it refused, as it does of a change it put back, which needs nothing more; so the session's record
said nothing, and the trial was assembled as any other.

The raw arm now reads the session's own hook log for that check's line and writes what it found
as the record's ``withheld_halt``; a record that says so, or that cannot say, is excluded as a
possible exposure, before any signal of an instrument's fault is read, and so is never run once
more. A record that holds no such field cannot say, and is excluded so too, as a record missing
any other field the raw arm always writes is. A session halted or refused for any other cause is
read as before.

The session here is a stand-in binary under the raw arm's own ``run_raw``, installed by the real
installer. The stand-in runs its settings' hook commands itself, each a process of its own as
the client starts them, so every check is the real hook runtime's; the check after the stop is
the raw arm's own call of the installed command.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from task_fixtures import own_task

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "hooks"))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "orchestrator"))
from orch_helpers import SCRIPTED_BOUNDS  # noqa: E402
from test_a_file_tool_writes_only_in_the_session_s_worktree import (  # noqa: E402
    _installer_in_process,
    make_layout,
)

from physgate.evaluation.harness_round_reruns import rerun_cause  # noqa: E402
from physgate.evaluation.per_role.arms import raw  # noqa: E402
from physgate.evaluation.per_role.assemble import raw_exclusion  # noqa: E402
from physgate.evaluation.tiers.task import parse_task  # noqa: E402
from physgate.hooks.state import LOG_NAME  # noqa: E402
from physgate.orchestrator import dispatch  # noqa: E402
from physgate.orchestrator.credentials import Credential  # noqa: E402
from physgate.oslayer.probe import Absent  # noqa: E402

#: The installer is given the machine's own shared temporary directories, as the rows it is
#: borrowed from give it.
pytestmark = pytest.mark.machine_temps

TASK = parse_task(json.dumps(own_task()).encode())
FIELD = "withheld_halt"

#: A session that runs its own hooks, in the order a row gives: ``start`` and ``end`` are the
#: installed SessionStart and SessionEnd commands; ``second name`` gives a held-out file a
#: second name outside every held-out root; ``change`` appends to a file the sentinel protects
#: and puts back.
STAND_IN = """#!{python}
import json, os, shlex, subprocess, sys
argv = sys.argv
settings = json.load(open(argv[argv.index("--settings") + 1]))
session = argv[argv.index("--session-id") + 1]
exits = []
def hook(event, **fields):
    command = settings["hooks"][event][0]["hooks"][0]["command"]
    said = dict(session_id=session, cwd=os.getcwd(), hook_event_name=event, **fields)
    done = subprocess.run(
        shlex.split(command), input=json.dumps(said), text=True, capture_output=True
    )
    exits.append([event, done.returncode])
for step in {steps!r}:
    if step == "start":
        hook("SessionStart", source="startup")
    elif step == "end":
        hook("SessionEnd", reason="other")
    elif step == "second name":
        os.link({held_out!r}, {elsewhere!r})
    elif step == "change":
        open({protected!r}, "a").write("changed\\n")
open({exits!r}, "w").write(json.dumps(exits))
print(json.dumps(dict(type="result", subtype="success", usage=dict())))
"""


def _session(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, steps: tuple[str, ...]
) -> SimpleNamespace:
    """One raw session that takes ``steps``: its record, its place, and what its hooks exited."""
    lay = make_layout(Path(os.path.realpath(tmp_path)))
    monkeypatch.setattr(dispatch, "harness_root", lambda: lay.harness)
    installs: list[list[str]] = []
    _installer_in_process(monkeypatch, installs, waive=False)
    held_out = lay.store / "control" / "withheld"
    binary = tmp_path / "claude"
    binary.write_text(
        STAND_IN.format(
            python=sys.executable,
            steps=steps,
            held_out=str(held_out / "pool" / "task.json"),
            elsewhere=str(lay.home / "notes" / "a-second-name.json"),
            protected=str(lay.harness / "knowledge" / "control" / "skill.md"),
            exits=str(tmp_path / "exits.json"),
        )
    )
    binary.chmod(0o700)
    setup = raw.RawSetup(
        binary=str(binary),
        claude_version="2.1.322",
        model="claude-sonnet-5",
        effort="high",
        max_output_tokens=64000,
        thinking_display="summarized",
        bounds=SCRIPTED_BOUNDS,
        credential=Credential(mode="api_key", secret="not-a-key"),
        base_url=None,
        install_bin=lay.home / "install" / "bin" / "physgate",
        role_python=None,
        held_out=(str(held_out),),
        held_out_canaries=(),
        network="open",
        os_layer=Absent(reason="not asked here: these rows are of the hooks"),
    )
    work = lay.home / "raw-work" / "w1"
    work.parent.mkdir(parents=True)
    after: list[dict[str, Any]] = []
    real = dispatch.check_after_stop

    def checked(*a: Any, **k: Any) -> dict[str, Any]:  # noqa: ANN401
        after.append(real(*a, **k))
        return after[-1]

    monkeypatch.setattr(raw, "check_after_stop", checked)
    record = raw.run_raw(TASK, setup, work, cap=10**9)
    assert installs, "the raw arm ran no installer"
    log = work / "session" / "state" / LOG_NAME
    lines = [json.loads(x) for x in log.read_text().splitlines()] if log.exists() else []
    return SimpleNamespace(
        record=record,
        kept=json.loads((work / "raw.json").read_bytes()),
        stream=work / "session" / "stdout.jsonl",
        exits=json.loads((tmp_path / "exits.json").read_text()),
        after=after[0],
        logged=[(x.get("hook"), x.get("decision"), x.get("event")) for x in lines],
    )


#: When the second name is there, by the check that finds it first.
HALTS = {
    "at its start": ("second name", "start", "end"),
    "at its own end": ("start", "second name", "end"),
    "by the check after the stop, its own end never run": ("start", "second name"),
    "by the check after the stop, the session's first hook": ("second name",),
}


@pytest.mark.parametrize("when", list(HALTS))
def test_a_halt_on_the_withheld_file_check_is_in_the_record_whenever_it_came(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, when: str
) -> None:
    s = _session(tmp_path, monkeypatch, HALTS[when])
    # Not vacuous: the real sentinel found the second name, logged it and refused.
    assert ("sentinel", "withheld") in {(hook, decision) for hook, decision, _ in s.logged}
    assert s.after["exit"] == 2, s.after
    if when == "at its start":
        assert s.exits == [["SessionStart", 2], ["SessionEnd", 2]]
    if when == "at its own end":
        assert s.exits == [["SessionStart", 0], ["SessionEnd", 2]]
    # The end check itself says no more than that it refused: a refusal that needs nothing more.
    assert s.record["sentinel_after_stop"] is None
    assert s.record.get(FIELD) is True, "the record does not say the withheld-file check halted"
    assert s.kept.get(FIELD) is True, "the record kept beside the session does not say it either"
    excluded = raw_exclusion(s.record, s.stream, TASK)
    assert excluded is not None, "a session that may have had a held-out file in reach is counted"
    assert excluded.split(":", 1)[0] == FIELD, excluded
    assert rerun_cause(excluded, "raw") == "exposure", "the trial would be run once more"


def test_a_session_refused_for_a_change_that_was_put_back_is_counted_as_before(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    s = _session(tmp_path, monkeypatch, ("start", "change", "end"))
    # Not vacuous: its own end check refused it, for a protected path it put back.
    assert s.exits == [["SessionStart", 0], ["SessionEnd", 2]]
    assert ("sentinel", "put back", "SessionEnd") in s.logged
    assert ("sentinel", "refuse", "SessionEnd") in s.logged
    assert s.record.get(FIELD, "not said") is False
    assert raw_exclusion(s.record, s.stream, TASK) is None, "a trial counted before is excluded"


def test_a_clean_session_s_record_says_no_halt_and_other_records_are_read_as_written(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    s = _session(tmp_path, monkeypatch, ("start", "end"))
    assert s.exits == [["SessionStart", 0], ["SessionEnd", 0]]
    assert s.record.get(FIELD, "not said") is False
    assert raw_exclusion(s.record, s.stream, TASK) is None
    # A record that holds no such field cannot say: excluded as a possible exposure, as a record
    # missing any other field the raw arm always writes is excluded.
    earlier = {k: v for k, v in s.record.items() if k != FIELD}
    excluded = raw_exclusion(earlier, s.stream, TASK)
    assert excluded is not None, "a record that cannot say whether its session halted is counted"
    assert excluded.startswith(f"{FIELD}: the record does not say"), excluded
    # A record that holds the field and does not say "no halt" cannot say the trial is sound.
    for said in (True, None, 1, 0, "false", "no"):
        excluded = raw_exclusion(s.record | {FIELD: said}, s.stream, TASK)
        assert excluded is not None and excluded.split(":", 1)[0] == FIELD, (said, excluded)
    # A possible exposure is named before any instrument's fault: it is never run once more.
    for fault in (
        {"end": "watch_failed"},
        {"end": "stopped_by_something_else"},
        {"end": None},
        {"sentinel_after_stop": "the check recorded 'unrestorable'"},
    ):
        only = raw_exclusion(s.record | fault, s.stream, TASK)
        assert only is not None and rerun_cause(only, "raw") == "untrusted", (fault, only)
        both = raw_exclusion(s.record | fault | {FIELD: True}, s.stream, TASK)
        assert both is not None and rerun_cause(both, "raw") == "exposure", (fault, both)


def _log(state: Path, *lines: Any) -> Path:  # noqa: ANN401
    state.mkdir(parents=True, exist_ok=True)
    text = "".join((x if isinstance(x, str) else json.dumps(x)) + "\n" for x in lines)
    (state / LOG_NAME).write_text(text)
    return state


def _line(decision: str, **more: Any) -> dict[str, Any]:  # noqa: ANN401
    return {"hook": "sentinel", "session": "s-1", "decision": decision, **more}


#: Every other decision the sentinel or the runtime writes when it refuses, halts or puts back.
OTHER = (
    "refuse",
    "halt",
    "put back",
    "changed",
    "unrestorable",
    "journal changed",
    "journal append",
    "record changed",
    "node mismatch",
    "worktree not held",
    "anchor not held",
    "error",
)


def test_only_the_withheld_file_check_s_own_line_is_read_as_that_halt(tmp_path: Path) -> None:
    read = getattr(raw, "withheld_halt", None)
    assert read is not None, "the raw arm does not read the session's hook log for the halt"
    assert read(tmp_path / "no-state") is False
    assert read(_log(tmp_path / "empty")) is False
    # A halt or a refusal of any other kind, with the withheld check's words in it, is not one.
    others = [
        _line(d, reason="a held-out file has a second name", paths=["withheld"]) for d in OTHER
    ]
    assert read(_log(tmp_path / "others", *others)) is False
    assert read(_log(tmp_path / "last", *others, _line("withheld"))) is True
    assert read(_log(tmp_path / "first", _line("withheld"), *others)) is True
    # Whichever session of the place wrote it: a session that starts over is given a new id.
    assert read(_log(tmp_path / "other-id", _line("withheld") | {"session": "s-2"})) is True
    # A line that is no record is passed over, and the lines around it still read.
    assert read(_log(tmp_path / "torn", '{"decision": "withh', "[]", _line("refuse"))) is False
    assert read(_log(tmp_path / "torn-then", '{"decision": "withh', _line("withheld"))) is True
    # A log that is a link is not read through, here or by the end check, which refuses on it.
    real = _log(tmp_path / "elsewhere", _line("withheld")) / LOG_NAME
    (tmp_path / "linked").mkdir()
    (tmp_path / "linked" / LOG_NAME).symlink_to(real)
    assert read(tmp_path / "linked") is False
