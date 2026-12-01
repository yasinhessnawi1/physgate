"""The hot path's validators: the same rules as the pydantic schema, without pydantic.

Every agent tool call starts a hook process, and a hook has 200 ms. Importing
the validation library and building its models cost several times that on the
development machine, so on this one path the session configuration and the
event description are validated here, with the standard library only.

**The pydantic models in** :mod:`physgate.hooks.config` **stay the schema.** The
generator validates the configuration with them when it writes it, and the
configuration is then protected by its digest. This module must accept and
refuse exactly the inputs they do; a test compares the two on the existing
cases and on thousands of generated ones, and a change to either that makes
them disagree fails it. Two validators drifting apart is the class of defect
the state package's reviews kept finding, which is why this one is held to the
other by a test and not by care.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
from typing import TYPE_CHECKING

from physgate.hooks.exceptions import HookError, SessionConfigMismatchError

if TYPE_CHECKING:
    from collections.abc import Mapping
    from typing import Any

EVENTS = (
    "SessionStart",
    "PreToolUse",
    "PostToolUse",
    "PostToolUseFailure",
    "Stop",
    "SessionEnd",
)
PROFILES = ("role", "reviewer", "orchestrator", "baseline", "researcher")
READ_ROOT_PROFILES = ("reviewer", "researcher")
WATCHES = ("revert", "journal", "halt", "log", "record", "none")
READS = ("open", "shell_denied", "denied")
WATCHDOG_MARGIN_SECONDS = 10
_SESSION_ID = re.compile(r"[A-Za-z0-9_-]{1,128}")
_SHA256 = re.compile(r"[0-9a-f]{64}")
_SURROGATE = re.compile("[\ud800-\udfff]")
_SURROGATE_ESCAPE = re.compile(r"\\u[dD][89a-fA-F]")


class LeanValidationError(HookError):
    """The configuration or the event description is not valid."""


def _fail(where: str, why: str) -> LeanValidationError:
    return LeanValidationError(f"{where}: {why}")


def _object(
    value: object, where: str, fields: tuple[str, ...], optional: tuple[str, ...] = ()
) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise _fail(where, "must be an object")
    extra = set(value) - set(fields) - set(optional)
    if extra:
        raise _fail(where, f"unknown field {sorted(extra)[0]!r}")
    missing = [f for f in fields if f not in value]
    if missing:
        raise _fail(where, f"missing field {missing[0]!r}")
    return value


def _string(value: object, where: str, *, min_length: int = 0) -> str:
    if not isinstance(value, str):
        raise _fail(where, "must be a string")
    if len(value) < min_length:
        raise _fail(where, f"must be at least {min_length} characters")
    return value


def _absolute(value: object, where: str) -> str:
    text = _string(value, where, min_length=2)
    if not text.startswith("/"):
        raise _fail(where, "must be an absolute path")
    return text


def _optional(value: object, where: str, check: Any) -> Any:  # noqa: ANN401 - mirrors the check
    return None if value is None else check(value, where)


def _positive_int(value: object, where: str) -> int:
    # Strict: a boolean is not an integer and a float is not one either.
    if isinstance(value, bool) or not isinstance(value, int):
        raise _fail(where, "must be an integer")
    if value <= 0:
        raise _fail(where, "must be greater than 0")
    return value


def _bool(value: object, where: str) -> bool:
    if not isinstance(value, bool):
        raise _fail(where, "must be a boolean")
    return value


def _choice(value: object, where: str, choices: tuple[str, ...]) -> str:
    if not isinstance(value, str) or value not in choices:
        raise _fail(where, f"must be one of {', '.join(choices)}")
    return value


def _strings(value: object, where: str, check: Any) -> tuple[Any, ...]:  # noqa: ANN401
    if not isinstance(value, list):
        raise _fail(where, "must be an array")
    return tuple(check(item, f"{where}[{n}]") for n, item in enumerate(value))


class LeanRoot:
    """A protected root."""

    __slots__ = (
        "exceptions",
        "path",
        "read_exceptions",
        "reads",
        "reason",
        "shell_writes",
        "watch",
    )

    def __init__(self, raw: object, where: str) -> None:
        """Validate one root. Every field but its path, reason and watch may be omitted."""
        data = _object(
            raw,
            where,
            ("path", "reason", "watch"),
            optional=("exceptions", "reads", "read_exceptions", "shell_writes"),
        )
        self.path: str = _absolute(data["path"], f"{where}.path")
        self.reason: str = _string(data["reason"], f"{where}.reason", min_length=1)
        self.exceptions: tuple[str, ...] = (
            _strings(data["exceptions"], f"{where}.exceptions", _absolute)
            if "exceptions" in data
            else ()
        )
        self.watch: str = _choice(data["watch"], f"{where}.watch", WATCHES)
        # Read by the OS layer, not by any hook; validated so the file stays whole.
        self.reads: str = (
            _choice(data["reads"], f"{where}.reads", READS) if "reads" in data else "open"
        )
        self.read_exceptions: tuple[str, ...] = (
            _strings(data["read_exceptions"], f"{where}.read_exceptions", _absolute)
            if "read_exceptions" in data
            else ()
        )
        self.shell_writes: str = (
            _choice(data["shell_writes"], f"{where}.shell_writes", ("denied", "allowed"))
            if "shell_writes" in data
            else "denied"
        )


class LeanExperiment:
    """The frozen-experiment rule."""

    __slots__ = ("always_frozen_name", "frozen_marker", "root")

    def __init__(self, raw: object, where: str) -> None:
        """Validate one rule."""
        data = _object(raw, where, ("root", "frozen_marker", "always_frozen_name"))
        self.root: str = _absolute(data["root"], f"{where}.root")
        self.frozen_marker: str = _string(
            data["frozen_marker"], f"{where}.frozen_marker", min_length=1
        )
        self.always_frozen_name: str = _string(
            data["always_frozen_name"], f"{where}.always_frozen_name", min_length=1
        )


class LeanInstallation:
    """Where the hook code runs from."""

    __slots__ = ("base_prefix", "environment_root", "interpreter", "package_dir")

    def __init__(self, raw: object, where: str) -> None:
        """Validate the installation."""
        fields = ("interpreter", "package_dir", "environment_root", "base_prefix")
        data = _object(raw, where, fields)
        self.interpreter: str = _absolute(data["interpreter"], f"{where}.interpreter")
        self.package_dir: str = _absolute(data["package_dir"], f"{where}.package_dir")
        self.environment_root: str = _absolute(
            data["environment_root"], f"{where}.environment_root"
        )
        self.base_prefix: str = _absolute(data["base_prefix"], f"{where}.base_prefix")


_CONFIG_FIELDS = (
    "profile", "role", "worktree", "own_branch", "store_root", "state_dir", "protected_roots",
    "experiments", "held_out", "answer_keys", "read_roots", "review_material", "required_reading",
    "always_loaded", "token_ceiling",
    "tools_allowed", "installation", "watchdog_seconds", "hook_timeout_seconds",
    "survivor_reaper",
)  # fmt: skip
#: Left out of the written configuration of every session but a reviewer whose run allows
#: compaction (the first two), a session inside the OS layer (the third) and a researcher (the
#: last), so every other configuration keeps its bytes.
_OPTIONAL_CONFIG_FIELDS = (
    "after_compaction",
    "compaction_note",
    "os_layer",
    "worktree_identity",
    "web",
)


def _count(value: object, where: str) -> int:
    # Strict: a boolean is not an integer and a float is not one either.
    if isinstance(value, bool) or not isinstance(value, int):
        raise _fail(where, "must be an integer")
    if value < 0:
        raise _fail(where, "must be greater than or equal to 0")
    return value


class LeanIdentity:
    """A worktree's device and inode, as the schema's ``WorktreeIdentity`` holds them."""

    __slots__ = ("device", "inode")

    def __init__(self, raw: object, where: str) -> None:
        """Validate the identity."""
        data = _object(raw, where, ("device", "inode"))
        self.device: int = _count(data["device"], f"{where}.device")
        self.inode: int = _count(data["inode"], f"{where}.inode")


def _note(value: object, where: str) -> str:
    return _string(value, where, min_length=1)


class LeanBlockList:
    """One block list of a researcher's web rules, as the schema's ``WebBlockList`` holds it."""

    __slots__ = ("path", "sha256", "table")

    def __init__(self, raw: object, where: str) -> None:
        """Validate one list's file, table and digest."""
        data = _object(raw, where, ("path", "table", "sha256"))
        self.path: str = _absolute(data["path"], f"{where}.path")
        self.table: str = _string(data["table"], f"{where}.table", min_length=1)
        sha256 = _string(data["sha256"], f"{where}.sha256")
        if not _SHA256.fullmatch(sha256):
            raise _fail(f"{where}.sha256", "is not a SHA-256 in lower-case hex")
        self.sha256: str = sha256


class LeanWeb:
    """A researcher's web rules, as the schema's ``WebRules`` holds them."""

    __slots__ = ("block_lists", "ca_file", "endpoints", "no_proxy", "proxy", "record")

    def __init__(self, raw: object, where: str) -> None:
        """Validate the rules."""
        fields = ("proxy", "ca_file", "no_proxy", "endpoints", "block_lists", "record")
        data = _object(raw, where, fields)
        self.proxy: str = _string(data["proxy"], f"{where}.proxy", min_length=1)
        self.ca_file: str = _absolute(data["ca_file"], f"{where}.ca_file")
        self.no_proxy: str = _string(data["no_proxy"], f"{where}.no_proxy", min_length=1)
        self.endpoints: tuple[str, ...] = _strings(data["endpoints"], f"{where}.endpoints", _note)
        self.block_lists: tuple[LeanBlockList, ...] = _strings(
            data["block_lists"], f"{where}.block_lists", LeanBlockList
        )
        self.record: str = _absolute(data["record"], f"{where}.record")


def _compaction_refusal(config: LeanConfig) -> str | None:
    """The schema's ``compaction_refusal``, on the lean configuration."""
    if not config.after_compaction and config.compaction_note is None:
        return None
    if config.profile != "reviewer":
        return "only a reviewer reads again after a compaction"
    if (not config.after_compaction) or config.compaction_note is None:
        return "a reviewer is told the compaction note exactly when it reads again after one"
    if not set(config.after_compaction) <= set(config.required_reading):
        return "a file read again after a compaction is one of the required reading"
    return None


class LeanConfig:
    """The session configuration, validated with the same rules as the schema."""

    __slots__ = _CONFIG_FIELDS + _OPTIONAL_CONFIG_FIELDS

    def __init__(self, raw: object) -> None:
        """Validate a parsed configuration."""
        data = _object(raw, "configuration", _CONFIG_FIELDS, _OPTIONAL_CONFIG_FIELDS)
        self.profile: str = _choice(data["profile"], "profile", PROFILES)
        self.role: str | None = _optional(data["role"], "role", _string)
        self.worktree: str = _absolute(data["worktree"], "worktree")
        self.own_branch: str | None = _optional(data["own_branch"], "own_branch", _string)
        self.store_root: str | None = _optional(data["store_root"], "store_root", _absolute)
        self.state_dir: str = _absolute(data["state_dir"], "state_dir")
        self.protected_roots: tuple[LeanRoot, ...] = _strings(
            data["protected_roots"], "protected_roots", LeanRoot
        )
        self.experiments: tuple[LeanExperiment, ...] = _strings(
            data["experiments"], "experiments", LeanExperiment
        )
        self.held_out: tuple[str, ...] = _strings(data["held_out"], "held_out", _absolute)
        self.answer_keys: tuple[str, ...] = _strings(data["answer_keys"], "answer_keys", _absolute)
        self.read_roots: tuple[str, ...] = _strings(data["read_roots"], "read_roots", _absolute)
        self.review_material: tuple[str, ...] = _strings(
            data["review_material"], "review_material", _absolute
        )
        self.required_reading: tuple[str, ...] = _strings(
            data["required_reading"], "required_reading", _absolute
        )
        self.always_loaded: tuple[str, ...] = _strings(
            data["always_loaded"], "always_loaded", _absolute
        )
        self.token_ceiling: int = _positive_int(data["token_ceiling"], "token_ceiling")
        self.tools_allowed: tuple[str, ...] = _strings(
            data["tools_allowed"], "tools_allowed", _string
        )
        self.installation: LeanInstallation = LeanInstallation(data["installation"], "installation")
        self.watchdog_seconds: int = _positive_int(data["watchdog_seconds"], "watchdog_seconds")
        self.hook_timeout_seconds: int = _positive_int(
            data["hook_timeout_seconds"], "hook_timeout_seconds"
        )
        self.survivor_reaper: bool = _bool(data["survivor_reaper"], "survivor_reaper")
        self.os_layer: bool = _bool(data.get("os_layer", False), "os_layer")
        #: The worktree's device and inode at the install, or ``None`` (a configuration written
        #: before the field, or for a worktree not made yet).
        self.worktree_identity: LeanIdentity | None = _optional(
            data.get("worktree_identity"), "worktree_identity", LeanIdentity
        )
        self.after_compaction: tuple[str, ...] = _strings(
            data.get("after_compaction", []), "after_compaction", _absolute
        )
        self.compaction_note: str | None = _optional(
            data.get("compaction_note"), "compaction_note", _note
        )
        #: A researcher's web rules, or ``None`` for every other session.
        self.web: LeanWeb | None = _optional(data.get("web"), "web", LeanWeb)
        if self.profile == "role" and not self.role:
            raise _fail("role", "a role session must name its role")
        if (self.profile in READ_ROOT_PROFILES) != bool(self.read_roots):
            raise _fail(
                "read_roots",
                "a reviewer or a researcher reads only beneath its read roots, and only they "
                "have them",
            )
        if (self.profile == "researcher") != (self.web is not None):
            raise _fail(
                "web", "a researcher's web calls are held to its web rules, and only it has them"
            )
        if self.profile == "reviewer" and self.review_material:
            raise _fail("review_material", "a reviewer is not withheld what it reviews with")
        if self.watchdog_seconds + WATCHDOG_MARGIN_SECONDS > self.hook_timeout_seconds:
            raise _fail(
                "watchdog_seconds",
                f"must fire at least {WATCHDOG_MARGIN_SECONDS} s before Claude Code's hook "
                "timeout; otherwise a hung hook lets the tool run",
            )
        why = _compaction_refusal(self)
        if why is not None:
            raise _fail("after_compaction", why)


class LeanInput:
    """The part of Claude Code's event description the hooks rely on.

    Unknown fields are ignored, as in the schema: the description is a vendor
    contract that gains fields between versions.
    """

    __slots__ = (
        "agent_id", "cwd", "error", "hook_event_name", "session_id", "source", "tool_input",
        "tool_name", "tool_response", "tool_use_id",
    )  # fmt: skip

    def __init__(self, raw: object) -> None:
        """Validate a parsed event description."""
        if not isinstance(raw, dict):
            raise _fail("event", "must be an object")
        for name in ("session_id", "cwd", "hook_event_name"):
            if name not in raw:
                raise _fail("event", f"missing field {name!r}")
        session_id = _string(raw["session_id"], "session_id")
        if not _SESSION_ID.fullmatch(session_id):
            raise _fail("session_id", "is not a plain identifier")
        self.session_id: str = session_id
        self.cwd: str = _string(raw["cwd"], "cwd")
        self.hook_event_name: str = _choice(raw["hook_event_name"], "hook_event_name", EVENTS)
        self.tool_name: str | None = _optional(raw.get("tool_name"), "tool_name", _string)
        tool_input = raw.get("tool_input")
        if tool_input is not None and not isinstance(tool_input, dict):
            raise _fail("tool_input", "must be an object")
        self.tool_input: Mapping[str, Any] | None = tool_input
        self.tool_response: Any = raw.get("tool_response")
        self.tool_use_id: str | None = _optional(raw.get("tool_use_id"), "tool_use_id", _string)
        self.agent_id: str | None = _optional(raw.get("agent_id"), "agent_id", _string)
        self.error: str | None = _optional(raw.get("error"), "error", _string)
        self.source: str | None = _optional(raw.get("source"), "source", _string)


def _json(data: bytes | str) -> object:
    """Parse a JSON document the way the schema's parser does, or refuse it.

    Three differences from :func:`json.loads` had to be closed, all found by
    generated inputs: bytes are read as UTF-8 and nothing else (the standard
    library guesses UTF-16 and UTF-32, and skips a byte-order mark); a lone
    surrogate anywhere in the document, raw or escaped, in a key or a value, is
    refused rather than kept as text; and a document nested deeper than the
    schema's parser goes is refused (:data:`MAX_DEPTH`).
    """
    try:
        text = data.decode("utf-8") if isinstance(data, bytes) else data
        if _SURROGATE.search(text):
            raise _fail("json", "the document holds a lone surrogate, which is not text")
        parsed = json.loads(text)
    except ValueError as exc:
        raise _fail("json", str(exc)) from None
    except RecursionError:
        # Far past the schema's own limit; the standard library gives up first.
        raise _fail("json", "the document is nested too deeply") from None
    # A value that deep needs that many brackets before it, so a document with
    # fewer is not walked at all, which is every ordinary event.
    if text.count("[") + text.count("{") >= MAX_DEPTH and _depth(parsed) > MAX_DEPTH:
        raise _fail("json", f"the document is nested more than {MAX_DEPTH} values deep")
    # An escaped surrogate survives parsing only when it is unpaired; a pair
    # becomes one character. The walk runs only when an escape that could be
    # one is present at all, which a tool input almost never holds.
    if _SURROGATE_ESCAPE.search(text) and _holds_a_surrogate(parsed):
        raise _fail("json", "the document holds a lone surrogate, which is not text")
    return parsed


#: The deepest value the schema's parser accepts, the document itself at depth 1:
#: pydantic-core 2.46.5 refuses a document holding a value at depth 202, whether
#: that value is a container, empty or not, or a scalar. Found by probing, not
#: assumed: 3,000 random chains of arrays and objects, 190 to 215 deep, in every
#: part of an event, were decided by this rule exactly as the schema decides them.
MAX_DEPTH = 201


def _depth(value: object) -> int:
    """The depth of the deepest value in ``value``, which itself is at depth 1."""
    deepest = 0
    stack = [(value, 1)]
    while stack:
        item, depth = stack.pop()
        deepest = max(deepest, depth)
        if isinstance(item, dict):
            stack.extend((inner, depth + 1) for inner in item.values())
        elif isinstance(item, list):
            stack.extend((inner, depth + 1) for inner in item)
    return deepest


def _holds_a_surrogate(value: object) -> bool:
    stack = [value]
    while stack:
        item = stack.pop()
        if isinstance(item, str):
            if _SURROGATE.search(item):
                return True
        elif isinstance(item, dict):
            stack.extend(item)
            stack.extend(item.values())
        elif isinstance(item, list):
            stack.extend(item)
    return False


def parse_config(data: bytes) -> LeanConfig:
    """Validate configuration bytes, as the schema would."""
    return LeanConfig(_json(data))


def parse_input(text: str) -> LeanInput:
    """Validate an event description, as the schema would."""
    return LeanInput(_json(text))


def load_config(path: str, expected_sha256: str) -> LeanConfig:
    """Read the session configuration, refusing a file that was changed after the spawn.

    Raises:
        SessionConfigMismatchError: the file's digest is not the expected one.
        LeanValidationError: the file is not a valid configuration.
    """
    fd = os.open(path, os.O_RDONLY)
    try:
        chunks = []
        while chunk := os.read(fd, 1 << 16):
            chunks.append(chunk)
    finally:
        os.close(fd)
    data = b"".join(chunks)
    if not hmac.compare_digest(hashlib.sha256(data).hexdigest(), expected_sha256):
        msg = "the session configuration was changed after the session started"
        raise SessionConfigMismatchError(msg, path=path)
    return parse_config(data)
