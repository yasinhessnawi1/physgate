"""Small assemblies checked on the tool environment's interpreter, all in one run of the kernel.

A case is a record whose exact pieces are plates and blocks built by :data:`DRIVER`: ``solids``
gives each file's size, its centre and its round holes. The driver writes the STEP files, puts each
one's geometry hash into the record and checks the run, as a role's own folder would be checked.
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from typing import Any

from assembly_records import HASH, HELPERS

DRIVER = r"""
import hashlib, json, math, os, sys, time
sys.path.insert(0, sys.argv[1])
work = sys.argv[2]
import assembly_fit, assembly_solids, geometry
from build123d import Box, Cylinder, Pos, Rot, Sphere, export_step
from result_file import HelperRefusedError


def toothed(gear, length):
    # A plain gear of ISO 53's proportions, its tooth tips flat unless they are turned round.
    module, teeth = gear["module"], gear["teeth"]
    root = module * (teeth / 2 - gear.get("root", 1.25))
    tips = module * (teeth / 2 + gear.get("tip", 1.0))
    shape = Cylinder(root, length)
    for index in range(teeth):
        turn = Rot(0, 0, 360 * index / teeth + gear.get("phase", 0))
        wide = math.pi * module * gear.get("wide", 0.5)
        box = Box(tips - root + 0.4, wide, length)
        shape += turn * Pos((tips + root) / 2 - 0.2, 0, 0) * box
        if "wide_tip" in gear:
            # The outer half of the tooth alone is drawn wider.
            box = Box(module / 2, math.pi * module * gear["wide_tip"], length)
            shape += turn * Pos(tips - module / 4, 0, 0) * box
    return shape & Cylinder(tips, length) if gear.get("round") else shape


def built(solid):
    if "gear" in solid:
        shape = toothed(solid["gear"], solid["length"])
    elif "ball" in solid:
        shape = Sphere(solid["ball"] / 2)
    elif "diameter" in solid:
        shape = Cylinder(solid["diameter"] / 2, solid["length"])
    else:
        shape = Box(*solid["size"])
    shape = Pos(*solid.get("at", (0, 0, 0))) * Rot(*solid.get("lies", (0, 0, 0))) * shape
    for hole in solid.get("holes", ()):
        tool = Cylinder(hole["diameter"] / 2, hole["length"])
        shape -= Pos(*hole["at"]) * Rot(*hole.get("turn", (0, 0, 0))) * tool
    for cut in solid.get("cuts", ()):
        shape -= built(cut)
    for more in solid.get("plus", ()):
        shape += built(more)
    return shape


def failing(a, b):
    raise assembly_solids.KernelRefusedError("the kernel gave up")


told, seeing, measuring = {}, assembly_solids.common, assembly_solids.distance
cutting = assembly_solids.less
for name, case in json.load(open(os.path.join(work, "cases.json"))).items():
    root = os.path.join(work, name)
    os.makedirs(os.path.join(root, "exports"))
    os.makedirs(os.path.join(root, "modules", "integration"))
    hashes = {}
    for file, solid in case["solids"].items():
        shape = built(solid)
        export_step(shape, os.path.join(root, "exports", file + ".step"))
        try:
            hashes["exports/" + file + ".step"] = geometry.geometry_hash(shape)
        except HelperRefusedError:
            pass
    for link, target in case.get("links", {}).items():
        # A file of the run that is a link to one outside it, which is there and whole.
        outside = os.path.join(work, name + "_outside.step")
        export_step(built(case["solids"][target]), outside)
        os.symlink(outside, os.path.join(root, "exports", link + ".step"))
    for file, text in case.get("files", {}).items():
        with open(os.path.join(root, file), "w") as handle:
            handle.write(text)
    for piece in case["record"]["pieces"]:
        shape = piece["shape"]
        if shape.get("geometry_hash") == sys.argv[3] and shape["file"] in hashes:
            shape["geometry_hash"] = hashes[shape["file"]]
        if shape.get("sha256") == "0" * 64:
            with open(os.path.join(root, shape["file"]), "rb") as handle:
                shape["sha256"] = hashlib.sha256(handle.read()).hexdigest()
    with open(os.path.join(root, "modules", "integration", "assembly.json"), "w") as handle:
        json.dump(case["record"], handle)
    listed = case.get("parts_list")
    if listed is not None:
        listed = assembly_fit.read_parts_list(json.dumps(listed))
    if "grows" in case:
        # A cut that takes nothing and leaves the part larger by its own rounding.
        assembly_solids.less = lambda a, b: a.scale(1 + case["grows"] / 3)
    if case.get("blind"):
        # A kernel that misses every intersection and says nothing, as it can.
        assembly_solids.common = lambda a, b: None
    if "fails_far" in case:
        # One that fails for the bodies further apart than this, and answers for the rest.
        assembly_solids.distance = lambda a, b: (
            measuring(a, b) if measuring(a, b) < case["fails_far"] else failing(a, b)
        )
    if case.get("fails"):
        # A kernel that raises, in kinds of its own, whenever it is asked for a distance.
        assembly_solids.distance = failing
    measurements = getattr(assembly_fit, "MEASUREMENTS", None)
    if "bound" in case:
        assembly_fit.MEASUREMENTS = case["bound"]
    begun = time.monotonic()
    try:
        report = assembly_fit.check_run(root, listed)
        text = assembly_fit.as_text(report)
    except HelperRefusedError as refused:
        report, text = {"refused": str(refused)}, ""
    except Exception as crashed:
        report, text = {"crashed": repr(crashed)}, ""
    assembly_solids.common, assembly_solids.distance = seeing, measuring
    assembly_solids.less = cutting
    assembly_fit.MEASUREMENTS = measurements
    told[name] = {"report": report, "text": text, "seconds": time.monotonic() - begun}
print("CASES " + json.dumps(told, allow_nan=False))
"""


def case(record: dict[str, Any], solids: dict[str, Any], **more: Any) -> dict[str, Any]:
    return {"record": record, "solids": solids} | more


def run_cases(env: Path, work: Path, cases: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Every case's report, its text and its seconds, by name."""
    (work / "home").mkdir(parents=True)
    (work / "cases.json").write_text(json.dumps(cases), encoding="utf-8")
    done = subprocess.run(
        [
            str(env / "venv" / "bin" / "python"),
            "-B",
            "-I",
            "-c",
            DRIVER,
            str(HELPERS),
            str(work),
            HASH,
        ],
        cwd=work,
        env={
            "PATH": "/usr/bin:/bin",
            "HOME": str(work / "home"),
            "XDG_CACHE_HOME": str(work / "home" / "cache"),
            "LANG": "C.UTF-8",
            "TMPDIR": os.environ.get("TMPDIR", "/tmp"),
        },
        capture_output=True,
        text=True,
        timeout=900,
        check=False,
    )
    assert done.returncode == 0, done.stderr[-3000:]
    line = next(ln for ln in done.stdout.splitlines() if ln.startswith("CASES "))
    told = json.loads(line[len("CASES ") :])
    assert isinstance(told, dict) and set(told) == set(cases)
    return told


def findings(told: dict[str, Any], *checks: str) -> list[dict[str, Any]]:
    """The report's findings, or those of the given checks."""
    found = told["report"]["findings"]
    assert isinstance(found, list)
    return [one for one in found if not checks or one["check"] in checks]


def lone(found: list[Any]) -> Any:
    """The one thing in ``found``; none or several of them is a failing assertion."""
    assert len(found) == 1, found
    return found[0]


def pair(told: dict[str, Any], a: str, b: str) -> dict[str, Any]:
    """The one listed pair of ``a`` and ``b``."""
    found = [one for one in told["report"]["pairs"] if {one["a"], one["b"]} == {a, b}]
    assert len(found) == 1, (a, b, [(one["a"], one["b"]) for one in told["report"]["pairs"]])
    assert isinstance(found[0], dict)
    return found[0]


def tool_environment() -> Path | None:
    """The provisioned environment ``PHYSGATE_TOOL_ENVIRONMENT`` names, or None."""
    named = os.environ.get("PHYSGATE_TOOL_ENVIRONMENT", "")
    return Path(named) if named else None
