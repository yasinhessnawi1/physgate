"""The wiring of a balancing robot, read from its electrical design's own netlist.

The netlist is KiCad's export of the drawn schematic. What the simulator is told about which
pin does what comes from it and from the colours of the motor's leads, never from the
firmware: where the firmware's pins differ from the drawing, the simulated robot misbehaves as
the built one would.

What is read: the microcontroller board's pins by their names on its header, the motor driver's
inputs and outputs, the inertial sensor's bus, each encoder's two channels by the colour of its
leads (yellow is A, white is B: Pololu's table for its 25D and 20D encoder gearmotors), which
way round each motor's red and black leads are, and the divider that measures the pack. Supply
pins, fuses and switches are not checked here.

It imports nothing of the harness.
"""

from __future__ import annotations

import os
import re
import sys
from typing import Any

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from quantities import RobotError, read_text  # noqa: E402 - the line above finds it

#: The Arduino Micro's header names and the ATmega32U4 pin behind each (Arduino's
#: variants/leonardo/pins_arduino.h, which the Micro's includes).
HEADER = {
    "D0": "PD2", "D1": "PD3", "D2": "PD1", "D3": "PD0", "D4": "PD4", "D5": "PC6", "D6": "PD7",
    "D7": "PE6", "D8": "PB4", "D9": "PB5", "D10": "PB6", "D11": "PB7", "D12": "PD6", "D13": "PC7",
    "D14": "PB3", "D15": "PB1", "D16": "PB2", "D17": "PB0", "D18": "PF7", "D19": "PF6",
    "D20": "PF5", "D21": "PF4", "D22": "PF1", "D23": "PF0",
    "A0": "PF7", "A1": "PF6", "A2": "PF5", "A3": "PF4", "A4": "PF1", "A5": "PF0",
    "RX": "PD2", "TX": "PD3", "SDA": "PD1", "SCL": "PD0",
    "MISO": "PB3", "SCK": "PB1", "MOSI": "PB2", "SS": "PB0", "RXLED": "PB0",
}  # fmt: skip
ANALOG = {"PF0", "PF1", "PF4", "PF5", "PF6", "PF7"}
_PORT = re.compile(r"P[B-F][0-7]")
_COLOURS = {"red", "black", "yellow", "white"}
_DEPTH = 64
_OHMS = re.compile(r"(\d+(?:\.\d+)?)\s*([kKM]?)(?:\s*(?:ohm|R|Ω))?(?:\s.*)?")


def _parse(text: str) -> list[Any]:
    """A KiCad s-expression as nested lists of strings."""
    top: list[Any] = []
    stack = [top]
    at = 0
    token = re.compile(r'\s*(?:(\()|(\))|"((?:[^"\\]|\\.)*)"|([^\s()"]+))')
    end = len(text.rstrip())
    while at < end:
        found = token.match(text, at)
        if found is None:
            raise RobotError("the netlist is not a KiCad netlist")
        at = found.end()
        if found.group(1):
            inner: list[Any] = []
            stack[-1].append(inner)
            stack.append(inner)
            if len(stack) > _DEPTH:
                raise RobotError("the netlist is nested too deep")
        elif found.group(2):
            if len(stack) == 1:
                raise RobotError("the netlist closes more than it opens")
            stack.pop()
        elif found.group(3) is not None:
            stack[-1].append(re.sub(r"\\(.)", r"\1", found.group(3)))
        else:
            stack[-1].append(found.group(4))
    if len(stack) != 1 or len(top) != 1 or not top[0] or top[0][0] != "export":
        raise RobotError("the netlist is not a KiCad netlist")
    return list(top[0])


def _all(node: list[Any], name: str) -> list[list[Any]]:
    return [inner for inner in node if isinstance(inner, list) and inner and inner[0] == name]


def _one(node: list[Any], name: str) -> str | None:
    found = _all(node, name)
    return str(found[0][1]) if found and len(found[0]) > 1 else None


class Netlist:
    """The parts of one drawing and the nets between their pins."""

    def __init__(self, text: str) -> None:
        """Read the netlist in ``text``."""
        root = _parse(text)
        self.values: dict[str, str] = {}
        for group in _all(root, "components"):
            for part in _all(group, "comp"):
                ref = _one(part, "ref")
                if ref is None or ref in self.values:
                    raise RobotError(f"the netlist names the part {ref} twice or not at all")
                self.values[ref] = _one(part, "value") or ""
        #: Each net's pins: (part, pin number, pin function).
        self.nets: dict[str, list[tuple[str, str, str]]] = {}
        for group in _all(root, "nets"):
            for net in _all(group, "net"):
                name = _one(net, "name") or ""
                if name in self.nets:
                    raise RobotError(f"the netlist names the net {name} twice")
                self.nets[name] = [
                    (_one(n, "ref") or "", _one(n, "pin") or "", _one(n, "pinfunction") or "")
                    for n in _all(net, "node")
                ]
        if not self.values or not self.nets:
            raise RobotError("the netlist holds no parts or no nets")

    def part(self, text: str) -> str:
        """The one part whose value holds ``text``."""
        found = [ref for ref, value in self.values.items() if text.lower() in value.lower()]
        if len(found) != 1:
            raise RobotError(f"the netlist holds {len(found)} parts called {text}, not one")
        return found[0]

    def pins(self, ref: str) -> list[tuple[str, str, set[str]]]:
        """A part's pins: number, net, and the words its function's name is made of."""
        found = []
        for net, nodes in self.nets.items():
            for part, pin, function in nodes:
                if part == ref:
                    found.append((pin, net, _words(function) | {pin}))
        return found

    def net_of(self, ref: str, word: str) -> str | None:
        """The net on the part's pin called ``word``; None where it is on no net."""
        found = {net for _, net, words in self.pins(ref) if word in words}
        if len(found) > 1:
            raise RobotError(f"{ref} has more than one pin called {word}")
        return found.pop() if found else None


def _words(function: str) -> set[str]:
    return {word for word in re.split(r"[^A-Za-z0-9+.]+", function) if word}


def _board(netlist: Netlist, ref: str) -> tuple[dict[str, str], set[str], set[str]]:
    """The chip pin on each net of the board, and the nets of its supply and ground pins."""
    pins: dict[str, str] = {}
    high: set[str] = set()
    ground: set[str] = set()
    for pin, net, words in netlist.pins(ref):
        named = {HEADER[word] for word in words if word in HEADER}
        ports = {word for word in words if _PORT.fullmatch(word)}
        if len(named | ports) > 1:
            both = ", ".join(sorted(named | ports))
            raise RobotError(f"the netlist's names of {ref} pin {pin} disagree: {both}")
        if named or ports:
            port = (named | ports).pop()
            if net in pins:
                raise RobotError(f"the net {net} joins two pins of {ref}")
            pins[net] = port
        elif words & {"+5V", "5V", "+3V3", "3V3"}:
            high.add(net)
        elif "GND" in words:
            ground.add(net)
    if not pins:
        raise RobotError(f"the netlist gives no pin of {ref} a name on the board's header")
    return pins, high, ground


def _ohms(value: str) -> float:
    found = _OHMS.fullmatch(value.strip())
    if found is None:
        raise RobotError(f"the resistor value {value!r} is not one this reads")
    size = float(found.group(1)) * {"": 1.0, "k": 1e3, "K": 1e3, "M": 1e6}[found.group(2)]
    if size <= 0:
        raise RobotError(f"the resistor value {value!r} is not one this reads")
    return size


def _divider(netlist: Netlist, net: str, ground: set[str], top: str) -> float | None:
    """The share of the voltage on ``top`` that a two-resistor divider puts on ``net``."""
    ends: dict[str, float] = {}
    for ref, _, _ in netlist.nets[net]:
        if not re.fullmatch(r"R\d+", ref):
            continue
        for other in {name for _, name, _ in netlist.pins(ref)} - {net}:
            where = "ground" if other in ground else other
            if where in ends:
                raise RobotError(f"two resistors join {net} and {where}")
            ends[where] = _ohms(netlist.values[ref])
    if set(ends) != {"ground", top}:
        return None
    return ends["ground"] / (ends["ground"] + ends[top])


def read_wiring(path: str, motors: dict[str, str]) -> dict[str, Any]:
    """What the netlist at ``path`` says of the robot's signals.

    Args:
        path: KiCad's netlist of the drawing.
        motors: Which side each gearmotor of the drawing is on: ``{"M1": "left", ...}``.

    Returns:
        ``setup``: the wiring part of the simulator's setup; ``polarity``: by side, 1 where the
        driver's O1 output is on the motor's red lead and -1 where it is on the black;
        ``channel``: by side, the driver's channel; ``pack_share``: the share of the pack's
        voltage on its analog pin, or None where no divider measures it; ``analog_nets``: the
        analog pins the drawing uses, by net.
    """
    if sorted(motors.values()) != ["left", "right"]:
        raise RobotError("the motors are not one on the left and one on the right")
    netlist = Netlist(read_text(path, "netlist"))
    for ref in motors:
        if ref not in netlist.values:
            raise RobotError(f"the netlist holds no motor {ref}")
    board, driver, imu = (netlist.part(n) for n in ("Arduino Micro", "TB6612FNG", "MPU-6050"))
    pins, high, ground = _board(netlist, board)

    def to(net: str | None) -> str | None:
        return None if net is None else pins.get(net)

    def driver_input(word: str) -> str | None:
        net = netlist.net_of(driver, word)
        if net in high:
            return "high"
        if net in ground:
            return "low"
        return to(net)

    if netlist.net_of(imu, "AD0") in high:
        raise RobotError("the inertial sensor's AD0 is high: only its address 0x68 is modelled")

    leads: dict[str, dict[str, str]] = {}
    for ref, side in motors.items():
        found: dict[str, str] = {}
        for pin, net, words in netlist.pins(ref):
            colours = {word.lower() for word in words} & _COLOURS
            if len(colours) > 1:
                raise RobotError(f"{ref} pin {pin} has two lead colours")
            for colour in colours:
                if colour in found:
                    raise RobotError(f"{ref} has two {colour} leads")
                letter = {"yellow": "B", "white": "A"}.get(colour)
                if letter in words:
                    raise RobotError(f"{ref} calls its {colour} lead {letter}")
                found[colour] = net
        if set(found) != _COLOURS:
            missing = ", ".join(sorted(_COLOURS - set(found)))
            raise RobotError(f"{ref} has no {missing} lead in the netlist")
        leads[side] = found

    polarity: dict[str, int] = {}
    channel: dict[str, str] = {}
    for name in ("a", "b"):
        first, second = (netlist.net_of(driver, f"{name.upper()}O{n}") for n in (1, 2))
        for side, found in leads.items():
            if (first, second) == (found["red"], found["black"]):
                polarity[side], channel[side] = 1, name
            elif (first, second) == (found["black"], found["red"]):
                polarity[side], channel[side] = -1, name
    if set(channel) != {"left", "right"}:
        raise RobotError("the driver's two channels do not each drive one motor's two leads")

    supply = netlist.net_of(driver, "VMOT") or netlist.net_of(driver, "VM")
    if supply is None:
        raise RobotError("the netlist gives the driver no motor supply")
    share = None
    analog: dict[str, str] = {}
    for net, port in sorted(pins.items()):
        alone = all(ref == board for ref, _, _ in netlist.nets[net])
        if port not in ANALOG or alone or port == driver_input("STBY"):
            continue
        measured = _divider(netlist, net, ground, supply)
        if measured is None:
            analog[net] = port
        elif share is not None:
            raise RobotError("two dividers measure the pack")
        else:
            share, analog["pack"] = measured, port
    setup = {
        "imu": {
            "device": "mpu6050",
            "scl": to(netlist.net_of(imu, "SCL")),
            "sda": to(netlist.net_of(imu, "SDA")),
        },
        "driver": {
            "device": "tb6612fng",
            "stby": driver_input("STBY"),
            "channels": {
                name: {
                    "in1": driver_input(f"{name.upper()}IN1"),
                    "in2": driver_input(f"{name.upper()}IN2"),
                    "pwm": driver_input(f"PWM{name.upper()}"),
                }
                for name in ("a", "b")
            },
        },
        "encoders": {
            side: {"a": to(leads[side]["yellow"]), "b": to(leads[side]["white"])}
            for side in ("left", "right")
        },
    }
    return {
        "setup": setup,
        "polarity": polarity,
        "channel": channel,
        "pack_share": share,
        "analog_nets": analog,
    }
