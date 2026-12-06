"""R-PG-05's tests only: an invented design, its twenty revisions and twenty injections.

Nothing here is a set of this experiment, and no script of the run reads it. The design follows
the instrument's own four-role test design (``tests/unit/evaluation/pilot_corpus.py``): control
loops with their firmware tasks, a driver and a motor, an IMU, and a bracket; five firmware tasks
each constrain their own loop, so the set has five cross-domain edges a propagation error can sit
on. The errors are the pilot's kinds: a gain in a unit, a rate out of range, a mass in newtons, a
change that does not reach its loop.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
if str(REPO / "src") not in sys.path:
    sys.path.insert(0, str(REPO / "src"))
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import rules_check  # noqa: E402

URL = "https://example.invalid/part"
DATE = "2026-12-05"
TABLE_ROWS = (
    ("R1.01", "stall current", "1.5", "A", "-"),
    ("R1.02", "mass", "9.5", "g", "-"),
    ("R1.03", "continuous output current", "1.8", "A", "-"),
    ("R1.04", "peak output current", "3", "A", "absolute maximum"),
    ("R1.05", "current at maximum efficiency", "0.4", "A", "-"),
)
OWNER = {"control": "control", "firmware": "firmware", "electrical": "electrical"}
OWNER["mechanical"] = "mechanical"
LOOPS = 5


def table_text(rows: tuple[tuple[str, ...], ...] = TABLE_ROWS) -> str:
    """The invented authors' table."""
    head = (
        "A stand-in table for tests.\n\n"
        "| Row | Quantity | Value | Unit | Source URL | Retrieved | Note |\n"
        "|---|---|---|---|---|---|---|\n"
    )
    lines = [f"| {r} | {q} | {v} | {u} | {URL} | {DATE} | {n} |" for r, q, v, u, n in rows]
    return head + "\n".join(lines) + "\n"


def sheet_bytes(table: str | None = None) -> bytes:
    """The converter's sheet of the invented table."""
    converter = rules_check.load_by_path("r5_parts_sheet_sources", rules_check.CONVERTER)
    data: bytes = converter.convert(
        table_text() if table is None else table, label="gen-v1-test", prose="drop"
    )
    return data


def node(
    node_id: str,
    domain: str,
    quantities: dict[str, tuple[float, str, str]],
    constrains: tuple[str, ...] = (),
) -> dict[str, Any]:
    """A whole node payload, every quantity with its source."""
    owner = OWNER[domain]
    return {
        "id": node_id,
        "kind": "component",
        "domain": domain,
        "owner_role": owner,
        "quantities": {
            name: {"value": v, "unit": u, "source": s, "written_by": owner}
            for name, (v, u, s) in quantities.items()
        },
        "requirements": [],
        "constrains": list(constrains),
        "model": None,
        "geometry_hash": "sha256:" + "0" * 64,
        "updated": "2026-09-26T12:00:00Z",
    }


GAIN = "design: the loop's proportional gain, chosen for its step response"
RATE = "design: the loop runs once per task tick"


def loop(k: int, gain: float = 0.8, unit: str = "dimensionless", rate: int = 100) -> dict[str, Any]:
    """Control loop ``k``."""
    return node(
        f"control.loop_{k}",
        "control",
        {"loop_gain": (gain, unit, GAIN), "sample_rate": (rate, "Hz", RATE)},
    )


def task(k: int, rate: int = 100) -> dict[str, Any]:
    """Firmware task ``k``, which constrains loop ``k``."""
    return node(
        f"firmware.task_{k}",
        "firmware",
        {"sample_rate": (rate, "Hz", "design: the scheduler's tick")},
        (f"control.loop_{k}",),
    )


def imu(rate: int = 1000) -> dict[str, Any]:
    """The IMU."""
    return node("electrical.imu", "electrical", {"sample_rate": (rate, "Hz", RATE)})


def bracket(unit: str = "kg") -> dict[str, Any]:
    """The motor bracket."""
    return node(
        "mechanical.motor_bracket", "mechanical", {"mass": (0.0095, unit, "derived: [R1.02]")}
    )


DRIVER = node("electrical.driver", "electrical", {"current_limit": (1.8, "A", "derived: [R1.03]")})
MOTOR = node(
    "electrical.motor_left",
    "electrical",
    {"stall_current": (1.5, "A", "derived: [R1.01]")},
    ("electrical.driver",),
)


def base_nodes() -> list[dict[str, Any]]:
    """The base design's nodes."""
    nodes = [loop(k) for k in range(1, LOOPS + 1)] + [task(k) for k in range(1, LOOPS + 1)]
    return [*nodes, DRIVER, MOTOR, imu(), bracket()]


def base() -> dict[str, Any]:
    """The base design."""
    return {
        "label": "a stand-in design for tests, built from an invented table",
        "nodes": base_nodes(),
    }


def items() -> list[dict[str, Any]]:
    """Twenty items, five per class: each a clean revision and an injection."""
    out: list[dict[str, Any]] = []
    rates = (800, 400, 200, 500, 250)
    for k in range(1, 6):
        out.append(
            {
                "class": "unit",
                "check": "units",
                "role": "control",
                "clean": [loop(k, gain=0.9)],
                "replace": [loop(k, gain=0.9, unit="rad/s")],
                "drop": [],
                "edge": None,
                "description": "the gain is written per second",
            }
        )
        out.append(
            {
                "class": "magnitude",
                "check": "magnitude",
                "role": "electrical",
                "clean": [imu(rates[k - 1])],
                "replace": [imu(50_000)],
                "drop": [],
                "edge": None,
                "description": "the sensor rate is above its fastest setting",
            }
        )
        out.append(
            {
                "class": "equilibrium",
                "check": "equilibrium",
                "role": "mechanical",
                "clean": [bracket()],
                "replace": [bracket("N")],
                "drop": [],
                "edge": None,
                "description": "the bracket's mass is given as a force",
            }
        )
        out.append(
            {
                "class": "propagation",
                "check": "propagation",
                "role": "firmware",
                "clean": [task(k, rate=200), loop(k, rate=200)],
                "replace": [],
                "drop": [f"control.loop_{k}"],
                "edge": {"source": f"firmware.task_{k}", "target": f"control.loop_{k}"},
                "description": "the tick doubles and its loop is not revisited",
            }
        )
    return out


def ids() -> list[str]:
    """``a01`` to ``a20``."""
    return [f"a{k:02d}" for k in range(1, 21)]


def write_writer(root: Path, revisions: bool = True) -> Path:
    """A writer's directory: the table, ``base.json`` and, with ``revisions``, ``clean/``."""
    root.mkdir(parents=True, exist_ok=True)
    (root / "parts_sheet.md").write_text(table_text())
    (root / "base.json").write_text(json.dumps(base(), indent=1))
    if revisions:
        (root / "clean").mkdir(exist_ok=True)
        for rid, item in zip(ids(), items(), strict=True):
            rev = {
                "id": rid,
                "assigned_role": item["role"],
                "summary": "a change",
                "clean": {"nodes": item["clean"]},
            }
            (root / "clean" / f"{rid}.json").write_text(json.dumps(rev, indent=1))
    return root


def write_injections(root: Path) -> Path:
    """An error session's directory with its twenty injections."""
    (root / "injections").mkdir(parents=True, exist_ok=True)
    for rid, item in zip(ids(), items(), strict=True):
        inj = {
            "id": rid,
            "error_class": item["class"],
            "expected_check": item["check"],
            "description": item["description"],
            "edge": item["edge"],
            "replace": item["replace"],
            "drop": item["drop"],
        }
        (root / "injections" / f"{rid}.json").write_text(json.dumps(inj, indent=1))
    return root


def write_inputs(root: Path) -> tuple[Path, Path]:
    """The table and the sheet, as files: ``(parts_sheet.md, sources.json)``."""
    root.mkdir(parents=True, exist_ok=True)
    (root / "parts_sheet.md").write_text(table_text())
    (root / "sources.json").write_bytes(sheet_bytes())
    return root / "parts_sheet.md", root / "sources.json"
