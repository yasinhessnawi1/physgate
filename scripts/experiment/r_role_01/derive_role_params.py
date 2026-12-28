"""R-ROLE-01's parameter file, made inside the round account from a committed, sanitised base.

Named ``derive_role_params.py``, not ``derive_params.py`` as the criteria's draft names it:
R-ABL-01's script of that name lies in ``scripts/experiment/r_abl_01/``, and two modules of one
name cannot both be imported or type-checked in one run of the repository's checks.

The harness arm's parameters name places only the round account has (its store's protected
places, its tool environment, its run roots) and the canaries of the version it runs on, so the
file the experiment pins can be made only there, and is never committed. What is committed is
the base: the launch parameters of the reference brief's whole design run, with every local path
and id replaced by a named placeholder, ``<NAME>``, anywhere in a string. This script makes the
pinned file from it, in four steps, each a fixed rule:

0. **The base is the committed one,** ``params_base.json`` beside this script, byte for byte,
   and that file is at the digest this script pins (:data:`BASE_SHA256`); any other is
   refused. Its reserved key ``_derived`` names, by dotted path, every field the steps below
   change, and must name exactly those (it is never in the made file), so every other field is
   the original's.

1. **Placeholders.** Each ``<NAME>`` is replaced by the value given for it on the command line
   (``--set NAME=VALUE``). A placeholder left without a value, or a value no placeholder asks
   for, is refused, so nothing is filled by a default.
2. **The registered table.** Every flag the experiment names takes its registered value
   (:data:`TABLE`): a reportable run, no part taken away, the gate on, the plan's review
   observed, decisions recorded, the OS layer required, no parts asked about, compaction on,
   paired reviewers, skills and hooks on, the rules backend, no network.
3. **One role.** A round measures the control role alone: ``models.roles`` keeps the control
   role's model and no other; ``models.reviewers`` keeps the control reviewer, and the plan's
   reviewer (``reviewers.design``) is kept as the base names it, since a reportable run's plan
   is reviewed (``design_review: observe``); the reviewers of the other roles are dropped.
4. **The store's own facts,** read from the store and the version as the round reads them: the
   protected places every session withholds (the role's withheld root, its work root, and the
   version's validation and held-out tiers), each place's digest, every canary of the store, and
   every registered run root of the store, withheld whole. The two tiers are digested as the
   run digests them again before it starts (``tier_digest``, whose files are each a task's, so
   none is over 1 MiB). The withheld and work roots are digested in the same form, with the
   same refusals of a link or a second name, but read in pieces with no size limit
   (:func:`place_digest`): they hold what sessions and rounds wrote, session records among it,
   which may be larger than any task file. On a root ``tier_digest`` can read, the two give the
   same digest. No run computes those two digests again, and a comparison of runs sets them
   aside, since every register line and round written beneath the withheld root changes them;
   the run keeps one digest per protected place, as its configuration requires.

``role_python`` stays null, as run 16's: the role sessions' Python is the tool environment's
interpreter (the authoring command's ``--role-python`` interpreter is no run parameter). A
``role_python`` other than the tool environment's would be refused here, as the run's
configuration refuses it at its first decomposition.

It writes the file once (refused where it exists, and refused inside this checkout, so the file
is never committed) and prints its sha256 alone: never a path, a canary or a value. A refusal
prints fixed words: a file that cannot be read is said so, never by its path.

Usage: ``python derive_role_params.py [--base BASE] --store STORE --version V --out FILE
[--set NAME=VALUE ...]``; ``--base`` defaults to the committed one, and is held to it.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import stat
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, get_args

from physgate.evaluation.tiers.authoring import CANARIES_NAME, SUMS_NAME, _open_chain
from physgate.evaluation.tiers.canaries import store_canaries
from physgate.evaluation.tiers.exposure import run_roots
from physgate.evaluation.tiers.heldout import tier_digest
from physgate.evaluation.tiers.store import role_root, withheld_root, work_root
from physgate.evaluation.tiers.task import Role

ROLE: Role = "control"
#: The run parameters the experiment names, each at its registered value.
TABLE: Mapping[str, Any] = {
    "reportable": True,
    "ablation": False,
    "gate_mode": "on",
    "design_review": "observe",
    "queue_decisions": "record",
    "os_layer_absent": "refuse",
    "parts_on_hand": "off",
    "review_compaction": "on",
    "reviewers": "paired",
    "skills": "on",
    "hooks": "on",
    "escalation_backend": "rules",
    "network": "none",
}
PLACEHOLDER = re.compile(r"<([A-Z][A-Z0-9_]*)>")
#: The base's reserved key: every field the derivation changes, by dotted path.
DERIVED = "_derived"
#: The fields read from the store and the version (step 4).
STORE_FIELDS = ("held_out", "held_out_sha256", "held_out_canaries", "withheld_whole")
#: The checkout this script lies in, which the made file never enters.
CHECKOUT = Path(__file__).resolve().parents[3]
#: The base the file is made from, committed beside this script, and its digest.
COMMITTED_BASE = Path(__file__).resolve().parent / "params_base.json"
BASE_SHA256 = "c3b70f0550d6daf6f6d9e8603a6da3cd996461e889cbe33a8cdcdafa9b08bd06"


class MakeError(Exception):
    """The file cannot be made from what was given, for the reason named."""


def placeholders(value: Any) -> set[str]:  # noqa: ANN401 - any JSON value
    """Every placeholder name a JSON value holds, at any depth."""
    if isinstance(value, str):
        return set(PLACEHOLDER.findall(value))
    if isinstance(value, dict):
        return set().union(*(placeholders(v) for v in value.values()), *map(placeholders, value))
    if isinstance(value, list):
        return set().union(*(placeholders(v) for v in value))
    return set()


def placeholder_paths(value: Any, path: str = "") -> set[str]:  # noqa: ANN401 - any JSON value
    """The dotted path of every field whose value holds a placeholder (a list's items, its own)."""
    if isinstance(value, str):
        return {path} if PLACEHOLDER.search(value) else set()
    if isinstance(value, dict):
        return set().union(
            set(),
            *(placeholder_paths(v, f"{path}.{k}" if path else str(k)) for k, v in value.items()),
        )
    if isinstance(value, list):
        return set().union(set(), *(placeholder_paths(v, path) for v in value))
    return set()


def derived_fields(base: Mapping[str, Any]) -> set[str]:
    """Every field the derivation changes, by dotted path.

    The table's flags, the two model pins, the store's facts, and every field a placeholder
    stands in.
    """
    return {*TABLE, "models.roles", "models.reviewers", *STORE_FIELDS, *placeholder_paths(base)}


def fill(value: Any, values: Mapping[str, str]) -> Any:  # noqa: ANN401 - any JSON value
    """The value with every placeholder replaced by its given value."""
    if isinstance(value, str):
        return PLACEHOLDER.sub(lambda m: values[m.group(1)], value)
    if isinstance(value, dict):
        return {fill(k, values): fill(v, values) for k, v in value.items()}
    if isinstance(value, list):
        return [fill(v, values) for v in value]
    return value


def one_role(models: Mapping[str, Any]) -> dict[str, Any]:
    """The models pinned to the control role alone, and its reviewers."""
    roles = models.get("roles") or {}
    reviewers = models.get("reviewers") or {}
    if ROLE not in roles or ROLE not in reviewers:
        raise MakeError("the base pins no model to the control role or its reviewer")
    kept: dict[str, Any] = {ROLE: reviewers[ROLE]}
    if "design" in reviewers:
        kept["design"] = reviewers["design"]
    return {**models, "roles": {ROLE: roles[ROLE]}, "reviewers": kept}


_DIR_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
_FILE_FLAGS = os.O_RDONLY | os.O_NOFOLLOW
#: How much of a file is read at once.
_PIECE = 1024 * 1024


def _file_sha256(fd: int) -> str:
    digest = hashlib.sha256()
    while piece := os.read(fd, _PIECE):
        digest.update(piece)
    return digest.hexdigest()


def _sums_of(dir_fd: int, prefix: str, out: dict[str, str]) -> None:
    """Each plain file's sha256 beneath ``dir_fd``, by its path, as ``tier_digest`` walks."""
    for name in sorted(os.listdir(dir_fd)):
        where = f"{prefix}{name}"
        st = os.stat(name, dir_fd=dir_fd, follow_symlinks=False)
        if stat.S_ISDIR(st.st_mode):
            child = os.open(name, _DIR_FLAGS, dir_fd=dir_fd)
            try:
                _sums_of(child, f"{where}/", out)
            finally:
                os.close(child)
        elif stat.S_ISREG(st.st_mode):
            fd = os.open(name, _FILE_FLAGS, dir_fd=dir_fd)
            try:
                opened = os.fstat(fd)
                if not stat.S_ISREG(opened.st_mode) or opened.st_nlink != 1:
                    # Fixed words: a path beneath the withheld root may name a task.
                    raise MakeError("a protected place holds a file with a second name")
                out[where] = _file_sha256(fd)
            finally:
                os.close(fd)
        else:
            raise MakeError("a protected place holds a link or something not a plain file")


def place_digest(root: Path) -> str:
    """The digest of a protected place that is no tier: ``tier_digest``'s, with no size limit.

    The same walk, through descriptors from ``/`` without following a link, the same refusals
    (a link, a second name, anything but a plain file or directory) and the same lines, each
    file's sha256 and its path, sorted, the tier's own digest and canary files left out at the
    top; but each file is read in pieces and never held whole, so a file of any size is read.

    Raises:
        MakeError: the place holds a link, a second name, or what is not a plain file.
        AuthoringError: the place is reached through a link, or is not a directory.
        OSError: the place cannot be read whole.
    """
    fd = _open_chain(root, make=False)
    sums: dict[str, str] = {}
    try:
        _sums_of(fd, "", sums)
    finally:
        os.close(fd)
    lines = [
        f"{digest}  {path}"
        for path, digest in sorted(sums.items())
        if path not in (SUMS_NAME, CANARIES_NAME)
    ]
    return hashlib.sha256(("\n".join(lines) + "\n").encode()).hexdigest()


def store_facts(store: Path, version: str) -> dict[str, Any]:
    """The protected places, their digests, the store's canaries and its run roots.

    The version's two tiers by ``tier_digest``, as the run holds them before it starts; the
    withheld and work roots by :func:`place_digest`, which reads a file of any size.
    """
    tiers = role_root(store, ROLE) / version
    roots = [withheld_root(store, ROLE), work_root(store, ROLE)]
    protected = [tiers / "validation", tiers / "held_out"]
    places = [*roots, *protected]
    if not all(p.is_dir() for p in places):
        raise MakeError("the store does not hold the version's protected places")
    whole = sorted(
        str(root)
        for role in get_args(Role)
        if role_root(store, role).exists()
        for root in run_roots(store, role)
    )
    return {
        "held_out": [str(p) for p in places],
        "held_out_sha256": [*map(place_digest, roots), *map(tier_digest, protected)],
        "held_out_canaries": sorted(store_canaries(store)),
        "withheld_whole": whole,
    }


def make(
    base: Mapping[str, Any], values: Mapping[str, str], store: Path, version: str
) -> dict[str, Any]:
    """The pinned file's fields: the base filled, the table, one role, the store's facts."""
    marked = base.get(DERIVED)
    base = {k: v for k, v in base.items() if k != DERIVED}
    if not isinstance(marked, list) or sorted(marked) != sorted(derived_fields(base)):
        raise MakeError("the base's marks are not the fields the derivation changes")
    asked = placeholders(base)
    if asked - set(values):
        raise MakeError(
            "placeholders left without a value: " + ", ".join(sorted(asked - set(values)))
        )
    if set(values) - asked:
        raise MakeError("values no placeholder asks for: " + ", ".join(sorted(set(values) - asked)))
    filled: dict[str, Any] = fill(dict(base), values)
    filled.update(TABLE)
    filled["models"] = one_role(filled.get("models") or {})
    filled.update(store_facts(store, version))
    tools = filled.get("tool_environment")
    interpreter = tools.get("interpreter") if isinstance(tools, dict) else None
    if filled.get("role_python") not in (None, interpreter):
        raise MakeError("role_python names an interpreter other than the tool environment's")
    return filled


def canonical(fields: Mapping[str, Any]) -> bytes:
    """The bytes the file holds: sorted keys, one space indent, a final newline."""
    return (json.dumps(fields, indent=1, sort_keys=True) + "\n").encode("utf-8")


def _inside_this_checkout(path: Path) -> bool:
    """Whether ``path`` lies in the checkout this script lies in, links followed.

    Read from the folders alone: git does not answer in a checkout another account owns, and no
    answer would read as a place outside. The folders above the path are compared as the volume
    knows them, so another spelling of the checkout's name is the checkout too.
    """
    real = path.resolve()
    if real.is_relative_to(CHECKOUT):
        return True
    return any(above.exists() and above.samefile(CHECKOUT) for above in real.parents)


def main(argv: Sequence[str] | None = None) -> int:
    """Make the file once and print its sha256 alone, or one refusal line."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("--base", type=Path, default=COMMITTED_BASE)
    parser.add_argument("--store", type=Path, required=True)
    parser.add_argument("--version", required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--set", dest="values", action="append", default=[], metavar="NAME=VALUE")
    args = parser.parse_args(argv)
    try:
        values = dict(v.split("=", 1) for v in args.values if "=" in v)
        if len(values) != len(args.values):
            raise MakeError("each value is given as NAME=VALUE, each name once")
        committed = COMMITTED_BASE.read_bytes()
        if hashlib.sha256(committed).hexdigest() != BASE_SHA256:
            raise MakeError("the committed base is not at the digest this script pins")
        if args.base.read_bytes() != committed:
            raise MakeError("the base is not the committed one, byte for byte")
        if args.out.exists():
            raise MakeError("the file is there already: it is made once")
        if _inside_this_checkout(args.out):
            raise MakeError("the file is never made inside the checkout: it is never committed")
        data = canonical(make(json.loads(args.base.read_bytes()), values, args.store, args.version))
        # Written once: a file there by now, however it came, is never written over.
        with args.out.open("xb") as handle:
            handle.write(data)
    except FileExistsError:
        said = "the file is there already: it is made once"
        print(json.dumps({"refused_because": "params", "error": said}, sort_keys=True))
        return 1
    except MakeError as exc:
        print(json.dumps({"refused_because": "params", "error": str(exc)}, sort_keys=True))
        return 1
    except OSError:
        # Fixed words: an operating system's message names the file, and a path may name a task.
        said = "a file the derivation reads or writes could not be read or written"
        print(json.dumps({"refused_because": "params", "error": said}, sort_keys=True))
        return 1
    except ValueError:
        said = "the base is not JSON"
        print(json.dumps({"refused_because": "params", "error": said}, sort_keys=True))
        return 1
    except Exception:  # noqa: BLE001 - the store's own refusals name its places: fixed words
        said = "the store or the version could not be read as the derivation reads them"
        print(json.dumps({"refused_because": "params", "error": said}, sort_keys=True))
        return 1
    print(json.dumps({"params_sha256": hashlib.sha256(data).hexdigest()}, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
