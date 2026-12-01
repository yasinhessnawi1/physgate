"""A finished run that holds a committed schematic, and a stand-in for KiCad's program.

The run is a real git repository with the run's integration worktree checked out where a run
keeps it, a schematic committed in a module directory, and an event log of the two kinds of line
the command reads. The schematic and the pictures are real: the scripted slice's schematic, and
what KiCad 10.0.8 exported from it on a provisioned root (``fixtures``). The stand-in runner
writes KiCad's own bytes where the program would, so every row but the integration file's needs
no KiCad.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from physgate.build.schematics.kicad import Kicad
from physgate.toolenv.session import SessionWiring

FIXTURES = Path(__file__).resolve().parent / "fixtures"
SLICE = Path(__file__).resolve().parents[1] / "ui" / "design_files_slice" / "sensor-wiring"
STEM = "sensor_wiring"
MODULE = "modules/sensor-wiring"
#: The slice's schematic, KiCad's export of it byte for byte, and the picture made from that.
SCHEMATIC = (SLICE / f"{STEM}.kicad_sch").read_bytes()
KICAD_S_OWN = (FIXTURES / f"{STEM}.kicad.svg").read_bytes()
PICTURE = (FIXTURES / f"{STEM}.svg").read_bytes()
VERSION = "10.0.8"
#: A schematic a real run merged: one sheet whose notes are a few lines of text. KiCad 10.0.8
#: exported it on macOS as 651062 bytes, of which 12139 paths of two points are the strokes of
#: its text and its frame; with only the first three changes its picture was 650433 bytes, over
#: what the screen reads.
REAL_RUN_SCHEMATIC = (FIXTURES / "sensor_connection.kicad_sch").read_bytes()
REAL_RUN_EXPORT_BYTES = 651_062


def _lettered_group() -> bytes:
    """KiCad's first group of the slice's export painted for strokes, whole: its frame's text."""
    start = KICAD_S_OWN.index(b'<g style="fill:none; \n')
    depth = 0
    for tag in re.finditer(rb"<(/?)g[ >]", KICAD_S_OWN[start:]):
        depth += -1 if tag.group(1) else 1
        if depth == 0:
            return KICAD_S_OWN[start : start + tag.end()] + b"\n"
    raise AssertionError


def kicad_shaped(at_least: int) -> bytes:
    """KiCad's export of the slice with its lettered group drawn again until ``at_least`` bytes.

    The bytes are KiCad's own, its group of stroked text repeated before the end of the sheet,
    as a sheet with more notes on it is written.
    """
    group = _lettered_group()
    assert group.count(b"stroked-text") > 5 and group.endswith(b"</g>\n")
    times = max(0, at_least - len(KICAD_S_OWN)) // len(group) + 1
    return KICAD_S_OWN.replace(b"</svg>", group * times + b"</svg>")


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


@dataclass
class Run:
    """A run's directory, its merged work and the module that holds the schematic."""

    run_dir: Path
    integration: Path
    module: Path
    commit: str

    @property
    def schematic(self) -> Path:
        """The schematic as it lies in the merged work."""
        return self.module / f"{STEM}.kicad_sch"

    @property
    def pictures(self) -> Path:
        """The folder the module's pictures are written into by default."""
        return self.run_dir.joinpath("schematics", *MODULE.split("/"))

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


def finished_run(tmp_path: Path, schematic: bytes = SCHEMATIC) -> Run:
    """A run that merged an electrical module holding ``schematic`` and a module with none."""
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
    (module / "exports").mkdir(parents=True)
    (module / f"{STEM}.kicad_sch").write_bytes(schematic)
    (module / "exports" / f"{STEM}.net").write_text("(export)\n")
    bracket = integration / "modules" / "bracket"
    bracket.mkdir()
    (bracket / "bracket.result.json").write_text("{}\n")
    run = Run(run_dir, integration, module, "")
    run.commit_all("the modules merged")
    run.log(
        {"kind": "run_started", "run_id": "run-1"},
        {"kind": "subtask_planned", "subtask_id": "t1", "module_dir": "modules/bracket"},
        {"kind": "subtask_planned", "subtask_id": "t2", "module_dir": MODULE},
        {"kind": "subtask_planned", "subtask_id": "t3", "module_dir": "modules/unmerged"},
        {"kind": "merged", "subtask_id": "t1", "merge_commit": run.commit},
        {"kind": "merged", "subtask_id": "t2", "merge_commit": run.commit},
    )
    return run


def stand_in_kicad(tmp_path: Path) -> Kicad:
    """A KiCad nobody runs: the stand-in runner answers for it."""
    root = Path(os.path.realpath(tmp_path)) / "kicad-root"
    root.mkdir(exist_ok=True)
    return Kicad(root, root / "kicad-cli", SessionWiring(), VERSION)


@dataclass
class StandIn:
    """What stands in for the contained program: it writes ``leaves`` into the output folder.

    Every call is kept: the arguments, the files that lay in the folder the schematic was given
    in, and the bytes of the schematic as given.
    """

    leaves: Mapping[str, bytes] = field(default_factory=lambda: {f"{STEM}.svg": KICAD_S_OWN})
    code: int | None = 0
    raises: Exception | None = None
    calls: list[tuple[list[str], list[str], bytes]] = field(default_factory=list)

    def __call__(
        self,
        argv: Sequence[str],
        work: Path,
        env: Mapping[str, str],
        timeout_s: float,
        roots: Sequence[str],
    ) -> tuple[int | None, str]:
        """Answer one call as the contained runner would."""
        given, out = Path(argv[-1]), Path(argv[argv.index("--output") + 1])
        assert given.parent.parent == work and out.parent == work
        assert env["HOME"].startswith(str(work)) and env["TMPDIR"].startswith(str(work))
        assert timeout_s > 0 and len(roots) == 1
        self.calls.append((list(argv), sorted(os.listdir(given.parent)), given.read_bytes()))
        if self.raises is not None:
            raise self.raises
        for name, data in self.leaves.items():
            (out / name).write_bytes(data)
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
