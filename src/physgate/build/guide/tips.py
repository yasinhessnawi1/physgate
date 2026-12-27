"""One short tip beside a step: from the fixed list here, and only where the guide shows it holds.

A tip is common workshop knowledge for a reader who is no engineer. No AI words one or picks one.
Each has a condition on what the guide holds of the step: which parts it brings, their kind, size
and length, and the program's own lines, each of which stands for one action or one kind of joint.
The writer takes the tips from here, and the checker works them out again and compares them.

What keeps a tip from doing harm:

- a step that stops has none, nor has one that a check after the run found something about: what is
  usual for such a joint may be wrong for that one;
- a step has one at most, and a guide has each once: the first of the list whose condition holds
  and that no step before had;
- none speaks of anything electric, gives a figure, tells the reader to go on, or takes the place
  of a line that stops, waits or warns.

Each source is a public page that gives the same advice, read in December 2026.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass

from physgate.build.guide.hazards import READ_THE_GLUE
from physgate.build.guide.said import in_sentence, the
from physgate.build.guide.schema import TIPS_WORDING, AssemblyStep, Guide, Part, Tip, WrittenByCode
from physgate.build.guide.stops import drawing_of

#: How the lines of one joint begin: with what is taken, and what it fastens to what.
_TAKE = re.compile(r"Take .+\. (?:It fastens|They fasten) (?P<what>.+) to (?P<onto>.+)\.")
#: The lines that say how a joint is made, each of one kind of joint and of no other.
_NUT = "Turn a nut onto each screw with your fingers."
_SPANNER = re.compile(r"Hold the nut with the \S+ mm spanner, and turn the screw with .+")
_IN_METAL = (
    "Start each screw with your fingers, so that it goes in straight. There is no nut: the thread "
    "is in the metal behind."
)
_IN_PLASTIC = "Start each screw straight. There is no nut: the screw turns into the plastic."
#: The lines for the set screws a part is bought with, which sit in it already.
_OWN_SET_SCREWS = re.compile(r"Find the small set screw in the side of .+")
#: Said where a screw is stiff from the start: a patch on it keeps it from working loose. Of a set
#: screw it says nothing that a tip here speaks of.
_STIFF = re.compile(r"As you do the next line, feel how hard each screw turns .+")
_TURNED_BACK = re.compile(r"Turn each nut back .+")
_STRETCH = re.compile(r"Stretch .+ round .+\. Begin on one side\.")
_BACKING = re.compile(r"Peel off the backing of the tape\.|.+ Peel off the backing first, if .+")
_KEY = re.compile(r"Hex key \S+ mm")
#: A thread as a run writes it, also with the length right behind it: "M3", "M3x16".
_THREAD = re.compile(r"\bM(\d+(?:\.\d+)?)(?![\d.])")
#: The widest thread of a screw that is small, in mm.
_SMALL = 3.0
#: What has a thread of its own in metal, for a screw to turn into.
_THREADED = frozenset({"gearmotor_25d", "hex_standoff", "shaft_collar"})
#: What the program calls the lock nuts it knows by their part number. One without a number is said
#: to be a lock nut by an AI alone, and has its sizes behind its name.
_LOCK_NUTS = frozenset({"Lock nut M3"})


@dataclass(frozen=True)
class _Joint:
    """The lines of one joint: what is fastened to what, and how."""

    what: str
    onto: str
    lines: tuple[str, ...]


@dataclass(frozen=True)
class Shown:
    """What a guide holds of one step that a condition may ask for."""

    step: AssemblyStep
    #: The kinds of part the step brings in their places, each with how many.
    brings: tuple[tuple[Part, int], ...]
    joints: tuple[_Joint, ...]
    #: All kinds of part of the guide, for the names in a line.
    parts: tuple[Part, ...]

    def says(self, line: str | re.Pattern[str]) -> bool:
        """Whether a line of the step is ``line``, whole."""
        return any(_is(one, line) for one in self.step.text)

    def screws(self) -> tuple[tuple[Part, int], ...]:
        """The screws the step brings."""
        return tuple(one for one in self.brings if drawing_of(one[0]).startswith("screw_"))


def _is(said: str, line: str | re.Pattern[str]) -> bool:
    return said == line if isinstance(line, str) else line.fullmatch(said) is not None


def _joints(text: tuple[str, ...]) -> tuple[_Joint, ...]:
    """The joints a step tells of: each from its own first line to that of the next."""
    begins = [(at, found) for at, one in enumerate(text) if (found := _TAKE.fullmatch(one))]
    ends = [at for at, _ in begins[1:]] + [len(text)]
    return tuple(
        _Joint(found["what"], found["onto"], text[at + 1 : end])
        for (at, found), end in zip(begins, ends, strict=False)
    )


def _named(line: str, part: Part) -> bool:
    """Whether ``line`` names ``part``, one of it or several."""
    names = in_sentence(part), the([(part, 2)]).removeprefix("the 2 ").removeprefix("the ")
    return any(re.search(rf"(?<!\w){re.escape(one)}(?!\w)", line) for one in names)


def _made(shown: Shown, line: str | re.Pattern[str]) -> bool:
    """Whether a joint of the step is made as ``line`` says."""
    return any(_is(said, line) for joint in shown.joints for said in joint.lines)


def _all_made(shown: Shown, line: str) -> bool:
    """Whether every joint of the step is made as ``line`` says, and it turns no other screw.

    A tip about "a screw" is read for each screw of the step. One that cuts into plastic is stiff
    from its first turn when all is well, and one that sits in its part already is not to come out.
    """
    return (
        bool(shown.joints)
        and all(line in joint.lines for joint in shown.joints)
        and not shown.says(_OWN_SET_SCREWS)
    )


def _thread(part: Part) -> str | None:
    """The one thread a part's name gives; none where it gives none, or two."""
    found = set(_THREAD.findall(part.name))
    return found.pop() if len(found) == 1 else None


def _one_thing(said: str) -> bool:
    """Whether a line names one single part there."""
    return re.match(r"the (?!\d+ )", said) is not None and re.search(r" and |,| of them", said) is (
        None
    )


# -- the conditions ------------------------------------------------------------------------------


def _into_standoffs(shown: Shown) -> bool:
    """A screw turns into the thread of a standoff, and of nothing else that has one."""
    threaded = [one for one in shown.parts if drawing_of(one) in _THREADED]
    return any(
        _IN_METAL in joint.lines
        and {drawing_of(one) for one in threaded if _named(joint.onto, one)} == {"hex_standoff"}
        for joint in shown.joints
    )


def _two_lengths(shown: Shown) -> bool:
    """The step brings screws of one kind and thread, and of more than one length."""
    lengths: dict[tuple[str, str], set[float]] = {}
    for part, _ in shown.screws():
        thread = _thread(part)
        if thread is not None and part.drawn is not None and "length" in part.drawn.sizes:
            kind = drawing_of(part), thread
            lengths.setdefault(kind, set()).add(part.drawn.sizes["length"].value)
    return any(len(one) > 1 for one in lengths.values())


def _several_between_two(shown: Shown) -> bool:
    """The step makes one joint, of several screws, between one part and one other."""
    loose = _made(shown, _TURNED_BACK)
    if len(shown.joints) != 1 or loose or shown.says(_OWN_SET_SCREWS):
        return False
    (joint,) = shown.joints
    return (
        _one_thing(joint.what)
        and _one_thing(joint.onto)
        and sum(n for _, n in shown.screws()) > 1
        and not any(drawing_of(one) == "screw_set" for one, _ in shown.screws())
    )


def _nuts(shown: Shown, kind: str) -> tuple[Part, ...]:
    """The nuts that are turned onto screws; none where the step brings one of another kind."""
    nuts = tuple(one for one, _ in shown.brings if drawing_of(one).endswith("nut"))
    alike = all(drawing_of(one) == kind for one in nuts)
    return nuts if alike and _made(shown, _NUT) else ()


def _known_lock_nut(shown: Shown) -> bool:
    """Lock nuts are turned onto screws, each known by its part number.

    A plain nut that turns easily and then gets stiff has a fault, so an AI's word for what a nut
    is does not do here.
    """
    nuts = _nuts(shown, "lock_nut")
    return bool(nuts) and all(one.name in _LOCK_NUTS for one in nuts)


def _plain_nut(shown: Shown) -> bool:
    """Plain nuts are turned onto screws that are not stiff by themselves.

    Where a nut is turned back in the end, the lines do not say whether its screw is.
    """
    return bool(_nuts(shown, "nut")) and not shown.says(_STIFF) and not shown.says(_TURNED_BACK)


def _printed_with_a_hole(shown: Shown) -> bool:
    """The step brings a printed part that a screw goes through or into."""
    printed = [one for one, _ in shown.brings if one.role == "printed"]
    return any(
        _named(f"{joint.what} and {joint.onto}", one) for one in printed for joint in shown.joints
    )


def _small_screws(shown: Shown) -> bool:
    """The step brings several screws, and each has a thread of M3 or less."""
    screws = shown.screws()
    threads = [_thread(part) for part, _ in screws]
    return sum(n for _, n in screws) > 1 and all(
        one is not None and float(one) <= _SMALL for one in threads
    )


@dataclass(frozen=True)
class Listed:
    """A tip of the list: its words, when it holds, and the page that gives the same advice."""

    id: str
    text: str
    holds: Callable[[Shown], bool]
    source: str


_SCREWS = "https://www.ifixit.com/Guide/Screwdriver+Best+Practices/25630"
_KEEPING = (
    "https://www.ifixit.com/News/the-10-things-likely-to-go-wrong-when-fixing-a-phone-or-laptop"
)
#: Every tip there is. The first ones hold for few steps and the last ones for many.
TIPS: tuple[Listed, ...] = (
    Listed(
        "standoff_still",
        "Keep the standoff still with your other hand as you turn the screw: it may turn along.",
        _into_standoffs,
        "https://mitll-racecar-mn.readthedocs.io/en/latest/gettingStarted/buildGuide/step6.html",
    ),
    Listed(
        "two_lengths",
        "Not all screws of this step are of one length: lay them side by side first, and you see "
        "which is which.",
        _two_lengths,
        _KEEPING,
    ),
    Listed(
        "ring_held",
        "Hold the rubber with your other hand where you began, so that it does not come off again "
        "there.",
        lambda shown: shown.says(_STRETCH),
        "https://www.roadbikerider.com/get-bike-tire-on-rim/",
    ),
    Listed(
        "ring_twisted",
        "Look along the rubber once it is in its place: it should not be twisted anywhere.",
        lambda shown: shown.says(_STRETCH),
        "https://o-ring.info/en/o-ring/technical%20handbook/15%20-%20eriks%20nv%20-%20o-ring%20"
        "technical%20handbook%20-%20o-ring%20assembling%20conditions.pdf",
    ),
    Listed(
        "glue_dry_run",
        "Hold the parts together once without glue first, to see how they go.",
        lambda shown: shown.says(READ_THE_GLUE),
        "https://www.popularwoodworking.com/projects/aw-extra-1313-12-techniques-for-successful-"
        "gluing",
    ),
    Listed(
        "tape_clean",
        "See that the place is clean and dry before the tape goes on: tape holds badly on dust.",
        lambda shown: shown.says(_BACKING),
        "https://www.strouse.com/blog/3m-vhb-tape-application-guide",
    ),
    Listed(
        "lock_nut_stiff",
        "A lock nut may turn easily at first and then get stiff: it is made to grip the screw.",
        _known_lock_nut,
        "https://engineerfix.com/which-way-do-nylon-lock-nuts-go-on/",
    ),
    Listed(
        "nut_crooked",
        "If a nut is stiff from its first turn, take it off and start it again: it may sit "
        "crooked.",
        _plain_nut,
        _SCREWS,
    ),
    Listed(
        "screw_backwards",
        "Turn each screw backwards first until you feel it sink a little, and then forwards: so it "
        "finds the start of the thread.",
        lambda shown: _all_made(shown, _IN_METAL),
        _SCREWS,
    ),
    Listed(
        "screw_crooked",
        "If a screw is stiff from its first turn, take it out and start it again: it may sit "
        "crooked.",
        lambda shown: _all_made(shown, _IN_METAL) and not shown.says(_STIFF),
        _SCREWS,
    ),
    Listed(
        "plastic_again",
        "If a screw has to go in a second time, turn it backwards first until it drops into the "
        "thread it made before.",
        lambda shown: _all_made(shown, _IN_PLASTIC),
        "https://www.irrelevant-tech.com/?p=580",
    ),
    Listed(
        "all_screws_first",
        "Put in all the screws loosely before you tighten the first one: so the holes still find "
        "each other.",
        _several_between_two,
        "https://www.airtasker.com/au/blog/ikea-furniture-assembly-tips/",
    ),
    Listed(
        "printed_strings",
        "Look into the holes of what is printed first, and pull out any loose strings of plastic.",
        _printed_with_a_hole,
        "https://build.openflexure.org/openflexure-microscope/master/plastic_stringing.html",
    ),
    Listed(
        "spanner_flat",
        "Hold the spanner flat on the nut and not tilted, so that it does not slip off.",
        lambda shown: _made(shown, _SPANNER),
        "https://ccohs.ca/oshanswers/safety_haz/hand_tools/wrenches.html",
    ),
    Listed(
        "key_all_in",
        "Push the hex key all the way into the screw before you turn it.",
        lambda shown: any(_KEY.fullmatch(one) for one in shown.step.tools),
        "https://engineerfix.com/how-to-use-an-allen-wrench-properly/",
    ),
    Listed(
        "small_dish",
        "Keep the small screws in a little dish until you need them: they roll away easily.",
        _small_screws,
        _KEEPING,
    ),
)
_BY_CODE = WrittenByCode(kind="written_after_the_run_by_code")


# -- the writer and the checker ------------------------------------------------------------------


def _shown(guide: Guide, step: AssemblyStep) -> Shown:
    kinds = {one.id: one.part for one in guide.instances}
    here = Counter(
        kinds[name] for move in step.arrivals for name in move.instances if name in kinds
    )
    brings = tuple((one, here[one.id]) for one in guide.parts if here[one.id])
    return Shown(step, brings, _joints(step.text), guide.parts)


def wanted(guide: Guide) -> tuple[Tip | None, ...]:
    """The tip of each step of the assembly, or none, by what ``guide`` holds of it."""
    found_in = {one.step for one in guide.found_after}
    had: set[str] = set()
    tips: list[Tip | None] = []
    for step in guide.assembly:
        tip = None
        if not step.stops and step.id not in found_in:
            shown = _shown(guide, step)
            tip = next((one for one in TIPS if one.id not in had and one.holds(shown)), None)
        if tip is not None:
            had.add(tip.id)
        tips.append(None if tip is None else Tip(source=_BY_CODE, id=tip.id, text=tip.text))
    return tuple(tips)


def with_tips(guide: Guide) -> Guide:
    """``guide`` with the tips of its steps, and the wording that has them.

    Last of all: whether a step stops, and what it says, has to be settled before.
    """
    steps = tuple(
        step.model_copy(update={"tip": tip})
        for step, tip in zip(guide.assembly, wanted(guide), strict=True)
    )
    return guide.model_copy(update={"wording": TIPS_WORDING, "assembly": steps})


def faults(guide: Guide) -> list[str]:
    """Where a guide has another tip than its own steps ask for, or lacks one."""
    if guide.wording != TIPS_WORDING:
        return [
            f"the step {one.id} has a tip, and the wording of this guide has none"
            for one in guide.assembly
            if one.tip is not None
        ]
    return [
        f"the step {step.id} has a tip that the list does not give it"
        if tip is None
        else f"the step {step.id} lacks its tip, word for word: {tip.text}"
        for step, tip in zip(guide.assembly, wanted(guide), strict=True)
        if step.tip != tip
    ]
