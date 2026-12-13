"""A circuit through the change check, scripted: what a run does with an electrical attempt.

The driver of the circuit slice. It stands where a run stands once a session has committed: the
tool environment and KiCad's root are measured as a run measures the roots its parameters name;
a session wired to both (``toolenv.session.wire``) draws a one-sheet schematic with two pins left
open and runs the circuit helper's rules check and exports on it, from the environment's own
``helpers`` folder, with the network taken away where the machine can; the module is committed
as the dispatcher commits an attempt, and the real change check (``GitChangeChecker``) judges it,
making the three text exports again from the committed schematic inside the tool containment
(bubblewrap on Linux). Then the report is replaced by hand with the clean one a sound schematic
gives, committed as a second attempt, and judged again. Two lines say what the check said:

    admitted, 1 set regenerated
    refused (exports): modules/board/exports/board.erc.json: ... regenerate ...

The test beside it asserts them; by hand it runs as

    uv run python tests/integration/toolenv/circuit_through_the_change_check.py \
        --tool-environment <environment root> --kicad-root <KiCad's root> --out <empty folder>

on two roots provisioned with ``toolenv/provision.py --dest <environment root> --kicad-dest
<KiCad's root>``, and leaves the target repository, the run's folder and ``said.txt`` (the two
lines) in ``--out``. What it does not do: start a session or call a model, run the loop, the
gate or a review, or provision the roots itself.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from design_fixtures import offline_prefix  # noqa: E402
from kicad_schematic import hand_written  # noqa: E402

from physgate.orchestrator.apply import GitChangeChecker  # noqa: E402
from physgate.orchestrator.invocation import SESSION_PYTHON  # noqa: E402
from physgate.orchestrator.merge import RunGit, commit_attempt  # noqa: E402
from physgate.orchestrator.ports import ChangeCheck  # noqa: E402
from physgate.orchestrator.tool_environment import measure_named  # noqa: E402
from physgate.toolenv.record import ToolEnvironment  # noqa: E402
from physgate.toolenv.session import wire  # noqa: E402

SUBTASK = "board-1"
MODULE = "modules/board"
NAME = "board"
ROLE = "electrical"
REPORT = f"{MODULE}/exports/{NAME}.erc.json"
_GIT_ENV = {
    "PATH": "/usr/bin:/bin",
    "HOME": os.devnull,
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_CONFIG_NOSYSTEM": "1",
    "GIT_AUTHOR_NAME": "t",
    "GIT_AUTHOR_EMAIL": "t@example.invalid",
    "GIT_COMMITTER_NAME": "t",
    "GIT_COMMITTER_EMAIL": "t@example.invalid",
}
#: What the session runs on the environment's interpreter: one helper call, its answer as JSON.
CALL = """
import json, sys
sys.path.insert(0, sys.argv[1])
import circuit
what, schematic, module, name = sys.argv[2:6]
print(json.dumps(getattr(circuit, what)(schematic, module, name), sort_keys=True))
"""


@dataclass(frozen=True)
class Driven:
    """What the change check said of the honest attempt and of the hand-edited one."""

    honest: ChangeCheck
    edited: ChangeCheck
    said: tuple[str, str]
    #: The report the honest attempt committed, as KiCad wrote it through the helper.
    report: bytes


def measured(environment: Path, kicad: Path) -> ToolEnvironment:
    """Both roots measured as a run measures the roots its parameters name."""
    named = {
        "interpreter": str(environment / "venv" / "bin" / "python3"),
        "roots": [str(environment), str(kicad)],
    }
    return measure_named(named, forbidden={})


def _git(repo: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", "-c", "commit.gpgsign=false", *args],
        cwd=repo, env=_GIT_ENV, capture_output=True, text=True, check=True,
    )  # fmt: skip
    return done.stdout.strip()


def _session_env(recorded: ToolEnvironment, place: Path) -> dict[str, str]:
    """A session's environment wired to the recorded roots, its places beneath ``place``."""
    temp, home = place / "temp", place / "home"
    temp.mkdir(parents=True)
    home.mkdir()
    taken = ("PATH", "HOME", "TMPDIR", "LANG")
    variables = wire(recorded, bin_dir=place / "bin", temp=temp, taken=taken)
    return {
        "PATH": f"{place / 'bin'}{os.pathsep}/usr/bin{os.pathsep}/bin",
        "HOME": str(home),
        "TMPDIR": str(temp),
        "LANG": "C.UTF-8",
        # As every role session is given it: a child interpreter writes no bytecode either.
        **dict(SESSION_PYTHON),
        **variables,
    }


def _helper(env: dict[str, str], helpers: Path, what: str, module: Path) -> None:
    """One helper call in the session, its paths absolute, refused unless it answers."""
    done = subprocess.run(
        [*offline_prefix(), "python3", "-B", "-I", "-c", CALL, str(helpers), what,
         str(module / f"{NAME}.kicad_sch"), str(module), NAME],
        cwd=module, env=env, capture_output=True, text=True, timeout=900, check=False,
    )  # fmt: skip
    if done.returncode != 0:
        msg = f"circuit.{what} ended with {done.returncode}: {done.stderr[-2000:]}"
        raise RuntimeError(msg)
    json.loads(done.stdout.strip().splitlines()[-1])


def _forged_clean(report: bytes) -> bytes:
    """The report with every finding taken out of every sheet: what a sound schematic shows."""
    parsed = json.loads(report)
    for sheet in parsed["sheets"]:
        sheet["violations"] = []
    return (json.dumps(parsed, indent=2) + "\n").encode()


def _line(found: ChangeCheck) -> str:
    if found.refused_by is None:
        return f"admitted, {found.exports_regenerated} set regenerated"
    return f"refused ({found.refused_by}): {found.subject}: {found.reason}"


def drive(environment: Path, kicad: Path, out: Path) -> Driven:
    """Commit a circuit as an attempt, judge it, forge its report, judge it again."""
    recorded = measured(environment, kicad)
    repo, run_dir = out / "target", out / "run"
    (repo / "modules").mkdir(parents=True)
    (repo / "modules" / "README").write_text("modules\n", encoding="utf-8")
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "start")
    run = RunGit(repo=repo, run_dir=run_dir, run_id="circuit-slice")
    run.open_run_branch(_git(repo, "rev-parse", "HEAD"))
    worktree = run.open_subtask(SUBTASK)
    module = Path(os.path.realpath(worktree / MODULE))
    module.mkdir(parents=True)
    (module / f"{NAME}.kicad_sch").write_text(hand_written(kicad, open_pins=True), "utf-8")
    env = _session_env(recorded, out / "session")
    helpers = environment / "helpers"
    for what in ("rules_check", "exports"):
        _helper(env, helpers, what, module)
    store = out / "store"
    store.mkdir()
    checker = GitChangeChecker(
        run,
        store,
        {SUBTASK: MODULE},
        environment=lambda: recorded,
        # What a role session of the run is withheld, at least: the target and the run's folder.
        withheld=lambda: (str(repo), str(run_dir)),
    )
    honest = checker.check(SUBTASK, commit_attempt(worktree, SUBTASK, 1, "s-1", repo=repo), ROLE)
    report = worktree / REPORT
    made = report.read_bytes()
    report.write_bytes(_forged_clean(made))
    edited = checker.check(SUBTASK, commit_attempt(worktree, SUBTASK, 2, "s-2", repo=repo), ROLE)
    said = (_line(honest), _line(edited))
    (out / "said.txt").write_text("\n".join(said) + "\n", encoding="utf-8")
    return Driven(honest=honest, edited=edited, said=said, report=made)


def main(argv: list[str] | None = None) -> int:
    """Drive the slice into ``--out`` and print the two lines."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--tool-environment", type=Path, required=True)
    parser.add_argument("--kicad-root", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True, help="an empty folder")
    args = parser.parse_args(argv)
    out = args.out.expanduser().resolve()
    out.mkdir(parents=True, exist_ok=True)
    if any(out.iterdir()):
        parser.error(f"{out} is not empty")
    driven = drive(args.tool_environment.resolve(), args.kicad_root.resolve(), out)
    print("\n".join(driven.said))
    return 0 if driven.honest.refused_by is None and driven.edited.refused_by else 1


if __name__ == "__main__":
    sys.exit(main())
