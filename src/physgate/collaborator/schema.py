"""The schema the binary holds the model's answer to: the action list's own, and nothing else.

Made from the forms of :mod:`.actions`, so the schema the model answers under and the check the
harness makes afterwards cannot name different actions. The binary refuses, inside the call, an
answer that breaks the schema; the harness's own reading (:func:`.actions.parse`) stays the last
word, and is made whatever the binary let through.

The answer is the one property of the submission: a schema whose top level chooses between
forms is refused by the API, so the choice sits one level down.
"""

from __future__ import annotations

import hashlib
import json

from physgate.collaborator.actions import Answer

#: Root-level keys that name the schema rather than shape the answer: left in, they invite
#: the model to wrap its answer in a key of that name.
_ROOT_NAMING = ("title", "description", "$id", "$comment")


def answer_schema() -> str:
    """The JSON schema of one answer, unnamed at its root, in one canonical spelling."""
    schema = {k: v for k, v in Answer.model_json_schema().items() if k not in _ROOT_NAMING}
    return json.dumps(schema, sort_keys=True, separators=(",", ":"))


def schema_sha256() -> str:
    """The sha256 of :func:`answer_schema`, recorded when an interview opens."""
    return hashlib.sha256(answer_schema().encode("utf-8")).hexdigest()
