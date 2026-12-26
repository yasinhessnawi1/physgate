"""The finishing step: what it draws of the wires, and what it says of a part's way in."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import guide_writer_rig as rig
import pytest
import whole_run_rig as whole
from guide_writer_rig import only

from physgate.build.guide.schema import Drawn, Guide, WiringStep
from physgate.build.guide.writer import finish
from physgate.build.guide.writer.collect import collect
from physgate.build.guide.writer.draft import draft
from physgate.build.guide.writer.places import Resolved
from physgate.build.guide.writer.sections import Building, Placing
from physgate.build.guide.writer.views import moves_in
from physgate.build.guide.writer.work import Sources

TWO_BLOCKS = b"what,x,y,z\nfoam block,5,5,3\nfoam block,-5,-5,3\n"


def _built(tmp_path: Path, spots: bytes | None = None, *brings: str) -> tuple[Guide, Resolved]:
    """The made-up run's guide with its two steps, and what its places resolved to."""
    work = whole.work(None if spots is None else {whole.SPOTS: spots})
    collected = collect(work, whole.log_of(tmp_path / "made"))
    placing = Placing(work, collected)
    placing.judge(whole.places())
    assert placing.best is not None
    building = Building(draft(work, collected, placing.best), placing.best, Sources(work))
    steps = whole.assembly(whole.step("plate"), whole.step(*(brings or ("block",))))
    assert building.judge(steps) == ()
    assert building.guide is not None
    return building.guide, placing.best


def _joined(guide: Guide, left: str, right: str) -> Guide:
    """``guide`` with the wire of its first picture between two of its parts."""
    first: WiringStep = guide.wiring[0]
    wire = first.model_copy(update={"left_part": left, "right_part": right})
    return guide.model_copy(update={"wiring": (wire, *guide.wiring[1:])})


def test_a_wire_between_two_single_parts_is_one_cable_put_there_after_the_run(
    tmp_path: Path,
) -> None:
    guide, resolved = _built(tmp_path)
    (cable,) = finish.with_cables(_joined(guide, "plate", "block"), resolved).cables
    assert cable.source.kind == "arranged_after_the_run"
    assert cable.step == guide.assembly[-1].id
    assert len(cable.points) > 1


def test_a_wire_to_one_of_two_alike_is_not_drawn(tmp_path: Path) -> None:
    guide, resolved = _built(tmp_path, TWO_BLOCKS, "block_1", "block_2")
    assert finish.with_cables(_joined(guide, "plate", "block"), resolved).cables == ()


def test_two_parts_of_one_number_are_two_alike(tmp_path: Path) -> None:
    guide, resolved = _built(tmp_path)
    resolved.numbers.update({"plate": "SAME-1", "block": "SAME-1"})
    assert finish.with_cables(_joined(guide, "plate", "block"), resolved).cables == ()


def test_a_part_with_no_way_in_is_named_in_its_step(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    guide, resolved = _built(tmp_path)
    real, shared = moves_in, []

    def none_free(
        names: tuple[str, ...], there: Any, solids: Any, kinds: Any,  # noqa: ANN401
        allowed: Callable[[str, str], float],
    ) -> object:  # fmt: skip
        moves, _ = real(names, there, solids, kinds, allowed)
        shared.append(allowed("plate_1", "block_1"))
        return moves, tuple(names)

    monkeypatch.setattr(finish, "moves_in", none_free)
    seen, _ = finish.with_views(guide, resolved, (("plate_1",), ("block_1",)))
    assert [one.blocked for one in seen.assembly] == [("plate_1",), ("block_1",)]
    block = next(one for one in resolved.parts if one.id == "block")
    ring = block.model_copy(update={"drawn": only(Drawn, name="o_ring", sizes={})})
    resolved.parts = [ring if one is block else one for one in resolved.parts]
    seen, _ = finish.with_views(guide, resolved, (("plate_1",), ("block_1",)))
    assert [one.blocked for one in seen.assembly] == [("plate_1",), ()], "rubber is stretched"
    # Neither is a screw or a nut in its hole, so on the way in they may share next to nothing.
    assert set(shared) == {finish.LEAST_SHARED_MM3}


def test_a_supply_the_run_lists_needs_no_word_and_a_part_does(tmp_path: Path) -> None:
    def said(number: str, name: str) -> tuple[str, ...]:
        offer = rig.offer(number, name, maker="Polymaker")
        record = {".physgate/find/mechanical.more.json": rig.record("mechanical.more", offer)}
        work = whole.work({**record})
        collected = collect(work, whole.log_of(tmp_path / number))
        return Placing(work, collected).judge(whole.places())

    assert any("no word of ODD-1" in one for one in said("ODD-1", "Odd bracket"))
    assert said("PA02001", "PLA filament, 1 kg") == ()
