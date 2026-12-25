"""The report on a robot's scenarios for a person: one page of plain words, then the rest.

One file that needs nothing else: its plots are drawn here as SVG, and a few lines of script
read a value out under the pointer. The data is :func:`scenarios.simulate_case`'s; the same data
is written beside it for machines.

It imports nothing of the harness.
"""

from __future__ import annotations

import json
import math
import os
import re
import sys
from collections.abc import Callable, Sequence
from html import escape
from typing import Any

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from loop import ON, simulation_files  # noqa: E402 - the line above finds it
from verdict import counts, felled, never_acted  # noqa: E402

#: How a person says a setting, and how they find out on the bench which one is true.
WORDS: dict[str, Callable[[str], str]] = {
    "motor.red_positive_turns": lambda way: (
        f"each motor turns {way} while its red wire is on plus, seen from its shaft's end"
    ),
    "motor.a_leads_b_turning": lambda way: (
        f"the yellow encoder wire changes before the white one while the shaft turns {way}, seen "
        "from its end"
    ),
    "imu.mounting": lambda way: _mounting(way),
}
#: One part of a way of putting it together that differs from the good one, in a few words.
WRONG = {
    "motor.red_positive_turns": "both motors turn the other way",
    "motor.a_leads_b_turning": "both encoders count the other way",
}
SHORT = {
    "motor.red_positive_turns": "Red wire on plus turns the shaft",
    "motor.a_leads_b_turning": "Yellow changes before white while it turns",
    "imu.mounting": "Sensor board",
}
BENCH = {
    "motor.red_positive_turns": (
        "Which way does a motor turn?",
        "With the wheels in the air, let a test program turn one wheel at a time, and look at the "
        "end of its shaft while red is plus: does it turn clockwise or counterclockwise? Never "
        "connect a loose motor to the robot's battery by hand.",
    ),
    "motor.a_leads_b_turning": (
        "Which encoder wire comes first?",
        "Power the encoder and watch its yellow and white wires on a logic analyser or an "
        "oscilloscope. Turn the shaft counterclockwise, seen from its end. Does yellow change "
        "before white, or white before yellow?",
    ),
    "imu.mounting": (
        "How does the sensor board sit?",
        "Look at the printed X arrow on the sensor board. Does it point to the robot's front or "
        "to its back? Are the parts on the board's upper side?",
    ),
}
#: An assumed number in plain words; one without an entry keeps the name it has in the files.
NAMES = {
    **{f"imu.accel_zero.{k}": f"error of the acceleration sensor at rest, {k.upper()} axis"
       for k in "xyz"},
    **{f"imu.gyro_zero.{k}": f"error of the turning-rate sensor at rest, {k.upper()} axis"
       for k in "xyz"},
    "wheels.friction": "grip of the wheels on the floor",
    "wheels.rolling_resistance": "rolling resistance of the wheels",
    "contacts.friction": "grip of the body on the floor",
    "contacts.stiffness_time": "softness of a contact (its time to settle)",
    "motor.driver_resistance": "resistance of the motor driver",
    "motor.rotor_inertia": "inertia of the motor's rotor",
    "motor.friction_torque": "friction in the motor and its gears",
    "motor.gear_play": "play in the gears",
    "battery.resistance": "resistance of the battery and its leads",
    "imu.tilted": "tilt of the sensor board in its seat, its front edge up (+) or down (-)",
    "battery.voltage": "voltage of the battery",
    "weight_ahead": "place of the body's weight, ahead (+) or back (-) of where the parts list "
    "puts it",
}  # fmt: skip
#: What a person can do about an assumed number that spoils the run, by how its name begins.
DO = {
    "imu.gyro_zero": "Put the robot down so that it lies still, and read this sensor. If it reads "
    "outside that, the program must measure the error each time it is switched on, while the "
    "robot is still, and subtract it.",
    "imu.accel_zero": "Hold the robot exactly upright and still, and read this sensor against "
    "what gravity alone gives. If it is outside that, the program must subtract the difference.",
    "weight_ahead": "Fix every part exactly where the drawing has it, the heavy ones above all. "
    "Then find where the finished body balances on a thin edge, and compare it with the design.",
}
MEASURE = "Measure it on the real part."
#: What of the list of things not covered stands on the first page, in its short words.
FIRST_NOT_COVERED = (
    "a real hand", "friction that sticks", "rolling at a crawl", "supply dips",
    "the supply wiring", "the driver's current limit", "missed encoder counts",
    "the robot as built",
)  # fmt: skip
#: The same for the short answer: the gaps that could turn its verdict round unseen.
FIRST_UNSEEN = {
    "supply dips": "a chip that resets because the motors pull its supply down (a brown-out)",
    "missed encoder counts": "missed encoder counts",
    "the supply wiring": "the fuse, the switch and the supply wiring",
    "the driver's current limit": "the motor driver's current limit",
    "a real hand": "a real hand, which holds the robot in another way than the simulated one",
    "friction that sticks": "friction that holds a motor still until it is pushed hard enough",
    "rolling at a crawl": "a real floor at slow speed: slow rolling speeds are the simulation's "
    "and not the robot's",
}
UNITS = {"1": "", "deg": "degrees", "deg/s": "degrees/s", "m/s**2": "m/s\u00b2",
         "N*m": "N\u00b7m", "kg*m**2": "kg\u00b7m\u00b2"}  # fmt: skip
STOOD, FELL = "stood", "fell"
_PLOT = (330, 150)
#: Slower than this, in m/s, a robot is told to have come to rest: 6 cm in a minute.
AT_REST = 0.001
#: Turned less than this in the hand, in degrees, a robot is told not to have twisted; and wheels
#: slower than this, in turns a second, are no racing ones. Our own figures.
TWIST, RACING = 5.0, 0.5
#: The assumed numbers that show in the lean at which a finished robot balances.
SHOWS_AS_LEAN = ("weight_ahead", "imu.accel_zero.x")
AS_ABOVE = " No safe range is known for that reading, as said above."
#: The free floor, in metres, that the advice for the first start asks for on each side.
ROOM = 2.0
_MARGIN = (44, 8, 10, 22)  # left, right, top, bottom


def _mounting(way: str) -> str:
    x, z = (part.split()[1] for part in way.split(", "))
    facing = {"up": "its parts on top", "down": "its parts underneath"}.get(z, f"facing {z}")
    return f"the sensor board's X arrow points {x}, {facing}"


def said(what: str, value: str) -> str:
    """One setting in plain words."""
    words = WORDS.get(what)
    return words(value) if words else f"{what} is {value}"


def _setting(setting: dict[str, str]) -> str:
    return "; ".join(said(what, str(value)) for what, value in setting.items())


def _frictionless(report: dict[str, Any]) -> bool:
    """Whether the usual settings take the motors for free of friction."""
    return any(
        entry["what"] == "motor.friction_torque" and entry["value"] == 0
        for entry in report["assumed_numbers"]
    )


def _usual(report: dict[str, Any]) -> str:
    """The usual settings by name, and what is kinder in them than in any real robot."""
    return "the usual settings" + (
        " (with no friction in the motors, which no real motor has)"
        if _frictionless(report)
        else ""
    )


def _once(report: dict[str, Any]) -> str:
    """What a tick in the details lacks against one on the first page."""
    return (
        f"Each is a single run in {_usual(report)} for all else that nobody has settled, so a "
        "tick here is less sure than one in the table above."
    )


def _number(value: float, digits: int = 3) -> str:
    text = f"{value:.{digits}g}"
    return f"{float(text):g}" if abs(value) >= 1e-3 or value == 0 else text


def _with_unit(value: float, unit: str) -> str:
    return f"{_number(value)} {UNITS.get(unit, unit)}".strip()


def called(entry: dict[str, Any], *, unit: bool = False) -> str:
    """An assumed number's name in plain words, escaped, with its unit where asked."""
    name = NAMES.get(entry["what"], entry["what"])
    if name.startswith("analog./"):
        name = f"voltage at the input {name.removeprefix('analog./')}"
    shown = UNITS.get(entry["unit"], entry["unit"])
    return escape(f"{name} ({shown})" if unit and shown else name)


def _quantity(found: dict[str, Any] | None) -> str:
    if found is None or found["value"] is None:
        return "-"
    return _with_unit(found["value"], found["unit"])


def _program(name: str) -> str:
    """A program's name in a sentence, escaped."""
    return escape(name if name.endswith(("program", "firmware")) else f"{name} firmware")


def _plural(count: int, one: str, many: str | None = None) -> str:
    return f"{count} {one if count == 1 else many or one + 's'}"


def _tag(name: str, *inside: str, **attributes: str) -> str:
    given = "".join(f' {key.rstrip("_")}="{escape(v)}"' for key, v in attributes.items())
    return f"<{name}{given}>{''.join(inside)}</{name}>"


def _table(head: Sequence[str], rows: Sequence[Sequence[str]], **attributes: str) -> str:
    """A table; its cells are HTML already."""
    top = _tag("thead", _tag("tr", *(_tag("th", cell, scope="col") for cell in head)))
    body = _tag("tbody", *(_tag("tr", *(_tag("td", cell) for cell in row)) for row in rows))
    return _tag("div", _tag("table", top, body, **attributes), class_="wide")


def _list(items: Sequence[str]) -> str:
    return _tag("ul", *(_tag("li", item) for item in items))


# ---- what a run came to -----------------------------------------------------------------------


def _mark(run: dict[str, Any]) -> str:
    good = run["as_the_design_wants"]
    if run.get("as_wanted_in_part"):
        return _tag("span", _tag("b", "!"), " ", escape(run["why"]), class_="mark part")
    kind, sign, words = {
        True: ("good", "&#10003;", "as the design wants"),
        False: ("bad", "&#10007;", "not as the design wants"),
        None: ("open", "?", "no clear answer"),
    }[good]
    return _tag("span", _tag("b", sign), " ", words, class_=f"mark {kind}")


def _what_happened(run: dict[str, Any]) -> str:
    measured = run["measured"]
    value = measured["outcome"]["value"]
    off = measured["motors_last_went_off"]
    motors = (
        f"the motors went off after {_quantity(off)}"
        if off is not None
        else "the motors stayed on"
        if measured["motors_at_the_end"] == ON
        else "the motors were given no command at the end"
    )
    laid = measured["asked"]["laid_down"]
    if value == STOOD:
        seen = " It did not fall, so what follows a fall was not seen."
        drift = run["how_it_stood"]["drift"]
        moving = ""
        if drift:
            still = drift["value"] < AT_REST
            moving = " and came to rest" if still else f" and still moved at {_quantity(drift)}"
        gone = any(check["key"] == "drift" for check in run["left"])
        time = _free(measured)
        until = (
            "" if time is None else f" until the run ended, {_with_unit(time, 's')} after let-go"
        )
        return (
            f"{'It stayed up but rolled away' if gone else 'Stood'}{until}. "
            f"It leant {_quantity(measured['largest_tilt'])} at most, turned "
            f"{abs(measured['turned']['value']):.0f} degrees, ended "
            f"{_quantity(measured['travelled'])} away{moving}."
            f"{seen if run['recovered_instead_of_falling'] else ''}"
        )
    if value == FELL:
        fell = _quantity(measured["body_first_touched_the_floor"])
        before = " before anything was done to it" if run["fell_before_anything_was_done"] else ""
        unknown = (
            " The simulated board gave no account of the run, so it is not known whether the "
            "firmware used something it does not model."
            if measured.get("firmware_used_unmodelled", []) is None
            else ""
        )
        return f"Fell{before}. Its body touched the floor after {fell}, and {motors}.{unknown}"
    if laid is not None and laid["given"] and not measured["spoiled_by"]:
        if not laid["on_the_floor_in_the_hand"]:
            return "The hand did not get it onto the floor, so nothing was seen of it lying there."
        last = measured["tilt_in_the_last_second"]
        where = ""
        if last is not None:
            low, high = last["value"]
            where = (
                "It got up again by itself, and "
                if max(abs(low), abs(high)) < 10
                else f"It ended leaning at {(low + high) / 2:.0f} degrees, and "
                if high - low < 2
                else f"It ended leaning between {low:.0f} and {high:.0f} degrees, and "
            )
        return f"{where or 'It was laid down, and '}{motors}."
    return f"{escape(_capital(measured['outcome']['reason']))}.{_stops(measured['in_the_hand'])}"


def _stops(hand: dict[str, Any]) -> str:
    """When and why the motors went off again in the hand, in a sentence for each time."""
    return "".join(
        f" They went off {_quantity(stop['after_power_on'])} after power-on: "
        + (
            escape(stop["why"])
            if stop["why"]
            else "the run does not say why, but by its own sensor it leant "
            f"{stop['leant_by_its_sensor']['value']:.0f} degrees then"
        )
        + "."
        for stop in hand["motors_stopped"]
    )


def _in_the_hand(measured: dict[str, Any]) -> str:
    """What the motors did before the hand opened, for a run with a hand that starts it."""
    hand = measured["in_the_hand"]
    if hand["motors_first_acted_after_power_on"] is None:
        return (
            "The motors never came on."
            if never_acted(measured)
            else ("The run broke off before the motors came on.")
        )
    return (
        f"The motors came on after {_quantity(hand['motors_first_acted_after_power_on'])}. The "
        f"wheels turned at up to {_turns(hand)}, and the robot {_twisted(hand)}.{_stops(hand)}"
    )


def _turns(hand: dict[str, Any]) -> str:
    fastest = hand["fastest_wheel"]["value"]
    return f"{fastest:.1f} {'turn' if f'{fastest:.1f}' == '1.0' else 'turns'} a second"


def _twisted(hand: dict[str, Any]) -> str:
    """How far the robot turned on the spot and rolled in the hand."""
    turned = abs(hand["turned"]["value"])
    spun = "did not twist" if turned < TWIST else f"turned {turned:.0f} degrees on the spot"
    return f"{spun} and rolled {_centimetres(hand['moved'])}"


def _centimetres(way: dict[str, Any]) -> str:
    """A short way, to the centimetre: more than that no simulated hand can say."""
    whole = round(100 * way["value"])
    return f"{whole} cm" if whole else "less than 1 cm"


def _after_the_hand(measured: dict[str, Any], fell: dict[str, Any] | None) -> str:
    """What became of the robot once the hand was to open, in a sentence."""
    if measured["let_go_after_power_on"] is None:
        if not measured["in_the_hand"]["whole"]:
            return "No clear answer: the run broke off."
        return (
            "The hand did not open, as nothing moved."
            if never_acted(measured)
            else "The motors were off when the hand was to open, so the simulated hand never let "
            "go. Nobody knows whether such a robot would stand."
        )
    if fell is not None:
        return f"It fell {_quantity(fell)} after the hand opened."
    if measured["outcome"]["value"] == STOOD:
        return "It stayed up."
    return f"No clear answer: {escape(measured['outcome']['reason'])}."


def _capital(text: str) -> str:
    return text[:1].upper() + text[1:]


def _why(run: dict[str, Any]) -> str:
    """Why a run has no plain tick, where what happened does not say it already."""
    if run["flips_with"]:
        ways = "; ".join(escape(_otherwise(what)) for what in run["flips_with"])
        return (
            "The answer changes with something that nobody has measured or settled, so it is "
            f"open. It came out otherwise with: {ways}."
        )
    if run.get("as_wanted_in_part"):
        return ""
    if run["why"] is None or run["why"] == run["measured"]["outcome"]["reason"]:
        return ""
    if run["fell_before_anything_was_done"]:
        return "So this says nothing about what was to be done to it."
    return f"{escape(_capital(run['why']))}."


def _otherwise(what: str) -> str:
    for name, words in NAMES.items():
        what = what.replace(name, words)
    return what.removesuffix(" 1").replace("N*m", UNITS["N*m"])


def _left(check: dict[str, Any]) -> str:
    """One trace that left its limit, in words."""
    if check["limit"]["unit"] == "1" and check["limit"]["value"] == 0:
        numbers = ""
    else:
        how = "off by" if check["limit"]["unit"] == "%" else "reached"
        numbers = f" ({how} {_quantity(check['worst'])}, limit {_quantity(check['limit'])})"
    made = ", as the scenario made it" if check["made_to"] else ""
    if not check.get("in_every_way", True):
        made = ", but not in every way it was modelled"
    return (
        f"{escape(check['what'])}{numbers} after "
        f"{_quantity(check['left_its_limit_after_let_go'])}{made}"
    )


def _pointer(run: dict[str, Any]) -> str:
    """Where to look first, or the traces that left their limits; never nothing where some did.

    But nothing of a run that does not count (:func:`verdict.counts`): its traces show what the
    simulated board made of the firmware and not what is wrong with the robot.
    """
    if not counts(run):
        return ""
    left = [check for check in run["left"] if not check["made_to"]]
    if not left:
        only = "; ".join(map(escape, run.get("left_only_otherwise", [])))
        return f"But modelled otherwise, out of limits: {only}." if only else ""
    if run["as_the_design_wants"] or run.get("as_wanted_in_part"):
        return f"But: {'; '.join(map(_left, left))}."
    first = run["look_first_at"]
    if first is not None:
        return f"Look first at {_tag('b', escape(first['role']))}: {_left(first)}."
    more = f"; and {len(left) - 2} more, in the details" if len(left) > 2 else ""
    return f"Cause not clear. Out of limits first: {'; '.join(map(_left, left[:2]))}{more}."


# ---- plots ------------------------------------------------------------------------------------


def _ticks(low: float, high: float, wanted: int = 4) -> list[float]:
    span = high - low
    step = 10 ** math.floor(math.log10(span / wanted))
    step *= next(m for m in (1, 2, 5, 10) if span / (step * m) <= wanted)
    first = math.ceil(low / step - 1e-9)
    return [n * step for n in range(first, math.floor(high / step + 1e-9) + 1)]


def _plot(
    title: str,
    unit: str,
    times: list[float],
    lines: list[tuple[str, list[Any]]],
    limits: Sequence[float] = (),
    least_span: float = 1.0,
) -> str:
    """One small plot: up to two lines over the time since the robot was let go."""
    lines = [(name, values) for name, values in lines if any(v is not None for v in values)]
    if not times or not lines:
        return ""
    seen = [v for _, values in lines for v in values if v is not None]
    low, high = min(seen), max(seen)
    # A limit is drawn where it is near; far off, it would flatten what there is to see.
    reach = max(high - low, least_span, max(map(abs, seen)))
    near = [limit for limit in limits if low - reach <= limit <= high + reach]
    low, high = min([low, *near]), max([high, *near])
    if high - low < least_span:
        middle = (high + low) / 2
        low, high = middle - least_span / 2, middle + least_span / 2
    pad = 0.06 * (high - low)
    low, high = low - pad, high + pad
    width, height = _PLOT
    left, right, top, bottom = _MARGIN
    end = max(times[-1], 0.1)

    def x(t: float) -> float:
        return left + (width - left - right) * t / end

    def y(v: float) -> float:
        return top + (height - top - bottom) * (high - v) / (high - low)

    parts = []
    for tick in _ticks(low, high):
        parts.append(f'<line class="grid" x1="{left}" x2="{width - right}" y1="{y(tick):.1f}" '
                     f'y2="{y(tick):.1f}"/><text class="tick" x="{left - 6}" '
                     f'y="{y(tick) + 3.5:.1f}" text-anchor="end">'
                     f"{_number(tick)}</text>")  # fmt: skip
    for tick in _ticks(0, end, 5):
        parts.append(f'<text class="tick" x="{x(tick):.1f}" y="{height - 6}" '
                     f'text-anchor="middle">{_number(tick)}</text>')  # fmt: skip
    for limit in near:
        parts.append(f'<line class="limit" x1="{left}" x2="{width - right}" y1="{y(limit):.1f}" '
                     f'y2="{y(limit):.1f}"/>')  # fmt: skip
    for at, (_, values) in enumerate(lines, start=1):
        run, path = False, []
        for t, v in zip(times, values, strict=True):
            path.append("" if v is None else f"{'L' if run else 'M'}{x(t):.1f} {y(v):.1f}")
            run = v is not None
        parts.append(f'<path class="line s{at}" d="{"".join(path)}"/>')
    data = {
        "t": times,
        "lines": [[name, values] for name, values in lines],
        "unit": "" if unit == "1" else unit,
        "x": [left, width - right, end],
    }
    keys = ""
    if len(lines) > 1:
        keys = " ".join(
            _tag("span", f'<i class="key s{at}"></i>', escape(name), class_="legend")
            for at, (name, _) in enumerate(lines, start=1)
        )
    if near:
        keys += ' <span class="legend"><i class="key dashed"></i>limit</span>'
    shown = "" if unit == "1" else f" ({escape(unit)})"
    return _tag(
        "figure",
        _tag("figcaption", _tag("b", escape(title)), shown, " ", keys),
        f'<svg viewBox="0 0 {width} {height}" role="img" aria-label="{escape(title)} over time" '
        f'tabindex="0" data-plot="{escape(json.dumps(data, separators=(",", ":")))}">'
        f'{"".join(parts)}<line class="cross" y1="{top}" y2="{height - bottom}"/></svg>',
    )


def _plots(run: dict[str, Any], limits: dict[str, Any]) -> str:
    series = run["series"]
    times = series["t"]

    def limit(name: str, *signs: float) -> list[float]:
        return [sign * limits[name]["value"] for sign in signs] if name in limits else []

    def gap(side: str) -> float:
        pairs = zip(series[f"count_{side}"], series[f"rolled_{side}"], strict=True)
        return max((abs(c - r) for c, r in pairs if c is not None), default=0.0)

    side = max(("left", "right"), key=gap)
    return _tag(
        "div",
        _plot("Control: tilt", "degrees", times, [("tilt", series["tilt"])],
              limit("tilt", 1, -1), 4),
        _plot(f"Firmware: {side} wheel, its own count against the true turn", "counts", times,
              [("true", series[f"rolled_{side}"]), ("counted", series[f"count_{side}"])], (), 20),
        _plot("Electrical: motor current", "A", times,
              [("left", series["current_left"]), ("right", series["current_right"])],
              limit("motor_current_for_a_second", 1, -1), 0.2),
        _plot("Electrical: battery voltage", "V", times, [("battery", series["pack"])],
              limit("pack_voltage_least", 1), 0.5),
        _plot("Mechanical: the floor's force on the body", "N", times,
              [("force", series["floor_force"])], limit("floor_force", 1), 5),
        class_="plots",
    )  # fmt: skip


# ---- the page's parts -------------------------------------------------------------------------


def _full(report: dict[str, Any], name: str, how: str) -> list[dict[str, Any]]:
    """The settings in which a firmware stood through everything it was to stand through."""
    if not report["to_stand_through"]:
        return []
    return [s for s in report["settings"] if s[how][name] == report["to_stand_through"]]


def _verdicts(report: dict[str, Any]) -> list[str]:
    """What each firmware's robot did, a few sentences each."""
    out = []
    for name, about in report["firmwares"].items():
        is_what = f" ({escape(about['is'])})" if about.get("is") else ""
        kind = _program(name).removeprefix(escape(name))
        out.append(f"{_tag('b', escape(_capital(name)))}{kind}{is_what}: {_verdict(report, name)}")
    turned = sum(bool(s["forward_is_back_for"]) for s in report["settings"])
    if turned:
        out.append(
            f"{'One other way also stands' if turned == 1 else f'{turned} other ways also stand'} "
            "up, but with front and back exchanged: told to drive forward, it would go backward. "
            "That was not simulated."
        )
    return out


def _must_stand(report: dict[str, Any], name: str, setting: Any) -> list[dict[str, Any]]:
    """The runs one program is to stand through, put together in one way."""
    return [
        run
        for run in report["runs"]
        if (run["firmware"], run["setting"]) == (name, setting)
        and run["scenario"] in report["to_stand_through"]
    ]


def _unmodelled(runs: Sequence[dict[str, Any]]) -> list[str]:
    """What the firmware used in some runs that the simulated board does not model."""
    return sorted({w for r in runs for w in r.get("firmware_did_what_is_not_modelled") or ()})


def _undecided(report: dict[str, Any], name: str, setting: Any) -> bool:
    """Whether nothing speaks against one way but a use not modelled or a missing limit does so.

    No run in it is a cross, and one is open because the firmware used what the simulated board
    does not model, or because it stayed up and a limit that would have judged it is missing.
    """
    runs = _must_stand(report, name, setting)
    return not any(run["as_usually_modelled"] is False for run in runs) and any(
        _unmodelled([run])
        or report["no_limit_for"]
        and run["as_usually_modelled"] is None
        and run["measured"]["outcome"]["value"] == STOOD
        for run in runs
    )


def _open_because(report: dict[str, Any], name: str) -> str:
    """What the firmware used that is not modelled and which limits are missing, in sentences."""
    told = ""
    used = _unmodelled([run for run in report["runs"] if run["firmware"] == name])
    if used:
        told += (
            f" Its firmware used what the simulated board does not model: {escape(', '.join(used))}"
            ". No run in which it did so counts, whether the robot stood in it or fell."
        )
    if report["no_limit_for"]:
        missing = escape(", ".join(name.replace("_", " ") for name in report["no_limit_for"]))
        told += f" No limit was given for these, so no run gets a tick: {missing}."
    return told


def _verdict(report: dict[str, Any], name: str) -> str:
    """What one firmware's robot did, with what kept its runs from being decided."""
    return _decided(report, name) + _open_because(report, name)


def _decided(report: dict[str, Any], name: str) -> str:
    """What one firmware's robot did in the runs it was to stand through.

    It balances only where a way stood through them under every choice nobody has settled.
    """
    ways, wanted = len(report["settings"]), len(report["to_stand_through"])
    usual = _full(report, name, "usually_stood_through")
    if not wanted:
        return "no run asked whether it stands, so nothing is said of it."
    if not usual and any(_undecided(report, name, s["setting"]) for s in report["settings"]):
        return f"{_tag('b', 'it is not decided whether the robot balances.')}"
    if not usual:
        most, up = (
            max((len(s[how][name]) for s in report["settings"]), default=0)
            for how in ("usually_stood_through", "upright_through")
        )
        told = f"the robot does not balance. Of the {_plural(wanted, 'run')} in which it must stand"
        if most or up:
            told += f", the best way stood as it should in {most}, and stayed up at all in {up}"
        else:
            told += ", it stood in none"
        return told + (f", in any of the {ways} ways it may be put together." if ways > 1 else ".")
    sure = _full(report, name, "stood_through")
    which = "; or ".join(escape(_setting(s["setting"])) for s in sure or usual)
    if sure:
        return (
            f"the robot balances in {len(sure)} of the {ways} ways it may be put together: {which}."
            if ways > 1
            else "the robot balances in the simulation."
        )
    told = (
        f"In {_usual(report)} it stood in {len(usual)} of the {ways} ways it may be put "
        f"together: {which}."
        if ways > 1
        else f"In {_usual(report)} it stood."
    )
    hanging = [
        run
        for run in report["runs"]
        if run["firmware"] == name
        and run["scenario"] in report["to_stand_through"]
        and run["setting"] in [s["setting"] for s in usual]
        and run["flips_with"]
    ]
    wrong: dict[str, dict[str, None]] = {}
    for run in hanging:
        for other in run["modelled_otherwise_too"]:
            if other["what"] in run["flips_with"]:
                wrong.setdefault(_when(report, other["what"]), {})[_goes_wrong(other)] = None
    by: dict[str, list[str]] = {}
    for when, does in wrong.items():
        by.setdefault(" or ".join(does), []).append(escape(when))
    return " ".join(
        [f"{_tag('b', 'nobody can promise it.')} {told}"]
        + [f"But it {does} when {', or when '.join(whens)}." for does, whens in by.items()]
        + [
            told_longer
            for what in dict.fromkeys(what for run in hanging for what in run["flips_with"])
            if (told_longer := _longer_at(report, name, what))
        ]
    )


def _longer_at(report: dict[str, Any], name: str, what: str) -> str:
    """How a program's long runs went at the one value that changed the answer, where some fell."""
    wide = report.get("long_runs")
    if not wide:
        return ""
    unit = next(e["unit"] for e in report["assumed_numbers"] if e["what"] == wide["down"]["what"])
    runs = [
        run
        for run in wide["runs"]
        if run["firmware"] == name
        and what == f"{wide['down']['what']} at {run['set'][wide['down']['what']]:g} {unit}"
    ]
    if all(run["fell_after"] is None for run in runs):
        return ""
    floors = _on_the_floors(report, runs, wide["across"])
    return f"Left alone for longer at that value, by floor: {floors}"


def _kindest(report: dict[str, Any]) -> list[str]:
    """That the usual settings are no middle case, where they take the motors for free of friction.

    And what the program that was tested further did with other friction on other floors, where the
    case ran them.
    """
    entry = next(
        (e for e in report["assumed_numbers"] if e["what"] == "motor.friction_torque"), None
    )
    if entry is None or entry["value"]:
        return []
    told = (
        "The usual settings (with no friction in the motors, which no real motor has) are "
        "a mild case, not a middle one."
    )
    wide = report.get("long_runs")
    if not wide or wide["down"]["what"] != entry["what"]:
        return [told]
    name = report["tested_further"]
    if name not in wide["firmwares"]:
        name = wide["firmwares"][0]
    told += _friction_s_turn(report, name)
    rows = []
    for friction in wide["down"]["values"]:
        runs = [
            run
            for run in wide["runs"]
            if run["firmware"] == name and run["set"][entry["what"]] == friction["value"]
        ]
        rows.append(
            f"{escape(_with_unit(friction['value'], entry['unit']))} ({escape(friction['says'])}): "
            f"{_on_the_floors(report, runs, wide['across'])}"
        )
    return [
        f"{told} With the {_program(name)}, put together the right way, left alone, by the "
        f"friction in the motors and on {len(wide['across']['values'])} floors:{_list(rows)}"
        "All of this is simulated, and no distance here is a forecast."
    ]


def _friction_s_turn(report: dict[str, Any], name: str) -> str:
    """From which friction on a program's robot fell, and whether less was better all the way."""
    wide = report["long_runs"]
    what, floor = wide["down"]["what"], wide["across"]["what"]
    runs = [run for run in wide["runs"] if run["firmware"] == name]
    fell = [run["set"][what] for run in runs if run["fell_after"] is not None]
    unit = next(e["unit"] for e in report["assumed_numbers"] if e["what"] == what)
    told = (
        f" With friction of {escape(_with_unit(min(fell), unit))} the robot fell on some floors."
        if fell
        else ""
    )
    without = {
        run["set"][floor]: run["after"][-1]["moved"]
        for run in runs
        if run["set"][what] == 0 and run["fell_after"] is None and run["after"]
    }
    nearer = [
        run
        for run in runs
        if run["set"][what] > 0
        and run["fell_after"] is None
        and run["after"]
        and run["after"][-1]["moved"]
        and without.get(run["set"][floor])
        and run["after"][-1]["moved"]["value"] < without[run["set"][floor]]["value"]
    ]
    if nearer:
        told += (
            f" They are not the best case in everything: in {_plural(len(nearer), 'run')} with "
            "friction it ended nearer to where it was let go."
        )
    return told


def _on_the_floors(
    report: dict[str, Any], runs: list[dict[str, Any]], across: dict[str, Any]
) -> str:
    """How a robot fared at one friction over all the floors, with the best and the worst."""
    unit = next(e["unit"] for e in report["assumed_numbers"] if e["what"] == across["what"])
    down = [run for run in runs if run["fell_after"] is not None]
    up = [run for run in runs if run["outcome"]["value"] == STOOD]
    told = []
    if down:
        first = min(down, key=lambda run: run["fell_after"]["value"])
        last = max(down, key=lambda run: run["fell_after"]["value"])
        floors = ", ".join(escape(_with_unit(run["set"][across["what"]], unit)) for run in down)
        when = _between(first["fell_after"], last["fell_after"])
        told.append(
            f"it fell on {len(down)} of {len(runs)} (rolling resistance {floors}), {when} after "
            "it was let go"
        )
    if up:
        moved = [run["after"][-1]["moved"] for run in up]
        if all(moved):
            near, far = (how(moved, key=lambda one: one["value"]) for how in (min, max))
            told.append(
                f"it stayed up on {len(up)} of {len(runs)} and was {_between(near, far)} away "
                f"after {_quantity(up[0]['after'][-1]['after'])}"
            )
        else:
            told.append(f"it stayed up on {len(up)} of {len(runs)}")
    other = len(runs) - len(down) - len(up)
    if other:
        told.append(f"on {other} of {len(runs)} there was no clear answer")
    return "; ".join(told) + "."


def _between(low: dict[str, Any], high: dict[str, Any]) -> str:
    """A range of one unit, or the one value where both ends read the same."""
    if _quantity(low) == _quantity(high):
        return _quantity(low)
    return f"{_number(low['value'])} to {_quantity(high)}"


def _goes_wrong(other: dict[str, Any]) -> str:
    """What a robot did that stood in the usual settings and not as it should in this one."""
    if other["outcome"] == FELL:
        return "falls"
    if "drift" in other["left"]:
        return "rolls away in the short runs"
    return "does not stand as it should"


def _when(report: dict[str, Any], what: str) -> str:
    """An unsettled choice made otherwise, as the end of a sentence."""
    for entry in report["assumed_numbers"]:
        for end in entry["range"]:
            if what == f"{entry['what']} at {end:g} {entry['unit']}":
                name = NAMES.get(entry["what"], entry["what"])
                return (
                    f"the {name} is {'high' if end > entry['value'] else 'low'} "
                    f"({_with_unit(end, entry['unit'])})"
                )
    return f"the simulation takes {_otherwise(what)}"


def _repaired(report: dict[str, Any], cause: dict[str, Any]) -> str:
    """Which program had a fault and which has not, where the report's sources leave one pair."""
    programs = report["firmwares"]

    def stood(name: str) -> int:
        return len(_full(report, name, "usually_stood_through"))

    def changed(one: str, other: str) -> int:
        a, b = (
            {source["path"]: source["sha256"] for source in programs[name]["sources"]}
            for name in (one, other)
        )
        return sum(a.get(path) != b.get(path) for path in {*a, *b})

    pairs = [
        (one, other)
        for one in programs
        for other in programs
        if one != other
        and changed(one, other) == 1
        and all(programs[one][key] == programs[other][key]
                for key in ("project", "environment", "started"))
        and (stood(one), stood(other)) == (cause["stood_before"], cause["stood_after"])
    ]  # fmt: skip
    if len(pairs) != 1:
        return "Which program had it is not recorded."
    ((before, after),) = pairs
    others = [_program(name) for name in programs if name not in (before, after)]
    told = f"The {_program(before)} had it, and the {_program(after)} does not."
    if others:
        told += f" This says nothing of the {_and(others)}."
    return told


def _proven(report: dict[str, Any]) -> list[str]:
    """Each cause that was shown by its one change, with the ways the robot stood in."""
    out = []
    for cause in report["proven_causes"]:
        told = (
            f"{_tag('b', 'One fault was found and repaired.')} {_repaired(report, cause)} "
            f"{escape(cause['what'])} Only this was changed: {escape(cause['changed'])}. "
            f"In {_usual(report)} the robot stood in "
            f"{cause['stood_before']} of {cause['of']} ways before and in {cause['stood_after']} "
            "after. "
            + (
                "But in no way did it stand with every unmeasured value changed too, before or "
                "after."
                if not cause["stood_surely_before"] and not cause["stood_surely_after"]
                else "With every unmeasured value changed too it stood in "
                f"{cause['stood_surely_before']} before and in {cause['stood_surely_after']} after."
            )
        )
        if not cause["stood_surely_after"]:
            told += " This repairs that one fault. It does not make the robot sure to stand."
        out.append(told)
    return out


def _draws(report: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    """The runs with every assumed number drawn at random, by firmware."""
    found: dict[str, list[dict[str, Any]]] = {}
    for run in report["sweeps"]["drawn"]:
        found.setdefault(run["firmware"], []).append(run)
    return found


def _free(measured: dict[str, Any]) -> float | None:
    """How long a run went on after the robot was let go, in seconds."""
    whole, let_go = measured["simulated_time"], measured["let_go_after_power_on"]
    return None if whole is None or let_go is None else float(whole["value"] - let_go["value"])


def _watched(runs: list[dict[str, Any]]) -> dict[str, Any] | None:
    """The shortest time that a robot which did not fall was watched for; None where none was.

    A run ends soon after a fall, so a fallen robot's time says nothing of the others'.
    """
    times = [_free(r["measured"]) for r in runs if r["measured"]["outcome"]["value"] != FELL]
    known = [time for time in times if time is not None]
    return {"value": min(known), "unit": "s"} if known else None


def _fell_later(report: dict[str, Any], name: str, after: float) -> list[dict[str, Any]]:
    """When a program's longer runs fell that were still up ``after`` seconds, in order."""
    longer = [
        run
        for part in ("long_runs", "in_the_hand")
        for run in (report.get(part) or {"runs": []})["runs"]
        if run["firmware"] == name
    ]
    fell = [run["fell_after"] for run in longer if run["fell_after"] is not None]
    late = [one for one in fell if one["value"] > after]
    return sorted(late, key=lambda one: float(one["value"]))


def _no_longer(report: dict[str, Any], name: str, runs: list[dict[str, Any]]) -> str:
    """How long some runs were watched, and what longer runs of the same program did after that."""
    time = _watched(runs)
    if time is None:
        return "How long they were watched is not recorded."
    told = (
        f"They were watched for {_quantity(time)} after the robot was let go, and what came later "
        "was not seen."
    )
    late = _fell_later(report, name, time["value"])
    if late:
        told += (
            f" Longer runs of this program, with other values, were still up then and fell "
            f"{_between(late[0], late[-1])} after they were let go."
        )
    return told


def _drawn_briefly(report: dict[str, Any]) -> list[str]:
    """Every outcome of the random draws, by program; the counts add up to all of them."""
    told = [
        f"{_tag('b', _capital(_program(name)))}, {_plural(len(runs), 'draw')}. "
        f"{_no_longer(report, name, runs)} In that time: {_outcomes(runs)}"
        for name, runs in _draws(report).items()
    ]
    if not told:
        return []
    return [
        f"All {len(report['assumed_numbers'])} numbers that nobody has measured, drawn at random, "
        f"with the robot put together the right way and &#8220;{escape(_swept(report))}&#8221;:"
        + _list(told)
        + "Each number is drawn from anywhere in its widest range, so this is no forecast for a "
        "built robot. It says: keep your hands close."
    ]


def _outcomes(runs: list[dict[str, Any]]) -> str:
    """What became of each of some runs, every run in one group."""

    def spread(of: list[dict[str, Any]], what: Callable[[dict[str, Any]], Any]) -> str:
        found = sorted((what(run) for run in of), key=lambda one: float(one["value"]))
        return _between(found[0], found[-1])

    good = [run for run in runs if run["as_the_design_wants"] is True]
    rest = [run for run in runs if run not in good]
    by = {
        value: [run for run in rest if run["measured"]["outcome"]["value"] == value]
        for value in (STOOD, FELL)
    }
    rolled = [run for run in by[STOOD] if any(c["key"] == "drift" for c in run["left"])]
    other = [run for run in by[STOOD] if run not in rolled]
    held = [
        run
        for run in rest
        if run not in (*by[STOOD], *by[FELL])
        and run["measured"]["let_go_after_power_on"] is None
        and run["measured"]["in_the_hand"]["whole"]
    ]
    never = [run for run in held if never_acted(run["measured"])]
    off = [run for run in held if run not in never]
    open_ = [run for run in rest if run not in (*by[STOOD], *by[FELL], *held)]
    away = lambda run: run["measured"]["travelled"]  # noqa: E731 - a word for one place
    told = [f"{len(good)} stood as wanted"]
    if rolled:
        told.append(
            f"{len(rolled)} stayed up but rolled away (they ended {spread(rolled, away)} away, "
            f"still moving at {spread(rolled, lambda run: run['how_it_stood']['drift'])})"
        )
    if other:
        whats = dict.fromkeys(str(check["what"]) for run in other for check in run["left"])
        told.append(
            f"{len(other)} stayed up, but not as wanted"
            + (f" (out of its limit: {escape('; '.join(whats))})" if whats else "")
        )
    if by[FELL]:
        after = spread(by[FELL], lambda run: run["measured"]["body_first_touched_the_floor"])
        hit = [c["worst"] for run in by[FELL] for c in run["left"] if c["key"] == "force"]
        told.append(
            f"{len(by[FELL])} fell ({after} after they were let go, {spread(by[FELL], away)} away"
            + (
                f"; in {len(hit)} of them the floor hit the body harder than its pads are made "
                f"for, with up to {_quantity(max(hit, key=lambda one: float(one['value'])))}"
                if hit
                else ""
            )
            + ")"
        )
    if off:
        whys = dict.fromkeys(
            stop["why"] or "the run does not say why"
            for run in off
            for stop in run["measured"]["in_the_hand"]["motors_stopped"]
        )
        told.append(
            f"in {len(off)} the motors came on in the hand and went off again before it opened, so "
            f"the robot was never let go ({escape('; '.join(whys))})"
        )
    if never:
        told.append(f"in {len(never)} the motors never came on")
    if open_:
        whys = dict.fromkeys(str(run["measured"]["outcome"]["reason"]) for run in open_)
        told.append(f"{len(open_)} ended without a clear answer ({escape('; '.join(whys))})")
    return "; ".join(told) + "."


def _pairs(report: dict[str, Any]) -> str:
    """The runs with several numbers changed together, in a sentence each."""
    told = []
    for pair in report["sweeps"]["together"]:
        what = _values(report, pair["set"])
        bad = [run for run in pair["runs"] if run["as_the_design_wants"] is not True]
        ends = " ".join(
            f"&#8220;{escape(_says(report, run['scenario']))}&#8221;: " + _what_happened(run)
            for run in bad or pair["runs"]
        )
        told.append(f"{what}: {_tag('b', 'spoiled' if bad else 'not spoiled')}. {ends}")
    return _list(told) if told else ""


def _says(report: dict[str, Any], name: str) -> str:
    return str(next(s["says"] for s in report["scenarios"] if s["name"] == name))


def _blind(report: dict[str, Any]) -> list[str]:
    """The parts broken on purpose that still got a tick."""
    return [f"{escape(name)} (it still gets a tick)" for name in report["faults"]["ticked"]]


def _tests_named(report: dict[str, Any]) -> list[str]:
    """The numbers of a check program's tests that the case's own checks name, in order."""
    found: set[str] = set()
    for words in report["how_to_check"].values():
        for named in re.findall(r"\b[Tt]ests? (\d+(?:(?:, | and | or )\d+)*)", words):
            found.update(re.findall(r"\d+", named))
    return sorted(found, key=int)


def _and(words: Sequence[str]) -> str:
    return " and ".join(filter(None, [", ".join(words[:-1]), *words[-1:]]))


def _in_short(report: dict[str, Any]) -> str:
    """The answer in two sentences, for the program that a person loads."""
    if not report["to_stand_through"]:
        return ""
    # A case that breaks and sweeps nothing names no program for it.
    name = report["tested_further"] or [*report["firmwares"], *_by_hand(report)][-1]
    if _full(report, name, "stood_through"):
        told = f"With the {_program(name)} it balances in the simulation. A real robot may not."
    elif _full(report, name, "usually_stood_through"):
        told = (
            f"Nobody can promise that it balances. With the {_program(name)} the simulated robot "
            "stood in some runs, and rolled away or fell in others. Expect that at the first start."
        )
    elif any(_undecided(report, name, s["setting"]) for s in report["settings"]):
        told = (
            f"With the {_program(name)} it is not decided whether the robot balances. The short "
            "answer says why. Expect that it falls."
        )
    else:
        told = f"With the {_program(name)} the simulated robot does not balance."
    return _tag("p", _tag("b", "In short: ") + told)


def _first_start(report: dict[str, Any]) -> str:
    """What to do at the first start, whatever this page says of balancing."""
    tests = _tests_named(report)
    first = (
        f"First do the check program's tests with both wheels in the air. "
        f"{'Test' if len(tests) == 1 else 'Tests'} {_and(tests)} must be right: they find a robot "
        "that is put together wrong. If one of them is wrong, do not go on."
        if tests
        else "First do the checks below, with both wheels in the air. If one of them is wrong, do "
        "not go on."
    )
    alone = [
        run["measured"]
        for run in report["runs"]
        if run["firmware"] in _by_hand(report)
        and run["setting"] == report["shown_setting"]
        and run["measured"]["in_the_hand"]["motors_first_acted_after_power_on"] is not None
    ]
    wide = (report.get("long_runs") or {"runs": []})["runs"]
    up = [
        run
        for run in wide
        if run["firmware"] == report["tested_further"] and run["outcome"]["value"] == STOOD
    ]
    far = max(
        (run["after"][-1] for run in up if run["after"] and run["after"][-1]["moved"]),
        key=lambda one: float(one["moved"]["value"]),
        default=None,
    )
    items = [
        first,
        "Switch off and unplug the battery each time before you load a program."
        + (" With the battery in, the motors can start by themselves." if alone else ""),
        "Start on a clear, hard floor, never on a table. Keep more than two metres free in front "
        "and behind."
        + (
            f" That does not replace your hand: one simulated robot was {_quantity(far['moved'])} "
            f"away after {_quantity(far['after'])}, still upright."
            if far is not None and far["moved"]["value"] > ROOM
            else ""
        ),
        "Keep one hand at the power switch. Hold the robot by its top with the other.",
        *(
            ["The motors start by themselves while you lift the robot. You press no button."]
            if alone
            else []
        ),
        "Let go slowly and keep your hands close. Does it roll half a metre? Does it shake, turn "
        "or pull away in your hand, or do its wheels race? Hold the top and switch off. "
        "Keep holding it, because it falls over when the motors are off. Then unplug the battery.",
    ]
    return (
        _tag("h2", "At the first start")
        + _tag("ol", *(_tag("li", item) for item in items))
        + _tag("p", "Two metres and half a metre are advice, not results of the simulation."
               + (" The build guide has every step. Follow it." if tests else ""))
    )  # fmt: skip


def _in_these_words(report: dict[str, Any]) -> str:
    """What the page's own words mean, for a reader who meets them for the first time."""
    stood = [
        run
        for run in report["runs"]
        if run["scenario"] in report["to_stand_through"]
        and run["setting"] == report["shown_setting"]
        and run["measured"]["outcome"]["value"] == STOOD
    ]
    times = [time for run in stood if (time := _free(run["measured"])) is not None]
    lasted = (
        f" The runs in which it must stand ended "
        f"{_between(*({'value': end, 'unit': 's'} for end in (min(times), max(times))))} after the "
        "robot was let go. What comes later was not seen."
        if times
        else ""
    )
    slow = report["limits"].get("drift")
    stays = f", moving away at no more than {_quantity(slow)} at the end" if slow else ""
    return _tag("h2", "What the words here mean") + _list([
        "&#8220;Stood&#8221; or &#8220;stood as wanted&#8221;: the simulated robot was "
        f"upright until the run ended{stays}. It is no promise for longer.{lasted}",
        "&#8220;Usual settings&#8221;: the values the simulation takes where nobody has measured. "
        "They are not your robot's values.",
        "&#8220;No clear answer&#8221;: the run ended too early to tell, or it came out otherwise "
        "when one unmeasured value was changed."
        + (
            " Or the firmware used what the simulated board does not model."
            if _unmodelled(report["runs"])
            else ""
        )
        + (" Or a limit it is judged by was not given." if report["no_limit_for"] else ""),
        "&#8220;The hand&#8221;: a simulated hand that lifts the robot and lets go.",
        "&#8220;N\u00b7m&#8221; measures a turning force. Here it is how hard a motor's own "
        "friction holds back.",
    ])  # fmt: skip


def _rewritten(report: dict[str, Any], now: dict[str, str]) -> str:
    """That the page's words are younger than the calculation, where the code says so."""
    told = []
    for name, found in report["firmwares"].items():
        then = found.get("simulation_files") or {}
        others = sorted(file for file in {*then, *now} if then.get(file) != now.get(file))
        if not others:
            continue
        code = f"<code>{found['simulation_sha256'][:16]}</code>"
        words = then.get("robotsim/report.py")
        written = f"<code>{words[:16]}</code>" if words else "not recorded"
        line = (
            f"The calculation ran on the simulation code {code}. In it, the file that writes this "
            f"page was {written}; now it is <code>{now.get('robotsim/report.py', '')[:16]}</code>. "
        )
        rest = [file for file in others if file != "robotsim/report.py"]
        line += (
            "No other file of the code has changed."
            if not rest
            else f"{_plural(len(rest), 'other file')} changed too: {escape(', '.join(rest[:5]))}"
            f"{' and more' if len(rest) > 5 else ''}."
        )
        told.append((line, _program(name)))
    if not told:
        return ""
    lines = dict.fromkeys(line for line, _ in told)
    return _tag(
        "p",
        f"{_tag('b', 'The words of this page were corrected after the calculation.')} Nothing was "
        f"simulated again, and the numbers in report.json are the old ones. {' '.join(lines)}",
    )


def _short_answer(report: dict[str, Any]) -> str:
    out = ["Does it balance?" + _list(_verdicts(report)), *_kindest(report), *_proven(report)]
    out += _drawn_briefly(report)
    fine = sorted(report["sweeps"]["fine"], key=lambda one: "gyro_zero" not in one["what"])
    first = [one for one in fine if "gyro_zero" in one["what"]]
    out += _put_together_briefly(report)
    out += [_spoils(report, one) for one in first]
    others = [one for one in fine if one not in first]
    if others:
        out.append(
            f"{'Other numbers' if first else 'Numbers'} that alone can make it fall or roll "
            f"away with the {_program(report['tested_further'])}, and that nobody has measured:"
            + _list([_spoils_briefly(report, one) for one in others])
        )
    out += _fell_all_the_same(report)
    out += _harmless(report)
    if fine:
        names = dict.fromkeys(_swept(report, which) for which in ("scenario", "fine_scenario"))
        out.append(
            f"These ranges are from {_plural(len(names), 'scenario')} only, "
            + " and ".join(f"&#8220;{escape(name)}&#8221;" for name in names)
            + f", with the {_program(report['tested_further'])}, each number changed "
            f"alone and all else as in {_usual(report)}, with the robot put together in the one "
            "way shown below. They say nothing of another program."
        )
        used = {e["what"]: e["value"] for e in report["assumed_numbers"]}
        # Only a pair of values that are each fine alone shows that they do not hold together.
        ends = {one["what"]: (one["from"]["value"], one["to"]["value"]) for one in fine}
        spoiled = any(
            run["as_the_design_wants"] is not True
            for pair in report["sweeps"]["together"]
            if all(
                ends[what][0] <= value <= ends[what][1]
                for what, value in pair["set"].items()
                if what in ends
            )
            for run in pair["runs"]
        )
        aim = "the value used here" if any(used[one["what"]] for one in fine) else "zero"
        out.append(
            (
                f"{_tag('b', 'The ranges do not hold together.')} Two numbers near their "
                "ends at once can already spoil it."
                if spoiled
                else "Whether two numbers near their ends at once spoil it was not shown."
            )
            + f" Get each as near to {aim} as you can."
            + _pairs(report)
        )
    if len(report["settings"]) > 1:
        out.append(
            f"Nobody has written down which of the {len(report['settings'])} ways is the real "
            "one. Find out with the checks below before the first balance on the floor."
        )
    unseen = [FIRST_UNSEEN[name] for name in FIRST_UNSEEN if name in report["not_covered"]]
    unseen += _blind(report)
    if unseen:
        out.append(f"{_tag('b', 'Not covered:')} {'; '.join(unseen)}.")
    return _list(out)


def _for_so_long(report: dict[str, Any]) -> str:
    time = _watched([run for _, runs in _alone(report) for _, run in runs])
    return "" if time is None else f", in runs that ended {_quantity(time)} after let-go"


def _harmless(report: dict[str, Any]) -> list[str]:
    """The numbers that alone spoiled nothing at any value that was tried."""
    spoil = {one["what"] for one in report["sweeps"]["fine"]}
    calm = [
        entry
        for entry, runs in _alone(report)
        if entry["what"] not in spoil and runs and not felled([run for _, run in runs])
    ]
    if not calm:
        return []
    told = [f"{called(e)}, {_number(e['range'][0])} to " + escape(
        _with_unit(e["range"][1], e["unit"])) for e in calm]  # fmt: skip
    return [
        f"These spoiled nothing with the {_program(report['tested_further'])} at any value tried, "
        f"each {_alone_only(report)}{_for_so_long(report)}: {'; '.join(told)}. Together, or with "
        "friction, they may."
    ]


def _fine(report: dict[str, Any], one: dict[str, Any]) -> tuple[dict[str, Any], str, str]:
    """An assumed number that alone spoils the run, its fine values, and what it could be."""
    entry = next(e for e in report["assumed_numbers"] if e["what"] == one["what"])
    low, high = one["from"], one["to"]
    values = [_with_unit(end["value"], entry["unit"]) for end in (low, high)]
    fine = f"from {_number(low['value'])} to {values[1]}"
    if low["fine_to_the_end"]:
        fine = f"up to {values[1]}"
    elif high["fine_to_the_end"]:
        fine = f"from {values[0]} on"
    could = f"{_number(entry['range'][0])} to {_with_unit(entry['range'][1], entry['unit'])}"
    return entry, escape(fine), escape(could)


def _alone_only(report: dict[str, Any], what: str = "") -> str:
    """What a range or a value found for one number took for granted, in a few words."""
    return "changed alone" + (
        " and with no friction in the motors"
        if _frictionless(report) and what != "motor.friction_torque"
        else ""
    )


def _values(report: dict[str, Any], given: dict[str, float]) -> str:
    """Some assumed numbers with their values, in plain words."""
    numbers = {entry["what"]: entry for entry in report["assumed_numbers"]}
    return " and ".join(
        f"{called(numbers[what])} {escape(_with_unit(value, numbers[what]['unit']))}"
        for what, value in given.items()
    )


def _inside(report: dict[str, Any], one: dict[str, Any]) -> str:
    """The runs that went wrong with this number inside its range and something else changed too."""
    low, high = one["from"]["value"], one["to"]["value"]

    def within(run: dict[str, Any]) -> bool:
        return bool(low <= run["set"].get(one["what"], math.inf) <= high)

    bad: dict[str, str] = {}
    for pair in filter(within, report["sweeps"]["together"]):
        for run in felled(pair["runs"]):
            fell = run["measured"]["outcome"]["value"] == FELL
            bad.setdefault(
                _values(report, pair["set"]),
                "it fell" if fell else "it did not stand as it should",
            )
    for run in filter(within, (report.get("long_runs") or {"runs": []})["runs"]):
        if run["firmware"] == report["tested_further"] and run["fell_after"] is not None:
            bad[_values(report, run["set"])] = f"it fell after {_quantity(run['fell_after'])}"
    return "".join(
        f" Inside that range it still went wrong with this: {values}. Then {what}."
        for values, what in bad.items()
    )


def _fell_all_the_same(report: dict[str, Any]) -> list[str]:
    """The robots put together the right way that fell with one thing about the start changed."""
    varied = report.get("in_the_hand")
    fell = [run for run in (varied or {"runs": []})["runs"] if run["fell_after"] is not None]
    if not varied or not fell:
        return []
    return [
        f"{_tag('b', 'Staying inside these ranges does not make it safe.')} With the "
        f"{_program(varied['firmware'])}, put together the right way, it fell in these runs too:"
        + _list([
            f"&#8220;{escape(run['says'])}&#8221;. {escape(run['under'])}. It fell "
            f"{_quantity(run['fell_after'])} after it was let go, {_quantity(run['travelled'])} "
            "away."
            for run in fell
        ])
    ]  # fmt: skip


def _to_do(report: dict[str, Any], one: dict[str, Any]) -> str:
    own = report["how_to_check"].get(one["what"])
    if own is not None:
        return escape(own)
    return next((words for name, words in DO.items() if one["what"].startswith(name)), MEASURE)


def _spoils_briefly(report: dict[str, Any], one: dict[str, Any]) -> str:
    entry, fine, could = _fine(report, one)
    ours = " (our choice of range)" if entry["why"].startswith("ours") else ""
    return (
        f"{_tag('b', called(entry))}: in these runs it stood at every value tried {fine}, "
        f"{_alone_only(report, one['what'])}. On your robot it could be anything from "
        f"{could}{ours}.{_inside(report, one)}"
    )


def _spoils(report: dict[str, Any], one: dict[str, Any]) -> str:
    """The same in whole sentences, with what to do."""
    entry, fine, could = _fine(report, one)
    return (
        f"With the {_program(report['tested_further'])} it goes wrong if the "
        f"{_tag('b', called(entry))} is too far off. In these runs it stood at every value "
        f"tried {fine}, {_alone_only(report, one['what'])}.{_inside(report, one)} "
        f"It could be anything from {could}, and nobody has measured it. {_to_do(report, one)}"
    )


def _swept(report: dict[str, Any], which: str = "scenario") -> str:
    name = report["sweeps"][which]
    return str(next(s["says"] for s in report["scenarios"] if s["name"] == name))


def _overview(report: dict[str, Any]) -> str:
    runs = {
        (r["firmware"], r["scenario"]): r
        for r in report["runs"]
        if r["setting"] == report["shown_setting"]
    }
    rows = []
    for scenario in report["scenarios"]:
        cells = [_tag("b", escape(scenario["says"]))]
        for name in report["firmwares"]:
            if scenario["not_simulated"] is not None:
                cells.append(_tag("span", _tag("b", "&#8211;"), " not simulated",
                                  class_="mark open")
                             + f"<br>{escape(scenario['not_simulated'])}")  # fmt: skip
                continue
            run = runs[(name, scenario["name"])]
            told = [_mark(run), _what_happened(run), _why(run), _pointer(run)]
            cells.append("<br>".join(part for part in told if part))
        rows.append(cells)
    head = ["What was done", *(f"{_program(name)}" for name in report["firmwares"])]
    return _table(head, rows)


def _side_by_side(report: dict[str, Any]) -> str:
    """Each program's one long run for each value of what was changed."""
    runs = report["side_by_side"]
    if not runs:
        return ""
    names = list(report["firmwares"])
    rows = []
    for says in dict.fromkeys(run["says"] for run in runs):
        cells = [_tag("b", escape(says))]
        for name in names:
            run = next(r for r in runs if (r["says"], r["firmware"]) == (says, name))
            cells.append(_went(run))
        rows.append(cells)
    started = [_started(report, name) for name in names]
    return (
        _tag("h2", "The programs side by side")
        + _tag("p", "One run each, left alone, built in the same way. How far it is from where it "
               "was let go: " + " ".join(filter(None, started)))
        + _table(["", *(f"{_program(name)}" for name in names)], rows)
    )  # fmt: skip


def _started(report: dict[str, Any], name: str) -> str:
    """How a hand starts a program's robot in the simulation, and what of it is our own choice."""
    how = report["firmwares"][name]["started"]
    if not how:
        return ""

    def with_whose(key: str) -> str:
        return _quantity(how[key]) + (" (our choice)" if key in how["ours"] else "")

    return (
        f"The {_program(name)} was started as a hand does it: leant at {with_whose('rests_at')} "
        f"and still for {with_whose('still')}, lifted upright over {with_whose('lifted_over')}, "
        f"steadied for {with_whose('held')}, let go."
    )


def _went(run: dict[str, Any]) -> str:
    if run["let_go_after_power_on"] is None:
        return _capital(_after_the_hand(run, None))
    if run["fell_after"] is not None:
        return f"Fell after {_quantity(run['fell_after'])}, {_quantity(run['travelled'])} away."
    told = [
        f"after {_quantity(one['after'])}: {_quantity(one['moved'])} away, "
        + ("still standing" if one["stands"] else "not standing")
        for one in run["after"]
    ]
    drift = run["drift_at_the_end"]
    if drift is not None:
        told.append(
            "at rest at the end"
            if drift["value"] < AT_REST
            else f"still moving at {_quantity(drift)} at the end"
        )
    return _capital("; ".join(told)) + "."


def _long_runs(report: dict[str, Any]) -> str:
    """How far each program's robot rolled, by two assumed numbers at once."""
    wide = report.get("long_runs")
    if not wide:
        return ""
    down, across = wide["down"], wide["across"]
    numbers = {entry["what"]: entry for entry in report["assumed_numbers"]}
    out = [
        _tag("h2", "How far it rolls: friction and floor"),
        _tag("p", "One run each, put together the right way, left alone, all else as in "
             f"{_usual(report)}. Down: {called(numbers[down['what']])}. Across: "
             f"{called(numbers[across['what']])}. Distances count from where it was let go. No "
             "number here is a forecast: the simulated rolling resistance fades at a crawl, so a "
             "slow roll goes on longer or shorter than on a real floor."),
    ]  # fmt: skip
    head = ["", *(
        f"{escape(_with_unit(one['value'], numbers[across['what']]['unit']))}<br>"
        f"{escape(one['says'])}" for one in across["values"]
    )]  # fmt: skip
    for name in wide["firmwares"]:
        rows = []
        for line in down["values"]:
            unit = numbers[down["what"]]["unit"]
            cells = [f"{_tag('b', escape(_with_unit(line['value'], unit)))}<br>"
                     f"{escape(line['says'])}"]  # fmt: skip
            for one in across["values"]:
                asked = {down["what"]: line["value"], across["what"]: one["value"]}
                run = next(r for r in wide["runs"] if (r["firmware"], r["set"]) == (name, asked))
                cells.append(_went(run))
            rows.append(cells)
        out += [_tag("h4", _capital(_program(name))), _table(head, rows)]
    return "".join(out)


def _hand_part(report: dict[str, Any]) -> str:
    """What happens before the hand opens and in the first seconds, for a program a hand starts."""
    out = []
    for name, about in report["firmwares"].items():
        if not about["started"]:
            continue
        shown = [
            run["measured"]
            for run in report["runs"]
            if run["firmware"] == name and run["setting"] == report["shown_setting"]
        ]
        first = shown[0]
        hand = first["in_the_hand"]
        told = [_started(report, name) + " The hand opens only while the motors run."]
        if hand["motors_first_acted_after_power_on"] is not None:
            told.append(
                f"{_tag('b', 'The motors start by themselves, in the hand.')} They came on "
                f"{_quantity(hand['motors_first_acted_after_power_on'])} after switching on, "
                f"during the lift, while the robot still leant {_quantity(hand['leant_then'])}. No "
                "button is pressed for it."
            )
            told.append(
                f"Put together the right way, in {_usual(report)}, the wheels turned at up to "
                f"{_turns(hand)} before the hand opened, and the robot {_twisted(hand)}."
            )
        drawn = [run["measured"] for run in _draws(report).get(name, [])]
        ran = [one for one in drawn if one["in_the_hand"]["motors_first_acted_after_power_on"]]
        if ran:
            fastest = max((one["in_the_hand"] for one in ran),
                          key=lambda one: float(one["fastest_wheel"]["value"]))  # fmt: skip
            furthest = max((one["in_the_hand"] for one in ran),
                           key=lambda one: float(one["moved"]["value"]))  # fmt: skip
            most = max(abs(one["in_the_hand"]["turned"]["value"]) for one in ran)
            off = [one for one in ran if one["in_the_hand"]["motors_stopped"]]
            whys = dict.fromkeys(
                stop["why"] or "the run does not say why"
                for one in off
                for stop in one["in_the_hand"]["motors_stopped"]
            )
            words = (
                f"In the {_plural(len(drawn), 'random draw')}, also put together the right way, "
                f"the motors came on in the hand in {len(ran)}. The wheels reached "
                f"{_turns(fastest)}, the robot rolled up to {_quantity(furthest['moved'])} and "
                f"turned up to {most:.0f} degrees on the spot before the hand opened."
            )
            if off:
                words += (
                    f" In {len(off)} of them the motors went off again in the hand: "
                    f"{escape('; '.join(whys))}. So a robot that goes dead in the hand is not "
                    "always put together wrong."
                )
            else:
                words += (
                    f" {_tag('b', 'A robot that is built rightly can still go dead in your hand.')}"
                    " None of these draws did, but earlier runs of this simulation did; how often "
                    "is not recorded here. The program had read a lean that the robot did not have."
                )
            words += (
                " If it goes dead, hold the top and switch off before you touch a wheel or a "
                "wire: the motors may start again by themselves."
            )
            told.append(words)
        out.append(_list(told))
        varied = report.get("in_the_hand")
        if varied and varied["firmware"] == name:
            unders = list(dict.fromkeys(run["under"] for run in varied["runs"]))
            rows = []
            for says in dict.fromkeys(run["says"] for run in varied["runs"]):
                cells = [_tag("b", escape(says))]
                for under in unders:
                    run = next(
                        r for r in varied["runs"] if (r["says"], r["under"]) == (says, under)
                    )
                    cells.append(f"In the hand: {_in_the_hand(run)}<br>Then: {_went(run)}")
                rows.append(cells)
            out += [
                _tag("p", f"The {_program(name)} again, put together the right way, with one thing "
                     "about the start changed at a time. One run each, left alone after the hand "
                     "opened:"),
                _table(["What was changed", *map(escape, unders)], rows),
            ]  # fmt: skip
    if not out:
        return ""
    return (
        _tag("h2", "In your hand, and the first start")
        + _tag("p", "What the simulated robot did before the hand let go. Times here count from "
               "switching on. The simulated hand is not a real one: it keeps the robot's lean and "
               "slows its rolling, and leaves it free to twist.")
        + "".join(out)
    )  # fmt: skip


def _differs(report: dict[str, Any], setting: dict[str, str]) -> str:
    """How a way of putting it together differs from the one shown, in plain words."""
    told = []
    for what, value in setting.items():
        good = report["shown_setting"][what]
        if value == good:
            continue
        if what == "imu.mounting":
            told.append(said(what, value))
        else:
            told.append(WRONG.get(what, said(what, value)))
    return "; ".join(told) or "nothing: the way that stood"


def _wrong_ways(report: dict[str, Any], name: str) -> dict[str, list[dict[str, Any]]]:
    """Each way other than the shown one by what became of the robot in the first run to stand."""
    found: dict[str, list[dict[str, Any]]] = {
        key: [] for key in ("fell", "turned", "stood", "off", "never", "open")
    }
    for way in report["settings"]:
        if way["setting"] == report["shown_setting"] or not report["to_stand_through"]:
            continue
        runs = [
            run
            for run in report["runs"]
            if (run["firmware"], run["setting"]) == (name, way["setting"])
            and run["scenario"] in report["to_stand_through"]
        ]
        values = {run["measured"]["outcome"]["value"] for run in runs}
        if _unmodelled(runs):
            key = "open"
        elif name in way["never_started_for"]:
            key = "never"
        elif values == {FELL}:
            key = "fell"
        elif name in way["forward_is_back_for"] and values == {STOOD}:
            key = "turned"
        elif values == {STOOD}:
            key = "stood"
        elif all(
            run["measured"]["simulated_whole"] and run["measured"]["let_go_after_power_on"] is None
            for run in runs
        ):
            key = "off"
        else:
            key = "open"
        found[key].append({"setting": way["setting"], "run": runs[0], "runs": runs})
    return found


def _ran_for(ways: list[dict[str, Any]]) -> str:
    """For how long the motors of robots ran in the hand before they first went off again."""
    times = [
        stop["after_power_on"]["value"] - hand["motors_first_acted_after_power_on"]["value"]
        for way in ways
        for run in way["runs"]
        if (hand := run["measured"]["in_the_hand"])["motors_first_acted_after_power_on"]
        for stop in hand["motors_stopped"][:1]
    ]
    if not times:
        return ""
    low, high = ({"value": round(end, 3), "unit": "s"} for end in (min(times), max(times)))
    return f" after {_between(low, high)}"


def _right_in_the_hand(report: dict[str, Any], name: str) -> list[dict[str, Any]]:
    """The time in the hand of every run of a program's robot that was put together rightly."""
    runs = [
        *(r["measured"] for r in report["runs"]
          if (r["firmware"], r["setting"]) == (name, report["shown_setting"])),
        *(run["measured"] for run in _draws(report).get(name, [])),
        *(r for r in (report.get("in_the_hand") or {"runs": []})["runs"] if r["firmware"] == name),
    ]  # fmt: skip
    return [
        run["in_the_hand"]
        for run in runs
        if run["in_the_hand"]["motors_first_acted_after_power_on"] is not None
    ]


def _no_sign_is_sure(report: dict[str, Any], names: Sequence[str]) -> str:
    """What a person can feel in the hand, and what of it says nothing of how it is built."""
    quiet = []
    for name in names:
        ways = _wrong_ways(report, name)
        if ways["off"]:
            quiet.append(f"In {_plural(len(ways['off']), 'wrong way')} the motors went off again"
                         f"{_ran_for(ways['off'])}")  # fmt: skip
        if ways["never"]:
            quiet.append(f"In {_plural(len(ways['never']), 'wrong way')} they never came on")
    told = "A robot that is put together wrong may throw itself about in your hand. "
    if quiet:
        told += f"It may also do almost nothing. {'. '.join(quiet)}. "
    told += (
        "If it twists, shakes or races its wheels, do not let it go: hold the top, switch it off "
        "and do the checks again."
    )
    right = [hand for name in names for hand in _right_in_the_hand(report, name)]
    fastest = max(right, key=lambda hand: float(hand["fastest_wheel"]["value"]), default=None)
    if fastest is not None and fastest["fastest_wheel"]["value"] >= RACING:
        told += (
            " Racing wheels alone do not show that it is built wrong: put together the right way, "
            f"the wheels still reached {_turns(fastest)} in the hand."
        )
    return told


def _by_hand(report: dict[str, Any]) -> list[str]:
    return [name for name, about in report["firmwares"].items() if about["started"]]


def _put_together_briefly(report: dict[str, Any]) -> list[str]:
    """What a robot put together wrong does, in a sentence for each program a hand starts."""
    out = []
    for name in _by_hand(report):
        ways = _wrong_ways(report, name)
        told = []
        if ways["fell"]:
            after = sorted(
                (run["measured"]["body_first_touched_the_floor"]
                 for way in ways["fell"] for run in way["runs"]),
                key=lambda one: float(one["value"]),
            )  # fmt: skip
            told.append(
                f"in {len(ways['fell'])} the motors came on in the hand and the robot fell "
                f"{_between(after[0], after[-1])} after it was let go"
            )
        if ways["turned"]:
            told.append(f"in {len(ways['turned'])} it stood, with front and back exchanged")
        if ways["stood"]:
            told.append(f"in {len(ways['stood'])} it stood")
        if ways["off"]:
            told.append(
                f"in {len(ways['off'])} the motors came on in the hand and went off again by "
                f"themselves{_ran_for(ways['off'])}, so the simulated hand never let go"
            )
        if ways["never"]:
            told.append(f"in {len(ways['never'])} the motors never came on")
        if ways["open"]:
            told.append(f"in {len(ways['open'])} there was no clear answer")
        if told:
            out.append(
                f"{_tag('b', 'Put together wrong,')} with the {_program(name)}, in "
                f"{_usual(report)}: of the {sum(map(len, ways.values()))} other ways, "
                f"{'; '.join(told)}. What it does in the hand stands below."
            )
    return out


def _wrong_part(report: dict[str, Any]) -> str:
    """The ways of putting it together other than the good one: in the hand, and after it."""
    out: list[str] = []
    calm: list[dict[str, Any]] = []
    again = report.get("ways_again")
    for name in _by_hand(report):
        ways = _wrong_ways(report, name)
        moving = [way for key in ("fell", "open", "stood", "turned", "off") for way in ways[key]]
        if not moving and not ways["never"]:
            continue
        more = list(dict.fromkeys(r["under"] for r in again["runs"])) if (
            again and again["firmware"] == name) else []  # fmt: skip

        def cell(run: dict[str, Any], fell: dict[str, Any] | None) -> str:
            return f"In the hand: {_in_the_hand(run)}<br>Then: {_after_the_hand(run, fell)}"

        told: dict[tuple[str, ...], list[str]] = {}
        for way in moving:
            measured = way["run"]["measured"]
            cells = [
                cell(measured, measured["body_first_touched_the_floor"])
                + (" Front and back are exchanged." if way in ways["turned"] else "")
            ]
            for under in more:
                assert again is not None
                run = next(
                    r for r in again["runs"] if (r["under"], r["way"]) == (under, way["setting"])
                )
                cells.append(cell(run, run["fell_after"]))
            told.setdefault(tuple(cells), []).append(
                escape(_capital(_differs(report, way["setting"])))
            )
        calm += [
            run
            for run in (
                *(way["run"]["measured"] for way in moving),
                *(
                    run
                    for run in (again["runs"] if more and again else [])
                    if run["way"] in [way["setting"] for way in moving]
                ),
            )
            if run["outcome"]["value"] == FELL and _calm(run["in_the_hand"])
        ]
        # Ways that did the very same take one line together.
        rows = [["<br>or: ".join(names), *cells] for cells, names in told.items()]
        if rows:
            out.append(
                _table(["What is wrong", _capital(_usual(report)), *map(escape, more)], rows)
            )
        if ways["never"]:
            quiet = [
                r for r in (again["runs"] if more and again else [])
                if r["way"] in [way["setting"] for way in ways["never"]] and not never_acted(r)
            ]  # fmt: skip
            what = "; or: ".join(
                dict.fromkeys(
                    said("imu.mounting", way["setting"]["imu.mounting"])
                    if "imu.mounting" in way["setting"]
                    else _differs(report, way["setting"])
                    for way in ways["never"]
                )
            )
            out.append(
                _tag("p", f"In the other {_plural(len(ways['never']), 'way')} the motors never "
                     f"came on, in the hand or after it ({escape(what)})."
                     + (f" With other settings they did in {len(quiet)} runs." if quiet else ""))
            )  # fmt: skip
        out.insert(0, _tag("p", f"With the {_program(name)}. Each line is one run of "
                   f"&#8220;{escape(_says(report, ways_scene(report)))}&#8221;. The right way: "
                   f"{escape(_setting(report['shown_setting']))}."))  # fmt: skip
    if not out:
        return ""
    return (
        _tag("h2", "If it is put together wrong")
        + _tag("p", _no_sign_is_sure(report, _by_hand(report)))
        + "".join(out)
        + (
            _tag("p", _tag("b", "A robot that is calm in the hand can still be wrong. ")
                 + f"In {_plural(len(calm), 'of these runs', 'of these runs')} it did not twist "
                 "and its wheels hardly turned while it was held, and it fell when it was let go. "
                 "Only the checks tell.")
            if calm
            else ""
        )
        + _tag("p", "Only one side wrong, one motor or one encoder, is in the list of broken parts "
               "in the details.")
    )  # fmt: skip


def _calm(hand: dict[str, Any]) -> bool:
    """Whether a person holding the robot would have noticed little: no twist, slow wheels."""
    return hand["motors_first_acted_after_power_on"] is not None and (
        abs(hand["turned"]["value"]) < TWIST and hand["fastest_wheel"]["value"] < RACING
    )


def ways_scene(report: dict[str, Any]) -> str:
    """The scenario the ways of putting it together are told by: the first it is to stand in."""
    return str(report["to_stand_through"][0])


def _balance(report: dict[str, Any]) -> str:
    lean = report["body"]["balances_at"]["value"]
    return f"{abs(lean):.1f} degrees {'forward' if lean > 0 else 'back'} from upright"


def _simulated(report: dict[str, Any]) -> str:
    """What was simulated, in the figures a person can hold a built robot against."""
    body = report["body"]
    ahead = body["weight_ahead_of_the_axle"]
    side = "ahead of" if ahead["value"] >= 0 else "behind"
    items = [
        f"The simulated robot weighs {_quantity(body['mass'])}. The weight of all but its wheels "
        f"sits {_number(abs(ahead['value']))} mm {side} the axle and "
        f"{_quantity(body['weight_above_the_axle'])} above it, so it balances "
        f"{_balance(report)}. These figures are the parts list's.",
        *map(escape, report["notes"]),
    ]
    return _tag("h2", "What was simulated") + _list(items)


def _bench(report: dict[str, Any]) -> str:
    items = []
    for choice in report["choices"]:
        title, how = BENCH.get(
            choice["what"],
            (choice["what"], "Find out which it is: " + "; ".join(choice["options"])),
        )
        how = report["how_to_check"].get(choice["what"], how)
        good = []
        for name in report["firmwares"]:
            for s in _full(report, name, "usually_stood_through"):
                value = s["setting"][choice["what"]]
                if value not in good:
                    good.append(value)
        only = (
            f" In {_usual(report)} the robot stood as wanted only where "
            f"{escape(said(choice['what'], good[0]))}."
            if len(good) == 1
            else ""
        )
        items.append(f"{_tag('b', escape(title))} {escape(how)}{only}")
    if any(one["what"].startswith("imu.gyro_zero") for one in report["sweeps"]["fine"]):
        items.append(
            f"{_tag('b', 'What does the sensor read at rest?')} Lay the robot still and read its "
            "turning rates. The short answer says with which readings the simulated robot stood."
        )
    lean = [one["what"] for one in report["sweeps"]["fine"] if one["what"] in SHOWS_AS_LEAN]
    about = {what: AS_ABOVE if at else _no_range(report) for at, what in enumerate(lean)}
    items += [
        f"{_tag('b', _capital(called(entry)) + '.')} {_to_do(report, one)}"
        f"{about.get(one['what'], '')}"
        for one in report["sweeps"]["fine"]
        for entry in report["assumed_numbers"]
        if entry["what"] == one["what"] and "gyro_zero" not in one["what"]
    ]
    items.append(
        f"{_tag('b', 'What does it weigh?')} Weigh the finished robot and compare it with the "
        "parts list: the simulated one weighs "
        f"{_quantity(report['body']['mass'])}. The simulation takes the list's word for it, and "
        "does not notice a robot that is heavier. Where the weight sits counts too: "
        "a few millimetres too far forward or back can make it roll away or fall. The "
        f"simulated one balances with its motors off at {_balance(report)}. "
        "Nobody has weighed the built robot or balanced it."
    )
    return (
        _tag("h2", "Check these before the first balance on the floor")
        + _tag("p", "Let the motors run for these checks only with both wheels in the air.")
        + _tag("ol", *(_tag("li", item) for item in items))
        + (
            _tag(
                "p",
                "The first answers belong together: the robot stood at best in the combination or "
                "combinations in the short answer.",
            )
            if report["choices"]
            else ""
        )
    )


def _no_range(report: dict[str, Any]) -> str:
    """That no range is known for the lean a finished robot balances at, and what is known."""
    told = (
        f" {_tag('b', 'No safe range is known for that reading.')} It shows all these errors at "
        "once. The ranges in the short answer are for one error at a time"
        + (", and with no friction in the motors" if _frictionless(report) else "")
        + ". So the number is an aim, and being near it is no proof."
    )
    varied = report.get("in_the_hand") or {"runs": []}
    fell = [run for run in varied["runs"] if run["fell_after"] is not None]
    if fell:
        told += (
            " A small error can be enough: the simulated robot fell with &#8220;"
            + "&#8221; and with &#8220;".join(dict.fromkeys(escape(run["says"]) for run in fell))
            + "&#8221;."
        )
    return told + " If the reading is well away from the number, find out why before the floor."


def _way_went(report: dict[str, Any], name: str, way: dict[str, Any]) -> str:
    """What else the first run a robot is to stand through showed of a way it did not stand in."""
    if not report["to_stand_through"] or way["upright_through"][name]:
        return ""
    run = next(
        r["measured"] for r in report["runs"]
        if (r["firmware"], r["setting"], r["scenario"])
        == (name, way["setting"], ways_scene(report))
    )  # fmt: skip
    fell = run["body_first_touched_the_floor"]
    if fell is not None:
        return f"; it fell after {_quantity(fell)}"
    if run["let_go_after_power_on"] is None:
        broke = (
            "the run broke off"
            if not run["in_the_hand"]["whole"]
            else "its motors came on in the hand and went off again, so it was not let go"
        )
        return f"; no clear answer: {broke}"
    return "; no clear answer"


def _settings(report: dict[str, Any]) -> str:
    if len(report["settings"]) < 2:
        return ""
    names = list(report["firmwares"])
    wanted = report["to_stand_through"]
    rows = []
    for s in report["settings"]:
        cells = [
            escape(
                said(what, value)[len("the sensor board's ") :] if what == "imu.mounting" else value
            )
            for what, value in s["setting"].items()
        ]
        for name in names:
            sure, stood, up = (
                len(s[how][name])
                for how in ("stood_through", "usually_stood_through", "upright_through")
            )
            kind, sign = (
                ("good", "&#10003;") if wanted and sure == len(wanted) else ("bad", "&#10007;")
            )
            text = f"stood in {stood} of {len(wanted)}"
            if stood == len(wanted) > sure:
                kind, sign = "open", "?"
                text += f", {stood - sure} of them not surely"
            if up > stood:
                text += f", and in {up - stood} more not as it should"
            text += _way_went(report, name, s)
            if name in s["never_started_for"]:
                text = "its motors never came on"
            if _undecided(report, name, s["setting"]):
                kind, sign, text = "open", "?", "no clear answer"
                if up:
                    text += f"; it stayed up in {up} of {len(wanted)}"
            if name in s["forward_is_back_for"]:
                text += " (front and back exchanged)"
            cells.append(_tag("span", _tag("b", sign), " ", text,
                              class_=f"mark {kind}"))  # fmt: skip
        rows.append(cells)
    head = [
        *(escape(SHORT.get(c["what"], c["what"])) for c in report["choices"]),
        *map(escape, names),
    ]
    asked = ", ".join(escape(s["says"].lower()) for s in report["scenarios"] if s["name"] in wanted)
    return (
        _tag("p", f"Each firmware ran every scenario in every row. Counted here are the "
               f"{len(wanted)} it has to stand through: {asked}. Each number is for "
               f"{_usual(report)}; not surely means that it did not stand under every other "
               "choice too.")
        + _table(head, rows)
    )  # fmt: skip


def _scenes(report: dict[str, Any]) -> str:
    out = [
        _tag("p", "These runs are for the way of building it that stood in most runs: "
             + escape(_setting(report["shown_setting"])) + f". They are in {_usual(report)}. "
             "Time counts from the moment the "
             "robot is let go: what it did in the hand before that stands in its own part "
             "above. Each role has its plots; a dashed line is a limit. For the "
             "current and the voltage it holds over a whole second, so a short spike past it is "
             "allowed. What a hand does to the robot does not count either."),
    ]  # fmt: skip
    for scenario in report["scenarios"]:
        if scenario["not_simulated"] is not None:
            continue
        inside = []
        if scenario["expect"]:
            inside.append(_tag("p", "Why it was run: " + escape(scenario["expect"]["because"])))
        for run in report["runs"]:
            if (run["scenario"], run["setting"]) != (scenario["name"], report["shown_setting"]):
                continue
            crossed = [f"{escape(c['role'])}: {_left(c)}" for c in run["left"]]
            inside += [
                _tag("h4", f"{_program(run['firmware'])}"),
                _tag(
                    "p",
                    _mark(run),
                    "<br>",
                    " ".join(filter(None, [_what_happened(run), _why(run)])),
                ),
                _plots(run, report["limits"]),
                _tag("p", "The run does not count, so no trace of it is held to its limit.")
                if not counts(run)
                else _tag("p", "Limits it left, in order:") + _list(crossed)
                if crossed
                else _tag("p", "No trace left its limit."),
                _again(run),
            ]
        out.append(_tag("details", _tag("summary", escape(scenario["says"])), *inside))
    return "".join(out)


def _again(run: dict[str, Any]) -> str:
    """How the run came out with the model's own choices made otherwise."""
    others = run.get("modelled_otherwise_too", [])
    if not others:
        return ""
    same = "the same answer each time" if not run["flips_with"] else "not the same answer each time"
    return _tag(
        "p",
        f"Run {_plural(len(others), 'more time')} with one unsettled thing taken "
        f"otherwise ({'; '.join(escape(_otherwise(o['what'])) for o in others)}): {same}.",
    )


def _faults(report: dict[str, Any]) -> str:
    faults = report["faults"]
    runs = faults["runs"]
    if not runs:
        return ""
    rows = []
    for run in runs:
        first = run["look_first_at"]
        says = _mark(run)
        if run["as_the_design_wants"]:
            where = "nothing: it looks healthy"
        elif not counts(run):
            where = "nowhere: the run does not count"
        elif first is not None:
            right = "" if first["role"] == run["whose"] else f" (wrong: it is {run['whose']})"
            where = f"{_tag('b', escape(first['role']))}: {_left(first)}{escape(right)}"
        else:
            where = ": ".join(filter(None, ("cause not clear", "; ".join(map(_left, run["left"])))))
        told = _what_happened(run)
        if never_acted(run["measured"]):
            told = "The motors never came on."
        elif run["measured"]["asked"]["lifted"] is not None:
            told = f"In the hand: {_in_the_hand(run['measured'])}<br>Then: {told}"
        rows.append([escape(run["faults"][0]), says, told, where])
    named = len(runs) - sum(
        len(faults[how]) for how in ("ticked", "pointed_wrong", "cause_not_clear")
    )
    told = f"Of {len(runs)} broken parts it named the right place to look for {named}."
    if faults["cause_not_clear"]:
        told += (
            f" For {len(faults['cause_not_clear'])} it saw that something was wrong and not what."
        )
    if faults["pointed_wrong"]:
        told += f" Wrongly named: {escape('; '.join(faults['pointed_wrong']))}."
    told += (
        f" {_tag('b', 'It did not notice: ' + escape('; '.join(faults['ticked'])) + '.')} "
        "A robot with that fault gets a clean report."
        if faults["ticked"]
        else " It gave none of them a tick."
    )
    return (
        _tag("p", f"The {_program(report['tested_further'])} ran the scenario "
               f"&#8220;{escape(_fault_scene(report))}&#8221; again with one part at a time broken "
               f"on purpose. {told} {_once(report)}")
        + _table(["Broken on purpose", "The report says", "What happened", "Where it points"],
                 rows)
    )  # fmt: skip


def _fault_scene(report: dict[str, Any]) -> str:
    name = report["faults"]["scenario"]
    return str(next(s["says"] for s in report["scenarios"] if s["name"] == name))


def _cell(run: dict[str, Any], *before: str) -> str:
    """One swept run in a table: was it as the design wants, and how far it leant."""
    measured = run["measured"]
    value = measured["outcome"]["value"]
    kind, sign = {True: ("good", "&#10003;"), False: ("bad", "&#10007;")}.get(
        run["as_the_design_wants"], ("open", "?")
    )
    text = value if value in (STOOD, FELL) else "no clear answer"
    if value == STOOD:
        text += f", {_quantity(measured['largest_tilt'])}"
    if value == STOOD and run["left"]:
        text += f", but {run['left'][0]['key']}"
    return _tag("span", *before, _tag("b", sign), " ", escape(text), class_=f"mark {kind}")


def _alone(report: dict[str, Any]) -> list[tuple[dict[str, Any], list[tuple[float, Any]]]]:
    """Each assumed number with the runs that changed it alone, by its value."""
    runs = report["sweeps"]["alone"]
    each = len(runs) // max(1, len(report["assumed_numbers"]))
    return [
        (entry, [(r["setting"][entry["what"]], r) for r in runs[at * each : (at + 1) * each]])
        for at, entry in enumerate(report["assumed_numbers"])
    ]


def _felled(report: dict[str, Any]) -> list[str]:
    """The numbers that alone, somewhere in their range, spoil the run, with the values tried."""
    told = []
    for entry, runs in _alone(report):
        bad = felled([run for _, run in runs])
        if not bad:
            continue
        good = [_number(value) for value, run in runs if run not in bad]
        told.append(
            f"{_tag('b', called(entry))} (it stood at {', '.join(good) or 'none'}; not at "
            + ", ".join(_number(value) for value, run in runs if run in bad)
            + escape(f" {UNITS.get(entry['unit'], entry['unit'])}".rstrip())
            + ")"
        )
    return told


def _sweeps(report: dict[str, Any]) -> str:
    sweeps = report["sweeps"]
    if not (sweeps["grid"] or sweeps["alone"] or sweeps["drawn"]):
        return ""
    out = [
        _tag("p", f"One run, &#8220;{escape(_swept(report))}&#8221;, again with other values "
             "for what nobody has measured. It ran with the "
             f"{_program(report['tested_further'])}, put together in the one way shown, and "
             f"says nothing of the other scenarios or ways. {_once(report)}"),
    ]  # fmt: skip
    if sweeps["grid"]:
        (down, across) = sweeps["grid_of"]
        numbers = {entry["what"]: entry for entry in report["assumed_numbers"]}
        units = {what: entry["unit"] for what, entry in numbers.items()}
        cells = {
            (r["setting"][down["what"]], r["setting"][across["what"]]): r for r in sweeps["grid"]
        }

        rows = [
            [escape(_with_unit(d, units[down["what"]])),
             *(_cell(cells[(d, a)]) for a in across["values"])]
            for d in down["values"]
        ]  # fmt: skip
        head = [
            f"{called(numbers[down['what']])} (down), {called(numbers[across['what']])} (across)"
        ]
        head += [escape(_with_unit(a, units[across["what"]])) for a in across["values"]]
        out += [_tag("p", "Both at once, with the largest tilt it reached:"), _table(head, rows)]
    if sweeps["alone"]:
        rows = [
            [called(entry, unit=True),
             *(_cell(r, f"{_number(value)}: ") for value, r in runs)]
            for entry, runs in _alone(report)
        ]  # fmt: skip
        head = ["One number alone", "at its least", *[""] * (len(rows[0]) - 3), "at its most"]
        spoil = _felled(report)
        told = (
            f"{_plural(len(spoil), 'number')} can spoil it alone: {'; '.join(spoil)}."
            if spoil
            else "None of them alone spoiled it."
        )
        out += [_tag("p", "Each number changed alone, over the whole of its range. " + told),
                _table(head, rows)]  # fmt: skip
    for name, drawn in _draws(report).items():
        others = felled(drawn)
        stood = [r for r in drawn if r not in others]
        tilts = [r["measured"]["largest_tilt"]["value"] for r in stood]
        between = (
            f" Those that stood leant {min(tilts):.1f} to {max(tilts):.1f} degrees at most."
            if tilts
            else ""
        )
        out.append(
            _tag("p", f"All {len(report['assumed_numbers'])} assumed numbers drawn at random "
                 f"within their ranges, {_plural(len(drawn), 'time')} (seed {sweeps['seed']}), "
                 f"{_program(name)}: "
                 f"the robot stood as it should {_plural(len(stood), 'time')}.{between} "
                 f"{_no_longer(report, name, drawn)}")
        )  # fmt: skip
        if others:
            whats = [entry["what"] for entry in report["assumed_numbers"]]
            rows = [
                [_what_happened(r), *(_number(r["setting"][what]) for what in whats)]
                for r in others
            ]
            head = ["What happened", *(called(e, unit=True)
                                       for e in report["assumed_numbers"])]  # fmt: skip
            words = f"The {len(others)} draws that did not stand as they should, with their values"
            out.append(_tag("details", _tag("summary", words), _table(head, rows)))
    return "".join(out)


def _assumed(report: dict[str, Any]) -> str:
    rows = [
        [f"{escape(SHORT.get(c['what'], c['what']))}<br>{_tag('code', escape(c['what']))}",
         escape(report["shown_setting"][c["what"]]),
         "; ".join(map(escape, c["options"])), escape(c["why"])]
        for c in report["choices"]
    ]  # fmt: skip
    rows += [
        [f"{called(e)}<br>{_tag('code', escape(e['what']))}",
         escape(_with_unit(e["value"], e["unit"])),
         f"{_number(e['range'][0])} to {_number(e['range'][1])}", escape(e["why"])]
        for e in report["assumed_numbers"]
    ]  # fmt: skip
    limits = [
        [escape(name.replace("_", " ")), _quantity(limit), escape(limit["source"])]
        for name, limit in report["limits"].items()
    ]
    return (
        _tag(
            "p",
            "The design does not state these. Measure one and the report gets firmer. A "
            "reason that begins with &#8220;ours&#8221; marks our own choice.",
        )
        + _table(["What", "Used", "Could be", "Why it is assumed"], rows)
        + _tag("h3", "The limits, and where they come from")
        + _table(["Limit", "Value", "Source"], limits)
        + (
            _tag(
                "p",
                _tag(
                    "b",
                    "No limit was given for these, so nobody checked them and no run gets a tick: ",
                )
                + escape(", ".join(name.replace("_", " ") for name in report["no_limit_for"]))
                + ".",
            )
            if report["no_limit_for"]
            else ""
        )
    )


def _not_covered(report: dict[str, Any]) -> str:
    """The few gaps a person must know before anything else, in a line each."""
    known = report["not_covered"]
    return _tag("h2", "Not covered") + _tag(
        "p", "The simulation cannot see these. A tick says nothing about them."
    ) + _list([
        f"{_tag('b', escape(_capital(name)) + '.')} {escape(_capital(known[name]))}."
        for name in FIRST_NOT_COVERED if name in known
    ] + [
        f"{_tag('b', 'A broken part it does not notice.')} {_capital(words)}."
        for words in _blind(report)
    ])  # fmt: skip


def _more(title: str, inside: str) -> str:
    return _tag("details", _tag("summary", escape(title)), inside) if inside else ""


def page(report: dict[str, Any]) -> str:
    """The whole report as one HTML document: a first page to act on, then what it rests on."""
    name = escape(report["robot"])
    gaps = _list([
        f"{_tag('b', escape(_capital(what)) + ':')} {escape(words)}."
        for what, words in report["not_covered"].items()
    ])  # fmt: skip
    marks = [
        [f"{_program(name)}", f"<code>{found['elf_sha256'][:16]}</code>",
         f"<code>{found['robot_sha256'][:16]}</code>",
         f"<code>{found['netlist_sha256'][:16]}</code>",
         f"<code>{found['simulation_sha256'][:16]}</code>", escape(found["sources_note"])]
        for name, found in report["firmwares"].items()
    ]  # fmt: skip
    rests = _table(["", "Firmware file", "Robot files", "Wiring", "Simulation code",
                    "Its sources"], marks) + _tag(
        "p", "First 16 characters of each SHA-256. The simulation's covers every file of it: this "
        "code, the simulated board with its sensor and motor driver, and the library they run on. "
        f"Physics: MuJoCo {escape(report['mujoco'])}. The numbers, whole, and the hash of each "
        "file are in report.json.",
    )  # fmt: skip
    body = "".join([
        '<p class="label">SIMULATED - nothing here was measured on a built robot</p>',
        _tag("h1", f"{name}: does it balance?"),
        _tag("p", "A computer ran the robot's own design: its parts, its wiring and its real "
             "program. This report advises. It approves nothing. All of it is simulated, and none "
             "of its numbers is a forecast."),
        _rewritten(report, simulation_files()),
        _in_short(report), _first_start(report),
        _in_these_words(report), _tag("h2", "The short answer"), _short_answer(report),
        _hand_part(report), _wrong_part(report), _bench(report),
        _not_covered(report), _simulated(report),
        _tag("h2", "What happened in each scenario"),
        _tag("p", "Built this way: " + escape(_setting(report["shown_setting"]))
             + f". Run in {_usual(report)}."),
        _tag("p", "A tick means that the whole run went as the design wants for as long as it "
             "lasted, and that it still "
             "did when what nobody has settled was taken otherwise. &#8220;Look first "
             "at&#8221; is a hint and no proof of whose fault it is."),
        _overview(report), _long_runs(report), _side_by_side(report),
        _tag("h2", "Details"),
        _more("Every way it may be put together", _settings(report)),
        _more("What each run looked like", _scenes(report)),
        _more("Would this report notice a broken part?", _faults(report)),
        _more("If the assumed numbers are wrong", _sweeps(report)),
        _more("Everything that is not covered", gaps),
        _more("What was assumed, and the limits", _assumed(report)),
        _more("What this rests on", rests),
    ])  # fmt: skip
    return (
        '<!DOCTYPE html>\n<html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f"<title>{name}: simulated balancing</title><style>{_STYLE}</style></head>"
        f'<body><main>{body}</main><div id="tip" hidden></div><script>{_SCRIPT}</script>'
        "</body></html>\n"
    )


def write_page(report: dict[str, Any], path: str) -> None:
    """Write the report's page to ``path``."""
    text = page(report)
    with open(path, "w", encoding="utf-8") as file:
        file.write(text)


_STYLE = """
:root{color-scheme:light;--surface:#fff;--ink:#191919;--soft:#666;--rule:#e4e4e4;--s1:#257de0;
--s2:#f47230;--good:#006c10;--bad:#b32425;--open:#666}
@media (prefers-color-scheme:dark){:root{color-scheme:dark;--surface:#191919;--ink:#efefef;
--soft:#9c9c9c;--rule:#383838;--s1:#338ced;--s2:#e76624;--good:#0aac23;--bad:#eb6263;--open:#9c9c9c}}
body{margin:0;background:var(--surface);color:var(--ink);font:16px/1.5 system-ui,sans-serif}
main{max-width:70rem;margin:0 auto;padding:1.5rem 1rem 4rem}
main>p,main>ul,main>ol,details>p{max-width:46rem}
h1{font-size:1.7rem;line-height:1.2;margin:.4rem 0}h2{font-size:1.2rem;margin:2rem 0 .4rem}
h4{margin:1.2rem 0 .2rem}li{margin:.35rem 0}
.label{display:inline-block;border:2px solid var(--ink);padding:.1rem .5rem;font-weight:700}
.wide{overflow-x:auto}table{border-collapse:collapse;font-size:.9rem;width:100%}
th,td{text-align:left;vertical-align:top;padding:.45rem .7rem .45rem 0;
border-bottom:1px solid var(--rule)}th{color:var(--soft);font-weight:600}
.good b{color:var(--good)}.bad b{color:var(--bad)}
.open b{color:var(--open)}.part b{color:var(--bad)}
details{border-bottom:1px solid var(--rule);padding:.5rem 0}
details details{margin-left:1rem}
summary{cursor:pointer;font-weight:600}
.plots{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:1rem 1.5rem}
figure{margin:0}figcaption{font-size:.82rem;min-height:2.6em}svg{width:100%;height:auto;display:block}
.legend{color:var(--soft);white-space:nowrap;margin-left:.4rem}
.key{display:inline-block;width:14px;border-top:3px solid;vertical-align:middle;margin-right:4px}
.key.s1{border-color:var(--s1)}.key.s2{border-color:var(--s2)}
.key.dashed{border-top:2px dashed var(--soft)}
.grid{stroke:var(--rule)}.tick{fill:var(--soft);font-size:10px}
.limit{stroke:var(--soft);stroke-dasharray:5 4;stroke-width:1.2}
.line{fill:none;stroke-width:1.8;stroke-linejoin:round}.line.s1{stroke:var(--s1)}
.line.s2{stroke:var(--s2)}.cross{stroke:var(--soft);visibility:hidden}
#tip{position:fixed;pointer-events:none;background:var(--surface);border:1px solid var(--rule);
padding:.3rem .5rem;font-size:.8rem;box-shadow:0 2px 8px #0003}
@media print{body{font-size:13px;line-height:1.4}main{padding:0}details{display:block}}
"""
_SCRIPT = """
const tip=document.getElementById('tip');
for(const svg of document.querySelectorAll('svg[data-plot]')){
const d=JSON.parse(svg.dataset.plot),cross=svg.querySelector('.cross');let at=0;
const show=(i,px,py)=>{at=Math.max(0,Math.min(d.t.length-1,i));
const[l,r,end]=d.x,x=l+(r-l)*d.t[at]/end;cross.setAttribute('x1',x);cross.setAttribute('x2',x);
cross.style.visibility='visible';tip.replaceChildren();
const line=t=>{const e=document.createElement('div');e.textContent=t;tip.append(e)};
line(d.t[at].toFixed(2)+' s');
for(const[n,v]of d.lines)line((v[at]===null?'-':v[at].toFixed(2)+' '+d.unit)+' '+n);
tip.hidden=false;tip.style.left=Math.min(px+14,innerWidth-150)+'px';tip.style.top=py+14+'px'};
const hide=()=>{cross.style.visibility='hidden';tip.hidden=true};
svg.addEventListener('pointermove',e=>{const b=svg.getBoundingClientRect(),[l,r,end]=d.x,
t=((e.clientX-b.left)/b.width*svg.viewBox.baseVal.width-l)/(r-l)*end;
let i=d.t.findIndex(v=>v>=t);show(i<0?d.t.length-1:i,e.clientX,e.clientY)});
svg.addEventListener('pointerleave',hide);svg.addEventListener('blur',hide);
svg.addEventListener('keydown',e=>{const s={ArrowLeft:-10,ArrowRight:10}[e.key];if(!s)return;
e.preventDefault();const b=svg.getBoundingClientRect();show(at+s,b.left+b.width/2,b.top)});}
"""
