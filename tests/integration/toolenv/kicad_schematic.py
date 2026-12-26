"""A schematic written by hand from KiCad's pinned symbols: a resistor across a two-pin connector.

Shared by the rows that run the circuit helper on the provisioned KiCad root and by the circuit
slice's driver. Each symbol is read from the release's own library as a schematic embeds it, and
each part is placed with its pins' ends joined by labels, so the rules check finds nothing; with
``open_pins`` the second pins are left unjoined and it finds two.
"""

from __future__ import annotations

import re
import sys
import uuid
from pathlib import Path

#: Where the release keeps its shared files: the Linux image's tree, or the macOS application's.
SHARE = (
    "app/share/kicad"
    if sys.platform.startswith("linux")
    else "app/KiCad.app/Contents/SharedSupport"
)


def _expression(text: str, start: int) -> str:
    """The balanced expression that opens at ``start``, strings read as KiCad writes them."""
    depth, index, quoted = 0, start, False
    while True:
        char = text[index]
        if quoted:
            if char == "\\":
                index += 1
            elif char == '"':
                quoted = False
        elif char == '"':
            quoted = True
        elif char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
            if depth == 0:
                return text[start : index + 1]
        index += 1


def _symbol(kicad: Path, library: str, name: str) -> tuple[str, dict[str, tuple[float, float]]]:
    """A pinned symbol as a schematic embeds it, and where each of its pins ends.

    The Linux release keeps each library as a folder of one file per symbol; the macOS release
    keeps it as one file that holds every symbol of the library.
    """
    symbols = kicad / SHARE / "symbols"
    one = symbols / f"{library}.kicad_symdir" / f"{name}.kicad_sym"
    text = (one if one.is_file() else symbols / f"{library}.kicad_sym").read_text(encoding="utf-8")
    body = _expression(text, text.index(f'(symbol "{name}"'))
    pins = {
        found.group(4): (float(found.group(1)), float(found.group(2)))
        for found in re.finditer(
            r'\(pin \w+ \w+\s*\(at ([-\d.]+) ([-\d.]+) (\d+)\).*?\(number "([^"]+)"', body, re.S
        )
    }
    return body.replace(f'(symbol "{name}"', f'(symbol "{library}:{name}"', 1), pins


def _uid(number: int) -> str:
    return str(uuid.UUID(int=number))


ROOT_SHEET = _uid(1)
SCHEMATIC_VERSION = "20250114"


def _placed(lib_id: str, ref: str, value: str, footprint: str, at: tuple[float, float], n: int,
            pins: dict[str, tuple[float, float]]) -> str:  # fmt: skip
    x, y = at

    def field(key: str, text: str, dy: float, hide: str = "") -> str:
        return (
            f'\n    (property "{key}" "{text}" (at {x + 2.54} {y + dy} 0) '
            f"(effects (font (size 1.27 1.27)) (justify left){hide}))"
        )

    pin_lines = "".join(
        f'\n    (pin "{pin}" (uuid "{_uid(n * 100 + k)}"))' for k, pin in enumerate(sorted(pins), 1)
    )
    return (
        f'  (symbol (lib_id "{lib_id}") (at {x} {y} 0) (unit 1) (exclude_from_sim no) '
        f"(in_bom yes) (on_board yes) (dnp no)\n"
        f'    (uuid "{_uid(n)}")'
        + field("Reference", ref, -1.27)
        + field("Value", value, 1.27)
        + field("Footprint", footprint, 0, " (hide yes)")
        + field("Datasheet", "~", 0, " (hide yes)")
        + field("Description", "", 0, " (hide yes)")
        + pin_lines
        + f'\n    (instances (project "board" (path "/{ROOT_SHEET}" (reference "{ref}") '
        "(unit 1)))))\n"
    )


def _label(name: str, at: tuple[float, float], n: int) -> str:
    return (
        f'  (label "{name}" (at {at[0]} {at[1]} 0) (effects (font (size 1.27 1.27)) '
        f'(justify left bottom)) (uuid "{_uid(n)}"))\n'
    )


def hand_written(kicad: Path, *, open_pins: bool) -> str:
    """A resistor across a two-pin connector; with ``open_pins``, its second pins left unjoined."""
    resistor, resistor_pins = _symbol(kicad, "Device", "R")
    connector, connector_pins = _symbol(kicad, "Connector_Generic", "Conn_01x02")
    r_at, j_at = (101.6, 101.6), (76.2, 101.6)
    r_end = {k: (r_at[0] + v[0], r_at[1] - v[1]) for k, v in resistor_pins.items()}
    j_end = {k: (j_at[0] + v[0], j_at[1] - v[1]) for k, v in connector_pins.items()}
    labels = _label("A", j_end["1"], 900) + _label("A", r_end["1"], 901)
    if not open_pins:
        labels += _label("B", j_end["2"], 902) + _label("B", r_end["2"], 903)
    return (
        f'(kicad_sch\n  (version {SCHEMATIC_VERSION})\n  (generator "physgate_fixture")\n'
        f'  (generator_version "1")\n  (uuid "{ROOT_SHEET}")\n  (paper "A4")\n'
        f"  (lib_symbols\n{resistor}\n{connector}\n  )\n"
        + labels
        + _placed(
            "Device:R", "R1", "10k", "Resistor_SMD:R_0603_1608Metric", r_at, 10, resistor_pins
        )  # fmt: skip
        + _placed(
            "Connector_Generic:Conn_01x02",
            "J1",
            "Conn_01x02",
            "Connector_PinHeader_2.54mm:PinHeader_1x02_P2.54mm_Vertical",
            j_at,
            20,
            connector_pins,
        )
        + '  (sheet_instances (path "/" (page "1")))\n)\n'
    )


def with_a_part_not_fitted(kicad: Path) -> str:
    """The sound circuit, and a second resistor of R1's value and footprint marked not fitted."""
    _, pins = _symbol(kicad, "Device", "R")
    footprint = "Resistor_SMD:R_0603_1608Metric"
    spare = _placed("Device:R", "R2", "10k", footprint, (101.6, 127.0), 30, pins)
    ends = "  (sheet_instances"
    return hand_written(kicad, open_pins=False).replace(
        ends, spare.replace("(dnp no)", "(dnp yes)") + ends
    )
