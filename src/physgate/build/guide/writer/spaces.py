"""The space each of the app's drawings takes, in the drawing's own frame, in millimetres, z up.

What is checked is what is seen: the checker holds a part's space to the ends of its picture, and a
test holds every space here to the same ends. A hole a screw goes through is left open, so a screw
in its hole shares no room with the part.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping, Sequence
from typing import Literal

from physgate.build.guide.schema import (
    Box,
    Cylinder,
    Drawing,
    Length,
    Position,
    Prism,
    Rotation,
    Sides,
    Solid,
)
from physgate.build.guide.solids import plus

Sizes = Mapping[str, float]
At = tuple[float, float, float]
_ORIGIN: At = (0.0, 0.0, 0.0)
_ALONG: Mapping[str, At | None] = {"x": (0.0, 90.0, 0.0), "y": (90.0, 0.0, 0.0), "z": None}
#: How far each miter gear's teeth reach over the cone that two of them roll on is cut in steps.
_STEPS = 5


def length(value: float) -> Length:
    """``value`` millimetres."""
    return Length(value=round(value, 4), unit="mm")


def position(at: Sequence[float]) -> Position:
    """A place in millimetres."""
    x, y, z = (round(one, 4) + 0.0 for one in at)
    return Position(value=(x, y, z), unit="mm")


def turn(by: Sequence[float]) -> Rotation:
    """A turn about x, then y, then z, in degrees."""
    x, y, z = (round(one, 4) + 0.0 for one in by)
    return Rotation(value=(x, y, z), unit="deg")


def box(size: At, at: At = _ORIGIN) -> Box:
    """A box about ``at``."""
    return Box(
        kind="box",
        size=Sides(value=(round(size[0], 4), round(size[1], 4), round(size[2], 4)), unit="mm"),
        centre=position(at),
    )


def bar(
    radius: float,
    long: float,
    at: At = _ORIGIN,
    along: Literal["x", "y", "z"] = "z",
    bore: float | None = None,
) -> Cylinder:
    """A round bar about ``at``."""
    way = _ALONG[along]
    return Cylinder(
        kind="cylinder",
        radius=length(radius),
        length=length(long),
        centre=position(at),
        rotation=None if way is None else turn(way),
        bore=None if bore is None else length(bore),
    )


def drilled(
    size: At, holes: Sequence[tuple[float, float]], radius: float, at: At = _ORIGIN
) -> tuple[Box, ...]:
    """A plate about ``at`` with a hole along z at each of ``holes``, cut square, as boxes."""
    cuts = sorted({-size[0] / 2, size[0] / 2, *(x + s * radius for x, _ in holes for s in (-1, 1))})
    found: list[Box] = []
    for low, high in zip(cuts, cuts[1:], strict=False):
        middle = (low + high) / 2
        if high - low < 1e-6 or abs(middle) > size[0] / 2:
            continue
        here = sorted(y for x, y in holes if abs(x - middle) < radius)
        start = -size[1] / 2
        for y in [*here, math.inf]:
            end = min(y - radius, size[1] / 2)
            if end - start > 1e-6:
                found.append(
                    box(
                        (high - low, end - start, size[2]),
                        (at[0] + middle, at[1] + (start + end) / 2, at[2]),
                    )
                )
            start = y + radius
    return tuple(found)


def _prism(
    outline: Sequence[tuple[float, float]],
    long: float,
    at: At,
    way: At | None = None,
    bore: float | None = None,
) -> Prism:
    return Prism(
        kind="prism",
        outline=tuple((round(x, 4), round(y, 4)) for x, y in outline),
        unit="mm",
        length=length(long),
        centre=position(at),
        rotation=None if way is None else turn(way),
        bore=None if bore is None else length(bore),
    )


def _hexagon(across: float) -> list[tuple[float, float]]:
    r = across / math.sqrt(3)
    return [(r * math.cos(i * math.pi / 3), r * math.sin(i * math.pi / 3)) for i in range(6)]


def _with_flat(radius: float, flat: float) -> list[tuple[float, float]]:
    """A round outline cut off at y = ``flat``."""
    edge = math.acos(flat / radius)
    span = 2 * math.pi - 2 * edge
    return [
        (radius * math.cos(turned), radius * math.sin(turned))
        for turned in (math.pi / 2 + edge + span * i / 20 for i in range(21))
    ]


def _arduino(_: Sizes) -> tuple[Solid, ...]:
    pins = (box((2.5, 43.2, 2.5), (side * 7.62, 0, -1.25)) for side in (1, -1))
    return (box((17.8, 48.2, 1.6), (0, 0, 0.8)), *pins, box((13, 44, 2.4), (0, 0, 2.8)))


def _balboa(_: Sizes) -> tuple[Solid, ...]:
    return (
        box((69, 64.6, 1.57), (0, 22.3, 0.785)),
        box((29.5, 26, 1.57), (0.75, -23, 0.785)),
        box((66.5, 18.6, 1.57), (1.25, -45.3, 0.785)),
        box((60, 58, 6.1), (0, 20, 4.62)),
        box((55, 14, 6.1), (0, -44, 4.62)),
    )


def _balboa_kit(s: Sizes) -> tuple[Solid, ...]:
    """The kit without wheels: x along its axle, y up when it balances, z out of its board."""
    board = (
        one.model_copy(update={"centre": position(plus(one.centre.value, (0.0, 3.8, 0.0)))})
        for one in _balboa(s)
    )
    sides = (
        solid
        for x in (1, -1)
        for solid in (
            box((10, 47.3, 10), (x * 36, 23.85, -9.7)),
            box((10, 6.8, 14), (x * 36, -44.4, -10)),
            box((12.2, 27.9, 37.4), (x * 37.1, -19.85, -4.3)),
            bar(1.5, 10.3, (x * 48.35, -19.86, -9.68), "x"),
        )
    )
    return (
        box((62, 95.5, 18.8), (0, -0.25, -9.4)),
        box((59.6, 101, 2.2), (0, 4.7, -19.9)),
        *sides,
        *board,
    )


def _camera(_: Sizes) -> tuple[Solid, ...]:
    holes = [(x, y) for x in (-10.5, 10.5) for y in (-9.93, 2.57)]
    return (
        *drilled((25, 23.86, 1.12), holes, 1.1, (0, 0, 0.56)),
        box((10.8, 10.8, 3.1), (0, 2.57, 2.67)),
        bar(4.6, 3.9, (0, 2.57, 6.15)),
        box((20.8, 5.71, 3.2), (0, 9.07, -1.6)),
    )


def _capacitor(s: Sizes) -> tuple[Solid, ...]:
    return (bar(s["radius"], s["length"], (0, 0, s["length"] / 2)),)


def _fuse(s: Sizes) -> tuple[Solid, ...]:
    return (bar(s["radius"], s["length"], along="y"),)


def _foam_pad(s: Sizes) -> tuple[Solid, ...]:
    w = s["width"] / 2
    side = [(-w, -s["tall_inside"]), (w, -s["tall_outside"]), (w, 0.0), (-w, 0.0)]
    return (_prism(side, s["depth"], _ORIGIN, (90.0, 0.0, 0.0)),)


def _lying(s: Sizes) -> tuple[Solid, ...]:
    return (box((s["width"], s["length"], s["height"]), (0, 0, s["height"] / 2)),)


def _fuse_clip(s: Sizes) -> tuple[Solid, ...]:
    w, long, h, t = s["width"], s["length"], s["height"], 0.4
    arms = (box((t, long, h), (side * (w - t) / 2, 0, h / 2)) for side in (1, -1))
    return (box((w, long, t), (0, 0, t / 2)), *arms)


def _gearmotor(_: Sizes) -> tuple[Solid, ...]:
    return (
        bar(12.5, 66.5, (0, 0, -33.25)),
        bar(3.5, 2.5, (0, 0, 1.25)),
        _prism(_with_flat(2, 1.5), 12.5, (0, 0, 6.25)),
        box((6.2, 13, 4), (15.3, 0, -56)),
    )


def _breadboard(_: Sizes) -> tuple[Solid, ...]:
    return (box((50.8, 81.28, 1.6), (0, 0, 0.8)),)


def _header(s: Sizes) -> tuple[Solid, ...]:
    return (box((2.5, s["length"], s["height"]), (0, 0, s["height"] / 2)),)


def _standoff(s: Sizes) -> tuple[Solid, ...]:
    long = s["length"]
    return (_prism(_hexagon(s["across_flats"]), long, (0, 0, long / 2), bore=s["bore"]),)


def _lever_switch(_: Sizes) -> tuple[Solid, ...]:
    return (
        *drilled((20, 10.2, 6.4), [(-4.75, -2.6), (4.75, -2.6)], 1.2, (0, 5.1, 0)),
        box((16.6, 3, 4), (1.7, 11.7, 0)),
        *(box((0.5, 3.9, 3.2), (x, -1.95, 0)) for x in (-8.1, 0.7, 8)),
    )


def _lipo(s: Sizes) -> tuple[Solid, ...]:
    w, long, h = s["width"], s["length"], s["height"]
    return (box((w, long, h)), box((16, 16, 8), (0, long / 2 - 12, h / 2 + 16)))


def _nut(s: Sizes) -> tuple[Solid, ...]:
    return (_prism(_hexagon(s["across_flats"]), s["height"], _ORIGIN, bore=3.0),)


def _micro_gearmotor(_: Sizes) -> tuple[Solid, ...]:
    return (
        box((12, 10, 24.4), (0, 0, -12.2)),
        bar(2, 0.7, (0, 0, 0.35)),
        _prism(_with_flat(1.5, 1), 10, (0, 0, 5)),
        bar(2.5, 0.8, (0, 0, -24.8)),
        bar(0.5, 5, (0, 0, -27.7)),
    )


def _miter_gear(s: Sizes) -> tuple[Solid, ...]:
    bore, outer, hub = s["bore"], s["outer_radius"], s["hub_length"]
    tall = (s["length"] - hub) / _STEPS
    return (
        bar(s["hub_radius"], hub, (0, 0, hub / 2), bore=bore),
        *(
            bar(outer - i * tall, tall, (0, 0, hub + (i + 0.5) * tall), bore=bore)
            for i in range(_STEPS)
        ),
    )


def _mpu6050(_: Sizes) -> tuple[Solid, ...]:
    return (box((17.8, 25.4, 1.6), (0, 0, 0.8)), box((9, 24, 2.9), (1.5, 0, 3.05)))


def _o_ring(s: Sizes) -> tuple[Solid, ...]:
    ring, section = s["ring_radius"], s["section_radius"]
    return (bar(ring + section, 2 * section, bore=2 * (ring - section)),)


def _ph_header(_: Sizes) -> tuple[Solid, ...]:
    return (box((7.9, 6, 4.8), (0, 0, 2.4)), box((5, 0.6, 3.4), (0, 3.2, -1.7)))


def _pins(s: Sizes) -> tuple[Solid, ...]:
    return (box((2.5, s["length"], 2.5), (0, 0, -1.25)),)


def _cylinder(s: Sizes) -> tuple[Solid, ...]:
    tall = s["height"] if "height" in s else s["length"]
    return (bar(s["radius"], tall, (0, 0, tall / 2)),)


def _ring(s: Sizes) -> tuple[Solid, ...]:
    return (bar(s["outer"] / 2, s["height"], bore=s["inner"] if "inner" in s else s["bore"]),)


def _resistor(_: Sizes) -> tuple[Solid, ...]:
    return (bar(1.2, 6.3, (0, 0, 1.2), "x"),)


def _screw(radius: float, head: tuple[float, float] | None) -> Callable[[Sizes], tuple[Solid, ...]]:
    def made(s: Sizes) -> tuple[Solid, ...]:
        shank = bar(radius, s["length"], (0, 0, -s["length"] / 2))
        return (shank,) if head is None else (shank, bar(head[0], head[1], (0, 0, head[1] / 2)))

    return made


def _shaft(s: Sizes) -> tuple[Solid, ...]:
    radius, long, flat = s["radius"], s["length"], s["across_flat"] - s["radius"]
    if flat >= radius:
        return (bar(radius, long, (0, 0, long / 2)),)
    return (_prism(_with_flat(radius, flat), long, (0, 0, long / 2)),)


def _sharp(_: Sizes) -> tuple[Solid, ...]:
    return (
        box((13.5, 29.5, 13), (6.75, 0, 0)),
        *(bar(3.75, 1.5, (0.75, side * 18.5, 0), "x", bore=3.2) for side in (1, -1)),
        box((6.1, 10.1, 5.9), (6.35, 0, -9.45)),
    )


def _slide_switch(_: Sizes) -> tuple[Solid, ...]:
    return (box((15.24, 15.24, 2.42), (0, 0, 1.21)), box((8, 1, 1.4), (0, -8.1, 1.7)))


def _strap(s: Sizes) -> tuple[Solid, ...]:
    w, span, t, drop = s["width"], s["span"], s["thick"], s["drop"]
    sides = (box((1, w, drop), (side * (span - 1) / 2, 0, t - drop / 2)) for side in (1, -1))
    return (box((span, w, t), (0, 0, t / 2)), *sides)


def _driver(_: Sizes) -> tuple[Solid, ...]:
    return (box((15.24, 20.32, 2.82), (0, 0, 1.41)),)


def _xt60(_: Sizes) -> tuple[Solid, ...]:
    return (box((16, 16, 8)),)


def _xt60_plug(_: Sizes) -> tuple[Solid, ...]:
    return (box((16, 16, 8)), box((10.6, 7, 3.4), (0, -11.5, 0)))


SPACES: Mapping[Drawing, Callable[[Sizes], tuple[Solid, ...]]] = {
    "arduino_micro": _arduino,
    "balboa_board": _balboa,
    "balboa_kit": _balboa_kit,
    "camera_module_3": _camera,
    "capacitor": _capacitor,
    "cartridge_fuse": _fuse,
    "foam_pad": _foam_pad,
    "foam_tape": _lying,
    "fuse_clip": _fuse_clip,
    "fuse_holder": _fuse,
    "gearmotor_25d": _gearmotor,
    "half_breadboard": _breadboard,
    "header_socket": _header,
    "hex_standoff": _standoff,
    "lever_switch": _lever_switch,
    "lipo_2s_xt60": _lipo,
    "lock_nut": _nut,
    "micro_gearmotor": _micro_gearmotor,
    "miter_gear_20": _miter_gear,
    "mpu6050_board": _mpu6050,
    "nut": _nut,
    "o_ring": _o_ring,
    "ph_header_3": _ph_header,
    "pigtail_fuse": _fuse,
    "pin_strip": _pins,
    "plain_block": _lying,
    "plain_cylinder": _cylinder,
    "push_on_ring": _ring,
    "resistor": _resistor,
    "round_cell": _cylinder,
    "screw_button": _screw(1.5, (2.85, 1.65)),
    "screw_set": _screw(1.5, None),
    "screw_socket": _screw(1.5, (2.75, 3.0)),
    "screw_socket_m2": _screw(1.0, (1.9, 2.0)),
    "shaft_collar": _ring,
    "shaft_with_flat": _shaft,
    "sharp_ir_sensor": _sharp,
    "slide_switch_board": _slide_switch,
    "strap": _strap,
    "tb6612_carrier": _driver,
    "washer": _ring,
    "xt60_plug": _xt60_plug,
    "xt60_socket": _xt60,
}


def space_of(name: Drawing, sizes: Sizes) -> tuple[Solid, ...]:
    """The space the drawing ``name`` takes at ``sizes``."""
    return SPACES[name](sizes)
