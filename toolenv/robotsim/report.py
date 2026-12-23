"""The report on a robot's scenarios for a person: one page of plain words, then the rest.

One file that needs nothing else: its plots are drawn here as SVG, and a few lines of script
read a value out under the pointer. The data is :func:`scenarios.simulate_case`'s; the same data
is written beside it for machines.

It imports nothing of the harness.
"""

from __future__ import annotations

import json
import math
from collections.abc import Callable, Sequence
from html import escape
from typing import Any

#: How a person says a setting, and how they find out on the bench which one is true.
WORDS: dict[str, Callable[[str], str]] = {
    "motor.red_positive_turns": lambda way: (
        f"each motor turns {way} on red positive, seen from its shaft"
    ),
    "motor.a_leads_b_turning": lambda way: (
        f"yellow leads white while the shaft turns {way}, seen from the shaft"
    ),
    "imu.mounting": lambda way: _mounting(way),
}
SHORT = {
    "motor.red_positive_turns": "Red positive turns the shaft",
    "motor.a_leads_b_turning": "Yellow leads white turning",
    "imu.mounting": "Sensor board",
}
BENCH = {
    "motor.red_positive_turns": (
        "Which way does a motor turn?",
        "Take one gearmotor in your hand. Put its red lead on plus and its black lead on minus, "
        "at a few volts. Look at the end of the shaft: does it turn clockwise or "
        "counterclockwise?",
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
}  # fmt: skip
UNITS = {"1": "", "deg": "degrees", "deg/s": "degrees/s", "m/s**2": "m/s\u00b2",
         "N*m": "N\u00b7m", "kg*m**2": "kg\u00b7m\u00b2"}  # fmt: skip
STOOD, FELL = "stood", "fell"
_PLOT = (330, 150)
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


def _number(value: float, digits: int = 3) -> str:
    text = f"{value:.{digits}g}"
    return f"{float(text):g}" if abs(value) >= 1e-3 or value == 0 else text


def _with_unit(value: float, unit: str) -> str:
    return f"{_number(value)} {UNITS.get(unit, unit)}".strip()


def called(entry: dict[str, Any], *, unit: bool = False) -> str:
    """An assumed number's name in plain words, escaped, with its unit where asked."""
    name = NAMES.get(entry["what"], entry["what"])
    shown = UNITS.get(entry["unit"], entry["unit"])
    return escape(f"{name} ({shown})" if unit and shown else name)


def _quantity(found: dict[str, Any] | None) -> str:
    if found is None or found["value"] is None:
        return "-"
    return _with_unit(found["value"], found["unit"])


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
    kind, sign, words = {
        True: ("good", "&#10003;", "as the design wants"),
        False: ("bad", "&#10007;", "not as the design wants"),
        None: ("open", "?", "not decided"),
    }[good]
    return _tag("span", _tag("b", sign), " ", words, class_=f"mark {kind}")


def _what_happened(run: dict[str, Any]) -> str:
    measured = run["measured"]
    value = measured["outcome"]["value"]
    peak = _quantity(measured["largest_tilt"])
    off = measured["motors_last_went_off"]
    motors = "the motors stayed on"
    if off is not None:
        motors = f"the motors went off after {_quantity(off)}"
    laid = measured["asked"]["laid_down"]
    if value == STOOD:
        seen = " It did not fall, so what follows a fall was not seen."
        return (
            f"Stood. It leant {peak} at most.{seen if run['recovered_instead_of_falling'] else ''}"
        )
    if value == FELL:
        fell = _quantity(measured["body_first_touched_the_floor"])
        before = " before anything was done to it" if run["fell_before_anything_was_done"] else ""
        return f"Fell{before}. Its body touched the floor after {fell}, and {motors}."
    if laid is not None and laid["given"]:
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
    return f"Not decided: {escape(measured['outcome']['reason'])}."


def _pointer(run: dict[str, Any]) -> str:
    first = run["traces"]["look_first_at"]
    if run["as_the_design_wants"] or first is None:
        return ""
    at = _quantity(first["left_its_limit_after_let_go"])
    return f"Look first at {_tag('b', escape(first['role']))}: {escape(first['what'])}, at {at}."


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


def _full(report: dict[str, Any], name: str) -> list[dict[str, Any]]:
    """The settings in which a firmware stood through everything it was to stand through."""
    wanted = report["to_stand_through"]
    return [s for s in report["settings"] if s["stood_through"][name] == wanted]


def _short_answer(report: dict[str, Any]) -> str:
    ways, wanted = len(report["settings"]), len(report["to_stand_through"])
    out = []
    for name in report["firmwares"]:
        full = _full(report, name)
        some = [s for s in report["settings"] if s["stood_through"][name]]
        start = f"With the {_tag('b', escape(name))} firmware the simulated robot "
        if not full:
            most = max((len(s["stood_through"][name]) for s in report["settings"]), default=0)
            told = f"never stood through {'the run' if wanted == 1 else f'all {wanted} runs'} "
            told += "it has to stand in"
            told += f", in any of the {ways} ways it may be put together." if ways > 1 else "."
            if some:
                told += f" The best way stood in {most}."
            out.append(start + told)
            continue
        told = f"stood in {len(full)} of the {ways} ways it may be put together" if ways > 1 else (
            "stood")  # fmt: skip
        items = [
            escape(_setting(s["setting"]))
            + (
                " <em>(it stands, but its firmware takes its back for its front, so a drive "
                "command would send it the wrong way)</em>"
                if name in s["forward_is_back_for"]
                else ""
            )
            for s in full
        ]
        out.append(start + told + (":" + _list(items) if ways > 1 else "."))
    if ways > 1:
        out.append(
            f"Nobody has written down which of the {ways} ways is the real one. "
            "The bench checks below settle it before the motors are first switched on."
        )
    felled = _felled(report)
    if felled:
        out.append(
            "Even put together the right way, it falls if one of these numbers, which nobody has "
            f"measured, is far enough off: {'; '.join(felled)}."
        )
    return _list(out)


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
            told = [_mark(run), _what_happened(run), _pointer(run)]
            cells.append("<br>".join(part for part in told if part))
        rows.append(cells)
    head = ["What was done", *(f"{escape(name)} firmware" for name in report["firmwares"])]
    return _table(head, rows)


def _bench(report: dict[str, Any]) -> str:
    if not report["choices"]:
        return ""
    items = []
    for choice in report["choices"]:
        title, how = BENCH.get(
            choice["what"],
            (choice["what"], "Find out which it is: " + "; ".join(choice["options"])),
        )
        good = []
        for name in report["firmwares"]:
            for s in _full(report, name):
                value = s["setting"][choice["what"]]
                if value not in good:
                    good.append(value)
        only = (
            f" The robot stood only where {escape(said(choice['what'], good[0]))}."
            if len(good) == 1
            else ""
        )
        items.append(f"{_tag('b', escape(title))} {escape(how)}{only}")
    if any(entry["what"].startswith("imu.gyro_zero") for entry in _felled_by(report)):
        items.append(
            f"{_tag('b', 'What does the sensor read at rest?')} Lay the robot still and read its "
            "turning rates. Each should be near 0 degrees/s. The robot fell when one was far "
            "enough off; the short answer says at which values."
        )
    return (
        _tag("h2", "Check these on the bench first")
        + _tag("ol", *(_tag("li", item) for item in items))
        + _tag(
            "p",
            "The answers belong together: the robot stood only in the combinations listed above.",
        )  # fmt: skip
    )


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
            stood = len(s["stood_through"][name])
            whole = stood == len(wanted)
            sign = "&#10003;" if whole else "&#10007;"
            text = f"stood in {stood} of {len(wanted)}"
            if name in s["never_started_for"]:
                text = "never switched its motors on"
            if name in s["forward_is_back_for"]:
                text += ", front and back exchanged"
            cells.append(_tag("span", _tag("b", sign), " ", text,
                              class_="mark " + ("good" if whole else "bad")))  # fmt: skip
        rows.append(cells)
    head = [
        *(escape(SHORT.get(c["what"], c["what"])) for c in report["choices"]),
        *map(escape, names),
    ]
    asked = ", ".join(escape(s["says"].lower()) for s in report["scenarios"] if s["name"] in wanted)
    return (
        _tag("h2", "Every way it may be put together")
        + _tag("p", f"Each firmware ran every scenario in every row. Counted here are the "
               f"{len(wanted)} it has to stand through: {asked}.")
        + _table(head, rows)
    )  # fmt: skip


def _scenes(report: dict[str, Any]) -> str:
    out = [
        _tag("h2", "What each run looked like"),
        _tag("p", "These runs are for the way of building it that stood in most runs: "
             + escape(_setting(report["shown_setting"])) + ". Time counts from the moment the "
             "robot is let go. Each role has its plots; a dashed line is a limit."),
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
            crossed = [
                f"{escape(c['role'])}: {escape(c['what'])} after "
                f"{_quantity(c['left_its_limit_after_let_go'])} "
                f"(limit {_quantity(c['limit'])}, reached {_quantity(c['worst'])})"
                for c in sorted(
                    (c for c in run["traces"]["checks"] if c["left_its_limit_after_let_go"]),
                    key=lambda c: c["left_its_limit_after_let_go"]["value"],
                )
            ]
            inside += [
                _tag("h4", f"{escape(run['firmware'])} firmware"),
                _tag("p", f"{_mark(run)} {_what_happened(run)}"),
                _plots(run, report["limits"]),
                _tag("p", "Limits it left, in order:") + _list(crossed)
                if crossed
                else _tag("p", "No trace left its limit."),
            ]
        out.append(_tag("details", _tag("summary", escape(scenario["says"])), *inside))
    return "".join(out)


def _faults(report: dict[str, Any]) -> str:
    runs = report["faults"]["runs"]
    if not runs:
        return ""
    rows = []
    for run in runs:
        first = run["traces"]["look_first_at"]
        rows.append([
            escape(run["flips"][0]), _what_happened(run),
            f"{escape(first['role'])}: {escape(first['what'])}, at "
            f"{_quantity(first['left_its_limit_after_let_go'])}" if first else "nothing",
        ])  # fmt: skip
    found = (
        "Every one made the robot fall, and every one was put down to the firmware or the wiring."
        if report["faults"]["all_found"]
        else "Not every one was found: do not take a clean report as proof of right signs."
    )
    return (
        _tag("h2", "Would it notice a wrong wire?")
        + _tag("p", f"The {escape(report['tested_further'])} firmware ran again with one part at "
               f"a time put the wrong way round on purpose. {found}")
        + _table(["Put the wrong way round", "What happened", "Where the report points"], rows)
    )  # fmt: skip


def _cell(run: dict[str, Any], *before: str) -> str:
    """One swept run in a table: did it stand, and how far it leant."""
    measured = run["measured"]
    value = measured["outcome"]["value"]
    kind, sign = {
        STOOD: ("good", "&#10003;"),
        FELL: ("bad", "&#10007;"),
    }.get(value, ("open", "?"))
    text = f"{value}, {_quantity(measured['largest_tilt'])}" if value == STOOD else value
    return _tag("span", *before, _tag("b", sign), " ", escape(text), class_=f"mark {kind}")


def _alone(report: dict[str, Any]) -> list[tuple[dict[str, Any], list[tuple[float, Any]]]]:
    """Each assumed number with the runs that changed it alone, by its value."""
    runs = report["sweeps"]["alone"]
    each = len(runs) // max(1, len(report["assumed_numbers"]))
    return [
        (entry, [(r["setting"][entry["what"]], r) for r in runs[at * each : (at + 1) * each]])
        for at, entry in enumerate(report["assumed_numbers"])
    ]


def _felled_by(report: dict[str, Any]) -> list[dict[str, Any]]:
    """The assumed numbers that alone, somewhere in their range, end the robot's standing."""
    return [
        entry
        for entry, runs in _alone(report)
        if any(r["measured"]["outcome"]["value"] != STOOD for _, r in runs)
    ]


def _felled(report: dict[str, Any]) -> list[str]:
    """Those numbers in words, with the values the robot stood and did not stand at."""
    return [
        f"{_tag('b', called(entry))} (stood at "
        + (", ".join(_number(v) for v, r in runs if r["measured"]["outcome"]["value"] == STOOD)
           or "none")
        + "; not at "
        + ", ".join(_number(v) for v, r in runs if r["measured"]["outcome"]["value"] != STOOD)
        + escape(f" {UNITS.get(entry['unit'], entry['unit'])}".rstrip())
        + ")"
        for entry, runs in _alone(report)
        if entry in _felled_by(report)
    ]  # fmt: skip


def _sweeps(report: dict[str, Any]) -> str:
    sweeps = report["sweeps"]
    if not (sweeps["grid"] or sweeps["alone"] or sweeps["drawn"]):
        return ""
    says = next(s["says"] for s in report["scenarios"] if s["name"] == sweeps["scenario"])
    out = [
        _tag("h2", "If the assumed numbers are wrong"),
        _tag("p", f"One run, &#8220;{escape(says)}&#8221;, again with other values for what "
             f"nobody has measured ({escape(report['tested_further'])} firmware)."),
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
        felled = _felled(report)
        told = (
            f"{_plural(len(felled), 'number')} can make it fall alone: {'; '.join(felled)}."
            if felled
            else "None of them alone made it fall."
        )
        out += [_tag("p", "Each number changed alone, over the whole of its range. " + told),
                _table(head, rows)]  # fmt: skip
    drawn = sweeps["drawn"]
    if drawn:
        stood = [r for r in drawn if r["measured"]["outcome"]["value"] == STOOD]
        tilts = [r["measured"]["largest_tilt"]["value"] for r in stood]
        between = (
            f" Those that stood leant {min(tilts):.1f} to {max(tilts):.1f} degrees at most."
            if tilts
            else ""
        )
        out.append(
            _tag("p", f"All {len(report['assumed_numbers'])} assumed numbers drawn at random "
                 f"within their ranges, {_plural(len(drawn), 'time')} (seed {sweeps['seed']}): "
                 f"the robot stood {_plural(len(stood), 'time')}.{between}")
        )  # fmt: skip
        others = [r for r in drawn if r not in stood]
        if others:
            whats = [entry["what"] for entry in report["assumed_numbers"]]
            rows = [
                [_what_happened(r), *(_number(r["setting"][what]) for what in whats)]
                for r in others
            ]
            head = ["What happened", *(called(e, unit=True)
                                       for e in report["assumed_numbers"])]  # fmt: skip
            words = f"The {len(others)} draws that did not stand, with their values"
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
        _tag("h2", "What was assumed")
        + _tag("p", "The design does not state these. Measure one and the report gets firmer.")
        + _table(["What", "Used", "Could be", "Why it is assumed"], rows)
        + _tag("h2", "The limits, and where they come from")
        + _table(["Limit", "Value", "Source"], limits)
    )


def page(report: dict[str, Any]) -> str:
    """The whole report as one HTML document."""
    name = escape(report["robot"])
    covered = _list([escape(line) for line in report["not_covered"]])
    marks = [
        [f"{escape(name)} firmware", f"<code>{found['elf_sha256'][:16]}</code>",
         f"<code>{found['robot_sha256'][:16]}</code>",
         f"<code>{found['netlist_sha256'][:16]}</code>",
         f"<code>{found['simulation_sha256'][:16]}</code>"]
        for name, found in report["firmwares"].items()
    ]  # fmt: skip
    body = "".join([
        '<p class="label">SIMULATED - nothing here was measured on a built robot</p>',
        _tag("h1", f"{name}: does it balance?"),
        _tag("p", "The robot was simulated from its own design: its parts, its wiring diagram and "
             "its real compiled firmware. This report advises. It approves nothing."),
        _tag("h2", "The short answer"), _short_answer(report), _bench(report),
        _tag("h2", "What happened in each scenario"),
        _tag("p", "Built this way: " + escape(_setting(report["shown_setting"])) + "."),
        _overview(report),
        _tag("p", "Where a run went wrong, the report names the role whose trace left its limit "
             "first. That is where to look first. It is not proof of whose fault it is."),
        _settings(report), _scenes(report), _faults(report), _sweeps(report),
        _tag("h2", "Not covered"), covered, _assumed(report),
        _tag("h2", "What this rests on"),
        _table(["", "Firmware file", "Robot files", "Wiring", "Simulation code"], marks),
        _tag("p", f"First 16 characters of each SHA-256. Physics: MuJoCo "
             f"{escape(report['mujoco'])}. The same numbers, whole, are in report.json."),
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
.mark{white-space:nowrap}.good b{color:var(--good)}.bad b{color:var(--bad)}
.open b{color:var(--open)}
details{border-bottom:1px solid var(--rule);padding:.5rem 0}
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
@media print{details{display:block}}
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
