"""R-ROLE-01's conditions defect (R3): the bounds of D over every pass or fail of its trials.

A trial that ran under conditions other than the criteria state leaves the verdict as computed.
Beside it are printed the deviation, the affected trials, and the minimum and maximum of ``D``
and the set of Q1 readings over every pass or fail assignment of those trials (``2**j`` for
``j`` trials) under the registered seed. This script prints that, from one cell's launch ledger
and the file ``physgate baseline gather`` wrote for it. It reads records after the cell ends, so
it is not in the run's checkout (R8).

Each deviation is fixed in ``WINDOWS`` or ``ACTS`` before its cell's report is written, so the
affected set follows from the ledger by this rule alone:

1. The places are the ledger's ``assembled`` lines (a later line for a place replaces an
   earlier one). Every place of the cell must be assembled, or nothing is printed. A cell with
   an ablation arm, or one whose arm was dropped, is not handled here and is refused.
2. A ``call`` line of the harness or the raw arm (``what`` ``harness``, ``raw`` or
   ``raw_once_more``, with a place) is written only once the call returns, so a call that was
   cut off leaves no line and the place's call is made again later. A call is therefore taken
   to span from the end of the trial call written before it (or from its own start, where that
   is earlier) to its own ``end``; the first trial call of the ledger has no beginning. So the
   time between two calls, a wait included, counts with the later one. A call is beside a
   window when it begins before the window ends and ends after the window begins (a call that
   ends exactly when the window begins is not beside it).
   - A harness call beside a window: the harness trial at its place is affected.
   - A raw call at a place of zero or more beside a window: the raw trial at its place.
   - The deferred raw round (a negative place) beside a window: the raw trial of every place
     whose assembled line pairs its raw trial at the cell's end.
3. Each act of a person on one trial (``ACTS``) of the cell's suite: the harness trial at its
   place, whatever the ledger's times say. The raw trial there is not affected by it.
4. Each ``conditions_defect`` line of the launch (a run whose opening line names another repair
   budget, or does not read): the harness trial at its place, under the name ``budget``.
5. The affected set is the union, each trial once, by place and then the harness before the
   raw arm, each with the names of the deviations that put it there.

A place is a (task, trial) pair of the registered order: the cell's (id digest, trial) pairs
sorted and shuffled once by ``random.Random("1124:order:<suite>")``. Every place is held to its
trial sheet (its index, trial and suite) or nothing is printed.

The last line says which trials were excluded and run once more (criteria section 4). The round's
ledger holds the ``excluded`` lines and is not read here; the launch's ledger holds none. A
harness trial is read from its sheet, which names the draw it replaced (``rerun_of``, null where
there is none): the exclusion's field is printed, never its reason or the draw. A raw trial is
read from the launch's ``raw_once_more`` calls, which hold no field and, for the deferred round,
not which of its trials it was.

``D`` is the mean over the tasks of the harness's pass rate minus the raw arm's, its interval
the per-role report's (task-cluster bootstrap, seed 20261124, 10,000 draws, label
``paired:<suite>:harness-raw``, the tasks in the order of their id digests). An outcome other
than ``pass`` is not a pass; a counted record that is neither ``pass`` nor ``fail`` is named by its
place and arm on a line of its own. For the held-out suite each interval is read as Q1 is: an end
printed ``+0.0`` or ``-0.0`` is 0; supported where the lower end is above 0, contradicted where
the upper end is below 0, not resolved otherwise. The held-out figures print only once the time
rule's second application is committed (``--fills`` with its ``rule_two`` set as the launch
writes it: its two measures and the hours left as numbers, and one of the plans it names).

A cell the launch could not gather has no verdict and is refused, before its gathered records are
asked for. Each start of the launch gathers again, so the last try on the ledger decides: a
``no_verdict`` line stands until a later gathering that ended with exit 0 or a ``reported`` line.
One whose cause is ``out_exists`` is no refusal of the cell: the gatherer writes its file last, so
the records passed every check and were there already.

The cell is held to the design's denominator: ``--tasks`` tasks, each with ``--trials`` trials of
each arm. The output names no task, no digest of one, no brief and no run directory.

Usage: ``python conditions.py --ledger FILE --gathered FILE --suite control_held_out --tasks 8
--trials 3 --fills FILE``.
"""

from __future__ import annotations

import argparse
import itertools
import json
import math
import random
import statistics
import sys
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from physgate.evaluation.gaps.stats import cluster_bootstrap
from physgate.evaluation.per_role.report import ReportError, TrialRecord, parse_trials
from physgate.evaluation.tiers.task import id_digest

SEED = 20261124
DRAWS = 10_000
ORDER_SEED = 1124
ARMS = ("harness", "raw")
#: The suite whose figures wait for the time rule's second application.
HELD_OUT_SUITE = "control_held_out"
#: The ledger's calls of a trial of the harness or the raw arm.
TRIAL_CALLS = ("harness", "raw", "raw_once_more")
#: An end printed so is 0 (criteria §6.1, "How an end is read").
ZERO = ("+0.0", "-0.0")


@dataclass(frozen=True)
class Window:
    """One deviation: its name, when it began and ended (UTC), its cell's suite, what it was."""

    name: str
    start: str
    end: str
    suite: str
    what: str


@dataclass(frozen=True)
class Act:
    """One deviation that is a person's act on one trial: its name, suite, place, what it was."""

    name: str
    suite: str
    place: int
    what: str


#: Each deviation fixed here before its cell's report is written: when it began and ended (UTC),
#: the suite of the cell it lay beside, and what it was. A trial of either arm of that cell with a
#: call of the launch that intersects the window ran beside it; a cell of another suite has none.
WINDOWS = (
    Window(
        name="test_job_beside_the_cell",
        start="2026-12-11T20:48:18Z",
        end="2026-12-11T21:22:17Z",
        suite=HELD_OUT_SUITE,
        what=(
            "a test job ran on the laptop beside the held-out cell: a development agent in the "
            "owner's account ran pytest on single test files and a type check (the processes ran "
            "between 21:05:46Z and 21:22:12Z; the window is that agent's whole session)"
        ),
    ),
    Window(
        name="environment_sync_beside_the_cell",
        start="2026-12-11T21:44:49Z",
        end="2026-12-11T21:47:00Z",
        suite=HELD_OUT_SUITE,
        what=(
            "an environment sync was started on the laptop beside the held-out cell by an agent "
            "that was meant to run in a cloud venue and ran on the laptop instead; the sync "
            "began at 21:45:55Z and was stopped by 21:47:00Z (the window is that agent's whole "
            "life)"
        ),
    ),
    Window(
        name="other_test_jobs_beside_the_cell",
        start="2026-12-11T20:59:15Z",
        end="2026-12-11T21:50:15Z",
        suite=HELD_OUT_SUITE,
        what=(
            "test and build jobs of another project of the owner's ran on the laptop beside the "
            "held-out cell: 92 commands by that project's own record (test suites, type checks, "
            "scanners), the first issued at 20:59:15Z and the last killed at 21:50:15Z, taken "
            "as one span"
        ),
    ),
    Window(
        name="machine_down_during_the_cell",
        start="2026-12-11T23:14:54Z",
        end="2026-12-12T19:23:51Z",
        suite=HELD_OUT_SUITE,
        what=(
            "the laptop was overloaded, went down and the launch stopped with it: a passive "
            "sampler read load 7 at 23:14:54Z, 122 at 23:20:58Z and 324 at 23:27:11Z, then "
            "nothing; the machine came back at 00:32:28Z; test jobs of another project of the "
            "owner's ran from 00:55:08Z to 01:08:10Z by that project's own record; a start of "
            "the launch at 01:25:02Z was refused at the killed run; the launch started again at "
            "19:23:51Z, after the act `session_record_moved_by_the_owner`, and the window ends "
            "there"
        ),
    ),
    Window(
        name="another_projects_jobs_beside_the_cell",
        start="2026-12-11T21:18:53Z",
        end="2026-12-11T23:29:09Z",
        suite=HELD_OUT_SUITE,
        what=(
            "build and test jobs of a second other project of the owner's ran on the laptop "
            "beside the held-out cell, by that project's own record: single builds from "
            "21:18:53Z, and from 22:30Z many agents in parallel with compilers and headless "
            "browser tests, the last job begun at 23:29:09Z with no recorded end; taken as one "
            "span, since the record can miss jobs (the window `machine_down_during_the_cell` "
            "covers what follows)"
        ),
    ),
    Window(
        name="builds_after_the_restart",
        start="2026-12-12T19:24:04Z",
        end="2026-12-12T19:26:55Z",
        suite=HELD_OUT_SUITE,
        what=(
            "two builds and two test runs of the same project as in "
            "`another_projects_jobs_beside_the_cell` ran on the laptop just after the launch "
            "started again, by that project's own record"
        ),
    ),
)
#: Each act of a person on one trial, fixed here before its cell's report is written. It makes the
#: harness trial at its place affected whether or not a window does, and never the raw trial.
ACTS = (
    Act(
        name="session_record_moved_by_the_owner",
        suite=HELD_OUT_SUITE,
        place=3,
        what=(
            "the trial's run was killed as the machine went down, and its dead session had no "
            "record of its start, so the launch commit could not resume the run; the owner moved "
            "that session's process record out of the run after a scan of the session's stream "
            "found no held-out canary; the launch commit's rule excludes such a draw and runs the "
            "trial once more with the same seed (the last line says whether it did), and the "
            "counted record is then a fresh draw that R7's rule for a killed run would not have "
            "given"
        ),
    ),
)
#: What the launch writes as the time rule's second application.
RULE_TWO_KEYS = frozenset({"m_h", "m_r", "l_1", "plan"})
#: The plans the second application can set, as the launch names them.
RULE_TWO_PLANS = frozenset({"both", "both_one", "visible_one", "visible", "nothing"})
#: Ledger lines only a cell with an ablation arm has.
ARM_LINES = ("dropped", "skipped")
#: The gatherer's refusal where an earlier start's gathered records are there already.
GATHERED_ALREADY = "out_exists"
#: The fields of an exclusion a harness trial is run once more for, as the launch commit has them.
RERUN_FIELDS = frozenset(
    {"events", "run", "held_out_canaries", "leftover_read", "session", "stream", "score"}
)


class ConditionsError(Exception):
    """Nothing is printed, for the reason its slug names."""

    def __init__(self, slug: str, words: str) -> None:
        """Name the refusal's slug and its words."""
        super().__init__(words)
        self.slug = slug
        self.words = words


def points(value: float) -> str:
    """A fraction as the per-role report prints a difference."""
    return f"{100.0 * value:+.1f}"


def reading(low: float, high: float) -> str:
    """Q1's reading of an interval, each end read as it prints."""
    if points(low) not in ZERO and low > 0:
        return "supported"
    if points(high) not in ZERO and high < 0:
        return "contradicted"
    return "not resolved"


def _instant(text: object) -> datetime:
    """An aware instant, as the launch writes one; ``ValueError`` for anything else."""
    if not isinstance(text, str):
        msg = "not a time"
        raise ValueError(msg)
    moment = datetime.fromisoformat(text.replace("Z", "+00:00"))
    if moment.tzinfo is None or moment.utcoffset() is None:
        msg = "a time without its zone"
        raise ValueError(msg)
    return moment


def by_task(
    records: Sequence[TrialRecord], *, suite: str, tasks: int, trials: int
) -> dict[str, dict[str, list[TrialRecord]]]:
    """The records by task and arm, each trial once, held to the design's denominator."""
    cell: dict[str, dict[str, dict[int, TrialRecord]]] = {}
    for record in records:
        if record.suite != suite or record.arm not in ARMS or record.ablation is not None:
            raise ConditionsError("cell", "a record is not of the cell's two arms")
        slots = cell.setdefault(record.task, {arm: {} for arm in ARMS})[record.arm]
        if record.trial >= trials or record.trial in slots:
            raise ConditionsError("cell", "a trial is repeated or not registered")
        slots[record.trial] = record
    if len(cell) != tasks or any(len(arms[a]) != trials for arms in cell.values() for a in ARMS):
        raise ConditionsError("cell", "the cell is not whole: its denominator is the design's")
    return {
        task: {arm: [arms[arm][i] for i in range(trials)] for arm in ARMS}
        for task, arms in cell.items()
    }


def registered_places(tasks: Iterable[str], *, suite: str, trials: int) -> list[tuple[str, int]]:
    """Each place's (task, trial), as the round driver orders a cell with no ablation arm."""
    named = list(tasks)
    by_digest = {id_digest(task): task for task in named}
    if len(by_digest) != len(named):
        raise ConditionsError("cell", "two tasks share an id digest")
    pairs = sorted((digest, trial) for digest in by_digest for trial in range(trials))
    random.Random(f"{ORDER_SEED}:order:{suite}").shuffle(pairs)
    return [(by_digest[digest], trial) for digest, trial in pairs]


def _ledger(lines: Iterable[str]) -> list[dict[str, Any]]:
    read: list[dict[str, Any]] = []
    for number, text in enumerate(lines, start=1):
        if not text.strip():
            continue
        try:
            line: object = json.loads(text)
        except ValueError:
            raise ConditionsError("ledger", f"ledger line {number} is not JSON") from None
        if not isinstance(line, dict):
            raise ConditionsError("ledger", f"ledger line {number} is not an object")
        read.append(line)
    return read


def _place(line: Mapping[str, Any]) -> int:
    try:
        return int(line["place"])
    except (KeyError, TypeError, ValueError, OverflowError):
        raise ConditionsError("ledger", "a ledger line's place does not read") from None


def _hold_to_a_gathered_cell(ledger: Iterable[Mapping[str, Any]]) -> None:
    """Refuse a cell whose last gathering the launch wrote as no verdict, by its cause alone."""
    because: str | None = None
    for line in ledger:
        kind = line.get("kind")
        if kind == "no_verdict":
            cause = str(line.get("because"))
            because = None if cause == GATHERED_ALREADY else cause
        elif kind == "reported" or (
            kind == "call" and line.get("what") == "gather" and line.get("exit") == 0
        ):
            because = None
    if because is not None:
        raise ConditionsError("no_verdict", f"the cell has no verdict: not gathered ({because})")


def _read_sheet(path: str) -> object:
    loaded: object = json.loads(Path(path).read_bytes())
    return loaded


def _hold_to_sheet(
    place: int,
    trial: int,
    line: Mapping[str, Any],
    suite: str,
    read_sheet: Callable[[str], object],
) -> str | None:
    """The field the harness trial's first draw was excluded by; ``None`` if it ran once."""
    words = f"place {place}: its trial sheet does not hold the registered trial"
    try:
        sheet = read_sheet(str(line["sheet"]))
        if not isinstance(sheet, dict):
            raise ConditionsError("sheet", words)
        same = (
            int(sheet["index"]) == place
            and int(sheet["trial"]) == trial
            and sheet["suite"] == suite
        )
        replaced = sheet["rerun_of"]
        field = None if replaced is None else str(replaced["field"])
    except (OSError, KeyError, TypeError, ValueError, OverflowError):
        raise ConditionsError("sheet", f"place {place}: its trial sheet does not read") from None
    if not same:
        raise ConditionsError("sheet", words)
    if field is not None and field not in RERUN_FIELDS:
        raise ConditionsError("sheet", f"place {place}: its exclusion's field is not a known one")
    return field


def _mean(sample: Sequence[Sequence[float]]) -> float:
    return statistics.fmean(sample[0])


def conditions(
    ledger_lines: Iterable[str],
    gathered_lines: Iterable[str],
    *,
    suite: str,
    tasks: int,
    trials: int,
    read_sheet: Callable[[str], object] = _read_sheet,
) -> str:
    """The deviations, the affected trials and the bounds of D over them, as Markdown.

    Raises:
        ConditionsError: the launch wrote no verdict for the cell, the cell is not whole, the
            ledger does not read, the cell has an ablation arm, or a place's sheet does not hold
            its registered trial.
    """
    # The ledger first: a cell with no verdict has no gathered records to ask for.
    ledger = _ledger(ledger_lines)
    _hold_to_a_gathered_cell(ledger)
    try:
        records = parse_trials(gathered_lines)
    except ReportError as exc:
        raise ConditionsError("cell", str(exc)) from None
    cell = by_task(records, suite=suite, tasks=tasks, trials=trials)

    places: dict[int, dict[str, Any]] = {}
    for line in ledger:
        if line.get("kind") == "assembled":
            places[_place(line)] = line
    if any(line.get("arm") == "ablation" for line in places.values()) or any(
        line.get("kind") in ARM_LINES for line in ledger
    ):
        raise ConditionsError("ablation_place", "a cell with an ablation arm is not handled here")
    if sorted(places) != list(range(tasks * trials)):
        raise ConditionsError("ledger", "the ledger does not hold every place of the cell")
    at_cell_end = sorted(p for p, line in places.items() if line.get("raw_pair") == "at_cell_end")

    calls: list[tuple[str, int, datetime | None, datetime]] = []
    written_before: datetime | None = None
    first = True
    for line in ledger:
        if line.get("kind") != "call" or line.get("what") not in TRIAL_CALLS:
            continue
        if line.get("place") is None:
            continue
        place = _place(line)
        try:
            start, end = _instant(line.get("start")), _instant(line.get("end"))
        except ValueError:
            raise ConditionsError("ledger", "a call's start or end does not read") from None
        if line["what"] == "harness" and place < 0:
            raise ConditionsError("ledger", "a harness call names no place of the order")
        # The first trial call has no beginning; a later one begins where the one written
        # before it ended, or at its own start where that is earlier.
        begun: datetime | None = None
        if not first:
            begun = start if written_before is None else min(start, written_before)
        calls.append((str(line["what"]), place, begun, end))
        written_before, first = end, False

    affected: dict[tuple[int, str], list[str]] = {}

    def mark(place: int, arm: str, name: str) -> None:
        names = affected.setdefault((place, arm), [])
        if name not in names:
            names.append(name)

    windows = [window for window in WINDOWS if window.suite == suite]
    for window in windows:
        begins, ends = _instant(window.start), _instant(window.end)
        for what, place, began, ended in calls:
            if not ((began is None or began < ends) and ended > begins):
                continue
            if what == "harness":
                mark(place, "harness", window.name)
            elif place >= 0:
                mark(place, "raw", window.name)
            else:
                for paired in at_cell_end:
                    mark(paired, "raw", window.name)
    acts = [act for act in ACTS if act.suite == suite]
    for act in acts:
        mark(act.place, "harness", act.name)
    budgets: list[str] = []
    for line in ledger:
        if line.get("kind") == "conditions_defect":
            mark(_place(line), "harness", "budget")
            words = f"the run's opening line names budget {line.get('budget')}, not {line.get('b')}"
            if line.get("budget") is None:
                words = "the run's opening line does not read, so its budget is not known"
            if words not in budgets:
                budgets.append(words)

    order = registered_places(sorted(cell, key=id_digest), suite=suite, trials=trials)
    trials_affected = sorted(affected, key=lambda key: (key[0], ARMS.index(key[1])))
    raw_again = {place for what, place, _, _ in calls if what == "raw_once_more"}
    keys: list[tuple[str, str, int]] = []
    for place, arm in trials_affected:
        if not 0 <= place < len(order):
            raise ConditionsError("ledger", f"place {place} is not a place of the cell's order")
        task, trial = order[place]
        keys.append((task, arm, trial))
    again: list[str] = []
    for place, (_, trial) in enumerate(order):
        field = _hold_to_sheet(place, trial, places[place], suite, read_sheet)
        if field is not None:
            again.append(f"place {place} (harness; field `{field}`)")
        if place in raw_again:
            again.append(f"place {place} (raw; its field is not on the launch's ledger)")
    if any(place < 0 for place in raw_again):
        again.append("the deferred raw round's excluded trials (not named on the launch's ledger)")

    neither = [
        f"place {place} ({arm}; {cell[task][arm][trial].outcome})"
        for place, (task, trial) in enumerate(order)
        for arm in ARMS
        if cell[task][arm][trial].outcome not in ("pass", "fail")
    ]
    passed = {
        (task, arm, record.trial): record.outcome == "pass"
        for task, arms in cell.items()
        for arm, kept in arms.items()
        for record in kept
    }
    tasks_in_order = sorted(cell, key=id_digest)
    drawn: dict[tuple[float, ...], tuple[float, float]] = {}

    def figure(outcomes: Mapping[tuple[str, str, int], bool]) -> tuple[float, float, float]:
        def rate(task: str, arm: str) -> float:
            return sum(outcomes[(task, arm, i)] for i in range(trials)) / trials

        differences = tuple(rate(t, "harness") - rate(t, "raw") for t in tasks_in_order)
        if differences not in drawn:
            drawn[differences] = cluster_bootstrap(
                [differences],
                _mean,
                seed=SEED,
                label=f"paired:{suite}:harness-raw",
                draws=DRAWS,
            )
        low, high = drawn[differences]
        return statistics.fmean(differences), low, high

    d, low, high = figure(passed)
    lowest = highest = d
    readings: set[str] = set()
    for assignment in itertools.product((True, False), repeat=len(keys)):
        outcomes = dict(passed)
        outcomes.update(zip(keys, assignment, strict=True))
        d_of, low_of, high_of = figure(outcomes)
        lowest, highest = min(lowest, d_of), max(highest, d_of)
        readings.add(reading(low_of, high_of))

    held_out = suite == HELD_OUT_SUITE
    out = [f"# R-ROLE-01 conditions defect: {suite}", ""]
    out += [f"- Deviation `{w.name}`: {w.what} ({w.start} to {w.end} UTC)." for w in windows]
    out += [f"- Deviation `{a.name}`: {a.what} (place {a.place}, harness)." for a in acts]
    out += [f"- Deviation `budget`: {words}." for words in budgets]
    listed = ", ".join(
        f"place {place} ({arm}; {', '.join(affected[(place, arm)])})"
        for place, arm in trials_affected
    )
    out.append(f"- Affected trials (j = {len(keys)}): {listed or 'none'}.")
    computed = f"- As computed: D {points(d)} points [{points(low)}, {points(high)}]"
    out.append(computed + (f"; Q1: {reading(low, high)}." if held_out else "."))
    bound = (
        f"- Over the {2 ** len(keys)} pass or fail assignments of the affected trials: "
        f"D from {points(lowest)} to {points(highest)} points"
    )
    out.append(bound + (f"; Q1 readings: {', '.join(sorted(readings))}." if held_out else "."))
    if neither:
        said = "- Counted records that are neither pass nor fail, read as not a pass"
        out.append(f"{said}: {', '.join(neither)}.")
    once_more = (
        f"Excluded and run once more: {', '.join(again)}."
        if again
        else "No trial was excluded and run once more."
    )
    out.append(f"- The verdict stands as computed (R3). {once_more}")
    return "\n".join(out) + "\n"


def _no_constant(name: str) -> object:
    """``NaN`` and ``Infinity`` are not JSON: a fill that holds one is not read."""
    msg = f"{name} is not JSON"
    raise ValueError(msg)


def _rule_two_committed(fills: Path | None) -> bool:
    if fills is None:
        return False
    try:
        held = json.loads(fills.read_bytes(), parse_constant=_no_constant)
        rule: object = held.get("rule_two")
    except (OSError, ValueError, AttributeError):
        return False
    if not isinstance(rule, dict) or set(rule) != RULE_TWO_KEYS:
        return False
    plan = rule["plan"]
    return (
        isinstance(plan, str)
        and plan in RULE_TWO_PLANS
        and all(_is_a_number(rule[name]) for name in ("m_h", "m_r", "l_1"))
    )


def _is_a_number(value: object) -> bool:
    """A finite JSON number: never a boolean, a string or a null."""
    if isinstance(value, bool) or not isinstance(value, int | float):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:
        # An integer no float holds.
        return False


def _gathered_lines(path: Path) -> Iterator[str]:
    """The gathered records' lines, the file opened only once the first is asked for."""
    try:
        text = path.read_text()
    except (OSError, ValueError):
        raise ConditionsError("cell", "the gathered records do not read") from None
    yield from text.splitlines()


def _refuse(slug: str, words: str) -> int:
    print(json.dumps({"refused_because": slug, "error": words}, sort_keys=True))
    return 1


def main(argv: Sequence[str] | None = None) -> int:
    """The command line: the bounds, or one refusal line."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("--ledger", type=Path, required=True)
    parser.add_argument("--gathered", type=Path, required=True)
    parser.add_argument("--suite", required=True)
    parser.add_argument("--tasks", type=int, required=True)
    parser.add_argument("--trials", type=int, required=True)
    parser.add_argument("--fills", type=Path, help="the counted fill file, its rule_two set")
    args = parser.parse_args(argv)
    if args.suite == HELD_OUT_SUITE and not _rule_two_committed(args.fills):
        said = "the held-out cell's figures wait for the time rule's second application"
        return _refuse("rule_two_not_committed", said)
    try:
        ledger_lines = args.ledger.read_text().splitlines()
    except (OSError, ValueError):
        return _refuse("ledger", "the ledger does not read")
    try:
        text = conditions(
            ledger_lines,
            _gathered_lines(args.gathered),
            suite=args.suite,
            tasks=args.tasks,
            trials=args.trials,
        )
    except ConditionsError as exc:
        return _refuse(exc.slug, exc.words)
    sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
