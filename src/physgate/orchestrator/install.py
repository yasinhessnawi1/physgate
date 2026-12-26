"""The installation the hooks run from, and the facts about it a run records.

The hooks of a session run on the interpreter and package that generated them.
If the session's own user can write that installation, a session could plant
code that runs inside every hook. The real closure is an installation the
session's user cannot write at all, which needs a second OS user or root
ownership, a machine change that is not this package's to make. What is built
here is the fallback:

- a dedicated installation, **copied** rather than linked (the installer's cache
  links were measured to give most installed files a second name outside every
  protected root);
- its packages the ones the lock file names, held to the lock's hashes, never what is newest
  on the day (the project's build backend alone is pinned in the project file, not locked);
- the packages found in it afterwards held to the lock by name and version (``packages``);
- made read-only after it is built;
- and the facts recorded per run: whether its owner is the session's user (then
  the same user can make it writable again), how many files still have a second
  link, whether the interpreter's standard library is writable, and what
  filesystem the session state lives on.

The run says what it could not provide, rather than implying it did.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from physgate.orchestrator.exceptions import GitError, InvocationError
from physgate.orchestrator.git import git
from physgate.orchestrator.invocation import traffic_settings
from physgate.orchestrator.managed import SystemManagedFile, TrafficSettings, system_managed_facts
from physgate.orchestrator.packages import (
    installed_packages,
    locked_packages,
    require_locked_packages,
)
from physgate.oslayer.harness_temp import harness_temp_dir

#: Every file the build put in the installation, by path and sha256: the
#: interpreter's links, the ``bin`` scripts every hook runs through, ``pyvenv.cfg``,
#: ``site-packages``, compiled caches included. Written when the installation is
#: built, inside it, so it is as read-only and as protected as what it describes,
#: and held against the installation at every use.
MANIFEST_NAME = "physgate-install-manifest.json"


def build_record_path(dest: Path) -> Path:
    """Where the build of ``dest`` records its manifest's digest: beside it, not in it.

    A manifest inside the installation attests only to itself: a file planted
    there and the manifest rewritten to match would pass. The digest recorded
    outside at build time is what the manifest is held to.
    """
    dest = Path(dest)
    return dest.with_name(dest.name + ".build.json")


#: Filesystems whose renames and opens go over a network; the hook state
#: directory belongs on a local disk (the first hook's cost was measured there).
NETWORK_FILESYSTEMS = {"ceph", "nfs", "nfs4", "cifs", "smbfs", "fuse.sshfs", "9p", "afpfs"}


class InstallFacts(BaseModel):
    """What a run records about the installation and the state directory it used."""

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    path: str
    interpreter: str
    owner_is_session_user: bool
    files_with_write_bits: int
    files_with_second_links: int
    stdlib: str
    stdlib_writable: bool
    state_filesystem: str
    state_on_local_disk: bool
    #: The system paths the managed-settings tier is read from, as they are now.
    system_managed: tuple[SystemManagedFile, ...] = ()
    #: The sha256 of the installation's manifest when the run recorded it: a later
    #: step or resume holds the manifest to this, in the run's own protected log.
    manifest_sha256: str | None = None
    #: The environment settings that keep the binary's served catalog and remote
    #: feature flags off; what they are observed to be is on the decomposition line.
    traffic: TrafficSettings | None = None


def prepare_install(dest: Path, project_root: Path) -> Path:
    """Build a copied installation of the project at ``dest`` and make it read-only.

    Its packages are the ones the project's lock file names, held to the lock's hashes; the
    project itself is built from its source and brings none. A build that fails or is stopped
    leaves nothing at ``dest``: what it made is removed, so the next command builds again.

    Returns the installation's ``physgate`` command.

    Raises:
        InvocationError: ``dest`` already exists, the installer failed, or what it put there is
            not the packages the lock file names.
    """
    if dest.exists():
        msg = "an installation already exists there; a new one goes in a new directory"
        raise InvocationError(msg, path=str(dest))
    try:
        _build(dest, project_root)
    except BaseException:
        _remove_failed_build(dest)
        raise
    return dest / "bin" / "physgate"


def _remove_failed_build(dest: Path) -> None:
    """Remove what a build that did not finish made, read-only parts and its record included.

    Raises nothing: what stopped the build is what the person is told.
    """
    with contextlib.suppress(OSError):
        for directory, _dirs, _files in os.walk(dest):
            os.chmod(directory, stat.S_IRWXU)
    shutil.rmtree(dest, ignore_errors=True)
    with contextlib.suppress(OSError):
        build_record_path(dest).unlink(missing_ok=True)


def _build(dest: Path, project_root: Path) -> None:
    env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": os.environ.get("HOME", "/")}
    # The steps run in a directory of their own, so every path is given whole.
    made, root = os.path.abspath(dest), os.path.abspath(project_root)
    install = [
        "uv",
        "pip",
        "install",
        "--quiet",
        "--python",
        os.path.join(made, "bin", "python"),
        "--link-mode",
        "copy",
        # Built fresh from the source every time. uv keys its cache of a local
        # project on its project file, not its source, so a cached build can be
        # an earlier version of the hook layer (found when a new installer option
        # was missing from the installation).
        "--no-cache",
    ]
    with tempfile.TemporaryDirectory(prefix="physgate-lock-", dir=harness_temp_dir()) as held:
        locked = str(Path(held) / "requirements.txt")
        steps = [
            # The lock file as it stands, without the developer's tools. A lock that does not hold
            # what the project file asks for is refused: the project is added below without its
            # packages, so one the lock lacks would be missed only when a hook imports it.
            # The interpreter is named here too: the installer would look for one of its own.
            [
                *("uv", "export", "--quiet", "--locked", "--no-dev", "--no-emit-project"),
                *("--python", sys.executable, "--project", root, "--output-file", locked),
            ],
            ["uv", "venv", "--quiet", "--python", sys.executable, made],
            [*install, "--require-hashes", "-r", locked],
            [*install, "--no-deps", root],
        ]
        for argv in steps:
            # Never in the directory the command was given in: the installer reads the settings
            # of a project it finds there, and the bounds this one's hold are refused beside the
            # lock's hashes (measured on uv 0.6.9).
            done = subprocess.run(
                argv, cwd=held, env=env, capture_output=True, text=True, check=False
            )
            if done.returncode != 0:
                msg = "building the hook installation failed"
                raise InvocationError(msg, command=" ".join(argv[:3]), stderr=done.stderr[-600:])
        asked = locked_packages(Path(locked).read_text())
    _require_package_is_source(dest, project_root)
    require_locked_packages(dest, installed_packages(dest), asked)
    manifest = install_manifest(dest)
    (dest / MANIFEST_NAME).write_text(json.dumps(manifest, indent=1, sort_keys=True))
    write_build_record(dest)
    for directory, dirs, files in os.walk(dest, topdown=False):
        for name in files + dirs:
            path = os.path.join(directory, name)
            if not os.path.islink(path):
                mode = os.lstat(path).st_mode
                os.chmod(path, mode & ~(stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH))
    os.chmod(dest, os.lstat(dest).st_mode & ~(stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH))


def install_manifest(dest: Path) -> dict[str, str]:
    """Every file of an installation, by path relative to it: its sha256.

    The manifest itself is left out. A symbolic link is recorded by its target.
    Compiled caches are recorded like any other file: a read-only installation
    never gains one by running, and one planted there runs in place of its source.
    """
    entries: dict[str, str] = {}
    for path in sorted(Path(dest).rglob("*")):
        rel = path.relative_to(dest)
        if rel.as_posix() == MANIFEST_NAME:
            continue
        if path.is_symlink():
            entries[rel.as_posix()] = "link:" + os.readlink(path)
        elif path.is_file():
            entries[rel.as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    return entries


def write_build_record(dest: Path) -> None:
    """Record the digest of ``dest``'s manifest outside it, read-only."""
    record = build_record_path(dest)
    if record.exists():  # a record left by an installation no longer there
        os.chmod(record, stat.S_IRUSR | stat.S_IWUSR)
    digest = hashlib.sha256((Path(dest) / MANIFEST_NAME).read_bytes()).hexdigest()
    record.write_text(
        json.dumps({"installation": str(dest), "manifest_sha256": digest}, sort_keys=True)
    )
    os.chmod(record, stat.S_IRUSR)


def manifest_entries(dest: Path) -> int:
    """How many files ``dest``'s manifest records; 0 if it has none."""
    path = Path(dest) / MANIFEST_NAME
    return len(json.loads(path.read_text())) if path.is_file() else 0


def manifest_digest(dest: Path) -> str | None:
    """The sha256 of ``dest``'s manifest, or ``None`` if it has none."""
    path = Path(dest) / MANIFEST_NAME
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None


def require_recorded_manifest(dest: Path, recorded: str | None) -> None:
    """Refuse an installation whose manifest is not the one this run recorded using.

    The run's event log is a record a role session cannot write undetected (the
    sentinel puts it back), so a manifest and a build record rewritten together
    still differ from what the run recorded when it first used the installation.

    Raises:
        InvocationError: the run recorded a manifest and this is not it.
    """
    now = manifest_digest(dest)
    if recorded is not None and now != recorded:
        msg = (
            "the installation's manifest is not the one this run recorded when it first "
            "used it; build a new installation and start a new run"
        )
        raise InvocationError(msg, path=str(dest), recorded=recorded, found=str(now))


def _require_manifest_is_the_built_one(dest: Path) -> None:
    record = build_record_path(dest)
    try:
        built = json.loads(record.read_text())["manifest_sha256"]
    except (FileNotFoundError, json.JSONDecodeError, KeyError, TypeError):
        msg = "the installation has no record of its build beside it" + _CUT_OFF
        raise InvocationError(msg, path=str(dest), record=str(record)) from None
    now = hashlib.sha256((Path(dest) / MANIFEST_NAME).read_bytes()).hexdigest()
    if now != built:
        msg = (
            "the installation's manifest is not the one its build recorded; a manifest "
            "rewritten inside the installation attests to nothing; build a new one"
        )
        raise InvocationError(msg, path=str(dest), recorded=built, found=now)


#: What a refusal adds where the directory may be a build that was cut off by a kill: a command
#: takes a directory that is there for an installation, and never builds in it.
_CUT_OFF = (
    "; if a build was cut off there, remove the directory and give the command again, or build "
    "in a new one"
)


def _ignored(project_root: Path, paths: list[str]) -> set[str]:
    """Those of ``paths`` (beneath the package's source) git ignores, so that no build takes them.

    None where git cannot say: a source that is no checkout is refused as changed instead.
    """
    if not paths:
        return set()
    prefix = "src/physgate/"
    asked = "".join(f"{prefix}{path}\0" for path in paths)
    try:
        said = git(Path(project_root), "check-ignore", "--stdin", "-z", check=False, stdin=asked)
    except (GitError, OSError):
        return set()
    return {path.removeprefix(prefix) for path in said.split("\0") if path}


def _require_package_is_source(dest: Path, project_root: Path, *, cut_off: bool = False) -> None:
    """Refuse a package that is not the source; ``cut_off`` where its build may not have ended."""
    source = Path(project_root) / "src" / "physgate"
    found = sorted(Path(dest).glob("lib/python*/site-packages/physgate"))
    if len(found) != 1:
        msg = "the installation holds no single copy of the package" + _CUT_OFF
        raise InvocationError(msg, path=str(dest))
    stale = []
    lacking = []
    for path in sorted(source.rglob("*")):
        if not path.is_file() or "__pycache__" in path.parts:
            continue
        copy = found[0] / path.relative_to(source)
        if not copy.is_file():
            lacking.append(str(path.relative_to(source)))
        if not copy.is_file() or copy.read_bytes() != path.read_bytes():
            stale.append(str(path.relative_to(source)))
    # A file the source does not have is drift too: a module planted in the
    # installed gate would pass a comparison that only reads the source's files.
    for path in sorted(found[0].rglob("*")):
        rel = path.relative_to(found[0])
        if path.is_file() and "__pycache__" not in rel.parts and not (source / rel).is_file():
            stale.append(f"{rel.as_posix()} (not in the source)")
    # A file git ignores is left out of every build, so building again changes nothing.
    ignored = _ignored(project_root, lacking)
    if ignored:
        msg = (
            "the source holds files git ignores, which no build puts in an installation; "
            "remove them from the source"
        )
        rest = [path for path in stale if path not in ignored]
        context = {"differs": ", ".join(rest[:5])} if rest else {}
        named = ", ".join(sorted(ignored)[:5])
        raise InvocationError(msg, path=str(source), stray=named, **context)
    if stale:
        msg = "the installation is not the source as it is now; build a new one"
        if cut_off:
            msg = "the installation is not the source as it is now" + _CUT_OFF
        raise InvocationError(msg, path=str(dest), differs=", ".join(stale[:5]))


def require_current(dest: Path, project_root: Path) -> None:
    """Refuse an installation that is not the source's build, file for file.

    The hooks a session runs under are this copy, not the source, so two things
    are held, whenever an installation is built or reused:

    - its copy of the package is the project's source as it is now, with no file
      the source lacks (a build from a cache keyed on the project file, or an
      installation left from an earlier source, would run other hook code);
    - every file of the installation is what its own build produced, recorded
      in a manifest when it was built, and the manifest is the one whose digest
      the build recorded beside the installation, outside it: the ``bin`` scripts every hook is run
      through, ``pyvenv.cfg``, which decides what the interpreter imports from
      outside the installation, and ``site-packages``, where Python's startup
      executes the lines of every ``.pth`` file and imports ``sitecustomize``
      and ``usercustomize`` before any hook or check loads, even in isolated
      mode.

    Raises:
        InvocationError: the package is not the source, the manifest or the build
            record is missing, the manifest is not the one the build recorded, or
            a file was added, removed or changed since the build.
    """
    manifest_path = Path(dest) / MANIFEST_NAME
    # A build writes its manifest once the package is whole.
    _require_package_is_source(dest, project_root, cut_off=not manifest_path.exists())
    try:
        built: dict[str, str] = json.loads(manifest_path.read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        msg = "the installation has no manifest of what its build produced" + _CUT_OFF
        raise InvocationError(msg, path=str(dest)) from None
    _require_manifest_is_the_built_one(dest)
    now = install_manifest(dest)
    added = sorted(set(now) - set(built))
    removed = sorted(set(built) - set(now))
    changed = sorted(k for k in set(now) & set(built) if now[k] != built[k])
    if added or removed or changed:
        msg = "the installation is not what its build produced; build a new one"
        raise InvocationError(
            msg,
            path=str(dest),
            added=", ".join(added[:5]),
            removed=", ".join(removed[:5]),
            changed=", ".join(changed[:5]),
        )


def filesystem_of(path: Path) -> tuple[str, bool]:
    """The filesystem ``path`` lives on, from the mount table, and whether it is local."""
    target = os.path.realpath(path)
    best, kind = "", "unknown"
    table = subprocess.run(["mount"], capture_output=True, text=True, check=False).stdout
    for line in table.splitlines():
        if " on " not in line:
            continue
        rest = line.split(" on ", 1)[1]
        if " type " in rest:  # Linux: "<dev> on <mount> type <fs> (<options>)"
            mount, fs = rest.split(" type ", 1)
            fs = fs.split(" ", 1)[0]
        else:  # macOS: "<dev> on <mount> (<fs>, <options>)"
            mount, _, options = rest.partition(" (")
            fs = options.split(",", 1)[0]
        inside = target == mount or target.startswith(mount.rstrip("/") + "/")
        if inside and len(mount) > len(best):
            best, kind = mount, fs
    return kind, kind not in NETWORK_FILESYSTEMS and kind != "unknown"


def install_facts(dest: Path, state_dir: Path, *, claude_version: str) -> InstallFacts:
    """Record what ``dest`` and ``state_dir`` actually are on this machine.

    With the switches the sessions of the run's pin (``claude_version``) carry.
    """
    writable = linked = 0
    for directory, _, files in os.walk(dest):
        for name in files:
            info = os.lstat(os.path.join(directory, name))
            if stat.S_ISLNK(info.st_mode):
                continue
            writable += bool(info.st_mode & (stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH))
            linked += info.st_nlink > 1
    python = dest / "bin" / "python"
    if not python.exists():
        msg = "the hook installation has no interpreter; build it again in a new directory"
        raise InvocationError(msg, path=str(dest))
    base = subprocess.run(
        [str(python), "-I", "-c", "import sysconfig; print(sysconfig.get_paths()['stdlib'])"],
        capture_output=True,
        text=True,
        check=False,
    ).stdout.strip()
    state_dir.mkdir(parents=True, exist_ok=True)
    fs, local = filesystem_of(state_dir)
    return InstallFacts(
        path=str(dest),
        interpreter=str(python),
        owner_is_session_user=os.lstat(dest).st_uid == os.getuid(),
        files_with_write_bits=writable,
        files_with_second_links=linked,
        stdlib=base,
        stdlib_writable=bool(base) and os.access(base, os.W_OK),
        state_filesystem=fs,
        state_on_local_disk=local,
        system_managed=system_managed_facts(),
        manifest_sha256=manifest_digest(dest),
        traffic=traffic_settings(claude_version),
    )
