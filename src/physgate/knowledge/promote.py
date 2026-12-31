"""``physgate knowledge promote``: the library's only writer, and it is a human (ARCH-100).

Promotion has two guards, not one. ``require_interactive`` refuses to run unless
``stdin`` is a real terminal — it cannot be satisfied from inside an agent
session, a script, or a pipe, by design. The actual write (``_apply``) carries
no such check itself, so it can be tested directly and exhaustively without a
terminal; nothing in this module calls it without ``require_interactive``
having already run first, and the CLI is the one caller that matters.

A promoted candidate is written whole into its destination — a `kind:
"standards"` candidate replaces `knowledge/<domain>/standards.md` outright
(ARCH-101: one standards file per domain, and promoting a new draft is the
human's explicit act of replacing it); a `kind: "skill"` or `"antipattern"`
candidate creates `knowledge/<domain>/skill.md` if none exists yet, or is
appended to it if one already does, matching ARCH-100's own model of a skill
file accumulating from many episodes over time. A skill candidate staged as a
correction of the whole file (``replaces``) is written whole instead, like a
standards file, and its promotion line says so.

Before anything is written, the person promoting is told what the write does:
whether it creates the file, adds to it, or replaces it whole, with the old and
the new size and sha256. A whole-file write deletes what the file held, and a
candidate can be staged by more than the person promoting it. Either way the candidate is
removed from `staging/` once promoted. Where a killed process left it there, promoting it again
is refused, and the person is told which staged file to delete, for as long as the file is still
what that promotion wrote. Once it has changed since, the two cannot be told from a promotion that
was never finished, and the candidate is promoted again.

A `kind: "rubric"` candidate is staged under `knowledge/reviewers/staging/` and
replaces `knowledge/reviewers/<role>/rubric.md` whole, inside the tree only a
reviewer reads. Promotion appends one opaque canary line to it and records the
canary in the promotion line; see :func:`canaries`.

A skill or an antipattern for the domain every role reads (``cross``) is refused: a session is
given that domain's standards and nothing else of it, so a skill file there would reach no one.
So is a staged file that names another candidate than its own file name, since the promotion line
would then name one the person did not promote.

Every promotion appends one line to `knowledge/promotions.jsonl`: which
candidate, which kind and domain, which destination, who approved it, when,
and the sha256 of the destination as written. For a rubric that line is the
ledger event ARCH-062 asks for, and the digest is what every later reader holds
the file to: a rubric edited without a promotion no longer matches its line.
This is the record ARCH-100's own acceptance test reads: the library's content,
minus what this file's writes account for, is empty. So the line and the change go
together (:func:`_write_recorded`): where either cannot be made, neither is.
"""

from __future__ import annotations

import contextlib
import errno
import hashlib
import json
import os
import re
import secrets
import stat
import sys
import time
from collections.abc import Callable
from pathlib import Path

from physgate.knowledge.exceptions import KnowledgeError
from physgate.knowledge.loader import CROSS
from physgate.knowledge.staging import RUBRIC_STAGING_ROOT, STAGING_ROOT, Candidate, Kind

#: Where the library lives, relative to a worktree root — the same convention
#: `loader.py` and `hooks/settings.py`'s knowledge-root discovery already use.
KNOWLEDGE_ROOT = Path("knowledge")

#: One line per promotion, appended, never rewritten.
PROMOTIONS_NAME = "promotions.jsonl"

STANDARDS_NAME = "standards.md"
SKILL_NAME = "skill.md"
RUBRIC_NAME = "rubric.md"
#: The tree beneath the library that only reviewers read.
REVIEWERS_NAME = "reviewers"


class PromotionError(KnowledgeError):
    """A promotion refused: not interactive, no name to approve it, or no such candidate."""


def require_interactive() -> None:
    """Refuse unless ``stdin`` is a real terminal.

    The only guard between an agent session and the library. Nothing in this
    module, and nothing calling it, may pass a flag that skips this check for
    a real promotion — a test calls it directly to prove it refuses, exactly
    as a real non-interactive run would.

    Raises:
        PromotionError: ``stdin`` is not a TTY.
    """
    if not sys.stdin.isatty():
        msg = (
            "promotion refuses to run non-interactively: it moves a candidate into the "
            "library only when a human is at a terminal to approve it"
        )
        raise PromotionError(msg)


def rubric_path(knowledge_root: Path, role: str) -> Path:
    """Where ``role``'s reviewer rubric lives under ``knowledge_root``."""
    return Path(knowledge_root) / REVIEWERS_NAME / role / RUBRIC_NAME


def _destination(domain: str, kind: Kind, root: Path) -> Path:
    if kind == "rubric":
        return rubric_path(root, domain)
    name = STANDARDS_NAME if kind == "standards" else SKILL_NAME
    return Path(root) / domain / name


#: A candidate id as staging writes it: a plain identifier, never a path.
_CANDIDATE_ID = re.compile(r"^[A-Za-z0-9_-]{1,128}$")


def staged_refusal(candidate_id: str, candidate: Candidate, kind: Kind) -> str | None:
    """Why ``candidate``, staged as ``candidate_id`` under ``kind``, is not promoted; or ``None``.

    Public so that a reader listing what is staged says of each what the write would say.
    """
    if candidate.kind != kind:
        return "a candidate's own kind is not the kind of the directory it is staged in"
    if candidate.candidate_id != candidate_id:
        return (
            "the candidate names another id than the file it is staged as, so the promotion "
            "record would name a candidate nobody promoted"
        )
    if candidate.domain == CROSS and kind in ("skill", "antipattern"):
        return (
            f"no session is given a skill file of the domain {CROSS}: what every role should "
            f"read goes into its standards, as a standards candidate for {CROSS}"
        )
    return None


def find_staged(
    candidate_id: str, staging_root: Path, rubric_staging_root: Path
) -> tuple[Kind, Candidate, Path] | None:
    """The staged candidate ``candidate_id``, looked for only where its kind is staged.

    Public so that a reader describing a promotion finds a candidate exactly as the write does.

    A rubric is looked for only under the rubric staging directory, inside the tree
    only reviewers read, and every other kind only under the general one, which a
    session may write. So a rubric written where a session may write is never
    found, and a candidate is promoted as the kind it says it is, never as the
    kind of the directory it was moved into.

    Raises:
        PromotionError: the id is not a plain id; the staged file is a link; or the
            candidate is one a promotion refuses (:func:`staged_refusal`).
    """
    if not _CANDIDATE_ID.fullmatch(candidate_id):
        msg = "a candidate is named by a plain id, as staging wrote it"
        raise PromotionError(msg, candidate_id=candidate_id)
    places: tuple[tuple[Kind, Path], ...] = (
        ("standards", Path(staging_root)),
        ("skill", Path(staging_root)),
        ("antipattern", Path(staging_root)),
        ("rubric", Path(rubric_staging_root)),
    )
    for kind, root in places:
        path = root / kind / f"{candidate_id}.json"
        if path.is_symlink():
            msg = "a staged candidate is a link, so what it holds is somewhere else"
            raise PromotionError(msg, candidate_id=candidate_id, path=str(path))
        if path.is_file():
            candidate = Candidate.model_validate_json(_read_no_follow(path).decode("utf-8"))
            refused = staged_refusal(candidate_id, candidate, kind)
            if refused is not None:
                raise PromotionError(
                    refused,
                    candidate_id=candidate_id,
                    named_inside=candidate.candidate_id,
                    kind=candidate.kind,
                    directory=kind,
                    domain=candidate.domain,
                )
            return kind, candidate, path
    return None


_NO_FOLLOW = os.O_NOFOLLOW | getattr(os, "O_CLOEXEC", 0)


def _link_refused(path: Path) -> PromotionError:
    msg = "a path a promotion reads or writes is a link, so it would reach somewhere else"
    return PromotionError(msg, path=str(path))


def _read_no_follow(path: Path) -> bytes:
    """``path``'s bytes, read through a descriptor that refuses to follow a link.

    The check and the read are one system call, so nothing can be swapped in
    between them.

    Raises:
        PromotionError: ``path`` is a link, or not a regular file.
    """
    try:
        fd = os.open(path, os.O_RDONLY | _NO_FOLLOW)
    except OSError as exc:
        if exc.errno == errno.ELOOP:
            raise _link_refused(path) from None
        raise
    with os.fdopen(fd, "rb") as handle:
        if not stat.S_ISREG(os.fstat(handle.fileno()).st_mode):
            msg = "a staged candidate is not a regular file"
            raise PromotionError(msg, path=str(path))
        return handle.read()


def _open_dir(root: Path, parts: tuple[str, ...]) -> int:
    """A descriptor of ``root``/``parts``, each component opened without following a link.

    Missing directories are made, each beside the descriptor of its parent.

    Raises:
        PromotionError: a component is a link.
    """
    # The library root is the caller's, and trusted; everything beneath it is not.
    root.mkdir(parents=True, exist_ok=True)
    fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | getattr(os, "O_CLOEXEC", 0))
    try:
        for part in parts:
            with contextlib.suppress(FileExistsError):
                os.mkdir(part, dir_fd=fd)
            try:
                child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | _NO_FOLLOW, dir_fd=fd)
            except OSError as exc:
                if exc.errno in (errno.ELOOP, errno.ENOTDIR):
                    raise _link_refused(root.joinpath(*parts)) from None
                raise
            os.close(fd)
            fd = child
    except BaseException:
        os.close(fd)
        raise
    return fd


def _write_recorded(
    destination: Path, knowledge_root: Path, data: bytes, promotions_path: Path, line: str
) -> None:
    """Make ``destination`` hold exactly ``data`` and the record hold ``line``: both or neither.

    The bytes are written to a new file beside the destination, opened by descriptor, then
    renamed over it: a rename replaces a link at the destination rather than following it, and
    every directory on the way is held open by descriptor, so none can be swapped.

    The record is opened before anything is written, so one that cannot be written refuses with
    nothing changed. Its line is written once the new bytes are on disk and before the rename,
    the one step left, which needs no more room; where a step fails, the line is taken back. A
    process killed between the line and the rename leaves the line, the old file and the staged
    candidate: the same promotion made again then finishes it. Until then a role's rubric is
    refused, because the file is not the one its last line names. The kill also leaves the new
    text beside the destination, in a hidden file that ends in ``.promoting``: nothing removes
    it, so a person does. One killed while its line was being written can leave a part of that
    line, and no promotion is made until a person has taken it out.

    Raises:
        PromotionError: a directory between the library and the destination is a link; the
            record is refused (:func:`_open_record`); or a step failed.
    """
    root = Path(knowledge_root)
    dir_fd = _open_dir(root, destination.parent.relative_to(root).parts)
    temporary = f".{destination.name}.{os.getpid()}.promoting"
    try:
        record, made = _open_record(promotions_path)
        before: int | None = None
        try:
            _write_new(temporary, dir_fd, data)
            before = os.fstat(record).st_size
            _write_all(record, line.encode("utf-8"))
            os.fsync(record)
            os.replace(temporary, destination.name, src_dir_fd=dir_fd, dst_dir_fd=dir_fd)
        except BaseException as exc:
            # The rename is what makes the promotion: a stop signal that came after it, with the
            # line written and the new file gone from its own name, takes nothing back.
            if before is None or _is_there(temporary, dir_fd):
                with contextlib.suppress(OSError):
                    os.unlink(temporary, dir_fd=dir_fd)
                if before is not None:
                    _take_back(record, before, line, promotions_path)
                if made:
                    with contextlib.suppress(OSError):
                        promotions_path.unlink()
            if isinstance(exc, OSError):
                msg = f"the promotion could not be written, so nothing was changed: {exc.strerror}"
                raise PromotionError(msg, destination=str(destination)) from None
            raise
        finally:
            os.close(record)
    finally:
        os.close(dir_fd)


def _is_there(name: str, dir_fd: int) -> bool:
    try:
        os.stat(name, dir_fd=dir_fd, follow_symlinks=False)
    except FileNotFoundError:
        return False
    return True


def _write_all(fd: int, data: bytes) -> None:
    rest = memoryview(data)
    while rest:
        rest = rest[os.write(fd, rest) :]


def _write_new(name: str, dir_fd: int, data: bytes) -> None:
    """Write ``data`` to a new file ``name`` in ``dir_fd``, on disk when this returns."""
    fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | _NO_FOLLOW, 0o644, dir_fd=dir_fd)
    try:
        _write_all(fd, data)
        os.fsync(fd)
    finally:
        os.close(fd)


def _open_record(promotions_path: Path) -> tuple[int, bool]:
    """A descriptor that appends to the promotion record, and whether this made the file.

    Raises:
        PromotionError: the record is a link, is no regular file, cannot be opened to read and
            write, or ends in a line with no line end: the new line would be joined to that one,
            and no reader could read the record any more.
    """
    # Not blocking, so that a pipe in the record's place refuses instead of waiting for a reader.
    flags = os.O_RDWR | os.O_APPEND | os.O_CREAT | os.O_NONBLOCK | _NO_FOLLOW
    try:
        promotions_path.parent.mkdir(parents=True, exist_ok=True)
        made = not promotions_path.exists()
        fd = os.open(promotions_path, flags, 0o644)
    except OSError as exc:
        if exc.errno == errno.ELOOP:
            raise _link_refused(promotions_path) from None
        msg = f"the promotion record cannot be written, so nothing was changed: {exc.strerror}"
        raise PromotionError(msg, path=str(promotions_path)) from None
    refused: str | None = None
    try:
        held = os.fstat(fd)
        if not stat.S_ISREG(held.st_mode):
            refused = "the promotion record is not a regular file, so nothing was changed"
        elif held.st_size and os.pread(fd, 1, held.st_size - 1) != b"\n":
            refused = (
                "the last line of the promotion record does not end, so nothing was changed: a "
                "person looks at it, takes it out if it is a part of a line, and ends it if it "
                "is whole"
            )
    except OSError as exc:
        refused = f"the promotion record cannot be read, so nothing was changed: {exc.strerror}"
    if refused is not None:
        os.close(fd)
        raise PromotionError(refused, path=str(promotions_path))
    return fd, made


def _take_back(record: int, before: int, line: str, promotions_path: Path) -> None:
    """Cut the record back to the ``before`` bytes it held, if only ``line`` was added since.

    Raises:
        PromotionError: it cannot be cut back, or something else was added: the record then may
            name a promotion that was not made, and the refusal says so.
    """
    try:
        if os.fstat(record).st_size <= before + len(line.encode("utf-8")):
            os.ftruncate(record, before)
            os.fsync(record)
            return
    except OSError:
        pass
    msg = (
        "the promotion was not made and the library file is as it was, but its line, whole or in "
        "part, could not be taken out of the promotion record: a person looks at the end of it"
    )
    raise PromotionError(msg, path=str(promotions_path)) from None


def _fingerprint(data: bytes | None) -> str:
    if data is None:
        return "nothing"
    return f"{len(data)} bytes, sha256 {hashlib.sha256(data).hexdigest()}"


def _what_changes(
    candidate_id: str, destination: Path, current: bytes | None, data: bytes, *, whole: bool
) -> str:
    """What promoting ``candidate_id`` does to ``destination``: old and new bytes and digests."""
    if current is None:
        verb = "creates"
    elif whole:
        verb = "REPLACES WHOLE"
    else:
        verb = "adds to"
    return f"{candidate_id} {verb} {destination}: {_fingerprint(current)} -> {_fingerprint(data)}"


def _existing(destination: Path, knowledge_root: Path) -> bytes | None:
    """What ``destination`` holds now, read without following a link; ``None`` if nothing."""
    root = Path(knowledge_root)
    dir_fd = _open_dir(root, destination.parent.relative_to(root).parts)
    try:
        fd = os.open(destination.name, os.O_RDONLY | _NO_FOLLOW, dir_fd=dir_fd)
    except FileNotFoundError:
        return None
    except OSError as exc:
        if exc.errno == errno.ELOOP:
            raise _link_refused(destination) from None
        raise
    finally:
        os.close(dir_fd)
    with os.fdopen(fd, "rb") as handle:
        return handle.read()


def _refuse_links(destination: Path, knowledge_root: Path) -> None:
    """Refuse a destination that is, or sits beneath, a link inside the library.

    Raises:
        PromotionError: the write would be redirected somewhere else.
    """
    root = Path(knowledge_root)
    current = destination
    while True:
        if current.is_symlink():
            msg = "a promotion's destination is a link, so the write would land elsewhere"
            raise PromotionError(msg, destination=str(destination), link=str(current))
        if current == root or current.parent == current:
            return
        current = current.parent


def _refuse_on_record(
    candidate_id: str, staged: Path, current: bytes | None, promotions_path: Path
) -> None:
    """Refuse a promotion the record at ``promotions_path`` holds (:func:`refuse_made_already`).

    A record that is a link, no regular file or not readable is left to the write, which
    refuses it in its own words (:func:`_open_record`), and so is a last line with no line end.
    """
    if current is None or promotions_path.is_symlink() or not promotions_path.is_file():
        return
    try:
        record = promotions_path.read_bytes()
    except OSError:
        return
    refuse_made_already(
        candidate_id, str(staged), current, record, promotions_name=str(promotions_path)
    )


def refuse_made_already(
    candidate_id: str,
    staged_name: str,
    current: bytes | None,
    record: bytes,
    *,
    promotions_name: str,
) -> None:
    """Refuse a promotion that was made already, while its candidate is still staged.

    Public so that a reader describing a promotion refuses it in the write's own words.
    ``current`` is what the destination holds now and ``record`` the promotion record's bytes;
    ``staged_name`` and ``promotions_name`` are how the refusal names the two files.

    A process killed between putting the file in place and removing the staged candidate leaves
    both. The promotion is on record where a line names this candidate and the digest of what the
    destination holds now: one killed before the file was in place left a line whose digest the
    file does not have, and is finished by making it again. So does one whose file was changed
    afterwards, by a later promotion or by hand: that one is not refused here.

    Raises:
        PromotionError: the promotion is on record; or a line does not read, so whether it is
            this promotion's cannot be told.
    """
    if current is None:
        return
    lines = record.split(b"\n")[:-1]
    digest = hashlib.sha256(current).hexdigest()
    for number, line in enumerate(lines, start=1):
        if not line:
            continue
        try:
            event = json.loads(line)
        except (ValueError, RecursionError):
            event = None
        if not isinstance(event, dict):
            msg = (
                f"line {number} of the promotion record does not read, so whether this promotion "
                "was made already cannot be told, and nothing was changed: a person looks at it"
            )
            raise PromotionError(msg, candidate_id=candidate_id, path=promotions_name)
        if event.get("candidate_id") == candidate_id and event.get("sha256") == digest:
            msg = (
                "this promotion was made already: the record names the candidate and the file "
                "holds what it wrote, so nothing was changed. Only the staged candidate was "
                f"left behind: delete the staged file {staged_name}"
            )
            raise PromotionError(msg, candidate_id=candidate_id, staged=staged_name)


def _text(candidate: Candidate) -> bytes:
    """A candidate's content as a promotion writes it: trailing space trimmed, one newline."""
    return (candidate.content.rstrip() + "\n").encode("utf-8")


def promotion_bytes(candidate: Candidate, kind: Kind, current: bytes | None) -> tuple[bytes, bool]:
    """What promoting ``candidate`` writes to a destination now holding ``current``.

    Returns the bytes the destination will hold and whether they replace it whole. Standards
    and rubrics are written whole, and so is a skill staged as a replacement; a skill or an
    antipattern is otherwise added after what the file holds, below a rule, or creates it.

    Pure: it reads no file, asks for no terminal and adds no canary. The write calls it, so a
    reader that shows what a promotion would do shows exactly what the write would make; a
    rubric's canary is added by the write afterwards, and is never part of a description.
    """
    text = _text(candidate)
    whole = kind in ("standards", "rubric") or candidate.replaces
    before = None if whole else current
    data = text if before is None else before + b"\n---\n\n" + text
    return data, whole


def _apply(
    candidate_id: str,
    *,
    by: str,
    staging_root: Path,
    knowledge_root: Path,
    promotions_path: Path,
    rubric_staging_root: Path = RUBRIC_STAGING_ROOT,
    notice: Callable[[str], None] | None = None,
) -> Path:
    """Write the candidate into the library, log the promotion, remove it from staging.

    Carries no interactivity check of its own — ``require_interactive`` is the
    caller's job, always run first for a real promotion. ``notice``, if given, is
    told what the write will do (:func:`_what_changes`) before it is made.

    Raises:
        PromotionError: ``by`` is empty; no candidate with ``candidate_id`` is
            staged where its kind is staged; the id, the staged file or the
            destination is refused (:func:`find_staged`, :func:`_refuse_links`); the
            promotion is on record already (:func:`_refuse_on_record`); or the file
            and its line cannot both be written (:func:`_write_recorded`).
    """
    if not by.strip():
        msg = "promotion needs the name of the human approving it"
        raise PromotionError(msg, candidate_id=candidate_id)
    found = find_staged(candidate_id, Path(staging_root), Path(rubric_staging_root))
    if found is None:
        msg = "no staged candidate has this id"
        raise PromotionError(msg, candidate_id=candidate_id)
    kind, candidate, candidate_path = found
    destination = _destination(candidate.domain, kind, knowledge_root)
    # An early, readable refusal; what makes the write safe is that it goes through
    # descriptors opened without following links, at the moment of writing.
    _refuse_links(destination, Path(knowledge_root))
    canary = None
    if kind == "rubric":
        # Only a paired rubric of the required form becomes a role's rubric: one that
        # would not load is refused here, by the person promoting it, not at a run's start.
        from physgate.reviewers.exceptions import ReviewError  # they import this module
        from physgate.reviewers.rubric import check_rubric

        try:
            check_rubric(_text(candidate).decode("utf-8"))
        except ReviewError as exc:
            msg = f"the staged rubric would not load as a role's rubric: {exc}"
            raise PromotionError(msg, candidate_id=candidate_id, **exc.context) from None
        # An opaque line only this version of this rubric holds. A session that reads
        # the rubric by a path no hook can judge shows it in its own stream, where the
        # dispatcher looks for it: detection after the fact, not prevention.
        canary = secrets.token_hex(16)
    current = _existing(destination, knowledge_root)
    _refuse_on_record(candidate_id, candidate_path, current, Path(promotions_path))
    data, whole = promotion_bytes(candidate, kind, current)
    if canary is not None:
        # After the description is computed, never inside it: a rubric is written whole, so
        # its canary line ends the file exactly where it always has.
        data += f"\n<!-- {canary} -->\n".encode()
    # Said before anything is written: a whole-file write deletes whatever the file
    # held, and a candidate can be staged by more than the person promoting it.
    if notice is not None:
        notice(_what_changes(candidate_id, destination, current, data, whole=whole))
    event: dict[str, object] = {
        "candidate_id": candidate.candidate_id,
        "kind": kind,
        "domain": candidate.domain,
        "episode_id": candidate.episode_id,
        "destination": str(destination),
        "promoted_by": by,
        "promoted": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        # The digest of the bytes written, never of a later read of the path.
        "sha256": hashlib.sha256(data).hexdigest(),
    }
    if canary is not None:
        event["canary"] = canary
    if candidate.replaces:
        event["replaces"] = True
    line = json.dumps(event, sort_keys=True) + "\n"
    _write_recorded(destination, Path(knowledge_root), data, Path(promotions_path), line)
    candidate_path.unlink()
    return destination


def promote(
    candidate_id: str,
    *,
    by: str,
    staging_root: Path = STAGING_ROOT,
    knowledge_root: Path = KNOWLEDGE_ROOT,
    promotions_path: Path | None = None,
    rubric_staging_root: Path = RUBRIC_STAGING_ROOT,
) -> Path:
    """Refuse unless interactive, then move one staged candidate into the library.

    The one function the real CLI calls. Everything it does beyond the
    interactivity check is `_apply`, tested directly and without a terminal.

    Raises:
        PromotionError: ``stdin`` is not a TTY, ``by`` is empty, or no
            candidate with ``candidate_id`` is staged.
    """
    require_interactive()
    resolved_promotions = (
        Path(promotions_path)
        if promotions_path is not None
        else Path(knowledge_root) / PROMOTIONS_NAME
    )
    return _apply(
        candidate_id,
        by=by,
        staging_root=staging_root,
        knowledge_root=knowledge_root,
        promotions_path=resolved_promotions,
        rubric_staging_root=rubric_staging_root,
        notice=print,
    )


def promotions(
    promotions_path: Path = KNOWLEDGE_ROOT / PROMOTIONS_NAME,
) -> tuple[dict[str, str], ...]:
    """Every promotion recorded so far, oldest first; an empty tuple if none yet."""
    path = Path(promotions_path)
    if not path.is_file():
        return ()
    return tuple(json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line)


def canaries(promotions_path: Path = KNOWLEDGE_ROOT / PROMOTIONS_NAME) -> frozenset[str]:
    """Every canary a rubric promotion ever recorded: each marks reviewer material.

    A superseded version's canary still marks it, since an old version is still in
    the repository's history for a session to read.
    """
    found = set()
    for event in promotions(promotions_path):
        canary = event.get("canary")
        if event.get("kind") == "rubric" and isinstance(canary, str) and canary:
            found.add(canary)
    return frozenset(found)
