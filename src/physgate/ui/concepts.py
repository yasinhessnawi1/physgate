"""The operator UI's read routes over concept alternatives: sets shown side by side, never measured.

Two reads, each over one folder the command names at start (``--concepts``) and nothing else:

- the listing: every set folder directly beneath that folder, with what its record says was
  asked for and how each call ended, or the reason its record is refused;
- one set: its record as the record's own closed schema validated it, less each plan.

**A set is not a run, and nothing here chooses one.** Both routes are reads. No route starts a
run from an alternative, ranks one above another or records a preference, and no number here is
a result: the record's own counts, tokens and costs are sent as the record holds them. The
folder of sets is a slot of the allowlist of its own, never a run root: the run list never
scans it, so nothing in it is a run to any run route, whatever a set's folder holds. And a set's
folder that holds a run's configuration is refused here as no set.

**What is refused.** With no folder named at start, both routes answer that this server reads no
concept alternatives. A set is addressed by its folder's name alone, never by a path. The folder
must be a real directory of that very name directly beneath the folder named at start (by that
folder's device and inode, after links are followed), so a link that lands in a run root, or on
another set, is refused. Its record must be the file of the record's own name in that folder,
not a link to another. It is opened once, without following a link and without waiting on a
pipe; what was opened must be a regular file of at most :data:`CAP` bytes; and the bytes read
are validated by the record's schema, strict and closed: an unknown field, a missing one,
another version, or a plan whose digest is not the one recorded beside it refuses the whole
set. A record that names another set than its folder is refused too. In the listing a refused
set keeps its row, with the reason. No refusal names a place on the machine: a set is named by
its name.

**A set that showed marked material shows none of its calls.** When a call's stream showed a
canary, a person must mark the version exposed before anything of the set is looked at. The
record says so in three places, and any one of them is enough here: the set stopped for it, a
call's canary finding is anything but none seen, or a call is recorded as withheld. For such a
set both routes send what the set was made from and how many calls it recorded, and nothing of
any alternative: not how a call ended, not a module's name, not a count. A record that cannot
be read sends nothing of itself either, only its refusal.

**What is never sent.** The plans: each carries the specifications a model wrote, and the
comparison is made of the facts read from them. Nothing beneath a set's ``alternatives`` folder
is ever opened: each call's stream and working folders lie there.

**Text is sent as text, cleaned and cut.** A record's texts are a model's names, a binary's
words and a validator's sentences. Every one sent, a refusal's included, has its control
characters and its direction controls removed (a line break and a tab are kept) and is cut to
:data:`MOST_TEXT` characters, the cut marked. The page draws them as text.
"""

from __future__ import annotations

import os
import re
import stat
from collections.abc import Mapping, Sequence
from dataclasses import replace
from pathlib import Path

from pydantic import ValidationError

from physgate.concepts.record import RECORD_NAME, ConceptSet
from physgate.hooks.paths import reaches
from physgate.ui.exceptions import (
    NotFoundError,
    PathRefusedError,
    StartupRefusedError,
    UIError,
)
from physgate.ui.paths import Allowlist, Root
from physgate.ui.routes import PARAMETERS, RUN_CONFIG, Context, Response, json_response

#: What both routes answer when the command named no folder of sets.
NO_ROOT = "this server reads no concept alternatives"

#: The most of a refused record's faults named in its refusal; the rest are counted.
MOST_FAULTS = 5

#: The most bytes a set's record may hold to be read here: 4 MiB. A set of nine alternatives
#: with their plans is some hundreds of kilobytes.
CAP = 4 << 20

#: The most characters of one text sent, and what marks a text that was cut.
MOST_TEXT = 2000
CUT = " … (cut)"

#: What is removed from every text sent: the control characters but the tab and the line
#: break, and the characters that turn the direction text is drawn in.
UNPRINTED = re.compile(
    r"[\u0000-\u0008\u000b-\u001f\u007f-\u009f\u061c\u200e\u200f\u202a-\u202e\u2066-\u2069]"
)

#: Each plan, left out of every answer.
WITHOUT_PLANS = {"alternatives": {"__all__": {"proposed": {"plan"}}}}

#: How a record is opened: for reading, never through a link, and never waiting on a pipe.
OPEN_FLAGS = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC


def with_sets(
    allowlist: Allowlist,
    folder: str,
    *,
    held_out: Sequence[str],
    answer_keys: Sequence[str],
    harness: Path | None,
) -> Allowlist:
    """``allowlist`` with ``folder`` as its slot of concept alternatives, or refuse to start.

    The folder is held to every check a run root is held to, by the allowlist's own code (an
    existing directory, outside any corpus, overlapping no path nothing may read), and then
    held apart from every other slot: a file reached through two slots would be a run's record
    to one route and a set's to another.

    Raises:
        StartupRefusedError: the folder fails a root's check, or it contains a run root or the
            library, or lies inside one.
    """
    checked = Allowlist.build([folder], held_out=held_out, answer_keys=answer_keys, harness=harness)
    (slot,) = checked.roots
    others = [("a run root", other) for other in allowlist.roots]
    if allowlist.library is not None:
        others.append(("the library", allowlist.library))
    for what, other in others:
        if reaches(str(slot.path), str(other.path)) or reaches(str(other.path), str(slot.path)):
            msg = f"the folder of concept alternatives overlaps {what}: one contains the other"
            raise StartupRefusedError(msg, concepts=folder, other=str(other.path))
    return replace(allowlist, concepts=slot)


def said(text: str) -> str:
    """``text`` as it is sent: nothing unprinted or direction-turning in it, cut if long."""
    clean = UNPRINTED.sub("", text)
    return clean if len(clean) <= MOST_TEXT else clean[:MOST_TEXT] + CUT


def _sent(value: object) -> object:
    """A record's dump with every text in it, a mapping's keys included, as :func:`said`."""
    if isinstance(value, str):
        return said(value)
    if isinstance(value, dict):
        return {said(str(key)): _sent(inner) for key, inner in value.items()}
    if isinstance(value, list):
        return [_sent(inner) for inner in value]
    return value


def _root(context: Context) -> Root:
    if context.allowlist.concepts is None:
        raise NotFoundError(NO_ROOT)
    return context.allowlist.concepts


def _is(path: Path, ids: tuple[int, int]) -> bool:
    try:
        found = os.stat(path)
    except OSError:
        return False
    return (found.st_dev, found.st_ino) == ids


def _resolved(context: Context, path: Path, name: str) -> Path:
    """The allowlist's judgement of ``path``; its refusal names the set, never the path."""
    try:
        return context.allowlist.resolve(path)
    except PathRefusedError as exc:
        raise PathRefusedError(str(exc), set=name) from None


def _folder(context: Context, root: Root, name: str) -> Path:
    """The set folder ``name`` names: a real directory directly beneath the folder of sets.

    Raises:
        PathRefusedError: the allowlist refuses it, or it lies anywhere but directly beneath
            the folder of sets under that name.
        NotFoundError: there is no such folder.
        UIError: the folder holds a run's configuration.
    """
    real = _resolved(context, root.path / name, name)
    if real.name != name or not _is(real.parent, root.ids):
        msg = "the set's folder does not lie in the folder of concept alternatives"
        raise PathRefusedError(msg, set=name)
    if not real.is_dir():
        msg = "no set of that name"
        raise NotFoundError(msg, set=name)
    if os.path.lexists(real / RUN_CONFIG):
        msg = "the folder holds a run's configuration, and a set is not a run"
        raise UIError(msg, set=name)
    return real


def _faults(error: ValidationError) -> str:
    """The schema's refusal in its own words, each fault by its place: never a recorded value."""
    found = error.errors(include_url=False, include_input=False, include_context=False)
    named = [
        f"{'.'.join(str(part) for part in fault['loc']) or 'the record'}: "
        f"{fault['msg'].removeprefix('Value error, ')}"
        for fault in found[:MOST_FAULTS]
    ]
    more = len(found) - len(named)
    return said("; ".join(named) + (f"; and {more} more" if more > 0 else ""))


def _bytes(path: Path, name: str) -> bytes:
    """The record's bytes, from one open: a regular file of at most :data:`CAP` bytes.

    Raises:
        NotFoundError: the folder holds no record.
        UIError: what was opened is no regular file, is longer than the cap, or cannot be read.
    """
    try:
        fd = os.open(path, OPEN_FLAGS)
    except FileNotFoundError:
        msg = "the folder holds no record of a set"
        raise NotFoundError(msg, set=name) from None
    except OSError as exc:
        msg = "the set's record could not be read"
        raise UIError(msg, set=name, reason=os.strerror(exc.errno or 0)) from None
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            msg = "the set's record is not a file"
            raise UIError(msg, set=name)
        data = b""
        while len(data) <= CAP:
            chunk = os.read(fd, CAP + 1 - len(data))
            if not chunk:
                break
            data += chunk
    finally:
        os.close(fd)
    if len(data) > CAP:
        msg = f"the set's record is longer than the {CAP} bytes read here"
        raise UIError(msg, set=name)
    return data


def _record(context: Context, folder: Path) -> ConceptSet:
    """The set recorded in ``folder``, validated by the record's own schema, or refuse.

    Raises:
        PathRefusedError: the record is a link to another file, or the allowlist refuses it.
        NotFoundError: the folder holds no record.
        UIError: the record is no file of a size read here, the schema refuses it, or it names
            another set than its folder.
    """
    name = folder.name
    path = folder / RECORD_NAME
    if _resolved(context, path, name) != path:
        msg = "the set's record is a link to another file"
        raise PathRefusedError(msg, set=name)
    try:
        record = ConceptSet.model_validate_json(_bytes(path, name))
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


def _showed_marked_material(record: ConceptSet) -> bool:
    """Whether the record says, in any of its three places, that a call showed a canary."""
    return record.stopped_on == "canary_seen" or any(
        one.canary != "none_seen" or one.status == "withheld" for one in record.alternatives
    )


def _row(record: ConceptSet) -> dict[str, object]:
    """What the listing says of one set: fields of its record, and how each call ended.

    ``shown`` says whether how each call ended is sent: it is not, for a set that showed marked
    material.
    """
    head = record.model_dump(
        mode="json", include={"set_id", "model", "roles", "parts", "asked", "stopped_on"}
    )
    shown = not _showed_marked_material(record)
    row: dict[str, object] = {**head, "calls": _calls(record), "shown": shown}
    if shown:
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
    return json_response(_sent({"sets": sets}))


def one(context: Context, params: Mapping[str, str]) -> Response:
    """One set's record as its schema validated it, less each plan.

    Of a set that showed marked material, the record less every alternative, and how many
    calls it holds: ``shown`` says which of the two the answer is.
    """
    root = _root(context)
    record = _record(context, _folder(context, root, params["set"]))
    if _showed_marked_material(record):
        head = record.model_dump(mode="json", exclude={"alternatives"})
        return json_response(
            _sent({"name": params["set"], "shown": False, "record": head, "calls": _calls(record)})
        )
    whole = record.model_dump(mode="json", exclude=WITHOUT_PLANS)
    return json_response(_sent({"name": params["set"], "shown": True, "record": whole}))
