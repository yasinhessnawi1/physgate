"""A small made-up run for the guide writer's tests: its files as bytes, and its event log.

A lamp stand: a battery, a fuse, a switch and a capacitor wired to a lamp board, two made pieces
with their files, and find records in both places a run keeps them. Every part number is made up.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from typing import Any

from pydantic import BaseModel

from physgate.build.guide.writer.work import Work, held
from physgate.orchestrator.find import NOT_A_QUOTE

COMMIT = "c" * 40
NETLIST = "modules/electrical/exports/lamp.net"
STEP = b"ISO-10303-21;\nHEADER;\nENDSEC;\nEND-ISO-10303-21;\n"


def only[T: BaseModel](kind: type[T], **given: Any) -> T:  # noqa: ANN401
    """A record with nothing in it but what a test is about."""
    return kind.model_construct(**given)


def comp(ref: str, value: str, symbol: str, number: str | None = None) -> str:
    library, part = symbol.split(":")
    fields = "" if number is None else f'(fields (field (name "MPN") "{number}"))'
    return (
        f'    (comp (ref "{ref}") (value "{value}")\n'
        f'      {fields}\n      (libsource (lib "{library}") (part "{part}")))\n'
    )


def net(name: str, *pins: tuple[str, str, str | None, str]) -> str:
    said = "".join(
        f'\n      (node (ref "{ref}") (pin "{pin}")'
        + ("" if label is None else f' (pinfunction "{label}")')
        + f' (pintype "{kind}"))'
        for ref, pin, label, kind in pins
    )
    return f'    (net (code "1") (name "{name}"){said})\n'


LAMP = (
    '(export (version "E")\n  (components\n'
    + comp("BT1", "pack", "Device:Battery", "PACK-7V4")
    + comp("F1", "2 A", "Device:Fuse", "Maker FUSE-2A (fast)")
    + comp("C1", "100 uF", "Device:C_Polarized", "CAP-100")
    + comp("U1", "lamp board", "lamp:Board", "LAMP-1")
    + comp("R1", "10k", "Device:R")
    + "  )\n  (nets\n"
    + net("/PACK", ("BT1", "1", "+", "passive"), ("F1", "1", None, "passive"))
    + net(
        "+5V",
        ("F1", "2", None, "passive"),
        ("C1", "1", None, "passive"),
        ("U1", "1", "VIN_1", "power_in"),
    )
    + net(
        "GND",
        ("BT1", "2", "-", "passive"),
        ("C1", "2", None, "passive"),
        ("U1", "2", "GND_BLACK_2", "power_in"),
    )
    + net("unconnected-(U1-Pad3)", ("U1", "3", "SPARE_3", "input+no_connect"))
    + "  ))\n"
)


def offer(number: str, part: str, **changed: Any) -> dict[str, Any]:  # noqa: ANN401
    return {
        "part": part,
        "part_number": number,
        "maker": "Example Works",
        "ratings": rated(mass=(1, "g")),
        "price": {"value": 2.5, "currency": "EUR"},
        "availability": "in_stock",
        "lead_time": {"value": 3, "unit": "d"},
        "source": "parts.example/item/1 (read by the session)",
        "read_on": "2026-01-05",
        **changed,
    }


def record(node: str, *candidates: dict[str, Any]) -> bytes:
    return json.dumps(
        {"node": node, "basis": NOT_A_QUOTE, "candidates": list(candidates)}, indent=1
    ).encode()


def rated(**ratings: tuple[float, str]) -> dict[str, Any]:
    return {name: {"value": value, "unit": unit} for name, (value, unit) in ratings.items()}


def shape(name: str) -> str:
    return "sha256:" + hashlib.sha256(name.encode()).hexdigest()


def geometry(name: str, step: bytes = STEP, **changed: Any) -> bytes:  # noqa: ANN401
    return json.dumps(
        {
            "kind": "geometry",
            "part": name,
            "geometry_hash": shape(name),
            "exports": [
                {
                    "file": f"exports/{name}.step",
                    "sha256": hashlib.sha256(step).hexdigest(),
                    "size": len(step),
                }
            ],
            **changed,
        },
        indent=1,
    ).encode()


def files() -> dict[str, bytes]:
    """The run's committed files."""
    return {
        NETLIST: LAMP.encode(),
        ".physgate/find/electrical.pack.json": record(
            "electrical.pack",
            offer(
                "PACK-7V4",
                "Two-cell LiPo pack, 7.4 V",
                ratings=rated(
                    nominal_voltage=(7.4, "V"),
                    capacity=(1000, "mA*h"),
                    max_discharge_current=(20, "A"),
                ),
            ),
            offer("PACK-ALT", "Two-cell LiPo pack, other make"),
        ),
        ".physgate/find/electrical.fuse.json": record(
            "electrical.fuse",
            offer(
                "FUSE-2A",
                "Fuse 2 A glass",
                ratings=rated(rated_current=(2, "A"), breaking_capacity_dc=(100, "A")),
            ),
            offer("CLIP-1", "Fuse clip for 5 mm fuses"),
        ),
        ".physgate/find/electrical.cap.json": record(
            "electrical.cap", offer("CAP-100", "Aluminium electrolytic 100 uF")
        ),
        "modules/mechanical/find/mechanical.screw.json": record(
            "mechanical.screw",
            offer("SCREW-M3", "Cap screw M3 x 8", ratings=rated(quantity_needed=(4, "1"))),
        ),
        "modules/mechanical/find/mechanical.foot.json": record(
            "mechanical.foot", offer("PLA-1", "PLA filament for the foot")
        ),
        "modules/mechanical/find/mechanical.stand.json": record(
            "mechanical.stand",
            offer("stand.step", "Stand, laser cut and bent"),
            offer("SHEET-1.5", "6061 aluminium sheet 1.5 mm"),
        ),
        "modules/mechanical/foot.result.json": geometry("foot"),
        "modules/mechanical/stand.result.json": geometry("stand"),
        "modules/mechanical/pair.result.json": b'{"kind": "pair", "parts": ["foot", "stand"]}',
        "modules/mechanical/exports/foot.step": STEP,
        "modules/mechanical/exports/stand.step": STEP,
        "modules/mechanical/where.tsv": (
            f"item\tshape\tposition_mm\nfoot_a\t{shape('foot')}\t[0, 0, 0]\n"
            f"foot_b\t{shape('foot')}\t[10, 0, 0]\nstand\t{shape('stand')}\t[0, 0, 4]\n"
            f"whole\t{shape('whole')}\t[0, 0, 0]\n"
        ).encode(),
    }


def work(changed: dict[str, bytes | None] | None = None, *, without: Sequence[str] = ()) -> Work:
    """The run's work with ``changed`` files in place of its own."""
    all_files: dict[str, bytes | None] = {**files(), **(changed or {})}
    return held(COMMIT, {k: v for k, v in all_files.items() if v is not None and k not in without})
