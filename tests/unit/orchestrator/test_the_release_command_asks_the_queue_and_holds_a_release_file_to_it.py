"""The release command asks the run's queue, and holds a release file to it wherever one is read.

``python -m physgate.orchestrator.drawing_release``: ``raise`` lists a drawing's item in a run
that is over, ``status`` says what the queue holds of the drawing as its record is now, and
``release`` writes the release file, refused without an approve bound to exactly the record's
bytes (ARCH-110). A release file beside the record is a copy: one the queue does not bear out is
a mismatch, never a release. The drawing package's own command releases nothing and says where
this one is.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

import pytest
from loop_fakes import FakeDispatcher, Rig, plan

from physgate.build.drawings import release as drawing_package
from physgate.orchestrator.drawing_release import (
    EXIT_DONE,
    EXIT_NOT_RELEASED,
    EXIT_REFUSED,
    main,
    standing_of,
)
from physgate.orchestrator.queue import (
    PersonDecision,
    ShownItem,
    read_queue,
    record_decision,
)

PLATE = Path(__file__).resolve().parents[1] / "drawings" / "plate_drawing"
FILES = ("plate.result.json", "plate.svg", "plate.drawing.json", "plate.projection.json")


class Bench:
    """A run that is over, and the plate's drawing in a folder of its own."""

    def __init__(self, root: Path, capsys: pytest.CaptureFixture[str]) -> None:
        self.run = root / "run"
        self.run.mkdir(parents=True)
        self.rig = Rig(self.run, dispatcher=FakeDispatcher(trajectories=self.run / "sessions"))
        loop = self.rig.open()
        loop.start(plan("s1"))
        assert loop.run().kind == "done"
        loop.close()
        folder = root / "drawings"
        folder.mkdir()
        for name in FILES:
            shutil.copyfile(PLATE / name, folder / name)
        self.record = folder / "plate.drawing.json"
        self.target = folder / "plate.release.json"
        self._capsys = capsys

    def call(self, action: str) -> tuple[int, dict[str, Any]]:
        """The command's exit status and what it printed: its answer, or its refusal."""
        status = main([action, str(self.run), str(self.record)])
        out, err = self._capsys.readouterr()
        return status, json.loads(out or err)

    def decide(self, verb: str, note: str | None = None) -> None:
        view = read_queue(self.run)
        (item,) = view.open_items()
        record_decision(
            self.run,
            item.item_id,
            person=PersonDecision(verb=verb, note=note),  # type: ignore[arg-type]
            resolved_by="yasin",
            shown=ShownItem(item_sha256=view.digests[item.item_id], trajectories=()),
        )

    def make_again(self) -> None:
        data = json.loads(self.record.read_text(encoding="utf-8"))
        data["overall"]["length_x"]["value"] = 120.0
        self.record.write_text(json.dumps(data, sort_keys=True, indent=2) + "\n", encoding="utf-8")


@pytest.fixture
def bench(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> Bench:
    return Bench(tmp_path, capsys)


def test_raised_decided_and_released_each_step_says_what_the_queue_holds(bench: Bench) -> None:
    assert bench.call("status") == (
        EXIT_NOT_RELEASED,
        {
            "released": False,
            "standing": "no_item",
            "why": "the queue holds no release item for this part",
            "item_id": None,
            "item_sha256": None,
        },
    )
    status, listed = bench.call("raise")
    assert status == EXIT_DONE and listed["binds"]["part"] == "plate"
    (item,) = read_queue(bench.run).open_items()
    assert listed["listed"] == item.item_id
    assert item.drawing is not None and listed["binds"] == item.drawing.model_dump()
    status, said = bench.call("status")
    assert (status, said["standing"], said["item_id"]) == (EXIT_NOT_RELEASED, "open", item.item_id)
    bench.decide("approve")
    status, said = bench.call("status")
    assert (status, said["released"], said["standing"]) == (EXIT_DONE, True, "released")
    assert not bench.target.exists()
    assert bench.call("release") == (EXIT_DONE, {"released": str(bench.target)})
    assert bench.target.is_file()
    status, said = bench.call("status")
    assert (status, said["released"]) == (EXIT_DONE, True)


@pytest.mark.parametrize("decided", [None, "open", "reject"], ids=["no item", "open", "rejected"])
def test_the_release_is_refused_without_an_approve_and_writes_nothing(
    bench: Bench, decided: str | None
) -> None:
    if decided is not None:
        bench.call("raise")
    if decided == "reject":
        bench.decide("reject", "the title block names the wrong scale")
    before = bench.record.read_bytes()
    status, said = bench.call("release")
    assert status == EXIT_REFUSED
    assert said["error"].startswith("the drawing of plate is not released: ")
    assert not bench.target.exists()
    assert bench.record.read_bytes() == before


def test_a_release_file_with_no_approve_behind_it_is_a_mismatch(bench: Bench) -> None:
    # A file as a writer of the folder could leave it: a true release of another run's, copied.
    other = Bench(bench.run.parent / "other", bench._capsys)  # noqa: SLF001 - one capture
    other.call("raise")
    other.decide("approve")
    other.call("release")
    shutil.copyfile(other.target, bench.target)
    status, said = bench.call("status")
    assert (status, said["released"], said["standing"]) == (EXIT_NOT_RELEASED, False, "mismatch")
    # Beside this run's own open item of the same id, it still releases nothing.
    bench.call("raise")
    status, said = bench.call("status")
    assert (status, said["released"]) == (EXIT_NOT_RELEASED, False)
    # And the release command asks the queue, never the file.
    assert bench.call("release")[0] == EXIT_REFUSED


@pytest.mark.parametrize("how", ["not a release file", "a link"])
def test_a_release_file_that_cannot_be_read_is_a_mismatch(bench: Bench, how: str) -> None:
    bench.call("raise")
    bench.decide("approve")
    if how == "a link":
        bench.target.symlink_to(bench.record)
    else:
        bench.target.write_text("{}", encoding="utf-8")
    state = standing_of(bench.run, bench.record)
    assert (state.standing, state.released) == ("mismatch", False)
    assert bench.call("status")[0] == EXIT_NOT_RELEASED


def test_a_drawing_made_again_after_its_release_is_not_released(bench: Bench) -> None:
    bench.call("raise")
    bench.decide("approve")
    bench.call("release")
    old = bench.target.read_bytes()
    bench.make_again()
    status, said = bench.call("status")
    assert (status, said["released"], said["standing"]) == (EXIT_NOT_RELEASED, False, "mismatch")
    status, refusal = bench.call("release")
    assert status == EXIT_REFUSED and "made again" in refusal["error"]
    assert bench.target.read_bytes() == old
    # A new item for the new bytes, approved, releases it, and the file is replaced.
    bench.call("raise")
    bench.decide("approve")
    assert bench.call("release")[0] == EXIT_DONE
    assert bench.target.read_bytes() != old
    assert bench.call("status")[0] == EXIT_DONE


def test_no_item_is_raised_in_a_run_that_is_not_over_or_for_a_file_that_is_no_drawing(
    bench: Bench, tmp_path: Path
) -> None:
    started = tmp_path / "started"
    started.mkdir()
    loop = Rig(started, dispatcher=FakeDispatcher(trajectories=started / "sessions")).open()
    loop.start(plan("s1"))
    loop.close()
    status = main(["raise", str(started), str(bench.record)])
    refusal = json.loads(bench._capsys.readouterr().err)  # noqa: SLF001 - one capture
    assert status == EXIT_REFUSED and refusal["reason"] == "its next step is attempt"
    bench.record = bench.record.with_name("plate.result.json")
    status, said = bench.call("raise")
    assert status == EXIT_REFUSED and "not a drawing's record" in said["error"]
    assert read_queue(bench.run).items == ()


def test_the_drawing_package_s_own_command_releases_nothing_and_names_this_one(
    bench: Bench,
) -> None:
    assert drawing_package.main([str(bench.run), str(bench.record)]) == EXIT_REFUSED
    said = json.loads(bench._capsys.readouterr().err)  # noqa: SLF001 - one capture
    assert "python -m physgate.orchestrator.drawing_release release RUN RECORD" in said["error"]
    assert not bench.target.exists()
