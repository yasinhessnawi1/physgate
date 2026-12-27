"""The build guide of an ordinary run, written by itself once the run has ended complete.

``physgate run`` and ``physgate resume`` ask :func:`after` when they are done: the run's end is on
its record, its result is printed and nobody drives it any more. Where the run is one a guide is
made for, the writer (:mod:`.cli`) is started as a process of its own, and the command ends at once
with the run's own exit status. Nothing here writes to the run's log, its configuration, its
result or its cost, and nothing that fails here reaches the command.

**Which runs.** Only one started at the console, by a program's own entry: a round, a repeated run
or an experiment's runner drives a run by calling the command's function with its arguments, and
gets no guide. And only one whose record says nothing of a measurement (:func:`measured`), which
ended with nothing left to do and whose log, replayed, says that every module was merged and the
whole design passed. A run driven by ``autopilot`` gets one only where a person asked for it, for
studies are driven so and their record does not say that they are one.

**One for each run.** The writer's work folder has a name worked out from the run's folder, and
making it is the claim: the system makes a folder once. Where it is there already, or the run has a
guide or a word on one, nothing is started. So a second end of the run, two at once, or one after a
crash never writes a second guide. A person can always write one by hand.

**What the page is told.** From the claim on, the guide's own status file says that it is being
written, and where the writer is refused it says why (:data:`WHY`), in sentences written here. A
writer that was killed is believed until its time is up, and then shown as one that stopped.

A person's yes or no (``--build-guide``, ``--no-build-guide``) and the most tokens they gave are
kept in :data:`CHOICE`, a file of its own in the run's folder, so that both hold when the run is
resumed without them.

**While it works.** The writer holds the run's folder as one who reads it, for the run must not go
on under it. So a command that would change the run, or that asks for a run nobody works on, is
refused until the writer ends (:data:`REFUSED_MEANWHILE`).
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import os
import subprocess
import sys
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from physgate.build.guide.folder import GUIDE_DIR, MERGED_WORK
from physgate.build.guide.progress import Failed, Progress, TimeLimit, stamp
from physgate.build.guide.writer import cli
from physgate.build.guide.writer.call import CALLS_DIR, TIME_S
from physgate.build.guide.writer.folder_in import now_utc, progress_of, same_disk, tell
from physgate.build.guide.writer.status import LOG, ended
from physgate.collaborator.record import write_whole
from physgate.concepts.brief import run_refusal
from physgate.concepts.cli import sweep
from physgate.orchestrator.autopilot import STOPS_FILE
from physgate.orchestrator.exceptions import GitError, InvocationError
from physgate.orchestrator.git import git
from physgate.orchestrator.run_config import RunConfig, load_run_config

#: The commands that can end a run, and the one of them that studies are driven with.
AUTOPILOT = "autopilot"
COMMANDS = frozenset({"run", "resume", AUTOPILOT})
#: The most tokens the calls may use, where the person names no other number. Proposed and not
#: measured: more than one guide is thought to take, and a bound on one that goes wrong.
TOKENS = 1_000_000
#: The folder the writers' work folders are made in, beside the folder the runs are made in.
WORK = "physgate-guides"
#: The person's yes or no, in the run's folder.
CHOICE = "build_guide_choice.json"
MAX_CHOICE_BYTES = 4096

#: What a person may want to do next with a run, and cannot while its guide is written.
REFUSED_MEANWHILE = (
    "refused for this run: resume, autopilot, a restart or re-plan of a module, making its "
    "drawings, schematic pictures, firmware images or 3D models, and listing drawings to release "
    "or failing parts list lines in its queue"
)

#: What the page says where no guide could be begun: never the error's own words, which may name
#: a folder or a variable.
Why = Literal["login", "driven", "no_place", "unread", "not_started", "refused"]
WHY: Mapping[Why, str] = {
    "login": "The writer found no login for the AI account, or not the program that asks the AI.",
    "driven": "The run was taken up again before the writer could begin.",
    "no_place": (
        "The writer found no folder to work in. It needs one on the same disk as the run, and "
        "outside the folder the runs are in."
    ),
    "unread": (
        "The run's log or its merged work could not be read, so nothing says that its design is "
        "whole."
    ),
    "not_started": "The writer could not be started.",
    "refused": "The writer could not begin. Its log, kept beside its work folder, says why.",
}


class Choice(BaseModel):
    """What a person said of the guide of a run; ``None`` where nothing was said."""

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    schema_version: Literal[1]
    kind: Literal["build_guide_choice"]
    wanted: bool | None
    #: The most tokens the calls may use.
    tokens: Annotated[int, Field(ge=1)] | None


def _choice(wanted: bool | None, tokens: int | None = None) -> Choice:  # noqa: FBT001 - as given
    return Choice(schema_version=1, kind="build_guide_choice", wanted=wanted, tokens=tokens)


def choose(
    run_dir: Path,
    wanted: bool | None,  # noqa: FBT001 - the option's own value
    tokens: int | None = None,
    command: str = "run",
) -> None:
    """Keep what the person said in the run's folder, where something was said and there is a run.

    What is not said now stays as it was kept. An autopilot that is told nothing keeps a no where
    neither was kept: it may be killed before it can leave its own word that it drove the run.

    Nothing is written into a run that another command drives, which refuses this one, nor into
    one that is measured, which gets no guide whatever is said. Never raises: the run goes on where
    the choice cannot be kept, which is said on the error stream.
    """
    try:
        if wanted is None and tokens is None and command != AUTOPILOT:
            return
        config = run_dir / cli.CONFIG
        if not config.is_file() or measured(load_run_config(config)):
            return
        with cli.nobody_drives(run_dir):
            before = kept(run_dir)
            said = before.wanted if wanted is None else wanted
            if said is None and command == AUTOPILOT:
                said = False
            choice = _choice(said, before.tokens if tokens is None else tokens)
            if choice != before:
                write_whole(run_dir / CHOICE, (choice.model_dump_json() + "\n").encode("utf-8"))
    except Exception as exc:  # noqa: BLE001 - none of it is the run's
        line = {"build_guide": "the choice holds for this command alone", "why": str(exc)}
        print(json.dumps(line, sort_keys=True), file=sys.stderr)


def kept(run_dir: Path) -> Choice:
    """What a person said of the run's guide before. What cannot be read is a no."""
    path = run_dir / CHOICE
    if not os.path.lexists(path):
        return _choice(wanted=None)
    try:
        if path.is_symlink() or path.stat().st_size > MAX_CHOICE_BYTES:
            return _choice(wanted=False)
        return Choice.model_validate_json(path.read_bytes())
    except (OSError, ValidationError):
        return _choice(wanted=False)


def measured(config: RunConfig) -> bool:
    """Whether the run's record says that something is measured with it.

    A run whose numbers may be reported, one with a part of the harness taken away, one that keeps
    held-out material or whole folders from its sessions, and one whose gate does not refuse.
    """
    return bool(
        config.reportable
        or config.ablation
        or config.held_out
        or config.held_out_canaries
        or config.withheld_whole
        or config.gate_mode != "on"
    )


def wants(run_dir: Path, command: str, wanted: bool | None) -> bool:  # noqa: FBT001 - as given
    """Whether a guide is wanted: the person's word, now or before, or yes where no autopilot drove.

    ``wanted`` is what the command itself was given.
    """
    said = kept(run_dir).wanted if wanted is None else wanted
    if said is not None:
        return said
    return command != AUTOPILOT and not os.path.lexists(run_dir / STOPS_FILE)


def complete(run_dir: Path) -> bool:
    """Whether the run's own log, replayed, says that its design is whole and passed."""
    head = git(run_dir.joinpath(*MERGED_WORK), "rev-parse", "HEAD").strip()
    return ended((run_dir / LOG).read_bytes(), head).status.state != "unfinished"


def work_folder(run_dir: Path, home: Path) -> Path | None:
    """The one work folder of the run's writer, its parent made; ``None`` where none will do.

    Beside the folder the runs are made in, or in the home folder: on the run's disk, and never
    in the folder the runs are made in, whose every folder is looked through as a run.
    """
    mark = hashlib.sha256(os.fsencode(run_dir)).hexdigest()[:12]
    for where in dict.fromkeys((run_dir.parent.parent / WORK, home / WORK)):
        folder = where / f"{run_dir.name}-{mark}"
        if Path(os.path.realpath(where)) != where or where.is_relative_to(run_dir.parent):
            continue
        with contextlib.suppress(OSError):
            if run_refusal(str(folder), "the guide's work folder") is not None:
                continue
            where.mkdir(mode=0o700, exist_ok=True)
            if same_disk(run_dir, where):
                return folder
    return None


def _claim() -> Progress:
    return Progress(
        schema_version=1,
        kind="guide_progress",
        state="writing",
        stage="reading",
        started=stamp(now_utc()),
        limit=TimeLimit(value=TIME_S, unit="s"),
    )


def _failed(claim: Progress, why: Why) -> Progress:
    failed = (Failed(section="guide", why=(WHY[why],)),)
    return claim.model_copy(update={"state": "failed", "stage": None, "failed": failed})


#: Starts the writer for a run in its work folder, with its most tokens: its process id.
Start = Callable[[Path, Path, int], int]


def start(run_dir: Path, folder: Path, tokens: int) -> int:
    """Start the writer as a process of its own, which the command that ends does not wait for.

    It has a session of its own, so closing the terminal or stopping the run's command does not
    reach it, and holds none of the command's streams, so nobody who reads those waits for it.
    """
    log = folder.with_name(folder.name + ".log")
    fd = os.open(log, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    try:
        # ``-P``: nothing in the folder the command was given in is taken for a module.
        argv = [sys.executable, "-P", "-m", __spec__.name, str(run_dir), str(folder), str(tokens)]
        return subprocess.Popen(
            argv, stdin=subprocess.DEVNULL, stdout=fd, stderr=fd, start_new_session=True
        ).pid
    finally:
        os.close(fd)


def _after(run_dir: Path, tokens: int, begin: Start, home: Path) -> None:
    if measured(load_run_config(run_dir / cli.CONFIG)):
        return
    if os.path.lexists(run_dir / GUIDE_DIR):
        return
    claim = _claim()
    try:
        if not complete(run_dir):
            return
    except (OSError, GitError):
        tell(run_dir, _failed(claim, "unread"))
        raise
    folder = work_folder(run_dir, home)
    if folder is None:
        tell(run_dir, _failed(claim, "no_place"))
        return
    try:
        folder.mkdir(mode=0o700)
    except FileExistsError:
        return
    begun = False
    try:
        # What a killed writer of another run left of its login goes now, not at the next guide.
        sweep(folder.parent, cli.OWN, CALLS_DIR, count_others=False)
        tell(run_dir, claim)
        begun = True
        pid = begin(run_dir, folder, tokens)
    except BaseException:
        try:
            tell(run_dir, _failed(claim, "not_started"))
        except Exception:
            # Nobody could be told, and no writer was asked for: the run keeps its one try.
            if not begun:
                folder.rmdir()
            raise
        raise
    said = {
        "build_guide": "being written by a process of its own, on the run's AI account",
        "pid": pid,
        "work": str(folder),
        "until_it_ends": REFUSED_MEANWHILE,
    }
    print(json.dumps(said, sort_keys=True), file=sys.stderr)


def after(
    run_dir: Path,
    command: str,
    code: int,
    *,
    wanted: bool | None = None,
    tokens: int | None = None,
    begin: Start = start,
    home: Path | None = None,
) -> None:
    """Start the guide of the run ``command`` ended with ``code``, if it is one to be made.

    Never raises: what goes wrong here is said on the error stream and is none of the run's.
    """
    if command not in COMMANDS or code != 0:
        return
    try:
        real = Path(os.path.realpath(run_dir))
        if wants(real, command, wanted):
            at_home = Path(os.path.realpath(home or Path.home()))
            most = tokens or kept(real).tokens or TOKENS
            _after(real, most, begin, at_home)
    except (Exception, KeyboardInterrupt) as exc:
        with contextlib.suppress(Exception):
            said = {"build_guide": "not started", "why": f"{type(exc).__name__}: {exc}"}
            print(json.dumps(said, sort_keys=True), file=sys.stderr)


def arguments(run_dir: Path, folder: Path, tokens: int) -> argparse.Namespace:
    """The arguments a person would give the command, with nothing beside what it must have.

    The seed is the run's. No report of the fit check or a simulation is named: neither has a
    place in a run's folder, so none can be told to be there or to be this run's.
    """
    parser = argparse.ArgumentParser()
    cli.add_parser(parser.add_subparsers())
    seed = load_run_config(run_dir / cli.CONFIG).seed
    return parser.parse_args(
        ["build-guide", "write", f"--run-dir={run_dir}", f"--work-dir={folder}",
         f"--tokens={tokens}", f"--seed={seed}"]
    )  # fmt: skip


def write(
    run_dir: Path,
    folder: Path,
    tokens: int,
    writer: Callable[..., int] = cli.write,
    environ: Mapping[str, str] | None = None,
) -> int:
    """Write the claimed guide; whatever ends it before it begins, the page is told why."""
    claim = progress_of(run_dir)
    why: Why = "refused"

    def refused(exc: Exception) -> None:
        nonlocal why
        if isinstance(exc, InvocationError):
            why = "login"
        elif isinstance(exc, cli.DrivenError):
            why = "driven"

    try:
        given = os.environ if environ is None else environ
        args = arguments(run_dir, folder, tokens)
        return writer(args, given, claimed=claim, refused=refused)
    finally:
        # The claim still stands only where the writer never told how it stands itself.
        if claim is not None and claim.state == "writing" and progress_of(run_dir) == claim:
            tell(run_dir, _failed(claim, why))


def main(argv: Sequence[str]) -> int:
    """The process :func:`start` starts."""
    run_dir, folder, tokens = argv
    return write(Path(run_dir), Path(folder), int(tokens))


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
