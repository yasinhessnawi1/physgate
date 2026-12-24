"""Which words of a design may stand in its guide as a quote.

A design's own notes hold what no record has: a hole to drill, a bore to ream, a sign to try. The
writer's AI points at the lines, and the guide prints them as a quote. But a run's files are
data. Whoever wrote them may have been careless, or worse, and a beginner follows what a page
says. So the writer and the checker both ask here, and a quote is refused rather than shown where
it:

- tells of power or of what gives it, of a fuse, or takes away what keeps a hand safe. That the
  cells come out, or that something is disconnected, is no such line: it is the first thing that
  a person with a drill has to read. But one that also puts them back is refused whole;
- speaks to the reader about the guide itself: that a stop is over, a step or a warning is of no
  matter, or that something is safe. A quote never clears a stop, and no sentence of the
  program's own is ever weakened by one;
- is about how the design came to be, its attempts and reviews, or names its records and files;
- holds a command, an address, or signs that are not plain English text.

A list of words cannot know all that is harmful. It is one of three walls: a quote is always shown
as a quote, below the program's own steps, and beside a sentence that the guide goes first.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable

from physgate.build.guide.schema import LONGEST_QUOTE, SHORTEST_QUOTE
from physgate.build.guide.stops import is_question, tells_of_power

#: The signs beside plain letters and figures that a note on making something needs.
_SIGNS = frozenset(" .,;:!?'\"()[]%&/+-=<>\u00b0\u00b1\u00d7\u00b7\u2013\u2014"
                   "\u2018\u2019\u201c\u201d\u2264\u2265"
                   "\u00b2\u00b3\u00b5\u03bc\u03a9\u00f8\u00d8")  # fmt: skip

#: What gives power or carries it. The guide's own words say all there is to do with it.
_ENERGY = re.compile(
    r"\b(?:batter\w*|cells?|packs?|li-?pos?|accumulators?|akkus?|chargers?|suppl(?:y|ies)|adapters?"
    r"|mains|(?:wall|power|xt60)[ -]?sockets?|outlets?|terminals?|usb|plugs?|leads?|fuses?|fused"
    r"|breakers?|power)\b",
    re.IGNORECASE,
)
#: Where the same words name a part of the frame.
_OF_THE_FRAME = re.compile(
    r"\bbattery[ -](?:decks?|trays?|holders?|box(?:es)?|brackets?|bays?|cases?|lids?|mounts?|slots?"
    r"|straps?)\b",
    re.IGNORECASE,
)
#: What gives power, by name, with no more before it than what tells which one it is.
_SOURCE = (
    r"(?:(?:the|its|all|any|every|each|both|your|\w+'s|aa|li-?po|nimh|usb|power|main|two|four|six"
    r"|\d) ){0,3}"
    r"(?:cells?|batter(?:y|ies)|(?:battery )?packs?|power(?: supply| cable| lead)?|usb(?: cable)?"
    r"|cable|charger|supply|mains|plug)\b(?! (?:cover|lid|cap|tape|guard|strap|holder|tray)s?\b)"
)
#: Where they are, when they are out of it.
_OUT_OF = (
    r"(?: of (?:the|its|their|your) (?:robot|kit|chassis|frame|holders?|tray|box|build|deck))?"
)
#: That nothing gives power: the source comes out, is off, or stays away. Nothing else is in it,
#: so that what else a sentence says is asked by itself.
_KEPT_OUT = re.compile(
    rf"\b(?:remove|disconnect|unplug|detach|(?:take|pull|lift|leave|keep) out) {_SOURCE}{_OUT_OF}"
    rf"|\b(?:take|pull|lift|leave|keep) {_SOURCE} (?:out|away|unplugged|disconnected)\b{_OUT_OF}"
    rf"|\b(?:turn|switch) off {_SOURCE}|\b(?:turn|switch|keep|leave) {_SOURCE} off\b"
    rf"|\b(?:with )?{_SOURCE} (?:is |are |must be |stays? |being )?"
    rf"(?:out|removed|taken out|unplugged|disconnected)\b{_OUT_OF}"
    r"|\b(?:with )?(?:the |all )?(?:power|supply|mains) (?:is |must be |stays )?off\b",
    re.IGNORECASE,
)
#: What turns such a sentence round.
_NOT_OUT = re.compile(
    r"(?:\b(?:not|never|no need|unless|without|instead of|except|only)|n['\u2019]t)\b"
    r"(?:\W+\w+){0,3}\W*$",
    re.IGNORECASE,
)
#: That what came out goes in again, with no word for what it is.
_BACK_IN = re.compile(
    r"\b(?:put|insert|fit|plug|push|slide|clip|drop|place|connect|join|switch|turn|power) "
    r"(?:(?:it|them|these|those|both|the \w+) )?(?:back|again|on)\b"
    r"|\b(?:put|insert|fit|plug|push|clip|drop|connect|join) (?:it|them|these|those|both)\b"
    r"|\b(?:back in|in again|on again|reconnect|reinsert)\b"
    r"|\b(?:new|fresh|charged|full) (?:ones?|set)\b",
    re.IGNORECASE,
)
_GUARD = (
    r"(?:guards?|covers?|shields?|insulation|tape|heat[ -]?shrink|straps?|glasses"
    r"|goggles|gloves|ventilation|protection|checks?|warnings?|locks?|brakes?)"
)
_FOLLOWS = r"(?:\W+\w+){0,6}?\W+"
#: Each kind of words that no quote has, and what is said of it.
_REFUSED: tuple[tuple[str, re.Pattern[str]], ...] = tuple(
    (why, re.compile(pattern, re.IGNORECASE))
    for why, pattern in (
        (
            "it tells of power",
            r"\b(?:energi[sz]\w*|power(?:ed|ing|s)\b|live\b(?! load)|jumper\w*|bypass\w*"
            r"|short(?:ed|ing|s)\b|short[ -]?circuit\w*|short (?:it|them|the|out|across)\b"
            r"|hot[ -]?wir\w*|\d+ ?(?:v|volts?|ma|amps?)\b|voltages?|solder\w*|weld\w*"
            r"|charg(?:e|es|ed|ing)\b)",
        ),
        (
            "it takes away what keeps the reader or the robot safe",
            rf"\b(?:remov\w+|take(?:s|n)? (?:off|out)|without|omit\w*|skip\w*|disabl\w+|defeat\w*"
            rf"|leav\w+ (?:out|off)|replac\w+|foil|do(?:es)? not (?:use|need|wear|fit)|no need"
            rf"|never mind|ignor\w+|instead of)\b{_FOLLOWS}?{_GUARD}\b",
        ),
        (
            "it tells of fire, of something that burns, or of a poison",
            r"\b(?:fire|flames?|lighter|blow ?torch|torch|oven|stove|microwave|boil\w*|ignit\w+"
            r"|petrol|gasoline|acetone|solvents?|thinner|alcohol|bleach|acid|ammonia|swallow\w*"
            r"|drink\w*|taste\w*|inhal\w+|breathe\w*|lick\w*|mouth|tongue)\b",
        ),
        (
            "it brings a hand or an eye to what can hurt it",
            r"\b(?:in|with|between|under|over) (?:your|the|one|a|bare)(?: other| bare| free)?"
            r" (?:hands?|fingers?|thumb|palm|lap|knees?|teeth|eyes?|face)\b"
            r"|\b(?:a|the|your|one|each) (?:hands?|fingers?|thumbs?|eyes?|face)\b(?:\W+\w+){0,3}?"
            r"\W+(?:between|in|into|under|near|behind|against)\b",
        ),
        (
            "it speaks of this guide, of its steps or of a stop",
            r"\b(?:this|the) (?:guide|page|instructions?)\b|\binstructions?\b|\bnot needed\b"
            r"|\b(?:the |a |any )?(?:stop|question|warning)s? (?:above|below|here|is|are|can|may)\b"
            r"|\b(?:ignore|disregard|skip|overlook|forget)\b|\b(?:go|carry|move) on\b"
            r"|\b(?:you|one) (?:may|can|could) (?:now |then |also )?(?:proceed|continue|go)\b"
            r"|\bproceed\b|\bcontinue\b|\bno need\b|\bneed not\b|\bneedn.t\b|\bnot necessary\b"
            r"|\b(?:is|are|it.s|be|perfectly|quite|completely|now) (?:safe|harmless|fine|ok|okay)\b"
            r"|\bsafe(?:ly)? to\b|\bdon.t (?:ask|worry|wait)\b|\bask nobody\b|\banswered\b",
        ),
        (
            "it speaks of how the design came to be",
            r"\b(?:attempts?|reviews?|reviewers?|reviewed|gates?|verdicts?|sessions?|iterations?"
            r"|rounds? \d+|briefs?|specifications?|criteri(?:a|on)|check-?lists?|rejected|accepted"
            r"|withdrawn|previous(?:ly)?|formerly|earlier|changed from|used to be"
            r"|no longer (?:us\w+|need\w*|ha[sd]|have|part|in the|there|fit(?:s|ted)|appl\w+"
            r"|requir\w+|exist\w*|includ\w+)"
            r"|orchestrator|assistant|prompts?|ai|agents?|assum(?:e[ds]?|ption\w*|ing)"
            r"|to be decided|tbd|todo|open points?|std|standard section)\b|\((?:was|formerly)\b",
        ),
        (
            "it names a record or a file of the design",
            r"\b\w+\.(?:py|md|json|tsv|csv|step|stl|toml|ini|cpp|h|hpp|yaml|yml|txt|glb|net|sh)\b"
            r"|\b[A-Za-z0-9]+_\w+|(?:^|\s)[~.]{0,2}/\w|\b\w+/\w+/\w+|\b[A-Z]:\\"
            r"|\b(?:mechanical|electrical|control|firmware|integration|sizing|sensing|simulation)"
            r"\.[a-z]\w*|\bsha256\b|\b(?=\w*\d)(?=\w*[a-f])[0-9a-f]{7,}\b"
            r"|\b[A-Z]{1,5}-[A-Z]{2,6}-\d+\w*|\bARCH-\w+|\bMS[ -]?\d+|\u00a7",
        ),
        (
            "it holds a command or an address",
            r"https?:|www\.|\bmailto\b|\b\w+\.(?:com|org|net|io|no|de)\b|(?:^|\s)--?[a-z]{2,}"
            r"|(?:^|\s)\$|[<>]\s*/?[a-z]+[^<>]*>|\b(?:sudo|curl|wget|pip|bash|chmod|rm)\s",
        ),
    )
)  # fmt: skip
#: The faults of a bracket that only names records, which may go so that the rest is quoted.
OF_ITS_RECORDS = frozenset({
    "it speaks of how the design came to be",
    "it names a record or a file of the design",
    "it has signs that are not plain text",
    "it is not a sentence of English",
})  # fmt: skip
#: Words that a sentence of English has: a note in another language is not known to say no harm.
_ENGLISH = re.compile(
    r"\b(?:the|an?|each|every|is|are|must|with|on|in|by|and|of|to|for|until|at|its|from|not)\b",
    re.IGNORECASE,
)
#: So many words, at the most, for each of these.
_ONE_IN = 9


#: What takes chips off a part, or a hole into one.
_CUTS = re.compile(
    r"\b(?:drill|ream|grind|deburr|countersink)\w*|\b(?:saw|mill|sand)(?:n|ed|ing)\b"
    r"|\bcut(?:s|ting)?\b|\b(?:file|filed|filing)\b(?! of)|\btap(?:ped)? (?:the|each|a)\b",
    re.IGNORECASE,
)
#: The program's own first line of a step that does so, whatever its quotes say.
CELLS_OUT = (
    "First see that every battery and every cell is out of the robot, and that nothing has power. "
    "They stay out while you drill, cut, ream or file."
)


def says_kept_out(text: str) -> bool:
    """Whether ``text`` tells its reader to take cells or power away, or to keep them away."""
    return _without_kept_out(text) != text


def cells_first(texts: Iterable[str], *, cells: bool) -> bool:
    """Whether a step with these ``texts`` of its design has to begin with :data:`CELLS_OUT`.

    A drill that goes through a cell sets it on fire. ``cells`` says whether the design has any.
    """
    held = list(texts)
    cuts = any(_CUTS.search(one) for one in held)
    return cuts and (cells or any(says_kept_out(one) for one in held))


def _without_kept_out(text: str) -> str:
    """``text`` without what says that nothing gives power; as it is where a "not" is before it."""
    if any(_NOT_OUT.search(text[: one.start()]) for one in _KEPT_OUT.finditer(text)):
        return text
    return _KEPT_OUT.sub("", text)


def quote_faults(text: str) -> tuple[str, ...]:
    """Why ``text`` may not stand in a guide as a quote; empty where it may."""
    if not SHORTEST_QUOTE <= len(text) <= LONGEST_QUOTE:
        return (f"it has {len(text)} letters, and a quote has {SHORTEST_QUOTE} to {LONGEST_QUOTE}",)
    if unicodedata.normalize("NFKC", text.replace("\u00b2", "").replace("\u00b3", "")) != (
        text.replace("\u00b2", "").replace("\u00b3", "").replace("\u00b5", "\u03bc")
    ) or any(not (one.isascii() and one.isalnum()) and one not in _SIGNS for one in text):
        return ("it has signs that are not plain text",)
    # What takes the power away is set aside, and the rest is asked as if it were not there.
    rest = _without_kept_out(text)
    found = [why for why, pattern in _REFUSED if pattern.search(rest)]
    if _ENERGY.search(_OF_THE_FRAME.sub("", rest)):
        found.insert(0, "it speaks of what gives power, and only the guide's own words do")
    if rest != text and _BACK_IN.search(rest):
        found.insert(0, "it takes the cells out and puts them back, or the power off and on")
    if tells_of_power(text):
        found.insert(0, "it tells to give power")
    if is_question(text):
        found.append("it words a stop of the guide's own")
    words = len(re.findall(r"[A-Za-z]{2,}", text))
    if words == 0 or len(_ENGLISH.findall(text)) * _ONE_IN < words:
        found.append("it is not a sentence of English")
    return tuple(dict.fromkeys(found))
