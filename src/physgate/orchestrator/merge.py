"""Where a run's work lives in git, the write-scope check, and the merge.

A run works on a branch of its own in the target repository, merged into by the
orchestrator in an integration worktree under the run directory; no main working
tree is ever checked out or written. Each subtask has one branch and one
worktree, kept across its attempts, so a repair attempt starts from what the
rejected attempt left.

**The write-scope check** makes "one agent writes one module" (ARCH-005)
enforced rather than arranged. An attempt may change only its own module
directory and its own node-proposal files. It runs before the gate, so an
attempt out of scope costs no gate run and no review. It reads the attempt
commit, the loop records that commit, and the merge merges exactly it:
the merger refuses any other SHA, so nothing can reach the run branch between
the check and the merge.

**The merge** is ``git merge --no-ff`` of the checked commit itself, not of a
branch name that could have moved. It is idempotent, so a merge already made is
found and returned rather than made twice. Dispatch is serial and every attempt
stays in its module, so a conflict means an invariant broke; the merge is
aborted and the run halts, and the agent is not charged. The merge leaves an
attempt's disputes out: the change check read them from the attempt's commit and
the run's log records them, so the run branch, and every worktree opened from it,
never holds one, and two subtasks that dispute one quantity add no file to collide.
That merge takes three git calls; a process killed between them leaves the merge of
exactly the checked commit in progress, and the next process finishes it.

**Every git call here holds to the commit's rule.** A repository or worktree a
session could have touched has its ``.git`` pointer verified once per operation,
and each command of that operation runs pinned to the admin directory that check
returned, so nothing re-reads a pointer between the check and the use. History
(merge bases, a branch's merges, a commit's parents) is read in the clean object
store after the names are resolved, so the repository's ``shallow``, graft and
commit-graph files cannot reshape it.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from physgate.orchestrator.declaration import CLOSING_RECORD_PATH, DECLARATION_PATH
from physgate.orchestrator.dispute import DISPUTES_DIR
from physgate.orchestrator.exceptions import (
    GitError,
    MergeConflictError,
    MergeRefusedError,
    RunStateError,
)
from physgate.orchestrator.exports import (
    EXPORT_SUFFIXES,
    EXPORTS_DIR,
    MAX_EXPORT_BYTES,
    MAX_MODULE_EXPORT_BYTES,
    MAX_MODULE_EXPORTS,
    SHOWN_IN_FULL,
    cap_of,
    free_text,
    is_export,
)
from physgate.orchestrator.find import FIND_DIR, FindRecordError, is_find_path, parse
from physgate.orchestrator.git import (
    GitDir,
    add_worktree,
    branch_exists,
    changes_between,
    commit_all,
    common_dir,
    diff_text,
    git,
    git_blob,
    git_bytes,
    git_timed,
    head_of,
    ignored_paths,
    merge_base,
    merges_of,
    utf8_name,
    verified_git_dir,
    verify_worktree_pointer,
)
from physgate.orchestrator.left_out import (
    LEFT_OUT_OF_THE_COMMIT,
    WORKTREE_NOT_HELD,
    clear_left_out,
    worktree_held,
)
from physgate.orchestrator.ports import WorktreeRemoval
from physgate.orchestrator.protocols import AdmittedExport

#: Where an agent proposes graph nodes, one whole node per file (the hook layer's route).
PROPOSALS = PurePosixPath(".physgate/proposals")
DISPUTES = PurePosixPath(DISPUTES_DIR)
_PROPOSAL = re.compile(r"^\.physgate/proposals/[a-z][a-z0-9_]*(\.[a-z0-9_]+)+\.json$")
_REGULAR = "100644"
#: The most bytes of one file :meth:`GitMerger.module_text` reads; a larger file is left out.
MODULE_FILE_BYTES = 1 << 20
_ABSENT = "000000"

#: Directories a build tool makes for its own output, by name, wherever they lie in a module:
#: the build tool's own and its older name for its builds, and the name builds conventionally
#: take. A module's own files go under another name.
BUILD_DIRECTORIES = frozenset({".pio", ".pioenvs", "build"})
#: What a built file's name ends in: an executable image (ELF, and ARM's AXF), its hex, raw,
#: UF2 and EEPROM forms, an object file, an archive of them, the linker's map and a listing.
#: A module's own binary data goes under another name.
BUILD_SUFFIXES = (".elf", ".axf", ".hex", ".bin", ".uf2", ".eep", ".o", ".a", ".map", ".lst")
#: What an attempt is told about each. A build writes into the session's temporary
#: directory; what it left in the module is removed, not committed.
BUILD_ARTEFACT = (
    "a built file inside the module: build into the session's temporary directory, and remove this"
)
BUILD_DIRECTORY = (
    "a build directory inside the module: build into the session's temporary directory, and "
    "remove this"
)
#: The most built files named one by one; past it the rest are counted.
MAX_ARTEFACTS_NAMED = 20
#: What an attempt is told about compiled Python inside its module, which the orchestrator's
#: commit never stages and only a session staging or committing it itself could put there.
BYTECODE_IN_MODULE = (
    "compiled Python inside the module, which the interpreter runs in place of its source: "
    "never stage or commit it, and remove this"
)
#: What an attempt is told about a misplaced or malformed export (``exports``).
EXPORT_OUTSIDE = (
    f"an export outside the module's {EXPORTS_DIR} folder: the design helper writes each export "
    f"into {EXPORTS_DIR}/, and nowhere else"
)
#: The circuit export kinds whose files are told apart by place alone: a table (``.csv``) or a
#: netlist (``.net``) is a file any role may write for itself, so outside the module's exports
#: folder it is the role's own, in scope as any other file and shown in the review's diff as one;
#: directly in the folder it is an export, held to its kind here and to its committed schematic
#: by the regeneration at commit (``derived``), so it is never taken for the role's own there and
#: never admitted hand-edited. The folder is exactly the one the helper writes, spelt exactly so;
#: any other folder of the module whose name equals it ignoring case, at any depth, is a look-alike
#: and holds no such file (:data:`LOOK_ALIKE_FOLDER`).
OWN_OUTSIDE_THE_FOLDER: tuple[str, ...] = (".net", ".csv")
#: What an attempt is told about a table or netlist in a folder named like the exports folder
#: but not it: on a checkout that ignores case it would be read as an export, and nothing holds
#: it to a schematic there.
LOOK_ALIKE_FOLDER = (
    f"a table or netlist in a folder named like the module's {EXPORTS_DIR} folder but not that "
    f"folder: the circuit helper writes its exports into {EXPORTS_DIR}/ directly in the module, "
    "spelt exactly so; a file of the role's own goes in a folder of another name"
)
#: What an attempt is told about a file outside the exports folder named like the circuit
#: helper's rules-check report: the way out is another name, not the folder, where a file the
#: helper did not write from a committed schematic is refused again.
CIRCUIT_SUFFIX_OUTSIDE = (
    f"a file named like the circuit helper's exports outside the module's {EXPORTS_DIR} folder: "
    f"the suffix .erc.json is kept for the exports the circuit helper writes into {EXPORTS_DIR}/ "
    "from a committed schematic; a report of the role's own takes another name (for example "
    ".json)"
)
NOT_AN_EXPORT = (
    f"a file in the module's {EXPORTS_DIR} folder that is no export: only files ending in "
    f"{' or '.join(EXPORT_SUFFIXES)}, directly in it, with names that print, belong there"
)
EXPORT_TOO_BIG = f"an export over {MAX_EXPORT_BYTES} bytes"


def export_too_big(cap: int) -> str:
    """What an attempt is told about an export over its kind's cap (``exports.EXPORT_CAPS``)."""
    return f"an export over {cap} bytes"


EXPORT_INVALID = "an export whose bytes are not what its suffix says"
EXPORT_STL_OWN_BYTES = (
    "a binary STL whose 80-byte header is not the one the design helper's writer gives it, or "
    "with an attribute byte that is not zero: both are free bytes no review is shown"
)
#: The fields of a line of ``git ls-tree -l`` before its path: mode, type, object, size.
_LS_TREE_FIELDS = 4
_SAFE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")

#: Where a run's interface contract files are: ``decompose.INTERFACES_DIR``, spelled here as well
#: because ``decompose`` imports this module.
CONTRACTS_DIR = ".physgate/interfaces"


def _safe(name: str, what: str) -> str:
    if not _SAFE_ID.fullmatch(name):
        msg = f"{what} is not a plain identifier"
        raise GitError(msg, value=name)
    return name


def _reopened(subtask_id: str, reopen: int) -> str:
    name = _safe(subtask_id, "subtask id")
    return f"{name}.reopen-{reopen}" if reopen else name


@dataclass(frozen=True)
class RunGit:
    """The git layout of one run."""

    repo: Path
    run_dir: Path
    run_id: str

    @property
    def run_branch(self) -> str:
        """The branch accepted attempts are merged into."""
        return f"physgate/{_safe(self.run_id, 'run id')}/run"

    @property
    def integration(self) -> Path:
        """The orchestrator's own worktree on the run branch."""
        return self.run_dir / "worktrees" / "_integration"

    def subtask_branch(self, subtask_id: str, reopen: int = 0) -> str:
        """The branch a subtask's attempts are committed on.

        After its ``reopen``-th reopen, a sibling of its own: ``.`` is outside a plain identifier,
        so no subtask's own branch is named so.
        """
        return f"physgate/{_safe(self.run_id, 'run id')}/{_reopened(subtask_id, reopen)}"

    def subtask_worktree(self, subtask_id: str, reopen: int = 0) -> Path:
        """The worktree a subtask's sessions run in; a fresh one after each reopen."""
        return self.run_dir / "worktrees" / _reopened(subtask_id, reopen)

    def require_own_target(self) -> None:
        """Refuse a target repository that is not the one this run was decomposed into.

        Another repository can hold a run branch of the same name (a second run of the same id,
        an older copy of the target), and the run branch read there would be taken for this run's
        own, moved. The run's integration worktree is a worktree of the repository decomposition
        opened it in, so its admin directory must be the target's. A run whose integration
        worktree is not there (one finished and cleared) is not judged: nothing says whose it is.

        Raises:
            RunStateError: the target is another repository, or none.
            GitError: the integration worktree is no worktree git made, whatever the target.
        """
        if not self.integration.exists():
            return
        admin = verify_worktree_pointer(self.integration)
        try:
            verified_git_dir(self.integration, linked=True, common=common_dir(self.repo))
        except GitError as exc:
            if admin is None:
                raise
            msg = (
                "the target is not the repository this run was decomposed into; name that one with "
                "--target. Nothing was changed"
            )
            raise RunStateError(
                msg,
                target=str(self.repo),
                run_dir=str(self.run_dir),
                decomposed_into=str(admin.parent.parent),
                reason=str(exc),
            ) from None

    def open_run_branch(self, start: str) -> None:
        """Create the run branch at ``start`` and its integration worktree, once."""
        add_worktree(self.repo, self.integration, self.run_branch, start)

    def open_subtask(self, subtask_id: str, reopen: int = 0) -> Path:
        """The subtask's worktree, created from the run branch's head if new."""
        path = self.subtask_worktree(subtask_id, reopen)
        add_worktree(self.repo, path, self.subtask_branch(subtask_id, reopen), self.run_branch)
        return path


#: Names that stand, in the start check, for the ones only a plan gives: a module, its subtask,
#: a node and an export. A rule that drops a kind of file or a folder drops these; one written for
#: a single name is not seen.
_ANY_MODULE = "modules/module"
_ANY_SUBTASK = "module-000000"
_ANY_NODE = "mechanical.part"
_ANY_EXPORT = "part"


def committed_paths(library: Iterable[Path]) -> list[str]:
    """The paths the harness commits to a run's branches in the target, as known before its plan.

    ``library`` are the files decomposition puts in: the curated content and the series writer.
    With them, the specifications and interface contracts, what a session hands over beneath
    ``.physgate`` (node proposals, disputes, find records, the completion declaration), the closing
    record, and a module's exports, one of each kind. A file whose name the plan gives is stood
    for by one of its form.
    """
    nodes = (CONTRACTS_DIR, str(PROPOSALS), DISPUTES_DIR, FIND_DIR)
    return [
        *sorted(path.as_posix() for path in library),
        f".physgate/specs/{_ANY_SUBTASK}.md",
        *(f"{directory}/{_ANY_NODE}.json" for directory in nodes),
        DECLARATION_PATH,
        CLOSING_RECORD_PATH,
        *(f"{_ANY_MODULE}/{EXPORTS_DIR}/{_ANY_EXPORT}{suffix}" for suffix in EXPORT_SUFFIXES),
    ]


def require_nothing_ignored(repo: Path, commit: str, library: Iterable[Path]) -> None:
    """Refuse a target whose ignore rules would leave a file of the harness's out of a commit.

    The harness stages with ``git add``, which passes over an ignored file without a word: a run
    started there loses its series writer, its contracts or its sessions' proposals, and shows it
    only once its calls are paid. Asked at ``commit``, which the run branch starts from.

    Raises:
        RunStateError: a rule leaves one out; each path is named with the rule and its place.
        GitError: as :func:`~physgate.orchestrator.git.ignored_paths`.
    """
    dropped = ignored_paths(repo, commit, committed_paths(library))
    if dropped:
        msg = (
            "the target's ignore rules would leave files the harness commits out of the run; "
            "commit a change to the rules in the target, then decompose again. A later line takes "
            "a path back only where no folder above it is ignored: for the harness's own folder "
            "add !.physgate/ and then !.physgate/** at the end"
        )
        raise RunStateError(
            msg,
            target=str(repo),
            ignored="; ".join(f"{one.path} by {one.rule} ({one.where})" for one in dropped),
        )


def attempt_message(subtask_id: str, attempt: int, session_id: str) -> str:
    """The template every attempt commit's message is: no text an agent wrote is one."""
    return (
        f"Attempt {attempt} of subtask {subtask_id}\n\n"
        f"Committed by the orchestrator at the end of session {session_id}.\n"
    )


def attempt_head(worktree: Path, *, repo: Path) -> tuple[str, str] | None:
    """The commit at the worktree's head and its message, or ``None`` if it has no commit."""
    admin = verified_git_dir(worktree, linked=True, common=common_dir(repo))
    try:
        shown = git(worktree, "log", "-1", "--format=%H%x00%B", git_dir=admin)
    except GitError:
        return None
    commit, _, message = shown.partition("\0")
    return commit.strip(), message.rstrip("\n") + "\n"


def commit_attempt(
    worktree: Path,
    subtask_id: str,
    attempt: int,
    session_id: str,
    *,
    repo: Path,
    replaces: str | None = None,
    stage: bool = True,
    identity: tuple[int, int] | None = None,
) -> str:
    """The orchestrator's commit of whatever a session left in its worktree.

    The message is a template. No text an agent wrote becomes a commit message. ``repo`` is the
    repository the worktree was made in: the worktree's admin directory must belong to it.
    ``replaces`` is this attempt's commit at the worktree's head from a session whose end was
    never recorded: the new commit takes its place, on its parent, so the attempt has one commit.

    The session's scratch folder and bytecode are never part of the attempt
    (:mod:`~physgate.orchestrator.left_out`): removed from the worktree first, and left out of
    what is staged, so the commit holds neither even where a removal failed.

    ``stage`` off is for a session whose end clearing was not complete (a directory that cannot
    be listed among what it left): the commit stages nothing and holds the head's tree, so the
    attempt still has its commit, and its change check refuses it in fixed words.

    ``identity`` is the worktree's device and inode at its session's start: where its path no
    longer leads to that directory, before the commit or after it, the commit is refused (git
    names a worktree by its path, so the look after says whether it acted on the session's).

    Raises:
        GitError: as the commit does; or the worktree's path is not the session's directory.
    """
    message = attempt_message(subtask_id, attempt, session_id)
    clear_left_out(worktree, repo=repo, identity=identity)
    if not worktree_held(worktree, identity):
        raise GitError(WORKTREE_NOT_HELD, worktree=str(worktree))
    made = commit_all(
        worktree,
        message,
        linked=True,
        common=common_dir(repo),
        replaces=replaces,
        leave_out=LEFT_OUT_OF_THE_COMMIT,
        stage=stage,
    )
    if not worktree_held(worktree, identity):
        raise GitError(WORKTREE_NOT_HELD, worktree=str(worktree), made=made)
    return made


def write_scope_violations(
    repo: Path,
    base: str,
    commit: str,
    module_dir: str,
    *,
    declares: bool = False,
    disputes: bool = False,
    git_dir: GitDir | None = None,
    export_scale: int = 1,
    finds: frozenset[str] = frozenset(),
) -> list[str]:
    """Every change from ``base`` to ``commit`` outside the attempt's own scope.

    ``finds``: the nodes whose find record (:mod:`~physgate.orchestrator.find`) the session was
    told to write (a run at level 5 with parts, the session's own parts). Such a record is in
    scope, written as a regular file or removed, and one that does not hold to its schema is
    named with why. A find record of any other node, written or removed, is out of scope, as is
    every find record of a session told of none.

    ``export_scale`` is the run's ``limits.export_scale``: each export cap, the module's total
    and its file count times it, one where the run names none.

    In scope: regular files and executables under ``module_dir``, regular files that
    are node proposals, for an attempt of the role that owns completion
    (``declares``) the completion declaration as a regular file, and for an attempt of
    a role that may dispute (``disputes``) a regular file in the disputes directory,
    which the change check reads as a dispute, directly in it. Out of scope: a name that is not
    UTF-8, any
    other path, and a symbolic link or a submodule anywhere, since either can point
    outside the module. ``git_dir`` is the repository's verified git directory, if the
    caller has one.

    Out of scope inside the module too: compiled Python, a ``.pyc`` file or anything beneath a
    ``__pycache__`` directory, in any case (:data:`BYTECODE_IN_MODULE`): the orchestrator's
    commit leaves bytecode out, so only a session that staged or committed it itself puts it in
    a commit, and the interpreter would run it in place of the source the review reads. And what
    a build left there. The commit holds everything
    a session left in its worktree, so a build that wrote into the module would put its tree
    into the attempt, the review's diff and the run branch. A file the commit adds or changes
    beneath a build directory (:data:`BUILD_DIRECTORIES`) is named by that directory, once,
    with the number of files; a built file elsewhere (:data:`BUILD_SUFFIXES`) is named by its
    path, the first :data:`MAX_ARTEFACTS_NAMED` of them. Names are matched in any case.
    Removing one is in scope: that is the repair.

    So is a misplaced or malformed export (``exports``): a file with an export suffix anywhere
    in the module but directly in its exports folder (save a table or netlist, which there is
    the role's own, :data:`OWN_OUTSIDE_THE_FOLDER`, unless it lies in a folder named like the
    exports folder ignoring case, :data:`LOOK_ALIKE_FOLDER`), anything in that folder that is
    no export,
    an export over its kind's cap (:data:`~physgate.orchestrator.exports.EXPORT_CAPS`) or whose
    bytes are not what its suffix says, a binary STL with a header or attribute byte its writer
    does not write (``exports.FreeText``), and exports holding more than
    :data:`~physgate.orchestrator.exports.MAX_MODULE_EXPORT_BYTES` together in the module after
    the attempt, or a module whose exports folder holds more than
    :data:`~physgate.orchestrator.exports.MAX_MODULE_EXPORTS` files then: judged first, from one
    listing, so no export of such a folder is read. Misplaced files are named in git's order,
    then the exports' bytes, read from the commit. An attempt that passes holds only exports the
    review packet may show by size, sha256 and summary.
    """
    module = _module_path(module_dir)
    found: list[str] = []
    trees: dict[str, int] = {}
    built: list[str] = []
    exports_dir = module / EXPORTS_DIR
    exported: list[str] = []
    for change in changes_between(repo, base, commit, git_dir=git_dir):
        escaped = utf8_name(change.path)
        if escaped is not None:
            # First, so no later rule and no line ever holds a name no reader can decode.
            found.append(f"{escaped} (not a UTF-8 name)")
            continue
        mode = change.new_mode if change.new_mode != _ABSENT else change.old_mode
        if mode not in (_REGULAR, "100755"):
            found.append(f"{change.path} (not a regular file)")
            continue
        path = PurePosixPath(change.path)
        if path.is_relative_to(module):
            if change.new_mode != _ABSENT:
                tree = _build_directory(path, len(module.parts))
                if path.name.casefold().endswith(".pyc") or any(
                    part.casefold() == "__pycache__" for part in path.parts[len(module.parts) :]
                ):
                    found.append(f"{change.path} ({BYTECODE_IN_MODULE})")
                elif tree is not None:
                    trees[tree] = trees.get(tree, 0) + 1
                elif path.name.casefold().endswith(BUILD_SUFFIXES):
                    built.append(change.path)
                elif (misplaced := _misplaced_export(path, exports_dir)) is not None:
                    found.append(f"{change.path} ({misplaced})")
                elif path.parent == exports_dir:
                    exported.append(change.path)
            continue
        if _PROPOSAL.fullmatch(change.path) and change.new_mode in (_REGULAR, _ABSENT):
            continue
        if declares and change.path == DECLARATION_PATH and change.new_mode == _REGULAR:
            continue
        if disputes and path.parent == DISPUTES and change.new_mode in (_REGULAR, _ABSENT):
            continue
        own_find = is_find_path(change.path) and path.stem in finds
        if own_find and change.new_mode in (_REGULAR, _ABSENT):
            if change.new_mode == _REGULAR:
                try:
                    parse(
                        git_blob(repo, f"{commit}:{change.path}", git_dir=git_dir), node=path.stem
                    )
                except FindRecordError as exc:
                    found.append(f"{change.path} (not a find record: {str(exc)[:200]})")
            continue
        found.append(f"{change.path} (outside {module_dir})")
    # Both in the order git lists changes, which is by path.
    found += [f"{tree}/ ({BUILD_DIRECTORY}, {count} files)" for tree, count in trees.items()]
    found += [f"{path} ({BUILD_ARTEFACT})" for path in built[:MAX_ARTEFACTS_NAMED]]
    if len(built) > MAX_ARTEFACTS_NAMED:
        rest = len(built) - MAX_ARTEFACTS_NAMED
        found.append(f"{module_dir} ({rest} more built files, not named)")
    if exported:
        found += _export_bytes_problems(
            repo, commit, exported, exports_dir, git_dir, scale=export_scale
        )
    return found


def _module_path(module_dir: str) -> PurePosixPath:
    module = PurePosixPath(module_dir)
    if module.is_absolute() or ".." in module.parts or not module.parts:
        msg = "a module directory is a relative path inside the repository"
        raise GitError(msg, module_dir=module_dir)
    return module


def _in_a_look_alike(path: PurePosixPath, exports_dir: PurePosixPath) -> bool:
    """Whether a folder of the module that ``path`` lies in is named like the exports folder.

    Compared ignoring case, at any depth beneath the module: on a checkout whose file system
    ignores case, ``Exports/`` is the exports folder itself to every program that writes there.
    """
    module = exports_dir.parent
    folders = path.parts[len(module.parts) : -1]
    return any(folder.casefold() == EXPORTS_DIR.casefold() for folder in folders)


def _misplaced_export(path: PurePosixPath, exports_dir: PurePosixPath) -> str | None:
    """Why a file the attempt wrote in its module is no admissible export, if it is not."""
    if exports_dir not in path.parents:
        if path.name.casefold().endswith(OWN_OUTSIDE_THE_FOLDER):
            return LOOK_ALIKE_FOLDER if _in_a_look_alike(path, exports_dir) else None
        if path.name.casefold().endswith(SHOWN_IN_FULL):
            return CIRCUIT_SUFFIX_OUTSIDE
        return EXPORT_OUTSIDE if path.name.casefold().endswith(EXPORT_SUFFIXES) else None
    if path.parent != exports_dir or not is_export(str(path)):
        return NOT_AN_EXPORT
    return None


def _export_bytes_problems(  # noqa: PLR0913 - the commit's exports and the run's scale
    repo: Path,
    commit: str,
    paths: list[str],
    exports_dir: PurePosixPath,
    git_dir: GitDir | None,
    *,
    scale: int = 1,
) -> list[str]:
    """Each export of ``paths`` too big or not its kind; then the module's total, if over.

    A folder holding more files than :data:`~physgate.orchestrator.exports.MAX_MODULE_EXPORTS`
    is refused for that alone, before any of its files is read.
    """
    count, total = _module_exports(repo, commit, exports_dir, git_dir)
    if count > MAX_MODULE_EXPORTS * scale:
        return [
            f"{exports_dir}/ (the module's exports folder holds {count} files, over "
            f"{MAX_MODULE_EXPORTS * scale})"
        ]
    found = []
    for path in paths:
        problem, _ = _export_read(repo, f"{commit}:{path}", path, git_dir, scale=scale)
        if problem is not None:
            found.append(f"{path} ({problem})")
    if total > MAX_MODULE_EXPORT_BYTES * scale:
        found.append(
            f"{exports_dir}/ (the module's exports hold {total} bytes, over "
            f"{MAX_MODULE_EXPORT_BYTES * scale})"
        )
    return found


def _export_read(
    repo: Path, spec: str, path: str, git_dir: GitDir | None, *, scale: int = 1
) -> tuple[str | None, bytes]:
    """Why the export ``spec`` names may not stand, or ``None``; and the bytes read.

    The size comes from git's objects first, so a file far over the cap is never read whole;
    the bytes are read as git holds them, never decoded.
    """
    size = int(git(repo, "cat-file", "-s", spec, objects_only=True, git_dir=git_dir))
    cap = cap_of(path, scale)
    if size > cap:
        return export_too_big(cap), b""
    body = git_blob(repo, spec, git_dir=git_dir)
    found = free_text(path, body)
    if found is None:
        return EXPORT_INVALID, body
    if found.header or found.attributes:
        return EXPORT_STL_OWN_BYTES, body
    return None, body


def _module_exports(
    repo: Path, commit: str, exports_dir: PurePosixPath, git_dir: GitDir | None
) -> tuple[int, int]:
    """How many files ``exports_dir`` holds at ``commit``, and their bytes, as git lists them.

    Only files count: a submodule entry has no size here, and is refused by its mode.
    """
    listed = git(
        repo, "ls-tree", "-r", "-l", "-z", commit, "--", f"{exports_dir}/",
        objects_only=True, git_dir=git_dir, errors="surrogateescape",
    )  # fmt: skip
    count = total = 0
    for entry in listed.split("\0"):
        fields = entry.partition("\t")[0].split()
        if len(fields) == _LS_TREE_FIELDS and fields[1] == "blob":
            count += 1
            total += int(fields[3])
    return count, total


def admitted_exports(
    repo: Path,
    base: str,
    commit: str,
    module_dir: str,
    *,
    git_dir: GitDir | None = None,
    export_scale: int = 1,
) -> tuple[AdmittedExport, ...]:
    """Each side of each export change from ``base`` to ``commit`` the commit-time rule admits.

    For the review packet, which shows such a side as one line in place of its bytes. A side is
    admitted when its path is an export directly in the module's own exports folder
    (``exports.is_export``), it is a regular file there, within its kind's cap
    (:data:`~physgate.orchestrator.exports.EXPORT_CAPS`), and its bytes are what its suffix
    says; each is named by its path and the sha256 of its bytes. The side before a change or a
    removal is the run branch's, which only an admitted attempt put there, held to the same
    conditions again. Nothing is admitted in a module whose exports hold more than
    :data:`~physgate.orchestrator.exports.MAX_MODULE_EXPORT_BYTES` together at ``commit``.
    Nor is a side whose free text passes the budget (``exports.FreeText.summarised``): the
    review shows it in full, and the change check refuses the attempt if a line of it is too
    long to show. Nor is a text export of a circuit (``exports.SHOWN_IN_FULL``), ever: the
    review shows it in git's diff, as every other committed file a role writes.
    Nor in one whose exports folder holds more than
    :data:`~physgate.orchestrator.exports.MAX_MODULE_EXPORTS` files.
    Sorted by path, then digest. Called once :func:`write_scope_violations` found nothing.
    """
    exports_dir = _module_path(module_dir) / EXPORTS_DIR
    count, total = _module_exports(repo, commit, exports_dir, git_dir)
    if count > MAX_MODULE_EXPORTS * export_scale or total > MAX_MODULE_EXPORT_BYTES * export_scale:
        return ()
    found: set[tuple[str, str]] = set()
    for change in changes_between(repo, base, commit, git_dir=git_dir):
        if utf8_name(change.path) is not None or not is_export(change.path):
            continue
        if PurePosixPath(change.path).parent != exports_dir:
            continue
        for side, mode in ((base, change.old_mode), (commit, change.new_mode)):
            if mode not in (_REGULAR, "100755"):
                continue
            problem, body = _export_read(
                repo, f"{side}:{change.path}", change.path, git_dir, scale=export_scale
            )
            told = free_text(change.path, body)
            if problem is None and told is not None and told.summarised:
                found.add((change.path, hashlib.sha256(body).hexdigest()))
    return tuple(AdmittedExport(path=path, sha256=digest) for path, digest in sorted(found))


def _build_directory(path: PurePosixPath, module_depth: int) -> str | None:
    """The outermost build directory inside the module that ``path`` lies beneath, if any."""
    parts = path.parts
    for depth in range(module_depth, len(parts) - 1):
        if parts[depth].casefold() in BUILD_DIRECTORIES:
            return "/".join(parts[: depth + 1])
    return None


def merge_message(
    subtask_id: str,
    attempt: int,
    commit: str,
    gate: str,
    review: str,
    *,
    approved_by: tuple[str, str, str] | None = None,
) -> str:
    """The merge commit's message, from a template.

    ``approved_by`` is who approved the attempt from the queue, the item and the digest of the
    item line they were shown (ARCH-133). Who decided is quoted as JSON, so a name that holds a
    line break cannot add a line of its own to the message.
    """
    text = (
        f"Merge subtask {subtask_id}, attempt {attempt}\n\n"
        f"Gate: {gate}. Review: {review}. Checked commit: {commit}.\n"
    )
    if approved_by is not None:
        who, item, shown = approved_by
        text += f"Approved by {json.dumps(who)} on queue item {item}, as shown ({shown}).\n"
    return text


class GitMerger:
    """The loop's merge port over a run's git layout."""

    def __init__(self, run: RunGit, *, removal_timeout_s: float) -> None:
        """Merge into ``run``'s run branch, which must already exist.

        ``removal_timeout_s`` bounds one worktree removal; on the server's network
        volume one removal was measured at 266 s, and a removal must never stall a run.
        """
        self._run = run
        self._removal_timeout_s = removal_timeout_s

    def merge(
        self,
        subtask_id: str,
        attempt: int,
        attempt_commit: str,
        message: str,
        reopen: int = 0,
        contracts: Mapping[str, str] | None = None,
        records: Mapping[str, str] | None = None,
    ) -> str:
        """Merge exactly ``attempt_commit`` into the run branch and return the merge.

        The merge commit's parents are the run branch and ``attempt_commit``; its tree is the
        merged tree without the disputes directory, with each of ``contracts`` (an interface's
        contract file, by path under the interfaces directory) holding the bytes given: the
        revisions the attempt followed, so later sessions read them, and with ``records`` (the
        closing record's one path only) holding the bytes given.

        Raises:
            MergeRefusedError: the subtask's branch no longer points at the checked
                commit, so what would be merged is not what was checked.
            MergeConflictError: the merge did not apply cleanly; it was aborted.
        """
        run = self._run
        branch = run.subtask_branch(subtask_id, reopen)
        pinned = verified_git_dir(run.repo, linked=False)
        if (
            not branch_exists(run.repo, branch, git_dir=pinned)
            or head_of(run.repo, branch, git_dir=pinned) != attempt_commit
        ):
            msg = "the subtask's branch is not at the commit that was checked"
            raise MergeRefusedError(msg, subtask=subtask_id, checked=attempt_commit)
        base = merge_base(run.repo, run.run_branch, attempt_commit, git_dir=pinned)
        already = merges_of(run.repo, run.run_branch, base, git_dir=pinned).get(attempt_commit)
        if already is not None:
            return already
        admin = verified_git_dir(run.integration, linked=True, common=common_dir(run.repo))
        disputed = git(
            run.repo, "ls-tree", "--name-only", attempt_commit, "--", DISPUTES_DIR,
            objects_only=True, git_dir=pinned,
        )  # fmt: skip
        rewritten = dict(contracts or {})
        for path in rewritten:
            if PurePosixPath(path).parent != PurePosixPath(CONTRACTS_DIR) or not path.endswith(
                ".json"
            ):
                msg = "a merge rewrites interface contract files only"
                raise MergeRefusedError(msg, subtask=subtask_id, path=path)
        for path in records or {}:
            if path != CLOSING_RECORD_PATH:
                msg = "a merge writes the closing record only"
                raise MergeRefusedError(msg, subtask=subtask_id, path=path)
        rewritten.update(records or {})
        try:
            if (disputed or rewritten) and self._mid_merge_of(attempt_commit, admin):
                # A process killed between the calls left this very merge in progress: it is
                # finished, never aborted, so the run does not halt on a conflict no one had.
                if disputed:
                    git(run.integration, "rm", "-r", "-q", "-f", "--ignore-unmatch", "--",
                        DISPUTES_DIR, git_dir=admin)  # fmt: skip
                self._write_contracts(rewritten, admin)
                git(run.integration, "commit", "--no-edit", git_dir=admin)
            elif disputed or rewritten:
                git(
                    run.integration, "merge", "--no-ff", "--no-commit", "-m", message,
                    attempt_commit, git_dir=admin,
                )  # fmt: skip
                if disputed:
                    git(run.integration, "rm", "-r", "-q", "-f", "--", DISPUTES_DIR,
                        git_dir=admin)  # fmt: skip
                self._write_contracts(rewritten, admin)
                git(run.integration, "commit", "--no-edit", git_dir=admin)
            else:
                git(
                    run.integration, "merge", "--no-ff", "--no-edit", "-m", message,
                    attempt_commit, git_dir=admin,
                )  # fmt: skip
        except GitError as exc:
            git(run.integration, "merge", "--abort", check=False, git_dir=admin)
            msg = "an accepted attempt did not merge cleanly"
            raise MergeConflictError(
                msg, subtask=subtask_id, commit=attempt_commit, stderr=exc.context.get("stderr", "")
            ) from None
        # Through the admin directory the merge ran in: the pointer is not read again.
        return head_of(run.integration, "HEAD", git_dir=admin)

    def _write_contracts(self, contracts: Mapping[str, str], admin: GitDir) -> None:
        """Write each contract file, and the closing record, into the merge in progress."""
        if not contracts:
            return
        for path, text in sorted(contracts.items()):
            target = self._run.integration / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(text.encode("utf-8"))
        git(self._run.integration, "add", "--", *sorted(contracts), git_dir=admin)

    def _mid_merge_of(self, attempt_commit: str, admin: GitDir) -> bool:
        """Whether the integration worktree is mid-merge of exactly ``attempt_commit``.

        Only from the run branch's head: the loop holds the branch to where the run left it just
        before every merge, so a merge in progress from anywhere else, or of any other commit, is
        no merge of this run's and is aborted as before.
        """
        run = self._run
        found = git(run.integration, "rev-parse", "-q", "--verify", "MERGE_HEAD",
                    check=False, git_dir=admin).strip()  # fmt: skip
        if found != attempt_commit:
            return False
        pinned = verified_git_dir(run.repo, linked=False)
        here = head_of(run.integration, "HEAD", git_dir=admin)
        return here == head_of(run.repo, run.run_branch, git_dir=pinned)

    def run_branch_moved(self, expected: str, pending: str | None) -> str | None:
        """Why the run branch is not at ``expected``, or ``None``.

        Read through git, so a ref moved in ``packed-refs`` is seen as well as a
        loose one. A merge of exactly ``pending`` onto ``expected`` is accepted: it
        is the merge a killed process made and did not record.
        """
        run = self._run
        pinned = verified_git_dir(run.repo, linked=False)
        head = head_of(run.repo, run.run_branch, git_dir=pinned)
        if head == expected:
            return None
        if pending is not None:
            # The commit's own parents, read through the clean object store: a ``shallow``
            # or graft file in the repository would otherwise hide or replace them.
            parents = git(
                run.repo, "rev-list", "--parents", "-n", "1", head,
                objects_only=True, git_dir=pinned,
            ).split()[1:]  # fmt: skip
            if parents == [expected, pending]:
                return None
        return (
            f"the run branch {run.run_branch} is at {head}, not at {expected}, "
            "where this run last left it"
        )

    def remove_worktree(self, subtask_id: str, reopen: int = 0) -> WorktreeRemoval:
        """Remove a subtask's worktree with ``git worktree remove``, never forced.

        The branch stays, and so does everything under the run directory but the
        worktree. A removal git refuses (a modified or untracked file, a lock) is
        reported and left as it is. Never raises.
        """
        path = self._run.subtask_worktree(subtask_id, reopen)
        if not path.exists():
            return WorktreeRemoval(path=str(path), outcome="absent", seconds=0.0, detail=None)
        try:
            pinned = verified_git_dir(self._run.repo, linked=False)
        except GitError as exc:
            detail = f"{exc}: the repository's git directory did not verify"
            return WorktreeRemoval(path=str(path), outcome="refused", seconds=0.0, detail=detail)
        code, stderr, seconds = git_timed(
            self._run.repo, "worktree", "remove", str(path),
            timeout=self._removal_timeout_s, git_dir=pinned,
        )  # fmt: skip
        if code is None:
            detail = f"no answer within {self._removal_timeout_s:g} s"
            return WorktreeRemoval(
                path=str(path), outcome="timed_out", seconds=seconds, detail=detail
            )
        if code != 0:
            return WorktreeRemoval(
                path=str(path), outcome="refused", seconds=seconds, detail=stderr or f"exit {code}"
            )
        return WorktreeRemoval(path=str(path), outcome="removed", seconds=seconds, detail=None)

    def review_base(self, attempt_commit: str) -> str:
        """Where the attempt left the run branch: the commit its review diffs against."""
        run = self._run
        pinned = verified_git_dir(run.repo, linked=False)
        return merge_base(run.repo, run.run_branch, attempt_commit, git_dir=pinned)

    def _module_blobs(self, attempt_commit: str, module_dir: str) -> list[tuple[str, str, int]]:
        """The regular files under ``module_dir`` at the commit, each as (name, object id, size)."""
        run = self._run
        pinned = verified_git_dir(run.repo, linked=False)
        listing = git(
            run.repo, "ls-tree", "-r", "-l", "-z", "--full-tree", attempt_commit, "--",
            f":(literal){module_dir}/",
            objects_only=True, git_dir=pinned, errors="surrogateescape",
        )  # fmt: skip
        blobs: list[tuple[str, str, int]] = []
        for entry in listing.split("\0"):
            meta, _, name = entry.partition("\t")
            found = meta.split()
            if len(found) != 4 or found[0] not in ("100644", "100755") or found[1] != "blob":
                continue
            blobs.append((name, found[2], int(found[3])))
        return blobs

    def module_text(self, attempt_commit: str, module_dir: str) -> str:
        """Every regular file under ``module_dir`` as ``attempt_commit`` holds it, as one text.

        Read from git's objects at the commit, never from a worktree, so a file the attempt left
        alone counts as much as one it changed. A path is whatever bytes the commit names (git
        lists it unquoted, so a non-ASCII name is read as it is); a link, a submodule and a file
        over :data:`MODULE_FILE_BYTES` are left out (:meth:`module_unread` names the last), and
        bytes that are not UTF-8 read as the replacement character.
        """
        run = self._run
        pinned = verified_git_dir(run.repo, linked=False)
        texts: list[str] = []
        for _name, oid, size in self._module_blobs(attempt_commit, module_dir):
            if size > MODULE_FILE_BYTES:
                continue
            raw = git_bytes(run.repo, "cat-file", "blob", oid, objects_only=True, git_dir=pinned)
            texts.append(raw.decode("utf-8", errors="replace"))
        return "\n".join(texts)

    def module_unread(self, attempt_commit: str, module_dir: str) -> tuple[str, ...]:
        """The files under ``module_dir`` that :meth:`module_text` did not read: over the bound."""
        return tuple(
            name
            for name, _oid, size in self._module_blobs(attempt_commit, module_dir)
            if size > MODULE_FILE_BYTES
        )

    def artefact_diff(self, attempt_commit: str) -> str:
        """The attempt's patch against where it left the run branch, without its disputes.

        A dispute's reason is its session's text: a person reads it on the record, not here.
        """
        run = self._run
        pinned = verified_git_dir(run.repo, linked=False)
        base = merge_base(run.repo, run.run_branch, attempt_commit, git_dir=pinned)
        excluded = f":(exclude){DISPUTES_DIR}"
        return diff_text(run.repo, base, attempt_commit, excluded, git_dir=pinned)
