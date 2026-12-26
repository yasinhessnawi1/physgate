"""What a run calls its pieces, files and records stands in the guide as a name in quotes.

A run named a piece ``connect_the_usb_cable_now``, and the open points had it as their title: to a
beginner that is something to do.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterator
from typing import Any

import guide_writer_rig as rig
import pytest
from test_a_name_alone_never_shows_that_a_part_gives_no_power import _second
from test_what_code_alone_can_say_of_a_run_makes_most_of_its_guide import _drafted

from physgate.build.guide import power
from physgate.build.guide.check import _quotes
from physgate.build.guide.schema import Guide

MARK = "connect_the_usb_cable_now"
WORDS = re.compile(r"connect[ _-]the[ _-]usb[ _-]cable", re.IGNORECASE)
PIECE: dict[str, bytes | None] = {
    f"modules/mechanical/{MARK}.result.json": rig.geometry(MARK),
    f"modules/mechanical/exports/{MARK}.step": rig.STEP,
}
RUNS: dict[str, dict[str, bytes | None]] = {
    "a piece": PIECE,
    "a printed piece": {
        **PIECE,
        "modules/mechanical/find/mechanical.spool.json": rig.record(
            f"mechanical.{MARK}", rig.offer("PLA-9", "PLA filament for the foot")
        ),
    },
    "a record": {
        f".physgate/find/electrical.{MARK}.json": rig.record(
            f"electrical.{MARK}", rig.offer("X-1", "Thing"), rig.offer("X-2", "Thing")
        )
    },
    "a part number": {
        ".physgate/find/electrical.more.json": rig.record(
            "electrical.more", rig.offer("connect-the-usb-cable-now", "Thing")
        )
    },
    "a part number beside another": {
        ".physgate/find/electrical.more.json": rig.record(
            "electrical.more",
            rig.offer("X-1", "Thing"),
            rig.offer("connect-the-usb-cable-now", "Thing, same use"),
        )
    },
    "a wiring list": {f"modules/electrical/exports/{MARK}.net": b"nothing"},
}


def _lines(held: Any, where: str = "") -> Iterator[tuple[str, str]]:  # noqa: ANN401
    if isinstance(held, dict):
        for name, one in held.items():
            if name not in ("source", "file", "id", "part"):
                yield from _lines(one, f"{where}.{name}")
    elif isinstance(held, list):
        for one in held:
            yield from _lines(one, where)
    elif isinstance(held, str):
        yield where, held


def _read(guide: Guide) -> list[tuple[str, str]]:
    return list(_lines(json.loads(guide.model_dump_json(by_alias=True))))


def _bare(line: str) -> str:
    """``line`` without what is in quotes, and without where a file is."""
    line = re.sub(r"\u201c[^\u201d]*\u201d", "", line)
    return re.sub(r"in the file \S+", "", line)


@pytest.mark.parametrize("what", RUNS)
def test_such_a_mark_is_in_quotes_wherever_it_is_shown(what: str) -> None:
    guide = power.with_wiring(_drafted(RUNS[what]).guide)
    lines = [(where, line) for where, line in _read(guide) if WORDS.search(line)]
    assert lines or what == "a printed piece", "the run's own name is nowhere"
    for where, line in lines:
        assert not WORDS.search(_bare(line)), (where, line)
    assert _quotes(guide) == []


def test_a_component_with_such_a_name_is_in_quotes_in_the_list_and_nowhere_else() -> None:
    guide = _second(MARK)
    lines = [
        (where, line)
        for where, line in _read(guide)
        if WORDS.search(line) and not where.startswith(".called")
    ]
    assert lines
    for where, line in lines:
        assert where.startswith(".wiring_first"), (where, line)
        assert not WORDS.search(_bare(line)), (where, line)


@pytest.mark.parametrize("line", [MARK, f"This is about: {MARK}.", "Look at wheel_2 first."])
def test_the_checker_refuses_a_mark_that_is_not_in_quotes(line: str) -> None:
    guide = power.with_wiring(_drafted(PIECE).guide)
    assert _quotes(guide) == []
    first, *rest = guide.open_points
    for more in ({"title": line}, {"text": line}):
        points = (first.model_copy(update=more), *rest)
        found = _quotes(guide.model_copy(update={"open_points": points}))
        assert any("a mark of the design that is not in quotes" in one for one in found), more


def test_many_long_marks_are_never_cut_inside_their_quotes() -> None:
    changed: dict[str, bytes | None] = {}
    for n in range(12):
        changed[f"modules/mechanical/{MARK}_{n}_{'x' * 60}.result.json"] = rig.geometry(
            f"{MARK}_{n}_{'x' * 60}"
        )
    guide = power.with_wiring(_drafted(changed).guide)
    for one in guide.open_points:
        for line in (one.title, one.text):
            assert line.count("\u201c") == line.count("\u201d"), line
            assert not WORDS.search(_bare(line)), line
