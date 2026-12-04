"""What a hook knows about the session it guards.

The configuration is written by the spawner, outside the session's worktree,
next to a settings file that Claude Code reads once at start and does not
re-read. Every hook command line in that settings file carries the sha256 of
the configuration's bytes, and a hook refuses when the file no longer matches.

That arrangement is measured, not assumed. With a settings file inside the
worktree loaded, a single write of ``disableAllHooks`` into it switched every
hook off for the rest of the session, and an ``env`` block written the same way
changed the environment every hook saw. With no worktree settings loaded and the
hooks in a file passed by flag, neither write changed anything. So nothing that
decides a refusal is read from the worktree or from a variable the session can
set.
"""

from __future__ import annotations

import hashlib
from typing import Annotated, Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

#: A session is spawned as one of these. ``role`` is a domain agent writing one
#: module; ``reviewer`` judges and does not write; ``orchestrator`` is a harness
#: session run by the orchestrator itself. ``baseline`` is the evaluation's raw coding
#: agent, the arm the harness is measured against (ARCH-143): it keeps only what guards
#: the evaluation itself (the held-out tier, the frozen experiments) and what keeps the
#: session from undoing those two, and none of the harness's design discipline.
#: ``researcher`` is the one session that reads the web (ARCH-021): it reads only what it is
#: given, runs no command, writes only its own findings, and every web call it makes is judged
#: against the run's block lists before it leaves. None of the five writes the gate.
Profile = Literal["role", "reviewer", "orchestrator", "baseline", "researcher"]

#: The profiles that read only beneath the directories they are given (``read_roots``).
READ_ROOT_PROFILES = ("reviewer", "researcher")

#: Claude Code's own timeout must fire later than the hook's watchdog, and with
#: room to spare: when Claude Code's timeout fires first, the tool runs.
WATCHDOG_MARGIN_SECONDS = 10

AbsolutePath = Annotated[str, StringConstraints(min_length=2, pattern=r"^/")]


class Installation(BaseModel):
    """Where the hook code runs from. Outside every worktree, and protected.

    ``base_prefix`` is the interpreter's own installation, standard library
    included. A virtual environment's interpreter is a link to it, and every hook
    imports from it, so a session that could edit it could run code inside every
    hook. It is not a theoretical path: on the development machine that library
    was measured to be writable by the user the sessions run as.
    """

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    interpreter: AbsolutePath
    package_dir: AbsolutePath
    environment_root: AbsolutePath
    base_prefix: AbsolutePath


#: How the sentinel treats a protected root after a call:
#: ``revert`` puts back anything that changed; ``journal`` checks that the bytes
#: already there are unchanged and leaves appends to the store's own guard,
#: because the orchestrator appends legitimately while sessions run; ``halt``
#: refuses every later call, because the code the hooks run from changed and
#: nothing it decides can be trusted; ``log`` records a change that another
#: process may make legitimately; ``record`` compares an append-only record the
#: orchestrator holds open and never writes it: a change is reported and the call
#: refused, and the orchestrator, which knows what it wrote, refuses on it; ``none``
#: leaves the root to the layers that refuse writes before they happen, because the
#: hooks or Claude Code write it.
Watch = Literal["revert", "journal", "halt", "log", "record", "none"]

#: Who may read a protected root, as far as the OS layer is concerned (``ProtectedRoot.reads``).
Reads = Literal["open", "shell_denied", "denied"]


class ProtectedRoot(BaseModel):
    """A path no agent tool may write, the reason the agent is given, and how it is watched.

    ``exceptions`` names paths beneath ``path`` that are not protected by this
    root after all — the one case this needs is a writable subdirectory inside
    an otherwise wholly protected tree (``knowledge/staging/`` inside
    ``knowledge/``), so a session can still write there without the matcher
    needing to enumerate every other, currently-existing entry instead. Empty
    by default: most roots have none.
    """

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    path: AbsolutePath
    reason: Annotated[str, StringConstraints(min_length=1)]
    watch: Watch
    exceptions: tuple[AbsolutePath, ...] = ()
    #: Who may read it, as far as the OS layer is concerned. ``open``: anyone.
    #: ``shell_denied``: no shell command, because it holds what the session's runtime
    #: keeps (a credential, another session's files); the runtime itself reads it outside
    #: the sandbox. ``denied``: no shell command and no file tool, because no session reads
    #: it at all (the hooks' own records among them, which the hooks read in their own
    #: processes, outside every tool call and the sandbox).
    reads: Reads = "open"
    #: Files beneath a root no tool reads that the session is given to read after all, inside the
    #: run's session directories (integration's issued state). Held exactly: a link there, or a
    #: file with a second name, is not one of them. Empty by default.
    read_exceptions: tuple[AbsolutePath, ...] = ()
    #: Whether the OS layer leaves shell writes to it alone: ``allowed`` only for a root
    #: that a script legitimately writes and whose contents something else judges (the
    #: series outbox, whose records the collector checks). The hooks still refuse every
    #: tool write to it.
    shell_writes: Literal["denied", "allowed"] = "denied"


class WorktreeIdentity(BaseModel):
    """The worktree's directory as the session was installed in it: its device and inode.

    A hook holds the worktree's path to it before anything else, so a path renamed away and a
    link or another directory left at it is no worktree of the session's (every rule that opens
    "the worktree" names it by its path).
    """

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    device: Annotated[int, Field(ge=0)]
    inode: Annotated[int, Field(ge=0)]


class ExperimentRule(BaseModel):
    """Which files under an experiments directory are frozen.

    A whole experiment directory is frozen once a result file exists anywhere
    beneath it, and a criteria file is frozen from the moment it exists. Nothing
    else under the directory is: code evolves, and only what the thesis's
    measurements rest on is held still.
    """

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    root: AbsolutePath
    frozen_marker: Annotated[str, StringConstraints(min_length=1)]
    always_frozen_name: Annotated[str, StringConstraints(min_length=1)]


class WebBlockList(BaseModel):
    """One block list a researcher's web calls are judged against: its file, table and digest.

    The file is read where it lies, at each web call, and held to the digest taken when the
    session was installed: a list changed since refuses every web call. Nothing of its content
    is written into the configuration or the settings.
    """

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    path: AbsolutePath
    table: Annotated[str, StringConstraints(min_length=1)]
    sha256: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]


class WebRules(BaseModel):
    """What a researcher's web calls are held to, fixed when the session is installed."""

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    #: The recording proxy every fetch goes through, as ``host:port``; never its credential.
    proxy: Annotated[str, StringConstraints(min_length=1)]
    #: The certificate authority the proxy answers with, as the binary is told to trust it.
    ca_file: AbsolutePath
    #: The one host the binary reaches without the proxy: the run's model endpoint.
    no_proxy: Annotated[str, StringConstraints(min_length=1)]
    #: The hosts the run itself talks to, refused to every web call with all beneath them:
    #: a fetch to one would leave without the proxy, unrecorded.
    endpoints: tuple[Annotated[str, StringConstraints(min_length=1)], ...]
    block_lists: tuple[WebBlockList, ...]
    #: The session's web record: the directory the hook writes one line per web call into,
    #: beside the recording proxy's lines and pages for the same session, where the research
    #: audit reads all three. It lies where the session neither reads nor writes.
    record: AbsolutePath


class SessionConfig(BaseModel):
    """Everything a hook needs to decide, fixed for the life of the session."""

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    profile: Profile
    role: str | None
    worktree: AbsolutePath
    own_branch: str | None
    store_root: AbsolutePath | None
    state_dir: AbsolutePath
    protected_roots: tuple[ProtectedRoot, ...]
    experiments: tuple[ExperimentRule, ...]
    held_out: tuple[AbsolutePath, ...]
    #: Evaluation corpora that carry their own answers: no session writes them, and
    #: a reviewer does not read them.
    answer_keys: tuple[AbsolutePath, ...]
    #: A reviewer's or a researcher's whole read allowance: it may read beneath these and
    #: nowhere else. Empty for every other profile, and never empty for those two.
    read_roots: tuple[AbsolutePath, ...]
    #: What only a reviewer reads, its rubric among it: no other session reads it,
    #: because an implementer that could read what its reviewer looks for could steer
    #: around it. Empty for a reviewer.
    review_material: tuple[AbsolutePath, ...]
    required_reading: tuple[AbsolutePath, ...]
    always_loaded: tuple[AbsolutePath, ...]
    token_ceiling: Annotated[int, Field(gt=0)]
    tools_allowed: tuple[str, ...]
    installation: Installation
    watchdog_seconds: Annotated[int, Field(gt=0)]
    hook_timeout_seconds: Annotated[int, Field(gt=0)]
    #: Whether each shell command runs under the survivor reaper (macOS with the OS layer),
    #: which ends every sandboxed command's output with its ``done`` line.
    survivor_reaper: bool
    #: Whether the installer wrote the OS layer's sandbox for this session, which the dispatcher
    #: asks for only where it judged the layer present. Inside it a shell command's read of the
    #: harness checkout is the layer's to deny; without it the hooks refuse a command that names
    #: one. Left out of the written configuration when false, so a session without the layer
    #: keeps its bytes, and a configuration without it reads as having none.
    os_layer: bool = False
    #: The worktree's device and inode when the session was installed. Every hook call holds the
    #: worktree's path to it first and refuses where it is no longer that directory, before the
    #: sentinel puts anything back through it. Left out of the written configuration where the
    #: worktree did not exist yet, and a configuration without it reads as having none.
    worktree_identity: WorktreeIdentity | None = None
    #: For a reviewer whose run allows compaction (ARCH-060): the required files read again in
    #: full after each compaction before any tool but Read (the rubric, ARCH-020), and what the
    #: session is told when it starts again after one, in place of its required reading. Both
    #: empty, and left out of the written configuration, for every other session.
    after_compaction: tuple[AbsolutePath, ...] = ()
    compaction_note: Annotated[str, StringConstraints(min_length=1)] | None = None
    #: What a researcher's web calls are held to. A researcher always has it and no other
    #: session does; left out of the written configuration where absent, so every other
    #: session keeps its bytes.
    web: WebRules | None = None

    @model_validator(mode="after")
    def _coherent(self) -> Self:
        if self.profile == "role" and not self.role:
            msg = "a role session must name its role"
            raise ValueError(msg)
        if (self.profile in READ_ROOT_PROFILES) != bool(self.read_roots):
            msg = (
                "a reviewer or a researcher reads only beneath its read roots, and only they "
                "have them"
            )
            raise ValueError(msg)
        if (self.profile == "researcher") != (self.web is not None):
            msg = "a researcher's web calls are held to its web rules, and only it has them"
            raise ValueError(msg)
        if self.profile == "reviewer" and self.review_material:
            msg = "a reviewer is not withheld what it reviews with"
            raise ValueError(msg)
        if self.watchdog_seconds + WATCHDOG_MARGIN_SECONDS > self.hook_timeout_seconds:
            msg = (
                f"the watchdog ({self.watchdog_seconds} s) must fire at least "
                f"{WATCHDOG_MARGIN_SECONDS} s before Claude Code's hook timeout "
                f"({self.hook_timeout_seconds} s); otherwise a hung hook lets the tool run"
            )
            raise ValueError(msg)
        why = compaction_refusal(
            self.profile, self.required_reading, self.after_compaction, self.compaction_note
        )
        if why is not None:
            raise ValueError(why)
        return self


def compaction_refusal(
    profile: str,
    required_reading: tuple[str, ...],
    after_compaction: tuple[str, ...],
    compaction_note: str | None,
) -> str | None:
    """Why the compaction fields do not fit the session, or ``None`` if they do.

    Only a reviewer reads again after a compaction, only what it must read anyway, and it is
    told the note exactly when it has something to read again.
    """
    if not after_compaction and compaction_note is None:
        return None
    if profile != "reviewer":
        return "only a reviewer reads again after a compaction"
    if (not after_compaction) or compaction_note is None:
        return "a reviewer is told the compaction note exactly when it reads again after one"
    if not set(after_compaction) <= set(required_reading):
        return "a file read again after a compaction is one of the required reading"
    return None


def digest(data: bytes) -> str:
    """The sha256 of ``data``, as the hook command line carries it."""
    return hashlib.sha256(data).hexdigest()


Event = Literal[
    "SessionStart", "PreToolUse", "PostToolUse", "PostToolUseFailure", "Stop", "SessionEnd"
]


class HookInput(BaseModel):
    """The part of Claude Code's event description the hooks rely on: the schema.

    Unknown fields are ignored rather than refused. This is the one boundary in
    the package that does not forbid extras, deliberately: the description is a
    vendor contract that gains fields between versions, and refusing an unknown
    field would turn a routine upgrade into a refusal of every tool call. The
    fields that are relied on are typed and required where the decision needs
    them.

    The hot path validates with :mod:`physgate.hooks.lean` instead, which a test
    holds to exactly this model.
    """

    model_config = ConfigDict(frozen=True, extra="ignore")

    session_id: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{1,128}$")]
    cwd: str
    hook_event_name: Event
    tool_name: str | None = None
    # Any: the shape of a tool's input and response is the tool's, and each
    # hook validates the part it reads.
    tool_input: dict[str, Any] | None = None
    tool_response: Any = None
    #: The call's own id on a tool event (the stream's ``tool_use.id``): what a recorded call is
    #: matched to the session's stream by.
    tool_use_id: str | None = None
    agent_id: str | None = None
    #: Why a tool call failed, on ``PostToolUseFailure``.
    error: str | None = None
    #: How the session started, on ``SessionStart``: ``compact`` after a compaction.
    source: str | None = None
