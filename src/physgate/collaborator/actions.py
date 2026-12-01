"""What the model may answer with: a closed list of actions, each a checked form and no more.

The model is given no tool. Each call ends with one structured answer, and that answer is one
of the actions listed here. The harness reads it, checks it and carries out what it asks, or
refuses it; the model carries out nothing. An action is therefore only a request in a fixed
form, and the list is the whole of what the model can ask for.

- ``ask``: a question to the person.
- ``draft``: one section of a brief, shown to the person; nothing is written.
- ``propose_brief``: a whole brief. It is checked and, if it holds, kept as a proposal the
  person may confirm by its sha256.
- ``request_start``: the model asks that a run be started on the brief the person confirmed,
  named by its sha256. The person decides, and supplies everything a run is started with.

Every form forbids a field it does not name, so an answer cannot carry a seed, a parameters
file, a target, a gate mode, a model or a run folder (:data:`NEVER_CHOSEN`): there is nowhere
to put one. Every string is bounded and held to the characters a person can see
(:func:`~physgate.briefs.check.refused_character`).

A refusal (:class:`AnswerRefusedError`) says which field failed and how, never the field's
content: the reason is shown to the person and sent back to the model, and neither should be
made to carry text that was refused for what it holds.
"""

from __future__ import annotations

import json
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError

from physgate.briefs.check import MAX_BRIEF_BYTES, refused_character
from physgate.collaborator.record import MAX_QUOTES, Quote

#: Everything the model may ask for. The list is the owner's to change.
ALLOWED_ACTIONS = ("ask", "draft", "propose_brief", "request_start")
#: What a run is started with and the model never chooses: each is the person's to give, and no
#: action has a field for one. The list is the owner's to change; the instructions sent with
#: every call state it, and a row holds every action's form to it.
NEVER_CHOSEN = ("seed", "params", "target", "gate_mode", "models", "run_dir")
#: The sections of a brief a draft may be of.
SECTIONS = ("title", "context", "acceptance_criteria")
#: The fewest quotes of the person an answer that quotes must carry.
MIN_QUOTES = 1
#: The longest question and the longest draft, in characters.
MAX_QUESTION = 2_000
MAX_DRAFT = 20_000

_Digest = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
_Quotes = Annotated[tuple[Quote, ...], Field(min_length=MIN_QUOTES, max_length=MAX_QUOTES)]


class AnswerRefusedError(Exception):
    """The model's answer is not one of the allowed actions in its form; nothing is done."""


class _Form(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)


class Ask(_Form):
    """A question to the person."""

    action: Literal["ask"]
    question: str = Field(min_length=1, max_length=MAX_QUESTION)


class Draft(_Form):
    """One section of a brief, with the person's words it rests on."""

    action: Literal["draft"]
    section: Literal["title", "context", "acceptance_criteria"]
    text: str = Field(min_length=1, max_length=MAX_DRAFT)
    quotes: _Quotes


class ProposeBrief(_Form):
    """A whole brief, with the person's words it rests on."""

    action: Literal["propose_brief"]
    markdown: str = Field(min_length=1, max_length=MAX_BRIEF_BYTES)
    quotes: _Quotes


class RequestStart(_Form):
    """A request that a run be started on the confirmed brief with this sha256."""

    action: Literal["request_start"]
    brief_sha256: _Digest


Action = Ask | Draft | ProposeBrief | RequestStart


class Answer(_Form):
    """The one property an answer has: its action. A schema's rules cannot sit at its top."""

    answer: Action


#: The names a refusal may show: the forms' own. Any other part of an answer is the model's text.
_OWN_NAMES = frozenset(
    name
    for form in (Answer, Ask, Draft, ProposeBrief, RequestStart, Quote)
    for name in (form.__name__, *form.model_fields)
)


def _shown(part: object) -> str:
    """One step of the way to a refused field, as a refusal may show it."""
    if isinstance(part, int):
        return str(part)
    return str(part) if part in _OWN_NAMES else "a field no action has"


def _strings(value: Any) -> list[str]:  # noqa: ANN401 - a validated form's own values
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [text for one in value.values() for text in _strings(one)]
    if isinstance(value, (list, tuple)):
        return [text for one in value for text in _strings(one)]
    return []


def parse(answer: object) -> Action:
    """The action ``answer`` is, if it is exactly one of the allowed forms.

    ``answer`` is the structured answer as the call's stream gave it: an untyped boundary.

    Raises:
        AnswerRefusedError: it is no object, names no allowed action, lacks or adds a field,
            breaks a bound, or holds a character that is refused.
    """
    try:
        # Read as JSON, as the stream gave it: no value is taken for another type's.
        read = Answer.model_validate_json(json.dumps(answer)).answer
    except (TypeError, ValueError, RecursionError) as exc:
        if not isinstance(exc, ValidationError):
            msg = "the answer is not one of the allowed actions in its form (not JSON)"
            raise AnswerRefusedError(msg) from None
        problems = exc.errors()
        first = problems[0] if problems else None
        where = ".".join(_shown(part) for part in first["loc"]) if first else "answer"
        kind = first["type"] if first else "invalid"
        msg = f"the answer is not one of the allowed actions in its form ({where}: {kind})"
        raise AnswerRefusedError(msg) from None
    for text in _strings(read.model_dump()):
        refused = refused_character(text)
        if refused is not None:
            msg = f"the answer holds a character that is refused: {refused}"
            raise AnswerRefusedError(msg)
    return read
