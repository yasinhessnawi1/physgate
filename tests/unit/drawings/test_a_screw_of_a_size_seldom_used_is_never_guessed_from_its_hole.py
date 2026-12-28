"""No M3.5, M4.5 or M7 screw is guessed from its clearance hole's size; an older drawing stands.

A hole marked as a screw's clearance hole with no screw declared has its thread taken from its
size, by ISO 273. For three threads that are seldom used the size is as likely another screw's
hole (4.2 mm is M3.5's coarse hole, and a hole somebody drilled for an M4), so nothing is taken:
the hole has no position tolerance and the sheet says that the screw was not declared.

``undeclared_screw_drawings`` holds one part's drawing as versions 1, 2 and 3 of the generator
made it on a provisioned tool environment: the offset plate with no screw declared for its 5 mm
hole, which is M4.5's medium hole. Versions 1 and 2 took the M4.5 thread and wrote 0.5 mm. Their
drawings are drawn, checked and stay released as they were, and version 3's carries none.
"""

from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path
from typing import Any
from xml.etree import ElementTree

import pytest

from physgate.build.drawings import fits, position, sheet
from physgate.build.drawings.check import EXIT_FAILS, EXIT_PASSES, check_drawing, exit_status
from physgate.build.drawings.record import (
    DrawingRecordV2,
    Positive,
    load_drawing,
    load_part,
    parse_projection,
    render,
)

HERE = Path(__file__).resolve().parent
OFFSET = HERE / "offset_plate_drawing"
MADE = HERE / "undeclared_screw_drawings"
SVG = "{http://www.w3.org/2000/svg}"
PART = "offset_plate"
#: Every size that was taken for one of the three threads, with the thread and the series.
SELDOM = [
    (3.7, "M3.5", "fine"),
    (3.9, "M3.5", "medium"),
    (4.2, "M3.5", "coarse"),
    (5.0, "M4.5", "medium"),
    (7.4, "M7", "fine"),
    (7.6, "M7", "medium"),
    (8.0, "M7", "coarse"),
]
TABLE = fits.shipped_table().table


def _mm(value: float) -> Positive:
    return Positive(value=value, unit="mm")


def _fit(size: float) -> fits.Fit:
    return fits.lookup(TABLE, "screw_clearance", _mm(size))


def _folder(root: Path, version: int) -> Path:
    """The drawing ``version`` made, with every file it names and the part's own beside it."""
    folder = root / f"version-{version}"
    shutil.copytree(OFFSET, folder)
    shutil.copyfile(MADE / f"{PART}.fits.json", folder / f"{PART}.fits.json")
    for name in (f"{PART}.drawing.json", f"{PART}.svg", f"{PART}.pmi.step"):
        shutil.copyfile(MADE / f"version_{version}" / name, folder / name)
    return folder


def _verdicts(folder: Path) -> tuple[int, dict[str, str]]:
    """The check's exit status and each line that does not pass, by its name."""
    found = check_drawing(folder / f"{PART}.drawing.json", folder / f"{PART}.result.json")
    return exit_status(found), {f.check: f.message for f in found if f.verdict != "passes"}


def _record(version: int) -> DrawingRecordV2:
    record = load_drawing(MADE / f"version_{version}" / f"{PART}.drawing.json")
    assert isinstance(record, DrawingRecordV2)
    return record


def _drawn(record: DrawingRecordV2) -> str:
    told = json.loads((OFFSET / f"{PART}.projection.json").read_text(encoding="utf-8"))
    return sheet.drawn(record, parse_projection(told))


def _rewrite(folder: Path, change: dict[str, Any], version: str | None = None) -> None:
    """Change the record's second hole, and its version, and draw its sheet again from it."""
    path = folder / f"{PART}.drawing.json"
    told = json.loads(path.read_text(encoding="utf-8"))
    told["holes"][1].update(change)
    if version is not None:
        told["generator"]["version"] = version
        told["title_block"]["generator"] = f"physgate drawing {version}"
    svg = _drawn(DrawingRecordV2.model_validate_json(json.dumps(told))).encode("utf-8")
    (folder / f"{PART}.svg").write_bytes(svg)
    told["files"]["svg"]["sha256"] = hashlib.sha256(svg).hexdigest()
    told["files"]["svg"]["size"]["value"] = len(svg)
    path.write_text(json.dumps(told), encoding="utf-8")


def _tolerance(value: float) -> dict[str, Any]:
    return {
        "position_tolerance": {
            "tolerance": {"value": value, "unit": "mm"},
            "zone": "cylindrical",
            "datums": ["A"],
        }
    }


# --- the rule -----------------------------------------------------------------------------------


@pytest.mark.parametrize(("size", "thread", "series"), SELDOM)
def test_a_seldom_used_thread_is_not_taken_from_a_hole_s_size(
    size: float, thread: str, series: str
) -> None:
    given = position.given_for(_fit(size))
    assert (given.basis, given.tolerance, given.thread) == ("not_declared", None, None)
    assert position.words(given) == (
        f"fastener not declared, no position tolerance: {size:g} mm is the ISO 273 {series} "
        f"clearance hole of {thread}, a thread that is not taken from a hole's size"
    )


@pytest.mark.parametrize(("size", "thread", "_series"), SELDOM)
@pytest.mark.parametrize("version", ["1", "2"])
def test_an_earlier_version_s_rule_still_takes_it(
    size: float, thread: str, _series: str, version: str
) -> None:
    given = position.given_for(_fit(size), version=version)
    assert (given.basis, given.thread) == ("computed", thread)
    assert given.tolerance == _mm(round(size - float(thread.removeprefix("M")), 3))


@pytest.mark.parametrize(("size", "screw"), [(4.2, 3.5), (4.2, 4.0), (5.0, 4.5), (7.6, 7.0)])
def test_a_declared_screw_of_any_size_is_computed_with_as_before(size: float, screw: float) -> None:
    fastener = position.Fastener(diameter=_mm(screw), case="floating")
    for version in ("1", "2", "3"):
        given = position.given_for(_fit(size), fastener, version=version)
        assert (given.fastener_from, given.tolerance) == ("declared", _mm(round(size - screw, 3)))


def test_no_other_size_is_judged_otherwise_than_before() -> None:
    sizes = {row.hole(series).value for row in position.ISO_273 for series in position.SERIES}
    sizes |= {round(3.1 + 0.1 * n, 1) for n in range(180)}
    changed = {
        size
        for size in sizes
        if position.given_for(_fit(size)) != position.given_for(_fit(size), version="2")
    }
    assert changed == {size for size, _, _ in SELDOM}
    # Two sizes can still be read as two threads, one of them M4.5: neither is taken, as before.
    two = {size for size in sizes if len(position.iso273_matches(_mm(size))) > 1}
    assert two == {4.8, 5.3}
    assert all(position.given_for(_fit(size)).tolerance is None for size in two)


# --- which version a drawing is made by ---------------------------------------------------------


@pytest.mark.parametrize(
    ("tag", "size", "screw", "version"),
    [
        ("screw_clearance", 4.2, None, "3"),
        ("screw_clearance", 4.2, 3.5, "2"),
        ("screw_clearance", 4.2, 4.0, "2"),
        ("screw_clearance", 4.5, None, "2"),
        ("screw_clearance", 4.8, None, "2"),
        ("screw_clearance", 4.0, None, "2"),
        ("sliding", 5.0, None, "2"),
    ],
)
def test_only_a_drawing_of_such_a_hole_is_made_by_the_new_version(
    tag: str, size: float, screw: float | None, version: str
) -> None:
    hole: dict[str, Any] = {
        "tag": tag,
        "diameter": {"value": size, "unit": "mm"},
        "centre": {"value": [0, 0, 0], "unit": "mm"},
    }
    if screw is not None:
        hole["fastener"] = {"diameter": {"value": screw, "unit": "mm"}, "case": "floating"}
    plain = {**hole, "tag": "screw_clearance", "diameter": {"value": 3.4, "unit": "mm"}}
    declared = fits.PartFits.model_validate({"schema": 1, "holes": [plain, hole]}, strict=False)
    assert fits.generator_version(declared) == version


# --- the drawings of each version ---------------------------------------------------------------


@pytest.mark.parametrize("version", [1, 2, 3])
def test_each_version_s_drawing_of_such_a_hole_is_drawn_as_it_was_and_passes_every_check(
    version: int, tmp_path: Path
) -> None:
    record = _record(version)
    assert record.generator.version == str(version)
    svg = (MADE / f"version_{version}" / f"{PART}.svg").read_text(encoding="utf-8")
    assert _drawn(record) == svg
    assert _verdicts(_folder(tmp_path, version)) == (EXIT_PASSES, {})
    held = record.holes[1].position_tolerance
    assert (held is None) is (version == 3)
    assert held is None or held.tolerance == _mm(0.5)


def test_the_new_drawing_is_the_one_the_code_composes_from_the_same_projection(
    tmp_path: Path,
) -> None:
    folder, record = _folder(tmp_path, 3), _record(3)
    assert record.datum is not None
    bare = tuple(
        hole.model_copy(
            update={"nominal": None, "tag": None, "fit": None, "position_tolerance": None}
        )
        for hole in record.holes
    )
    declared = fits.load_part_fits(folder / f"{PART}.fits.json")
    holes, table = fits.fill_holes(bare, record.datum, declared, fits.shipped_table())
    told = json.loads((folder / f"{PART}.projection.json").read_text(encoding="utf-8"))
    made = sheet.compose_v2(
        parse_projection(told),
        load_part(folder / f"{PART}.result.json"),
        record.drawn_from,
        features=record.files.features,
        datum=record.datum,
        holes=holes,
        fit_table=table,
        pmi=record.pmi,
        not_dimensioned=record.not_dimensioned,
        version=fits.generator_version(declared),
    )
    assert render(made.record) == render(record)
    assert made.svg == (folder / f"{PART}.svg").read_text(encoding="utf-8")


def test_the_sheet_says_that_the_screw_was_not_declared_and_which_sizes_are_never_taken() -> None:
    svg = _drawn(_record(3))
    root = ElementTree.fromstring(svg)  # noqa: S314 - our own file
    cells = {
        (text.get("data-hole"), text.get("data-column")): text.text
        for text in root.iter(f"{SVG}text")
    }
    assert cells["h2", "position"] == "fastener not declared, no position tolerance"
    said = " ".join(" ".join(text.text or "" for text in root.iter(f"{SVG}text")).split())
    never = "never as M3.5, M4.5 or M7: such a hole with no screw declared has no tolerance"
    assert never in said
    for version in (1, 2):
        assert "never as M3.5" not in " ".join(_drawn(_record(version)).split())


def test_a_new_drawing_that_carries_the_guess_fails(tmp_path: Path) -> None:
    folder = _folder(tmp_path, 3)
    _rewrite(folder, _tolerance(0.5))
    status, failed = _verdicts(folder)
    assert status == EXIT_FAILS
    assert "hole h2 carries a position tolerance, and the rule gives none" in failed["holes"]
    assert "file" not in failed


def test_a_drawing_of_an_earlier_version_without_the_guess_fails_as_it_did(tmp_path: Path) -> None:
    for version in (1, 2):
        folder = _folder(tmp_path, version)
        _rewrite(folder, {"position_tolerance": None})
        status, failed = _verdicts(folder)
        assert status == EXIT_FAILS
        assert "hole h2 carries no position tolerance, and the rule gives 0.5 mm" in failed["holes"]


@pytest.mark.parametrize(("version", "named"), [(2, "3"), (3, "2")])
def test_a_drawing_that_names_the_other_version_does_not_pass(
    version: int, named: str, tmp_path: Path
) -> None:
    folder = _folder(tmp_path, version)
    _rewrite(folder, {}, version=named)
    status, failed = _verdicts(folder)
    assert (status, set(failed)) == (EXIT_FAILS, {"holes"})
