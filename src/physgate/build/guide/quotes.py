"""Which words of a design may stand in its guide as a quote.

A design's own notes hold what no record has: a hole to drill, a bore to ream, which way round a
pad goes. The writer's AI points at the lines, and the guide prints them as a quote. But a run's
files are data. Whoever wrote them may have been careless, or worse, and a beginner follows what a
page says. So the writer and the checker both ask here, and a quote is refused unless it is known
to be harmless:

- every word is one of the :mod:`~physgate.build.guide.vocabulary`, a number with its unit, or the
  name of a part this guide has. What was left out of it stands as "\u2026";
- it speaks of nothing electrical, unless a whole sentence only tells to take power away or to keep
  it away, or only says which way a board or a sensor faces. No motor runs in it;
- what turns a sentence round is in it whole: a bracket that is open, a "wrong" or an "instead"
  refuses it.

What stands before a line, and can turn it round, is read in the writer's notes. A refused quote is
not lost: the step says that the design has more to say, and where.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from physgate.build.guide.schema import LONGEST_QUOTE, SHORTEST_QUOTE, Part, WiringStep
from physgate.build.guide.stops import is_question, tells_of_power
from physgate.build.guide.vocabulary import WORKSHOP

#: What stands for a name that was cut out of a quote.
LEFT_OUT = "\u2026"
#: The signs beside plain letters and figures that a note on making something needs.
_SIGNS = frozenset(" .,;:!?'\"()[]%/+-=<>\u00b0\u00b1\u00d7\u00b7\u2013\u2014"
                   "\u2018\u2019\u201c\u201d\u2264\u2265\u00b2\u00b3\u2026")  # fmt: skip
#: The signs that another spelling of the letters would change, and that are plain all the same.
_KEPT = str.maketrans("", "", "\u00b2\u00b3\u2026")


# -- the names of the guide's own parts ------------------------------------------------------------


@dataclass(frozen=True)
class Names:
    """What the parts of a guide are called: those that a quote may name, and the electrical."""

    parts: frozenset[str] = frozenset()
    electrical: frozenset[str] = frozenset()


NO_NAMES = Names()
#: The most words a name has. A longer one is a sentence.
_LONGEST_NAME = 4
_ELECTRICAL_KINDS = frozenset(
    {"battery", "fuse", "lithium_battery", "mains", "polarised_capacitor", "supply"}
)
#: What hangs on wires too, and is handled at the bench as a body like any other.
_BODIES = re.compile(r"\b(?:gear)?motors?\b|\bcamera\b", re.IGNORECASE)


def names_of(parts: Iterable[Part], wiring: Iterable[WiringStep]) -> Names:
    """The names of ``parts``, each as its first words and as its id."""
    wired = {one for step in wiring for one in (step.left_part, step.right_part)}
    known: set[str] = set()
    electrical: set[str] = set()
    for part in parts:
        called = {
            " ".join(re.split(r"[,(]| with ", name.casefold(), maxsplit=1)[0].split())
            for name in (part.name, part.id.replace("_", " "))
        }
        kind = "none" if part.safety is None else part.safety.category
        live = kind in _ELECTRICAL_KINDS or (part.id in wired and not _BODIES.search(part.name))
        (electrical if live else known).update(one for one in called if one)
    return Names(parts=frozenset(known), electrical=frozenset(electrical))


def _phrases(names: Iterable[str]) -> re.Pattern[str] | None:
    held = sorted(names, key=lambda one: (-len(one), one))
    if not held:
        return None
    joined = "|".join(re.escape(one) for one in held)
    return re.compile(rf"(?<![\w-])(?:{joined})(?:s|'s)?(?![\w-])", re.IGNORECASE)


# -- what is electrical ----------------------------------------------------------------------------

#: Whatever carries, gives or switches power, and whatever is said of it.
_ELECTRICAL = re.compile(
    r"\b(?:batter\w*|cells?|pouch\w*|packs?|suppl(?:y|ies)|contacts?|terminals?|wir(?:e|es|ed|ing)"
    r"|cabl\w+|leads?|fus(?:e|es|ed)|switch\w*|power\w*|short\w*|plugs?|plugged|plugging|unplug\w*"
    r"|sockets?|outlets?|connect\w*|disconnect\w*|electr\w+|boards?|sensors?|breakouts?|chip"
    r"|resistors?|capacitors?|diodes?|imus?|usb|volt\w*|currents?|charg\w+|live|mains|jumper\w*"
    r"|accumulators?|akkus?|li-?pos?|nimhs?|xt\d+\w*|headers?|bt\d+|sw\d+|motor (?:drivers?"
    r"|carriers?|controllers?))\b",
    re.IGNORECASE,
)
#: Where the same words name a piece of the frame, a side, or how tight a nut is.
_OF_THE_BENCH = re.compile(
    r"\b(?:battery|electronics|sensor|motor|switch|camera|board|cable)[ -]"
    r"(?:decks?|trays?|brackets?|mounts?|shel(?:f|ves)|plates?)\b"
    r"|\bsensor's lens body\b|\bsensor to bracket\b"
    r"|\bshort(?:er|est)?[ -](?:legs?|sides?|edges?|ends?|screws?|arms?)\b"
    r"|(?<=leg )(?:down )?into the sockets?\b|\bhex sockets?\b|\bsocket heads?\b"
    r"|\bbutton[ -]heads?\b|\bcontact adhesives?\b|\bfinger contact\b|\bclosed-cell\b",
    re.IGNORECASE,
)
#: What gives power, by name, with no more before it than what tells which one it is.
_SOURCE = (
    r"(?:(?:the|its|all|any|every|each|both|aa|li-?po|nimh|usb|power|main|two|four|six) ){0,3}"
    r"(?:cells?|batter(?:y|ies)|(?:battery )?packs?|power(?: supply| cable| lead)?|usb(?: cable)?"
    r"|cable|charger|supply|mains|plug)"
)
_OUT_OF = r"(?: (?:out )?of (?:the|its) (?:robot|kit|chassis|frame|holders?|tray|box|deck))?"
#: A sentence that does no more than take power away, or keep it away, and may say until when.
_KEPT_OUT = re.compile(
    rf"(?:(?:first|then|now|always),? )?(?:"
    rf"(?:remove|disconnect|unplug|detach|(?:take|pull|lift|leave|keep) out) {_SOURCE}{_OUT_OF}"
    rf"|(?:take|pull|lift|leave|keep) {_SOURCE} (?:out|away|unplugged|disconnected){_OUT_OF}"
    rf"|(?:turn|switch) off {_SOURCE}|(?:turn|switch|keep|leave) {_SOURCE} off"
    rf"|{_SOURCE} (?:is|are|must be|stays?) (?:out|removed|unplugged|disconnected|off){_OUT_OF}"
    r")(?P<until>,? (?:before|until|while|when) [^;:]+)?[.!]?",
    re.IGNORECASE,
)
#: A sentence that does no more than say which way a board or a sensor faces.
_FACING_WORDS = (
    "a an all and are as at back be board boards body both breakout camera chip down end ends "
    "face faces facing flat forward forwards front has imu in inward inwards is it its left "
    "lens lie lies must of on out outward outwards rear right round same sensor sensors side "
    "sides sit sits stand stands straight the their to top toward towards up upward upwards "
    "upright way with"
)
_FACING = frozenset(_FACING_WORDS.split())
_FACES = re.compile(r"\b(?:face|faces|facing|forwards?|upwards?|up|down|toward|towards)\b")


# -- what a sentence of known words may still say --------------------------------------------------

_BY_HAND = re.compile(r"\bby (?:hand|finger)\b|\bfinger[ -](?:tight|contact)\b", re.IGNORECASE)
_TURNS_ROUND = re.compile(r"n['\u2019]t\b|\bcannot\b|\bwrong\b|\binstead\b", re.IGNORECASE)
_FORBIDS = re.compile(r"\W*(?:never|do not)\b", re.IGNORECASE)
_CUT = (
    r"(?:bor(?:e|ed|ing) out|chamfer(?:ed)?|counter-?bor(?:e|ed)|countersinks?|countersunk"
    r"|cut(?:s|ting)?|deburr(?:ed)?|drill(?:s|ed|ing)?|enlarge[ds]?|enlarging|filed|filing"
    r"|grind\w*|ground|hacksaws?|knife|mill(?:s|ed|ing)?|ream(?:s|ed|ing)?|sand(?:s|ed|ing)?"
    r"|saw(?:s|n|ed|ing)?|shorten(?:s|ed|ing)?|snip(?:s|ped|ping)?|tapped|tapping"
    r"|trim(?:s|med|ming)?|widen(?:s|ed|ing)?)"
)
#: Each kind of words that no quote has, and what is said of it.
_REFUSED: tuple[tuple[str, re.Pattern[str]], ...] = tuple(
    (why, re.compile(pattern, re.IGNORECASE))
    for why, pattern in (
        (
            "it speaks of something that runs or moves by itself",
            r"(?<!above )\brunning\b(?! torque)"
            r"|\brun\b(?! (?:the |each |a )?(?:lock ?-?)?nuts? (?:down|up)\b| it down\b)"
            r"|\bwhile\b[^.;]*\b(?:turn|mov|rotat|swing)(?:s|es|ing|e)\b"
            r"|\bas\b (?:the |it )[^.;]{0,30}\b(?:turn|mov|rotat)(?:s|es|ing|e)\b"
            r"|\b(?:robot|motors?|gearmotors?|it) (?:is |are |be )?(?:on|up)\b(?! (?:the|a|its)\b)"
            r"|\bturn(?:s|ed)? (?:\w+ ){0,3}on\b(?! (?:the|a|its)\b)",
        ),
        (
            "it brings the reader's body to what can hurt it",
            r"\b(?:to|toward|towards|at|on|onto|into|near|under|over|against|between|by|with|for)"
            r" you\b",
        ),
        (
            "it takes away what holds or protects something",
            r"\b(?:no|not|never|without|instead)\b(?:\W+\w+){0,3}?\W+"
            r"(?:clamp\w*|cover\w*|clean\w*|check\w*|support\w*)\b"
            r"|\bleaves? (?:\w+ ){1,4}(?:off|out|loose)\b",
        ),
        ("a bracket in it says no more than a no", r"\((?:\W*(?:no|not|never|was|or|but))\W*\)"),
    )
)  # fmt: skip
_CUTS = re.compile(
    rf"\b{_CUT}\b|\bfiles?\b(?! of)|\btap (?:the|each|a)\b|\bopen (?:\w+ ){{1,4}}(?:with|to) ",
    re.IGNORECASE,
)

#: The program's own first line of a step that does so, whatever its quotes say.
CELLS_OUT = (
    "First see that every battery and every cell is out of the robot, and that nothing has power. "
    "They stay out while you drill, cut, ream or file."
)


def says_kept_out(text: str) -> bool:
    """Whether ``text`` says of cells or of power that they are out, or away."""
    return _OUT.search(text) is not None


_OUT = re.compile(
    r"\b(?:cells?|batter(?:y|ies)|packs?|power|supply|mains)\b(?: \w+){0,2} (?:out|away|off"
    r"|removed|unplugged|disconnected)\b|\b(?:remove|disconnect|unplug)\b(?: \w+){0,3}"
    r" (?:cells?|batter(?:y|ies)|packs?|power|supply|cable)\b",
    re.IGNORECASE,
)


def cells_first(texts: Iterable[str], *, cells: bool) -> bool:
    """Whether a step with these ``texts`` of its design has to begin with :data:`CELLS_OUT`.

    A drill that goes through a cell sets it on fire. ``cells`` says whether the design has any.
    """
    held = list(texts)
    cuts = any(_CUTS.search(one) for one in held)
    return cuts and (cells or any(says_kept_out(one) for one in held))


# -- the words of it -------------------------------------------------------------------------------

_UNIT = (
    r"(?:mm|cm|deg|degrees?|\u00b0|N(?:\u00b7| )?m|mN(?:\u00b7| )?m|kg/m\u00b3|MPa|GPa|N|kg|g"
    r"|(?<= )s|min|minutes?|seconds?|hours?|%)"
)
_NUMBER = r"[+\-\u00b1]?\d{1,5}(?:\.\d{1,4})?"
_BETWEEN = r"(?: ?(?:x|\u00d7|to|and|or|,|, and|by|\u00b1|-|\u2013|/) ?)"
#: Every way a number may stand: with its unit, as a size of screw, along an axis, as a step.
_NUMBERS = re.compile(
    rf"(?<![\w.])(?:M\d{{1,2}}(?:\.\d)?(?: ?[x\u00d7] ?\d{{1,3}}(?:\.\d)?)?\b"
    rf"|(?:ISO|DIN|EN) \d{{2,5}}(?:-\d{{1,3}})?\b"
    rf"|[Ss]teps? \d{{1,2}}\b"
    rf"|[xyzXYZ](?: (?:=|is|is at|at))? {_NUMBER}(?:{_BETWEEN}{_NUMBER}){{0,3}}"
    rf"(?: ?{_UNIT}(?!\w))?"
    rf"|{_NUMBER}(?:(?: ?{_UNIT})?{_BETWEEN}{_NUMBER}){{0,5}} ?{_UNIT}(?!\w)"
    rf"|[+\-\u00b1]{{0,2}}[xyzXYZ](?!\w))(?!\.\d)"
)
_WORD = re.compile(r"[A-Za-z0-9][A-Za-z0-9'\u2019]*(?:-[A-Za-z0-9]+)*|\u2026")
_SENTENCES = re.compile(r"(?<=[.!?])\s+")


def _known(word: str) -> bool:
    low = word.replace("\u2019", "'").casefold()
    if low in WORKSHOP:
        return True
    bare = re.sub(r"(?:'s|(?<=s)')$", "", low)
    if bare in WORKSHOP:
        return True
    pieces = bare.split("-")
    return len(pieces) > 1 and all(
        one in WORKSHOP or one in ("d", "l", "o", "v") for one in pieces
    )  # fmt: skip


def unknown_words(text: str, names: Names = NO_NAMES) -> list[str]:
    """The words and the numbers of ``text`` that no quote may have, each once."""
    held = _of_parts(names)
    if held is not None:
        text = held.sub("part", text)
    text = _BY_HAND.sub("part", _OF_THE_BENCH.sub("part", text))
    text = _NUMBERS.sub(" ", text)
    found = [one for one in _WORD.findall(text) if one != LEFT_OUT and not _known(one)]
    return list(dict.fromkeys(found))


def _of_parts(names: Names) -> re.Pattern[str] | None:
    """The names that may come in as words: short, and with nothing of power or of motion."""
    return _phrases(
        one
        for one in names.parts
        if re.fullmatch(r"[a-z][a-z0-9 -]*", one)
        and len(one.split()) <= _LONGEST_NAME
        and (not _ELECTRICAL.search(_OF_THE_BENCH.sub("part", one)))
        and not any(pattern.search(one) for _, pattern in _REFUSED)
        and not re.search(r"\b(?:while|to|not|no|never|and|or|you|it|is|are|runs?)\b", one)
    )


def is_electrical(text: str, names: Names = NO_NAMES) -> bool:
    """Whether ``text`` speaks of what carries or gives power, or of an electrical part."""
    theirs, text = _phrases(names.electrical), _OF_THE_BENCH.sub("part", text)
    if theirs is not None and theirs.search(text):
        return True
    return _ELECTRICAL.search(text) is not None


def _only_faces(sentence: str) -> bool:
    words = [one.casefold() for one in re.findall(r"[A-Za-z]+", sentence)]
    return set(words) <= _FACING and _FACES.search(" ".join(words)) is not None


def _only_keeps_out(sentence: str, names: Names) -> str | None:
    """What such a sentence says of when, empty where it says nothing; None where it does more."""
    found = _KEPT_OUT.fullmatch(sentence.strip())
    if found is None:
        return None
    until = found["until"] or ""
    return None if is_electrical(until, names) else until


def quote_faults(text: str, names: Names = NO_NAMES) -> tuple[str, ...]:
    """Why ``text`` may not stand in a guide as a quote; empty where it may.

    ``names`` are those of the guide it is to stand in.
    """
    if not SHORTEST_QUOTE <= len(text) <= LONGEST_QUOTE:
        return (f"it has {len(text)} letters, and a quote has {SHORTEST_QUOTE} to {LONGEST_QUOTE}",)
    bare = text.translate(_KEPT)
    if unicodedata.normalize("NFKC", bare) != bare or any(
        not (one.isascii() and one.isalnum()) and one not in _SIGNS for one in text
    ):
        return ("it has signs that are not plain text",)
    found: list[str] = []
    asked: list[str] = []
    for sentence in _SENTENCES.split(text):
        until = _only_keeps_out(sentence, names)
        if until is not None:
            asked.append(until)
            continue
        if is_electrical(sentence, names):
            if _only_faces(sentence):
                continue
            found.append(
                "it speaks of something electrical, and does more than take power away or say "
                "which way a board or a sensor faces"
            )
        asked.append(sentence)
    rest = " ".join(asked)
    strange = unknown_words(rest, names)
    if strange:
        found.append(f"it has words this guide does not know: {', '.join(strange[:6])}")
    found += [why for why, pattern in _REFUSED if pattern.search(rest)]
    found += _turned_round(asked)
    if any(_CUTS.search(one) and re.search(r"\bh[eo]ld", one, re.IGNORECASE)
           and _BY_HAND.search(one) for one in asked):  # fmt: skip
        found.append("it brings the reader's body to what can hurt it")
    if tells_of_power(text):
        found.insert(0, "it tells to give power")
    if is_question(text):
        found.append("it words a stop of the guide's own")
    words = [one for one in _WORD.findall(text) if one != LEFT_OUT]
    if len(words) < _FEWEST or text.count(LEFT_OUT) * _ONE_IN > len(words):
        found.append("it is no full sentence without the names that were left out")
    return tuple(dict.fromkeys(found))


#: The fewest words of a quote, and so many of them for each name that was left out.
_FEWEST, _ONE_IN = 4, 4


def _turned_round(sentences: Sequence[str]) -> list[str]:
    """That a sentence says what is wrong, or that a bracket of it is not whole."""
    found = []
    if any(_TURNS_ROUND.search(one) and not _FORBIDS.match(one) for one in sentences):
        found.append("it says what is not so, or what is wrong, and may be read the other way")
    depth = 0
    for one in " ".join(sentences):
        depth += (one in "([") - (one in ")]")
        if depth < 0:
            break
    if depth:
        found.append("a bracket of it is not whole")
    return found
