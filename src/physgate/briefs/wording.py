"""How a figure is written: the whole of its number, and the words that bound or turn it.

:mod:`physgate.briefs.check` holds a figure of a brief to a figure of the person's. That is only
as good as the reading of both, so both are read here, by one set of rules.

**A number is read whole or not at all** (:data:`NUMBER`). A sign, a decimal point and digits are
a plain number (:func:`plain_number`). Every other way to write one is found whole too, so that no
part of it is taken for a number of its own, and is no plain number: a comma (``0,5``, ``1,500``),
thousands set apart by a space, an apostrophe or an underscore (``1 200``), a power of ten
(``5e3``, ``5 × 10³``), a leading point (``.9``), a fraction (``1/2``, ``½``), several points
(``1.1.2``) and a number with its size in words (``2 thousand``). :func:`refused_number` says how
those that can be mistaken for another number are written instead. Two of them are read in what a
person typed, never in a brief, where a unit stands right behind (:func:`spoken_number`): a comma
with one, two, or four or more digits after it (``0,5 A``), and thousands set apart by a space
(``1 200 rpm``), with a comma or a point behind them (``1 200.5 rpm``). The unit at the end of a
``±`` pair, or of a range right after ``between`` or ``mellom`` (:func:`one_unit_range`), serves
its first number too: ``12,5 ± 0,5 mm``, ``mellom 1,5 og 2,5 A``, ``between 1,5-2,5 A``. The first
end of such a range is compared with that unit as well. A dash with a space before it and none
behind it may be a minus, and joins no range.

**The words around a figure** (:func:`wordings`). A bound is compared by its words. A few spellings
are read as one bound (:data:`_ONE_BOUND`): ``maximum``, ``max``, ``maks``, ``høyst`` and ``≤``;
``minimum``, ``min``, ``minst`` and ``≥``; ``below``, ``under`` and ``<``; ``above``, ``over`` and
``>``. And a closed table of two rows (:data:`SAME_LIMIT`) says which phrases set the same limit:
``at most``, ``no more than``, ``not more than``, ``maximum``, ``ikke mer enn``, ``or less``,
``eller mindre`` and ``not exceed``; and the same for ``at least``, but for a phrase like ``not
exceed``. A bound is in a row only where the words read are a whole phrase of it (:func:`limit`),
no word such as ``about`` or ``only`` stands between it and the figure, and no word of another
limit stands around it: ``at least max 5 A``, ``above the maximum of 5 A`` and ``5 A maximum or
more`` are in no row (:attr:`Wording.whole`). ``or less``, ``or more``, their Norwegian forms and
``not exceed`` are held to a little more (:func:`_says_the_limit`): not where the figure is only
about right, where they are asked, or where they are loosened (``not exceed 5 A by much``) or do
not always hold (``not exceed 5 A for more than 2 s``, ``5 A or less on average``, ``except at the
start``). The older phrases of the table keep their row, and what loosens them in the same ways is
named beside it, by a narrower reading (:func:`_hedges`): in what a person typed, ``at most 5 A on
average`` holds ``at most 5 A`` no longer. A time said of a thing (``for the timer``) and an
exception that is ruled out (``no exceptions``) loosen nothing. A bound in no row is
still compared by the words read. No other bound is translated: ``less than``, ``below`` and ``up
to`` are not ``at most``, and neither is ``never exceed``.

The words are plain English and plain Norwegian: before the figure (``not more than``, ``below``,
``maximum``, ``ikke mer enn``, ``høyst``, any ``... than`` or ``... enn``, the signs ``<`` and
``≥``), after it (``or less``, ``minimum``, ``eller mer``), and in the figure's clause (``the
maximum current is``). A negation is part of the bound it reaches, however many words stand
between: ``must not draw more than`` and ``not more than`` are one bound, and ``more than`` is
another. The two ends of a range are marked as its ends. Where the words can be read in two ways
the figure's wording is not clear (:attr:`Wording.clear`), and nothing is guessed: a negation in
an earlier part of the sentence that may or may not reach the bound, two negations, ``rather
than``, ``more than 5 A is not allowed``, a dash that may be a minus. A bound after its figure is
held to the same rules as one before it. A word such as ``avoid`` before a figure with no bound is
part of its words, as ``not`` is: ``avoid 3 obstacles`` is not ``3 obstacles``.

**Two limits before one figure** (:func:`_two_limits`). Of two bounds before a figure the nearest is
read. In what a person typed the wording is then not clear, where the two are not the same limit and
nothing but an article or a word like ``rated`` parts them: ``at least max 5 A``, ``no less than the
maximum of 5 A``. ``At or below the maximum of 5 A`` says one limit twice and is ``maximum``, and so
is a figure behind a comparison that names no side (``sooner than max 5 A``). In a brief two limits
are read as before, as ``maximum``.

**What it cannot see.** A wording outside these lists ("it tops out at 5 A") is read as no bound,
and so is one in another sentence than its figure. A plain figure with no bound is read with the
negation of its own clause only: in "it must not hum or draw 5 A" it is 5 A. A word that says the
figure is only about right ("about", "roughly") is no bound. Two numbers side by side that look
like one in groups ("2 100 mm rods", two of 100 mm) are read as one, but behind a word that names a
numbered thing. Two limits before one figure with any other word between them ("above what is the
maximum of 5 A"), or where the first may only say where or when ("the lamp above max 5 W", "under
max 5 A"), are read as the nearest one. The words that keep a bound out of a row are lists too, and
wide ones: "under load it draws max 5 A" is in no row, and is held by ``maximum`` alone. The words
for a limit that does not always hold are lists as well: "at most 5 A, but it may draw 7 A when it
starts" is a plain limit. They are not looked for around the two ends of a range. A comparison with
``or equal to`` behind it is no limit before another one: "greater than or equal to max 5 A" is
``maximum``.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import NamedTuple

# --------------------------------------------------------------------------------- the number

#: What may stand between groups of three digits: a space of any width, an apostrophe, ``_``.
_SPACES = " \u00a0\u2009\u202f"
_APART = f"[{_SPACES}'\u2019_]"
_POINTS = r"\d+(?:[.,]\d+)*"
_GROUPS = rf"\d{{1,3}}(?:{_APART}\d{{3}})+(?!\d)(?:[.,]\d+)?"
_SUPERSCRIPT = "[\u207a\u207b]?[\u2070\u00b9\u00b2\u00b3\u2074-\u2079]+"
_TO_A_POWER = rf"(?:\s?(?:\^|\*\*)\s?\(?[+\u2212-]?\d+\)?|{_SUPERSCRIPT})"
_VULGAR = "[\u00bc-\u00be\u2150-\u215e]"
_SIZES = (
    r"hundreds?|thousands?|millions?|billions?|dozens?|"
    r"hundre|tusen|million(?:er)?|milliard(?:er)?|dusin"
)
#: A minus is the number's own only where nothing it could join to the number stands before it:
#: not in ``10-20``, ``5 V-12 V``, ``LM-35`` or ``+/-5``.
_SIGN = "(?<![\\w.\u00b0%)\\]\u00b2\u00b3/+\u2212-])[+\u2212-]"
#: A number as written, whole. It begins where no letter, digit or point stands before it.
NUMBER = (
    rf"(?:{_SIGN})?(?:(?<![\w.])|(?<=\.\.)|(?<=[+\u2212-]))(?:"
    # The power of a unit (``m**2``) is no number with a power of its own.
    r"(?<=[*^])\d+(?:\.\d+)?"
    rf"|(?:\d+\s)?\d+(?:[.,]\d+)?(?:/\d+(?:[.,]\d+)?)+"
    rf"|(?:\d+\s?)?{_VULGAR}"
    rf"|(?:{_GROUPS}|{_POINTS}|(?<!\d)\.\d+|(?<!\S),\d+)"
    rf"(?:[eE][+\u2212-]?\d+(?!\w)|\s?[x\u00d7*\u00b7\u22c5]\s?10{_TO_A_POWER}|{_TO_A_POWER})?"
    rf")(?:\s(?:{_SIZES})\b)?"
)
_PLAIN = re.compile(r"-?\d+(?:\.\d+)?")
_WITH_A_COMMA = re.compile(r"\d,\d|(?<!\d),\d")
_IN_GROUPS = re.compile(rf"\d{_APART}\d")
_WITH_A_POWER = re.compile(rf"\d[eE][+\u2212-]?\d|{_TO_A_POWER}")
_SIZED = re.compile(rf"\s(?:{_SIZES})")


def number_text(written: str) -> str:
    """``written``, a match of :data:`NUMBER`, with a plus left out and one sign for a minus."""
    return written.removeprefix("+").replace("\u2212", "-")


def plain_number(number: str) -> bool:
    """Whether ``number`` is a sign, digits and at most one decimal point, and nothing else."""
    return _PLAIN.fullmatch(number) is not None


def refused_number(number: str) -> str | None:
    """How ``number`` is written instead, where it can be mistaken for another; else ``None``.

    A fraction, a version of several points and a number with its size in words are not refused:
    each is found whole and compared whole, and none is taken for a figure with a unit.
    """
    if plain_number(number) or "/" in number or re.search(_VULGAR, number) or _SIZED.search(number):
        return None
    if _WITH_A_COMMA.search(number):
        return "with a comma: write a decimal as 0.5 and a thousand as 1500"
    if _IN_GROUPS.search(number):
        return "with its digits set apart: write 1200"
    if _WITH_A_POWER.search(number):
        return "as a power: write the digits out, as 5000"
    if number.lstrip("-").startswith("."):
        return "with nothing before its point: write 0.9"
    return None


#: The two ways a person may write a number that a brief may not: a comma as the decimal sign, but
#: not with three digits after it, which may be a thousand; and thousands set apart by a space, with
#: a comma or a point as the decimal sign behind them, held to the same.
_COMMA = r",(?!\d{3}\Z)\d+"
_COMMA_OR_POINT = r"[.,](?!\d{3}\Z)\d+"
_TYPED = re.compile(
    rf"-?(?:\d+{_COMMA}|[1-9]\d{{0,2}}(?:[{_SPACES}]\d{{3}})+(?:{_COMMA_OR_POINT})?)"
)
#: A word that names a thing by its number, with the numbers of others between: in ``pin 3 100 mm``
#: and ``pins 1, 2 and 3 100 mm`` the 3 is a pin's.
_NAMED = re.compile(
    r"(?<!\w)(?:(?:pin|gpio|channel|ch|port|slot|terminal|motor|servo|sensor|wheel|leg|joint|axis|part|"
    r"item|board|module|step|stage|phase|figure|fig|table|section|chapter|page|sheet|line|row|"
    r"column|version|revision|rev|type|model|class|level|layer|variant|option|requirement|point|"
    r"test|case|cell|hole|input|output|number|no|nr|id|ben|ledd|del|port|spor|side|ark|rad|lag|"
    r"krav|hull|kl)(?:s|es)?|"
    r"\w{0,20}(?:pinne|kanal|motor|servo|sensor|hjul|akse|kort|modul|trinn|steg|fase|figur|tabell|"
    r"kapittel|avsnitt|linje|kolonne|versjon|modell|klasse|nivå|variant|alternativ|punkt|nummer|"
    r"klemme|inngang|utgang)(?:e?ne|e?n|e?r|et)?)\.?"
    r"(?:\s+(?:number|no|nummer|nr)\.?)?[\s#]{1,3}"
    r"(?:\d{1,4}\s{0,2}(?:,|and|or|to|og|eller|til|&|/|[-\u2010-\u2015])\s{0,2}){0,8}\Z",
    re.I,
)
#: How far before a number such a word is looked for, in characters.
_NAMED_ROOM = 96
_DASH = "-\u2212\u2010-\u2015"
#: What stands between the two numbers of a range with one unit. A dash with a space before it and
#: none behind it may be the sign of the second number, and joins nothing.
_JOINS_A_RANGE = re.compile(rf"\s*(?:and|og|to|til)\s*|\s*[{_DASH}]\s+|[{_DASH}]", re.I)
#: What stands right before the first number of a range that ends in the unit of both.
_BEGINS_A_RANGE = re.compile(r"(?<!\w)(?:between|mellom)\s{1,3}\Z", re.I)
_RANGE_ROOM = 16


def spoken_number(number: str, said: str, at: int) -> str:
    """``number``, typed by a person, as a brief writes it.

    A unit stands right behind it, or at the end of its pair or its range. A comma is its decimal
    point and the spaces between its groups of three are left out, where it can be read in one way
    only; else it is returned as it is, and :func:`refused_number` says what to ask. It stands
    at ``at`` in ``said``: a group behind a word that names a numbered thing may be that thing's
    number and another one.
    """
    if _TYPED.fullmatch(number) is None:
        return number
    if _IN_GROUPS.search(number) and _NAMED.search(said, max(0, at - _NAMED_ROOM), at):
        return number
    return re.sub(f"[{_SPACES}]", "", number).replace(",", ".")


def one_unit_range(
    said: str, places: Sequence[tuple[int, int]], units: Sequence[str], at: int
) -> tuple[bool, bool]:
    """Whether the number at ``at`` is read by the unit of the next one, and whether it carries it.

    It does both where it begins a range with one unit: ``between`` or ``mellom`` right before it,
    no unit of its own, and nothing but ``and``, ``og``, ``to``, ``til`` or a dash between it and
    the last number, which has one. A word more (``between pins 1,2 and 3,5 V``) makes it a list,
    and so does a number of the same unit joined on behind (``between 1 and 2 A and 3 A``,
    ``between 1 and 2 A or 3 A``, ``between 10-12 V and 15-18 V``): it then carries nothing, and is
    read behind ``and`` alone. Behind a comma (``between 1 and 2 A, 3 A at the start``) is another
    figure and no list.
    ``places`` is where each figure stands, unit and all, and ``units`` the unit of each.
    """
    if units[at] or at + 1 == len(places) or not units[at + 1]:
        return False, False
    (start, end), (following, _) = places[at], places[at + 1]
    if (
        _BEGINS_A_RANGE.search(said, max(0, start - _RANGE_ROOM), start) is None
        or _JOINS_A_RANGE.fullmatch(said, end, following) is None
    ):
        return False, False
    listed = False
    for behind in range(at + 2, len(places)):
        if _JOINS_A_LIST.fullmatch(said, places[behind - 1][1], places[behind][0]) is None:
            break
        if units[behind]:
            listed = units[behind] == units[at + 1]
            break
        # "Or 3" is one more of the same, "and 3 motors" is not.
        listed = listed or _ENDED.match(said, places[behind][1]) is not None
    return not listed or _AND.fullmatch(said, end, following) is not None, not listed


# ------------------------------------------------------------------- the words around a figure

#: The bounds that stood alone before a figure from the first version of the check: compared
#: with each other exactly as they were, so that none is taken for another.
_FIRST = (
    r"at least|at most|not exceed|no more than|no less than|more than|less than|greater than|"
    r"within|up to"
)
_FIRST_BESIDE = re.compile(rf"\b(?P<bound>{_FIRST})\s+\(?\s*[±+−-]?\Z", re.I)
#: How far before a figure such a bound is looked for: the longest one and room, in characters.
_ROOM = 32
#: And how far one is with the words that may stand between it and the figure.
_MORE_ROOM = 120
#: Words that may stand between a bound and its figure and change neither: those that say the
#: figure is only about right, and three that do not.
_ROUGHLY = r"about|around|approximately|approx|roughly|some|say|circa|ca|omtrent|rundt|cirka"
_SOFTENS = rf"{_ROUGHLY}|exactly|only|just"
_FILL = rf"(?:(?:{_SOFTENS}|the|a|an|en|et|of|på)\b[\s:=(]*){{0,3}}"
#: What joins one more figure to a typed range and makes a list of it: ``or 3 A``, ``/ 3 A``.
_JOINS_A_LIST = re.compile(
    rf"\s*(?:(?:and|og|to|til|or|eller|and/or|og/eller|pluss?)(?!\w)|[{_DASH}&/+])\s*{_FILL}[~\u2248]?\s*",
    re.I,
)
_COMPARED = r"\w{1,24}\s+(?:than|enn)"
_BESIDE = re.compile(
    rf"(?:(?<!\w)(?P<bound>{_COMPARED}|max(?:imum|imal|imally)?|maks(?:imum|imalt|imal)?|"
    r"min(?:imum|imalt|imal)?|minst|høyst|tops|above|below|beneath|under|over|beyond|inside|"
    r"outside|innenfor|utenfor|innen|inntil|opptil|opp\s+til|ned\s+til|down\s+to|"
    r"exceed(?:s|ing)?|surpass(?:es|ing)?|overstige[rs]?|overskride[rs]?)(?!\w)|"
    rf"(?P<sign><=|=<|>=|=>|[≤≥<>]))[\s:=(]*{_FILL}[±+−-]?\Z",
    re.I,
)
#: Words of a figure's clause that say which end it is, wherever in the clause they stand.
_IN_THE_CLAUSE = re.compile(
    rf"(?<!\w)(?:(?P<first>{_FIRST})|"
    rf"(?P<word>{_COMPARED}|(?:upper|lower|øvre|nedre)\s+\w{{0,20}}(?:limit|bound|grense)\w{{0,8}}|"
    r"at\s+the\s+(?:very\s+)?(?:most|least)|at\s+very\s+(?:most|least)|the\s+(?:most|least)|"
    r"max|maximum|maximal\w{0,4}|maxes|maks\w{0,20}|minim\w{0,8}|minst\w{0,12}|høyst|"
    r"høyeste?|laveste?|største?|highest|lowest|largest|smallest|biggest|greatest|"
    r"limit\w{0,4}|\w{0,16}grense\w{0,4}|begrens\w{0,6}|caps?|capped|ceiling|threshold|"
    r"terskel\w{0,6}|tops|exceed\w{0,4}|surpass\w{0,4}|overstig\w{0,3}|overskrid\w{0,3}|"
    r"overskred\w{0,3}|opptil|inntil|above|below|beneath|beyond))(?!\w)",
    re.I,
)
#: A bound written after its figure, unless it is the bound of the next one.
_BEHIND = re.compile(
    r"(?P<lead>[\s,(]*)(?P<bound>(?:or|and|eller|og|and/or|og/eller)\s+(?:more|less|fewer|above|"
    r"below|over|under|up|upwards?|down|downwards?|higher|lower|greater|larger|smaller|longer|"
    r"shorter|beyond|mer|mindre|flere|færre|høyere|lavere|større|lenger|lengre|kortere|oppover|"
    r"nedover|opp|ned)|at\s+(?:the\s+)?(?:very\s+)?(?:most|least)|max(?:imum|imal)?|"
    r"maks(?:imum|imalt|imal)?|min(?:imum|imalt|imal)?|minst|høyst|tops|"
    r"(?:(?:and|but|og|men)\s+)?(?:no|not|never|ikke|aldri)\s+(?:any\s+)?(?:more|less|mer|"
    r"mindre|over|under|above|below|higher|lower|høyere|lavere)|\+)(?!\w)"
    r"(?!\s+(?:than|enn|to|til)\b)\.?",
    re.I,
)
#: What follows a bound that belongs to the figure before it and to no thing named after it.
_ENDED = re.compile(
    r"\s*(?:\Z|[.,;:!?)\]\"\u201d\u00bb-]|(?:from|at|on|in|for|when|if|while|with|to|by|of|and|or|"
    r"but|fra|ved|på|i|når|hvis|mens|med|til|av|og|eller|men)\b)",
    re.I,
)
_NEGATION = re.compile(
    r"(?<!\w)(?:not|never|cannot|without|neither|nor|none|nothing|nobody|\w{1,8}n['\u2019]t|"
    r"dont|doesnt|didnt|mustnt|shouldnt|cant|wont|isnt|arent|no(?!\s+(?:more|less)\s+than\b)|"
    r"ikke|ikkje|aldri|uten|utan|ingen|inga|intet|verken|hverken)(?!\w)",
    re.I,
)
#: A bound that says a figure is passed.
_PAST_A_FIGURE = r"(?:\w{1,24}\s+(?:than|enn)|over|above|below|under|beyond)"
#: Words that turn what follows them in a way no rule here reads.
_TURNS = re.compile(
    r"(?<!\w)(?:avoid\w*|prevent\w*|forbid\w*|forbidden|prohibit\w*|refus\w*|unless|except\w*|"
    r"instead\s+of|(?:rather|other|else|different)\s+than|hardly|barely|scarcely|unngå\w*|hindre\w*|"
    r"forby\w*|forbudt|unntatt|bortsett|istedenfor|i\s+stedet|(?:heller|annet|andre|"
    r"annen|annerledes)\s+enn|neppe|knapt|"
    # "It must stop within 5 mm" and "keep it from 5 V" are ordinary: only a thing kept from
    # doing something, and a doing that is stopped above or below a figure, are turned.
    r"refrain\w*|abstain\w*|disallow\w*|ban(?:s|ned|ning)?|fail(?:s|ed)?\s+to|"
    r"(?:keep\w{0,3}|kept|stop\w{0,4})\s+(?:\w+\s+){1,4}from\s+(?:ever\s+)?\w+ing|"
    r"stop\w{0,4}\s+(?:it|them|this|that)\s+(?:ever\s+)?\w+ing|"
    rf"stop\w{{0,4}}\s+\w+ing\s+{_PAST_A_FIGURE}|"
    rf"away\s+from\s+(?:\w+\s+){{0,2}}(?:{_PAST_A_FIGURE}|\Z)|"
    r"la(?:r|tt)?\s+være|avstå\w*|unnlat\w*|nekt\w*|"
    r"(?:stopp|stans|hold)\w{0,3}\s+(?:\w+\s+){1,4}fra\s+å)(?!\w)",
    re.I,
)
_ENDING = re.compile(r"(?:ing|ed|e?s|er?|r)\Z")
_NOT_ALLOWED = re.compile(
    r"(?<!\w)(?:too\s+\w+|unacceptable|forbidden|prohibited|unsafe|for\s+(?:mye|lite|høyt?|lavt?|stor|"
    r"stort|tungt?)|forbudt|uakseptabelt?|farlig|"
    r"below\s+(?:zero|freezing)|under\s+(?:zero|null)|kuldegrader|minusgrader)(?!\w)",
    re.I,
)
_VERB = (
    r"is|are|was|were|be|must|shall|should|will|would|can|may|has|have|does|do|"
    r"er|var|må|skal|bør|kan|vil|har|være|blir"
)
_BEGINS_WITH_A_VERB = re.compile(rf"\s*(?:{_VERB}|as|som)\b", re.I)
_HAS_A_VERB = re.compile(rf"(?<!\w)(?:{_VERB})(?!\w)", re.I)
_SPEAKS_OF_IT = re.compile(
    r"[\s,(]*(?:(?:and|but|og|men)\s+)?(?:that|this|which|it|det|dette|den|som)"
    r"(?:['\u2019]s|\s+(?:is|er|must\s+be|would\s+be|må\s+være|blir))\b",
    re.I,
)
#: A subject or a verb of its own, which begins a statement an earlier negation is not part of.
_NEW_STATEMENT = re.compile(
    r"(?<!\w)(?:it|its|he|she|they|we|i|you|the|this|must|shall|should|will|can|may|has|have|is|"
    r"are|den|det|de|vi|jeg|må|skal|bør|kan|vil|har|er)(?!\w)",
    re.I,
)
_JOINS = r"and|but|when|if|while|because|so|og|men|når|hvis|mens|fordi|så"
#: Joining words an earlier negation is carried over: ``not a lamp that draws more than``.
_CARRIES = r"or|nor|that|which|where|eller|som|der"
_PART = re.compile(
    rf"(?P<soft>[,;:]|\.\.+|(?<!\w)(?:{_JOINS})(?!\w))|(?P<carries>(?<!\w)(?:{_CARRIES})(?!\w))",
    re.I,
)
#: A negation whose verb is still to come where a clause of time or condition breaks in: ``must
#: not when it is cold draw more than``.
_UNFINISHED = re.compile(
    r"(?<!\w)(?:not|never|cannot|\w{1,8}n['\u2019]t|ikke|ikkje|aldri)"
    r"(?:\s+(?:even|ever|only|engang|selv))?[\s,(]*\Z",
    re.I,
)
_BREAKS_IN = re.compile(r"when|if|while|because|når|hvis|mens|fordi", re.I)
_CLAUSE_END = re.compile(rf",|\((?![^()]*\))|(?<!\w)(?:{_JOINS}|which|or|eller|som)(?!\w)", re.I)
#: Looked for at the start of a run of marks only, so that a long run is read once. Points a small
#: letter or a number follows are a pause: ``must not draw... more than``.
_SENTENCE_END = re.compile(r"(?<![.;!?])(?!\.\.+\s+[^\sA-ZÆØÅ])[.;!?]+[\"\u201d\u00bb)]*(?=\s|\Z)")
#: The point of a shortened word, which ends no sentence.
_SHORTENED = re.compile(r"(?<!\w)(max|maks|min|ca|approx|appr|incl|inkl|nr|no)\.(?!\.)", re.I)
_PERHAPS_MINUS = re.compile(
    rf"(?:(?:\A|[\s(])[{_DASH}]\s?|(?<!\w)(?:minus|negative|negativt?)\s+)\(?\Z", re.I
)
#: Words that say where as often as how much: ``spread over 4 wheels``.
_PLACE = re.compile(
    r"above|below|beneath|under|over|beyond|inside|outside|innenfor|utenfor|innen", re.I
)
_RANGE = re.compile(
    rf"\s*(?!(?:up|down|opp|ned)\b)[^\s\d,;]{{0,12}}?\s*(?:[{_DASH}]|to|til|\.\.+|\u2026)\s*", re.I
)
_BETWEEN = re.compile(r"(?<!\w)(?:between|mellom)(?!\w)[^,;]*\Z", re.I)
_AND = re.compile(r"\s*(?:and|og)\s*", re.I)
_EITHER_SIDE = re.compile(r"(?:±|\+/[-\u2212]|\+[-\u2212]|(?<!\w)pluss?[\s/-]minus)\s*\(?\Z", re.I)
#: Bounds that begin a statement of their own right after a comma: ``not loud, at most 5 W``. Any
#: other there may go on with what was negated: ``must not draw, when cold, more than 5 A``.
_STANDS_ALONE = re.compile(r"at (?:most|least)|no (?:more|less) than|within|up to|m(?:ax|in)imum")
#: How far back a negation is looked for, in characters: more than any one statement is long, and
#: a bound on the work a long line makes.
_REACH = 400
#: Bounds this module reads that are one bound in two spellings or two languages.
_ONE_BOUND = (
    (re.compile(r"max(?:imum|imal|imally|es)?|maks(?:imum|imal[te]?)?|høyst|<=|=<|≤"), "maximum"),
    (re.compile(r"min(?:imum|imalt?|imale)?|minst|>=|=>|≥"), "minimum"),
    (re.compile(r"below|under|<"), "below"),
    (re.compile(r"above|over|>"), "above"),
    # Marked, so that "never exceed" is not taken for "not exceed", one of the first bounds.
    (re.compile(r"exceed(?:s|ing|ed)?"), "exceed …"),
)  # fmt: skip
#: The phrases that set the same limit, one row for each end, as :func:`wordings` reads them:
#: ``max``, ``maks``, ``høyst`` and ``≤`` are ``maximum`` there, ``ikke mer enn`` is ``not mer enn``
#: and ``must not draw more than`` is ``not more than``. Closed: a phrase in no row is compared by
#: its words. ``less than``, ``below``, ``up to``, ``more than`` and ``above`` belong to neither.
#: ``never exceed`` does not either: it is read as ``not exceed …``, and so is ``need not ever
#: exceed``, which sets no limit.
SAME_LIMIT = (
    (
        "at most", "no more than", "not more than", "maximum", "not mer enn",
        "or less", "eller mindre", "not exceed",
    ),
    (
        "at least", "no less than", "not less than", "minimum", "not mindre enn",
        "or more", "eller mer",
    ),
)  # fmt: skip
_COMPARISON = re.compile(rf"(?<!\w){_COMPARED}(?!\w)")
#: Words between a negation and its comparison that leave another limit: ``not much more than``,
#: ``not only more than``, ``not necessarily less than``.
_LOOSENED = re.compile(
    r"(?<!\w)(?:\w{1,20}ly|much|far|lot|many|bit|little|just|always|often|"
    r"way|deal|uncommon|unusual|rare|"
    r"mye|langt|stort|særlig|vesentlig|betydelig|litt|noe|bare|kun|alltid|ofte|nødvendigvis|"
    r"uvanlig|nevneverdig|normalt|vanligvis)(?!\w)",
    re.I,
)
_SOFTENED = re.compile(rf"(?<!\w)(?:{_SOFTENS})(?!\w)", re.I)
#: The phrases of the table that stand behind their figure.
_BEHIND_ITS_FIGURE = frozenset({"or less", "eller mindre", "or more", "eller mer"})
_NEARLY = r"almost|nearly|nesten|om\s+lag|omlag"
#: Right before a figure whose bound stands behind it: it is only about right, or only that.
_ABOUT_IT = re.compile(
    rf"(?:(?<!\w)(?:{_SOFTENS}|{_NEARLY})(?!\w)|[~\u2248])[\s:=(]*{_FILL}\Z", re.I
)
#: The same without ``only``, ``just`` and ``exactly``, which leave ``at most`` what it is.
_ROUGHLY_IT = re.compile(
    rf"(?:(?<!\w)(?P<word>{_ROUGHLY}|{_NEARLY})(?!\w)|[~\u2248])[\s:=(]*{_FILL}\Z", re.I
)
#: Words right before a phrase that make it no limit.
_NO_NEED = re.compile(r"(?<!\w)(?:need|might|may\s+or\s+may)\s+\Z", re.I)
#: Words anywhere in the sentence of such a phrase that make it no limit, or one that does not
#: always hold: a question why, how it mostly is, and what is left out of it.
_NOT_ALWAYS = re.compile(
    r"(?<!\w)(?:why|hvorfor|normally|usually|generally|typically|mostly|often|rarely|ideally|"
    r"preferably|hopefully|probably|possibly|perhaps|maybe|sometimes|normalt|vanligvis|ofte|"
    r"helst|kanskje|trolig|"
    r"except\w*|unless|(?:apart|aside)\s+from|other\s+than|briefly|brief\s+(?:peak|spike|burst|moment|period|time)s?|momentarily|occasionally|"
    r"now\s+and\s+then|from\s+time\s+to\s+time|most\s+of|mainly|largely|averaged|on\s+average|in\s+general|"
    # "The average current must not exceed 5 A" bounds an average, and does it always.
    r"average(?=\s*(?:\Z|[,;:)]|(?:at|on|over|in|for|of|and|or|but|when|while|if)\b))|"
    r"as\s+a\s+rule|in\s+(?:most|many|some)\s+\w+|by\s+and\s+large|on\s+the\s+whole|"
    r"unntatt|unntak\w*|bortsett|kortvarig\w*|av\s+og\s+til|til\s+vanlig|snitt|gjennomsnitt\w*|"
    r"generelt|som\s+regel|stort\s+sett|for\s+det\s+meste|det\s+meste\s+av|mesteparten|"
    r"i\s+hovedsak|i\s+(?:de\s+)?(?:fleste|mange|noen)\s+\w+)(?!\w)",
    re.I,
)
_LONGER_OR_OFTENER = (
    r"(?<!\w)(?:longer\s+than|(?:lenger|lengre)\s+enn|"
    r"(?:more|mer)\s+(?:often\s+)?(?:than|enn)\s+(?:once|twice|\w{1,24}\s+(?:times?|ganger)))(?!\w)"
)
#: A time a limit holds for, or a time or a count it may be passed for: ``for more than 2 s``,
#: ``for very long``, ``more than 3 times``.
_FOR_A_TIME = re.compile(
    r"(?<!\w)(?:for|over|during|i)\s+(?:[^\s,;]{1,24}\s+){0,6}?(?:"
    r"\d[\d.,]*\s?(?:ms|s|min|h|t)|(?:\d[\d.,]*\s?)?(?:long|longer|(?<=a\s)while|moments?|instant|times?|"
    r"periods?|(?:milli)?seconds?|secs?|minutes?|mins?|hours?|days?|lenge|lenger|tid|stund|"
    r"øyeblikk|periode[rn]?|(?:milli)?sekund(?:er)?|minutt(?:er)?|timer?|dag(?:er)?))(?!\w)|"
    + _LONGER_OR_OFTENER,
    re.I,
)
#: The same for an older phrase of the table (:func:`_times`), where a thing the limit is for is no
#: time: ``for the timer``, ``for long life``, ``for both motors at the same time``. A time in
#: figures is read as above. Another one is not, where ``the`` or ``at`` names something else on the
#: way to it, or where the word for it goes on with the name of a thing (``for the hour hand``).
_FIGURES_OF_TIME = (
    r"\d[\d.,]*\s?(?:ms|s|min|h|t|times?|periods?|(?:milli)?seconds?|secs?|minutes?|mins?|hours?|"
    r"days?|(?:milli)?sekund(?:er)?|minutt(?:er)?|timer?|dag(?:er)?)"
)
_A_TIME_ITSELF = (
    r"(?:(?<=a\s)while|moments?|instant|times|periods|(?:milli)?seconds|secs?|minutes|mins?|hours|"
    r"days|lenge|lenger|tid|stund|øyeblikk|periode[rn]?|(?:milli)?sekund(?:er)?|minutt(?:er)?|"
    r"(?<!the\s)(?<!a\s)timer|dag(?:er)?)(?!\w|-\w)"
)
_A_TIME_OR_A_NAME = (
    r"(?:long|longer|(?<!the\s)(?<!same\s)(?<!first\s)time|period|(?:milli)?second|minute|hour|day)"
    rf"(?!\w|-\w)(?={_ENDED.pattern}|\s+(?:{_NEW_STATEMENT.pattern}|"
    r"(?:after|before|during|only|etter|før|bare)(?!\w)))"
)
_NO_THING = (
    r"(?!at\s+(?!(?:the\s+)?(?:most|least)\s)|"
    rf"the\s+(?!(?:very\s+)?(?:first|last|next)\s|{_A_TIME_ITSELF}|{_A_TIME_OR_A_NAME}|"
    r"(?:[^\s,;]{1,24}\s+){1,2}(?:period|seconds|minutes|hours)(?!\w|-\w)))"
)
_FOR_THAT_LONG = re.compile(
    rf"(?<!\w)(?:for|over|during|i)\s+(?:(?:[^\s,;]{{1,24}}\s+){{0,6}}?{_FIGURES_OF_TIME}(?!\w)|"
    rf"(?:{_NO_THING}[^\s,;]{{1,24}}\s+){{0,6}}?(?:{_A_TIME_ITSELF}|{_A_TIME_OR_A_NAME}))|"
    + _LONGER_OR_OFTENER,
    re.I,
)
#: How far before and behind a limit such a time is looked for, in characters.
_TIME_ROOM = 160
_MUCH = r"(?:(?:too|very|so|a|an|any)\s+)?(?:much|far|lot|great|more|wide)(?!\w)"
#: And words behind the figure of ``not exceed`` that say by how much or how often it may be.
_BY_HOW_MUCH = re.compile(
    rf"[\s,(]*(?:(?:by|for\s+long|too|so|very|regularly)(?!\w)|{_LOOSENED.pattern})|"
    rf".*?(?<!\w)by\s*(?:\Z|{_MUCH})",
    re.I | re.S,
)
#: The rest is what an older phrase of the table is held to beside these (:func:`_hedges`).
_BY_MUCH = re.compile(rf"(?<!\w)by\s+{_MUCH}", re.I)
#: The noun ``average`` before a limit is what the limit is on, and it holds always.
_AN_AVERAGE = re.compile(r"average|gjennomsnitt|snitt", re.I)
_ON_IT = re.compile(r"(?<!\w)(?:on|in|i|på)\s+\Z", re.I)
_JOINS_ON = re.compile(r"(?<!\w)(?:and|but|og|men)(?!\w)", re.I)
_PARTED = re.compile(rf"[,;(]|{_JOINS_ON.pattern}", re.I)
_PARTED_RIGHT_AFTER = re.compile(rf"\s*(?:[,;)]|{_JOINS_ON.pattern})", re.I)
_AND_THEN = re.compile(rf"(?<!\w)(?:and|og)\s+{_NEW_STATEMENT.pattern}", re.I)
_ONLY = r"(?:only|just|bare|kun)\s+"
#: What may stand between a limit and a time it is said for: ``at most 5 A, but only for 2 s``.
_LEADS_ON = re.compile(
    rf"\s*(?P<parted>[,;][\s,;(]*(?:(?:but|men)\s+)?(?:(?:(?:and|og|though)\s+)?{_ONLY})?|"
    rf"(?:but|men)\s+(?:{_ONLY})?|(?:and|og|though)\s+{_ONLY})?",
    re.I,
)
#: What leaves nothing out of a limit, though it names an exception or a peak.
_NONE_LEFT_OUT = re.compile(
    r"(?<!\w)(?<!not\s)(?<!ikke\s)(?:(?:no|without|uten|ingen)\s+(?:any\s+)?(?=exception|unntak)|"
    r"(?:no|ingen|not\s+even|ikke\s+engang)\s+(?=brief|momentar|kortvarig))",
    re.I,
)
#: Words that loosen a limit in one way, in two spellings or two languages.
_ONE_LOOSENING = (
    (re.compile(r"averaged?|on average|snitt|gjennomsnitt\w*"), "on average"),
    (re.compile(r"except\w*|(?:apart|aside) from|other than|unntatt|unntak\w*|bortsett"), "except"),
    (
        re.compile(
            r"normally|usually|generally|typically|in general|as a rule|"
            r"normalt|vanligvis|generelt|som regel|til vanlig"
        ),
        "as a rule",
    ),
)  # fmt: skip
#: ``5 A max. Usually``: the point of a shortened bound is read as a space, and here it ended the
#: sentence as well.
_ENDS_SHORTENED = re.compile(r"(?<!\w)(?i:max|maks|min)\s{2,}(?=[A-ZÆØÅ])")
_A_NUMBER = re.compile(NUMBER)
_ITS_FIGURE = re.compile(rf"(?:\s+[^\s\d,;]+){{0,3}}[\s:=]+(?P<number>{NUMBER})\s?")
_BEGINS_WITH_A_TIME = re.compile(rf"\s*(?:{_FOR_THAT_LONG.pattern})", re.I)
#: Between a time and the limit whose figure it names: ``for a run time of at least 2 h``.
_SAID_OF_THE_FIGURE = re.compile(r"\s*(?:of|på|:|=)\s*", re.I)
#: ``i`` is Norwegian for ``for`` or ``in``, and the English ``I`` too: a time behind it is one
#: right behind the limit, or in so few words (``i 2 timer``).
_MOST_AFTER_I = 3
#: Words of :data:`_IN_THE_CLAUSE` that name a limit and do not say on which side of it one is.
_NAMES_A_LIMIT = re.compile(
    r"limit\w{0,4}|\w{0,16}grense\w{0,4}|begrens\w{0,6}|caps?|capped|ceiling|threshold|"
    r"terskel\w{0,6}",
    re.I,
)
#: What :data:`_IN_THE_CLAUSE` leaves out and may still turn a bound that stands behind it: a sign,
#: a word that may only say where, a word for how seldom.
_MAY_TURN = re.compile(
    r"<|>|[≤≥]|(?<!\w)(?:under|over|inside|outside|innenfor|utenfor|innen|"
    r"(?:opp|ned)\s+til|down\s+to|past|forbi|seldom|rarely|sjeldent?)(?!\w)",
    re.I,
)
#: And what may turn it behind the figure: ``from max 5 A upwards``.
_GOES_ON = re.compile(r"(?<!\w)(?:upwards?|downwards?|oppover|nedover)(?!\w)", re.I)

#: A limit right before another one, with nothing between them but an article and what kind of limit
#: the next one is: ``at least max``, ``above the rated maximum``. ``up to`` and ``within`` are left
#: out: ``up to a maximum of`` and ``up to at least`` are ordinary, and say what the last word says.
_THE = r"the|its|den|det|de"
_WHERE_OR_PAST = r"above|below|beneath|beyond|over|under|outside|utenfor"
_OUTER = re.compile(
    r"(?:(?<!\w)(?P<bound>at\s+(?:least|most)|no\s+(?:more|less)\s+than|"
    rf"{_COMPARED}|max(?:imum|imal|imally)?|maks(?:imum|imalt|imal)?|min(?:imum|imalt|imal)?|minst|"
    rf"høyst|{_WHERE_OR_PAST}|exceed(?:s|ing)?|surpass(?:es|ing)?|overstige[rs]?|"
    r"overskride[rs]?)\s|(?P<sign><=|=<|>=|=>|[≤≥<>]))\s*"
    rf"(?:(?:{_SOFTENS})\s+){{0,2}}"
    rf"(?:(?:(?P<the>{_THE})|(?P<a>an?|en|et))\s+(?:(?:rated|allowed|permitted|permissible|"
    r"absolute|specified|stated|given|set|usual|normal|nominal|required|recommended|safe|legal|"
    r"tillatte|angitte|oppgitte|absolutte|nominelle|vanlige|anbefalte|gitte|sikre)\s+){0,2})?\Z",
    re.I,
)
#: A maximum or minimum of a thing named between it and its figure: ``maximum current of 5 A``.
_OF_A_THING = re.compile(
    r"(?<!\w)(?P<bound>max(?:imum|imal)?|maks(?:imum|imal[te]?)?|min(?:imum|imal[te]?)?)"
    rf"(?:\s+\w{{1,24}}){{1,2}}\s+(?:of|på)\s+{_FILL}\Z",
    re.I,
)
#: A negation of the bound right behind it: ``at least not more than``.
_ITS_OWN_NOT = re.compile(r"(?<!\w)(?:not|never|ikke|aldri)\s+\Z", re.I)
#: ``its maximum less than 5 A`` speaks of a maximum and bounds it once.
_A_NOUN = re.compile(r"(?<!\w)(?:the|an?|its|en|et|sin|sitt)\s+(?:\w{1,24}\s+)?\Z", re.I)
_A_MAXIMUM = re.compile(r"m(?:ax|aks|in(?!st))\w*", re.I)
#: Before a limit it makes ``at or below``: what is at the next limit is not past it.
_AT_IT_OR = re.compile(
    r"(?<!\w)(?:at|on|på|equal(?:\s+to)?|lik|likt|like)\s+(?:or|eller)\s+\Z", re.I
)
#: ``min`` for minutes: ``for some min max 5 A``.
_MINUTES = re.compile(r"(?<!\w)(?:some|few|several|many|noen|få|flere|mange|par)\s+\Z", re.I)
#: Words after which ``above`` and ``under`` say how much and not where or when.
_IS = r"is|are|be|was|were|er|var|være"
_KEEPS = r"stay(?:s|ing)?|keep(?:s|ing)?|kept|remain(?:s|ing)?|hold(?:e[rs]?)?|ligge[r]?"
_TAKES = (
    r"draw(?:s|ing)?|use[sd]?|need(?:s|ed)?|give[sn]?|deliver(?:s|ed)?|weigh(?:s|ing)?|"
    r"reach(?:es)?|trekke[r]?|veie[r]?|bruke[r]?|gir?"
)
_WELL = r"\s+(?:(?:well|far|always|godt|langt|alltid)\s+)?\Z"
_IS_IT = re.compile(rf"(?<!\w)(?:{_IS}){_WELL}", re.I)
_KEEPS_IT = re.compile(rf"(?<!\w)(?:{_KEEPS}){_WELL}", re.I)
_TAKES_IT = re.compile(rf"(?<!\w)(?:{_TAKES}){_WELL}", re.I)
#: And after which ``over`` says for how long or how far, as it does before the things of
#: :data:`_EXTENT`: ``over the maximum period of 5 s``.
_SPREAD = re.compile(
    r"(?<!\w)(?:spread|averaged?|distributed|divided|fordelt?|spredt|delt)\s+\Z", re.I
)
_EXTENT = re.compile(
    r"(?<!\w)(?:period|time|duration|length|distance|width|height|span|range|area|surface|"
    r"stroke|travel|tid|varighet|lengde|avstand|bredde|høyde|flate|område|strekning)(?!\w)",
    re.I,
)
#: The bounds that keep a figure down, and those that keep it up.
_KEEPS_DOWN = re.compile(
    r"(?:less|fewer|lower|smaller|shorter|lighter|mindre|færre|lavere|kortere|lettere)\s+(?:than|enn)|"
    r"below|beneath|up to|within|innen|innenfor|inntil|opptil|opp til|inside|tops",
    re.I,
)
_KEEPS_UP = re.compile(
    r"(?:more|greater|higher|larger|longer|heavier|mer|flere|høyere|større|lengre|tyngre)\s+"
    r"(?:than|enn)|above|beyond|outside|utenfor|down to|ned til|exceed …|surpass\w*|overst\w+|"
    r"overskr\w+",
    re.I,
)
_NO_ROW_BUT_THE_SAME_WAY = re.compile(r"up to|within|innen|inntil|opptil|opp til", re.I)
_PASSES = re.compile(r"(?:not )?exceed\w*|surpass\w*|overst\w+|overskr\w+", re.I)
#: How many limits before one figure are looked at.
_MOST_LIMITS = 8


class Wording(NamedTuple):
    """The words around one figure, read.

    ``bound`` is every word that bounds or turns it, in one form, and empty where there is none;
    ``beside`` whether a bound stands right before or right after it, a word that may only say
    where (``over 4 wheels``) left out; ``clear`` whether the words can be read in one way only.
    ``hedges`` is why an older phrase of the table does not set its limit plainly
    (:func:`_hedges`), empty where it does. ``whole`` is whether they may be looked up in
    :data:`SAME_LIMIT`: a comparison among them stands right before the figure, no word stands in
    the bound or between it and the figure that leaves another limit, no word of another limit
    stands around it (:func:`_alone`), and one of the phrases :func:`_says_the_limit` holds to
    more is said plainly.
    """

    bound: str
    beside: bool
    clear: bool
    whole: bool
    hedges: tuple[str, ...] = ()


def limit(bound: str) -> str:
    """The first phrase of the row of :data:`SAME_LIMIT` that ``bound`` is in, or nothing.

    The whole bound is looked up, so one with any other word in it (``not at most``, ``at most …``,
    the end of a range) is in no row. ``bound`` is only what was read: whether the text holds
    another limit's word beside it is :attr:`Wording.whole`.
    """
    return next((row[0] for row in SAME_LIMIT if bound in row), "")


def loosenings(hedges: Sequence[str]) -> frozenset[str]:
    """``hedges`` of a :class:`Wording` as compared: ``snitt`` and ``on average`` are one."""
    return frozenset(
        next((one for pattern, one in _ONE_LOOSENING if pattern.fullmatch(hedge)), hedge)
        for hedge in hedges
    )


def _said(bound: str) -> str:
    """A bound's words in small letters, one space between them, in the spelling compared."""
    words = " ".join(bound.casefold().split())
    return next((one for pattern, one in _ONE_BOUND if pattern.fullmatch(words)), words)


def _turned(word: str) -> str:
    """A word that turns a figure, in one form: ``avoids`` and ``avoiding`` are ``avoid``."""
    return _ENDING.sub("", " ".join(word.casefold().split()))


def _loose(text: str) -> list[str]:
    """The words of ``text`` that say which end a figure is, but stand not right beside it.

    One of the first bounds is marked with an ellipsis: ``at most about`` is not ``at most``.
    """
    found = []
    for match in _IN_THE_CLAUSE.finditer(text):
        first = match["first"]
        found.append(" ".join(first.casefold().split()) + " …" if first else _said(match["word"]))
    return found


def _of_the_figure(before: str) -> str:
    """The end of ``before``, the words since the last figure, that speaks of the next figure.

    What stands before the last comma or joining word is left out, unless what follows it only
    goes on with it: ``the maximum current, measured cold, is``, ``the maximum is, say,``.
    """
    ends = list(_CLAUSE_END.finditer(before))
    if not ends:
        return before
    last = ends[-1]
    rest = before[last.end() :]
    alone = re.fullmatch(rf"[\s:=(]*{_FILL}", rest, re.I) is not None
    if last.group() in ",(" and (alone or _BEGINS_WITH_A_VERB.match(rest)):
        return before
    return rest


def _of_the_last(after: str) -> str:
    """The start of ``after`` that still speaks of the figure before it."""
    ended = _CLAUSE_END.search(after)
    if ended is None or _SPEAKS_OF_IT.match(after, ended.start()):
        return after
    return after[: ended.start()]


def _negated(said: str, start: int, at: int, clause: int, bound: str) -> tuple[bool, bool]:
    """Whether a negation reaches the bound at ``at``, and whether that can be told.

    ``start`` is where the sentence begins, ``clause`` where the words since the last figure do.
    """
    part, carries, unfinished = max(start, clause), False, False
    for match in _PART.finditer(said, part, at):
        part, carries = match.end(), match["carries"] is not None
        unfinished = _BREAKS_IN.fullmatch(match.group()) is not None and (
            _UNFINISHED.search(said, max(start, match.start() - _ROOM), match.start()) is not None
        )
    here = [one for one in _NEGATION.finditer(said, part, at)]
    if here:
        return True, len(here) == 1
    earlier = max(start, at - _REACH)
    if carries and _TURNS.search(said, earlier, part) is not None:
        return False, False
    if _NEGATION.search(said, earlier, part) is None:
        return False, True
    if unfinished:
        return False, False
    between = said[part:at]
    if carries:
        return False, False
    paused = said[part - 1 : part] == "."
    if not between.strip(" (") and not paused and _STANDS_ALONE.match(bound):
        return False, True
    return False, _NEW_STATEMENT.search(between) is not None


def _right_before(said: str, clause: int, beside: re.Match[str], start: int) -> bool:
    """Whether no word stands between ``beside`` and its figure at ``start``.

    Nor may one between it and the negation before it leave another limit. ``clause`` is where the
    words since the last figure begin.
    """
    between = said[beside.end("bound") : start] if beside["bound"] else ""
    if re.search(r"\w", between):
        return False
    turned = [one.end() for one in _NEGATION.finditer(said, clause, beside.start())]
    return not turned or _LOOSENED.search(said, turned[-1], beside.start()) is None


def _alone(bound: str, ahead: str, behind: str) -> bool:
    """Whether no word of another limit than ``bound`` stands in the text around it.

    Of two bounds before a figure the one nearest to it is read: ``at least max 5 A`` and ``above
    the maximum of 5 A`` are ``maximum``, and neither says ``at most``. ``ahead`` is the text
    before the bound, or before the figure where the bound does not stand right beside it, and
    ``behind`` the text after the figure and its bound that still speaks of it. A word that may
    only say where or when counts before the figure (``under load, max 5 A``), and not after it.
    """
    if _MAY_TURN.search(ahead) or _GOES_ON.search(behind) or _BEHIND.match(behind):
        return False
    row = limit(bound)
    for text, place_counts in ((ahead, True), (behind, False)):
        for match in _IN_THE_CLAUSE.finditer(text):
            word = _said(match.group())
            if _NAMES_A_LIMIT.fullmatch(word) or limit(word) == row:
                continue
            if place_counts or not _PLACE.fullmatch(word):
                return False
    return True


def _side(bound: str, turned: bool) -> int:
    """Which way ``bound`` keeps a figure: 1 for down, -1 for up, 0 where it cannot be told."""
    row = limit(bound)
    if row:
        side = 1 if row == SAME_LIMIT[0][0] else -1
    elif _KEEPS_DOWN.fullmatch(bound):
        side = 1
    else:
        side = -1 if _KEEPS_UP.fullmatch(bound) else 0
    return -side if turned else side


def _says_how_much(outer: re.Match[str], ahead: str, after: str, thing: str) -> bool:
    """Whether ``outer``, a word that may only say where or when, bounds the limit behind it.

    ``above the maximum of 5 A`` does; ``the lamp above max 5 W``, ``above the max 5 A fuse``,
    ``under a maximum load of 5 A`` and ``over a maximum of 5 s`` may not, and are left as read.
    ``thing`` is the text from that limit to the figure, ``ahead`` what stands before ``outer``.
    """
    word = outer["bound"].casefold()
    if _ENDED.match(after) is None:
        return False
    if _KEEPS_IT.search(ahead):
        return True
    if word == "under":
        return _IS_IT.search(ahead) is not None and outer["the"] is not None
    if word in ("outside", "utenfor"):
        return outer["the"] is not None
    if _IS_IT.search(ahead) or _TAKES_IT.search(ahead):
        return True
    if word == "over":
        return (
            outer["the"] is not None
            and _SPREAD.search(ahead) is None
            and _EXTENT.search(thing) is None
        )
    return outer["the"] is not None or outer["a"] is not None or not ahead.strip()


def _two_limits(
    said: str, clause: int, start: int, after: str, beside: re.Match[str] | None, behind: bool
) -> bool:
    """Whether two limits that are not the same both bear on the figure at ``start``.

    ``beside`` is the bound right before the figure, and the one before that is looked at only
    where nothing parts the two: no comma, no other word, no figure. ``clause`` is where the words
    since the last figure begin, and ``behind`` whether there is such a figure: a bound right
    behind it is its own (``3 A minimum max 5 A``, ``3 V, at least max 5 A``). A comparison that
    keeps a figure neither up nor down (``sooner than``) is no second limit, and ``at or below the
    maximum`` is the maximum.
    """
    inner = beside or _OF_A_THING.search(said, max(clause, start - _MORE_ROOM), start)
    if inner is None:
        return False
    written = inner["bound"] or inner["sign"]
    bound = _said(written)
    if _PLACE.fullmatch(written) or bound == "within" or _PASSES.fullmatch(bound):
        # "At least over 4 wheels", "at least within 5 mm" and "at least not exceed 5 A" may
        # bound the figure once.
        return False
    at = inner.start()
    own = _ITS_OWN_NOT.search(said, max(clause, at - _ROOM), at)
    side = _side(bound, own is not None)
    row = limit(f"not {bound}" if own is not None else bound)
    at = at if own is None else own.start()
    for _ in range(_MOST_LIMITS):
        outer = _OUTER.search(said, max(clause, at - _MORE_ROOM), at)
        if outer is None:
            return False
        first = max(clause, outer.start() - _REACH)
        ahead = said[first : outer.start()]
        right_behind = behind and first == clause and re.search(r"\w", ahead) is None
        if right_behind and (not re.search("[,;:]", ahead) or _BEHIND.match(said, clause)):
            return False
        words = outer["bound"] or outer["sign"]
        if re.fullmatch(_WHERE_OR_PAST, words, re.I) and not _says_how_much(
            outer, ahead, after, said[at:start]
        ):
            return False
        if _A_MAXIMUM.fullmatch(words) and _A_NOUN.search(ahead):
            return False
        if words.casefold() == "min" and _MINUTES.search(ahead):
            return False
        for match in _PART.finditer(ahead):
            first = outer.start() - len(ahead) + match.end()
        turned = _NEGATION.search(said, first, outer.start()) is not None
        words = _said(words)
        same = limit(f"not {words}" if turned else words)
        if not (same and same == row):
            other = _side(words, turned)
            if not other or not side:
                return False
            if other != side:
                return True
            # "At or below the maximum", "not above the maximum" and "at most up to" say one thing
            # twice.
            at_it = _AT_IT_OR.search(ahead)
            if at_it is not None:
                at = outer.start() - len(ahead) + at_it.start()
                continue
            if not turned and _NO_ROW_BUT_THE_SAME_WAY.fullmatch(bound) is None:
                return True
        at = outer.start()
    return False


def _for_a_time(sentence: str, at: int, end: int) -> bool:
    """Whether the limit from ``at`` to ``end`` of its ``sentence`` is said of a time only.

    The time stands in the clause of the limit, before or behind it, or begins the sentence. A
    figure between them parts nothing: ``not exceed 5 A at 12 V for more than 2 s``.
    """
    before = _of_the_figure(sentence[max(0, at - _TIME_ROOM) : at])
    if _FOR_A_TIME.match(sentence, 0, at) or _FOR_A_TIME.search(before):
        return True
    behind = sentence[end : end + _TIME_ROOM].lstrip(" ,(")
    # With the joining word itself, which is the end of "for a while".
    closes = _CLAUSE_END.search(behind)
    return _FOR_A_TIME.search(behind if closes is None else behind[: closes.end()]) is not None


def _says_the_limit(
    said: str, sentence: int, places: tuple[int, int, int, int], bound: str, after: str
) -> bool:
    """Whether a phrase that stands behind its figure, or ``not exceed``, sets just that limit.

    ``places`` is where the words since the last figure begin, where those that bound the figure
    do, where the figure does, and where the figure and its bound end; ``sentence`` is where their
    sentence begins and ``after`` the text behind them. ``about 5 A or less``, ``need not exceed
    5 A``, ``not exceed 5 A by much``, ``not exceed 5 A for more than 2 s``, ``5 A or less on
    average`` and a question do not. The other phrases of the table keep their row, and
    :func:`_hedges` says what loosens them.
    """
    clause, at, start, end = places
    behind = bound in _BEHIND_ITS_FIGURE
    if not behind and bound != "not exceed":
        return True
    ahead = said[clause:at]
    if _NO_NEED.search(ahead):
        return False
    if behind and _ABOUT_IT.search(ahead[-_MORE_ROOM:]):
        return False
    closes = _SENTENCE_END.search(said, start, start + _REACH)
    if closes is not None and "?" in closes.group():
        return False
    # Across the other figures of the sentence: "not exceed 5 A at 12 V by much".
    until = start + _REACH if closes is None else closes.start()
    if not behind and (
        _BY_HOW_MUCH.match(_of_the_last(after)) or _BY_HOW_MUCH.match(_of_the_last(said[end:until]))
    ):
        return False
    begins = max(sentence, at - _REACH)
    whole = said[begins:until]
    return _NOT_ALWAYS.search(whole) is None and not _for_a_time(whole, at - begins, end - begins)


def _of_a_near_figure(said: str, hedge: re.Match[str], own: str, down: bool, end: int) -> bool:
    """Whether ``hedge`` is said of another figure of the same unit that keeps the limit anyway.

    ``at most 5 A, on average 2 A`` and ``ideally 1 kg, at most 2 kg``: both are plain limits.
    ``own`` is the limit's figure, unit and all, which ends at ``end``, and ``down`` whether it is
    a most. A comma or a joining word parts the two.
    """
    written = _A_NUMBER.match(own)
    unit = "" if written is None else own[written.end() :].strip()
    near = _ITS_FIGURE.match(said, hedge.end(), hedge.end() + _MORE_ROOM)
    if written is None or near is None or not unit or _TURNS.match(hedge.group()):
        return False
    after = near.end() + len(unit)
    if not said.startswith(unit, near.end()) or said[after : after + 1].isalnum():
        return False
    if hedge.start() >= end:
        parted = _PARTED.search(said, end, hedge.start())
    else:
        parted = _PARTED_RIGHT_AFTER.match(said, after)
    ours, other = (
        number_text(spoken_number(one, "", 0)) for one in (written.group(), near["number"])
    )
    if parted is None or not plain_number(ours) or not plain_number(other):
        return False
    return float(other) < float(ours) if down else float(other) > float(ours)


def _is_a_time(found: re.Match[str]) -> bool:
    """Whether ``found`` is no English sentence about a time: ``I want it to run for 2 h``."""
    words = found.group().split()
    return words[0].casefold() != "i" or len(words) <= _MOST_AFTER_I


def _a_time(said: str, at: int, end: int, *, behind: bool = False) -> re.Match[str] | None:
    """The first time between ``at`` and ``end``; ``behind`` where a limit ends at ``at``."""
    found = _FOR_THAT_LONG.search(said, at, end)
    while found is not None and not _is_a_time(found):
        if behind and not said[at : found.start()].strip():
            break
        found = _FOR_THAT_LONG.search(said, found.start() + 1, end)
    return found


def _times(said: str, sentence: int, at: int, start: int, end: int, until: int) -> list[str]:
    """The times the limit between ``at`` and ``end`` is said for: ``for more than 2 s``.

    Looked for in the part of the sentence the limit stands in, at the sentence's start, and right
    behind a comma. In ``run for 2 h, at most 5 A, run for 2 h`` neither time is the limit's.
    """
    begins = max(sentence, at - _TIME_ROOM)
    for match in _CLAUSE_END.finditer(said, begins, at):
        begins = match.end()
    room = min(until, end + _TIME_ROOM)
    lead = _LEADS_ON.match(said, end, room)
    parted = lead is not None and lead["parted"] is not None
    if lead is not None and parted:
        after = _FOR_THAT_LONG.match(said, lead.end(), room)
    else:
        closes = _CLAUSE_END.search(said, end, room)
        after = _a_time(said, end, room if closes is None else closes.end(), behind=True)
    if after is not None and parted and not _is_a_time(after):
        after = None
    first = _BEGINS_WITH_A_TIME.match(said, sentence, min(at, sentence + _REACH))
    found = (
        first if first is not None and _is_a_time(first) else None,
        _a_time(said, begins, at),
        _a_time(said, at, start),
        after,
    )
    # "For a run time of at least 2 h" names the figure. A time in figures is one in any language,
    # and its own figure is compared by itself.
    return [
        "for a time" if re.search(r"\d", one.group()) else one.group()
        for one in found
        if one and not _SAID_OF_THE_FIGURE.fullmatch(said, one.end(), max(at, one.end()))
    ]


def _hedges(
    said: str, sentence: int, places: tuple[int, int, int, int], own: str, bound: str
) -> tuple[str, ...]:
    """Why an older phrase of the table does not set its limit plainly, in words; empty if it does.

    ``places`` is as for :func:`_says_the_limit`, whose rule this is, for the phrases that stand
    right before a figure or behind it: a question, a figure that is only about right, a negation
    that is loosened (``not much more than``, ``need not draw more than``), and a limit for a time,
    on average, as a rule or but for something. ``own`` is the figure, unit and all. These phrases
    are the ordinary ones, and the rule is narrower for them: ``they need no more than 5 A`` is
    plain, and what is said of another thing in the sentence is left out: ``it
    usually stands still and draws at most 5 A``, ``at most 5 A, on average 2 A``, ``the average
    current is at most 5 A``, ``it runs for 2 h and draws at most 5 A``.
    """
    clause, at, start, end = places
    found: list[str] = []
    rough = _ROUGHLY_IT.search(said, max(clause, start - _MORE_ROOM), start)
    if rough is None and at < start:
        own_not = _ITS_OWN_NOT.search(said, max(clause, at - _ROOM), at)
        limit_at = at if own_not is None else own_not.start()
        rough = _ROUGHLY_IT.search(said, max(clause, limit_at - _MORE_ROOM), limit_at)
        # "Data about at least 3 axes" speaks of the data, "the rules say at most 5 A" of the rules.
        if rough is not None and (rough["word"] or "").casefold() in ("about", "around", "say"):
            rough = None
    if rough is not None:
        found.append("only about right")
    closes = _SENTENCE_END.search(said, start, start + _REACH)
    until = min(len(said), start + _REACH) if closes is None else closes.start()
    asked = closes is not None and "?" in closes.group()
    begins = max(sentence, start - _REACH)
    for match in _ENDS_SHORTENED.finditer(said, begins, at):
        sentence = begins = match.end()
    short = _ENDS_SHORTENED.search(said, start, until)
    if short is not None:
        until, asked = max(end, short.start()), False
    if bound.startswith("not "):
        turned = [one for one in _NEGATION.finditer(said, clause, at)]
        if turned and re.search(r"\w", said[turned[-1].end() : at]):
            last, between = turned[-1], said[turned[-1].end() : at].split()
            # "Needn't" as "need not".
            needs = said[clause : last.start()] + re.sub(r"n['\u2019]?t\Z", " ", last.group())
            if _NO_NEED.search(said, clause, last.start()) or _NO_NEED.search(needs):
                found.append("need not")
            # In "must not supply more than" the one word between is the verb, whatever it ends in;
            # in "is not significantly more than" it is not.
            if len(between) > 1 or _IS_IT.search(said, clause, last.start()):
                found += [one.group() for one in _LOOSENED.finditer(said, last.end(), at)]
        much = _BY_MUCH.search(said, end, until)
        if much is not None:
            found.append(much.group())
    if asked:
        found.append("a question")

    down = limit(bound) == SAME_LIMIT[0][0]
    part = begins
    for match in _JOINS_ON.finditer(said, begins, start):
        part = match.end()
    if "," in said[part:start]:
        part = begins
    then = _AND_THEN.search(said, end, until)
    none_left_out = {one.end() for one in _NONE_LEFT_OUT.finditer(said, begins, until)}
    for hedge in _NOT_ALWAYS.finditer(said, begins, until if then is None else then.start()):
        word, stands = hedge.group(), hedge.start()
        first = re.search(r"\w", said[begins:stands]) is None
        if stands in none_left_out or (stands < at and stands < part and not first):
            continue
        if start <= stands < end or (word.casefold() in ("why", "hvorfor") and not first):
            continue
        on_it = _ON_IT.search(said, max(0, stands - _ROOM), stands)
        if stands < start and _AN_AVERAGE.match(word) and on_it is None:
            continue
        if not _of_a_near_figure(said, hedge, own, down, end):
            found.append(word)
    found += _times(said, sentence, at, start, end, until)
    return tuple(dict.fromkeys(" ".join(one.casefold().split()) for one in found))


def _one(
    said: str,
    sentence: int,
    place_of_it: tuple[int, int],
    before: str,
    after: str,
    follows: bool,
    typed: bool,
) -> tuple[Wording, int]:
    """The wording of the figure at a place, and how many characters after it are its bound.

    ``before`` is the text since the last figure or the sentence's start and ends at the figure;
    ``after`` the text to the next figure or the sentence's end, and ``follows`` whether a figure
    is what ends it. ``typed`` is whether a person typed the text: two limits before one figure
    are not clear there, and are read as the nearest in a brief.
    """
    start, end = place_of_it
    parts: list[str] = []
    clear = True
    clause = start - len(before)
    first = _FIRST_BESIDE.search(said, max(clause, start - _ROOM), start)
    beside = first or _BESIDE.search(said, max(clause, start - _MORE_ROOM), start)
    place = beside is not None and _PLACE.fullmatch(beside["bound"] or "") is not None
    if beside is not None:
        words = _said(beside["bound"] or beside["sign"])
        # "more than the usual" is not "more than": a word stands between it and the figure.
        apart = first is None and re.fullmatch(_FIRST, words) is not None
        parts.append(words + " …" if apart else words)
        at = beside.start()
    else:
        ahead = _of_the_figure(before)
        found = _IN_THE_CLAUSE.search(ahead)
        parts += _loose(ahead)
        at = start if found is None else start - len(ahead) + found.start()
    whole = beside is not None and _right_before(said, clause, beside, start)
    ahead = before if beside is None else said[clause : beside.start()]
    bounded = bool(parts)
    if bounded:
        negated, clear = _negated(said, sentence, at, clause, parts[0])
        # A negation between a bound that stands loose and its figure turns it as well.
        if beside is None and _NEGATION.search(said, at, start):
            negated = True
        # "no more than" and "not exceed" are negated already: a second negation is not read.
        if first is not None and parts[0].startswith("no"):
            clear, negated = clear and not negated, False
        if negated:
            parts.insert(0, "not")
    else:
        last = before
        for match in _PART.finditer(before):
            last = before[match.end() :]
        if _NEGATION.search(last):
            parts.append("not")
    turns = [_turned(one.group()) for one in _TURNS.finditer(_of_the_figure(before))]
    clear = clear and _PERHAPS_MINUS.search(before) is None
    # Points that join it to no figure before them: "..5 A" may be ".5 A".
    near = said[max(0, start - _ROOM) : start]
    clear = clear and not (near.endswith("..") and not near.rstrip(".")[-1:].isdigit())
    if _EITHER_SIDE.search(before):
        parts.append("±")

    if typed and _two_limits(said, clause, start, after, beside, clause > sentence):
        clear = False

    taken = 0
    later: list[str] = []
    behind = _BEHIND.match(after)
    if behind is not None and not (follows and not after[behind.end() :].strip(" :(")):
        ended = _ENDED.match(after, behind.end()) is not None
        if ended or "," not in behind["lead"]:
            later.append(_said(behind["bound"]))
            beside, place = beside or behind, False
            taken = behind.end() if ended else 0
    rest = after[taken:]
    if not follows or _CLAUSE_END.search(rest) or _BEGINS_WITH_A_VERB.match(rest):
        rest = _of_the_last(rest)
        if beside is None:
            later += _loose(rest)
        verb = _HAS_A_VERB.search(rest)
        # Said of the figure itself: "more than 5 A is not allowed", "5 A, that is too much".
        denied = verb is not None and _NEGATION.search(rest, verb.start()) is not None
        if denied or _NOT_ALLOWED.search(rest) or re.search(r"n['\u2019]t(?!\w)", rest):
            clear = False
    if later and not bounded:
        # A "not" of the figure's own part is among its words already.
        clear = _negated(said, sentence, start, clause, later[0])[1] and clear
    if turns and (bounded or later):
        clear = False
    elif turns:
        parts += turns
    bound = " ".join(parts + later)
    whole = whole or _COMPARISON.search(bound) is None
    whole = whole and _SOFTENED.search(said, at, start) is None
    places = (clause, at, start, end + taken)
    whole = whole and _says_the_limit(said, sentence, places, bound, after[taken:])
    read = bound.removesuffix("±").rstrip()
    row = limit(read)
    hedges: tuple[str, ...] = ()
    if row and read not in _BEHIND_ITS_FIGURE and read != "not exceed":
        hedges = _hedges(said, sentence, places, said[start:end], read)
    if whole and row:
        if clause > sentence and _CLAUSE_END.search(before) is None:
            # Nothing parts it from the figure before: "above the 2 h rated maximum of 5 A".
            ahead = said[max(sentence, start - _REACH) : clause] + ahead
        rest = after[taken:]
        if follows and _CLAUSE_END.search(rest) is None:
            rest = ""
        whole = _alone(row, ahead, rest if _BEHIND.match(rest) else _of_the_last(rest))
    return Wording(bound, beside is not None and not place, clear, whole, hedges), taken


def wordings(
    said: str, places: Sequence[tuple[int, int]], *, typed: bool = False
) -> tuple[Wording, ...]:
    """The words around each figure of ``said``; ``places`` is where each stands, unit and all.

    ``typed`` is for what a person typed, where two limits before one figure are not clear.

    Each figure is read from the text between its neighbours, and a negation from a bounded
    stretch before it, so the cost grows with the text's length and not with its square.
    """
    said = _SHORTENED.sub(lambda found: found[1] + " ", said)
    found: list[Wording] = []
    sentence, begun = 0, 0
    ranged: list[str] = [""] * (len(places) + 1)
    for at, (start, end) in enumerate(places):
        # Looked at with the figure's first character, which tells a pause from an end.
        for match in _SENTENCE_END.finditer(said, begun, start + 1):
            if match.end() <= start:
                sentence = begun = match.end()
        follows = at + 1 < len(places)
        until = places[at + 1][0] if follows else len(said)
        ended = _SENTENCE_END.search(said, end, until)
        if ended is not None:
            follows, until = False, ended.start()
        after = said[end:until]
        before = said[begun:start]
        wording, taken = _one(said, sentence, (start, end), before, after, follows, typed)
        if follows:
            both = (
                _BETWEEN.search(before[-_REACH:]) is not None and _AND.fullmatch(after) is not None
            )
            if both or _RANGE.fullmatch(after):
                ranged[at] = "from"
                ranged[at + 1] = "to"
                taken = len(after)
            elif _EITHER_SIDE.search(after) and _EITHER_SIDE.sub("", after).strip() == "":
                wording = wording._replace(bound=f"{wording.bound} ±".strip())
        if ranged[at]:
            wording = wording._replace(bound=f"{wording.bound} {ranged[at]}".strip(), hedges=())
        found.append(wording)
        begun = end + taken
    return tuple(found)
