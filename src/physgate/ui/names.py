"""The file names no screen lists and no route serves, wherever they lie in a run.

A module's ``exports`` folder is listed by any plain name, and a run's own folder holds what
the server and its sessions write. Some names there must never reach a page, not even as a
line that a download then refuses: a session's credential files and the environment file
(the allowlist refuses to open them), the file the server's own address and output are
written to (``ui.out``), and a log of lines, which a session's stream and the run's event log
are. One rule, here, for the screens that list files and the routes that serve them.
"""

from __future__ import annotations

from physgate.ui.paths import SECRET_NAMES

#: Names never listed or served: a session's credential files, the environment file, and the
#: file the server's own address and output are written to.
NEVER_NAMES = frozenset({*SECRET_NAMES, "ui.out"})
#: A log of lines: a session's stream and the run's event log are of this kind.
LINES_LOG = ".jsonl"


def never_shown(name: str) -> bool:
    """Whether a file named ``name`` (its last name alone) is never listed or served."""
    folded = name.casefold()
    return folded in NEVER_NAMES or folded.startswith(".env") or folded.endswith(LINES_LOG)
