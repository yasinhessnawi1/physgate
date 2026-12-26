"""The words of a guide that code did not write itself: three short lists, and nothing beside them.

A guide is followed by a person with batteries and motors in their hands. No list of harmless
words keeps harm out of a free sentence: "press the lever until it bends" is made of nothing else.
So nobody but the program tells a reader to do anything (:mod:`.power`, :mod:`.writer.actions`,
:mod:`.writer.fixed`). What is left for others is naming and describing, and each of the three has
its own list:

- :data:`NAMES`, for the name of a part or of a figure: nouns and what says which one is meant.
  With no verb, no article and no "not", nothing in it can be read as an instruction.
- :func:`unlisted`, for the title and the summary, where an AI says what the robot is and does. Its
  verbs are of a thing that does something ("turns", "holds"), and each sentence begins with that
  thing, so it can tell nobody to do anything.
- :func:`named`, for what a wiring list of the run calls its parts and nets: a code such as
  ``+5V``, or the usual words of electric parts.

What is left out is left out on purpose. Nothing here says how many or how much, that something is
safe, tested, finished or needed, or that something may be skipped.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable

#: What a thing is like, and where on it.
_KINDS = """
top bottom middle front back left right upper lower inner outer flat round square long short wide
narrow thin thick large small big tall low high upright vertical horizontal main soft rubber
"""
_SIZES = """
radius diameter width length height thick thickness depth mass weight distance angle clearance
torque size total overall travel pitch bore gap position speed
"""
_ROBOT = """
robot machine lamp frame base arm arms foot feet wheel wheels tyre tyres tire tires gear gears belt
belts camera lens head body sensor sensors motor motors shaft gripper turntable platform tower
column table desk floor object objects thing things side sides stand kit
"""
_PARTS = """
plate plates bracket brackets mount mounts tray holder clip clips shelf post posts mast tooth teeth
pulley pulleys chain screw screws nut nuts bolt bolts washer washers shim shims spacer spacers
standoff standoffs collar collars ring rings pad pads tape foam block blocks bearing bearings spring
springs hinge hinges cam cams lever levers lid board boards rail rails piece pieces part parts strap
beam joint sleeve sleeves edge edges corner corners hole holes slot slots groove grooves rim hub
hubs axle axles
"""
#: What a printer's settings are called.
_PRINTER = "infill layer layers nozzle perimeter perimeters wall walls"
#: What a thing does, said of it. The plain form of a verb is an order, so none is here.
_DOES = """
stands turns moves rolls drives balances walks tilts nods swings lifts holds carries follows looks
points keeps spins goes has is
"""
_BETWEEN = """
a an the it its itself that which and or with on of to in from by for at under around
along across between behind up down forward forwards backward backwards sideways own
"""
NAMES = frozenset(f"{_KINDS}{_SIZES}{_ROBOT}{_PARTS}{_PRINTER}".split())
#: A name may have these. In a sentence they are also the reader's own body, or a claim that a
#: thing is right.
_NOT_SAID = frozenset({"body", "foot", "head", "left", "right"})
WORDS = frozenset(f"{_KINDS}{_ROBOT}{_DOES}{_BETWEEN}".split()) - _NOT_SAID

#: The words that are let in only as they stand here. "Each wheel" says which, and "each" alone may
#: count anything; "turns and stops" is what a robot does, and "stops by itself" a promise.
_THINGS = " ".join(("arms wheels legs sides motors sensors cameras grippers tracks", _ROBOT))
_SO = re.compile(
    rf"\b(?:two|each) (?=(?:{'|'.join(dict.fromkeys(_THINGS.split()))})\b)"
    r"|\bfrom left to right\b|\bleft (?:and|or) right\b|\b(?:to|on) the (?:left|right)\b"
    r"|\b(?:left|right) (?=(?:arm|wheel|side|motor|foot)\b)"
    r"|\bstops(?= and\b| or\b|\s*[.,]|\s*$)"
)
#: The same for the one who writes.
SO_ONLY = (
    '"two" and "each" right before a part of a robot ("two wheels", "each arm"); "left" and '
    '"right" as "to the left", "on the right", "from left to right", "left and right" or "left '
    'side"; "stops" where the clause ends, or before "and" ("It turns and stops.")'
)

#: What points at one thing, and what may stand behind a thing that is named first.
_POINTS = frozenset({"a", "an", "it", "its", "the"})
_MAY_FOLLOW = frozenset(f"{_DOES}{_BETWEEN}".split()) - _POINTS
_LETTERS = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ ,.-"
_BEGINS = re.compile(r"(?:A|An|The|It|Its) ")
MOST_NAMED = 12


def unlisted(text: str, *, sentences: bool) -> tuple[str, ...]:
    """What of ``text`` an AI may not write, in its own words; empty where all of it is allowed.

    With ``sentences``, each must begin with the thing it is about. The answer quotes the text, so
    it is for the AI that wrote it and never for a page.
    """
    strange = sorted(set(text) - set(_LETTERS))
    if strange:
        return (f"a figure or a sign that is no plain letter: {' '.join(strange[:MOST_NAMED])}",)
    # "On two wheels" says what it is on, as "on the wheels" does.
    plain = _SO.sub(lambda one: " the " if one[0].strip() in ("two", "each") else " ", text.lower())
    words = re.findall(r"[a-z]+", plain)
    found = [one for one in words if one not in WORDS] or ([] if words else ["no word at all"])
    # A lamp on a stand is a thing, and "stand on it" is an order: the only such word there is.
    if words[:1] == ["stand"]:
        found.append("stand, as the first word")
    # So is an arm, and "arm the motors" is an order. Any thing at all with "the" or "it" right
    # behind it is done to something: "back the robot", "frame it".
    first, after = (*words[:2], "", "")[:2]
    if first not in _POINTS | set(_BETWEEN.split()) and after in _POINTS:
        found.append(f"{after}, right after the first word")
    if first == "arm" and after and after not in _MAY_FOLLOW:
        found.append("arm, as the first word before a thing")
    # "On its wheels" says where a thing is, and "it stays on" that it has power.
    if re.search(r"\bon\b(?! (?:a|an|the|its|top)\b)", " ".join(words)):
        found.append("on, without what it is on")
    if sentences:
        found += [
            f"a sentence that does not begin with A, The or It: {one.strip()[:60]}"
            for one in re.split(r"\.", text)
            if one.strip() and _BEGINS.match(one.strip()) is None
        ]
    return tuple(dict.fromkeys(found))[:MOST_NAMED]


def is_name(text: str) -> bool:
    """Whether ``text`` is a name in plain words: nouns and what tells them apart."""
    words = re.findall(r"[A-Za-z]+", text.lower())
    plain = re.fullmatch(r"[A-Za-z]+(?:[ -][A-Za-z]+)*", text) is not None
    return plain and set(words) <= NAMES


#: The usual words of electric parts, as a wiring list writes them.
_ELECTRIC = """
aluminium analog analogue barrel batt battery blade block board boost brushed buck button buzzer
cable camera capacitor carrier cartridge cathode anode cell cells ceramic charger channel common
connector contact control controller converter crystal current diode display distance driver drain
dual electrolytic enable encoder female film fuse gate glass ground header holder inductor input
interface jack lead leads light limit logic male mains micro mini mode module motor negative output
pack part pigtail plug polarised polarized positive power regulator relay reset resistor ribbon
right left screw sensor series serial servo shield signal single slide slow snap socket solder
source speaker stepper supply switch switched temperature terminal thermal through transistor
trigger tilt pan home voltage wire wires with action black white yellow green orange purple brown
breakout bypass gearmotor gearmotors
pololu arduino adafruit vishay sharp gens keystone littelfuse nichicon amass raspberry balboa bourns
molex omron panasonic sparkfun fused sense time lag red blue pin ext ace
ain aout aref bat bin bout enc lipo mah mic miso mosi mot mpu pwma pwmb raw sda stby uf vbat vin
vout vreg vo
"""
_WIRED = NAMES | frozenset(_ELECTRIC.split())


#: What a run may call a piece of its own: a noun of a build, in a name and in no order.
_PIECES = frozenset(
    [
        "bumper",
        "bumpers",
        "cap",
        "case",
        "chassis",
        "cover",
        "deck",
        "decks",
        "hex",
        "shell",
        "support",
        "supports",
    ]
)


def is_known(word: str) -> bool:
    """Whether ``word`` is a usual one for a part, electric or not."""
    return word.lower() in _WIRED


def is_noun(word: str) -> bool:
    """The same, or what a run may call a piece of its own."""
    return is_known(word) or word.lower() in _PIECES


def is_label(text: str) -> bool:
    """Whether ``text`` is a name that a guide may print as the run writes it.

    Nouns that are listed here, and codes. Anything else a run calls a thing may be a sentence, and
    then the guide has a word of its own for the thing.
    """
    said = " ".join(text.split())
    return bool(said) and _named(said, is_noun)


#: What a table's name for a joint may have between its nouns.
_WHERE = frozenset({"and", "far", "near", "to"})


def is_joint(name: str, parts: Iterable[str]) -> bool:
    """Whether ``name`` is what a table calls a joint: a number, and names of parts.

    Its words are those of the guide's own ``parts``, as "pan" of a pan plate, and nouns: with no
    verb and no "not" among them, it can tell nobody to do anything.
    """
    known = {word for one in parts for word in re.findall(r"[a-z]+", one.lower())}
    words = re.sub(r"^J\d{1,2}\b ?", "", name).lower().split()
    return re.fullmatch(r"[A-Za-z0-9 ]{2,40}", name) is not None and all(
        one in _WHERE or one in known or is_name(one) for one in words
    )


def is_company(text: str) -> bool:
    """Whether ``text`` looks like a maker's name: one word, or a few that each begin large."""
    words = text.split()
    return bool(words) and (
        re.fullmatch(r"[\w.&'-]{1,30}", text) is not None
        or (
            len(words) <= _MOST_OF_A_MAKER
            and all(re.fullmatch(r"\(?[A-Z0-9&][\w.&'-]{0,20}\)?", one) for one in words)
        )
    )


#: A code's own letters are few, and it has no vowel or stands beside a digit. "Put", "in" and "it"
#: are as short as many a code, and a whole order can be made of them.
_CODE = 4
_CODED = re.compile(r"[^\W\d_aeiouyAEIOUY]{1,4}")
_MOST_WORDS = 8
_MOST_OF_A_MAKER = 4
MOST_NAME = 60


def named(text: str | None, instead: str) -> str:
    """What the run's wiring calls something, where it is a name; ``instead`` where it is not.

    A wiring list may hold any text, and a guide prints its names in the middle of what it tells a
    reader to do. A sentence there would read as the guide's own.
    """
    said = " ".join((text or "").split())
    return said if said and _named(said, is_known) else instead


#: What a sentence has in it, and the name of a thing to buy hardly ever.
_SENTENCES = """
the this that these those it its is are was be you your all now not no before after then if when
please must may can do does never always
"""
_OF_A_SENTENCE = frozenset(_SENTENCES.split())
_ENDS = re.compile(r"[.!?;:](?:\s|$)")


def said_as(text: str) -> str | None:
    """What a design calls a part, to be shown in quotes; none where it reads as a sentence.

    Such a name may have any word in it, so that a person finds the part by it. It stands in one
    list alone, which says that it is a name. One without a space in it is a mark.
    """
    said = " ".join("".join(one if one.isprintable() else " " for one in text).split())
    said = re.sub('[\u201c\u201d\u201e"]', "", said).strip()
    words = said.split()
    if not said or len(words) > _MOST_WORDS:
        return None
    if len(words) > 1 and (
        _ENDS.search(said) is not None
        or _OF_A_SENTENCE & set(re.findall(r"[a-z]+", said.casefold()))
    ):
        return None
    return said if len(said) <= MOST_NAME else f"{said[:MOST_NAME].rstrip()}\u2026"


def reads_as_words(mark: str) -> bool:
    """Whether a part number or an id is made of words, and may be read as something to do."""
    words = re.findall(r"[^\W\d_]+", mark)
    said = [one for one in words if len(one) > 1 and re.search("[aeiouy]", one.casefold())]
    return "_" in mark or (len(said) > 1 and not is_label(mark))


def number_said(number: str) -> str:
    """A part number as a guide shows it: a code as it is, one made of words in quotes."""
    return in_quotes(number, [number]) if reads_as_words(number) else number


#: A run's own name for a piece, a record or a list: words with a line between them.
_MARK = re.compile(r"[\w./+-]*[^\W_]_[^\W_][\w./+-]*")
_ASIDE = re.compile(r"\u201c[^\u201d]*\u201d|\bin the file \S+")


def bare_marks(line: str) -> tuple[str, ...]:
    """What of ``line`` is a run's own mark, and stands there without quotes."""
    return tuple(_MARK.findall(_ASIDE.sub(" ", line)))


def in_quotes(line: str, marks: Iterable[str] = ()) -> str:
    """``line`` with each mark of the run in it as a name in quotes, and ``marks`` as well."""
    known = {one for one in marks if one}
    longest = "|".join(re.escape(one) for one in sorted(known, key=len, reverse=True))
    given = rf"|(?<![\w./+-])(?:{longest})(?![\w/+-])" if longest else ""
    return re.sub(
        rf"(?P<aside>{_ASIDE.pattern}){given}|{_MARK.pattern}",
        lambda one: one[0] if one["aside"] else _with_quotes(one[0]),
        line,
    )


def whole_quotes(line: str, most: int) -> str:
    """``line`` with at most ``most`` characters, and never cut inside a name in quotes."""
    said = line[:most]
    opened = said.rfind("\u201c")
    if len(line) > most and opened > said.rfind("\u201d"):
        said = said[:opened].rstrip(" ,;")
    return said or line[:most].replace("\u201c", "")


def _with_quotes(mark: str) -> str:
    said = mark.rstrip(".")
    return f"\u201c{said}\u201d{mark[len(said) :]}"


def _named(said: str, noun: Callable[[str], bool]) -> bool:
    """Whether every word of ``said`` is one that ``noun`` knows, or a short code."""
    words = re.findall(r"[^\W\d_]+", said)
    coded = set(re.findall(r"(?<=\d)[^\W\d_]+|[^\W\d_]+(?=\d)", said))

    def known(one: str) -> bool:
        short = len(one) == 1 or _CODED.fullmatch(one) or one in coded or len(words) == 1
        return noun(one) or (len(one) <= _CODE and bool(short))

    return all(map(known, words)) and len(words) <= _MOST_WORDS and len(said) <= MOST_NAME
