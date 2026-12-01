"""A rig for the collaborator's tests: the real command and the real call over a stand-in binary.

Nothing here stands in for the command, the call, the record or a check. Only the binary is
replaced, at the place the call spawns it (``subprocess.run`` for the binary's path, every other
command passed on), by one that records what it was given, looks at what lay in its
configuration directory when it was spawned, and answers with a stream written here. No model is
called and no credential is read: every secret is a dummy.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

import physgate.orchestrator.decompose as decompose
from physgate.collaborator import call, cli
from physgate.collaborator.record import RECORD_NAME, Line, read_record
from physgate.orchestrator.canaries import CanaryCheck
from physgate.orchestrator.credentials import LOGIN_FILE

BINARY = "/nonexistent/claude"
#: A pin the stand-in reports; the call only holds the binary to the version the interview saw.
VERSION = "2.1.322"
MODEL = call.MODEL
KEY = "sk-ant-test-dummy-not-a-credential"
TOKEN = "sk-ant-oat01-test-dummy-not-a-token"
OPERATOR = "Ada Lovelace"
INTAKE = "lamp-1"

#: What the person types, in order; each is recorded at the turn beside it.
FIRST_MESSAGE = "I want a small desk lamp that dims."  # turn 2
SECOND_MESSAGE = "It must draw at most 0.5 A from a 5 V supply."  # turn 4
THIRD_MESSAGE = "Yes, write the brief."  # turn 6

BRIEF = (
    "# A desk lamp that dims\n"
    "\n"
    "## Context\n"
    "\n"
    "The person wants a small desk lamp that dims, run from a USB supply.\n"
    "\n"
    "## Acceptance criteria\n"
    "\n"
    "1. The lamp shall draw at most 0.5 A from its 5 V supply "
    f"[stated by {OPERATOR} in intake {INTAKE}, turn 4].\n"
    "2. The lamp shall carry one dimmer the person can turn by hand [this brief's choice].\n"
)
BRIEF_SHA256 = hashlib.sha256(BRIEF.encode()).hexdigest()


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def quote(turn: int, message: str, text: str) -> dict[str, Any]:
    """A quote of ``text`` from the person's ``message`` at ``turn``, as the model gives one."""
    return {"turn": turn, "sha256": sha(message), "text": text}


def ask(question: str = "What should the lamp do?") -> dict[str, Any]:
    return {"answer": {"action": "ask", "question": question}}


def draft(**changed: Any) -> dict[str, Any]:  # noqa: ANN401 - an answer's own values
    given = {
        "action": "draft",
        "section": "context",
        "text": "The person wants a small desk lamp that dims.",
        "quotes": [quote(2, FIRST_MESSAGE, "a small desk lamp that dims")],
    }
    given.update(changed)
    return {"answer": given}


def propose(markdown: str = BRIEF, **changed: Any) -> dict[str, Any]:  # noqa: ANN401
    given = {
        "action": "propose_brief",
        "markdown": markdown,
        "quotes": [quote(4, SECOND_MESSAGE, "at most 0.5 A from a 5 V supply")],
    }
    given.update(changed)
    return {"answer": given}


def request_start(digest: str = BRIEF_SHA256) -> dict[str, Any]:
    return {"answer": {"action": "request_start", "brief_sha256": digest}}


def stream(answer: object | None, *, model: str = MODEL, **result_fields: Any) -> str:  # noqa: ANN401
    """A call's stream: one assistant message, and a result that carries ``answer`` if any."""
    message = {
        "id": "m1",
        "model": model,
        "content": [{"type": "text", "text": "answered"}],
        "usage": {
            "input_tokens": 12,
            "output_tokens": 34,
            "cache_read_input_tokens": 0,
            "cache_creation_input_tokens": 0,
        },
    }
    result: dict[str, Any] = {
        "type": "result",
        "subtype": "success",
        "is_error": False,
        "terminal_reason": "completed",
        "num_turns": 2,
    }
    if answer is not None:
        result["structured_output"] = answer
    result.update(result_fields)
    return "".join(
        json.dumps(line) + "\n" for line in ({"type": "assistant", "message": message}, result)
    )


@dataclass
class Binary:
    """The stand-in binary: what each spawn of it was given, and what it answers with."""

    answers: list[Any]
    spawns: list[dict[str, Any]] = field(default_factory=list)
    #: Called at each spawn with the call's folder, before the answer: what a binary leaves.
    leaves: Callable[[Path], None] | None = None

    @property
    def prompts(self) -> list[str]:
        """What each call put on the binary's standard input, in order."""
        return [spawn["input"] for spawn in self.spawns]


def stand_in_binary(
    monkeypatch: pytest.MonkeyPatch,
    *answers: Any,  # noqa: ANN401 - a stream, or an exception the spawn raises
    leaves: Callable[[Path], None] | None = None,
    versions: tuple[str, ...] = (VERSION,),
) -> Binary:
    """Replace the binary where the call spawns it; every other command runs as it is.

    The binary reports ``versions`` in order, each time it is asked, and then the last again.
    """
    binary = Binary(list(answers), leaves=leaves)
    reported = list(versions)
    real = subprocess.run

    def ran(argv: Any, *args: Any, **kwargs: Any) -> Any:  # noqa: ANN401 - subprocess's own
        if not isinstance(argv, list) or not argv or argv[0] != BINARY:
            return real(argv, *args, **kwargs)
        assert len(binary.spawns) < len(binary.answers), "a call was made that nothing answers"
        config = Path(kwargs["env"]["CLAUDE_CONFIG_DIR"])
        login = config / LOGIN_FILE
        binary.spawns.append(
            {
                "argv": list(argv),
                **kwargs,
                "login": login.read_text() if login.exists() else None,
                "workdir": config.parent,
            }
        )
        if binary.leaves is not None:
            binary.leaves(config.parent)
        answer = binary.answers[len(binary.spawns) - 1]
        if isinstance(answer, BaseException):
            raise answer
        return subprocess.CompletedProcess(argv, 0, stdout=answer, stderr="")

    monkeypatch.setattr(call, "claude_binary", lambda: BINARY)
    monkeypatch.setattr(
        decompose,
        "binary_version",
        lambda binary=None: reported.pop(0) if len(reported) > 1 else reported[0],
    )
    monkeypatch.setattr(subprocess, "run", ran)
    return binary


def no_canaries(monkeypatch: pytest.MonkeyPatch, *review: str) -> None:
    """Hold the interview to ``review`` as the reviewers' canaries, not the checkout's own."""
    monkeypatch.setattr(cli, "canaries", lambda *_: frozenset(review))


@dataclass
class Held:
    """What one run of the command did."""

    code: int
    said: list[str]
    err: str
    folder: Path
    binary: Binary

    @property
    def lines(self) -> tuple[Line, ...]:
        """The record, read from its file as any reader reads it."""
        return read_record(self.folder / RECORD_NAME)

    @property
    def shown(self) -> str:
        """Everything the person was shown."""
        return "\n".join(self.said)

    @property
    def error(self) -> dict[str, Any]:
        """The last line the command wrote to its error stream, as data."""
        loaded = json.loads(self.err.strip().splitlines()[-1])
        assert isinstance(loaded, dict)
        return loaded

    def files(self) -> list[str]:
        """Every file and link beneath the interview's folder, by its path beneath it."""
        return sorted(
            str(path.relative_to(self.folder))
            for path in self.folder.rglob("*")
            if path.is_symlink() or path.is_file()
        )


def hold(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    typed: list[str],
    *answers: Any,  # noqa: ANN401 - as for the stand-in binary
    out: Path | None = None,
    operator: str = OPERATOR,
    params: Path | None = None,
    auth: str = "api_key",
    environ: dict[str, str] | None = None,
    review_canaries: tuple[str, ...] = (),
    leaves: Callable[[Path], None] | None = None,
    versions: tuple[str, ...] = (VERSION,),
) -> Held:
    """Hold one interview: the person types ``typed``, the binary gives ``answers`` in order."""
    binary = stand_in_binary(monkeypatch, *answers, leaves=leaves, versions=versions)
    no_canaries(monkeypatch, *review_canaries)
    monkeypatch.setattr(call, "AUTH_MODE", auth)
    folder = tmp_path / "interviews" / INTAKE if out is None else out
    if environ is None:
        environ = (
            {"ANTHROPIC_API_KEY": KEY} if auth == "api_key" else {"CLAUDE_CODE_OAUTH_TOKEN": TOKEN}
        )
    said: list[str] = []
    capsys.readouterr()
    code = cli.intake(
        argparse.Namespace(operator=operator, out=folder, params=params),
        environ,
        [line + "\n" for line in typed],
        said.append,
    )
    return Held(code, said, capsys.readouterr().err, folder, binary)


def no_check() -> CanaryCheck:
    return CanaryCheck(held_out=frozenset(), review_material=frozenset())


#: A whole interview: three messages, a question, a draft, a brief, its confirmation, a start.
TYPED = [
    FIRST_MESSAGE,
    SECOND_MESSAGE,
    THIRD_MESSAGE,
    f"/confirm {BRIEF_SHA256}",
    "Please start it.",
    f"/start {BRIEF_SHA256}",
    "/end",
]


def answers() -> list[str]:
    """The streams the binary answers :data:`TYPED`'s four messages with."""
    return [stream(ask()), stream(draft()), stream(propose()), stream(request_start())]
