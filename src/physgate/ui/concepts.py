"""The operator UI's read routes over concept alternatives: sets shown side by side, never measured.

Two reads, each over one folder the command names at start (``--concepts``) and nothing else:

- the listing: every set folder directly beneath that folder, with what its record says was
  asked for and how each call ended, or the reason its record is refused;
- one set: its record as the concept alternatives' own loader validated it, less each plan.

**A set is not a run, and nothing here chooses one.** Both routes are reads. No route starts a
run from an alternative, ranks one above another or records a preference, and no number here is
a result: the record's own counts, tokens and costs are sent as the record holds them.

**What is refused.** With no folder named at start, both routes answer that this server reads no
concept alternatives. A set is addressed by its folder's name alone, never by a path. The folder
must be a real directory directly beneath the folder named at start (by that folder's device and
inode, after links are followed), so a link that lands in a run root, which the allowlist alone
would pass, is refused here. Its record must be the file of the record's own name in that
folder, not a link to another. The record is read by the concept alternatives' own loader,
which is strict and closed: an unknown field, a missing one, another version, or a plan whose
digest is not the one recorded beside it refuses the whole set. A record that names another set
than its folder is refused too. In the listing a refused set keeps its row, with the reason.

**A set that stopped on marked material shows none of its calls.** When a call's stream showed
a canary, the set's record says it stopped for that, and a person must mark the version
exposed before anything of it is looked at. For such a set both routes send what the set was
made from and how many calls it recorded, and nothing of any alternative: not how a call
ended, not a module's name, not a count.

**What is never sent.** The plans: each carries the specifications a model wrote, and the
comparison is made of the facts read from them. Nothing beneath a set's ``alternatives`` folder
is ever opened: each call's stream and working folders lie there.
"""

from __future__ import annotations

import os
import stat
from collections.abc import Mapping
from pathlib import Path

from pydantic import ValidationError

from physgate.concepts.record import RECORD_NAME, ConceptSet, read_set
from physgate.hooks.paths import reaches
from physgate.ui.exceptions import (
    NotFoundError,
    PathRefusedError,
    StartupRefusedError,
    UIError,
)
from physgate.ui.paths import Allowlist, Root
from physgate.ui.routes import PARAMETERS, Context, Response, json_response

#: What both routes answer when the command named no folder of sets.
NO_ROOT = "this server reads no concept alternatives"

#: The most of a refused record's faults named in its refusal; the rest are counted.
MOST_FAULTS = 5

#: Each plan, left out of every answer.
WITHOUT_PLANS = {"alternatives": {"__all__": {"proposed": {"plan"}}}}


def demo_root(allowlist: Allowlist, runs: int) -> Root:
    """The folder of sets: the one root the command added after its ``runs`` run roots.

    It is read through the allowlist like a run root, so it is held apart from every run root:
    a file reached through both would be a run's record to one route and a set's to another.
    The allowlist's own start checks already hold the library apart from every root, this one
    included.

    Raises:
        StartupRefusedError: it contains a run root, or lies inside one.
    """
    root = allowlist.roots[runs]
    for other in allowlist.roots[:runs]:
        if reaches(str(root.path), str(other.path)) or reaches(str(other.path), str(root.path)):
            msg = "the folder of concept alternatives overlaps a run root: one contains the other"
            raise StartupRefusedError(msg, concepts=str(root.path), root=str(other.path))
    return root


def _root(context: Context) -> Root:
    if context.concepts is None:
        raise NotFoundError(NO_ROOT)
    return context.concepts


def _is(path: Path, ids: tuple[int, int]) -> bool:
    try:
        found = os.stat(path)
    except OSError:
        return False
    return (found.st_dev, found.st_ino) == ids


def _folder(context: Context, root: Root, name: str) -> Path:
    """The set folder ``name`` names: a real directory directly beneath the folder of sets.

    Raises:
        PathRefusedError: the allowlist refuses it, or it lies anywhere but directly beneath
            the folder of sets.
        NotFoundError: there is no such folder.
    """
    real = context.allowlist.resolve(root.path / name)
    if real.name != name or not _is(real.parent, root.ids):
        msg = "the set's folder does not lie in the folder of concept alternatives"
        raise PathRefusedError(msg, set=name)
    if not real.is_dir():
        msg = "no set of that name"
        raise NotFoundError(msg, set=name)
    return real


def _faults(error: ValidationError) -> str:
    """The loader's refusal in its own words, each fault by its place: never a recorded value."""
    found = error.errors(include_url=False, include_input=False, include_context=False)
    said = [
        f"{'.'.join(str(part) for part in fault['loc']) or 'the record'}: "
        f"{fault['msg'].removeprefix('Value error, ')}"
        for fault in found[:MOST_FAULTS]
    ]
    more = len(found) - len(said)
    return "; ".join(said) + (f"; and {more} more" if more > 0 else "")


def _record(context: Context, folder: Path) -> ConceptSet:
    """The set recorded in ``folder``, by the concept alternatives' own loader, or refuse.

    Raises:
        PathRefusedError: the record is a link to another file, or the allowlist refuses it.
        NotFoundError: the folder holds no record.
        UIError: the loader refuses the record, or it names another set than its folder.
    """
    name = folder.name
    path = folder / RECORD_NAME
    if context.allowlist.resolve(path) != path:
        msg = "the set's record is a link to another file"
        raise PathRefusedError(msg, set=name)
    try:
        if not stat.S_ISREG(os.lstat(path).st_mode):
            msg = "the set's record is not a file"
            raise UIError(msg, set=name)
        record = read_set(folder)
    except FileNotFoundError:
        msg = "the folder holds no record of a set"
        raise NotFoundError(msg, set=name) from None
    except OSError as exc:
        msg = "the set's record could not be read"
        raise UIError(msg, set=name, reason=os.strerror(exc.errno or 0)) from None
    except ValidationError as exc:
        msg = f"the set's record is refused: {_faults(exc)}"
        raise UIError(msg, set=name) from None
    if record.set_id != name:
        msg = "the set's record names another set than its folder"
        raise UIError(msg, set=name)
    return record


def _calls(record: ConceptSet) -> dict[str, object]:
    """How many calls the record holds: a count of its alternatives, with its unit."""
    return {"value": len(record.alternatives), "unit": "1"}


def _stopped_on_marked_material(record: ConceptSet) -> bool:
    return record.stopped_on == "canary_seen"


def _row(record: ConceptSet) -> dict[str, object]:
    """What the listing says of one set: fields of its record, and how each call ended.

    How each call ended is left out of a set that stopped on marked material.
    """
    head = record.model_dump(
        mode="json", include={"set_id", "model", "roles", "parts", "asked", "stopped_on"}
    )
    row: dict[str, object] = {**head, "calls": _calls(record)}
    if not _stopped_on_marked_material(record):
        row["statuses"] = [one.status for one in record.alternatives]
    return row


def listing(context: Context, params: Mapping[str, str]) -> Response:
    """Every set directly beneath the folder of sets, by name, or why its record is refused.

    A folder is a set when it holds a file of the record's name; any other folder, and any
    folder whose name a request could not carry, is not listed.
    """
    root = _root(context)
    with os.scandir(context.allowlist.resolve(root.path)) as entries:
        names = sorted(entry.name for entry in entries if entry.is_dir(follow_symlinks=False))
    sets: list[dict[str, object]] = []
    for name in names:
        if PARAMETERS["concept_set"].fullmatch(name) is None:
            continue
        if not os.path.lexists(root.path / name / RECORD_NAME):
            continue
        try:
            row = _row(_record(context, _folder(context, root, name)))
        except UIError as exc:
            row = {"error": str(exc)}
        sets.append({"name": name, **row})
    return json_response({"sets": sets})


def one(context: Context, params: Mapping[str, str]) -> Response:
    """One set's record as the loader validated it, less each plan.

    Of a set that stopped on marked material, the record less every alternative, and how many
    calls it holds: ``shown`` says which of the two the answer is.
    """
    root = _root(context)
    record = _record(context, _folder(context, root, params["set"]))
    if _stopped_on_marked_material(record):
        head = record.model_dump(mode="json", exclude={"alternatives"})
        return json_response(
            {"name": params["set"], "shown": False, "record": head, "calls": _calls(record)}
        )
    whole = record.model_dump(mode="json", exclude=WITHOUT_PLANS)
    return json_response({"name": params["set"], "shown": True, "record": whole})
