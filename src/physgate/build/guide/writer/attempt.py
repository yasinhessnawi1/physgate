"""One attempt at a guide, from the run's files to the bytes of its folder.

The order is fixed: read the run, ask where the parts' places are recorded, draft everything code
can say, ask for the steps, ask what the robot is, put in the program's own words on the wiring,
the program and the tests (:mod:`.fixed`), and hold the whole to the checker the page itself uses.
Where no answer's actions hold, the steps say only which parts to put where; what cannot stand even
so is left out and said. A run that did not finish gets its parts and its wiring, no steps,
and no call. A design with a voltage that can kill gets no steps, no wiring and no program, and an
AI is asked only what it is.

What the page is told of a section that is left out is one of the fixed sentences here. The
reasons themselves quote the answers, and stay in the record of the calls.

Nothing is written here. The caller places what comes back (:mod:`.folder_in`), so a guide is
there whole or not at all.
"""

from __future__ import annotations

import hashlib
import io
import re
import zipfile
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from typing import Literal

from physgate.build.guide import aside, power
from physgate.build.guide.cutting import with_cells_out
from physgate.build.guide.folder import GUIDE_FILE, load
from physgate.build.guide.progress import Failed, Stage, cleaned
from physgate.build.guide.schema import Bytes, DoList, Guide, Listed, Missing
from physgate.build.guide.solids import Placed
from physgate.build.guide.source import PERSON_TITLE
from physgate.build.guide.warnings import dangerous, warned
from physgate.build.guide.writer import fixed, prompts
from physgate.build.guide.writer.call import LOGIN_REFUSED, NOT_BEGUN, Section, Writer, Written
from physgate.build.guide.writer.collect import collect
from physgate.build.guide.writer.draft import Draft, draft, without_steps
from physgate.build.guide.writer.fit_report import FitReport, of_this_run, with_findings
from physgate.build.guide.writer.joints import Held
from physgate.build.guide.writer.places import resolve
from physgate.build.guide.writer.references import References
from physgate.build.guide.writer.sections import (
    Building,
    Placing,
    Telling,
    schema_of,
)
from physgate.build.guide.writer.simulation_report import (
    SimulationReport,
    simulated_this_run,
    with_simulation,
)
from physgate.build.guide.writer.steps import Assembly
from physgate.build.guide.writer.work import Sources, Work
from physgate.orchestrator.exceptions import OrchestratorError

PROGRAM = "program/firmware.zip"
#: What of a program's folder is the program, and not the tools or the results round it.
_OF_THE_PROGRAM = re.compile(r"^(?:platformio\.ini|(?:src|include|lib)/.+)$")
_FIXED_TIME = (1980, 1, 1, 0, 0, 0)

#: What a bound that ended the guide is in plain words.
STOPPED: Mapping[str, str] = {
    "calls": "The guide used all the calls it may make.",
    "time": "The guide used all the time it may take.",
    "tokens": "The guide used all the tokens it may use.",
    "usage_limit": "The account's usage limit was reached.",
    "call_refused": "A call failed in a way that no other call would mend, so no more were made.",
    "canary_seen": "The guide was stopped: a text showed material that no guide may hold.",
}


#: What the page says of a section that is not there.
NOT_ASKED = "No AI was asked: the command was given no credential."
LEFT_OUT: Mapping[str, str] = {
    "assembly": "No order of the steps passed the rules, so this guide has no steps.",
    "places": "No answer led the program to the place of any part in the design's files, so this "
    "guide has no steps.",
    "texts": "No answer for it passed the rules.",
}
#: Why a call gave nothing to judge, by its cause. Never the service's own words: they may hold
#: what no page should show.
CALL_FAILED: Mapping[str, str] = {
    "declined": "the AI declined to answer.",
    "error_result": "the AI's service answered with an error.",
    "forged_tail": "its record held more than one call can give.",
    LOGIN_REFUSED: "the login was refused. The token may be wrong, or no longer valid.",
    "model_mismatch": "another AI answered than the one that was asked.",
    NOT_BEGUN: "the AI's program ended with an error before it asked anything.",
    "no_result": "it ended without an answer.",
    "no_structured_output": "its answer was not in the form that was asked for.",
    "schema_refused": "its answer was not in the form that was asked for.",
    "wall_clock": "it took longer than one call may take.",
}
NOT_PASSED = "The finished guide did not pass the rules of the page."


class GuideRefusedError(ValueError):
    """The finished guide does not pass the rules of the page: why, in words."""

    def __init__(self, reasons: tuple[str, ...]) -> None:
        """Keep the reasons beside the message."""
        super().__init__("; ".join(reasons)[:2000])
        self.reasons = reasons


@dataclass(frozen=True)
class Made:
    """A finished guide: its files by name, the guide among them, and what is missing in it."""

    files: Mapping[str, bytes]
    guide: Guide
    failed: tuple[Failed, ...]
    #: That a section is missing, or short, because its calls failed, and why; none where they did
    #: not.
    call_failed: str | None = None
    #: The program's own line on it, for the person at the command and for no page.
    said: str | None = None


class StoppedError(Exception):
    """The guide was ended by what no other section can go on after."""


#: What ends the whole guide wherever it is raised: a bound, a call, or the computer itself.
_ENDS = (StoppedError, OrchestratorError, OSError)


Tell = Callable[[Stage], None]
Judge = Callable[[object], tuple[str, ...]]


def _refusing(judge: Judge) -> Judge:
    """``judge`` as one that refuses the answer it fails on: the fault then costs one try."""

    def judged(answer: object) -> tuple[str, ...]:
        try:
            return judge(answer)
        except _ENDS:
            raise
        except Exception as exc:  # noqa: BLE001  # Any fault of a rule is a refusal, and is named.
            return (f"the program's rules failed on this answer ({type(exc).__name__})",)

    return judged


def _or_none[T](make: Callable[[], T | None]) -> T | None:
    """What ``make`` gives, or nothing where it fails: its section is then said to be missing."""
    try:
        return make()
    except _ENDS:
        raise
    except Exception:  # noqa: BLE001  # The same: a section ends as refused, never the writer.
        return None


def program_of(work: Work) -> bytes | None:
    """The run's program as one zip file of its own sources; none where it has no project."""
    projects = [
        name.removesuffix("platformio.ini")
        for name in work.names
        if name.startswith("modules/") and name.endswith("/platformio.ini")
    ]
    if len(projects) != 1:
        return None
    held = io.BytesIO()
    with zipfile.ZipFile(held, "w", zipfile.ZIP_DEFLATED) as packed:
        for name in work.names:
            if not name.startswith(projects[0]):
                continue
            inner = name.removeprefix(projects[0])
            if _OF_THE_PROGRAM.fullmatch(inner):
                packed.writestr(zipfile.ZipInfo(inner, _FIXED_TIME), work.read(name))
    return held.getvalue()


def sent_its_own_way(program: bytes) -> bool:
    """Whether the program's settings name how it is sent, so that the usual way may fail."""
    with zipfile.ZipFile(io.BytesIO(program)) as packed:
        settings = packed.read("platformio.ini").decode("utf-8", errors="replace")
    return re.search(r"(?m)^\s*upload_(?:protocol|command)\s*=", settings) is not None


def _look_first(guide: Guide, tests: DoList | None) -> DoList | None:
    """The stop before the tests; none where these stop themselves.

    Where no test is known, as in a design that shows no source, the stop is the whole page.
    """
    if tests is None:
        return power.look_first(guide) if guide.wiring and guide.assembly else None
    return None if any(one.stops for one in tests.steps) else power.look_first(guide)


def finished_by_code(
    guide: Guide,
    held: Held = Held(),  # noqa: B008 - frozen
    last: fixed.Last | None = None,
) -> Guide:
    """``guide`` with its tests, what to know first and what may go wrong, and the way on."""
    tests = power.tests(guide)
    battery = None if tests is None or last is None else fixed.battery_in(guide, tests, held, last)
    # What to know first depends on whether the tests end in power.
    guide = guide.model_copy(
        update={
            "tests": tuple(
                one for one in (_look_first(guide, tests), battery, tests) if one is not None
            )
        }
    )
    guide = guide.model_copy(
        update={
            "troubles": aside.troubles(guide),
            "notes": aside.notes(guide),
            "shopping": fixed.to_get(guide, held),
        }
    )
    if not guide.assembly or guide.assembly[-1].link is not None or guide.assembly[-1].stops:
        return guide
    # The page of the wiring comes next, also where a step before this one led there already.
    then: Literal["wire", "program", "test"] | None = (
        "wire" if guide.wiring else "program" if guide.program else "test" if guide.tests else None
    )
    end = guide.assembly[-1].model_copy(update={"link": then})
    return guide.model_copy(update={"assembly": (*guide.assembly[:-1], end)})


@dataclass
class _Attempt:
    work: Work
    log: bytes
    writer: Writer | None
    tell: Tell
    fit: FitReport | None
    simulation: SimulationReport | None = None

    def __post_init__(self) -> None:
        self.sources = Sources(self.work)
        self.failed: list[Failed] = []
        #: The sections that stand, by an answer before the one that was not to be had.
        self.short: list[Failed] = []
        self.call_failed: str | None = None
        self.said: str | None = None
        self.solids: dict[str, Placed] = {}
        self.held = Held()
        self.last: fixed.Last | None = None

    def ask(self, section: Section) -> Written:
        """One section's answer.

        Raises:
            StoppedError: the account's usage limit was reached, or a text showed a canary.
        """
        if self.writer is None:
            return Written(None, (NOT_ASKED,), None)
        written = self.writer.write(replace(section, judge=_refusing(section.judge)))
        if written.stopped_on in ("usage_limit", "canary_seen"):
            raise StoppedError(written.stopped_on)
        return written

    def missing(self, section: str, asked: Written, said: str) -> None:
        """Say that ``section`` is left out: in fixed words, whatever the answers held."""
        why = self.cause(asked) or [NOT_ASKED if self.writer is None else LEFT_OUT[said]]
        self.failed.append(Failed.model_validate({"section": section, "why": tuple(why)}))

    def stands(self, section: str, asked: Written) -> None:
        """Say why ``section`` had no more tries, where a part of an answer before it stands.

        The guide has the section, so its page misses nothing. Whoever asked for it has to know
        that a call failed all the same: it was never asked again what was wrong.
        """
        if asked.answer is None and (why := self.cause(asked)):
            self.short.append(Failed.model_validate({"section": section, "why": tuple(why)}))

    def cause(self, asked: Written) -> list[str]:
        """What ended the tries of a section but an answer that was refused, in fixed words."""
        why: list[str] = []
        if asked.call_failed is not None:
            # No answer was judged, so nothing is said of the design.
            self.call_failed = f"The call of the AI failed: {CALL_FAILED[asked.call_failed]}"
            self.said = asked.said
            why = [self.call_failed]
        if asked.stopped_on is not None:
            # It may never have been asked for, so nothing is said of an answer either.
            why = [STOPPED[asked.stopped_on], *why]
            if asked.stopped_on == "call_refused" and self.call_failed is not None:
                why = [self.call_failed, STOPPED[asked.stopped_on]]
        return why

    def made(self) -> Made:
        self.tell("reading")
        collected = collect(self.work, self.log)
        if self.fit is not None:
            of_this_run(self.fit, self.work, collected.made)
        if self.simulation is not None:
            simulated_this_run(self.simulation, self.work)
        first = draft(self.work, collected, resolve(self.work, collected, References()))
        if collected.status.state == "unfinished":
            guide = self.found(without_steps(first.guide))
            return self.checked(power.with_wiring(guide), first.files)
        if dangerous(first.guide):
            return self.checked(self.told(without_steps(first.guide)), first.files)
        self.tell("places")
        placing = Placing(self.work, collected)
        asked = self.ask(
            Section(
                name="places",
                prompt=prompts.places(self.work, collected, self.sources),
                schema=schema_of(References),
                judge=placing.judge,
                left_out=lambda: placing.left_out,
            )
        )
        if placing.best is None or not placing.best.instances:
            self.missing("assembly", asked, "places")
            guide, files = without_steps(first.guide), first.files
        else:
            # Where no answer held whole, the best one stands: what it could not place is listed.
            self.stands("assembly", asked)
            held = draft(self.work, collected, placing.best)
            guide, files = self.assembled(held, Building(held, placing.best, self.sources))
        # What the check found may stop a step, and every page after this asks which steps stop.
        guide = self.told(power.with_wiring(self.found(guide)))
        program = program_of(self.work)
        if program is not None:
            steps = power.program(guide, PROGRAM, own_way=sent_its_own_way(program))
            guide = guide.model_copy(update={"program": steps})
        guide = finished_by_code(guide, self.held, self.last)
        if program is not None and guide.program:
            files = {**files, PROGRAM: program}
            listed = Listed(
                file=PROGRAM,
                sha256=hashlib.sha256(program).hexdigest(),
                size=Bytes(value=len(program), unit="byte"),
                what="The robot's program, as the design has it",
            )
            guide = guide.model_copy(update={"files": (*guide.files, listed)})
        return self.checked(guide, files)

    def found(self, guide: Guide) -> Guide:
        """``guide`` with what a separate check and a simulation found, where there are any."""
        if self.fit is not None:
            guide = with_findings(guide, self.fit, self.solids)
        return guide if self.simulation is None else with_simulation(guide, self.simulation)

    def assembled(self, held: Draft, building: Building) -> tuple[Guide, Mapping[str, bytes]]:
        """The draft with its steps, or without any."""
        self.tell("assembly")
        asked = self.ask(
            Section(
                name="assembly",
                prompt=prompts.assembly(
                    self.work,
                    held.guide,
                    building.resolved,
                    self.sources,
                    building.held,
                    building.unasked,
                    building.unsaid,
                ),
                schema=schema_of(Assembly),
                judge=building.judge,
                left_out=lambda: building.left_out,
            )
        )
        guide = building.guide if asked.answer is not None else _or_none(building.plain)
        if guide is None:
            self.missing("assembly", asked, "assembly")
            return without_steps(held.guide), held.files
        self.stands("assembly", asked)
        self.solids = building.resolved.solids
        self.held = building.held
        self.last = building.last_of_all(guide)
        return guide, held.files

    def told(self, guide: Guide) -> Guide:
        """``guide`` with what an AI says the robot is, or without."""
        self.tell("texts")
        judge = Telling(guide=guide, sources=self.sources, dangerous=bool(dangerous(guide)))
        asked = self.ask(
            Section(
                name="texts",
                prompt=prompts.texts(self.work, guide, self.sources, dangerous=judge.dangerous),
                schema=schema_of(judge.form),
                judge=judge.judge,
                left_out=lambda: judge.left_out,
            )
        )
        told = judge.written if asked.answer is not None else _or_none(judge.plain)
        if told is None:
            self.missing("texts", asked, "texts")
            return guide
        self.stands("texts", asked)
        return told

    def checked(self, guide: Guide, files: Mapping[str, bytes]) -> Made:
        """The guide's folder, once the page's own reader passes it."""
        self.tell("checking")
        missing = tuple(
            Missing(section=one.section, why=one.why)
            for one in self.failed
            if one.section != "guide"
        )
        # What a check or a joint left open came to the points later, and is still behind the stop.
        points = sorted(guide.open_points, key=lambda one: one.title != PERSON_TITLE)
        guide = guide.model_copy(update={"missing": missing, "open_points": tuple(points)})
        guide = with_cells_out(warned(guide))
        # What the run's own files say may name a folder of the computer they were written on.
        guide = Guide.model_validate_json(cleaned(guide.model_dump_json(by_alias=True)))
        used = {one.file for one in guide.files}
        held = {name: data for name, data in files.items() if name in used}
        held[GUIDE_FILE] = (guide.model_dump_json(by_alias=True, indent=1) + "\n").encode("utf-8")
        loaded = load(
            lambda name, most: _capped(held.get(name), most), self.work.names.__contains__
        )
        if loaded is None or loaded.guide is None:
            raise GuideRefusedError(() if loaded is None else loaded.checked.reasons)
        failed = (*self.failed, *self.short)
        return Made(held, guide, failed, self.call_failed, self.said)


def _capped(data: bytes | None, most: int) -> bytes | None:
    return None if data is None or len(data) > most else data


def attempt(
    work: Work,
    log: bytes,
    writer: Writer | None,
    tell: Tell,
    fit: FitReport | None = None,
    simulation: SimulationReport | None = None,
) -> Made:
    """Write one guide of the run whose work and log these are. ``tell`` hears each stage.

    ``fit`` is what a separate check found of the design after the run, and
    ``simulation`` what a simulation of the robot did.

    Raises:
        ReportError: ``fit`` is of another design.
        SimulationError: ``simulation`` is.
        StoppedError: the usage limit was reached, or a text showed a canary.
        GuideRefusedError: what was made does not pass the rules the page is held to.
    """
    return _Attempt(work, log, writer, tell, fit, simulation).made()
