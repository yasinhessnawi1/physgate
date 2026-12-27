"""``physgate build-guide write``: write the build guide of a run that has ended.

Reads the run's event log and its merged work, asks an AI for the parts of the guide code cannot
write, and puts the finished guide into the run's ``build_guide`` folder in one move. Nothing else
of the run is written, no file of it is run, and its branch stays where it is. What the calls sent
and cost stays in the work folder, which lies outside every folder runs are made in.

The exit status is 0 when the guide is whole; 1 when it is not: a section no answer passed for is
left out and named, or no guide could be placed; the waiting status a run halted on the account's
usage limit ends with, when that limit ended this; and 2 when the command was refused before any
call, a call could not be made, or a section is missing because its calls failed: the page then
says so, and says nothing of the design.

A run that did not finish gets a guide of its parts and its wiring, and needs no credential.
"""

from __future__ import annotations

import argparse
import contextlib
import fcntl
import json
import os
import re
import sys
import time
from collections.abc import Callable, Iterator, Mapping
from pathlib import Path
from typing import TYPE_CHECKING, Any

from physgate.build.guide.folder import MERGED_WORK
from physgate.build.guide.progress import Failed, Progress, Stage, TimeLimit, cleaned, stamp
from physgate.build.guide.writer.attempt import (
    NOT_PASSED,
    STOPPED,
    GuideRefusedError,
    Made,
    StoppedError,
    attempt,
)
from physgate.build.guide.writer.call import (
    CALLS,
    CALLS_DIR,
    TIME_S,
    TRIES,
    MakeCall,
    Writer,
    bound,
    limits,
    open_work,
)
from physgate.build.guide.writer.fit_report import FitReport, ReportError, read_report
from physgate.build.guide.writer.folder_in import (
    NEW,
    OLD,
    PlacingError,
    being_written,
    built,
    now_utc,
    place,
    progress_of,
    same_disk,
    standing,
    tell,
    worse,
)
from physgate.build.guide.writer.record import COST_NAME
from physgate.build.guide.writer.simulation_report import (
    SimulationError,
    SimulationReport,
    read_simulation,
)
from physgate.build.guide.writer.status import LOG, ended
from physgate.build.guide.writer.work import WorkError, committed
from physgate.collaborator.call import (
    BINARY_MAX_RETRIES,
    EFFORT,
    MAX_OUTPUT_TOKENS,
    MODEL,
    WALL_CLOCK_S,
    CallSettings,
    binary_and_version,
)
from physgate.concepts.cli import BASE_URL_VARIABLE, remove_own, removing_on_stop, sweep
from physgate.orchestrator.cli import material_check
from physgate.orchestrator.credentials import SECRET_VARIABLE, credential_for
from physgate.orchestrator.exceptions import GitError, InvocationError, OrchestratorError
from physgate.orchestrator.git import git
from physgate.orchestrator.run_config import load_run_config
from physgate.orchestrator.stop_signals import driving, on_stop_signals
from physgate.orchestrator.waiting import EXIT_WAITING_FOR_LIMIT

if TYPE_CHECKING:
    from physgate.build.guide.writer.work import Work
    from physgate.orchestrator.run_config import RunConfig

EXIT_WHOLE, EXIT_NOT_WHOLE, EXIT_REFUSED = 0, 1, 2
#: Everything a work folder holds: a folder with anything else in it is not swept.
OWN = frozenset({COST_NAME, f".{COST_NAME}.part", CALLS_DIR, NEW, OLD})
CONFIG = "run.json"
#: What the page says of an error that is none of the rules: its own words may name a folder.
BROKE = "The writer met an error and stopped. The command's own output says which."
KEPT = "The new guide lacks something the one from before has, so the one from before was kept."


class _RefusedError(Exception):
    """The command is refused before any call: why, in words."""


class DrivenError(_RefusedError):
    """A command drives the run now."""


def _fail(message: str) -> int:
    print(json.dumps({"error": message}, sort_keys=True), file=sys.stderr)
    return EXIT_REFUSED


def add_parser(subparsers: Any) -> None:
    """Add ``build-guide`` to the command."""
    parser = subparsers.add_parser(
        "build-guide",
        help="the build guide of a run that has ended",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    commands = parser.add_subparsers(dest="build_guide_command", required=True)
    write = commands.add_parser("write", help="write the guide of a run and put it into the run")
    write.add_argument("--run-dir", type=Path, required=True, help="the run's folder")
    write.add_argument(
        "--work-dir",
        type=Path,
        required=True,
        help="where the calls and their cost are kept: absent or empty, on the run's own disk, "
        "and in no folder that runs are made in",
    )
    write.add_argument(
        "--tokens",
        type=int,
        required=True,
        help="no further call is made once the calls have used this many tokens",
    )
    write.add_argument("--seed", type=int, required=True, help="recorded, and names the calls")
    write.add_argument("--auth", choices=sorted(SECRET_VARIABLE), help="default: the run's own")
    write.add_argument("--model", default=MODEL, help="default: %(default)s")
    write.add_argument("--tries", type=int, default=TRIES, help="for each section: %(default)s")
    write.add_argument("--calls", type=int, default=CALLS, help="in all: %(default)s")
    write.add_argument("--time-s", type=float, default=TIME_S, help="in all: %(default)s")
    write.add_argument(
        "--fit-report",
        type=Path,
        help="what a separate check of the assembled parts found after the run: its findings are "
        "shown as found after the run, and never as the run's own record",
    )
    write.add_argument(
        "--simulation-report",
        type=Path,
        help="what a separate simulation of the robot found after the run: whether it stood or "
        "fell is shown as found by a simulation, and a robot that only fell gets no power",
    )
    write.set_defaults(func=run)


@contextlib.contextmanager
def nobody_drives(run_dir: Path) -> Iterator[None]:
    """Inside, no command drives the run: a run that goes on has no guide to write yet.

    Raises:
        DrivenError: a command drives it now.
    """
    fd = os.open(run_dir, os.O_RDONLY | os.O_DIRECTORY)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:
            msg = "a command is driving the run now: its guide is written when it has ended"
            raise DrivenError(msg) from None
        yield
    finally:
        os.close(fd)


@contextlib.contextmanager
def _alone(run_dir: Path) -> Iterator[None]:
    """Inside, no other writer is at work on the run's guide: held before anything is written.

    The lock is on the run's configuration, which is only read. It ends with the process.

    Raises:
        _RefusedError: another writer holds it.
    """
    fd = os.open(run_dir / CONFIG, os.O_RDONLY | os.O_NOFOLLOW)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            msg = "another writer is at work on this run's guide"
            raise _RefusedError(msg) from None
        yield
    finally:
        os.close(fd)


def _run_of(run_dir: Path) -> tuple[Work, bytes, RunConfig]:
    """The run's merged work, its event log and its configuration.

    Raises:
        _RefusedError: one of them is not there or cannot be read.
    """
    merged = run_dir.joinpath(*MERGED_WORK)
    try:
        log = (run_dir / LOG).read_bytes()
        config = load_run_config(run_dir / CONFIG)
        work = committed(merged, git(merged, "rev-parse", "HEAD").strip())
    except (OSError, GitError, WorkError, OrchestratorError) as exc:
        msg = f"the run cannot be read: {exc}"
        raise _RefusedError(msg) from None
    return work, log, config


def _call_of(
    args: argparse.Namespace, config: RunConfig, environ: Mapping[str, str]
) -> tuple[MakeCall, CallSettings]:
    """The real call with its credential, and its settings.

    Raises:
        InvocationError: there is no credential, or no pinned binary.
    """
    credential = credential_for(args.auth or config.auth, environ)
    _, version = binary_and_version()
    settings = CallSettings(
        model=args.model,
        effort=EFFORT,
        claude_version=version,
        max_output_tokens=MAX_OUTPUT_TOKENS,
        max_retries=BINARY_MAX_RETRIES,
        wall_clock_s=WALL_CLOCK_S,
    )
    return bound(credential, environ.get(BASE_URL_VARIABLE)), settings


def _ready_to_write(
    args: argparse.Namespace, run_dir: Path, folder: Path, claimed: Progress | None
) -> None:
    """What must hold before anything is spent, asked with the writer's lock held.

    ``claimed`` is this writer's own word that it is at work, given before it was started.

    Raises:
        _RefusedError: the run's folder or the work folder will not do.
    """
    if min(args.tokens, args.tries, args.calls) < 1 or not 0 < args.time_s <= 1e6:
        msg = "the tokens, the tries, the calls and the time are each more than none"
        raise _RefusedError(msg)
    # First of all: the credential a killed writer left must not wait until its time is up. This
    # one holds the writer's lock, and the sweep leaves a folder whose own writer still runs.
    left = sweep(folder.parent, OWN, CALLS_DIR, count_others=False)
    if left:
        msg = (
            "what a killed writer left of its credential, in a folder beside the work folder, "
            f"could not all be removed: a person looks at those folders ({left} calls)"
        )
        raise _RefusedError(msg)
    if being_written(run_dir, now_utc()) and progress_of(run_dir) != claimed:
        msg = (
            "another writer is at work on this run's guide, by its status file; one that was "
            "killed is believed until its time is up"
        )
        raise _RefusedError(msg)


def run(args: argparse.Namespace) -> int:
    """The command, with the process's own environment."""
    return write(args, os.environ)


def write(
    args: argparse.Namespace,
    environ: Mapping[str, str],
    call: tuple[MakeCall, CallSettings] | None = None,
    clock: Callable[[], float] = time.monotonic,
    *,
    claimed: Progress | None = None,
    refused: Callable[[Exception], None] | None = None,
) -> int:
    """Write the guide. ``call`` is a test's in place of the real one, which costs.

    ``claimed`` is what the run's guide folder was told before this writer was started, by whoever
    started it; ``refused`` is told of the error that ends the command before or in its work.
    """
    run_dir = Path(os.path.realpath(args.run_dir))
    folder = Path(os.path.abspath(args.work_dir))
    try:
        if not run_dir.is_dir():
            return _fail("there is no run folder there")
        fit = None if args.fit_report is None else read_report(args.fit_report)
        simulation = (
            None if args.simulation_report is None else read_simulation(args.simulation_report)
        )
        with nobody_drives(run_dir), _alone(run_dir):
            _ready_to_write(args, run_dir, folder, claimed)
            work, log, config = _run_of(run_dir)
            unfinished = ended(log, work.commit).status.state == "unfinished"
            try:
                made_by = call or _call_of(args, config, environ)
            except InvocationError as exc:
                if not unfinished:
                    raise
                print(json.dumps({"note": f"no call is made: {exc}"}), file=sys.stderr)
                made_by = None
            open_work(folder)
            if not same_disk(run_dir, folder):
                msg = "the work folder is on another disk than the run, so no guide could be moved"
                raise _RefusedError(msg)
            writer = None
            if made_by is not None:
                writer = Writer(
                    folder=folder,
                    make_call=made_by[0],
                    settings=made_by[1],
                    limits=limits(
                        args.tokens, tries=args.tries, calls=args.calls, time_s=args.time_s
                    ),
                    seed=args.seed,
                    check=material_check(config),
                    clock=clock,
                )
            return _written(args, run_dir, folder, work, log, writer, fit, simulation)
    except (
        _RefusedError, ReportError, SimulationError, PlacingError, OrchestratorError, OSError,
    ) as exc:  # fmt: skip
        if refused is not None:
            refused(exc)
        return _fail(str(exc))


def _written(
    args: argparse.Namespace,
    run_dir: Path,
    folder: Path,
    work: Work,
    log: bytes,
    writer: Writer | None,
    fit: FitReport | None,
    simulation: SimulationReport | None,
) -> int:
    """Write it, telling the run's guide folder how it stands from the first moment to the last."""
    # What stands there from before: until this attempt is placed, the page says that it does,
    # also where the writer was killed and can say nothing more.
    before = standing(run_dir)
    now = Progress(
        schema_version=1,
        kind="guide_progress",
        state="writing",
        stage="reading",
        started=stamp(now_utc()),
        limit=TimeLimit(value=args.time_s, unit="s"),
        commit=work.commit,
        kept=before is not None,
    )

    def at(stage: Stage) -> None:
        tell(run_dir, now.model_copy(update={"stage": stage}))

    def ends(state: str, *failed: Failed, resets: str | None = None) -> Progress:
        said = {"state": state, "stage": None, "failed": failed, "resets": resets}
        return now.model_copy(update=said)

    # Whatever ends the command, the page is not left saying that a guide is being written.
    last = ends("failed", Failed(section="guide", why=("The writer was stopped.",)))
    uncleared = 0
    placed = False
    code = EXIT_NOT_WHOLE
    try:
        with (
            driving(folder),
            on_stop_signals(),
            removing_on_stop(folder, CALLS_DIR, lambda: tell(run_dir, last)),
        ):
            try:
                made = attempt(work, log, writer, at, fit, simulation)
            finally:
                uncleared = remove_own(folder, CALLS_DIR)
        if before is not None and worse(made.guide, before):
            last = ends("failed", Failed(section="guide", why=(KEPT,)), *made.failed)
            built(folder, made.files, last)
            print(json.dumps({"kept": KEPT}), file=sys.stderr)
        else:
            whole = ends("failed" if made.failed else "ready", *made.failed)
            place(run_dir, folder, made.files, whole.model_copy(update={"kept": False}))
            placed = True
            code = EXIT_NOT_WHOLE if made.failed else EXIT_WHOLE
        if made.call_failed is not None:
            said = {} if made.said is None else {"the program said": made.said}
            print(json.dumps({"error": made.call_failed, **said}), file=sys.stderr)
            code = EXIT_REFUSED
        _say(run_dir, folder, made, writer)
    except StoppedError as exc:
        why = str(exc)
        if why == "usage_limit" and writer is not None:
            last, code = ends("waiting", resets=_when(writer.resets)), EXIT_WAITING_FOR_LIMIT
        else:
            last = ends("failed", Failed(section="guide", why=(STOPPED[why],)))
        print(json.dumps({"stopped": STOPPED[why], "work": str(folder)}), file=sys.stderr)
    except GuideRefusedError as exc:
        last = ends("failed", Failed(section="guide", why=(NOT_PASSED,)))
        print(json.dumps({"error": "the guide does not pass", "reasons": exc.reasons}),
              file=sys.stderr)  # fmt: skip
    except Exception:
        # Whatever broke it, the page says so: only a signal leaves it at "stopped".
        last = ends("failed", Failed(section="guide", why=(BROKE,)))
        raise
    finally:
        if not placed:
            tell(run_dir, last)
    if uncleared:
        return _fail(
            "a call's credential files could not all be removed: a person looks at the calls' "
            f"folders in {folder}"
        )
    return code


def _when(resets: str | None) -> str | None:
    """When the limit ends, as its message gave it: a short time and place, or nothing."""
    said = cleaned(resets or "")
    return said if re.fullmatch(r"[A-Za-z0-9 :,()/_+-]{1,80}", said) else None


def _say(run_dir: Path, folder: Path, made: Made, writer: Writer | None) -> None:
    said: dict[str, object] = {
        "guide": str(run_dir / "build_guide"),
        "work": str(folder),
        "not_written": {one.section: list(one.why) for one in made.failed},
    }
    if writer is not None:
        said["calls"] = len(writer.made)
        said["tokens"] = writer.cost.tokens.value
        said["cost_usd"] = writer.cost.cost.value
    print(json.dumps(said, sort_keys=True))
