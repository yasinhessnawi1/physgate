"""One attempt at a guide, from the run's files to the bytes of its folder.

The order is fixed: read the run, ask where the parts' places are recorded, draft everything code
can say, ask for the steps, the wiring's words and the rest, and hold the whole to the checker the
page itself uses. What a section's answers did not pass for is left out and said, and what did
pass is shown. A run that did not finish gets its parts and its wiring, no steps, and at most one
call. A design with a voltage that can kill gets no steps, no wiring and no program.

Nothing is written here. The caller places what comes back (:mod:`.folder_in`), so a guide is
there whole or not at all.
"""

from __future__ import annotations

import hashlib
import io
import re
import zipfile
from collections.abc import Callable, Mapping
from dataclasses import dataclass

from physgate.build.guide.folder import GUIDE_FILE, load
from physgate.build.guide.progress import Failed, Stage
from physgate.build.guide.schema import Bytes, Guide, Listed, Missing
from physgate.build.guide.warnings import dangerous, warned
from physgate.build.guide.writer import prompts
from physgate.build.guide.writer.call import Section, Writer, Written
from physgate.build.guide.writer.collect import collect
from physgate.build.guide.writer.draft import Draft, draft, without_steps
from physgate.build.guide.writer.places import resolve
from physgate.build.guide.writer.references import References
from physgate.build.guide.writer.said import Sources
from physgate.build.guide.writer.sections import (
    Assembly,
    Building,
    Connecting,
    Placing,
    Telling,
    Texts,
    Wiring,
    schema_of,
    with_texts,
    with_wiring,
)
from physgate.build.guide.writer.work import Work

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
    "canary_seen": "The guide was stopped: a text showed material that no guide may hold.",
}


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


class StoppedError(Exception):
    """The guide was ended by what no other section can go on after."""


Tell = Callable[[Stage], None]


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


@dataclass
class _Attempt:
    work: Work
    log: bytes
    writer: Writer | None
    tell: Tell

    def __post_init__(self) -> None:
        self.sources = Sources(self.work)
        self.failed: list[Failed] = []

    def ask(self, section: Section) -> Written:
        """One section's answer.

        Raises:
            StoppedError: the account's usage limit was reached, or a text showed a canary.
        """
        if self.writer is None:
            return Written(None, ("No AI was asked: the command was given no credential.",), None)
        written = self.writer.write(section)
        if written.stopped_on in ("usage_limit", "canary_seen"):
            raise StoppedError(written.stopped_on)
        if written.stopped_on is not None:
            why = (STOPPED[written.stopped_on], *written.refusals)
            return Written(None, why, written.stopped_on)
        return written

    def missing(self, section: str, why: tuple[str, ...]) -> None:
        said = tuple(one[:1200] for one in why[:20]) or ("No answer for it passed the rules.",)
        self.failed.append(Failed.model_validate({"section": section, "why": said}))

    def made(self) -> Made:
        self.tell("reading")
        collected = collect(self.work, self.log)
        self.sources = Sources(self.work)
        first = draft(self.work, collected, resolve(self.work, collected, References()))
        if collected.status.state == "unfinished":
            guide = without_steps(first.guide)
            if guide.wiring:
                guide = self.worded(guide, first.files, tries=1)
            return self.checked(guide, first.files)
        if dangerous(first.guide):
            guide = self.told(without_steps(first.guide), None)
            return self.checked(guide, first.files)
        self.tell("places")
        placing = Placing(self.work, collected)
        asked = self.ask(
            Section(
                name="places",
                prompt=prompts.places(self.work, collected, self.sources),
                schema=schema_of(References),
                judge=placing.judge,
            )
        )
        if placing.best is None or not placing.best.instances:
            why = asked.refusals or ("The run's files give no part a place.",)
            self.missing("assembly", why)
            guide, files = without_steps(first.guide), first.files
        else:
            # Where no answer held whole, the best one stands: what it could not place is listed.
            held = draft(self.work, collected, placing.best)
            guide, files = self.assembled(held, Building(held, placing.best, self.sources))
        if guide.wiring:
            guide = self.worded(guide, files)
        program = program_of(self.work)
        guide = self.told(guide, program)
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

    def assembled(self, held: Draft, building: Building) -> tuple[Guide, Mapping[str, bytes]]:
        """The draft with its steps, or without any."""
        self.tell("assembly")
        asked = self.ask(
            Section(
                name="assembly",
                prompt=prompts.assembly(self.work, held.guide, building.resolved, self.sources),
                schema=schema_of(Assembly),
                judge=building.judge,
            )
        )
        if asked.answer is None or building.guide is None:
            self.missing("assembly", asked.refusals)
            return without_steps(held.guide), held.files
        return building.guide, held.files

    def worded(self, guide: Guide, files: Mapping[str, bytes], tries: int | None = None) -> Guide:
        """``guide`` with the words of its wiring, or without."""
        self.tell("wiring")
        judge = Connecting(guide, self.sources)
        asked = self.ask(
            Section(
                name="wiring",
                prompt=prompts.wiring(self.work, guide, self.sources),
                schema=schema_of(Wiring),
                judge=judge.judge,
                tries=tries,
            )
        )
        if asked.answer is None or judge.written is None:
            self.missing("wiring", asked.refusals)
            return guide
        return with_wiring(guide, judge.written)

    def told(self, guide: Guide, program: bytes | None) -> Guide:
        """``guide`` with the rest of its words, or without."""
        self.tell("texts")
        judge = Telling(
            guide=guide,
            sources=self.sources,
            programmed=program is not None,
            dangerous=bool(dangerous(guide)),
        )
        asked = self.ask(
            Section(
                name="texts",
                prompt=prompts.texts(
                    self.work, guide, self.sources, programmed=program is not None
                ),
                schema=schema_of(Texts),
                judge=judge.judge,
            )
        )
        if asked.answer is None or judge.written is None:
            self.missing("texts", asked.refusals)
            return guide
        return with_texts(guide, judge.written, None if program is None else PROGRAM)

    def checked(self, guide: Guide, files: Mapping[str, bytes]) -> Made:
        """The guide's folder, once the page's own reader passes it."""
        self.tell("checking")
        missing = tuple(
            Missing(section=one.section, why=one.why)
            for one in self.failed
            if one.section != "guide"
        )
        guide = warned(guide.model_copy(update={"missing": missing}))
        used = {one.file for one in guide.files}
        held = {name: data for name, data in files.items() if name in used}
        held[GUIDE_FILE] = (guide.model_dump_json(by_alias=True, indent=1) + "\n").encode("utf-8")
        loaded = load(
            lambda name, most: _capped(held.get(name), most), self.work.names.__contains__
        )
        if loaded is None or loaded.guide is None:
            raise GuideRefusedError(() if loaded is None else loaded.checked.reasons)
        return Made(held, guide, tuple(self.failed))


def _capped(data: bytes | None, most: int) -> bytes | None:
    return None if data is None or len(data) > most else data


def attempt(work: Work, log: bytes, writer: Writer | None, tell: Tell) -> Made:
    """Write one guide of the run whose work and log these are. ``tell`` hears each stage.

    Raises:
        StoppedError: the usage limit was reached, or a text showed a canary.
        GuideRefusedError: what was made does not pass the rules the page is held to.
    """
    return _Attempt(work, log, writer, tell).made()
