"""R-ROLE-01's launch rehearsed end to end on the rig, once, with no model and no credential.

Not a test (pytest does not collect it): a script that runs ``launch.py`` as the round account
would, command after command, against the real ``physgate`` commands in this process, on two
stand-in stores: a practice one built by the practice builder (the shakedown's) and the rig's
stand-in store (the counted cells'). What stands in, and nothing else:

- ``harness-round``'s driver is the rig's (:class:`round_rig.StandInDriver`): its decomposition
  and drive do what the command's do with no model call, the real loop driving a stand-in
  session. Its run configuration is the rig's measured one, with what the round's parameter file
  says of the arm and of the store taken from that file (:data:`TAKEN`): the made file's other
  fields name the round account's tool environment and the plan's review, which a stand-in
  loop has not got.
- ``baseline run``'s arm is the rig's :class:`StandInArm`, its setup the fixtures' (no binary,
  no credential), its installation none.
- The control scorer is the rig's stand-in, for both arms and the audit alike.
- ``HOME`` is a folder of the rehearsal's own, so the launch check walks that, never the
  operator's, and nothing reads a credential the machine holds.

Every other command (``tiers status``, ``launch-check``, ``check-target``, ``values-check``,
``baseline audit``, ``baseline gather``, ``per-role design``, ``per-role report``, ``gaps
vector``) is the real one. ``derive_role_params.py`` makes both parameter files from the
committed base. The checkout must be clean and at the commit given, as the launch requires.

Usage: ``uv run --frozen python tests/unit/evaluation/harness_round/role_launch_rehearsal.py
WHERE`` (``WHERE`` new). Each step's command, exit status and printed lines go to
``WHERE/rehearsal.log`` and the terminal; the fill files to ``WHERE/fills``.
"""

from __future__ import annotations

import contextlib
import functools
import hashlib
import io
import json
import os
import subprocess
import sys
import time
import traceback
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
CHECKOUT = HERE.parents[3]
SCRIPTS = CHECKOUT / "scripts" / "experiment" / "r_role_01"
for _where in (HERE, HERE.parent / "baseline", SCRIPTS, CHECKOUT / "tests"):
    if str(_where) not in sys.path:
        sys.path.insert(0, str(_where))

import derive_role_params  # noqa: E402
import launch  # noqa: E402
from baseline_fixtures import StandInStore  # noqa: E402
from knowledge_fixture import build_fixture_library  # noqa: E402
from round_rig import (  # noqa: E402
    PRICES,
    SCORED,
    Rig,
    StandInArm,
    StandInDriver,
    make_rig,
    params,
    setup_for,
    target_repo,
)

#: What the stand-in loop's configuration takes from the round's parameter file: the arm's
#: fields and the store's facts. The rest is the rig's measured record.
TAKEN = (
    "ablation",
    "reportable",
    "reviewers",
    "held_out",
    "held_out_sha256",
    "held_out_canaries",
    "withheld_whole",
)
#: The files of the checkout the rehearsal's fills pin by digest.
PINNED = (
    "scripts/experiment/r_role_01/launch.py",
    "scripts/experiment/r_role_01/launch.sh",
    "scripts/experiment/r_role_01/designs.py",
    "scripts/experiment/r_role_01/derive_role_params.py",
    "scripts/experiment/r_role_01/params_base.json",
)
ARM = "reviewers_off"


def _score(_task: Any, _answer: Path) -> dict[str, Any]:  # noqa: ANN401
    return dict(SCORED)


@dataclass
class RehearsalDriver(StandInDriver):
    """The rig's driver, its run configuration the rig's record with :data:`TAKEN` from the file."""

    recorded: Path = Path()

    def config_of(self, call: Any) -> Any:  # noqa: ANN401 - the rig's own types
        """The rig's measured record, the arm's fields and the store's facts from the file."""
        from physgate.orchestrator.run_config import RunConfig

        given = json.loads(call.params.read_bytes())
        fields: dict[str, Any] = json.loads(self.recorded.read_bytes())
        fields.update({name: given[name] for name in TAKEN if name in given})
        fields.update(
            run_id=call.run_id,
            seed=call.seed,
            brief_sha256=hashlib.sha256(call.brief.read_bytes()).hexdigest(),
            target_head=_head(call.target),
        )
        return RunConfig.model_validate_json(json.dumps(fields))

    def drive(self, call: Any) -> int:  # noqa: ANN401 - the rig's own types
        """The rig's drive, then each role session's configuration where the installer leaves it.

        The stand-in session installs nothing, and the baseline's pair check reads the harness
        run's tool list from there (the rehearsal's second run stopped on ``pair_differs:
        tools`` without it), as the rig's own rows write it.
        """
        from physgate.hooks.settings import CONFIG_NAME, PROFILE_TOOLS

        status: int = super().drive(call)
        body = {"profile": "role", "role": "control", "tools_allowed": list(PROFILE_TOOLS["role"])}
        sessions = call.run_dir / "sessions"
        for session in sorted(p for p in sessions.glob("*") if p.is_dir()):
            (session / "session").mkdir(exist_ok=True)
            (session / "session" / CONFIG_NAME).write_text(json.dumps(body))
        return status


def _head(repo: Path) -> str:
    done = subprocess.run(  # noqa: S603
        ["git", "-C", str(repo), "rev-parse", "HEAD"],  # noqa: S607
        capture_output=True,
        text=True,
        check=True,
    )
    return done.stdout.strip()


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def practice_rig(root: Path) -> Rig:
    """The shakedown's rig: a practice store of the shaped kind, its run root, target, params."""
    from physgate.evaluation.tiers.canaries import store_canaries
    from physgate.evaluation.tiers.exposure import add_run_root
    from physgate.evaluation.tiers.practice import build_practice_store
    from physgate.evaluation.tiers.store import withheld_root, work_root
    from physgate.evaluation.tiers.task import parse_task

    root.mkdir(parents=True)
    root = root.resolve()
    store = root / "store"
    manifest = build_practice_store(store, implementer_model="claude-opus-5-5", kind="shaped")
    directory = store / "control" / manifest.version
    tasks = {
        tier: [
            parse_task((d / "task.json").read_bytes())
            for d in sorted((directory / tier).iterdir())
            if d.is_dir()
        ]
        for tier in ("visible", "validation", "held_out")
    }
    canaries = tuple(
        c
        for tier in ("validation", "held_out")
        for c in json.loads((directory / tier / "canaries.json").read_text())
    )
    held = (
        str(withheld_root(store, "control")),
        str(work_root(store, "control")),
        *(str(directory / tier) for tier in ("validation", "held_out")),
    )
    made = StandInStore(store, manifest.version, tasks, canaries, held)
    run_root = root / "runs"
    run_root.mkdir()
    add_run_root(store, "control", run_root)
    target = target_repo(root)
    path = root / "params.json"
    fields = params(made)
    fields["held_out_canaries"] = sorted(set(canaries) | set(store_canaries(store)))
    path.write_text(json.dumps(fields))
    library = build_fixture_library(root / "library")
    return Rig(root, made, target, run_root, path, library)


class Log:
    """Every step's command, exit and printed lines, to the terminal and a file."""

    def __init__(self, path: Path) -> None:
        """Write to ``path``, new."""
        self.path = path

    def __call__(self, words: str) -> None:
        """One line, to both."""
        print(words, flush=True)
        with self.path.open("a") as handle:
            handle.write(words + "\n")


class Shim:
    """The ``physgate`` command in this process, with the rig's driver, arm and scorer."""

    def __init__(self, rigs: Sequence[Rig], log: Log) -> None:
        """Stand in on ``rigs``' stores; every call said to ``log``."""
        self.rigs = {str(r.made.store): r for r in rigs}
        self.log = log
        self.calls = 0
        #: The rigs whose ``values-check`` is stood in: the stand-in store's.
        self.sound_values_stood_in: list[Rig] = []

    def _rig(self, argv: Sequence[str]) -> Rig:
        store = argv[list(argv).index("--store") + 1]
        return self.rigs[str(Path(store).resolve())]

    def run(self, argv: Sequence[str]) -> tuple[int, str]:
        """One call: git as itself, ``physgate`` in this process."""
        if argv[0] == "git":
            done = subprocess.run(list(argv), capture_output=True, text=True, check=False)  # noqa: S603
            return done.returncode, done.stdout
        args = list(argv[1:])
        self.calls += 1
        if args[:2] == ["tiers", "values-check"] and self._rig(args) in self.sound_values_stood_in:
            # The stand-in store's briefs hold their reference numbers, which the real check
            # refuses (the rehearsal's first run): its answer is stood in, said in the log.
            self.log(f"    [{self.calls}] physgate tiers values-check -> stood in: exit 0")
            return 0, json.dumps({"stood_in": "values-check"}) + "\n"
        out, err = io.StringIO(), io.StringIO()
        with contextlib.ExitStack() as stack:
            self._patch(stack, args)
            stack.enter_context(contextlib.redirect_stdout(out))
            stack.enter_context(contextlib.redirect_stderr(err))
            try:
                from physgate.cli import main

                status = main(args)
            except SystemExit as exc:
                status = int(exc.code or 0) if not isinstance(exc.code, str) else 2
            except Exception:  # noqa: BLE001 - said in the log, a refusal to the launch
                traceback.print_exc(file=err)
                status = 1
        last = next((x for x in reversed(out.getvalue().splitlines()) if x.strip()), "")
        self.log(f"    [{self.calls}] physgate {' '.join(args[:2])} -> exit {status}")
        if status != 0 and last:
            self.log(f"        last line: {last[:400]}")
        if err.getvalue().strip():
            tail = err.getvalue().strip().splitlines()[-3:]
            self.log("        stderr: " + " | ".join(t[:200] for t in tail))
        return status, out.getvalue()

    def _patch(self, stack: contextlib.ExitStack, args: Sequence[str]) -> None:
        import physgate.evaluation.baseline.cli as baseline_cli
        import physgate.evaluation.baseline.runner as runner
        import physgate.evaluation.harness_round as harness_round
        import physgate.evaluation.per_role.scorers.control as control
        import physgate.orchestrator.install as install

        def patch(owner: Any, name: str, value: Any) -> None:  # noqa: ANN401
            before = getattr(owner, name)
            setattr(owner, name, value)
            stack.callback(setattr, owner, name, before)

        patch(control, "score", _score)
        if args[:1] == ["harness-round"]:
            rig = self._rig(args)
            answer = rig.task().answer.path
            patch(
                harness_round,
                "CommandDriver",
                lambda: RehearsalDriver(
                    library=rig.library, answer_name=answer, recorded=rig.params
                ),
            )
        if args[:2] == ["baseline", "run"]:
            patch(baseline_cli, "_setup_for", lambda _bin, _url, _harness: setup_for)
            patch(install, "prepare_install", lambda *_a, **_k: Path("/nowhere/bin/physgate"))
            patch(
                runner,
                "run_baseline",
                functools.partial(runner.run_baseline, arm=StandInArm(), sleep=lambda _s: None),
            )


def made_params(rig: Rig, where: Path, log: Log) -> tuple[Path, Path]:
    """The round's parameter file derived on the rig, and the arm's beside it."""
    tools = rig.root / "toolenv"
    values = {
        "ACCOUNT": "rehearsal-account",
        "TOOL_ROOTS": str(tools),
        "TOOL_INTERPRETER": str(tools / "venv" / "bin" / "python"),
        "TOOL_AVR_GCC": str(tools / "bin" / "avr-gcc"),
    }
    out = where / "params.json"
    argv = [
        *("--store", str(rig.made.store), "--version", rig.made.version),
        *("--out", str(out), *(f"--set={k}={v}" for k, v in values.items())),
    ]
    printed = io.StringIO()
    with contextlib.redirect_stdout(printed):
        status = derive_role_params.main(argv)
    log(f"    derive_role_params.py --store <store> --version <v> --out <params> -> exit {status}")
    log(f"        {printed.getvalue().strip()}")
    if status != 0:
        raise SystemExit(f"derive_role_params refused: {printed.getvalue()}")
    fields = json.loads(out.read_bytes())
    fields.update(ablation=True, reportable=False, reviewers="off")
    arm = where / f"params.{ARM}.json"
    arm.write_bytes(derive_role_params.canonical(fields))
    return out, arm


def status_of(shim: Shim, store: Path, version: str) -> dict[str, str]:
    """The two tiers' digests as ``tiers status`` prints them, as an operator copies them."""
    _status, out = shim.run(["physgate", "tiers", "status", "--store", str(store)])
    line = json.loads(out.strip().splitlines()[-1])
    found = [v for v in line["versions"] if v["version"] == version and v["role"] == "control"]
    tiers = found[0]["tiers"]
    return {"visible": tiers["visible"]["sha256"], "held_out": tiers["held_out"]["sha256"]}


def fills_for(
    rig: Rig,
    shim: Shim,
    where: Path,
    *,
    shakedown: bool,
    commit: str,
    owner: Path,
    binary: Path,
    log: Log,
) -> dict[str, Any]:
    """A fill file's fields for the rig's store, every one an operator fills before a start."""
    where.mkdir(parents=True)
    round_params, arm_params = made_params(rig, where, log)
    store, version = rig.made.store, rig.made.version
    check = json.loads((store / "control" / f"{version}.check.json").read_bytes())
    tiers = status_of(shim, store, version)
    held_out = len(rig.made.tasks["held_out"])
    bases = rig.root.parent / "bases"
    bases.mkdir(exist_ok=True)
    # Each base made by the round account before its first start, mode 700, in the parent the
    # launch holds it to (stood in by ``bases``, :func:`rehearse`).
    (bases / ("practice" if shakedown else "counted")).mkdir(mode=0o700)
    return {
        "experiment": "R-ROLE-01",
        "shakedown": shakedown,
        "commit": commit,
        "store": str(store),
        # Outside the operator's home: the launch check walks it, and refuses a base there.
        "base": str(bases / ("practice" if shakedown else "counted")),
        "run_root": str(rig.run_root),
        "target_from": str(rig.target),
        "install": str(rig.root / "install"),
        "prices": PRICES,
        "version": version,
        "check_sha256": check["sha256"],
        "visible_sha256": tiers["visible"],
        "held_out_sha256": tiers["held_out"],
        "params": str(round_params),
        "params_sha256": _sha(round_params),
        "ablation_name": ARM,
        "ablation_params": str(arm_params),
        "ablation_params_sha256": _sha(arm_params),
        "binary": str(binary),
        "binary_sha256": _sha(binary),
        "digests": {name: _sha(CHECKOUT / name) for name in PINNED},
        "owner_home": str(owner),
        # The counts, seeds, last run day and disk floor are the registered ones, which the
        # launch fills in.
        "counted_held_out": held_out,
        "gap_allowed": True,
        "one_trial_rungs": True,
        # The change that records the budget (#275) is merged as ba421e95: B is 5.
        "budget_change": "ba421e952ccc98d4ff28789af0acdecd42933153",
        "repair_budget": 5,
        "may_not_start": True,
    }


def write(path: Path, fields: dict[str, Any]) -> Path:
    """The fill file, as an operator commits it."""
    path.write_text(json.dumps(fields, indent=1, sort_keys=True) + "\n")
    return path


def step(
    log: Log, machine: launch.Machine, name: str, argv: Sequence[str], *, waits: int = 60
) -> tuple[int, list[str]]:
    """One ``launch.sh`` command, its exit and what it printed."""
    log(f"== launch.sh {name}")
    printed = io.StringIO()
    with contextlib.redirect_stdout(printed):
        try:
            status = launch.main(list(argv), machine=machine)
        except Exception:  # noqa: BLE001 - a crash of the launch is a finding, logged whole
            print(traceback.format_exc())
            status = 1
    lines = printed.getvalue().splitlines()
    for line in lines:
        log(f"    | {line[:400]}")
    log(f"    exit {status}")
    if status == 1 and lines and '"refused_because": "heavy_job"' in lines[-1] and waits > 0:
        # Another session's tests on a shared laptop: the refusal is right, and the step is
        # started again once they have ended, as an operator would.
        log("    another heavy job is alive: the step starts again in a minute")
        time.sleep(60)
        return step(log, machine, name, argv, waits=waits - 1)
    return status, lines


def rehearse(where: Path, *, on_step: Callable[[str, int], None] | None = None) -> int:
    """The whole rehearsal; 0 where every step exited as a launch that went on does."""
    where.mkdir(parents=True)
    where = where.resolve()
    home = where / "home"
    home.mkdir()
    owner = where / "owner"
    owner.mkdir()
    owner.chmod(0o000)
    for name in [k for k in os.environ if k.startswith(("ANTHROPIC_", "CLAUDE_"))]:
        del os.environ[name]
    os.environ["HOME"] = str(home)
    for key in ("GIT_AUTHOR", "GIT_COMMITTER"):
        os.environ[f"{key}_NAME"] = "rehearsal"
        os.environ[f"{key}_EMAIL"] = "rehearsal@example.invalid"
    log = Log(where / "rehearsal.log")
    # The bases' registered parent, /Users/Shared/physgate-rounds, is the round account's; the
    # rehearsal's own folder stands for it.
    launch.BASE_PARENT = where / "bases"
    commit = subprocess.run(  # noqa: S603
        ["git", "-C", str(CHECKOUT), "rev-parse", "HEAD"],  # noqa: S607
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    log(f"rehearsal at {commit}")
    log("== rigs: the practice store (shaped) and the stand-in store")
    practice = practice_rig(where / "practice")
    counted = make_rig(where / "counted")
    log(
        f"    practice: {len(practice.made.tasks['held_out'])} held-out, "
        f"{len(practice.made.tasks['visible'])} visible; counted: "
        f"{len(counted.made.tasks['held_out'])} held-out, "
        f"{len(counted.made.tasks['visible'])} visible"
    )
    binary = where / "client-binary"
    binary.write_text("a stand-in for the client binary's bytes\n")
    shim = Shim([practice, counted], log)
    shim.sound_values_stood_in.append(counted)
    machine = launch.Machine(physgate=["physgate"], checkout=CHECKOUT, run=shim.run)
    fills_dir = where / "fills"
    fills_dir.mkdir()
    log("== derive_role_params.py and the fill files")
    shake = fills_for(
        practice,
        shim,
        fills_dir / "practice",
        shakedown=True,
        commit=commit,
        owner=owner,
        binary=binary,
        log=log,
    )
    shake_path = write(fills_dir / "shakedown.json", shake)
    count = fills_for(
        counted,
        shim,
        fills_dir / "counted",
        shakedown=False,
        commit=commit,
        owner=owner,
        binary=binary,
        log=log,
    )
    count_path = write(fills_dir / "counted.json", count)
    said: dict[str, int] = {}

    def done(name: str, status: int) -> None:
        said[name] = status
        if on_step is not None:
            on_step(name, status)

    status, _ = step(log, machine, "check", ["check", "--fills", str(count_path)])
    done("check", status)
    status, lines = step(log, machine, "shakedown", ["shakedown", "--fills", str(shake_path)])
    done("shakedown", status)
    if status != 0:
        return status
    rule_one = json.loads(lines[-1])
    count["held_out_trials"] = rule_one["held_out_trials"]
    write(count_path, count)
    log(f"    filled held_out_trials = {rule_one['held_out_trials']} (the first application)")
    public = where / "design.json"
    status, _ = step(
        log,
        machine,
        "designs",
        [
            *("designs", "--fills", str(count_path), "--public", str(public)),
            *("--shakedown-fills", str(shake_path)),
        ],
    )
    done("designs", status)
    if status != 0:
        return status
    status, _ = step(
        log,
        machine,
        "held-out",
        ["held-out", "--fills", str(count_path), "--shakedown-fills", str(shake_path)],
    )
    done("held-out", status)
    if status != 0:
        return status
    status, lines = step(log, machine, "rule-two", ["rule-two", "--fills", str(count_path)])
    done("rule-two", status)
    if status != 0:
        return status
    count["rule_two"] = json.loads(lines[-1])
    write(count_path, count)
    log(f"    filled rule_two = {count['rule_two']['plan']} (the second application)")
    status, _ = step(
        log,
        machine,
        "visible",
        ["visible", "--fills", str(count_path), "--shakedown-fills", str(shake_path)],
    )
    done("visible", status)
    log("== exits: " + ", ".join(f"{k} {v}" for k, v in said.items()))
    return max(said.values())


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: role_launch_rehearsal.py WHERE")
    sys.exit(rehearse(Path(sys.argv[1])))
