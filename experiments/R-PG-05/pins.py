"""R-PG-05: the pins every script of the experiment shares, each the frozen criteria's value.

Nothing here reads a verdict, a sheet or a corpus. Every value is ``CRITERIA.md``'s, cited by its
section, or a path in this checkout. A fact filled after the freeze ("Proof filled", "Sheets
filled", ...) is never typed here.

The module is named ``pins`` and not ``common``: R-PG-03's scripts, which this experiment loads by
path, import their own ``common``, and the two must never share a name.

**One definition each.** Every script of the experiment takes its shared values and helpers from
here, except the two that R1 admits by their own sha256 (``gate_pass.py`` and ``tally5.py``): they
import nothing of this directory but each other, so that no file outside the admitted pair can
change what they compute. The values they hold too (``G``, the converter's blob, the five systems)
are taken here *from them*, never the reverse.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import importlib.util
import re
import subprocess
import sys
from pathlib import Path
from types import ModuleType

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
SRC = REPO / "src"
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import gate_pass  # noqa: E402 - the admitted pair holds G, the converter's blob and the systems
import tally5  # noqa: E402

# ---- the gate at G (§3.1) ----

#: ``G``, the gate under test: the freeze commit's parent.
G = gate_pass.G
CONVERTER = "scripts/parts_sheet_sources.py"
CONVERTER_BLOB = gate_pass.BLOBS[CONVERTER]

# ---- the sheets (§2.4) ----

#: The order of authoring (§2.6 rule 1).
ORDER = gate_pass.SYSTEMS
NEW_SYSTEMS = ORDER[1:]
#: R-PG-02's authors' table and its ``sources.json`` (the one ``rb``'s call keeps values from).
R_PG_02_TABLE = "experiments/R-PG-02/fresh-authoring/briefs/parts_sheet.md"
R_PG_02_TABLE_SHA256 = "29f9568ce8465112ef0b0b164f05f3ba76f9702e3ccbc7a1dea96fbc3d057b3f"
R_PG_02_SOURCES = "experiments/R-PG-02/fresh-authoring/records/preB-1/sources.json"
R_PG_02_SOURCES_SHA256 = "bc1e5ec15c6f1df823f5a39207b0656b6a2b388eca4d3414db007b4d7999ca91"
#: ``rb``'s edited table, and what the fixed call writes from it (§2.4).
RB_EDITED_SHA256 = "0573ef044ebdcee9ff184eec2789e1a10b31fef6f32947735f9005ea8b0daedc"
RB_SOURCES_SHA256 = "2efbb6a8ab889ceac54d8ebdba15c8530274d8524c9eaf6181d22abf5ccbef90"
RB_SOURCES_BYTES = 40095
RB_DROP_LINE_SHA256 = "4c7844dc7a445b5e8628c27a5ae14b526275b2d45270d0e4ff571fb4e1dd7a8c"
#: The minimums (§2.4).
MIN_ROWS_WITH_A_NUMBER = 60
MIN_ROLES = 5
MIN_ALTERNATIVES = 2
TABLE_NAME = "parts_sheet.md"
SHEET_NAME = "sources.json"

# ---- the authoring (§2.3, §3.4) ----

AUTHOR_MODEL = "claude-opus-5-5"
BINARY_VERSION = "2.1.301"
#: The pinned binary: Claude Code 2.1.301, the macOS build (§3.4). The only build admitted.
BINARY_SHA256 = "1f04c69e1c24e4d0a716a863af0aad8fc64d49a499334c29701f073700276b99"
#: R-PG-02's sandbox guard, byte for byte (§2.3).
GUARD_SHA256 = "5f3616f8cdb16577c8b9b4d498538db39bd4b48bab3ec45f2b4fea283e2067cf"
MAX_TURNS = 150
TURN_TIMEOUT_S = 6 * 3600
TOKEN_VARIABLE = "CLAUDE_CODE_OAUTH_TOKEN"
#: The launch and resume messages, byte for byte (Appendix B).
LAUNCH_SHA256 = "8b3c9d633bb6f8c938fccce88927b530707777aaf639caefb22998b9105ece66"
RESUME_SHA256 = "cef9effd9c2c88b80ceb0b8dc172321f522d5f2a8ea2d9063b8f569523c714fc"
#: A facts message's file name begins so (``commands.md`` §0): the tally counts them as fact rounds.
FACTS_PREFIX = tally5.FACTS_PREFIX
#: The facts template's middle line (Appendix B), replaced by one line per fact.
PLACEHOLDER = "`<one line per fact: the check, the node, the quantity, the message>`"
#: A revision's id as a whole word: a path holding one fails every packet's blindness check.
REVISION_ID = re.compile(r"(?<![A-Za-z0-9])a[0-9]{2}(?![A-Za-z0-9])")

# ---- the clock (§2.6) ----

UTC = dt.UTC
#: ``E1``: the latest end of ``W1`` (rule 3).
E1 = dt.datetime(2026, 12, 9, 17, 0, tzinfo=UTC)
#: Rule 9's void moment: ``E1`` less 15 hours.
VOID_MOMENT = dt.datetime(2026, 12, 9, 2, 0, tzinfo=UTC)
#: ``W2``'s close, and the last moment its opening may be read (rule 7).
W2_CLOSE = dt.datetime(2026, 12, 14, 18, 0, tzinfo=UTC)
#: Rule 5: a pair other than ``rb`` is launched only with at least this much of its window left.
LATEST_LAUNCH = dt.timedelta(hours=5)
#: Rule 9: ``W1`` is void if the first allowed launch leaves fewer than this before ``E1``.
VOID_HOURS = dt.timedelta(hours=15)


class RefusedError(Exception):
    """A fact is not the one the criteria state; nothing is written."""


def sha256_bytes(data: bytes) -> str:
    """The sha256 of ``data``, in hex."""
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    """The sha256 of the file at ``path``, read in blocks."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def git_blob(path: Path) -> str:
    """The git blob id of the file at ``path`` as it is now (``git hash-object``)."""
    done = subprocess.run(
        ["git", "hash-object", "--no-filters", str(path)],
        cwd=REPO,
        capture_output=True,
        text=True,
        check=False,
    )
    if done.returncode != 0:
        raise RefusedError("git hash-object failed")
    return done.stdout.strip()


def utc_text(at: dt.datetime) -> str:
    """``at`` as an ISO 8601 UTC time to the second, ``Z``-suffixed."""
    return at.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_utc(text: str) -> dt.datetime:
    """An ISO 8601 time with its zone, as an aware UTC time; a time with no zone is refused."""
    at = dt.datetime.fromisoformat(text.replace("Z", "+00:00"))
    if at.tzinfo is None:
        raise RefusedError("a recorded time has no zone")
    return at.astimezone(UTC)


def now_utc() -> dt.datetime:
    """The clock, in UTC."""
    return dt.datetime.now(UTC)


def telltale_path(path: Path) -> bool:
    """Whether ``path``, resolved, holds a telltale word or a revision's id.

    A packet's paths are held to the telltale words and to each item's id by the blindness check,
    so a session's or a check's directory on such a path would fail every packet, and those facts
    would go back to the writer. ``physgate`` is a telltale word, so every place inside the
    checkout is one.
    """
    use_checkout_src()
    from physgate.evaluation.inject.corpus import telltales

    text = str(Path(path).resolve())
    return bool(telltales(text) or REVISION_ID.search(text))


def use_checkout_src() -> None:
    """Import ``physgate`` from this checkout, never from another install."""
    if str(SRC) not in sys.path:
        sys.path.insert(0, str(SRC))
    import physgate

    if not Path(physgate.__file__).resolve().is_relative_to(SRC):
        raise RefusedError("physgate was not imported from this checkout")


def load_by_path(alias: str, path: Path) -> ModuleType:
    """A frozen module of another experiment, loaded under ``alias``, never under its own name.

    The frozen scripts put their own directory first on ``sys.path`` when imported; that entry is
    taken out again, so a later import of this experiment's own modules is never shadowed.
    """
    if alias in sys.modules:
        return sys.modules[alias]
    before = list(sys.path)
    spec = importlib.util.spec_from_file_location(alias, path)
    if spec is None or spec.loader is None:
        raise RefusedError(f"{path.name} cannot be loaded")
    module = importlib.util.module_from_spec(spec)
    sys.modules[alias] = module
    try:
        spec.loader.exec_module(module)
    finally:
        sys.path[:] = before
    return module
