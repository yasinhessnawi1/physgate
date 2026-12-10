"""A rig for the command's tests: ``python -m physgate.concepts`` over the stand-in binary.

The command is run in this process with an environment of the test's own (a dummy key, never the
process's), a parameters file written here, and the stand-in binary of ``concepts_rig``. What the
command measures of the machine is measured for real (the checkout, git) except what needs the
pinned binary on this machine: its file, its version and the OS layer's probe.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from concepts_rig import BRIEF, MODEL, SECRET, SEED, VERSION, Binary, stand_in_binary

import physgate.concepts.settings as settings
from physgate.concepts.cli import main
from physgate.oslayer.probe import Absent

ENVIRON = {"ANTHROPIC_API_KEY": SECRET}


def params_of(roles: tuple[str, ...] = ("control", "firmware"), **changed: Any) -> dict[str, Any]:  # noqa: ANN401
    """A complete parameters file's content naming ``roles``, with ``changed`` replaced."""
    given: dict[str, Any] = {
        "auth": "api_key",
        "account": "seat-1",
        "gate_mode": "on",
        "models": {
            "decomposition": MODEL,
            "roles": dict.fromkeys(roles, MODEL),
            "reviewers": dict.fromkeys(roles, "claude-sonnet-5"),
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
        "held_out_canaries": [],
        "held_out_sha256": [],
        "withheld_whole": [],
        "network": "open",
    }
    given.update(changed)
    return given


@dataclass
class Ran:
    """What one run of the command did."""

    code: int
    out: str
    err: str
    folder: Path
    binary: Binary
    brief: Path
    params: Path

    @property
    def said(self) -> dict[str, Any]:
        """The one line the command printed, as data."""
        loaded = json.loads(self.out)
        assert isinstance(loaded, dict)
        return loaded

    @property
    def error(self) -> dict[str, Any]:
        """The one line the command wrote to its error stream, as data."""
        # Held before it is parsed: a stream with no line, or more than one, is a wrong answer
        # of the command's, said as one, never a parse error of the rig's.
        lines = self.err.splitlines()
        assert len(lines) == 1, f"the error stream holds {len(lines)} lines: {self.err!r}"
        loaded = json.loads(lines[0])
        assert isinstance(loaded, dict)
        return loaded


def measured_here(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Stand in for what only the pinned binary on this machine can be measured for."""
    binary = tmp_path / "claude"
    if not binary.exists():
        binary.write_bytes(b"a stand-in for the binary's bytes\n")
    monkeypatch.setattr(settings, "claude_binary", lambda: str(binary))
    monkeypatch.setattr(settings, "binary_version", lambda found=None: VERSION)
    monkeypatch.setattr(
        settings, "judge_here", lambda **_: Absent(reason="no layer is probed in a unit row")
    )


def run_command(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    *streams: str,
    params: dict[str, Any] | None = None,
    brief: Path | None = None,
    count: int | None = None,
    out: Path | None = None,
    environ: dict[str, str] | None = None,
) -> Ran:
    """Run ``propose`` once: the binary answers with ``streams``, in order."""
    binary = stand_in_binary(monkeypatch, *streams)
    measured_here(monkeypatch, tmp_path)
    params_file = tmp_path / "params.json"
    params_file.write_text(json.dumps(params_of() if params is None else params))
    if brief is None:
        brief = tmp_path / "brief.md"
        brief.write_text(BRIEF)
    folder = tmp_path / "sets" / "set-a" if out is None else out
    capsys.readouterr()
    code = main(
        [
            "propose",
            str(brief),
            "--params",
            str(params_file),
            "-n",
            str(len(streams) if count is None else count),
            "--seed",
            str(SEED),
            "--out",
            str(folder),
        ],
        ENVIRON if environ is None else environ,
    )
    captured = capsys.readouterr()
    return Ran(code, captured.out, captured.err, folder, binary, brief, params_file)
