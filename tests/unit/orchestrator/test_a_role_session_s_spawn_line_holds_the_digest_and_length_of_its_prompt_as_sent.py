"""A role session's spawn line holds the sha256 and byte length of its prompt as it was sent.

The dispatcher knows the prompt it gives the binary before it tells the loop of the spawn, so the
loop's ``session_spawned`` line holds its digest and length (never its text): what ties a role
session to what it was told. A review session's spawn line holds neither, nor does one spawned by
a dispatcher that tells no prompt, and a line written before the fields reads as it always did.
The rerun's exact comparison leaves both out: a prompt that names its session's own directory
differs between two runs of one brief, and a run recorded before them has none.

The real dispatcher's row is the hook rig's: a stand-in binary that runs the generated hooks,
installed by the dispatcher's own installer.
"""

from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
import test_a_session_s_hooks_never_fork_the_run_s_own_records as base
from loop_fakes import FakeDispatcher, Rig, plan
from pydantic import TypeAdapter, ValidationError

from physgate.evaluation.observe import sequence
from physgate.orchestrator import dispatch
from physgate.orchestrator.events import Event, SessionSpawned, read_events
from physgate.orchestrator.ports import SessionReport, SessionRequest, SpawnHook, TellsPromptsSent

EVENT: TypeAdapter[Event] = TypeAdapter(Event)
#: A repair instruction with characters of more than one byte each, so the prompt's length in
#: bytes is not its length in characters.
REPAIR = "Hold the motor's current to ±2.5 A, not 2.5 µA; the gate said so."
STARTED = "Thu Jan  1 00:00:00 2026"


def test_the_dispatcher_tells_the_prompt_it_spawned_the_binary_with_before_the_spawn_is_told(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = base.Run(tmp_path, "plain")
    dispatcher = run.dispatcher(monkeypatch)
    # The loop asks the dispatcher a run is given, which is this one, unwrapped.
    assert isinstance(dispatcher, TellsPromptsSent)
    seen: dict[str, Any] = {}
    real_spawn = dispatch.spawn_held

    def spawn(argv: list[str], **how: Any) -> Any:  # noqa: ANN401
        seen["argv"] = list(argv)
        return real_spawn(argv, **how)

    def spawned(session_id: str, pid: int, started: str) -> None:
        seen["told"] = dispatcher.prompt_sent(session_id)
        run.spawned(session_id, pid, started)

    monkeypatch.setattr(dispatch, "spawn_held", spawn)
    request = run.request().model_copy(update={"repair_instruction": REPAIR})
    report = dispatcher.run(request, spawned)
    argv = seen["argv"]
    prompt = argv[argv.index("-p") + 1]
    sent = prompt.encode()
    assert REPAIR in prompt and len(sent) > len(prompt)
    assert seen["told"] == (hashlib.sha256(sent).hexdigest(), len(sent))
    assert dispatcher.prompt_sent(report.session_id) == seen["told"]
    assert dispatcher.prompt_sent("not-a-session-of-its-own") is None


@dataclass
class Spawning(FakeDispatcher):
    """Tells the loop of each session's spawn, as the real dispatcher does; tells no prompt."""

    def run(self, request: SessionRequest, on_spawn: SpawnHook | None = None) -> SessionReport:
        if on_spawn is not None:
            on_spawn(f"sess-{len(self.requests) + 1}", os.getpid(), STARTED)
        return super().run(request, on_spawn)


@dataclass
class Telling(Spawning):
    """Tells, too, the prompt each session was sent."""

    def prompt_sent(self, session_id: str) -> tuple[str, int] | None:
        return (hashlib.sha256(session_id.encode()).hexdigest(), 1000 + len(session_id))


def _spawn_lines(dispatcher: FakeDispatcher, tmp_path: Path) -> tuple[list[Any], list[str]]:
    loop = Rig(tmp_path, dispatcher=dispatcher).open()
    loop.start(plan("s1"))
    loop.run()
    loop.close()
    log = tmp_path / "events.jsonl"
    spawned = [e for e in read_events(log) if isinstance(e, SessionSpawned)]
    raw = [x for x in log.read_text().splitlines() if '"session_spawned"' in x]
    assert spawned and len(raw) == len(spawned)
    return spawned, raw


def test_a_role_session_s_spawn_line_holds_the_prompt_the_dispatcher_tells(tmp_path: Path) -> None:
    spawned, raw = _spawn_lines(Telling(), tmp_path)
    for line, text in zip(spawned, raw, strict=True):
        digest = hashlib.sha256(line.session_id.encode()).hexdigest()
        assert (line.prompt_sha256, line.prompt_bytes) == (digest, 1000 + len(line.session_id))
        assert json.loads(text).get("prompt_sha256") == digest


def test_a_spawn_line_told_no_prompt_holds_none_and_keeps_its_bytes(tmp_path: Path) -> None:
    spawned, raw = _spawn_lines(Spawning(), tmp_path)
    for line, text in zip(spawned, raw, strict=True):
        assert (line.prompt_sha256, line.prompt_bytes) == (None, None)
        assert set(json.loads(text)) == {
            "seq",
            "ts",
            "run_id",
            "gate_mode",
            "kind",
            "session_id",
            "pid",
            "started",
        }


def _line(**fields: Any) -> dict[str, Any]:  # noqa: ANN401
    return {
        "seq": 7,
        "ts": "2026-01-01T00:00:07.000000Z",
        "run_id": "r-1",
        "gate_mode": "on",
        "kind": "session_spawned",
        "session_id": "s-1",
        "pid": 40001,
        "started": STARTED,
        **fields,
    }


def test_a_line_written_before_the_fields_reads_as_it_was_written() -> None:
    old = _line()
    read = EVENT.validate_python(old)
    assert isinstance(read, SessionSpawned)
    assert (read.prompt_sha256, read.prompt_bytes) == (None, None)
    assert json.loads(read.model_dump_json()) == old


@pytest.mark.parametrize(
    "half", [{"prompt_sha256": "a" * 64}, {"prompt_bytes": 12}], ids=["digest", "length"]
)
def test_a_line_with_the_digest_or_the_length_alone_is_refused(half: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        EVENT.validate_python(_line(**half))
    whole = EVENT.validate_python(_line(prompt_sha256="a" * 64, prompt_bytes=12))
    assert isinstance(whole, SessionSpawned) and whole.prompt_bytes == 12


def test_the_exact_comparison_leaves_the_prompt_s_digest_and_length_out() -> None:
    assert {"prompt_sha256", "prompt_bytes"} <= sequence.DROPPED["session_spawned"]


def test_a_spawn_line_differing_in_its_prompt_alone_does_not_diverge_a_decomposed_one_does(
    tmp_path: Path,
) -> None:
    (tmp_path / "run.json").write_text(json.dumps({"run_id": "run-x"}))
    (tmp_path / "events.jsonl").write_text("")
    view = sequence.RunView(tmp_path)

    def parted(kind: str) -> sequence.Divergence | None:
        base = {"seq": 3, "kind": kind}
        a = view.line({**base, "prompt_sha256": "a" * 64, "prompt_bytes": 10})
        b = view.line({**base, "prompt_sha256": "b" * 64, "prompt_bytes": 11})
        return sequence.first_divergence("events", [a], [b])

    assert parted("session_spawned") is None
    found = parted("decomposed")
    assert found is not None and found.field == "prompt_bytes"
