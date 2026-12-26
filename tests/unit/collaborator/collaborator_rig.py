"""A rig for the collaborator's tests: the real command and the real call over a stand-in binary.

Nothing here stands in for the command, the call, the record or a check. Only the binary is
replaced, at the place the call spawns it (``run_to_end``), by one that records what it was
given, looks at what lay in its configuration directory when it was spawned, and answers with a
stream written here. No model is called and no credential is read: every secret is a dummy.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

import pytest

import physgate.concepts.settings as settings
import physgate.orchestrator.decompose as decompose
from physgate.collaborator import call, cli
from physgate.collaborator.record import RECORD_NAME, Line, read_record
from physgate.orchestrator.canaries import CanaryCheck
from physgate.orchestrator.credentials import LOGIN_FILE
from physgate.oslayer.probe import Absent

BINARY = "/nonexistent/claude"
#: A pin the stand-in reports; the call only holds the binary to the version the interview saw.
VERSION = "2.1.322"
MODEL = call.MODEL
KEY = "sk-ant-test-dummy-not-a-credential"
TOKEN = "sk-ant-oat01-test-dummy-not-a-token"
OPERATOR = "Ada Lovelace"
INTAKE = "lamp-1"
#: The held-out canary the default parameters file names.
HELD_OUT_CANARY = "0123456789abcdef0123456789abcdef"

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

    def ran(
        argv: list[str],
        *,
        prompt: str,
        timeout: float,
        **kwargs: Any,  # noqa: ANN401 - paths
    ) -> tuple[str, int | None, bool]:
        assert argv[0] == BINARY
        assert len(binary.spawns) < len(binary.answers), "a call was made that nothing answers"
        config = Path(kwargs["env"]["CLAUDE_CONFIG_DIR"])
        assert kwargs["login_dir"] == config
        login = config / LOGIN_FILE
        binary.spawns.append(
            {
                "argv": list(argv),
                "input": prompt,
                "timeout": timeout,
                **kwargs,
                "login": login.read_text() if login.exists() else None,
                "workdir": config.parent,
            }
        )
        if binary.leaves is not None:
            binary.leaves(config.parent)
        answer = binary.answers[len(binary.spawns) - 1]
        if isinstance(answer, subprocess.TimeoutExpired):
            return (answer.output or b"").decode(), None, True
        if isinstance(answer, BaseException):
            raise answer
        return answer, 0, False

    monkeypatch.setattr(call, "claude_binary", lambda: BINARY)
    monkeypatch.setattr(
        decompose,
        "binary_version",
        lambda binary=None: reported.pop(0) if len(reported) > 1 else reported[0],
    )
    monkeypatch.setattr(call, "run_to_end", ran)
    return binary


def beside(tmp_path: Path) -> Path:
    """A folder of the row's own beside ``tmp_path``: what the rig writes that is no interview's.

    The parameters file, the stand-in for the binary's bytes and the list of interviews'
    folders lie here, so a row that holds ``tmp_path`` byte for byte sees only the interview.
    """
    rig = tmp_path.with_name(tmp_path.name + "-rig")
    rig.mkdir(exist_ok=True)
    return rig


def params_of(**changed: Any) -> dict[str, Any]:  # noqa: ANN401 - a parameters file's values
    """A complete run's parameters file's content, naming one held-out canary, with ``changed``."""
    given: dict[str, Any] = {
        "auth": "api_key",
        "account": "seat-1",
        "gate_mode": "on",
        "models": {
            "decomposition": MODEL,
            "roles": {"control": MODEL},
            "reviewers": {"control": "claude-sonnet-5"},
        },
        "bounds": {
            "binary_max_retries": 0,
            "session_wall_clock_s": 1800.0,
            "session_max_turns": 150,
            "infra_retry_delays_s": [60.0, 300.0],
        },
        "token_ceiling": 2000000,
        "reportable": False,
        "effort": "high",
        "max_output_tokens": 64000,
        "thinking_display": "summarized",
        "role_python": None,
        "tool_environment": None,
        "escalation_backend": "rules",
        "queue_decisions": "record",
        "os_layer_absent": "refuse",
        "reviewers": "paired",
        "skills": "on",
        "hooks": "on",
        "ablation": False,
        "design_review": "off",
        "parts_on_hand": "off",
        "review_compaction": "off",
        "assumptions": "off",
        "held_out": [],
        "held_out_canaries": [HELD_OUT_CANARY],
        "held_out_sha256": [],
        "withheld_whole": [],
        "network": "open",
    }
    given.update(changed)
    return given


def params_file(tmp_path: Path, **changed: Any) -> Path:  # noqa: ANN401 - as for params_of
    """A parameters file beside ``tmp_path`` (:func:`beside`) holding :func:`params_of`."""
    path = beside(tmp_path) / "params.json"
    path.write_text(json.dumps(params_of(**changed)))
    return path


def measured_here(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Stand in for what only the pinned binary on this machine can be measured for.

    The configuration is built as a run's is (the checkout and git are measured for real); the
    binary's bytes, its version and the OS layer's probe are stood in for, as a set of concept
    alternatives' rows stand in for them.
    """
    binary = beside(tmp_path) / "claude"
    if not binary.exists():
        binary.write_bytes(b"a stand-in for the binary's bytes\n")
    monkeypatch.setattr(settings, "claude_binary", lambda: str(binary))
    monkeypatch.setattr(settings, "binary_version", lambda found=None: VERSION)
    monkeypatch.setattr(
        settings, "judge_here", lambda **_: Absent(reason="no layer is probed in a unit row")
    )


def own_list(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    """Keep the list of interviews' folders beside the row's folder, never in the account's."""
    listed = beside(tmp_path) / "state" / cli.INTAKES_NAME
    monkeypatch.setattr(cli, "intakes_list", lambda: listed)
    return listed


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
    typed: Iterable[str],
    *answers: Any,  # noqa: ANN401 - as for the stand-in binary
    out: Path | None = None,
    operator: str = OPERATOR,
    params: Path | None | Literal["written"] = "written",
    auth: str = "api_key",
    environ: dict[str, str] | None = None,
    review_canaries: tuple[str, ...] = (),
    leaves: Callable[[Path], None] | None = None,
    versions: tuple[str, ...] = (VERSION,),
    columns: int = 80,
    nothing_held_out: bool = False,
    read_back: bool = False,
) -> Held:
    """Hold one interview: the person types ``typed``, the binary gives ``answers`` in order.

    ``params`` is the parameters file named with ``--params``: by default a complete one beside
    the row's folder (:func:`params_file`); ``None`` names none. ``columns`` is the terminal's
    width.
    """
    binary = stand_in_binary(monkeypatch, *answers, leaves=leaves, versions=versions)
    no_canaries(monkeypatch, *review_canaries)
    measured_here(monkeypatch, tmp_path)
    own_list(monkeypatch, tmp_path)
    monkeypatch.setattr(cli, "terminal_columns", lambda: columns)
    if params == "written":
        params = params_file(tmp_path)
    monkeypatch.setattr(call, "AUTH_MODE", auth)
    folder = tmp_path / "interviews" / INTAKE if out is None else out
    if environ is None:
        environ = (
            {"ANTHROPIC_API_KEY": KEY} if auth == "api_key" else {"CLAUDE_CODE_OAUTH_TOKEN": TOKEN}
        )
    said: list[str] = []
    capsys.readouterr()
    code = cli.intake(
        argparse.Namespace(
            operator=operator,
            out=folder,
            params=params,
            nothing_held_out=nothing_held_out,
            read_back=read_back,
        ),
        environ,
        # Read as the person types, one line at a time: a row may change the world between two.
        (line + "\n" for line in typed),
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
