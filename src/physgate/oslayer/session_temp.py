"""Where each session's own temporary directory is made: directly beneath one parent of them all.

Claude Code keeps a session's temporary files, its background commands' output among them, in the
directory ``CLAUDE_CODE_TMPDIR`` names. Every session runs as the same user, so a directory's mode
keeps no session from another's: the parent of them all is refused to every session's every read
and write, on every layer, and only the session's own child beneath it is opened again.

The parent is ``/var/tmp/pgs-<uid>``, one for each user of the machine, so two accounts run
sessions at once and neither makes, uses or removes the other's. It lies outside every place the
OS layer makes writable (``/tmp`` and the per-user temporary directory are), so a sibling made
after a session started is still denied to that session's commands. A child's name is as many
hexadecimal digits as keep its resolved spelling within :data:`OS_LAYER_TEMP_LIMIT` (on macOS
``/private/var/tmp/pgs-501/<7>``, 32 characters), at most 10, so Claude Code takes it.

Another user's parent is refused to every session too, where it is there as the session is
installed (:func:`~physgate.oslayer.harness_temp.every_users_parents`).

``/var/tmp/pgs`` itself is the parent as it was named before each user had one. It is never made,
used or removed here; where it is left it is refused to every session as the harness's own
temporary places are (:func:`~physgate.oslayer.harness_temp.earlier_parents`).
"""

from __future__ import annotations

import contextlib
import os
import secrets
import stat
from pathlib import Path

#: Where every user's parent of its sessions' own temporary directories is named from: the
#: parent is this, a hyphen and the user's numeric id. Alone, the parent as it was named before.
SESSION_TEMPS = "/var/tmp/pgs"

#: The longest temporary directory Claude Code takes for a sandboxed session. A longer
#: one is silently replaced by the per-user default, shared by every session of the
#: user (measured on 2.1.301: 32 characters taken, 34 and more replaced). Held for every
#: session's own temporary directory, with the OS layer or without it.
OS_LAYER_TEMP_LIMIT = 32
#: The fewest and the most hexadecimal digits a session's own directory is named with. Fewer
#: than the most are used only where the parent's resolved spelling leaves no more room.
CHILD_DIGITS = (4, 10)
#: How many names are tried before a child is not made: a name already there is never reused.
CHILD_TRIES = 64


def session_temps_root() -> str:
    """The parent of every session's own temporary directory of this user on this machine."""
    return f"{SESSION_TEMPS}-{os.getuid()}"


def _child_digits(root: Path) -> int:
    """How many hexadecimal digits name a child of ``root``, as it really is, within the limit."""
    room = OS_LAYER_TEMP_LIMIT - len(os.path.realpath(root)) - 1
    least, most = CHILD_DIGITS
    return max(least, min(most, room))


def make_session_temp(parent: str | None = None) -> Path:
    """Make a new session's own temporary directory, directly beneath the parent of them all.

    Given where it really is (``/private/var/tmp/pgs-<uid>/<name>`` on macOS, where ``/var`` is
    a link): the session's ``TMPDIR`` names it so, and a tool that writes a path relative to the
    place it resolves (KiCad's netlist does) writes the same path whether it is told the name or
    finds it. A name already there is never taken: another is drawn.

    Raises:
        OSError: the parent cannot be made, or it is a link, not a directory, not this user's,
            or open to another user; or the child cannot be made.
    """
    root = Path(parent or session_temps_root())
    with contextlib.suppress(FileExistsError):
        root.mkdir(mode=0o700)
    st = os.lstat(root)
    if not stat.S_ISDIR(st.st_mode) or st.st_uid != os.getuid() or st.st_mode & 0o077:
        msg = f"{root} is not a directory of this user's alone, so no session's directory is made"
        raise OSError(msg)
    digits = _child_digits(root)
    for _ in range(CHILD_TRIES):
        child = root / secrets.token_hex((digits + 1) // 2)[:digits]
        try:
            child.mkdir(mode=0o700)
        except FileExistsError:
            continue
        return Path(os.path.realpath(child))
    msg = f"no name of {digits} digits beneath {root} was free, so no session's directory is made"
    raise OSError(msg)
