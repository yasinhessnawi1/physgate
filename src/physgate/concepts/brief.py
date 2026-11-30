"""Which brief a set may be made for: never one that belongs to a tier store or a held-out set.

A set's folder holds no run configuration, so the exposure register, which finds a run by that
record and marks the tier version its brief came from, never finds a set. A brief of a tier
would therefore be shown to a model with nothing recording that it was. So such a brief is
refused before a byte of it is read, by its path alone, as spelt and as resolved:

- it reaches a root the parameters name as held out or withheld whole, by the test the file-tool
  hook and the operator UI refuse by (:func:`physgate.hooks.paths.reaches`, ARCH-141);
- a part of it is named as an evaluation corpus is, as the operator UI refuses one;
- a part of it is named as only a tier store names its folders: a version (a sha256 in
  lowercase hex), a version being written, a protected tier, the root a store withholds from
  every run, or a record of a session's work out of a role's root.

The last rule is by name and refuses too much on purpose: a brief that merely lies under a folder
so named is refused, and is copied elsewhere to be used. The names are held equal to the tier
store's own by a test, not imported: nothing here reads a store or knows its layout beyond them.

**The limits, stated.** This is a partial restatement of what a tier store knows of itself, by
names alone. A store's work root, where a blind check works with a copy of held-out tasks, has a
name any folder may have and is not known here unless a part above or below it is one of the
names above, or the parameters name it as withheld. A store's run roots are known only where the
parameters name them. A tier's brief copied out of its store under another name is not known by
its path, and a file with a second name on disk is judged by the name it is given.
"""

from __future__ import annotations

import os
import re
from collections.abc import Sequence
from pathlib import Path

from physgate.hooks.paths import reaches
from physgate.ui.paths import CORPUS_DIR

#: How a tier store names a version's folder: a sha256 in lowercase hex.
VERSION_NAME = re.compile(r"^[0-9a-f]{64}$")
#: The folders only a tier store has: its two protected tiers, and the root it withholds from
#: every run (its pool and its sessions' streams). Compared in any case, with ``-`` read as ``_``.
STORE_NAMES = frozenset({"validation", "held_out", "withheld"})
#: How a store names a version it is still writing, and a record of work out of a role's root.
TEMPORARY_PREFIX = ".version_"
WORKING_SUFFIX = ".working"


def _parts(path: str) -> list[str]:
    return [part.casefold().replace("-", "_") for part in Path(path).parts]


def _named_refusal(path: str) -> str | None:
    for part in _parts(path):
        if part == CORPUS_DIR:
            return "the brief lies inside an evaluation corpus"
        if part in STORE_NAMES or VERSION_NAME.fullmatch(part) is not None:
            return "the brief lies in a folder named as a tier store's or a held-out set's is"
        if part.startswith(TEMPORARY_PREFIX) or part.endswith(WORKING_SUFFIX):
            return "the brief lies in a folder named as a tier store's work in progress is"
    return None


def brief_refusal(brief: Path, roots: Sequence[str]) -> str | None:
    """Why a set may not be made for the brief at ``brief``, or ``None``; nothing of it is read.

    ``roots`` are the roots the parameters name as held out and as withheld whole. The path is
    judged as given (made absolute) and as it resolves, links followed, so a link into a tier
    is the tier.
    """
    spelt = os.path.abspath(brief)
    real = os.path.realpath(spelt)
    for path in (spelt, real):
        for root in roots:
            if reaches(path, root):
                return "the brief reaches a root the parameters name as held out or withheld"
        named = _named_refusal(path)
        if named is not None:
            return named
    return None
