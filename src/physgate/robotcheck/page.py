"""The overview as one page: no script, no outside file, and no verdict."""

from __future__ import annotations

from collections.abc import Iterable
from html import escape

from physgate.robotcheck.overview import (
    WORDS,
    Counts,
    FactSeen,
    NumberAlone,
    OtherChoices,
    Overview,
    ProgramSeen,
    ScenarioSeen,
)

_LABEL = "Simulated. This is what the runs showed, not whether the design meets its brief."
_STYLE = """
body { font: 16px/1.5 system-ui, sans-serif; color: #1c1c1c; background: #fff;
  max-width: 70rem; margin: 2rem auto; padding: 0 1rem; }
table { border-collapse: collapse; width: 100%; margin: 1rem 0; }
th, td { border: 1px solid #bbb; padding: .4rem .6rem; text-align: left; vertical-align: top; }
th { background: #f0f0f0; }
.label, .loud { font-weight: bold; border-left: .4rem solid #1c1c1c; padding-left: .8rem; }
.small { color: #555; font-size: .9rem; }
"""
#: What each word stands for. "Usual" is explained where the settings are.
_MEANINGS = {
    "stood": "simulated whole, and its body never touched the floor",
    "stood, not all checked": "it stood, but a limit is missing or something was not seen, so the "
    "report gives no answer",
    "stood, a part off its limit": "it stood, but what a sensor, a motor, a wire, the battery or "
    "the program's own count gave left its limit. This does not say which of them is at fault",
    "motors off": "the motors were off at the end",
    "motors on": "the motors were still driven at the end",
    "fell": "its body touched the floor",
    "fell, no account from the board": "its body touched the floor, but the simulated board gave "
    "no account of the run. So it is not known whether the program used something the board does "
    "not model, and the fall says nothing of its cause",
    "fell before the test": "it fell before the scenario did anything to it, so the run shows "
    "nothing of the scenario",
    "cut short": "the simulation stopped early, so the run shows nothing",
    "chip or self-check failed": "the chip restarted, or the program's own self-check failed or "
    "never came to a good end. The run counts neither as standing nor as motors on or off",
    "motors never came on": "the simulated hand opens only while the motors run, and they never "
    "did, so the robot was held all the time",
    "held to the end": "the motors ran in the simulated hand and were off when it was to open, so "
    "it never let go. Whether such a robot would stand is not known",
    "not decided": "the report gives no answer for the run. A note beside the counts says so where "
    "the program used something the simulated board does not model, or where the board gave no "
    "account. Else the run ended too early to tell, a limit is missing, or the robot was not as it "
    "should be before the test",
}


def _p(text: str, kind: str = "") -> str:
    return f'<p class="{kind}">{text}</p>' if kind else f"<p>{text}</p>"


def _list(items: Iterable[str]) -> str:
    return "<ul>" + "".join(f"<li>{item}</li>" for item in items) + "</ul>"


def _table(head: Iterable[str], rows: Iterable[Iterable[str]]) -> str:
    top = "".join(f"<th>{cell}</th>" for cell in head)
    body = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in row) + "</tr>" for row in rows)
    return f"<table><thead><tr>{top}</tr></thead><tbody>{body}</tbody></table>"


def _counts(counts: Counts) -> str:
    return "; ".join(f"{number} {escape(word)}" for word, number in counts.items())


def _setting(setting: dict[str, str]) -> str:
    return "; ".join(f"{escape(fact)} is {escape(option)}" for fact, option in setting.items())


def _supposed(found: Overview) -> list[str]:
    if not found.supposed:
        if found.of_ways == 1:
            return [_p("The report leaves no fact open, so there is one way to put it together.")]
        return [
            _p(
                f"All {found.of_ways} ways the robot may be put together are counted. A way is "
                "one option for each fact that no record settles."
            )
        ]
    return [
        _p(
            f"If {_setting(found.supposed)}: {found.ways} of the {found.of_ways} ways are "
            "counted. This is supposed, not checked."
        ),
        _p(f"The reason given for it: {escape(found.because or '')}"),
    ]


def _usual(found: Overview) -> str:
    told = "The tables count runs in the usual settings: one value for each number nobody measured."
    if found.usual_motors_free_of_friction:
        told += (
            " These settings take the motors as free of friction, which no real motor is. So "
            "they are a kind case, not a middle one."
        )
    return _p(told)


def _fact(fact: FactSeen) -> str:
    options = (f"{escape(option)}: {_counts(counts)}" for option, counts in fact.by_option.items())
    return escape(fact.what) + _list(options)


def _facts(found: Overview, program: ProgramSeen) -> str:
    if found.facts_scenario is None:
        return _p("No scenario here is to end some way, so the open facts are not compared.")
    where = f"&#8220;{escape(found.facts_scenario)}&#8221;"
    seen = next(one for one in program.scenarios if one.name == found.facts_scenario)
    of = seen.other_choices.of
    if seen.runs_that_count < of:
        return _p(
            f"The open facts are not compared: in {where} {seen.runs_that_count} of {of} runs "
            "count."
        )
    if not program.facts:
        return _p("No fact is left open in the ways counted here.")
    split = [fact for fact in program.facts if fact.splits]
    others = ", ".join(escape(fact.what) for fact in program.facts if not fact.splits)
    if not split:
        together = (
            " The ways do not all show the same, so the facts matter together."
            if len(seen.counts) > 1
            else ""
        )
        return _p(
            f"In {where} none of these open facts alone changes the counts: {others}.{together}"
        )
    told = _p(f"Facts that no record settles and that change what is seen in {where}:") + _list(
        map(_fact, split)
    )
    return told + (_p(f"These alone do not change it: {others}.") if others else "")


def _wants(scenario: ScenarioSeen) -> str:
    wants = scenario.wants
    if wants is None:
        return "nothing stated"
    wanted = (
        f"it {escape(wants['outcome'])}"
        if "outcome" in wants
        else f"motors {escape(wants['motors'])}"
    )
    return f'{wanted}<br><span class="small">{escape(wants["because"])}</span>'


def _others(others: OtherChoices, wants: dict[str, str] | None) -> str:
    what = "answer on the motors" if wants is not None and "motors" in wants else "ending"
    if not others.ways_compared:
        return "not compared in these ways"
    told = f"compared in {others.ways_compared} of {others.of} ways: "
    if others.do_not_count:
        told += "no run that counts with" + _list(map(escape, others.do_not_count))
    if others.changed_by:
        return told + f"another {what} with" + _list(map(escape, others.changed_by))
    return told + f"the same {what} " + ("in the others" if others.do_not_count else "each time")


def _limits(one: ScenarioSeen, missing: bool) -> str:
    of = one.other_choices.of
    if not one.runs_that_count:
        return "not told: no run here counts"
    none = "none of those that were given" if missing else "none"
    some = f" ({one.runs_that_count} of {of} runs count)" if one.runs_that_count < of else ""
    return (", ".join(map(escape, one.limits_left.values())) or none) + some


def _seen(one: ScenarioSeen) -> str:
    noted = "; ".join(f"{escape(text)} ({number})" for text, number in one.noted.items())
    return _counts(one.counts) + (
        f'<br><span class="small">Noted in these runs: {noted}</span>' if noted else ""
    )


def _scenarios(program: ProgramSeen, missing: bool) -> str:
    return _table(
        (
            "Scenario",
            "The design wants",
            "What the simulated runs showed",
            "Other choices of the model",
            "Went past its limit",
        ),
        (
            (
                f'{escape(one.name)}<br><span class="small">{escape(one.says)}</span>',
                _wants(one),
                _seen(one),
                _others(one.other_choices, one.wants),
                _limits(one, missing),
            )
            for one in program.scenarios
        ),
    )


def _number(number: NumberAlone) -> str:
    unit = "" if number.unit == "1" else f" {escape(number.unit)}"
    values = "; ".join(f"{at.value:g}{unit}: {escape(at.word)}" for at in number.values)
    return f"{escape(number.what)}: {values}"


def _swept(found: Overview, program: ProgramSeen) -> str:
    if not found.shown_way_is_counted:
        return _p(
            "Runs with other values for the numbers nobody measured, if any, ran in another way "
            "than the ones counted here. They are left out."
        )
    out = []
    where = f"&#8220;{escape(found.swept_scenario or '')}&#8221;"
    way = f", in one way only ({_setting(found.shown_way)})" if found.shown_way else ""
    if program.draws is None:
        out.append(_p("No runs were made with all unmeasured numbers drawn by chance."))
    else:
        out.append(
            _p(
                f"{where} again{way}, {sum(program.draws.values())} times with all unmeasured "
                f"numbers drawn by chance from their spans: {_counts(program.draws)}."
            )
        )
    if program.one_number_alone:
        out.append(
            _p(f"Numbers nobody measured that each alone change what is seen in {where}{way}:")
            + _list(map(_number, program.one_number_alone))
        )
    return "".join(out)


def _program(found: Overview, program: ProgramSeen) -> str:
    loud = ""
    if program.motors_never_came_on:
        loud = _p("The motors never came on in any run counted here.", "loud")
    if program.used_unmodelled:
        used = ", ".join(map(escape, program.used_unmodelled))
        loud = _p(
            f"The program used what the simulated board does not model: {used}. No run in which "
            "it did so is decided, whether the robot stood in it or fell.",
            "loud",
        )
    return (
        f'<section class="program"><h2>Program: {escape(program.name)}</h2>{loud}'
        + _p(
            "The report does not say what this program is."
            if program.says is None
            else escape(program.says)
        )
        + _facts(found, program)
        + _scenarios(program, bool(found.no_limit_for))
        + _swept(found, program)
        + "</section>"
    )


def _words(found: Overview) -> str:
    used = {
        word
        for program in found.programs
        for counts in (*(one.counts for one in program.scenarios), program.draws or {})
        for word in counts
    }
    return (
        "<h2>What the words mean</h2>"
        + _list(f"<b>{escape(word)}</b>: {_MEANINGS[word]}" for word in WORDS if word in used)
        + _p(
            "Other choices of the model: the same run again with one choice made otherwise. "
            "Compared are the runs the report itself decides. Went past its limit: in the runs "
            "that count, all that did for a robot that did not fall, and for one that fell only "
            "how it stood before. The simulator's makers chose some of these limits; the report "
            "names the source of each. A robot that stood may still have rolled away or turned "
            "past one."
        )
    )


def _no_limits(found: Overview) -> str:
    if not found.no_limit_for:
        return ""
    names = ", ".join(escape(name.replace("_", " ")) for name in found.no_limit_for)
    return _p(
        f"No limit was given for these, so nobody checked them: {names}. No run here shows that "
        "all is as the design wants.",
        "loud",
    )


def page(overview: Overview) -> str:
    """The whole page. Every text of the report or the command is escaped."""
    title = f"What the simulation of {escape(overview.robot)} showed"
    missing = _list(
        f"{escape(one.name)} ({escape(one.says)}): {escape(one.reason)}"
        for one in overview.not_simulated
    )
    unseen = _list(f"{escape(name)}: {escape(what)}" for name, what in overview.not_covered.items())
    parts = [
        '<!DOCTYPE html>\n<html lang="en"><head><meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        f"<title>{title}</title><style>{_STYLE}</style></head><body><h1>{title}</h1>",
        _p(_LABEL, "label"),
        _no_limits(overview),
        *_supposed(overview),
        _usual(overview),
        *(_program(overview, program) for program in overview.programs),
        _words(overview),
        "<h2>Not simulated</h2>",
        missing if overview.not_simulated else _p("The report names no such scenario."),
        "<h2>Not covered</h2>",
        unseen if overview.not_covered else _p("The report names nothing."),
        _p(f"SHA-256 of the report: {overview.report_sha256}", "small"),
        "</body></html>\n",
    ]
    return "\n".join(parts)
