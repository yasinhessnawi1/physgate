"""A scripted session behind the guide writer's call: it answers from a list and costs nothing.

It stands where the real call stands and leaves what the real call leaves, a sealed stream in the
call's folder, judged by the real call's own rules. A test that makes more calls than its script
holds fails. No binary and no credential is reachable from here.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from physgate.collaborator.call import STREAM_NAME, Answered, CallSettings, judge
from physgate.orchestrator import decompose
from physgate.orchestrator.trajectory import seal

MODEL = "claude-example-1"
SETTINGS = CallSettings(
    model=MODEL,
    effort="high",
    claude_version="0.0.0",
    max_output_tokens=1000,
    max_retries=0,
    wall_clock_s=600.0,
)


@dataclass
class Clock:
    """Seconds a test moves by hand."""

    now: float = 100.0

    def __call__(self) -> float:
        return self.now


@dataclass(frozen=True)
class Say:
    """One scripted end of a call."""

    answer: object | None = None
    #: What the result object says beside, or in place of, its usual fields.
    result: dict[str, Any] = field(default_factory=dict)
    #: The stream ends with no result: the call was cut off.
    cut_off: bool = False
    #: The call ran out of its own time.
    timed_out: bool = False
    #: The program refuses to begin, writes nothing, and says this on its stderr.
    said: str | None = None
    seconds: float = 10.0
    cost: float | None = 0.25


#: The words of JSON Schema that the writer's own schemas are made of. The binary refuses a call
#: whose schema holds a word it does not know, so a new one is tried on it before it stands here.
KEYWORDS = frozenset(
    {
        "$defs",
        "$ref",
        "additionalProperties",
        "anyOf",
        "const",
        "default",
        "description",
        "enum",
        "exclusiveMaximum",
        "exclusiveMinimum",
        "items",
        "maxItems",
        "maxLength",
        "maximum",
        "minItems",
        "minLength",
        "minimum",
        "oneOf",
        "pattern",
        "prefixItems",
        "properties",
        "required",
        "title",
        "type",
    }
)


def keywords_of(schema: object) -> set[str]:
    """Each keyword of a schema, and no name of a field."""
    if isinstance(schema, list):
        return set().union(*(keywords_of(one) for one in schema))
    if not isinstance(schema, dict):
        return set()
    found = set(schema)
    for word, held in schema.items():
        if word in ("properties", "$defs"):
            found |= set().union(*(keywords_of(one) for one in held.values()))
        elif word not in ("default", "const", "enum", "required"):
            found |= keywords_of(held)
    return found


#: A call the account's usage limit ended.
LIMITED = Say(
    result={
        "is_error": True,
        "terminal_reason": "api_error",
        "api_error_status": 429,
        "result": "You've hit your limit · resets 1:20pm (Europe/Oslo)",
    }
)


def stream_of(say: Say) -> str:
    """The stream such a call writes: one message of 46 tokens, and its result if any."""
    if say.said is not None:
        return ""
    usage = {
        "input_tokens": 12,
        "output_tokens": 34,
        "cache_read_input_tokens": 0,
        "cache_creation_input_tokens": 0,
    }
    message = {
        "id": "m1",
        "model": MODEL,
        "content": [{"type": "text", "text": "answered"}],
        "usage": usage,
    }
    lines: list[dict[str, Any]] = [{"type": "assistant", "message": message}]
    if not say.cut_off and not say.timed_out:
        result = {
            "type": "result",
            "subtype": "success",
            "is_error": False,
            "terminal_reason": "completed",
            "num_turns": 1,
            **say.result,
        }
        if say.answer is not None:
            result["structured_output"] = say.answer
        if say.cost is not None:
            result["total_cost_usd"] = say.cost
        lines.append(result)
    return "".join(json.dumps(line) + "\n" for line in lines)


class ScriptedSession:
    """The calls of one guide, each answered by the next entry of ``script``."""

    def __init__(self, clock: Clock, *script: Say) -> None:
        self.clock = clock
        self.script = list(script)
        self.prompts: list[str] = []
        self.sessions: list[str] = []
        self.wall_clocks: list[float] = []

    def __call__(
        self, prompt: str, *, schema: str, settings: CallSettings, workdir: Path, session_id: str
    ) -> Answered:
        assert len(self.prompts) < len(self.script), "a call was made that nothing answers"
        say = self.script[len(self.prompts)]
        if strange := keywords_of(json.loads(schema)) - KEYWORDS:
            say = Say(said=f"Error: strict mode: unknown keyword: {min(strange)}", seconds=1.3)
        self.prompts.append(prompt)
        self.sessions.append(session_id)
        self.wall_clocks.append(settings.wall_clock_s)
        self.clock.now += say.seconds
        text = stream_of(say)
        workdir.mkdir()
        (workdir / STREAM_NAME).write_text(text)
        result, _, answered = decompose.read_stream(text)
        cause, answer, model, resets = judge(
            result,
            text,
            model=settings.model,
            answered=answered,
            exit_code=0,
            timed_out=say.timed_out,
        )
        return Answered(
            session_id=session_id,
            cause=cause,
            answer=answer,
            model=model,
            claude_version=settings.claude_version,
            stream=seal(text.encode()),
            prompt_sha256=hashlib.sha256(prompt.encode()).hexdigest(),
            resets=resets,
            said=say.said,
        )
