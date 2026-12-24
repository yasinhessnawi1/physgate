"""The assembly record: a closed layout, every number with its unit, every direction stated.

A record is read whole or refused with the place and the reason, so that the role that wrote it
can mend it. A run that has none is told apart from both: it reads "not recorded", which is
neither a good result nor a bad one.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from assembly_records import full, helper, mm


@pytest.fixture(scope="module")
def reader() -> ModuleType:
    helper("result_file")
    helper("fastener_table")
    return helper("assembly_record")


def _refused(reader: ModuleType, given: Any) -> str:
    """Why ``given`` is refused; an empty text where it is read."""
    try:
        reader.parse(json.dumps(given))
    except _error(reader) as refused:
        return str(refused)
    return ""


def _error(reader: ModuleType) -> type[Exception]:
    kind = reader.HelperRefusedError
    assert isinstance(kind, type) and issubclass(kind, Exception)
    return kind


def _places(found: Any, path: tuple[Any, ...] = ()) -> Iterator[tuple[tuple[Any, ...], Any]]:
    yield path, found
    if isinstance(found, (dict, list)):
        for key, value in found.items() if isinstance(found, dict) else enumerate(found):
            yield from _places(value, (*path, key))


def _at(given: Any, path: tuple[Any, ...]) -> Any:
    for key in path:
        given = given[key]
    return given


def test_a_complete_record_is_read_with_every_part_of_it(reader: ModuleType) -> None:
    read = reader.parse(json.dumps(full()))
    assert [p.id for p in read.pieces] == ["plate", "lid", "motor"]
    assert read.pieces[0].shape.file == "exports/plate.step"
    assert read.pieces[1].shape.box == (10, 10, 2) and read.pieces[1].shape.uncertainty == 0.5
    assert read.pieces[1].position == (0, 0, 5) and read.pieces[1].moves_with == "lift"
    assert (read.pieces[2].shape.diameter, read.pieces[2].shape.length) == (12, 20)
    (fastener,) = read.fasteners
    assert (fastener.size, fastener.length, fastener.direction) == ("M2", 12, (0, 0, -1))
    assert fastener.nut.at == 6 and fastener.washers[0].under == "head"
    assert read.poses[1].joints == {"pan": 45, "lift": 2}
    assert [r.kind for r in read.relations] == [r["kind"] for r in full()["relations"]]


def test_dropping_any_unit_or_any_field_at_all_is_refused(reader: ModuleType) -> None:
    dropped = 0
    units = 0
    for path, found in list(_places(full())):
        if not isinstance(found, dict) or (path[:1] == ("poses",) and path[-1:] == ("joints",)):
            continue
        for key in found:
            given = full()
            del _at(given, path)[key]
            assert _refused(reader, given), f"{path} was read without its {key}"
            dropped += 1
            units += key == "unit"
    assert dropped > 100 and units > 30


@pytest.mark.parametrize(
    ("path", "named"),
    [
        (("pieces", 0, "quantity"), "quantity"),
        (("pieces", 0, "position", "unit"), "position"),
        (("fasteners", 0, "direction"), "direction"),
        (("fasteners", 0, "length", "unit"), "length"),
    ],
)
def test_the_refusal_names_the_entry_and_what_is_wrong(
    reader: ModuleType, path: tuple[Any, ...], named: str
) -> None:
    given = full()
    del _at(given, path[:-1])[path[-1]]
    said = _refused(reader, given)
    assert named in said and ("plate" in said or "sw_1" in said)


def _set(path: tuple[Any, ...], value: Any) -> dict[str, Any]:
    given = full()
    _at(given, path[:-1])[path[-1]] = value
    return given


@pytest.mark.parametrize(
    ("path", "value"),
    [
        (("format",), "physgate.assembly/2"),
        (("pieces", 0, "position"), [0, 0, 0]),
        (("pieces", 0, "position", "unit"), "cm"),
        (("pieces", 0, "position", "value"), [0, 0]),
        (("pieces", 0, "position", "value"), [0, 0, True]),
        (("pieces", 0, "position", "value"), [0, 0, 1e9]),
        (("pieces", 0, "quantity", "value"), 0),
        (("pieces", 0, "quantity", "value"), 1.5),
        (("pieces", 0, "step"), -1),
        (("pieces", 0, "making"), "found"),
        (("pieces", 0, "print_face"), None),
        (("pieces", 1, "print_face"), "-z"),
        (("pieces", 0, "moves_with"), "tilt"),
        (("pieces", 0, "extra"), 1),
        (("pieces", 1, "id"), "plate"),
        (("pieces", 1, "id"), "sw_1"),
        (("pieces", 0, "shape", "file"), "../secret.step"),
        (("pieces", 0, "shape", "file"), "/etc/part.step"),
        (("pieces", 0, "shape", "file"), "exports/plate.stl"),
        (("pieces", 0, "shape", "geometry_hash"), "0" * 64),
        (("pieces", 1, "shape", "box", "value"), [10, 0, 2]),
        (("pieces", 1, "shape", "uncertainty", "value"), -0.1),
        (("fasteners", 0, "direction"), [0, 0, 0]),
        (("fasteners", 0, "direction"), [0, -1]),
        (("fasteners", 0, "length", "value"), 0),
        # Too short to draw; what a screw is not sold in is read, and said by the check.
        (("fasteners", 0, "length", "value"), 1e-9),
        (("fasteners", 0, "not_from_run"), "the length"),
        (("pieces", 0, "not_from_run"), [" "]),
        (("pieces", 0, "not_from_run"), None),
        (("pieces", 1, "shape", "box", "value"), [10, 1e-9, 2]),
        (("pieces", 2, "shape", "cylinder", "diameter", "value"), 1e-300),
        (("pieces", 2, "shape", "cylinder", "length", "value"), 0.001),
        (("pieces", 1, "part_of"), "nothing"),
        (("pieces", 1, "part_of"), "lid"),
        # A body of another piece is counted as that piece, so it names the same item.
        (("pieces", 1, "part_of"), "plate"),
        (("fasteners", 0, "through"), ["nothing"]),
        (("fasteners", 0, "through"), ["lid", "lid"]),
        (("fasteners", 0, "through"), ["plate"]),
        (("fasteners", 0, "into"), "nothing"),
        (("fasteners", 0, "nut", "at", "value"), 0),
        (("fasteners", 0, "nut", "flat"), [0, 0, 1]),
        (("fasteners", 0, "washers", 0, "under"), "plate"),
        (("joints", 1, "parent"), "lift"),
        (("joints", 0, "kind"), "wobble"),
        (("poses",), []),
        (("poses", 1, "id"), "home"),
        (("poses", 1, "joints", "pan"), mm(3)),
        (("poses", 1, "joints", "tilt"), mm(3)),
        (("relations", 0, "a"), "plate"),
        (("relations", 0, "b"), "lid"),
        (("relations", 0, "kind"), "glue"),
        (("relations", 1, "poses"), []),
        (("relations", 1, "poses"), ["upside_down"]),
        (("relations", 1, "b"), "lid"),
        (("relations", 2, "reason"), " "),
        # A screw's head is part of the screw, so nothing that covers an overlap but a thread
        # names one, and a thread asks about the shank alone.
        (("relations", 2, "a"), "sw_1"),
        (("relations", 3, "a"), "sw_1"),
        (("relations", 5, "a"), "sw_1"),
        (("relations", 0, "material"), "wood"),
        (("relations", 0, "material"), None),
        (("relations", 5, "teeth_a", "value"), 0),
        (("relations", 5, "teeth_a", "value"), 19.5),
        (("relations", 5, "module", "value"), 0),
        (("relations", 6, "a"), "sw_1"),
    ],
)
def test_a_record_that_says_something_wrong_is_refused(
    reader: ModuleType, path: tuple[Any, ...], value: Any
) -> None:
    assert _refused(reader, full()) == ""
    assert _refused(reader, _set(path, value))


def test_a_fastener_that_goes_into_nothing_and_has_no_nut_is_refused(reader: ModuleType) -> None:
    given = full()
    given["fasteners"][0] |= {"into": None, "nut": None}
    given["relations"] = []
    assert "nut" in _refused(reader, given)


@pytest.mark.parametrize("length", [2.5, 17, 25, 35, 40])
def test_a_screw_of_a_length_its_source_does_not_list_is_read_all_the_same(
    reader: ModuleType, length: float
) -> None:
    given = _set(("fasteners", 0, "length", "value"), length)
    assert reader.parse(json.dumps(given)).fasteners[0].length == length


def test_a_standard_with_a_space_about_it_is_read_as_the_standard(reader: ModuleType) -> None:
    given = full()
    given["fasteners"][0] |= {"standard": "ISO 4762 ", "size": " M2"}
    given["fasteners"][0]["nut"]["standard"] = " ISO 4032"
    given["fasteners"][0]["washers"][0]["standard"] = "ISO 7089  "
    (fastener,) = reader.parse(json.dumps(given)).fasteners
    assert (fastener.standard, fastener.size) == ("ISO 4762", "M2")
    assert (fastener.nut.standard, fastener.washers[0].standard) == ("ISO 4032", "ISO 7089")


def test_what_an_entry_s_author_set_is_kept_with_every_kind_of_entry(reader: ModuleType) -> None:
    given = full()
    for index, name in enumerate(("joints", "poses", "pieces", "fasteners", "relations")):
        given[name][0]["not_from_run"] = [f"set {index}"]
    read = reader.parse(json.dumps(given))
    kept = [read.joints, read.poses, read.pieces, read.fasteners, read.relations]
    assert [entries[0].not_from_run for entries in kept] == [(f"set {i}",) for i in range(5)]


def test_a_hold_may_name_a_screw_and_covers_no_space(reader: ModuleType) -> None:
    given = _set(("relations", 4, "a"), "sw_1")
    assert reader.parse(json.dumps(given)).relations[4].a == "sw_1"


def test_a_second_body_of_one_piece_names_it_and_a_chain_of_them_is_refused(
    reader: ModuleType,
) -> None:
    given = full()
    given["pieces"][1] |= {"part_of": "plate", "item": "plate"}
    assert reader.parse(json.dumps(given)).pieces[1].part_of == "plate"
    given["pieces"][2] |= {"part_of": "lid", "item": "plate"}
    assert "motor" in _refused(reader, given)


def test_one_relation_stated_twice_is_refused_whichever_way_round(reader: ModuleType) -> None:
    given = full()
    again = dict(given["relations"][4])
    again["a"], again["b"] = again["b"], again["a"]
    given["relations"].append(again)
    assert "twice" in _refused(reader, given)


@pytest.mark.parametrize(
    "text",
    [
        "",
        "[]",
        "{",
        "null",
        '{"format": "physgate.assembly/1", "format": "physgate.assembly/1"}',
        "[" * 100_000,
    ],
)
def test_text_that_is_no_record_is_refused_with_the_reader_s_own_error(
    reader: ModuleType, text: str
) -> None:
    with pytest.raises(reader.HelperRefusedError):
        reader.parse(text)


def test_a_number_that_is_not_finite_is_refused(reader: ModuleType) -> None:
    text = json.dumps(full()).replace('"value": 12,', '"value": NaN,', 1)
    assert "NaN" in text
    with pytest.raises(reader.HelperRefusedError):
        reader.parse(text)


def test_a_run_with_no_record_reads_not_recorded_and_nothing_else(
    reader: ModuleType, tmp_path: Path
) -> None:
    found = reader.read(tmp_path)
    assert isinstance(found, reader.NotRecorded)
    assert found.state == "not recorded"
    assert "modules/integration/assembly.json" in found.reason


def test_a_record_in_its_place_is_read_and_a_spoilt_one_is_refused_not_missing(
    reader: ModuleType, tmp_path: Path
) -> None:
    path = tmp_path / "modules" / "integration" / "assembly.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(full()), encoding="utf-8")
    assert len(reader.read(tmp_path).pieces) == 3
    for spoilt in (b"\xff\xfe", b"{", b" " * (reader.MAX_RECORD_BYTES + 1)):
        path.write_bytes(spoilt)
        with pytest.raises(reader.HelperRefusedError):
            reader.read(tmp_path)
    path.unlink()
    path.symlink_to(tmp_path / "elsewhere.json")
    with pytest.raises(reader.HelperRefusedError):
        reader.read(tmp_path)


@pytest.mark.parametrize("linked", ["modules", "modules/integration", "modules/integration/a.json"])
@pytest.mark.parametrize("there", [True, False])
def test_a_record_that_a_link_leads_to_is_refused_wherever_on_the_way_the_link_stands(
    reader: ModuleType, tmp_path: Path, linked: str, there: bool
) -> None:
    linked = linked.replace("a.json", "assembly.json")
    whole, run = tmp_path / "another_run", tmp_path / "run"
    if there:
        target = whole / "modules" / "integration" / "assembly.json"
        target.parent.mkdir(parents=True)
        target.write_text(json.dumps(full()), encoding="utf-8")
        assert len(reader.read(whole).pieces) == 3
    (run / linked).parent.mkdir(parents=True)
    (run / linked).symlink_to(whole / linked)
    with pytest.raises(reader.HelperRefusedError, match="link"):
        reader.read(run)
