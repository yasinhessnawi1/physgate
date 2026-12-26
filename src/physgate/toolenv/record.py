"""The tool environment as a run records it, measured from the environment itself.

A run names an interpreter and the environment's roots (the interpreter's installation, and any
further tree such as a firmware toolchain's package store), and the native tools to report. What
is recorded is what was measured, never what the parameters claim: the interpreter's resolved
path, version and prefix, every distribution it can import with its version, each native tool's
own version line, and the manifest digest over every file of every root.

**Where it may not lie.** An environment inside the harness checkout, the hooks' installation, a
session's worktree, temporary directory or home, or a directory every session shares would be
code a session or the harness itself could change, so a root inside any of the ``forbidden``
places (or holding one) is refused, as is an interpreter that can import the harness: the
harness's own interpreter would hand a session the orchestrator's code.

**Held to the record.** The first time a process dispatches a session (a new run, and every
resume) the environment is measured again in full and compared with the record, its files before
any of its programs is run, between two scans that must agree (:func:`hold`); before every later
session it is scanned again and compared with that scan (:func:`require_unchanged`).
"""

from __future__ import annotations

import json
import os
import subprocess
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError

from physgate.toolenv.exceptions import ToolEnvironmentError
from physgate.toolenv.manifest import Manifest, manifest, scan

AbsolutePath = Annotated[str, StringConstraints(pattern=r"^/")]
#: Printable text only: what a program of the environment says is recorded, and a control
#: character in it would be read by whatever shows the record.
_PRINTABLE = r"^[^\x00-\x1f\x7f]+$"
Name = Annotated[str, StringConstraints(min_length=1, max_length=200, pattern=_PRINTABLE)]
Version = Annotated[str, StringConstraints(min_length=1, max_length=200, pattern=_PRINTABLE)]
Digest = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]

#: What the interpreter is asked, from an isolated start: one line of JSON.
PROBE = (
    "import importlib.metadata as m, importlib.util as u, json, sys;"
    "print(json.dumps({'version': sys.version.split()[0], 'prefix': sys.prefix,"
    "'base_prefix': sys.base_prefix, 'exec_prefix': sys.exec_prefix,"
    "'base_exec_prefix': sys.base_exec_prefix, 'path': sys.path,"
    "'physgate': u.find_spec('physgate') is not None,"
    "'distributions': sorted({(d.metadata['Name'] or '', d.version or '')"
    " for d in m.distributions()})}))"
)
#: The most an answer to the probe, or a tool's version line, may hold.
MAX_ANSWER_BYTES = 1 << 20
#: How long the interpreter or a tool has to answer.
ANSWER_TIMEOUT_S = 60
#: The names a native tool may not have: the interpreter's, as this module and the session's
#: wiring know it. A tool by one of them would be judged in its place, or stand in for it.
INTERPRETER_NAMES = frozenset({"python", "python3"})
#: Where the interpreter's code is loaded from, as the probe answers: every one must lie
#: inside the roots, or code every session runs would be outside the manifest.
_IMPORT_PLACES = ("prefix", "base_prefix", "exec_prefix", "base_exec_prefix")

#: Why an environment that measures otherwise than its record is refused.
_NOT_RECORDED = "the tool environment is not the one this run recorded"

#: Runs a program with arguments and returns its standard output, or ``None`` if it failed.
Runner = Callable[[Sequence[str]], str | None]


class Distribution(BaseModel):
    """One distribution the interpreter can import."""

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    name: Name
    version: Version


class NativeTool(BaseModel):
    """A program of the environment, by the name sessions know it and its own version line."""

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    name: Name
    #: The path as named, which lies inside a root, and where it leads.
    path: AbsolutePath
    resolved: AbsolutePath
    version: Version


class ToolEnvironment(BaseModel):
    """The tool environment a run's role sessions use, as measured when the run started."""

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    #: The interpreter as named, and where it leads once every link is followed.
    interpreter: AbsolutePath
    resolved: AbsolutePath
    python_version: Version
    prefix: AbsolutePath
    distributions: tuple[Distribution, ...]
    native_tools: tuple[NativeTool, ...]
    #: Every root the manifest covers, as named (each its own real path).
    roots: tuple[AbsolutePath, ...] = Field(min_length=1)
    manifest_digest: Digest
    entries: int = Field(gt=0)
    total_bytes: int = Field(ge=0)


def run_program(argv: Sequence[str]) -> str | None:
    """Run ``argv`` from an empty environment at the filesystem root; its bounded output.

    The answer is read only up to :data:`MAX_ANSWER_BYTES`; a longer answer is no answer.
    """
    try:
        done = subprocess.run(
            list(argv),
            capture_output=True,
            timeout=ANSWER_TIMEOUT_S,
            check=False,
            env={"PATH": "/usr/bin:/bin", "HOME": "/nonexistent", "LC_ALL": "C"},
            cwd="/",
            stdin=subprocess.DEVNULL,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if done.returncode != 0 or len(done.stdout) > MAX_ANSWER_BYTES:
        return None
    try:
        return done.stdout.decode("utf-8")
    except UnicodeDecodeError:
        return None


def _under(path: str, root: str) -> bool:
    return path == root or path.startswith(root.rstrip(os.sep) + os.sep)


def _inside(path: str, roots: Sequence[str]) -> bool:
    """Whether ``path``, where it really is, lies inside one of ``roots``, where they really are."""
    return any(_under(os.path.realpath(path), os.path.realpath(root)) for root in roots)


def _plain(root: str) -> bool:
    """Whether a root is spelt as the record and the series writer hold it: plain, absolute."""
    return not root.startswith("//") and os.path.normpath(root) == root


def _overlaps(root: str, place: Path) -> bool:
    spellings = {os.path.abspath(place), os.path.realpath(place)}
    return any(_under(root, p) or _under(p, root) for p in spellings)


def _probe(interpreter: str, runner: Runner) -> dict[str, object]:
    answer = runner([interpreter, "-I", "-c", PROBE])
    if answer is None or len(answer.encode("utf-8", "surrogatepass")) > MAX_ANSWER_BYTES:
        msg = "the tool environment's interpreter did not answer the probe"
        raise ToolEnvironmentError(msg, interpreter=interpreter)
    try:
        found = json.loads(answer)
    except (ValueError, RecursionError):
        # Parsed as data only; an answer nested past the parser's depth is no answer either.
        found = None
    if not isinstance(found, dict):
        msg = "the tool environment's interpreter answered something that is not one JSON object"
        raise ToolEnvironmentError(msg, interpreter=interpreter)
    return found


def _distributions(value: object) -> tuple[Distribution, ...]:
    if not isinstance(value, list):
        msg = "the interpreter's distributions are not a list"
        raise ToolEnvironmentError(msg)
    found: list[Distribution] = []
    for item in value:
        if not (
            isinstance(item, list) and len(item) == 2 and all(isinstance(x, str) for x in item)
        ):
            msg = "a distribution is not a name and a version"
            raise ToolEnvironmentError(msg)
        found.append(Distribution(name=item[0], version=item[1]))
    return tuple(found)


def _version_line(name: str, path: str, runner: Runner) -> str:
    answer = runner([path, "--version"])
    line = (answer or "").strip().splitlines()[0:1]
    if not line or not line[0].isprintable():
        msg = "a native tool of the environment gave no printable version line"
        raise ToolEnvironmentError(msg, tool=name, path=path)
    return line[0][:200]


def measure(
    interpreter: str,
    roots: Sequence[str],
    *,
    native: Mapping[str, str],
    forbidden: Mapping[str, Path],
    runner: Runner = run_program,
    recorded: ToolEnvironment | None = None,
) -> ToolEnvironment:
    """What the environment at ``roots`` is, with the interpreter at ``interpreter``.

    ``native`` maps the name a session knows a tool by to its absolute path; ``forbidden`` maps
    a description to each place the environment may not lie in or hold. With ``recorded``, every
    byte is held to that record before any program of the environment is run: a changed
    interpreter or tool is refused and never gets to answer for itself.

    Raises:
        ToolEnvironmentError: a path is not absolute; a root is not spelt plainly or is named
            twice; a root overlaps a forbidden place; a native tool has the interpreter's name;
            the interpreter or a native tool lies outside the roots, is not executable or does
            not answer; the interpreter can import the harness, or loads code from outside the
            roots; the manifest refuses an entry; or the files are not those of ``recorded``.
    """
    for path in (interpreter, *roots, *native.values()):
        if not os.path.isabs(path):
            msg = "the tool environment is named by absolute paths"
            raise ToolEnvironmentError(msg, path=path)
    for root in roots:
        # Recorded as named, so named as it is walked: a spelling that normalising changes
        # would be refused by every record the run's sessions write, found only then.
        if not _plain(root):
            msg = "a root of the tool environment is not spelt as a plain absolute path"
            raise ToolEnvironmentError(msg, root=root)
    if len(set(roots)) != len(roots):
        msg = "a root of the tool environment is named twice"
        raise ToolEnvironmentError(msg, roots=",".join(roots))
    for root in roots:
        for what, place in forbidden.items():
            if _overlaps(os.path.abspath(root), place) or _overlaps(os.path.realpath(root), place):
                msg = f"the tool environment overlaps {what}"
                raise ToolEnvironmentError(msg, root=root, place=str(place))
    for name in native:
        if name.casefold() in INTERPRETER_NAMES:
            msg = "a native tool of the tool environment has the interpreter's name"
            raise ToolEnvironmentError(msg, tool=name)
    # The interpreter by a key no caller names, so no native tool can stand in its place.
    named = [("the interpreter", interpreter), *native.items()]
    for name, path in named:
        # Named, not only resolved, inside a root: every link on the way to the program is
        # then an entry of the manifest and of the scan, so repointing one is seen. A name
        # outside the roots could be repointed after this check with nothing to notice it.
        if not any(_under(os.path.abspath(path), os.path.abspath(root)) for root in roots):
            msg = "a program of the tool environment is named outside its roots"
            raise ToolEnvironmentError(msg, tool=name, path=path)
        real = os.path.realpath(path)
        if not any(_under(real, os.path.realpath(root)) for root in roots):
            msg = "a program of the tool environment lies outside its roots"
            raise ToolEnvironmentError(msg, tool=name, path=path, resolved=real)
        if not (os.path.isfile(real) and os.access(real, os.X_OK)):
            msg = "a program of the tool environment is not an executable file"
            raise ToolEnvironmentError(msg, tool=name, path=path)
    walked = None if recorded is None else _recorded_files(recorded, roots)
    found = _probe(interpreter, runner)
    if found.get("physgate") is not False:
        msg = "the tool environment's interpreter can import the harness"
        raise ToolEnvironmentError(msg, interpreter=interpreter)
    version, prefix = found.get("version"), found.get("prefix")
    if not (isinstance(version, str) and isinstance(prefix, str) and os.path.isabs(prefix)):
        msg = "the interpreter's answer has no version or no absolute prefix"
        raise ToolEnvironmentError(msg, interpreter=interpreter)
    _require_imports_inside(found, roots)
    try:
        tools = tuple(
            NativeTool(
                name=name,
                path=path,
                resolved=os.path.realpath(path),
                version=_version_line(name, path, runner),
            )
            for name, path in sorted(native.items())
        )
        # Of a new record, only now: what its programs write at their first start belongs to it.
        walked = walked or manifest([Path(root) for root in roots])
        return ToolEnvironment(
            interpreter=interpreter,
            resolved=os.path.realpath(interpreter),
            python_version=version,
            prefix=os.path.realpath(prefix),
            distributions=_distributions(found.get("distributions")),
            native_tools=tools,
            roots=tuple(roots),
            manifest_digest=walked.digest,
            entries=walked.entries,
            total_bytes=walked.total_bytes,
        )
    except ValidationError as exc:
        # What the environment says is data: anything the record cannot hold refuses it.
        msg = "the tool environment answered something the record cannot hold"
        raise ToolEnvironmentError(msg, error=str(exc.errors()[0].get("msg", ""))[:200]) from None


def _recorded_files(recorded: ToolEnvironment, roots: Sequence[str]) -> Manifest:
    """Walk every file of ``roots``, refused unless they are the ones ``recorded`` was taken of."""
    walked = manifest([Path(root) for root in roots])
    was = (recorded.entries, recorded.manifest_digest, recorded.total_bytes)
    now = (walked.entries, walked.digest, walked.total_bytes)
    if now != was:
        names = ("entries", "manifest_digest", "total_bytes")
        changed = [name for name, a, b in zip(names, was, now, strict=True) if a != b]
        raise ToolEnvironmentError(_NOT_RECORDED, changed=",".join(changed))
    return walked


def _require_imports_inside(found: Mapping[str, object], roots: Sequence[str]) -> None:
    """Refuse an interpreter that loads code from outside the roots.

    Its prefixes (the standard library's among them, which a virtual environment's base names)
    and every entry of its import path, each where it really is. An empty entry is the working
    directory, and a relative one is read from it: neither is inside. An archive on the path
    (the standard library's zip) is judged by its own path.
    """
    for key in _IMPORT_PLACES:
        place = found.get(key)
        if not isinstance(place, str):
            msg = f"the interpreter's answer has no {key}"
            raise ToolEnvironmentError(msg)
        if not (os.path.isabs(place) and _inside(place, roots)):
            msg = f"the interpreter's {key} lies outside the tool environment's roots"
            raise ToolEnvironmentError(msg, place=place)
    path = found.get("path")
    if not (isinstance(path, list) and all(isinstance(entry, str) for entry in path)):
        msg = "the interpreter's answer has no import path"
        raise ToolEnvironmentError(msg)
    for entry in path:
        if not (os.path.isabs(entry) and _inside(entry, roots)):
            msg = "an entry of the interpreter's import path lies outside the tool environment"
            raise ToolEnvironmentError(msg, entry=entry)


def require_same(
    recorded: ToolEnvironment,
    *,
    forbidden: Mapping[str, Path],
    runner: Runner = run_program,
) -> None:
    """Measure the environment again in full; refuse anything but the recorded one.

    Its files are compared first, and its programs run only where every one is as recorded.

    Raises:
        ToolEnvironmentError: it is refused now (:func:`measure`), or it measures differently.
    """
    native = {tool.name: tool.path for tool in recorded.native_tools}
    now = measure(
        recorded.interpreter,
        recorded.roots,
        native=native,
        forbidden=forbidden,
        runner=runner,
        recorded=recorded,
    )
    if now != recorded:
        changed = sorted(k for k, v in recorded.model_dump().items() if now.model_dump()[k] != v)
        raise ToolEnvironmentError(_NOT_RECORDED, changed=",".join(changed))


def require_unchanged(recorded: ToolEnvironment, at_start: str) -> None:
    """Refuse a session when any entry of the environment changed since ``at_start``'s scan.

    Each program the run recorded must also still lead to the file it led to then.

    Raises:
        ToolEnvironmentError: the scan differs, an entry is refused (:func:`scan`), or a
            program's name leads elsewhere.
    """
    if scan([Path(root) for root in recorded.roots]) != at_start:
        msg = "an entry of the tool environment changed since the run started"
        raise ToolEnvironmentError(msg, roots=",".join(recorded.roots))
    programs = [(recorded.interpreter, recorded.resolved)]
    programs += [(tool.path, tool.resolved) for tool in recorded.native_tools]
    for named, resolved in programs:
        if os.path.realpath(named) != resolved:
            msg = "a program of the tool environment no longer leads where the run recorded"
            raise ToolEnvironmentError(msg, path=named, recorded=resolved)


def hold(
    recorded: ToolEnvironment,
    *,
    forbidden: Mapping[str, Path],
    runner: Runner = run_program,
) -> str:
    """Hold the environment to the record in full; the scan every later session is held to.

    The scan is taken before the full measure and again after it. Equal, they say no entry
    changed while the measure ran, so the scan returned stands for exactly the bytes that
    measured as recorded; a scan taken only afterwards would also stand for a change made
    between the measure and the scan.

    Raises:
        ToolEnvironmentError: the environment is refused now or measures differently
            (:func:`require_same`), or an entry changed while it was measured.
    """
    roots = [Path(root) for root in recorded.roots]
    before = scan(roots)
    require_same(recorded, forbidden=forbidden, runner=runner)
    if scan(roots) != before:
        msg = "an entry of the tool environment changed while it was measured"
        raise ToolEnvironmentError(msg, roots=",".join(recorded.roots))
    return before
