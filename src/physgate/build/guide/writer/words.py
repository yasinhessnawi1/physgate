"""The words an AI may use in a guide: a list of what is allowed, and nothing else.

A guide is followed by a person with batteries and motors in their hands, and nobody can list
every way to say something dangerous. So the list is the other way round. Text of an AI may hold
the words below, which are about putting solid parts together, and pointers to the guide's own
parts and to figures of the run. Everything else is refused, in any language and any wording,
because it is not here.

What is left out is left out on purpose, and a word goes in only when none of these is true of it:

- it says how many, how much or in which unit;
- it is about power: batteries, charging, fuses, wires and their ends, colours or poles, mains,
  heat, or switching anything on;
- it says that something was built, tested, checked, safe or finished;
- it says that something may be skipped, left out, put off or chosen, or is not needed.

A word that is harmless in one use only (``not``, ``hand``, ``on``) is allowed in that use
(:data:`_ONLY_IN`). The sentences about all of that are the program's own (:mod:`.fixed`).
"""

from __future__ import annotations

import re
import string
from collections.abc import Mapping

_LISTED = """
a an the this that these those it its they them their you your and but then when until while so as
if where which what how also again here there of to in into onto on at by for from with over under
above below behind beside between through along across around against near toward towards up down
inside outside forward backward sideways is are be has will must do does not no nothing

put puts lay lays lie lies set sets place places stand stands hold holds keep keeps press presses
push pushes pull pulls slide slides turn turns lift lifts lower drop drops roll rolls tilt tilts
tilted fit fits line lines point points look looks see feel feels find take pick bring brings move
moves stop stops go goes come comes meet meets rest rests sit sits reach reaches stick sticks glue
tighten tightens fasten fastens stretch wrap swing swings open opens close closes face faces touch
touches mark marks shake wobble wobbles rattle rattles rock rocks shift shifts slip slips fall
falls click clicks nod nods hang hangs support supports carry carries show shows cover covers
begin stay stays align aligns centre centres center centers grip grips rub rubs lean leans follow
follows drive drives balance balances walk walks spin spins say says bend bends force scratch
crush twist swap mix jam jams catch catches belong belongs

side sides edge edges corner corners end ends top tops bottom middle front back left right upper
hole holes slot slots groove grooves notch rim hub axle axles flat round square long short longer
shorter wide narrow thin thick large small big tall low high deep level upright straight vertical
horizontal parallel tight loose firm firmly gently slowly evenly snug flush clean smooth heavy
curved same different other all every each together next way ways direction row gap gaps position
further picture table floor surface hand hands

robot machine lamp frame frames plate plates base bracket brackets mount mounts tray holder clip
clips shelf post posts mast arm arms foot feet wheel wheels tyre tyres tire tires gear gears tooth
teeth belt belts pulley pulleys chain screw screws nut nuts bolt bolts washer washers shim shims
spacer spacers standoff standoffs collar collars ring rings pad pads tape foam block blocks
bearing bearings spring springs hinge hinges cam cams lever levers camera lens head heads body lid
sensor sensors motor motors board boards shaft shafts rail rails kit piece pieces part parts stand
strap platform tower column beam joint sleeve sleeves gripper turntable design key keys spanner
screwdriver pliers cloth

radius diameter width length height thickness depth mass weight distance angle clearance torque
size total overall travel pitch bore inner outer

person room desk ball object objects thing things
"""
#: Weighed and left out: ``ground``, ``pin``, ``leg`` and ``lead`` are of the wiring, ``light`` and
#: ``start`` of the power, ``step`` lets a text send its reader past one, ``remove`` and ``out``
#: undo one, and a ``finger`` has no place between parts that move, nor has a ``thumb``.
WORDS: frozenset[str] = frozenset(_LISTED.split())

#: What may not move, and what a builder is told not to do. Anything else said with "not" could
#: take a step away.
_STATES = (
    "move|turn|slide|rock|wobble|rattle|fall|bend|slip|shift|tilt|lean|rub|touch|jam|say|show|swing"
)
_NEVER = "force|bend|scratch|crush|drop|twist|mix"
#: Words that are allowed in these uses only, each written so that the whole use is matched.
_ONLY_IN: Mapping[str, re.Pattern[str]] = {
    "not": re.compile(rf"\b(?:(?:does|must) not (?:{_STATES})|do not (?:{_NEVER}))\b"),
    "nothing": re.compile(
        r"\bnothing (?:moves|turns|slides|rocks|wobbles|rattles|falls|slips|rubs|shifts)\b"
    ),
    "no": re.compile(r"\bno (?:gap|gaps|further)\b"),
    "hand": re.compile(r"\b(?:by hand|in (?:your|the other) hand|with your hand)\b"),
    "hands": re.compile(r"\b(?:in|with) your hands\b"),
    # Of a thing that is on something, never of a thing that is turned on.
    "on": re.compile(
        r"(?<!turn )(?<!turns )(?<!go )(?<!goes )(?<!come )(?<!comes )\bon (?=[a-z@])"
    ),
}
_PLACEHOLDER = re.compile(r"\{(part|fact):([a-z][a-z0-9_]{0,63})\}(?:'s)?")
#: What stands for a pointer while the words round it are read.
_STANDS = "@"
_LETTERS = f"{string.ascii_letters} ,.;:()-"
MOST_NAMED = 12


def pointers(text: str) -> tuple[tuple[str, str], ...]:
    """What ``text`` points at: the kind of each pointer, ``part`` or ``fact``, and its id."""
    return tuple((one[1], one[2]) for one in _PLACEHOLDER.finditer(text))


def unlisted(text: str) -> tuple[str, ...]:
    """What of ``text`` an AI may not write, in its own words; empty where all of it is allowed.

    The answer quotes the text, so it is for the AI that wrote it and never for a page.
    """
    strange = sorted(set(_PLACEHOLDER.sub("", text)) - set(_LETTERS))
    if strange:
        return (f"a figure or a sign that is no plain letter: {' '.join(strange[:MOST_NAMED])}",)
    bare = _PLACEHOLDER.sub(_STANDS, text)
    low = " ".join(bare.lower().split())
    found = [one for one in re.findall(r"[a-z]+", low) if one not in WORDS]
    for word, uses in _ONLY_IN.items():
        said = len(re.findall(rf"\b{word}\b", low))
        if said > sum(len(re.findall(rf"\b{word}\b", one[0])) for one in uses.finditer(low)):
            found.append(f"{word} (in this use)")
    return tuple(dict.fromkeys(found))[:MOST_NAMED]


def filled(text: str, parts: Mapping[str, str], facts: Mapping[str, str]) -> str:
    """``text`` with each pointer replaced by the words the guide has for what it points at."""

    def put(one: re.Match[str]) -> str:
        said = (parts if one[1] == "part" else facts)[one[2]]
        if one.start() and re.match(r"[A-Z][a-z ]", said):
            said = said[0].lower() + said[1:]
        return said + ("'s" if one[0].endswith("'s") else "")

    done = _PLACEHOLDER.sub(put, text)
    return done[:1].upper() + done[1:]
