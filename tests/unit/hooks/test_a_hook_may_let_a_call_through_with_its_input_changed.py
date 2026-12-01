"""A hook may let a tool call through with its input changed, and only one hook may.

The binary runs a tool on the ``updatedInput`` a ``PreToolUse`` hook allows it with. So an
allow may carry the whole input as the hook lets it through, written the way the binary reads
it. A refusal by any hook beats it, as every refusal beats every allow. Two hooks that each
changed the input saw only the input they were asked about, never what the other let through,
so the call as it would run was judged by neither: that is refused. An allow with no change is
written as it always was.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from hook_helpers import event, write_config

from physgate.hooks import runtime
from physgate.hooks.config import HookInput
from physgate.hooks.runtime import ALLOW, Decision, HookSpec, dispatch, emit, refuse


def _changing(name: str, value: str) -> HookSpec:
    def handler(hook_input: object, config: object) -> Decision:
        return Decision(allow=True, updated_input={"query": "q", name: value})

    return HookSpec(name, {"PreToolUse": handler})


def _fixed(name: str, decision: Decision) -> HookSpec:
    return HookSpec(name, {"PreToolUse": lambda hook_input, config: decision})


def _input() -> HookInput:
    return HookInput.model_validate(event(tool_name="WebSearch", tool_input={"query": "q"}))


def test_an_allow_with_a_changed_input_is_written_as_the_binary_reads_it(
    capsys: pytest.CaptureFixture[str],
) -> None:
    status = emit("PreToolUse", Decision(allow=True, updated_input={"query": "q", "n": [1]}))
    assert status == 0
    assert json.loads(capsys.readouterr().out) == {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "allow",
            "updatedInput": {"query": "q", "n": [1]},
        }
    }


def test_an_allow_without_a_change_is_written_as_it_always_was(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert emit("PreToolUse", ALLOW) == 0
    assert capsys.readouterr().out == ""


def test_a_changed_input_is_never_written_after_the_tool_ran(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert emit("PostToolUse", Decision(allow=True, updated_input={"query": "q"})) == 0
    assert capsys.readouterr().out == ""


def test_one_hook_s_changed_input_is_what_the_dispatch_lets_through(tmp_path: Path) -> None:
    _, _, config = write_config(tmp_path)
    specs = [_fixed("first", ALLOW), _changing("web", "x"), _fixed("last", ALLOW)]
    said = dispatch(specs, _input(), config)
    assert said == Decision(allow=True, updated_input={"query": "q", "web": "x"})


def test_a_refusal_by_any_hook_beats_a_changed_input(tmp_path: Path) -> None:
    _, _, config = write_config(tmp_path)
    for specs in (
        [_changing("web", "x"), _fixed("paths", refuse("no"))],
        [_fixed("paths", refuse("no")), _changing("web", "x")],
    ):
        said = dispatch(specs, _input(), config)
        assert said == refuse("no")


def test_two_hooks_that_each_changed_the_input_are_refused_together(tmp_path: Path) -> None:
    _, _, config = write_config(tmp_path)
    said = dispatch([_changing("a", "1"), _changing("b", "2")], _input(), config)
    assert said == refuse(runtime.TWO_UPDATES)
    log = (Path(config.state_dir) / "hooks.log.jsonl").read_text().splitlines()
    assert json.loads(log[-1])["hook"] == "runtime"


def test_a_decision_s_equality_and_hash_hold_its_changed_input() -> None:
    one = Decision(allow=True, updated_input={"query": "q"})
    assert one == Decision(allow=True, updated_input={"query": "q"})
    assert one != Decision(allow=True, updated_input={"query": "r"})
    assert one != ALLOW
    assert hash(one) == hash(Decision(allow=True, updated_input={"query": "q"}))
    assert "updated_input" in repr(one) and "updated_input" not in repr(ALLOW)
