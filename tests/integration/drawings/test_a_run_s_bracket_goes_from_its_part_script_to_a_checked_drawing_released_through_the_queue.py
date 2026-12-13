"""One part of a finished run, from its part script to a released drawing, on the real kernel.

The part is the sensor bracket of ``tests/unit/drawings/show_bracket.py``: a flat plate, 46 by
22 by 1.5 mm, with three 3.4 mm clearance holes for M3 screws and one 4.0 mm H7 locating hole.
Its part script is run by the tool environment's interpreter with the environment's own geometry
helper, into the merged module of a run that is over (the loop's own rig ran it to its end; no
run has produced a part yet, so the module is placed as a run holds one). Then, each step by the
command or the function a person or the harness would use:

1. ``physgate drawing run`` draws it: the views, the datum, each hole with its fit and position
   tolerance from the role's ``bracket.fits.json``, the STEP AP242 file with that manufacturing
   information, and the record; ``check`` passes every line.
2. Asked again, the same bytes.
3. Release is refused: the run's approval queue holds no item for the drawing.
4. The item is listed through the queue's own function, and release is still refused while it
   is open.
5. A person's approve, recorded by the queue's own function, releases exactly that record.
6. The assembly manual is assembled with the run's drawing, its release asked of the run's
   queue: the drawing is marked released. (The manual's other inputs are its committed
   fixture's: no run has yet both asked about its parts and merged a mechanical module.)
7. The bracket is made 2 mm longer by the same script: the next scan reads the drawing stale and
   names both hashes.
8. ``physgate drawing run`` makes it again: another hash, another record, every line passing,
   the older drawing kept whole.
9. The approve of the older record releases nothing of the drawing made again, and the manual
   assembled again marks it not released.

Whether a machinist can make the part from the drawing is not shown here or anywhere in this
repository: nobody has made one.

``PHYSGATE_TOOL_ENVIRONMENT`` names a provisioned environment (``toolenv/provision.py``).
"""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
import shutil
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

REPO = Path(__file__).resolve().parents[3]
for _folder in ("drawings", "orchestrator"):
    if str(REPO / "tests" / "unit" / _folder) not in sys.path:
        sys.path.insert(0, str(REPO / "tests" / "unit" / _folder))

import show_bracket  # noqa: E402
from loop_fakes import FakeDispatcher, Rig, plan  # noqa: E402

from physgate.build.drawings.check import (  # noqa: E402
    CHECKS_V2,
    EXIT_PASSES,
    EXIT_STALE,
    check_drawing,
    exit_status,
)
from physgate.build.drawings.check_pmi import parse  # noqa: E402
from physgate.build.drawings.kernel import run_script  # noqa: E402
from physgate.build.drawings.record import DrawingRecordV2, load_drawing  # noqa: E402
from physgate.build.drawings.release import read_release, release_name  # noqa: E402
from physgate.build.manual.cli import main as manual_main  # noqa: E402
from physgate.build.manual.release_state import NOT_RELEASED  # noqa: E402
from physgate.cli import main  # noqa: E402
from physgate.orchestrator import drawing_release  # noqa: E402
from physgate.orchestrator.queue import (  # noqa: E402
    PersonDecision,
    ShownItem,
    read_queue,
    record_decision,
    released,
)
from physgate.toolenv.manifest import scan  # noqa: E402

NAMED = os.environ.get("PHYSGATE_TOOL_ENVIRONMENT", "")
pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(not NAMED, reason="PHYSGATE_TOOL_ENVIRONMENT names no tool environment"),
]

MODULE = "modules/s1"
MANUAL_FIXTURE = REPO / "tests" / "unit" / "manual" / "assembly_fixture"
PART = show_bracket.PART
LONGER_MM = 48.0


def _digests(root: Path) -> dict[str, str]:
    return {
        str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class Story:
    """The nine steps, taken once; each row reads what a step left."""

    def __init__(self, root: Path) -> None:  # noqa: PLR0915 - nine steps in their order
        self.env = Path(NAMED)
        self.before_env = scan([self.env])
        self.run = root / "run"
        self.run.mkdir()
        loop = Rig(self.run, dispatcher=FakeDispatcher(trajectories=self.run / "sessions")).open()
        loop.start(plan("s1"))
        assert loop.run().kind == "done"
        loop.close()
        self.module = self.run / "worktrees" / "_integration" / MODULE
        self.module.mkdir(parents=True)
        self.folder = self.run / "drawings" / PART
        self.record = self.folder / f"{PART}.drawing.json"
        self.part = self.module / f"{PART}.result.json"

        # 1. The part script, the role's declaration, and the drawing.
        self.first_hash = self.build(show_bracket.LENGTH_MM)
        (self.module / f"{PART}.fits.json").write_text(
            json.dumps(show_bracket.declaration(), sort_keys=True) + "\n", encoding="utf-8"
        )
        self.module_before = _digests(self.module)
        self.drawn = self.draw()
        self.module_after = _digests(self.module)
        self.first = self.read()
        self.first_sha = _sha(self.record)
        self.first_files = _digests(self.folder)
        self.first_findings = check_drawing(self.record, self.part)
        self.first_step = (self.folder / f"{PART}.pmi.step").read_bytes()
        self.first_svg = (self.folder / f"{PART}.svg").read_text(encoding="utf-8")

        # 2. Asked again.
        self.drawn_again = self.draw()
        self.again_files = _digests(self.folder)

        # 3. No item: refused.
        self.refused_with_no_item = self.release()
        self.standing_with_no_item = drawing_release.standing_of(self.run, self.record).standing

        # 4. The item listed, still open: refused.
        self.item = drawing_release.list_item(self.run, self.record)
        self.refused_while_open = self.release()
        self.standing_while_open = drawing_release.standing_of(self.run, self.record).standing

        # 5. A person's approve.
        record_decision(
            self.run,
            self.item.item_id,
            person=PersonDecision(verb="approve", note=None),
            resolved_by="a person",
            shown=ShownItem(
                item_sha256=read_queue(self.run).digests[self.item.item_id], trajectories=()
            ),
        )
        self.released_status = self.release()
        self.release_file = self.folder / release_name(PART)
        self.release_written = read_release(self.release_file)
        self.standing_approved = drawing_release.standing_of(self.run, self.record)

        # 6. The manual, with the drawing released.
        self.manual_released = self.manual(root / "manual-1")

        # 7. One dimension changed; the next scan.
        self.longer_hash = self.build(LONGER_MM)
        self.stale_status, self.stale_told = self.scan()
        self.stale_findings = check_drawing(self.record, self.part)

        # 8. Made again.
        self.redrawn = self.draw()
        self.second = self.read()
        self.second_sha = _sha(self.record)
        self.second_findings = check_drawing(self.record, self.part)
        self.kept = self.run / "drawings" / "_superseded" / f"{PART}.{self.first_sha[:16]}"
        self.scan_after = self.scan()

        # 9. The older approve and the drawing made again.
        self.standing_made_again = drawing_release.standing_of(self.run, self.record)
        self.queue_made_again = released(self.run, PART, self.second_sha)
        self.refused_made_again = self.release()
        self.manual_not_released = self.manual(root / "manual-2")
        self.after_env = scan([self.env])

    # --- the steps' commands ---

    def build(self, length: float) -> str:
        told = run_script(
            self.env,
            show_bracket.BUILD,
            show_bracket.MARKER,
            str(self.module),
            repr(length),
            json.dumps(show_bracket.HOLES),
        )
        return str(told["geometry_hash"])

    def draw(self) -> tuple[int, str]:
        status, out, _err = _said(
            lambda: main(["drawing", "run", str(self.run), "--tool-environment", str(self.env)])
        )
        return status, out

    def scan(self) -> tuple[int, Any]:
        status, out, _err = _said(
            lambda: main(["drawing", "run", "stale", str(self.run), "--json"])
        )
        return status, json.loads(out)

    def read(self) -> DrawingRecordV2:
        held = load_drawing(self.record)
        assert isinstance(held, DrawingRecordV2)
        return held

    def release(self) -> tuple[int, str]:
        status, out, err = _said(
            lambda: drawing_release.main(["release", str(self.run), str(self.record)])
        )
        return status, err or out

    def manual(self, root: Path) -> str:
        """The manual assembled with the run's bracket drawing, asking the run's queue.

        No run has yet both asked about its parts and merged a mechanical module, so the
        manual's other inputs (the parts, the price sheet, the netlists, the close-outs) are
        its own committed fixture's, whose run id is the rig's; the drawing is the run's, as
        it lies in the run's drawings folder now, named by the chassis plate's close-out.
        """
        folder, out = root / "folder", root / "out"
        shutil.copytree(MANUAL_FIXTURE, folder)
        shutil.rmtree(folder / "drawings" / "plate")
        shutil.copytree(self.folder, folder / "drawings" / PART)
        closeout = folder / "closeouts" / "mechanical.chassis_plate.json"
        held = json.loads(closeout.read_text(encoding="utf-8"))
        held["drawings"] = [PART]
        closeout.write_text(json.dumps(held, indent=2), encoding="utf-8")
        status, _out, err = _said(
            lambda: manual_main(
                ["assemble", str(folder), "--out", str(out), "--run", str(self.run)]
            )
        )
        assert status == 0, err
        return (out / "manual.md").read_text(encoding="utf-8")


def _said(command: Callable[[], int]) -> tuple[int, str, str]:
    """A command's exit status and what it printed on each stream."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        status = command()
    return status, out.getvalue(), err.getvalue()


@pytest.fixture(scope="module")
def story(tmp_path_factory: pytest.TempPathFactory) -> Story:
    return Story(tmp_path_factory.mktemp("story"))


# --- 1. the drawing: views, dimensions, datum, hole positions, fits, STEP AP242 with PMI --------


def test_the_bracket_is_drawn_whole_and_every_line_of_the_checker_passes(story: Story) -> None:
    status, said = story.drawn
    assert status == EXIT_PASSES and f"{PART}: made, from {story.first_hash}" in said
    assert [f.check for f in story.first_findings] == list(CHECKS_V2)
    assert exit_status(story.first_findings) == EXIT_PASSES, story.first_findings
    assert sorted(story.first_files) == sorted(
        f"{PART}.{end}"
        for end in (
            "drawing.json",
            "features.json",
            "pmi.step",
            "projection.json",
            "result.json",
            "svg",
        )
    )
    record = story.first
    assert record.geometry_hash == story.first_hash
    assert [view.name for view in record.views] == ["front", "top", "side", "isometric"]
    assert {q: m.value for q, m in record.overall.items()} == {
        "length_x": 46.0,
        "width_y": 22.0,
        "height_z": 1.5,
    }
    # Nothing was written into the module.
    assert story.module_after == story.module_before


def test_the_datum_is_the_plate_s_lower_face_and_each_hole_is_where_the_script_cut_it(
    story: Story,
) -> None:
    datum, holes = story.first.datum, story.first.holes
    assert datum is not None
    assert (datum.letter, datum.face.normal.value) == ("A", (0.0, 0.0, -1.0))
    assert datum.corner.value == (-23.0, -11.0, -0.75)
    built = sorted((x + 23.0, y + 11.0, d) for x, y, d in show_bracket.HOLES)
    assert [(h.position.u.value, h.position.v.value, h.diameter.value) for h in holes] == built
    assert {(h.kind, h.depth.value) for h in holes} == {("through", 1.5)}


def test_each_screw_hole_is_h13_with_a_computed_tolerance_and_the_locating_hole_h7_as_stated(
    story: Story,
) -> None:
    said = {
        hole.diameter.value: (
            hole.tag,
            None if hole.fit is None else hole.fit.designation,
            None if hole.fit is None else (hole.fit.upper.value, hole.fit.lower.value),
            None if hole.position_tolerance is None else hole.position_tolerance.tolerance.value,
        )
        for hole in story.first.holes
    }
    assert said == {
        3.4: ("screw_clearance", "H13", (180.0, 0.0), 0.4),
        4.0: ("locating_clearance", "H7", (12.0, 0.0), show_bracket.LOCATING_TOLERANCE_MM),
    }
    assert story.first.fit_table is not None
    assert "agree with the 2010 text in all 100 cells" in story.first.fit_table.source
    for words in ("H13 +180/0 um", "H7 +12/0 um; mate h6", "computed, T = H - F", ">A</text>"):
        assert words in story.first_svg, words


def test_the_step_file_is_ap242_and_holds_the_datum_each_size_each_fit_and_each_tolerance(
    story: Story,
) -> None:
    pmi = story.first.pmi
    assert pmi is not None and pmi.entities
    assert hashlib.sha256(story.first_step).hexdigest() == pmi.file.sha256
    assert "AP242" in pmi.file_schema
    held = parse(story.first_step)
    kinds = [word for instance in held.instances.values() for word in instance.keywords]
    assert kinds.count("DATUM") == 1
    assert kinds.count("LIMITS_AND_FITS") == 4
    assert kinds.count("DIMENSIONAL_SIZE") == 4
    assert [f.verdict for f in story.first_findings if f.check == "pmi"] == ["passes"]


def test_the_drawing_asked_again_is_the_same_bytes(story: Story) -> None:
    status, said = story.drawn_again
    assert status == EXIT_PASSES and f"{PART}: unchanged" in said
    assert story.again_files == story.first_files


# --- 3. to 5. release through the queue ----------------------------------------------------------


def test_release_is_refused_while_the_queue_holds_no_item_and_while_the_item_is_open(
    story: Story,
) -> None:
    status, said = story.refused_with_no_item
    assert status == drawing_release.EXIT_REFUSED and "error" in json.loads(said)
    assert story.standing_with_no_item == "no_item"
    status, said = story.refused_while_open
    assert status == drawing_release.EXIT_REFUSED and "error" in json.loads(said)
    assert story.standing_while_open == "open"
    assert story.item.source == "drawing_release"
    assert story.item.drawing is not None
    assert story.item.drawing.record_sha256 == story.first_sha


def test_a_person_s_approve_in_the_queue_releases_exactly_that_record(story: Story) -> None:
    status, _said = story.released_status
    assert status == drawing_release.EXIT_DONE
    assert story.standing_approved.released and story.standing_approved.standing == "released"
    assert story.release_written.record.sha256 == story.first_sha


# --- 7. and 8. stale within one step, and made again ---------------------------------------------


def test_a_changed_dimension_reads_stale_at_the_next_scan_naming_both_hashes(story: Story) -> None:
    assert story.longer_hash != story.first_hash
    assert story.stale_status == EXIT_STALE
    [row] = story.stale_told["parts"]
    assert (row["state"], row["drawn_from"], row["now"]) == (
        "stale",
        story.first_hash,
        story.longer_hash,
    )
    assert exit_status(story.stale_findings) == EXIT_STALE


def test_the_drawing_made_again_has_the_new_hash_passes_every_line_and_the_older_one_is_kept(
    story: Story,
) -> None:
    status, said = story.redrawn
    assert status == EXIT_PASSES and f"{PART}: made again" in said
    assert story.second.geometry_hash == story.longer_hash
    assert story.second_sha != story.first_sha
    assert story.second.overall["length_x"].value == LONGER_MM
    assert exit_status(story.second_findings) == EXIT_PASSES, story.second_findings
    kept = _digests(story.kept)
    assert {name: kept[name] for name in story.first_files} == story.first_files
    assert release_name(PART) in kept
    status, told = story.scan_after
    assert status == EXIT_PASSES and told["parts"][0]["state"] == "current"


# --- 9. the older approve does not carry ---------------------------------------------------------


def test_the_approve_of_the_older_record_releases_nothing_of_the_drawing_made_again(
    story: Story,
) -> None:
    assert not story.queue_made_again.released
    assert story.queue_made_again.standing == "stale_item"
    assert not story.standing_made_again.released
    status, said = story.refused_made_again
    assert status == drawing_release.EXIT_REFUSED and "error" in json.loads(said)
    assert not (story.folder / release_name(PART)).exists()


# --- 6. the manual -------------------------------------------------------------------------------


def test_the_manual_is_assembled_with_the_drawing_marked_released_and_then_not(
    story: Story,
) -> None:
    for heading in ("## Parts list", "## Drawings", "## Wiring", "## Assembly order"):
        assert heading in story.manual_released, heading
    assert f"{PART}.svg" in story.manual_released
    assert "- release: released (" in story.manual_released
    assert f"- release: **{NOT_RELEASED}**" not in story.manual_released
    assert f"- release: **{NOT_RELEASED}**" in story.manual_not_released


def test_none_of_it_changed_the_tool_environment(story: Story) -> None:
    assert story.after_env == story.before_env


def test_the_committed_bracket_drawing_is_what_the_command_makes_here(story: Story) -> None:
    # The unit rows read a committed drawing of this bracket; it is held here to what the
    # command writes on a tool environment, file by file, where this platform writes the
    # same STEP bytes the committed record was drawn from.
    committed = REPO / "tests" / "unit" / "drawings" / "bracket_drawing"
    kept = json.loads((committed / f"{PART}.drawing.json").read_text(encoding="utf-8"))
    if kept["drawn_from"]["sha256"] != story.first.drawn_from.sha256:
        pytest.skip("this platform writes other STEP bytes than the committed record names")
    for name in (
        f"{PART}.svg",
        f"{PART}.drawing.json",
        f"{PART}.projection.json",
        f"{PART}.features.json",
        f"{PART}.pmi.step",
    ):
        assert story.first_files[name] == _sha(committed / name), name


def test_the_sheet_says_not_for_manufacture_before_and_after_the_release(story: Story) -> None:
    # The drawing's files are the same bytes before the item, while it is open and after the
    # approve (the row above holds that), so the sheet says it always: the queue's word is
    # shown beside the sheet, never on it.
    assert ">NOT FOR MANUFACTURE<" in story.first_svg
    assert "a sheet cannot know its own release" in story.first_svg
    file_line = next(f for f in story.first_findings if f.check == "file")
    assert (
        "the SVG is the sheet drawn again from the record and the projection" in file_line.message
    )
