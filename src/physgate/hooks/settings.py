"""Generate a session's settings file and configuration, and nothing else.

The installed files are generated, never edited by hand, and a second run with
the same request writes the same bytes.

**Where the files go, and why.** Both files are written to a directory outside
the session's worktree, and the session is started with
``--setting-sources ""`` and ``--settings <that file>``. Measured on the pinned
Claude Code: when any settings file inside the worktree is loaded, one write of
``disableAllHooks`` into it switches every hook off for the rest of the session,
and an ``env`` block written the same way changes what every hook sees. With no
worktree settings loaded and the hooks in a file passed by flag, neither write
changes anything, and the flag file itself is not re-read when edited.

**Where the hook code runs from.** The interpreter and the package the hook
commands name belong to an installation outside every worktree, and both are
protected paths, together with the settings directory, the state directory, the
session's Claude configuration directory and the user-level Claude settings. A
role that could edit the code judging it, or the files telling that code who the
session is, would not be judged at all.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shlex
import stat
import sys
import urllib.parse
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

import physgate
from physgate.flags import Hooks
from physgate.hooks import shell_startup
from physgate.hooks.config import (
    READ_ROOT_PROFILES,
    AbsolutePath,
    ExperimentRule,
    Installation,
    Profile,
    ProtectedRoot,
    Reads,
    SessionConfig,
    Watch,
    WebBlockList,
    WebRules,
    WorktreeIdentity,
    digest,
)
from physgate.hooks.graph import COMPLETION_DIR, DISPUTES_DIR, PROPOSALS_DIR
from physgate.hooks.reasons import ANSWER_KEY_REASON as ANSWER_KEY_REASON
from physgate.hooks.reasons import CLAUDE_TEMP_REASON as CLAUDE_TEMP_REASON
from physgate.hooks.reasons import GATE_REASON as GATE_REASON
from physgate.hooks.reasons import GIT_USER_CONFIG_REASON as GIT_USER_CONFIG_REASON
from physgate.hooks.reasons import HARNESS_REASON as HARNESS_REASON
from physgate.hooks.reasons import HARNESS_TEMPS_REASON as HARNESS_TEMPS_REASON
from physgate.hooks.reasons import HELD_OUT_REASON as HELD_OUT_REASON
from physgate.hooks.reasons import HOME_CLAUDE_REASON as HOME_CLAUDE_REASON
from physgate.hooks.reasons import HOOK_STATE_REASON as HOOK_STATE_REASON
from physgate.hooks.reasons import KNOWLEDGE_REASON as KNOWLEDGE_REASON
from physgate.hooks.reasons import SENTINEL_APART_REASON as SENTINEL_APART_REASON
from physgate.hooks.reasons import SERIES_WRITER_REASON as SERIES_WRITER_REASON
from physgate.hooks.reasons import SESSION_TEMPS_REASON as SESSION_TEMPS_REASON
from physgate.hooks.reasons import SESSIONS_REASON as SESSIONS_REASON
from physgate.hooks.reasons import SHARED_TEMP_REASON as SHARED_TEMP_REASON
from physgate.hooks.reasons import SHELL_STARTUP_REASON as SHELL_STARTUP_REASON
from physgate.hooks.reasons import STORE_REASON as STORE_REASON
from physgate.hooks.reasons import TOOL_ENVIRONMENT_REASON as TOOL_ENVIRONMENT_REASON
from physgate.hooks.reasons import WITHHELD_REASON as WITHHELD_REASON
from physgate.hooks.reasons import WITHHELD_WHOLE_REASON as WITHHELD_WHOLE_REASON
from physgate.hooks.reasons import series_outbox_reason
from physgate.hooks.runtime import EVENTS, HookSpec
from physgate.oslayer import reaper_install
from physgate.oslayer.harness_temp import (
    earlier_parents,
    every_users_parents,
    harness_temps_root,
)
from physgate.oslayer.placement import machine_writable, placement_refusal
from physgate.oslayer.policy import NETWORK_UNENFORCED, sandbox_policy
from physgate.oslayer.probe import claude_temp_dirs, shared_temp_dirs
from physgate.oslayer.session_temp import OS_LAYER_TEMP_LIMIT as OS_LAYER_TEMP_LIMIT
from physgate.oslayer.session_temp import session_temps_root
from physgate.toolenv.register import load_register, server_tools

WATCHDOG_SECONDS = 5
HOOK_TIMEOUT_SECONDS = 30
SETTINGS_NAME = "settings.json"
CONFIG_NAME = "session-config.json"

#: The tools each profile may call. A closed list, so a tool this version of
#: Claude Code does not have yet is refused rather than missed. Opening one is a
#: decision with a test, never a default.
_TASK_LIST = ("TaskCreate", "TaskGet", "TaskList", "TaskUpdate")
PROFILE_TOOLS: Mapping[Profile, tuple[str, ...]] = {
    "role": ("Bash", "Edit", "NotebookEdit", "Read", "Write", *_TASK_LIST),
    # A reviewer reads, and answers once through the structured verdict tool. It writes
    # no file, so no tool that writes is on its list.
    "reviewer": ("Read", "StructuredOutput"),
    "orchestrator": ("Bash", "Edit", "NotebookEdit", "Read", "Write", *_TASK_LIST),
    # The raw agent gets exactly a role's tools: the comparison is with the same tools.
    "baseline": ("Bash", "Edit", "NotebookEdit", "Read", "Write", *_TASK_LIST),
    # A researcher reads what it is given and the web, and writes its findings. It runs no
    # command and edits nothing, so no tool that does either is on its list.
    "researcher": ("Read", "WebFetch", "WebSearch", "Write"),
}

#: The tool servers each profile's sessions may be offered, by their names in the register.
#: A role session and the raw agent get the identical set: the environment is the same for
#: every role, and the comparison is with the same tools. A reviewer and the orchestrator get
#: none.
_EVERY_SERVER = tuple(sorted(load_register().servers))
PROFILE_SERVERS: Mapping[Profile, tuple[str, ...]] = {
    "role": _EVERY_SERVER,
    "reviewer": (),
    "orchestrator": (),
    "baseline": _EVERY_SERVER,
    # The one session that reads the web is offered no tool server: what it brings in reaches
    # no tool that computes or builds.
    "researcher": (),
}

#: The web tools, which bring in text nobody reviewed.
WEB_TOOLS = ("WebFetch", "WebSearch")
#: The tools each profile's settings deny, a second layer beside the tools hook: a deny rule
#: binds in ``bypassPermissions``, which every session runs in, and refuses the tool whether or
#: not a hook ran (measured on the pinned binary, 11.11.2026). The web tools need it: the tools
#: hook was their only layer, and ``network: none`` binds a session's shell but not its WebFetch
#: tool. Every profile denies them but the researcher's, the one session made to read the web
#: (ARCH-021), whose every web call a hook of its own judges first. It runs no command and edits
#: no file, so the tools that do are denied to it by name here too, beside its closed list.
#:
#: The binary's search tool is denied to every profile too. With it on (2.1.322 by default, and
#: 2.1.301 against the live API host) the binary leaves a tool server's tools out of the request
#: and tells the model to load them through that tool, which no closed list names; with it
#: denied the binary offers every server tool directly, on both pins, whatever the environment
#: says of tool search (measured, 14.11.2026). Nothing is widened: a session reaches no tool it
#: could not, and each call still reaches the tools hook by its own name.
TOOL_SEARCH = "ToolSearch"
_DENIED = (*WEB_TOOLS, TOOL_SEARCH)
PROFILE_DENIED: Mapping[Profile, tuple[str, ...]] = {
    "role": _DENIED,
    "reviewer": _DENIED,
    "orchestrator": _DENIED,
    "baseline": _DENIED,
    "researcher": (TOOL_SEARCH, "Bash", "Edit", "NotebookEdit"),
}

#: The hooks only some profiles' sessions are wired with: the web hook judges a researcher's web
#: calls, and no other session has a web tool to judge. Every other session's settings name the
#: hooks they always named.
PROFILE_HOOKS: Mapping[str, tuple[Profile, ...]] = {"web": ("researcher",)}

#: The provider's own API host, an endpoint of every researcher's session whatever the run names.
API_HOST = "api.anthropic.com"
#: The table of the operator's block list, and where it lies in an installation's package.
OPERATOR_TABLE = "operator"
OPERATOR_LIST = ("web", "operator_block_list.toml")
#: A recording proxy is on this machine's loopback, by number, and nowhere else.
_PROXY = re.compile(r"127\.0\.0\.1:([1-9][0-9]{0,4})")
#: The one host exempt from the proxy, as it is written: a plain host name or the loopback
#: address, never a pattern, a list, a port or a leading dot.
_EXEMPT_HOST = re.compile(r"[a-z0-9](?:[a-z0-9-]*[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]*[a-z0-9])?)*")


def session_tool_search() -> Literal["offered", "denied"]:
    """Whether the sessions' settings deny the binary's search tool, as a run records it.

    Read from :data:`PROFILE_DENIED`, never from a run's parameters: ``denied`` while every
    profile denies it. What a pin sends depends on it (the search tool's beta flag on 2.1.322),
    so a run's manifest reads the defaults measured for the setting the run recorded.
    """
    every = all(TOOL_SEARCH in denied for denied in PROFILE_DENIED.values())
    return "denied" if every else "offered"


#: The events on which Claude Code applies a tool matcher.
_TOOL_EVENTS = {"PreToolUse", "PostToolUse", "PostToolUseFailure"}


class BlockListFile(BaseModel):
    """A block list a run names beside the operator's: its table and the file it lies in."""

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    table: str = Field(pattern=r"^[a-z][a-z0-9_]{0,31}$")
    path: AbsolutePath


class InstallRequest(BaseModel):
    """What the spawner knows about the session it is about to start."""

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    profile: Profile
    role: str | None
    worktree: AbsolutePath
    own_branch: str | None
    store_root: AbsolutePath | None
    state_dir: AbsolutePath
    target_dir: AbsolutePath
    claude_config_dir: AbsolutePath
    user_home: AbsolutePath
    token_ceiling: int = Field(gt=0)
    required_reading: tuple[AbsolutePath, ...] = ()
    always_loaded: tuple[AbsolutePath, ...] = ()
    held_out: tuple[AbsolutePath, ...] = ()
    #: Evaluation corpora carrying their answers, beside the worktree's own
    #: ``corpora`` directory, which is always one.
    answer_keys: tuple[AbsolutePath, ...] = ()
    extra_protected: tuple[AbsolutePath, ...] = ()
    #: Paths beneath an ``extra_protected`` root that the root does not protect after all:
    #: the one place under it a session writes (a blind check's own directory inside the
    #: tier-set store, which holds its worktree). Each must lie beneath one of those roots.
    extra_protected_exceptions: tuple[AbsolutePath, ...] = ()
    #: Paths no session tool may write, but which the runtime or the spawner writes
    #: while the session runs (its captured stream, its process record), so the
    #: sentinel must not put them back. Only the layers that refuse a write before
    #: it happens protect them.
    extra_protected_refuse_only: tuple[AbsolutePath, ...] = ()
    #: The roots of the run's recorded tool environment: read and run by the session's
    #: commands, written by none. Far too large to put back, so only the layers that refuse a
    #: write before it happens protect them; the dispatcher refuses the next session if any
    #: entry changed.
    tool_environment_roots: tuple[AbsolutePath, ...] = ()
    #: The run's directory of every session's own directory (its ``sessions/``), which holds
    #: each session's login, captured stream, settings and hook records. Refused to every write;
    #: for a role or baseline session refused to every read of the hooks too, its own home
    #: included, but for what it is given to read there (the OS layer opens its home to its
    #: commands). Written by the runtime while sessions run, so never put back. Required for a
    #: role or baseline session, whose install is refused without it.
    sessions_root: AbsolutePath | None = None
    #: The run's append-only records the orchestrator holds open and appends to: no session
    #: tool may write them, and the sentinel compares them and never writes them, since a
    #: put-back by replacing would leave the orchestrator writing to a file no path names.
    extra_protected_record: tuple[AbsolutePath, ...] = ()
    #: The run's records that no session doing design work reads, by any route: the run's
    #: recorded configuration, which holds the held-out tier's canaries. Each is put back
    #: like any protected root, and refused to every read as well.
    withheld: tuple[AbsolutePath, ...] = ()
    #: The run's place, outside every place of any session's own, where the hook sentinel keeps
    #: the part of its record that names the protected entries: each entry beneath a root no
    #: session reads (the held-out tier, the answer keys, the run's withheld records), by its
    #: path, with its digest. The session's own directory can lie later where people and other
    #: sessions read; this place no session reads or writes on any layer, and the sentinel
    #: writes it while the session runs, so it is never put back. ``None``: the record is kept
    #: whole in the session's hook state, as a session installed before the place existed has.
    sentinel_apart: AbsolutePath | None = None
    #: Roots withheld from the session whole, by rule rather than by a list taken now, but for
    #: the worktree in ``own_place`` where a root holds it: a protected trial's session in the
    #: store's work root, a blind check's in the store, a measured run's role session in its run
    #: root. Whatever is made in them later, by anything, is refused to every read and write on
    #: every layer; the session's worktree is not. A root that holds the worktree is given with
    #: ``own_place``; one that holds none of the session's (a run root where earlier runs lie) is
    #: withheld with nothing opened.
    withheld_whole: tuple[AbsolutePath, ...] = ()
    #: The session's own place inside every ``withheld_whole`` root that holds its worktree: a
    #: real directory, reached through no link, holding the worktree. Its tools read and write the
    #: worktree there exactly as spelt (no link, no file with a second name), and nothing else of
    #: the place but, read only, the directory of its interpreter (``os_layer_readable`` there)
    #: and the files it is given to read in the run's session directories; the OS layer opens the
    #: worktree and the interpreter's directory.
    own_place: AbsolutePath | None = None
    #: The source checkout the orchestrator runs from, when it runs from one: the
    #: gate's source, the curated library and the frozen experiments the run is
    #: judged by. A session in any other worktree may write none of it.
    harness_root: AbsolutePath | None = None
    #: The ``site-packages`` of the interpreter the orchestrator runs on. A ``.pth`` file
    #: or a customize module at its top level runs inside the orchestrator's next
    #: start, the process that imports the gate.
    harness_site_packages: tuple[AbsolutePath, ...] = ()
    #: A reviewer's read allowance: the directories it may read, and nothing else.
    #: Required for a reviewer, refused for every other profile.
    read_roots: tuple[AbsolutePath, ...] = ()
    #: Further places only reviewers read, withheld from every other session like the
    #: library's reviewer tree: the directory reviews are prepared in.
    extra_review_material: tuple[AbsolutePath, ...] = ()
    #: A script that prints the API key, named in the settings file so the key is
    #: never in the session's environment, where every tool call could print it.
    #: It must live in the session's own files or its state directory, both
    #: protected roots, so no session tool can rewrite it.
    api_key_helper: AbsolutePath | None = None
    #: The session's own temporary directory, set where the OS layer runs: the session's
    #: shell commands then run inside Claude Code's sandbox, writing only in the worktree,
    #: this directory and the session's home. ``None`` where the layer does not run.
    os_layer_temp_dir: AbsolutePath | None = None
    #: The session's own temporary directory where the OS layer does not run. Either this or
    #: ``os_layer_temp_dir`` is the session's own, and its binary is pointed at it
    #: (``CLAUDE_CODE_TMPDIR``): without one, Claude Code keeps the session's temporary files in
    #: the directory every session of the user shares. Required for a role, baseline or reviewer
    #: session, whose install is refused without one.
    temp_dir: AbsolutePath | None = None
    #: Claude Code's temporary directories that every session of the user on the machine shares
    #: (``/tmp/claude-<uid>``), holding the other sessions' task outputs, the operator's among
    #: them: refused to every read and write of a role, baseline or reviewer session, on every
    #: layer. Taken from the machine, never from the spawner.
    shared_claude_temp: tuple[AbsolutePath, ...] = Field(default_factory=lambda: claude_temp_dirs())
    #: The one parent every session's own temporary directory lies directly beneath: refused to
    #: every read and write of a role, baseline or reviewer session, on every layer, but for its
    #: own child there, matched exactly. Every session runs as the same user, so a directory's
    #: mode keeps no session from another's. Taken from the machine, never from the spawner.
    session_temps: AbsolutePath = Field(default_factory=lambda: session_temps_root())
    #: The machine's temporary directories every session shares (``/tmp``, and on macOS the
    #: per-user directory plain ``mktemp`` writes in): refused to every read and write of a role,
    #: baseline or reviewer session, on every layer, where none of the session's own places lies
    #: in one. Its own temporary directory is where it writes instead. Taken from the machine,
    #: never from the spawner.
    shared_temps: tuple[AbsolutePath, ...] = Field(default_factory=lambda: shared_temp_dirs())
    #: The one parent every harness process keeps its own temporary files beneath (the stores
    #: it reads a change check and a review's packet through): refused to every read and write of
    #: a role, baseline or reviewer session, on every layer. Taken from the machine, never from
    #: the spawner.
    harness_temps: AbsolutePath = Field(default_factory=lambda: harness_temps_root())
    #: The two parents above as they were named before each user had its own, where one is left
    #: on the machine: it may hold an earlier session's or process's files, so it is refused to
    #: every read and write of a role, baseline or reviewer session, on every layer, as the
    #: harness's own place is. Taken from the machine, never from the spawner.
    earlier_temps: tuple[AbsolutePath, ...] = Field(default_factory=lambda: earlier_parents())
    #: Every user's two parents that are on the machine as the session is installed, another
    #: user's as this user's own: refused to every read and write of a role, baseline or
    #: reviewer session, on every layer, as the harness's own place is. Another user's is kept
    #: from a session by its mode only where no rule names it. Named as given and never
    #: resolved: each is a directory where it really is, and a link put at its name is not
    #: followed. Taken from the machine, never from the spawner.
    every_users_temps: tuple[AbsolutePath, ...] = Field(
        default_factory=lambda: every_users_parents()
    )
    #: Further places of the session's own that its shell commands read, where they sit
    #: inside a root the OS layer keeps from them (the run's ``sessions/``): the
    #: directory holding the run's named interpreter for this session.
    os_layer_readable: tuple[AbsolutePath, ...] = ()
    #: With the OS layer: ``none`` refuses the session's shell commands every remote host,
    #: in every permission mode, and every service on the machine's loopback.
    #: ``open`` leaves the network as the layer found it. Without the OS layer nothing
    #: can enforce ``none``: the install says so (:data:`Installed.network_unenforced`).
    os_layer_network: Literal["open", "none"] = "open"
    #: Whether the spawner exports the session's own pid as the survivor reaper's canary
    #: (:data:`physgate.oslayer.reaper_install.CANARY_EXPORT`), as the dispatcher's held
    #: spawn does. A session that gets the reaper is refused without it: its reaper could
    #: never prove its fence, and every command would be refused.
    spawns_with_canary: bool = False
    #: The tool servers the session is offered, by their names in the tool-server register.
    #: Their admitted tools join the session's closed list; only a profile whose server set
    #: names them may be offered them (:data:`PROFILE_SERVERS`).
    tool_servers: tuple[str, ...] = ()
    #: Whether the session is held to the harness's design discipline: ``off`` is an ablation
    #: run's arm (see :data:`DISCIPLINE_HOOKS` and :func:`build_config`), for a role session only.
    #: The installer command takes it only for a run whose recorded configuration says so.
    hooks: Hooks = "on"
    #: For a reviewer whose run allows compaction (ARCH-060): the required files it reads again
    #: in full after each compaction, and the note it is told then. Empty for every other
    #: session, whose configuration is written with the bytes it always had.
    after_compaction: tuple[AbsolutePath, ...] = ()
    compaction_note: str | None = None
    #: For a researcher, and refused for every other profile. The recording proxy its fetches
    #: go through, as ``127.0.0.1:<port>``; the certificate authority the proxy answers with;
    #: the run's model endpoint (a URL or a host), the one host its binary reaches without the
    #: proxy and so the one a fetch is never let near; the block lists the run names beside
    #: the operator's, each read where it lies and never copied anywhere a session reads; and
    #: the session's web record, the directory the recording proxy was opened on for this
    #: session, where the hook writes its line for every web call beside the proxy's.
    web_proxy: str | None = None
    web_ca_file: AbsolutePath | None = None
    web_endpoint: str | None = None
    web_block_lists: tuple[BlockListFile, ...] = ()
    web_record: AbsolutePath | None = None

    @model_validator(mode="after")
    def _only_a_role_session_drops_the_discipline(self) -> InstallRequest:
        if self.hooks == "off" and self.profile != "role":
            msg = (
                "only a role session is installed with hooks: off; the discipline it drops is "
                f"the harness's over design work, and a {self.profile} session does none"
            )
            raise ValueError(msg)
        return self


#: The hooks that hold a role session to the harness's design discipline: required reading
#: (ARCH-024), the always-loaded ceiling (ARCH-023) and the checks on a proposal, a completion
#: declaration and a dispute before each is written. ``hooks: off`` wires none of them. Each is
#: checked again where it counts, so dropping the first check measures it without opening a
#: route: a proposal by the change check and the store at apply, the declaration and a dispute
#: by the change check and the loop, and every shell route to those files by the OS layer.
DISCIPLINE_HOOKS = ("graph", "reading", "token_ceiling")


def full_session(request: InstallRequest) -> InstallRequest:
    """``request`` as a full role session's, the discipline on: what the OS layer is made of."""
    return request.model_copy(update={"hooks": "on"})


def wired_hooks(request: InstallRequest, registry: Mapping[str, HookSpec]) -> dict[str, HookSpec]:
    """The hooks ``request``'s session runs.

    All of ``registry`` but the hooks of another profile (:data:`PROFILE_HOOKS`), and under
    ``hooks: off`` all but the discipline's too.
    """
    dropped = DISCIPLINE_HOOKS if request.hooks == "off" else ()
    return {
        name: spec
        for name, spec in registry.items()
        if name not in dropped and request.profile in PROFILE_HOOKS.get(name, (request.profile,))
    }


#: The profiles given a temporary directory of their own and refused the shared one: every
#: session under test, doing design work or judging it, and the one that reads the web.
OWN_TEMP_PROFILES: tuple[Profile, ...] = ("role", "baseline", "reviewer", "researcher")
#: The profiles installed only with the run's session directories, which they read nothing of
#: but what they are given there.
SESSIONS_WITHHELD_PROFILES: tuple[Profile, ...] = ("role", "baseline", "researcher")


@dataclass(frozen=True)
class Installed:
    """What an install wrote, and how to start the session that uses it."""

    settings_path: Path
    config_path: Path
    spawn_args: tuple[str, ...]
    spawn_env: Mapping[str, str]
    #: Set when ``none`` was asked for and no OS layer was installed to enforce it: what
    #: the session's record must carry, since its shell commands stay online.
    network_unenforced: str | None = None


def current_installation() -> Installation:
    """The interpreter and package this process runs from."""
    return Installation(
        interpreter=sys.executable,
        package_dir=str(Path(physgate.__file__).resolve().parent),
        environment_root=sys.prefix,
        base_prefix=sys.base_prefix,
    )


def _inside(path: str, root: str) -> bool:
    return Path(path).resolve().is_relative_to(Path(root).resolve())


#: The tracked directory holding curated standards, skill and bounds content, and
#: the one subdirectory beneath it a session may still write: a subtask's own
#: outcome leaves a candidate there, and nothing promotes it into the library but
#: the human-run promotion command.
KNOWLEDGE_DIR_NAME = "knowledge"
KNOWLEDGE_STAGING_NAME = "staging"


def _beneath(path: str, root: str) -> bool:
    """Whether ``path`` lies strictly beneath ``root``, both as spelt (normalised, not resolved)."""
    inner, outer = PurePosixPath(os.path.normpath(path)), PurePosixPath(os.path.normpath(root))
    return inner != outer and inner.is_relative_to(outer)


def _around_the_worktree(request: InstallRequest) -> tuple[str, ...]:
    """The roots withheld whole that hold the session's worktree, where it really is."""
    worktree = os.path.realpath(request.worktree)
    return tuple(r for r in request.withheld_whole if _beneath(worktree, os.path.realpath(r)))


def _whole_roots_refusal(request: InstallRequest) -> str | None:
    """Why the request's roots withheld whole and its own place may not be installed, or ``None``.

    A root that holds the worktree is given with the session's own place in it; a root that
    holds none of the session's is withheld with nothing opened (an earlier run's root, beside the
    session's own); a place given with no root around it is refused. The place a real directory,
    not a link and reached through none from any root around it, lying strictly inside every
    such root as spelt and as the system resolves it; the worktree inside the place.
    """
    roots, place = _around_the_worktree(request), request.own_place
    for root in request.withheld_whole:
        # A root of the session's own: its worktree's or its place's, or inside either.
        real = os.path.realpath(root)
        own = (request.worktree, *([place] if place is not None else []))
        if any(real == os.path.realpath(p) or _beneath(real, os.path.realpath(p)) for p in own):
            return f"the root withheld whole {root} is the session's own place or lies in it"
    if not roots and place is None:
        return None
    if place is None:
        return "a root withheld whole holds the worktree, and the session's own place is not given"
    if not roots:
        return "the session's own place is given, and no root withheld whole holds its worktree"
    try:
        st = os.lstat(place)
    except OSError as exc:
        return f"the session's own place {place} is not there ({exc.strerror})"
    if stat.S_ISLNK(st.st_mode) or not stat.S_ISDIR(st.st_mode):
        return f"the session's own place {place} is not a directory (a link is not one)"
    real = os.path.realpath(place)
    for root in roots:
        resolved = os.path.realpath(root)
        if not (_beneath(place, root) and _beneath(real, resolved)):
            return f"the session's own place {place} does not lie inside the root {root}"
        # Every step from the root down to the place is a directory, never a link.
        if real != os.path.join(resolved, os.path.relpath(place, root)):
            return f"the session's own place {place} is reached through a link inside {root}"
    if not _beneath(os.path.realpath(request.worktree), real):
        return f"the worktree {request.worktree} does not lie in the session's own place {place}"
    return None


def _own_in_place(request: InstallRequest) -> tuple[str, tuple[str, ...]]:
    """What the session reaches of the roots withheld whole: its worktree, and what else it reads.

    The worktree, spelt beneath the own place as the place is given (the place is checked to be
    reached through no link, and the worktree to lie in it where it really is), is read and
    written. Beside it, each thing named exactly, read only: each further place of its own the
    OS layer opens to its commands (``os_layer_readable``: the directory of the interpreter they
    run) that lies in the place, and each file it is given to read in the run's session
    directories that lies in the place (integration's issued state, the parts record): what the
    session directories' own carve opens to it, no more. Never a place in its home, where its
    commands write and could make a link. Nothing else of the place: its login, its hook records
    and anything made there beside the worktree are refused, as the OS layer refuses them.
    """
    place = str(request.own_place)  # given with the roots (checked before)
    real = os.path.realpath(place)
    worktree = os.path.join(place, os.path.relpath(os.path.realpath(request.worktree), real))
    interpreter = tuple(
        p
        for p in request.os_layer_readable
        if _inside(p, place) and not _inside(p, request.user_home)
    )
    sessions = request.sessions_root
    given = tuple(
        sorted(
            {
                p
                for p in (*request.required_reading, *request.always_loaded)
                if sessions is not None
                and _inside(p, sessions)
                and _inside(p, place)
                and not _inside(p, request.user_home)
                and not _inside(p, worktree)
            }
        )
    )
    return os.path.normpath(worktree), (*interpreter, *given)


def _knowledge_root(worktree: Path) -> str:
    """The whole curated-knowledge tree under ``worktree``, as one path.

    Protected whole, whether or not the tree or any domain beneath it exists
    yet on disk — the string test in ``paths.py`` works for a root that does
    not exist yet, the same way the gate directory is protected before its
    first file. Protecting only the domains discovered at settings-build time
    left a not-yet-existing domain's standards file completely unprotected (a
    role session could plant one with an ordinary Write call, found live
    against the real binary): a domain before its first promotion is exactly
    the case needing protection most, not the one a discover-what-exists
    approach skips.
    """
    return str(worktree / KNOWLEDGE_DIR_NAME)


#: The tree beneath ``knowledge/`` holding what only reviewers read: each role's
#: rubric. One directory for all of it, so withholding it from every other session
#: is one rule that covers rubrics not yet written, not a list of files.
REVIEWERS_DIR_NAME = "reviewers"


def review_material(worktree: Path, harness: Path | None) -> tuple[str, ...]:
    """Where reviewer-only material can be, for a session in ``worktree``.

    Its own checkout's reviewer tree, and the harness checkout's when there is one.
    """
    found = {str(worktree / KNOWLEDGE_DIR_NAME / REVIEWERS_DIR_NAME)}
    if harness is not None:
        found.add(str(harness / KNOWLEDGE_DIR_NAME / REVIEWERS_DIR_NAME))
    return tuple(sorted(found))


def _knowledge_staging(worktree: Path) -> str:
    """The one path beneath the knowledge tree a session may still write.

    A subtask's own outcome leaves a candidate here, and nothing promotes it
    into the library but the human-run promotion command.
    """
    return str(worktree / KNOWLEDGE_DIR_NAME / KNOWLEDGE_STAGING_NAME)


#: Beneath the harness checkout, what the sentinel also puts back if it changes: the
#: trees whose bytes a run trusts, small enough to walk at every hook. Measured
#: 02.10.2026: ``src`` and ``knowledge`` together are about 270 entries, a 1.6 ms
#: walk and a 30 ms record at session start. The whole checkout is not: its
#: environment and frozen experiments are 6,500 to 49,000 entries, a 2 s walk at
#: every hook and 200 MB to 1.3 GB copied at every session's start. So the rest of
#: the checkout is refused before a write and not put back after one.
HARNESS_REVERTED = ("src", "knowledge", "scripts", "pyproject.toml", "uv.lock")
#: The frozen records of every experiment in the harness checkout, put back by name
#: rather than with their whole directories, for the same reason.
HARNESS_EVIDENCE = ("CRITERIA.md", "RESULT.md")


def _harness_roots(harness: Path) -> dict[str, tuple[str, Watch]]:
    """The harness checkout, refused whole; what in it a run trusts, also put back.

    No exception beneath it, at either layer: a session whose worktree is not this
    checkout has nothing of its own to write here (its own ``knowledge/staging/`` is
    in its own worktree).
    """
    roots: dict[str, tuple[str, Watch]] = {str(harness): (HARNESS_REASON, "none")}
    for name in HARNESS_REVERTED:
        roots[str(harness / name)] = (HARNESS_REASON, "revert")
    evidence = {name.casefold() for name in HARNESS_EVIDENCE}
    for directory, _, files in os.walk(harness / "experiments"):
        for name in files:
            if name.casefold() in evidence:
                roots[os.path.join(directory, name)] = (HARNESS_REASON, "revert")
    return roots


#: The entries at the top of an environment's ``site-packages`` that Python runs on its
#: own at start: every ``*.pth`` file, and the two customize modules.
STARTUP_MODULES = ("sitecustomize.py", "usercustomize.py")


def _startup_watch(site_packages: Path) -> tuple[str, ...]:
    """Every top-level entry of ``site-packages`` the sentinel need not watch.

    What is left watched is each ``*.pth`` file and customize module there now, and
    anything new at the top level, of any name, which is moved aside. Not a walk of
    the environment: measured 02.10.2026 at 2 to 4 watched entries, a 0.3 to 6.6 ms
    walk and 8 KB kept, against 38 MB kept if every top-level file were watched.
    """
    try:
        entries = list(os.scandir(site_packages))
    except OSError:
        return ()
    return tuple(
        sorted(
            e.path for e in entries if not (e.name.endswith(".pth") or e.name in STARTUP_MODULES)
        )
    )


def _is_the_installing_user_s_home(home: Path) -> bool:
    """True where a session is given the home of the user installing it, not a scratch one.

    That home's ``.claude`` is the user's own Claude Code directory, which their other
    sessions read and write: it is left to the two named files, as before.
    """
    try:
        return home.resolve() == Path.home().resolve()
    except (OSError, RuntimeError):
        return False


def _worktree_sources(worktree: Path) -> tuple[str, ...]:
    """The worktree's own copies of the gate source, the hook source and the knowledge tree.

    Protecting them is discipline, not integrity: the live gate and hooks run from the harness
    checkout and the installation, and the library a run trusts is the harness checkout's.
    """
    return (
        str(worktree / "src" / "physgate" / "gate"),
        str(worktree / "src" / "physgate" / "hooks"),
        _knowledge_root(worktree),
    )


def _design_discipline(worktree: Path) -> tuple[str, ...]:
    """The roots that are the harness's discipline over a design worktree, not integrity."""
    return (
        *_worktree_sources(worktree),
        str(worktree / ".physgate" / "lib"),
        str(worktree / ".physgate" / "series"),
    )


def _tools_allowed(request: InstallRequest) -> tuple[str, ...]:
    """The profile's list, and the admitted tools of the servers the session is offered.

    Raises:
        ValueError: a server is named twice, is not in the register, or is not one the
            profile may be offered.
    """
    servers = request.tool_servers
    if len(set(servers)) != len(servers):
        msg = f"a tool server is named twice: {sorted(servers)}"
        raise ValueError(msg)
    for server in servers:
        if server not in PROFILE_SERVERS[request.profile]:
            msg = f"a {request.profile} session may not be offered the tool server {server!r}"
            raise ValueError(msg)
    return (*PROFILE_TOOLS[request.profile], *server_tools(load_register(), servers))


def _withheld_inside_the_harness(request: InstallRequest) -> str | None:
    """Why a place of the run's that no session reads lies in the harness checkout, if one does.

    The run's withheld records, a root withheld whole, the sentinel's place apart and the run's
    session directories belong to a run, never to the checkout it is judged by. Inside it, each
    would sit beneath a root whose bytes the sentinel keeps, and a session's own issued state in
    the session directories would be refused as the checkout's.
    """
    if request.harness_root is None:
        return None
    places = {
        "a withheld run record": request.withheld,
        "a root withheld whole": request.withheld_whole,
        "the sentinel's place apart": (request.sentinel_apart,),
        "the run's session directories": (request.sessions_root,),
    }
    for what, paths in places.items():
        for path in (p for p in paths if p is not None):
            if _inside(path, request.harness_root):
                return f"{what} ({path}) is inside the harness checkout {request.harness_root}"
    return None


def endpoint_host(endpoint: str) -> str:
    """The host of a run's model endpoint, as the one host exempt from a researcher's proxy.

    A URL over http or https, or a bare host: a plain host name or the loopback address by
    number (a scripted endpoint). No credential, no pattern, no list.

    Raises:
        ValueError: it is anything else.
    """
    text = endpoint if "://" in endpoint else f"https://{endpoint}"
    try:
        parts = urllib.parse.urlsplit(text)
        host = parts.hostname or ""
        parts.port  # noqa: B018 - read for its refusal of a port that is no number
    except ValueError as exc:
        msg = f"the run's endpoint {endpoint!r} cannot be read as a URL or a host"
        raise ValueError(msg) from exc
    if (
        parts.scheme not in ("http", "https")
        or parts.username is not None
        or parts.password is not None
        or not _EXEMPT_HOST.fullmatch(host)
    ):
        msg = (
            f"the run's endpoint {endpoint!r} is not a plain host over http or https, so no "
            "one host can be exempted from the proxy for it"
        )
        raise ValueError(msg)
    return host


def _web_rules(request: InstallRequest, installation: Installation) -> WebRules | None:
    """A researcher's web rules, from what its request names; ``None`` for every other session.

    Raises:
        ValueError: a researcher's request lacks the proxy, the certificate authority, the
            endpoint or the web record, or names one that cannot be used; a block list cannot
            be read, is named twice, or lies where the session reads or writes; the web record
            lies where the session reads or writes, or is not a directory of its own; or another
            profile's request names any of them.
    """
    named = {
        "web_proxy": request.web_proxy,
        "web_ca_file": request.web_ca_file,
        "web_endpoint": request.web_endpoint,
        "web_block_lists": request.web_block_lists or None,
        "web_record": request.web_record,
    }
    if request.profile != "researcher":
        given = sorted(name for name, value in named.items() if value is not None)
        if given:
            msg = (
                f"a {request.profile} session reads no web, and its request names "
                f"{', '.join(given)}: only a researcher's session has web rules"
            )
            raise ValueError(msg)
        return None
    proxy, ca_file, endpoint = request.web_proxy, request.web_ca_file, request.web_endpoint
    record = request.web_record
    if proxy is None or ca_file is None or endpoint is None or record is None:
        msg = (
            "a researcher's session is installed only with the recording proxy its fetches go "
            "through (web_proxy), the proxy's certificate authority (web_ca_file), the run's "
            "model endpoint (web_endpoint) and its web record (web_record): without them a "
            "fetch would leave unrecorded"
        )
        raise ValueError(msg)
    port = _PROXY.fullmatch(proxy)
    if port is None or int(port.group(1)) > 65535:  # noqa: PLR2004 - the largest port
        msg = f"the recording proxy {proxy!r} is not 127.0.0.1:<port>, on this machine's loopback"
        raise ValueError(msg)
    # Only here: the block lists' module is no part of any other session's install.
    from physgate.web.blocklist import BlockListError, read_block_list  # noqa: PLC0415

    operator = BlockListFile(
        table=OPERATOR_TABLE, path=os.path.join(installation.package_dir, *OPERATOR_LIST)
    )
    files = (operator, *request.web_block_lists)
    tables = [held.table for held in files]
    if len(set(tables)) != len(tables):
        msg = f"a block list's table is named twice: {sorted(tables)}"
        raise ValueError(msg)
    own = (*_own_places(request), request.sessions_root)
    lists = []
    for held in files:
        if any(_inside(held.path, place) or _inside(place, held.path) for place in own if place):
            msg = (
                f"the block list {held.table!r} lies where the session reads or writes; a list "
                "is read by the hook and the proxy alone"
            )
            raise ValueError(msg)
        try:
            data = Path(held.path).read_bytes()
            read_block_list(data, held.table)
        except (OSError, BlockListError) as exc:
            msg = f"the block list {held.table!r} cannot be read as a block list, so nothing holds"
            raise ValueError(msg) from exc
        lists.append(
            WebBlockList(path=held.path, table=held.table, sha256=hashlib.sha256(data).hexdigest())
        )
    if any(_inside(record, place) or _inside(place, record) for place in own if place):
        msg = (
            "the web record lies where the session reads or writes; it is written by the hook "
            "and the proxy alone, and read by the audit"
        )
        raise ValueError(msg)
    found = Path(record)
    if found.is_symlink() or not found.is_dir():
        msg = (
            "the web record is not a directory of its own: the recording proxy opens it for the "
            "session before the session is installed"
        )
        raise ValueError(msg)
    host = endpoint_host(endpoint)
    return WebRules(
        proxy=proxy,
        ca_file=ca_file,
        no_proxy=host,
        endpoints=tuple(sorted({host, API_HOST})),
        block_lists=tuple(lists),
        record=record,
    )


def web_fetch_denials(web: WebRules) -> tuple[str, ...]:
    """The settings' own refusals of a researcher's fetch, by domain: a layer beside the hook.

    One rule per host the operator's list refuses whole and per endpoint of the run, read by the
    binary's own matcher before any request. Only the operator's list, which ships with the
    harness: a list a run names beside it is held by the hook and the proxy, and nothing of it
    is written into a settings file.

    Raises:
        ValueError: the operator's list is not the file it was when the rules were made.
    """
    # Only here: the block lists' module is no part of any other session's install.
    from physgate.web.blocklist import BlockPolicy, read_block_list  # noqa: PLC0415

    held = next((one for one in web.block_lists if one.table == OPERATOR_TABLE), None)
    if held is None:
        msg = "a researcher's web rules name no operator block list"
        raise ValueError(msg)
    data = Path(held.path).read_bytes()
    if hashlib.sha256(data).hexdigest() != held.sha256:
        msg = "the operator's block list changed while the session was being installed"
        raise ValueError(msg)
    hosts = BlockPolicy([read_block_list(data, held.table)]).blocked_domains()
    return tuple(f"WebFetch(domain:{host})" for host in sorted({*hosts, *web.endpoints}))


def build_config(request: InstallRequest, installation: Installation) -> SessionConfig:
    """The session configuration for ``request``.

    Raises:
        ValueError: a file the session must not be able to change would sit
            inside its worktree.
    """
    outside = {
        "the settings directory": request.target_dir,
        "the state directory": request.state_dir,
        "the Claude configuration directory": request.claude_config_dir,
        "the hook package": installation.package_dir,
        "the hook interpreter's environment": installation.environment_root,
        "the hook interpreter's own installation": installation.base_prefix,
    }
    for what, path in outside.items():
        if _inside(path, request.worktree):
            msg = f"{what} ({path}) is inside the worktree, where the session could change it"
            raise ValueError(msg)
    harness_refusal = _withheld_inside_the_harness(request)
    if harness_refusal is not None:
        raise ValueError(harness_refusal)
    for root in request.read_roots:
        if not root.strip("/"):
            msg = f"the read root {root!r} names the whole filesystem"
            raise ValueError(msg)
    if (request.profile in READ_ROOT_PROFILES) != bool(request.read_roots):
        msg = (
            "a reviewer or a researcher reads only beneath its read roots, and only they have them"
        )
        raise ValueError(msg)
    web = _web_rules(request, installation)
    for what, path in (
        ("the settings directory", request.target_dir),
        ("the state directory", request.state_dir),
        ("the Claude configuration directory", request.claude_config_dir),
    ):
        if any(_inside(path, root) for root in request.read_roots):
            msg = f"{what} ({path}) is inside a reviewer's read allowance"
            raise ValueError(msg)
    worktree = Path(request.worktree)
    home = Path(request.user_home)
    hook_code = "it is the code the hooks run from"
    protected: dict[str, tuple[str, Watch]] = {
        str(worktree / "src" / "physgate" / "gate"): (GATE_REASON, "revert"),
        str(worktree / "src" / "physgate" / "hooks"): (
            "it holds the hook layer's source, which no agent session edits",
            "revert",
        ),
        str(worktree / ".env"): ("it holds the environment's secrets", "revert"),
        str(worktree / ".claude"): (
            "it holds Claude Code settings, and a settings write can switch the hooks off",
            "revert",
        ),
        request.target_dir: ("it holds this session's settings and configuration", "revert"),
        # Written by the hooks themselves, so only the layers that refuse a write
        # before it happens protect it.
        request.state_dir: (HOOK_STATE_REASON, "none"),
        # Written by Claude Code itself during the session.
        request.claude_config_dir: ("it is this session's Claude Code configuration", "none"),
        installation.package_dir: (hook_code, "halt"),
        installation.environment_root: (hook_code, "halt"),
        installation.base_prefix: (hook_code, "halt"),
        # Other sessions on the machine write these legitimately.
        str(home / ".claude" / "settings.json"): (
            "it is the user's Claude Code settings, which later sessions read",
            "log",
        ),
        str(home / ".claude.json"): (
            "it is the user's Claude Code state, which later sessions read",
            "log",
        ),
        _knowledge_root(worktree): (KNOWLEDGE_REASON, "revert"),
        str(worktree / ".physgate" / "lib"): (SERIES_WRITER_REASON, "revert"),
        # Refused only, never put back: a script's own write, which no hook sees, is the one way
        # a record arrives, and the orchestrator collects and checks what arrived.
        str(worktree / ".physgate" / "series"): (
            series_outbox_reason(sys.platform, os_layer=request.os_layer_temp_dir is not None),
            "none",
        ),
    }
    if request.profile == "baseline":
        # The raw agent keeps the evaluation's two protections and the roots that keep a
        # session from undoing them; the harness's own discipline over a design worktree
        # (its gate and hook sources, the curated knowledge, the series writer and outbox)
        # is what it is measured without.
        for path in _design_discipline(worktree):
            protected.pop(path, None)
    if request.hooks == "off":
        # An ablation run's arm without the design discipline: the hooks leave the worktree's own
        # sources to the file tools, and nothing else. The OS layer still denies them to every
        # shell command (``install``). The series writer and its outbox are kept, unlike the raw
        # agent's: the gate and the reviewers read the records sealed through them.
        for path in _worktree_sources(worktree):
            protected.pop(path, None)
    # The one root the OS layer leaves to scripts: a record arrives by a script's own write,
    # which no OS rule can tell from any other command's, and the collector judges it.
    outbox = str(worktree / ".physgate" / "series")
    if request.profile == "role":
        # git's user configuration in the session's own home: a key written there (a hook
        # path, an alias, a program to run) holds for every later git command the session
        # runs. The session's environment is built without XDG_CONFIG_HOME, so git looks in
        # ``$HOME/.config/git``; that directory also holds git's user attributes and ignore.
        # The raw agent's stays writable: it is measured without the harness's discipline
        # over git, and what a configuration there names runs only when the session's own
        # commands run git, inside the sandbox; the binary runs none of it outside (measured
        # through the real binary, by a row of its own).
        for git_config in (home / ".gitconfig", home / ".config" / "git"):
            protected[str(git_config)] = (GIT_USER_CONFIG_REASON, "revert")
    if request.profile in ("role", "baseline"):
        # A shell startup file in the session's own home, which its commands write: a shell
        # the binary starts outside the sandbox would run it. The raw agent keeps it too, since
        # it is what keeps a session inside the layer that bounds the evaluation's protections.
        for name in shell_startup.NAMES:
            protected[str(home / name)] = (SHELL_STARTUP_REASON, "revert")
    #: Who may read each root, for the OS layer (see ``ProtectedRoot.reads``): the
    #: session's credentials are kept from its shell commands, and the hooks' records from
    #: every tool of the session (the file tools' refusal is the hooks' own, in ``paths``).
    reads: dict[str, Reads] = {
        request.state_dir: "denied",
        request.claude_config_dir: "shell_denied",
    }
    if not _is_the_installing_user_s_home(home):
        # A scratch home is the session's own to write, all but the one directory in it the
        # binary treats as a user's own: skills, mods, commands and settings a user keeps are
        # read from a directory of that name, and a file a session left there is a file a
        # later version may load. Whole, both ways, for every tool and every command.
        # Where the OS layer does not run, nothing stands behind the hooks: whatever appears
        # there is put back, and the binary makes nothing there itself (measured on 2.1.301
        # and 2.1.322). Where it runs, the layer denies the write, and the root is not put
        # back, because the runtime then makes directories there before a shell command
        # (measured on macOS, 12.11.2026: 2.1.301 makes ``.claude`` and ``bridge-spawn`` in
        # it, 2.1.322 those and ``ssh``, with other modes), as it writes its configuration
        # directory.
        watched: Watch = "revert" if request.os_layer_temp_dir is None else "none"
        protected[str(home / ".claude")] = (HOME_CLAUDE_REASON, watched)
        reads[str(home / ".claude")] = "denied"
    reaper_on = request.os_layer_temp_dir is not None and reaper_install.wanted()
    if reaper_on:
        # The reaper's front tells a hook command from a sandboxed one by whether it can
        # read the session's settings: kept from every command (its own directory is opened).
        reads[request.target_dir] = "shell_denied"
    if outbox in protected:
        # Written blind: a script's record goes in, and nothing of the session reads it back,
        # by a tool or by a command, whatever spelling of the path the command builds.
        reads[outbox] = "denied"
    #: Paths that are not protected by the root they sit under, despite the
    #: string/inode tests otherwise reaching it. Only one root needs this today.
    root_exceptions: dict[str, tuple[str, ...]] = {
        _knowledge_root(worktree): (_knowledge_staging(worktree),),
    }
    if request.harness_root is not None:
        for path, entry in _harness_roots(Path(request.harness_root)).items():
            protected.setdefault(path, entry)
            reads.setdefault(path, "denied")
    for site_packages in request.harness_site_packages:
        protected.setdefault(site_packages, (HARNESS_REASON, "revert"))
        root_exceptions[site_packages] = _startup_watch(Path(site_packages))
    for path in request.extra_protected:
        protected.setdefault(path, ("the orchestrator protects it for this session", "revert"))
        carved = tuple(e for e in request.extra_protected_exceptions if _inside(e, path))
        if carved:
            root_exceptions[path] = carved
    stray = [
        e
        for e in request.extra_protected_exceptions
        if not any(_inside(e, path) for path in request.extra_protected)
    ]
    if stray:
        msg = f"an exception lies beneath no root the session is protected from: {stray}"
        raise ValueError(msg)
    for path in request.extra_protected_record:
        protected.setdefault(
            path,
            (
                "it is one of the run's own records, which the orchestrator alone writes",
                "record",
            ),
        )
    for path in request.extra_protected_refuse_only:
        protected.setdefault(
            path,
            (
                "the orchestrator protects it for this session; it is written while the "
                "session runs, by the runtime and not by any tool",
                "none",
            ),
        )
        reads.setdefault(path, "shell_denied")
    for path in request.tool_environment_roots:
        # Refused and never put back, and left open to every read: the session's commands run
        # the interpreter and the build tools there and import its libraries.
        protected.setdefault(path, (TOOL_ENVIRONMENT_REASON, "none"))
    read_exceptions: dict[str, tuple[str, ...]] = {}
    if request.sessions_root is not None:
        sessions = request.sessions_root
        if request.profile in SESSIONS_WITHHELD_PROFILES:
            # Assigned, not defaulted: named as a refuse-only root too, it is still kept from
            # every read, its own home included. Only what it is given to read beneath the
            # root stays open to its tools (integration's issued state), and the directory of
            # the run's named interpreter, which its commands run from and none can write; its
            # binary reads its own configuration itself, and the OS layer opens its home to its
            # commands.
            protected[sessions] = (SESSIONS_REASON, "none")
            reads[sessions] = "denied"
            own = (*request.required_reading, *request.always_loaded, *request.os_layer_readable)
            if request.profile == "researcher":
                # What a researcher is given to read may be prepared there, whole.
                own = (*own, *request.read_roots)
            # Never a place in its home, where its commands write: an allowance there could be a
            # link made there.
            read_exceptions[sessions] = tuple(
                sorted(
                    {p for p in own if _inside(p, sessions) and not _inside(p, request.user_home)}
                )
            )
        else:
            protected.setdefault(sessions, (SESSIONS_REASON, "none"))
            reads.setdefault(sessions, "shell_denied")
    if request.sentinel_apart is not None:
        apart = request.sentinel_apart
        places: list[str | None] = [request.worktree, request.user_home, request.state_dir]
        places += [request.target_dir]
        places += [request.claude_config_dir, request.os_layer_temp_dir, request.temp_dir]
        # And a reviewer's read allowance, which it reads whole.
        places += list(request.read_roots)
        for place in (p for p in places if p is not None):
            if _inside(apart, place) or _inside(place, apart):
                msg = (
                    f"the sentinel's place apart {apart} and the session's own place {place} "
                    "overlap: what it keeps apart would lie where the session reaches"
                )
                raise ValueError(msg)
        # Assigned, not defaulted: refused to every read and write on every layer, and never
        # put back, since the sentinel writes it while the session runs.
        protected[apart] = (SENTINEL_APART_REASON, "none")
        reads[apart] = "denied"
    if request.profile in OWN_TEMP_PROFILES:
        # The temporary directory every Claude Code session of the user shares, which holds the
        # other sessions' task outputs, the operator's among them. This session's binary is
        # pointed at a directory of its own, so nothing of it lies there: refused to every read
        # and write on every layer, and never put back, since the other sessions write it.
        # Assigned, not defaulted, as the run's session directories are.
        for path in request.shared_claude_temp:
            protected[path] = (CLAUDE_TEMP_REASON, "none")
            reads[path] = "denied"
        # Every session's own temporary directory, the others' as much as its own: only its own
        # child stays open, exactly as the path is spelt and resolved, never through a link.
        # Named where it really is (/var is /private/var on macOS), as the installer's own
        # temporary directory is, so the sandbox finds the session's child beneath it.
        temps = os.path.realpath(request.session_temps)
        protected[temps] = (SESSION_TEMPS_REASON, "none")
        reads[temps] = "denied"
        own_temp = request.os_layer_temp_dir or request.temp_dir
        read_exceptions[temps] = (own_temp,) if own_temp is not None else ()
        # The harness's own temporary files, every process's: no session's place lies there.
        harness = os.path.realpath(request.harness_temps)
        protected[harness] = (HARNESS_TEMPS_REASON, "none")
        reads[harness] = "denied"
        # And the parents as they were named before each user had its own, where one is left;
        # one already refused here (named as this request's own parent) keeps its own reason.
        for left in map(os.path.realpath, request.earlier_temps):
            if left not in protected:
                protected[left] = (HARNESS_TEMPS_REASON, "none")
                reads[left] = "denied"
        # And every user's parents that are there, another user's as this user's own: this
        # user's own two, refused above, keep their reasons and the session's own child open.
        # Never resolved here: a link put at one's name after it was found is not followed.
        for parent in request.every_users_temps:
            if parent not in protected:
                protected[parent] = (HARNESS_TEMPS_REASON, "none")
                reads[parent] = "denied"
        # The temporary directories every session on the machine shares, both ways: what one
        # trial leaves there another reads or changes, and the harness keeps nothing there.
        # Always named whole. A place of the session's own that lies in one (a test's tree in
        # pytest's temporary directory, a session without the OS layer: the installer refuses a
        # sandboxed one a worktree there) is opened again there alone, exactly as the session's
        # own temporary directory is: read where it is one of the session's places, written where
        # the session writes it (its worktree, its home, its own temporary directory).
        for path in request.shared_temps:
            protected[path] = (SHARED_TEMP_REASON, "none")
            reads[path] = "denied"
            read_exceptions[path] = tuple(
                sorted({p for p in _own_places(request) if _inside(p, path)})
            )
            carved = tuple(sorted({p for p in _own_writes(request) if _inside(p, path)}))
            if carved:
                root_exceptions[path] = carved
    for path in request.withheld:
        # Assigned, not defaulted: a withheld record named as an ordinary protected root too
        # is withheld all the same, put back and refused to every read on every layer.
        protected[path] = (WITHHELD_REASON, "revert")
        reads[path] = "denied"
    for path in request.held_out:
        protected.setdefault(path, (HELD_OUT_REASON, "revert"))
        reads[path] = "denied"
    refusal = _whole_roots_refusal(request)
    if refusal is not None:
        raise ValueError(refusal)
    around = _around_the_worktree(request)
    for path in request.withheld_whole:
        if path not in around:
            # A root that holds none of the session's: refused whole, nothing opened, never put
            # back (an earlier run's place, written by none of this session's tools).
            watch = protected[path][1] if path in protected else "none"
            protected[path] = (WITHHELD_WHOLE_REASON, watch)
            reads[path] = "denied"
            continue
        excepted, interpreter = _own_in_place(request)
        # Assigned, not defaulted: refused to every read and write but the session's worktree in
        # its own place, whatever is made there later, the rest of the place included: the OS
        # layer opens the worktree alone, and the two layers say the same. Put back as it was if
        # it was already (a blind check's store, written by none of its tools), and otherwise
        # never: it is not snapshotted, so an entry made there by another process is refused,
        # not removed.
        watch = protected[path][1] if path in protected else "none"
        protected[path] = (WITHHELD_WHOLE_REASON, watch)
        reads[path] = "denied"
        read_exceptions[path] = (excepted, *interpreter)
        root_exceptions[path] = tuple(dict.fromkeys((*root_exceptions.get(path, ()), excepted)))
    answer_keys = sorted({str(worktree / "corpora"), *request.answer_keys})
    for path in answer_keys:
        protected.setdefault(path, (ANSWER_KEY_REASON, "revert"))
        reads[path] = "denied"
    if request.store_root is not None:
        protected[request.store_root] = (STORE_REASON, "journal")
    for path in protected:
        # A worktree inside one of the root's own exceptions is written there, not refused.
        if _inside(request.worktree, path) and not any(
            _inside(request.worktree, e) for e in root_exceptions.get(path, ())
        ):
            msg = (
                f"the protected path {path} contains the worktree, so every write would be refused"
            )
            raise ValueError(msg)
    return SessionConfig(
        profile=request.profile,
        role=request.role,
        worktree=request.worktree,
        own_branch=request.own_branch,
        store_root=request.store_root,
        state_dir=request.state_dir,
        protected_roots=tuple(
            ProtectedRoot(
                path=path,
                reason=reason,
                watch=watch,
                exceptions=root_exceptions.get(path, ()),
                reads=reads.get(path, "open"),
                read_exceptions=read_exceptions.get(path, ()),
                shell_writes="allowed" if path == outbox else "denied",
            )
            for path, (reason, watch) in sorted(protected.items())
        ),
        experiments=(
            ExperimentRule(
                root=str(worktree / "experiments"),
                frozen_marker="RESULT.md",
                always_frozen_name="CRITERIA.md",
            ),
        ),
        held_out=tuple(sorted(request.held_out)),
        answer_keys=tuple(answer_keys),
        read_roots=tuple(sorted(request.read_roots)),
        review_material=(
            ()
            if request.profile == "reviewer"
            else tuple(
                sorted(
                    {
                        *review_material(
                            worktree, Path(request.harness_root) if request.harness_root else None
                        ),
                        *request.extra_review_material,
                    }
                )
            )
        ),
        # Under hooks: off nothing is required to be read and no ceiling is measured; what the
        # session is given to read stays readable (its read exceptions above are the request's).
        required_reading=() if request.hooks == "off" else tuple(sorted(request.required_reading)),
        always_loaded=() if request.hooks == "off" else tuple(sorted(request.always_loaded)),
        token_ceiling=request.token_ceiling,
        tools_allowed=tuple(sorted(_tools_allowed(request))),
        installation=installation,
        watchdog_seconds=WATCHDOG_SECONDS,
        hook_timeout_seconds=HOOK_TIMEOUT_SECONDS,
        survivor_reaper=reaper_on,
        os_layer=request.os_layer_temp_dir is not None,
        web=web,
        after_compaction=tuple(sorted(request.after_compaction)),
        compaction_note=request.compaction_note,
    )


#: The configuration's fields left out of its written bytes when empty: only a reviewer whose
#: run allows compaction has the first two, only a session inside the OS layer the third, and
#: only a researcher the last, so every other session's configuration keeps its bytes.
_LEFT_OUT_WHEN_EMPTY = (
    "after_compaction",
    "compaction_note",
    "os_layer",
    "worktree_identity",
    "web",
)


def config_bytes(config: SessionConfig) -> bytes:
    """The configuration's bytes as the installer writes them and the hooks read them."""
    absent = {name for name in _LEFT_OUT_WHEN_EMPTY if not getattr(config, name)}
    return _dump(config.model_dump(mode="json", exclude=absent))


#: Where :func:`protected_in_a_worktree` places the role session it asks about. Nothing is
#: read from or written to it: the configuration is only built.
_ASKED_ABOUT = PurePosixPath("/physgate-protected-roots")


def protected_in_a_worktree() -> tuple[tuple[PurePosixPath, tuple[PurePosixPath, ...]], ...]:
    """Every root the hook layer protects inside a role session's worktree, relative to it.

    Each comes with the paths beneath it a session may still write. They are read from
    the configuration :func:`build_config` gives a role session, never listed a second
    time, so a root added there is one here too. The protected roots are counted (the
    answer-carrying corpora among them), and the experiments directory, whose criteria
    and results are frozen. What lies outside the worktree (the session's settings,
    state and home, the hook installation) is left out. The orchestrator's own additions
    are left out too: they are the run's records and git's files, outside the worktree
    or its ``.git`` entry.
    """
    worktree = _ASKED_ABOUT / "worktree"
    session = _ASKED_ABOUT / "session"
    config = build_config(
        InstallRequest(
            profile="role",
            role="asked",
            worktree=str(worktree),
            own_branch=None,
            store_root=None,
            state_dir=str(session / "state"),
            target_dir=str(session / "settings"),
            claude_config_dir=str(session / "config"),
            user_home=str(session / "home"),
            token_ceiling=1,
        ),
        Installation(
            interpreter=str(session / "python"),
            package_dir=str(session / "package"),
            environment_root=str(session / "environment"),
            base_prefix=str(session / "base"),
        ),
    )

    def inside(path: str) -> PurePosixPath | None:
        """``path`` relative to the worktree, if it lies beneath it."""
        at = PurePosixPath(path)
        if at == worktree or not at.is_relative_to(worktree):
            return None
        return at.relative_to(worktree)

    found: dict[PurePosixPath, tuple[PurePosixPath, ...]] = {}
    for root in config.protected_roots:
        at = inside(root.path)
        if at is not None:
            allowed = (inside(exception) for exception in root.exceptions)
            found[at] = tuple(sorted(a for a in allowed if a is not None))
    for rule in config.experiments:
        at = inside(rule.root)
        if at is not None:
            found.setdefault(at, ())
    return tuple(sorted(found.items()))


def render_settings(
    config: SessionConfig,
    config_path: str,
    config_sha256: str,
    registry: Mapping[str, HookSpec],
    api_key_helper: str | None = None,
) -> dict[str, object]:
    """The settings file: one command per event, naming every hook module that handles it.

    A hook wired for some profiles alone (:data:`PROFILE_HOOKS`) is named for those only,
    whatever registry is passed, so every other session's settings keep the bytes they had.
    """
    trampoline = str(Path(config.installation.package_dir) / "hooks" / "trampoline.sh")
    hooks: dict[str, object] = {}
    registry = {
        name: spec
        for name, spec in registry.items()
        if config.profile in PROFILE_HOOKS.get(name, (config.profile,))
    }
    for event in EVENTS:
        names = sorted(name for name, spec in registry.items() if event in spec.handlers)
        if not names:
            continue
        command = shlex.join(
            [
                "/bin/sh",
                trampoline,
                str(config.watchdog_seconds),
                config.installation.interpreter,
                "-I",
                "-m",
                "physgate.hooks",
                event,
                "--hooks",
                ",".join(names),
                "--config",
                config_path,
                "--config-sha256",
                config_sha256,
            ]
        )
        group: dict[str, object] = {
            "hooks": [
                {"type": "command", "command": command, "timeout": config.hook_timeout_seconds}
            ]
        }
        if event in _TOOL_EVENTS:
            group["matcher"] = "*"
        hooks[event] = [group]
    settings: dict[str, object] = {
        "disableAllHooks": False,
        "hooks": hooks,
        "permissions": {"deny": list(PROFILE_DENIED[config.profile])},
    }
    if config.web is not None:
        # A researcher's alone. The binary's own check of each fetched domain is a request to
        # the provider outside the recording proxy (measured on the pinned 2.1.301); with this
        # set it makes none, and the settings' digest is the record that it was set.
        settings["skipWebFetchPreflight"] = True
        settings["permissions"] = {
            "deny": [*PROFILE_DENIED[config.profile], *web_fetch_denials(config.web)]
        }
    if api_key_helper is not None:
        settings["apiKeyHelper"] = api_key_helper
    return settings


#: The rule lists of a permissions block: each a list of rule names, as the binary reads them.
RULE_LISTS = ("allow", "ask", "deny", "additionalDirectories")


def _rules(name: str, value: object) -> list[str]:
    """``value`` as the list of rule names a permissions block holds under ``name``.

    A list or a tuple of strings, which is what this module's own deny lists are. Anything else
    is refused, never written: a file whose rule list is a string, a mapping or ``null`` is not
    one the binary is known to read its deny from.

    Raises:
        ValueError: ``value`` is not a list or a tuple of strings.
    """
    if not isinstance(value, (list, tuple)) or not all(isinstance(rule, str) for rule in value):
        msg = (
            f"a settings layer's permissions.{name} is not a list of rule names "
            f"({type(value).__name__}), so it is not merged into the session's settings"
        )
        raise ValueError(msg)
    return list(value)


def _merge(settings: dict[str, object], more: Mapping[str, object]) -> None:
    """Merge ``more`` into ``settings``: a permissions block adds to theirs, its deny included.

    Never a plain update: a ``permissions`` key of ``more`` would replace the whole block, and the
    web tools' deny with it. The block is held to its form first, and what is not of it is
    refused before anything is replaced: the block a mapping, each of its rule lists
    (:data:`RULE_LISTS`) a list or a tuple of rule names. A deny is added to the session's own,
    whose rules stay, first and each once.

    Raises:
        ValueError: ``more`` carries a permissions block that is not of that form, or the
            settings it is merged into hold no deny list of their own.
    """
    for key, value in more.items():
        if key != "permissions":
            settings[key] = value
            continue
        own = settings.get(key)
        if not isinstance(value, Mapping) or not isinstance(own, dict):
            msg = (
                "a settings layer's permissions are not a mapping of rule lists "
                f"({type(value).__name__}), so they are not merged into the session's settings"
            )
            raise ValueError(msg)
        merged = {name: _rules(name, rule) for name, rule in value.items() if name in RULE_LISTS}
        held = _rules("deny", own.get("deny"))
        for name, rule in value.items():
            own[name] = merged.get(name, rule)
        own["deny"] = [*held, *(r for r in merged.get("deny", ()) if r not in held)]


def _require_denied(settings: Mapping[str, object], profile: Profile) -> None:
    """Refuse settings that do not carry ``profile``'s deny, whatever was merged into them.

    The last check before the settings are written, and independent of the merge: the deny is a
    list of rule names holding every tool the profile is denied.

    Raises:
        ValueError: it is not.
    """
    permissions = settings.get("permissions")
    deny = permissions.get("deny") if isinstance(permissions, Mapping) else None
    if (
        not isinstance(deny, list)
        or not all(isinstance(rule, str) for rule in deny)
        or not set(PROFILE_DENIED[profile]) <= set(deny)
    ):
        msg = (
            f"the session's settings do not deny {', '.join(PROFILE_DENIED[profile])} to the "
            f"{profile} profile (permissions.deny is {deny!r}), so they are not written"
        )
        raise ValueError(msg)


def _dump(value: object) -> bytes:
    return (json.dumps(value, sort_keys=True, indent=2) + "\n").encode()


def _make_file_tool_dirs(worktree: str) -> None:
    """Make the worktree's proposals, completion and disputes directories before its session starts.

    The OS layer write-denies each to every shell command, so that only the file tools, which the
    hooks check, write there. A denied path that does not exist is named only where its parent
    does, and a command could otherwise make it, or move a directory of its own into its place,
    before any file was written. Each step is made as a directory here, if missing, and never
    followed through a link a role session left.

    Raises:
        ValueError: a step of a path is there and is not a plain directory.
    """
    if not os.path.isdir(worktree):
        return
    for held in (PROPOSALS_DIR, COMPLETION_DIR, DISPUTES_DIR):
        step = worktree
        for part in Path(held).parts:
            step = os.path.join(step, part)
            if os.path.islink(step) or (os.path.lexists(step) and not os.path.isdir(step)):
                msg = f"{step} is not a directory, so the file tools' writes have no place held"
                raise ValueError(msg)
            if not os.path.lexists(step):
                os.mkdir(step)


def _make_zdotdir(target: Path, home: str) -> str:
    """Make the empty directory the session's ``ZDOTDIR`` names, in its settings directory.

    zsh reads its startup files from there and not from the home, in every shell the binary
    starts outside the sandbox; the settings directory is written by no session.

    Raises:
        ValueError: it is there already and is not an empty directory of its own, or it lies
            in the session's home.
    """
    where = target / shell_startup.ZDOTDIR_NAME
    if not os.path.lexists(where):
        where.mkdir(mode=0o755)
    refusal = shell_startup.zdotdir_refusal(str(where), home)
    if refusal is not None:
        raise ValueError(refusal)
    return str(where)


def worktree_identity(worktree: str) -> WorktreeIdentity | None:
    """The worktree's device and inode as it stands, or ``None`` where it does not exist yet.

    Raises:
        ValueError: the worktree's path is itself a link: a hook could not tell the directory the
            session was given from wherever the link points later.
    """
    try:
        st = os.lstat(worktree)
    except FileNotFoundError:
        return None
    if stat.S_ISLNK(st.st_mode):
        msg = f"the worktree {worktree} is a link; a session is installed in a directory"
        raise ValueError(msg)
    if not stat.S_ISDIR(st.st_mode):
        msg = f"the worktree {worktree} is not a directory"
        raise ValueError(msg)
    return WorktreeIdentity(device=st.st_dev, inode=st.st_ino)


def _own_writes(request: InstallRequest) -> tuple[str, ...]:
    """The places the session's own tools write: its worktree, its home, its temporary directory."""
    places = [request.worktree, request.user_home]
    places += [p for p in (request.os_layer_temp_dir, request.temp_dir) if p is not None]
    return tuple(places)


def _own_places(request: InstallRequest) -> tuple[str, ...]:
    """Every place the request names as the session's own, to write or to read."""
    places = [
        request.worktree,
        request.user_home,
        request.state_dir,
        request.target_dir,
        request.claude_config_dir,
        *request.required_reading,
        *request.always_loaded,
        *request.read_roots,
        *request.os_layer_readable,
    ]
    places += [p for p in (request.os_layer_temp_dir, request.temp_dir) if p is not None]
    return tuple(places)


def _own_temp(request: InstallRequest) -> str | None:
    """The session's own temporary directory, refused where it is missing or unusable.

    Raises:
        ValueError: a role, baseline or reviewer session has none; two are given; or it is too
            long for the binary to take, which would replace it with the shared one.
    """
    if request.os_layer_temp_dir is not None and request.temp_dir is not None:
        msg = "a session has one temporary directory of its own: the OS layer's, or another"
        raise ValueError(msg)
    temp = request.os_layer_temp_dir or request.temp_dir
    if temp is not None and request.profile in OWN_TEMP_PROFILES:
        # Directly beneath the one parent, which every other session is refused: a directory
        # anywhere else would be open to every session of the user, all running as one uid.
        parent = os.path.realpath(request.session_temps)
        if os.path.realpath(os.path.dirname(temp.rstrip("/"))) != parent or not os.path.basename(
            temp.rstrip("/")
        ):
            msg = (
                f"the session's temporary directory ({temp}) must lie directly beneath "
                f"{request.session_temps}, the one parent no other session reads or writes"
            )
            raise ValueError(msg)
    if temp is None:
        if request.profile in OWN_TEMP_PROFILES:
            msg = (
                f"a {request.profile} session is installed only with a temporary directory of "
                "its own (os_layer_temp_dir or temp_dir): without one, Claude Code keeps its "
                "temporary files in the directory every session of the user shares, which the "
                "session may not read"
            )
            raise ValueError(msg)
        return None
    if len(temp) > OS_LAYER_TEMP_LIMIT:
        msg = (
            f"the session's temporary directory ({temp}) is longer than "
            f"{OS_LAYER_TEMP_LIMIT} characters, and Claude Code would replace it with "
            "the directory every session of the user shares"
        )
        raise ValueError(msg)
    return temp


def install(
    request: InstallRequest,
    registry: Mapping[str, HookSpec],
    installation: Installation | None = None,
) -> Installed:
    """Write the session's configuration and settings file; return how to spawn it.

    Raises:
        ValueError: among others, a role or baseline session without the run's session
            directories, or a role, baseline or reviewer session without a temporary directory
            of its own; nothing is written.
    """
    if request.profile in SESSIONS_WITHHELD_PROFILES and request.sessions_root is None:
        msg = (
            "a role or baseline session is installed only with the run's session directories "
            "(sessions_root): without them its tools could read every other session's login "
            "and stream"
        )
        if request.profile == "researcher":
            msg = msg.replace("a role or baseline session", "a researcher's session")
        raise ValueError(msg)
    if request.profile == "researcher" and request.os_layer_temp_dir is not None:
        msg = (
            "a researcher's session runs no command, so it is installed with no sandbox for "
            "one (os_layer_temp_dir); its temporary directory is temp_dir"
        )
        raise ValueError(msg)
    own_temp = _own_temp(request)
    if request.profile in OWN_TEMP_PROFILES:
        # Before anything is written: the binary's snapshot step sources the home's startup
        # files outside the sandbox, once, as the session starts.
        # The harness holds a place in the home it gives a session, and judges what the
        # home holds: never in the home of whoever runs the install.
        if shell_startup.own_home_refusal(request.user_home) is not None:
            msg = (
                f"a {request.profile} session is installed only with a home of its own, and "
                f"{request.user_home} is the home of the user who runs the install"
            )
            raise ValueError(msg)
        found = shell_startup.home_refusal(request.user_home)
        if found is not None:
            raise ValueError(found)
    helper = request.api_key_helper
    if helper is not None and not any(
        _inside(helper, root) for root in (request.target_dir, request.state_dir)
    ):
        msg = "the key helper must live in the session's files or its state directory"
        raise ValueError(msg)
    if request.os_layer_temp_dir is not None:
        # Before anything is written. A worktree in a place the sandbox makes writable
        # shares the placeholders the Linux sandbox lays in its ancestors with every other
        # session there, and their commands abort each other's: refused for every
        # sandboxed session, a role's or the raw agent's.
        writable = (*machine_writable(), request.user_home, request.os_layer_temp_dir)
        misplaced = placement_refusal(Path(request.worktree), writable)
        if misplaced is not None:
            raise ValueError(misplaced)
    installation = installation or current_installation()
    config = build_config(request, installation)
    identity = worktree_identity(request.worktree)
    if identity is not None:
        config = config.model_copy(update={"worktree_identity": identity})
    target = Path(request.target_dir)
    target.mkdir(parents=True, exist_ok=True)
    config_path = target / CONFIG_NAME
    written = config_bytes(config)
    # The shape is validated where it is written, through the schema, on the very
    # bytes the hooks will read and whose digest they carry: the hooks validate
    # them again with the standard-library validator a test holds to this one.
    if SessionConfig.model_validate_json(written) != config:
        msg = "the configuration does not read back as the one that was built"
        raise ValueError(msg)
    config_path.write_bytes(written)
    settings = render_settings(
        config,
        str(config_path),
        digest(written),
        wired_hooks(request, registry),
        request.api_key_helper,
    )
    spawn_env = {"CLAUDE_CONFIG_DIR": request.claude_config_dir}
    if request.profile in OWN_TEMP_PROFILES:
        spawn_env[shell_startup.ZDOTDIR] = _make_zdotdir(target, request.user_home)
        # Every startup file a shell would run from the home: its place is held by an empty
        # directory, before the OS layer's rules name what is there.
        shell_startup.hold(request.user_home)
    if own_temp is not None:
        # The binary keeps the session's temporary files here, its background commands' output
        # among them, and not in the directory every session of the user shares (``TMPDIR`` was
        # measured to move nothing).
        spawn_env["CLAUDE_CODE_TMPDIR"] = own_temp
        # And every program the session runs, the binary's own commands and a tool of the
        # environment among them: an interpreter's and a compiler's temporary files are made in
        # the session's own directory (the hooks' trampoline unsets it for the hook it runs, whose
        # own files are never kept where the session writes). Inside the OS layer the binary points
        # its sandboxed commands at a directory beneath it (measured on 2.1.301 and 2.1.322).
        # Where it really is: a tool that writes a path relative to the place it resolves writes
        # the one its TMPDIR names.
        spawn_env["TMPDIR"] = os.path.realpath(own_temp)
    if request.profile in OWN_TEMP_PROFILES:
        # No command goes to the background, by any route the binary offers (asked for, past its
        # timeout, or on its own): its output would be left in the session's own temporary
        # directory for a Read, and no file tool reads there (see ``paths._rules``).
        spawn_env["CLAUDE_CODE_DISABLE_BACKGROUND_TASKS"] = "1"
    temp = request.os_layer_temp_dir
    if temp is not None:
        readable = request.os_layer_readable
        if config.survivor_reaper:
            # Nothing a command starts outlives it: the reaper runs as each sandboxed
            # command's first process, named by the shell prefix, and must be readable there.
            if not request.spawns_with_canary:
                msg = (
                    "a session with the survivor reaper must be spawned with its canary "
                    f"exported ({reaper_install.CANARY_EXPORT.strip()} before the exec of the "
                    "binary, as the dispatcher's held spawn does); this spawner does not say so"
                )
                raise ValueError(msg)
            reaper_dir = reaper_install.place(
                target, config.installation.base_prefix, target / SETTINGS_NAME
            )
            readable = (*readable, str(reaper_dir))
            spawn_env.update(reaper_install.spawn_env(reaper_dir))
        _make_file_tool_dirs(request.worktree)
        policy = sandbox_policy(
            # Under hooks: off the hooks drop the discipline and the OS layer keeps every rule it
            # gives a full role session: the arm switches off hooks, not the operating system's
            # layer, so the layer is generated from the registry a full session's hooks read.
            config if request.hooks == "on" else build_config(full_session(request), installation),
            home=request.user_home,
            temp_dir=temp,
            readable=readable,
            claude_temp=request.shared_claude_temp,
            network=request.os_layer_network,
        )
        _merge(settings, policy.settings)
    _require_denied(settings, config.profile)
    settings_path = target / SETTINGS_NAME
    settings_path.write_bytes(_dump(settings))
    unenforced = (
        f"{NETWORK_UNENFORCED}: no OS layer was installed (no --os-layer-temp was given)"
        if request.os_layer_network == "none" and temp is None
        else None
    )
    return Installed(
        settings_path=settings_path,
        config_path=config_path,
        spawn_args=("--setting-sources", "", "--settings", str(settings_path)),
        spawn_env=spawn_env,
        network_unenforced=unenforced,
    )
