"""A finished run that merged a firmware module, a stand-in tool environment, a stand-in build.

The run is a real git repository with the run's integration worktree checked out where a run
keeps it, a firmware module and a module of another role committed in it, an event log of the
two kinds of line the command reads, and a record (``run.json``) naming the tool environment
its sessions used. The environment is a stand-in root: its session file names ``pio``, and its
``avr-gcc`` and interpreter are scripts that answer the versions the run recorded. The build is
a stand-in runner that writes an ELF and a HEX where PlatformIO would, so no row needs the
toolchain; the integration row builds the real one where the environment is provisioned.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

MODULE = "modules/firmware"
OTHER = "modules/wiring"
ELF = b"\x7fELF\x01\x01\x01" + bytes(range(256)) * 2
HEX = b":100000000C945C000C9479000C9479000C94790095\n:00000001FF\n"
ELF_SHA256 = hashlib.sha256(ELF).hexdigest()
COMPILER = "avr-gcc (GCC) 7.3.0"
PLATFORMIO = "6.2.0"
PINS = {
    "platform": "platformio/atmelavr@5.3.0",
    "tools": ["platformio/toolchain-atmelavr@1.70300.191015"],
    "libraries": ["pololu/Balboa32U4@1.1.2"],
}
SIMULATION = {"avrsim": "avrsim 0.5.0", "elf_sha256": ELF_SHA256, "criteria": {}}
#: The firmware module's files as committed.
FILES: dict[str, bytes] = {
    "platformio.ini": b"[env:balboa]\nplatform = platformio/atmelavr@5.3.0\n",
    "README.md": b"# Firmware\n",
    "src/main.cpp": b"void setup() {}\nvoid loop() {}\n",
    "src/drivers/motor.h": b"void motors_off();\n",
    "avrsim_results.json": (json.dumps(SIMULATION) + "\n").encode(),
}

_GIT_ENV = {
    "PATH": "/usr/bin:/bin",
    "HOME": os.devnull,
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_CONFIG_NOSYSTEM": "1",
    "GIT_AUTHOR_NAME": "a test",
    "GIT_AUTHOR_EMAIL": "test@example.invalid",
    "GIT_COMMITTER_NAME": "a test",
    "GIT_COMMITTER_EMAIL": "test@example.invalid",
}


def git(cwd: Path, *args: str) -> str:
    """Run git in ``cwd`` with no configuration of the machine; its output."""
    done = subprocess.run(
        ["git", *args], cwd=cwd, env=_GIT_ENV, capture_output=True, text=True, check=True
    )
    return done.stdout.strip()


def _script(path: Path, said: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"#!/bin/sh\necho '{said}'\n", encoding="utf-8")
    path.chmod(0o755)


def tool_root(place: Path, *, compiler: str = COMPILER, platformio: str = PLATFORMIO) -> Path:
    """A stand-in tool environment root: session file, ``pio``, ``avr-gcc``, interpreter, pins."""
    root = Path(os.path.realpath(place))
    _script(root / "venv" / "bin" / "pio", "PlatformIO Core, version 6.2.0")
    _script(root / "venv" / "bin" / "python", platformio)
    _script(root / "platformio" / "packages" / "toolchain-atmelavr" / "bin" / "avr-gcc", compiler)
    (root / "session.json").write_text(
        json.dumps(
            {
                "programs": {"pio": "venv/bin/pio"},
                "directories": ["pio-core"],
                "links": {"pio-core/packages": "platformio/packages"},
                "variables": {
                    "PLATFORMIO_CORE_DIR": "{temp}/pio-core",
                    "PLATFORMIO_BUILD_DIR": "{temp}/pio-build",
                },
            }
        ),
        encoding="utf-8",
    )
    (root / "provisioned.json").write_text(
        json.dumps({"pins": {"platformio": PINS}}), encoding="utf-8"
    )
    return root


def tool_environment(root: Path) -> dict[str, object]:
    """The tool environment as a run records it, of the stand-in root."""
    compiler = str(root / "platformio" / "packages" / "toolchain-atmelavr" / "bin" / "avr-gcc")
    return {
        "interpreter": str(root / "venv" / "bin" / "python"),
        "resolved": str(root / "venv" / "bin" / "python"),
        "python_version": "3.12.9",
        "prefix": str(root / "venv"),
        "distributions": [{"name": "platformio", "version": PLATFORMIO}],
        "native_tools": [
            {"name": "avr-gcc", "path": compiler, "resolved": compiler, "version": COMPILER}
        ],
        "roots": [str(root)],
        "manifest_digest": "0" * 64,
        "entries": 1,
        "total_bytes": 0,
    }


@dataclass
class Run:
    """A run's directory, its merged work, the firmware module and its tool environment root."""

    run_dir: Path
    integration: Path
    module: Path
    root: Path
    commit: str

    @property
    def images(self) -> Path:
        """The folder the module's image is written into by default."""
        return self.run_dir.joinpath("firmware", *MODULE.split("/"))

    def log(self, *lines: dict[str, object]) -> None:
        """Append whole lines to the run's event log."""
        with (self.run_dir / "events.jsonl").open("a", encoding="utf-8") as handle:
            for line in lines:
                handle.write(json.dumps(line, sort_keys=True) + "\n")

    def commit_all(self, said: str) -> str:
        """Commit everything in the merged work; the commit."""
        git(self.integration, "add", "-A")
        git(self.integration, "commit", "-q", "-m", said)
        self.commit = git(self.integration, "rev-parse", "HEAD")
        return self.commit


def finished_run(tmp_path: Path) -> Run:
    """A run that merged a firmware module and a module of another role, and its tool root."""
    place = Path(os.path.realpath(tmp_path))
    repo, run_dir = place / "repo", place / "runs" / "run-1"
    repo.mkdir()
    run_dir.mkdir(parents=True)
    git(repo, "init", "-q", "-b", "main")
    (repo / "README").write_text("a design repository\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "start")
    integration = run_dir / "worktrees" / "_integration"
    git(repo, "worktree", "add", "-q", "-b", "physgate/run-1/run", str(integration))
    module = integration.joinpath(*MODULE.split("/"))
    for inside, data in FILES.items():
        path = module.joinpath(*inside.split("/"))
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    other = integration.joinpath(*OTHER.split("/"))
    (other / "src").mkdir(parents=True)
    (other / "platformio.ini").write_bytes(FILES["platformio.ini"])
    (other / "src" / "main.cpp").write_bytes(FILES["src/main.cpp"])
    root = tool_root(place / "toolenv")
    run = Run(run_dir, integration, module, root, "")
    run.commit_all("the modules merged")
    (run_dir / "run.json").write_text(
        json.dumps({"run_id": "run-1", "tool_environment": tool_environment(root)}),
        encoding="utf-8",
    )
    run.log(
        {"kind": "run_started", "run_id": "run-1"},
        {
            "kind": "subtask_planned",
            "subtask_id": "t1",
            "assigned_role": "firmware",
            "module_dir": MODULE,
        },
        {
            "kind": "subtask_planned",
            "subtask_id": "t2",
            "assigned_role": "electrical",
            "module_dir": OTHER,
        },
        {
            "kind": "subtask_planned",
            "subtask_id": "t3",
            "assigned_role": "firmware",
            "module_dir": "modules/unmerged",
        },
        {"kind": "merged", "subtask_id": "t1", "merge_commit": run.commit},
        {"kind": "merged", "subtask_id": "t2", "merge_commit": run.commit},
    )
    return run


@dataclass
class StandIn:
    """What stands in for the contained build: it leaves ``leaves`` in PlatformIO's build folder.

    ``leaves`` maps an environment's name to its ELF and HEX. Every call is kept: the arguments,
    the project's files as given, by their place in it, and the roots the call may read.
    """

    leaves: Mapping[str, tuple[bytes, bytes]] = field(
        default_factory=lambda: {"balboa": (ELF, HEX)}
    )
    code: int | None = 0
    raises: Exception | None = None
    calls: list[tuple[list[str], dict[str, bytes], list[str]]] = field(default_factory=list)

    def __call__(
        self,
        argv: Sequence[str],
        work: Path,
        env: Mapping[str, str],
        timeout_s: float,
        roots: Sequence[str],
    ) -> tuple[int | None, str]:
        """Answer one call as the contained runner would."""
        project = Path(argv[argv.index("-d") + 1])
        assert project.is_relative_to(work) and env["HOME"].startswith(str(work))
        assert env["TMPDIR"].startswith(str(work)) and timeout_s > 0
        given = {
            str(path.relative_to(project)): path.read_bytes()
            for path in sorted(project.rglob("*"))
            if path.is_file()
        }
        self.calls.append((list(argv), given, list(roots)))
        if self.raises is not None:
            raise self.raises
        build = Path(env["PLATFORMIO_BUILD_DIR"])
        for name, (elf, hex_image) in self.leaves.items():
            (build / name).mkdir(parents=True, exist_ok=True)
            (build / name / "firmware.elf").write_bytes(elf)
            (build / name / "firmware.hex").write_bytes(hex_image)
        return self.code, "said on its error stream"


def tree_of(root: Path, *, without: str | None = None) -> dict[str, bytes | None]:
    """Every file and folder beneath ``root`` by its path there, a file with its bytes."""
    found: dict[str, bytes | None] = {}
    for folder, directories, files in os.walk(root):
        relative = os.path.relpath(folder, root)
        if without is not None and (relative == without or relative.startswith(without + os.sep)):
            directories[:] = []
            continue
        if relative.split(os.sep)[0] == ".git":
            continue
        found[relative] = None
        for name in files:
            path = Path(folder, name)
            found[os.path.join(relative, name)] = None if path.is_symlink() else path.read_bytes()
    return found
