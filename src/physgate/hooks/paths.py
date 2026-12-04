"""No agent tool writes a protected path (ARCH-081, ARCH-090).

This hook covers the tools that name a file: Write, Edit and NotebookEdit, and
Read for the held-out tier, which nothing may read before measurement
(ARCH-141), for an evaluation corpus that carries its own answers, which no
reviewer may read, for the session's own hook state directory, which the hooks
alone read, and for the checkout the orchestrator runs from, whose curated library a
session is given in its own worktree or not at all (a shell command's read there is
the OS layer's to deny). Shell commands are a separate
check, and a sentinel behind both catches what either misses.

**What is protected is data, not code.** The session configuration lists
protected roots with the reason an agent is given, the experiment rule, and the
held-out paths. An experiment directory is frozen whole once a result file
exists anywhere beneath it, and a criteria file is frozen wherever it is and
whether or not a result exists yet. Nothing else under the experiments
directory is: code evolves, and only what the thesis's measurements rest on is
held still.

**A file tool writes in the session's worktree, and nowhere else.** The rules below name
what is protected, and are asked first, so each keeps its reason. A write they leave open is
then held to the worktree as an allowance: the target as written and as resolved lies exactly
beneath it, never case-folded, with no link on the way. Nothing could list every place outside
the worktree where a write would matter, and a file tool runs outside the OS layer.

**A path is compared by what it reaches, not by how it is spelt.** Two tests,
either of which protects:

- the string test: the path made absolute against the call's working
  directory, normalised, and case-folded, against each root case-folded. This
  is the one that still works for a root that does not exist yet, such as the
  gate directory before its first file. Case is folded always: on the
  development machine's volume ``GATE/CHECK.PY`` reaches ``gate/check.py``,
  and ``os.path.realpath`` does not fold it (measured). On a case-sensitive
  volume a case variant is refused needlessly, which costs nothing a session
  needs.
- the inode test: the device and inode of the path, or of its nearest existing
  parent, and of every directory above that, against those of each existing
  root. This follows symlinks, ``..`` and any spelling the string test did not
  anticipate.

An existing file with more than one link is refused as well. A hard link gives
a protected file a second name anywhere on the volume, and nothing in the name
being written says so. To a read, such a file is refused in the session's
worktree: a link there to a file the session may not read (the harness's skill
file, a held-out scenario) would pass every root test, since the inode test
compares directories, and a session's commands write the worktree on every
layer. A worktree's own files have one name each. Outside the worktree a session
reads files with a second name for reasons of their own (an interpreter's
packages hard-linked from a package cache), and those are not refused.

**A root may carry its own exceptions** — paths beneath it that this root does
not protect after all. This exists for exactly one real case: `knowledge/` is
protected whole, including every domain that does not have a directory yet
(discovering only what already exists at settings-build time left a
not-yet-existing domain's standards file completely unprotected, so a role
session could plant one, found live against the real binary), with
`knowledge/staging/` named as the one path beneath it a session may still
write. A path reaching both the root and one of its exceptions is not
protected by that root; it may still be protected by another one.

**A reviewer reads from an allowance, not around a list.** Every other rule here
names what may not be touched. A reviewer's reads are the other way round: its
configuration names the directories it may read (``read_roots``), and a read of
anything else is refused, whatever it is. A list of what not to read can only
name the copies someone thought of; another checkout of the same corpus, a run's
records or the harness itself would each have needed an entry. The allowance is
judged on the path **as resolved**: a symlink inside the allowance that points
outside it is outside, and a file with a second name elsewhere on the volume is
refused, since its content is reachable from somewhere the allowance does not
cover. The allowance names no part of the Claude Code installation: the binary
reads its own files when it starts, and those reads are not tool calls, so no
hook sees them and there is nothing for an allowance to allow.

**What only a reviewer reads is withheld from every other session**
(``review_material``): an implementing session that read its reviewer's rubric
could steer its work around what the reviewer looks for. Like the held-out tier,
a read leaves no trace a later check could see, so this layer and the shell
layer's use of it are the protection.
"""

from __future__ import annotations

import os
import stat
from typing import TYPE_CHECKING

from physgate.hooks.reasons import (
    ANSWER_KEY_REASON,
    CLAUDE_TEMP_REASON,
    HARNESS_REASON,
    HARNESS_TEMPS_REASON,
    HELD_OUT_REASON,
    HOME_CLAUDE_REASON,
    HOOK_STATE_REASON,
    OUTSIDE_REVIEW_REASON,
    REVIEW_MATERIAL_REASON,
    SENTINEL_APART_REASON,
    SESSION_TEMPS_REASON,
    SESSIONS_REASON,
    SHARED_TEMP_REASON,
    WITHHELD_REASON,
    WITHHELD_WHOLE_REASON,
)
from physgate.hooks.runtime import ALLOW, Decision, HookSpec, refuse

if TYPE_CHECKING:
    from collections.abc import Iterator

    from physgate.hooks.views import ConfigView, InputView, RootView

FROZEN_RESULT = (
    "it belongs to an experiment with a published result, which is frozen; an amendment "
    "is a new experiment"
)
FROZEN_CRITERIA = (
    "it is an experiment's pre-registered criteria, which are frozen from the commit that "
    "introduced them"
)
HARD_LINKED = (
    "the file has more than one name on disk, so writing it could change a protected file "
    "through its other name"
)
HARD_LINKED_READ = (
    "the file has more than one name on disk, and it lies in the session's worktree, where a "
    "command could have given a file the session may not read that second name"
)
REFUSED = "{path} is protected: {reason}. The {tool} call is refused."
#: A write outside the worktree. It names no path of the call's: the target is the session's own
#: words, but the refusal is written to the hook log too, and a path outside the worktree is not
#: labelled. It names the one folder in the worktree that is never part of an attempt
#: (``orchestrator.left_out.SCRATCH_DIR``, held equal by a test, not imported: the hooks load
#: nothing of the orchestrator's on a tool call).
OUTSIDE_THE_WORKTREE = (
    "The {tool} call is refused: this session's file tools write only in its own worktree, and "
    "the target lies outside it, as written or as resolved, or is reached through a link. Name "
    "the file by its own path in the worktree. A throwaway helper script or note goes in the "
    "worktree's .physgate/scratch/ folder, which is never part of an attempt and is emptied "
    "when the session ends, each file recorded by name and digest for the review; a record that "
    "names code in it is refused."
)
RELATIVE_TO_UNKNOWN = (
    "{path} is a relative path and this call's working directory ({cwd!r}) is not an "
    "absolute one, so where it lands cannot be known. The {tool} call is refused."
)

_PATH_KEYS = {"Write": "file_path", "Edit": "file_path", "NotebookEdit": "notebook_path"}
_READERS = {"Read": "file_path"}


def _absolute(path: str, cwd: str) -> str:
    return os.path.normpath(path if os.path.isabs(path) else os.path.join(cwd, path))


def _folded_under(path: str, root: str) -> bool:
    p, r = path.casefold(), root.rstrip("/").casefold()
    return p == r or p.startswith(r + "/")


def _spellings(path: str) -> set[str]:
    return {path, os.path.realpath(path)}


#: Each root's spellings and identity, while a caller that judges many paths in one call
#: has asked for them to be taken once (:func:`resolve_roots_once`); ``None`` otherwise.
_ROOTS_TAKEN: dict[str, tuple[set[str], tuple[int, int] | None]] | None = None
#: The same, for the spellings of each path judged against the roots.
_PATHS_TAKEN: dict[str, set[str]] | None = None


class resolve_roots_once:  # noqa: N801 - used as a statement, `with resolve_roots_once():`
    """While open, each protected root is resolved and stat'ed once, not once per path judged.

    For one hook call that judges many paths (a brace pattern's words, from each directory a
    command could be in): the roots do not change within the call, and resolving every root
    again for every path is most of the call's time. Outside it, every judgement reads the
    filesystem afresh, as before.
    """

    def __enter__(self) -> None:
        """Start taking each root once."""
        global _ROOTS_TAKEN, _PATHS_TAKEN  # noqa: PLW0603 - one hook call, one thread
        _ROOTS_TAKEN, _PATHS_TAKEN = {}, {}

    def __exit__(self, *_: object) -> None:
        """Forget what was taken."""
        global _ROOTS_TAKEN, _PATHS_TAKEN  # noqa: PLW0603 - one hook call, one thread
        _ROOTS_TAKEN, _PATHS_TAKEN = None, None


def _path_spellings(path: str) -> set[str]:
    """:func:`_spellings` of a path being judged, taken once while roots are taken once."""
    taken = _PATHS_TAKEN
    if taken is None:
        return _spellings(path)
    if path not in taken:
        taken[path] = _spellings(path)
    return taken[path]


def _root(root: str) -> tuple[set[str], tuple[int, int] | None]:
    """The root's spellings, and its device and inode if it exists."""
    taken = _ROOTS_TAKEN
    if taken is not None and root in taken:
        return taken[root]
    try:
        st = os.stat(root)
        identity: tuple[int, int] | None = (st.st_dev, st.st_ino)
    except OSError:
        identity = None
    found = (_spellings(root), identity)
    if taken is not None:
        taken[root] = found
    return found


def _existing_chain(path: str) -> Iterator[os.stat_result]:
    """Stat results for the path's nearest existing ancestor and every directory above it."""
    current = path
    while not os.path.exists(current) and current != os.path.dirname(current):
        current = os.path.dirname(current)
    current = os.path.realpath(current)
    while True:
        try:
            yield os.stat(current)
        except OSError:
            return
        if current == os.path.dirname(current):
            return
        current = os.path.dirname(current)


def _chain_ids(path: str) -> frozenset[tuple[int, int]]:
    return frozenset((st.st_dev, st.st_ino) for st in _existing_chain(path))


def _reaches(path: str, root: str, chain: frozenset[tuple[int, int]]) -> bool:
    """True if ``path`` is ``root`` or lies beneath it, however either is spelt.

    ``chain`` is the device and inode of the path's nearest existing ancestor and
    of every directory above it, computed once per call.
    """
    root_spellings, identity = _root(root)
    for spelling in _path_spellings(path):
        for root_spelling in root_spellings:
            if _folded_under(spelling, root_spelling):
                return True
    return identity is not None and identity in chain


def _passes_through(path: str, root: str) -> bool:
    """True if ``path``, as spelt, passes through ``root`` on its way, by any of its ancestors.

    :func:`_reaches` resolves the path whole, so a path that enters ``root`` through a linked
    ancestor above it and then leaves it again through a link beneath it is never seen inside.
    On macOS ``/var`` is a link to ``/private/var``: a command naming
    ``/var/tmp/pgs-<uid>/<own>/x``, where ``x`` is a link out of the parent, would otherwise be
    judged as if it never named the parent at all, where on Linux the same command names it. Each
    existing ancestor is resolved on its own and compared, so both platforms decide the same.
    """
    root_spellings, _ = _root(root)
    current = path
    while True:
        if os.path.lexists(current):
            resolved = os.path.realpath(current)
            if any(_folded_under(resolved, spelling) for spelling in root_spellings):
                return True
        parent = os.path.dirname(current)
        if parent == current:
            return False
        current = parent


def _under(path: str, root: str) -> bool:
    r = root.rstrip("/")
    return path == r or path.startswith(r + "/")


def _within(path: str, root: str) -> bool:
    """True if ``path``, resolved through every symlink, is ``root`` or lies beneath it.

    Spellings are compared exactly, never case-folded: folding widens what it
    matches, which is safe for a list of what is refused and unsafe for an
    allowance, since on a case-sensitive volume a case variant is another
    directory. A case variant is left to the inode test, which finds the same
    directory on a case-insensitive volume and another, or none, on a sensitive one.
    """
    resolved = os.path.realpath(path)
    for root_spelling in _spellings(root):
        if _under(resolved, root_spelling):
            return True
    try:
        root_stat = os.stat(root)
    except OSError:
        return False
    return (root_stat.st_dev, root_stat.st_ino) in _chain_ids(resolved)


def _hard_linked(path: str) -> bool:
    try:
        st = os.stat(path)
    except OSError:
        return False
    return os.path.isfile(path) and st.st_nlink > 1


def reaches(path: str, root: str) -> bool:
    """True if the absolute ``path`` is ``root`` or lies beneath it, however either is spelt.

    The same test the file-tool hook refuses by, for a reader outside the hooks
    that must refuse at least as strictly: the operator UI holds the held-out tier
    and the answer keys to it, so the two cannot disagree about what a path reaches.
    """
    return _reaches(path, root, _chain_ids(path))


def _experiment_reason(
    path: str, root: str, marker: str, always: str, chain: frozenset[tuple[int, int]]
) -> str | None:
    if not _reaches(path, root, chain):
        return None
    if os.path.basename(path).casefold() == always.casefold():
        return FROZEN_CRITERIA
    for spelling in _spellings(path):
        for root_spelling in _spellings(root):
            base = root_spelling.rstrip("/")
            if not _folded_under(spelling, base) or len(spelling) <= len(base) + 1:
                continue
            first = spelling[len(base) + 1 :].split("/", 1)[0].casefold()
            # The experiment is found by its folded name among the directory's
            # real entries, not rebuilt from the target's spelling: on a
            # case-sensitive volume a case variant names no directory, and the
            # rule would then find no result and freeze nothing. Every entry
            # that folds to the same name counts, so two spellings of one
            # experiment on such a volume are both frozen if either is.
            try:
                entries = os.listdir(base)
            except OSError:
                continue
            for entry in entries:
                experiment = os.path.join(base, entry)
                if (
                    entry.casefold() == first
                    and os.path.isdir(experiment)
                    and any(
                        name.casefold() == marker.casefold()
                        for _, _, files in os.walk(experiment)
                        for name in files
                    )
                ):
                    return FROZEN_RESULT
    return None


def _resolved(path: str, cwd: str) -> str:
    """``path`` as the operating system resolves it: every symlink, then each ``..`` after it.

    Not :func:`_absolute`'s spelling: normalisation reads ``link/..`` as the directory
    holding ``link``, the kernel as the parent of wherever ``link`` points.
    """
    return os.path.realpath(path if os.path.isabs(path) else os.path.join(cwd, path))


#: The profiles refused a read of the held-out tier, by name: every session that does design
#: work, and the reviewers who judge it. The raw agent the harness is measured against is one of
#: them; the orchestrator's own harness sessions are not.
HELD_OUT_READERS_REFUSED = ("role", "reviewer", "baseline")
#: The only profiles a read of the held-out tier is not refused: the orchestrator's own harness
#: sessions. The refusal is asked this way round, so a profile added later is refused until it
#: is named here; the names above are the ones it has always refused, and stay refused.
HELD_OUT_READERS_ALLOWED = ("orchestrator",)
#: The profiles that read only beneath the directories they are given: a reviewer, which
#: judges what it is shown, and a researcher, which is given what it must not repeat.
_ALLOWANCE_READERS = ("reviewer", "researcher")
#: What a researcher is told of a read outside what it was given.
OUTSIDE_RESEARCH_REASON = "it is outside the files this research session is given"


def _search_path(spelling: str, places: list[str]) -> bool:
    """Whether ``spelling`` is a search-path list led by one of ``places``, as ``$PATH`` expands.

    The leading entry is one of ``places`` and a directory on this process's own search path (the
    session's, which the hook inherits); every further entry is absolute or empty.
    """
    head, colon, rest = spelling.partition(":")
    head = head.rstrip("/")
    if not colon or head not in places:
        return False
    searched = {
        s.rstrip("/")
        for e in os.environ.get("PATH", "").split(os.pathsep)
        if e
        for s in _spellings(e)
    }
    return head in searched and all(not e or e.startswith("/") for e in rest.split(":"))


def _own_reading(path: str, place: str) -> bool:
    """Whether ``path`` is the file ``place`` names, or beneath it, and so read after all.

    An allowance, so it is held on the path as spelt and as resolved, both exactly beneath
    ``place`` (as given or resolved), never case-folded, and the path is no symbolic link and no
    file with a second name: a link made in the session's own directory to another session's file
    is not the file it was given to read.

    A path there that does not exist reads nothing: it is no refusal. Nor is a search-path list
    led by an allowance that is a directory on this session's own search path (the interpreter's
    directory, ``<bin>:/usr/bin``, as ``$PATH`` expands), each further entry absolute or empty:
    it names no file of its own there. No other allowance has that form, so a sibling named
    ``worktree:x`` is not the worktree.
    """
    places = [p.rstrip("/") for p in _spellings(place)]

    def beneath(spelling: str) -> bool:
        return any(_under(spelling, p) for p in places) or _search_path(spelling, places)

    if not (beneath(path) and beneath(os.path.realpath(path))):
        return False
    try:
        st = os.lstat(path)
    except FileNotFoundError:
        return True
    except OSError:
        return False
    return not stat.S_ISLNK(st.st_mode) and not (stat.S_ISREG(st.st_mode) and st.st_nlink > 1)


def _own_writing(path: str, place: str) -> bool:
    """Whether ``path`` is ``place`` (a root's exception, the worktree) or beneath it, and written.

    An allowance, so it is not met by any spelling that reaches ``place``, as a refusal is. The
    path as spelt and the path as resolved both lie exactly beneath ``place`` (as given or
    resolved), never case-folded, and no component of the path beneath ``place`` is a symbolic
    link: a link made there to the root around it is spelt inside the exception and lies outside
    it, and one that points inside it now can point elsewhere by the time the tool writes. A
    component that does not exist yet is none; one that cannot be read is taken as a link.
    """
    places = [p.rstrip("/") for p in _spellings(place)]
    spelt = [p for p in places if _under(path, p)]
    resolved = os.path.realpath(path)
    # Normalised too: a walk of the spelling as written stops at the first part that does not
    # exist, so ``missing/../link/x`` would never ask whether ``link`` is a link.
    normal = os.path.normpath(path)
    if not spelt or not any(_under(resolved, p) for p in places):
        return False
    if not any(_under(normal, p) for p in places):
        return False
    for spelling in dict.fromkeys((path, normal)):
        for held in (p for p in places if _under(spelling, p)):
            if not _no_link_beneath(held, spelling):
                return False
    return True


def _no_link_beneath(held: str, spelling: str) -> bool:
    """Whether no existing part of ``spelling`` beneath ``held`` is a link, or cannot be looked at.

    The walk ends at the first part that does not exist: nothing beneath it exists either.
    """
    current = held
    for part in spelling[len(held) :].split("/"):
        if not part:
            continue
        current = os.path.join(current, part)
        try:
            st = os.lstat(current)
        except FileNotFoundError:
            return True
        except OSError:
            return False
        if stat.S_ISLNK(st.st_mode):
            return False
    return True


def _asked_last(root: RootView) -> bool:
    """Whether ``root`` is asked after every other: a wide root other roots are nested in.

    The harness checkout and a temporary directory every session shares: a root nested in one
    (a withheld record, Claude Code's own temporary directory) answers first, with its own reason.
    """
    return root.reason in (HARNESS_REASON, SHARED_TEMP_REASON)


def _rules(absolute: str, config: ConfigView, *, writing: bool, shell: bool = False) -> str | None:
    """Why the one spelling ``absolute`` may not be touched this way, by the listed rules.

    ``shell`` is for a shell command's word: only a command opens the session's own temporary
    directory, in the kernel, where the OS layer judges every open. A file tool never does: its
    path is judged before the tool opens it, and the session's commands write there in between,
    so a file judged could be a link by then. That holds while no role or baseline session runs
    a command in the background, whose output the binary leaves there for a Read: the shell hook
    refuses ``run_in_background``, and the installer sets ``CLAUDE_CODE_DISABLE_BACKGROUND_TASKS``
    for every such session, which closes the binary's other routes there.
    """
    chain = _chain_ids(absolute)
    for held in config.held_out:
        if _reaches(absolute, held, chain) and (
            writing or config.profile not in HELD_OUT_READERS_ALLOWED
        ):
            return HELD_OUT_REASON
    # A corpus that carries its own answers: written by no session, and read by no
    # reviewer, which is judged on the errors in it.
    for key in config.answer_keys:
        if _reaches(absolute, key, chain) and (writing or config.profile in _ALLOWANCE_READERS):
            return ANSWER_KEY_REASON
    if config.profile != "reviewer":
        for material in config.review_material:
            if _reaches(absolute, material, chain):
                return REVIEW_MATERIAL_REASON
    if not writing:
        # The hook layer's own records of this session, for every profile: what the sentinel
        # keeps to put a protected path back, the hooks' log, and the credential's helper. The
        # hooks read and write them in their own processes, never through a tool of the session.
        if _reaches(absolute, config.state_dir, chain):
            return HOOK_STATE_REASON
        # A root that scripts write blind (the series outbox) is read by no tool of the
        # session either: what a script left there is the collector's to judge, and the OS
        # layer keeps the shell's reads from it by the same rule. Nor is a withheld run
        # record, which names what the stream scan looks for, nor the run's session
        # directories, which hold every session's login and stream, but for what the session
        # reads of its own there, nor the temporary directory every Claude Code session of the
        # user shares, which holds the other sessions' task outputs, nor another session's own
        # temporary directory, but for the session's own, nor a temporary directory every session
        # on the machine shares, nor the place the harness keeps its own temporary files.
        # Nor the run's place apart, where the sentinel keeps what names the protected entries.
        # Nor a root withheld whole but for the session's worktree there, whatever was made in
        # it after the install, the rest of its own place included: only its worktree (and the
        # directory of its interpreter, named exactly), exactly as spelt, is read.
        # Claude Code's directory in the session's scratch home is read by none either: what
        # is there is not the session's, and the OS layer denies the shell's reads alike.
        # Nor, to a file tool, the checkout the orchestrator runs from: the curated library in
        # it holds every role's skill and standards, and a session is given its own in its
        # worktree, or, in an arm that leaves the skill out, not given it; nothing a session is
        # given to read lies there. A file tool runs in the binary's own process, outside the
        # OS layer, so this refusal is the only one it meets. A shell command's word is refused
        # too where the session has no OS layer, which leaves nothing else to deny it; inside
        # the layer, which denies the command's reads there, it is left to the layer: a
        # session's search path names the binary's directory, which may lie in the checkout, so
        # a word that expands it (``echo $PATH``) names the checkout without reading it.
        # The checkout is asked last: a root of its own nested in it (a withheld record, the
        # sentinel's place apart) answers with its own reason, which says the sentinel keeps
        # no byte of it, and is never read as the checkout's, whose bytes the sentinel keeps.
        for root in sorted(config.protected_roots, key=_asked_last):
            if (
                root.reads == "denied"
                and (
                    root.shell_writes == "allowed"
                    or root.reason
                    in (
                        WITHHELD_REASON,
                        SESSIONS_REASON,
                        SENTINEL_APART_REASON,
                        WITHHELD_WHOLE_REASON,
                        CLAUDE_TEMP_REASON,
                        SESSION_TEMPS_REASON,
                        SHARED_TEMP_REASON,
                        HARNESS_TEMPS_REASON,
                        HOME_CLAUDE_REASON,
                    )
                    or (root.reason == HARNESS_REASON and not (shell and config.os_layer))
                )
                and (
                    _reaches(absolute, root.path, chain)
                    or (
                        root.reason == SESSION_TEMPS_REASON and _passes_through(absolute, root.path)
                    )
                )
                and not any(
                    _own_reading(absolute, own)
                    for own in (
                        root.read_exceptions if shell or root.reason != SESSION_TEMPS_REASON else ()
                    )
                )
            ):
                return root.reason
        return None
    for root in sorted(config.protected_roots, key=_asked_last):
        reached = _reaches(absolute, root.path, chain) or (
            root.reason == SESSION_TEMPS_REASON and _passes_through(absolute, root.path)
        )
        if reached and not any(_own_writing(absolute, exception) for exception in root.exceptions):
            # The session's own temporary directory is written by its own commands, never by a
            # file tool: held exactly, as their reads are, so no link or case variant there
            # reaches another session's.
            if (
                shell
                and root.reason == SESSION_TEMPS_REASON
                and any(_own_reading(absolute, own) for own in root.read_exceptions)
            ):
                continue
            return root.reason
    for rule in config.experiments:
        reason = _experiment_reason(
            absolute, rule.root, rule.frozen_marker, rule.always_frozen_name, chain
        )
        if reason is not None:
            return reason
    try:
        st = os.lstat(absolute)
    except OSError:
        return None
    if os.path.isfile(absolute) and st.st_nlink > 1:
        return HARD_LINKED
    return None


def protection(
    path: str, cwd: str, config: ConfigView, *, writing: bool, shell: bool = False
) -> str | None:
    """Why ``path`` may not be touched this way, or ``None`` if it may.

    ``shell`` is for a shell command's word, the one route the session's own temporary
    directory is open to (see :func:`_rules`).

    Judged on two spellings: the path normalised, and the path as the operating
    system resolves it. They differ exactly when a symlink is followed by ``..``,
    and a tool may open either: the shell opens the second, and a check of the
    first alone let ``link/../file`` reach a file elsewhere. A rule refuses if it
    refuses either spelling; a reviewer's allowance holds only if both are inside.
    """
    lexical = _absolute(path, cwd)
    physical = _resolved(path, cwd)
    # Every rule already tries the normalised spelling's own resolution, so the
    # resolved spelling is judged on its own only where the two readings part.
    parted = os.path.realpath(lexical) != physical
    spellings = (lexical, physical) if parted else (lexical,)
    for spelling in spellings:
        reason = _rules(spelling, config, writing=writing, shell=shell)
        if reason is not None:
            return reason
    if not writing and _hard_linked(physical) and _within(physical, config.worktree):
        return HARD_LINKED_READ
    if config.profile in _ALLOWANCE_READERS and not writing:
        if not all(any(_within(s, root) for root in config.read_roots) for s in spellings):
            return (
                OUTSIDE_REVIEW_REASON if config.profile == "reviewer" else OUTSIDE_RESEARCH_REASON
            )
        if _hard_linked(physical):
            return HARD_LINKED
    return None


def read_refused(path: str, config: ConfigView) -> bool:
    """Whether the listed rules refuse every tool of the session a read of the absolute ``path``.

    The rules alone, not a reviewer's allowance: what the sentinel keeps no byte of, so that
    its copies are never one more place to read a withheld file from. Judged on the path as
    given and as the operating system resolves it, as :func:`protection` judges a read.
    """
    # The run's session directories are kept from a session for what the other sessions keep
    # there; the session's own files there (its settings, its home's git configuration) are read
    # by no other session, so their kept bytes need no seal. Nor does the harness checkout's: it
    # is kept from a session for what its library would teach, not as a secret, and the sentinel
    # needs its trusted bytes to put a changed file there back. This is the sentinel's question,
    # not a session's: the session's read is refused all the same. It exempts only a path the
    # checkout alone holds: :func:`_rules` asks the checkout after every other root, so one nested
    # in it answers first with its own reason (and the installer refuses a run's withheld places
    # inside the checkout besides).
    return read_refusal(path, config) is not None


def read_refusal(path: str, config: ConfigView) -> str | None:
    """The rule that refuses every tool of the session a read of ``path``, as :func:`read_refused`.

    The path as given is asked before the path as resolved; ``None`` exactly where
    :func:`read_refused` is false.
    """
    for spelling in dict.fromkeys((path, os.path.realpath(path))):
        reason = _rules(spelling, config, writing=False)
        if reason not in (None, SESSIONS_REASON, HARNESS_REASON):
            return reason
    return None


def pre_tool_use(hook_input: InputView, config: ConfigView) -> Decision:
    """Refuse a file tool whose target is protected."""
    tool = hook_input.tool_name or ""
    key = _PATH_KEYS.get(tool) or _READERS.get(tool)
    if key is None:
        return ALLOW
    target = (hook_input.tool_input or {}).get(key)
    if not isinstance(target, str) or not target:
        return refuse(f"A {tool} call without a {key} cannot be checked, so it is refused.")
    if not os.path.isabs(target) and not os.path.isabs(hook_input.cwd):
        return refuse(RELATIVE_TO_UNKNOWN.format(path=target, cwd=hook_input.cwd, tool=tool))
    # Judged as the shell layer judges a word: as written, and with ``~`` expanded.
    spellings = tuple(dict.fromkeys((target, os.path.expanduser(target))))
    writing = tool in _PATH_KEYS
    for spelling in spellings:
        reason = protection(spelling, hook_input.cwd, config, writing=writing)
        if reason is not None:
            return refuse(REFUSED.format(path=target, reason=reason, tool=tool))
    # A file tool writes in the session's worktree and nowhere else, for every profile. The
    # listed rules name what is protected, and nothing can list every place outside the
    # worktree a write would matter (the operator's home, another run, a round's output): a
    # file tool runs in the binary's own process, outside the OS layer, so this is the one
    # bound it meets. Asked after the listed rules, so each refusal there keeps its reason. The
    # path as written (made absolute, not normalised, so each link on the way is seen) and as
    # resolved both lie beneath the worktree, exactly, with no link on the way: the allowance
    # a round's trial is held to inside the roots withheld from it. A shell command's word is
    # not asked this: the OS layer judges where a command writes.
    if writing:
        for spelling in spellings:
            written = (
                spelling if os.path.isabs(spelling) else os.path.join(hook_input.cwd, spelling)
            )
            if not _own_writing(written, config.worktree):
                return refuse(OUTSIDE_THE_WORKTREE.format(tool=tool))
    return ALLOW


HOOK = HookSpec("paths", {"PreToolUse": pre_tool_use})
