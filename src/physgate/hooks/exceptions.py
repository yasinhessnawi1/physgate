"""Domain exceptions raised by the hook layer.

A hook that raises does not let the tool call through: the dispatcher turns every
exception into a refusal, because Claude Code treats any hook outcome other than
an explicit refusal as permission to run the tool. These exist so a refusal
caused by an error can say what went wrong in words an agent can act on.
"""

from __future__ import annotations


class HookError(Exception):
    """Base for every error this package raises.

    Its message is the only exception text a refusal carries (``runtime.failure``), so it is
    written to name no path of the protected material: such a path goes in ``context``, which
    no refusal writes.
    """

    def __init__(self, message: str, **context: str) -> None:
        """Store ``context`` alongside the message."""
        super().__init__(message)
        self.context: dict[str, str] = dict(context)


class SessionConfigMismatchError(HookError):
    """The session configuration is not the file the spawner wrote.

    The hook command line carries the digest of the configuration it was
    generated with, and the settings file holding that command line is not
    re-read during a session. A configuration whose bytes no longer match was
    changed after the spawn, by something inside the session or beside it.
    """


class PlaceApartError(HookError, ValueError):
    """The place apart for the sentinel's records, or a part kept there, is not as it was made.

    A ``ValueError`` as well, as the sentinel raised before. The message names the place by what
    it is, never by its path: the caller that made the place knows where it is.
    """


class RecordFormError(HookError, ValueError):
    """The sentinel's record says it was made in a way this code does not know, or says it badly.

    A record that says nothing of how it was made is an older one, and is read as one. One that
    says something else is never taken for it: the call is refused, and nothing is put back.
    """


class LabelKeyError(HookError, ValueError):
    """What is at the key's name in the place apart is not a key the sentinel can use.

    A link, no regular file, not this user's alone with one name, or not the key's 64 hex
    digits. A person removes it; the next label made then makes a new key.
    """


class UndecidableError(HookError):
    """A hook could not reach a decision, so the call is refused.

    Raised for input a check cannot interpret: a shell command it cannot
    tokenise, a record it cannot parse. Guessing would be failing open.
    """
