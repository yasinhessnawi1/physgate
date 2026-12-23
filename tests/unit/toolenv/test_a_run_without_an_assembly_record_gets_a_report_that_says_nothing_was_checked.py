"""The fit check's command, where it needs no kernel: no record, a spoilt record, a parts list.

A run made before the record existed must not read as checked. It says "not recorded" in words and
in the file, and nothing in either could be taken for a good result or a bad one.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from assembly_records import count, full, helper

HELPERS_IN_ORDER = (
    "result_file",
    "assembly_numbers",
    "fastener_table",
    "geometry",
    "assembly_record",
    "assembly_solids",
    "assembly_relations",
    "assembly_fit",
)


@pytest.fixture(scope="module")
def fit() -> ModuleType:
    return [helper(name) for name in HELPERS_IN_ORDER][-1]


def _words(text: str) -> set[str]:
    return set(text.lower().replace(".", " ").replace(":", " ").replace(",", " ").split())


def test_a_run_with_no_record_is_told_nothing_was_checked(
    fit: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "fit.json"
    assert fit.main([str(tmp_path), "--out", str(out)]) == 0
    report = json.loads(out.read_text(encoding="utf-8"))
    said = capsys.readouterr().out
    assert report["state"] == "not recorded" and "assembly.json" in report["reason"]
    assert "Not recorded" in said and "Nothing was checked" in said
    assert "findings" not in report and "results" not in report
    # It names what no such check would have covered, and by which numbers it would have judged.
    assert all(line in said for line in report["not_covered"]) and report["not_covered"]
    assert "0.02 mm**3" in said and report["tolerances"]["shared_volume"]["value"] == 0.02
    # Before the lists that every report ends with, no word could be taken for a result.
    assert not _words(said.split("The numbers this check")[0]) & {
        "pass",
        "passed",
        "fail",
        "failed",
        "ok",
        "clash",
    }


def test_a_record_that_cannot_be_read_is_refused_with_its_reason_and_reads_not_recorded(
    fit: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    given = full()
    del given["pieces"][0]["position"]["unit"]
    path = tmp_path / "modules" / "integration" / "assembly.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(given), encoding="utf-8")
    out = tmp_path / "fit.json"
    assert fit.main([str(tmp_path), "--out", str(out)]) == 2
    told = capsys.readouterr()
    assert "piece plate position" in told.err and "unit" in told.err
    report = json.loads(out.read_text(encoding="utf-8"))
    assert report["state"] == "not recorded" and "piece plate position" in report["reason"]


def test_a_check_that_breaks_down_still_writes_a_report_that_says_so(
    fit: ModuleType,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def broken(*given: object) -> None:
        raise RuntimeError("something no one thought of")

    monkeypatch.setattr(fit, "check_run", broken)
    out = tmp_path / "fit.json"
    assert fit.main([str(tmp_path), "--out", str(out)]) == 2
    report = json.loads(out.read_text(encoding="utf-8"))
    assert report["state"] == "not recorded" and "no one thought of" in report["reason"]
    assert "no one thought of" in capsys.readouterr().out


def test_every_number_a_finding_turns_on_is_in_the_one_table_with_what_it_is_for(
    fit: ModuleType,
) -> None:
    numbers = sys.modules["assembly_numbers"]
    named = {
        name: value for name, value in vars(numbers).items() if isinstance(value, (int, float))
    }
    in_table = [entry["value"] for entry in numbers.TOLERANCES.values()]
    assert len(in_table) >= 15 and sorted(named.values()) == sorted(in_table)
    for name, entry in numbers.TOLERANCES.items():
        assert set(entry) == {"value", "unit", "decides"} and entry["unit"], name
        assert len(entry["decides"]) > 20, name


def test_a_record_s_fastener_counts_as_its_screw_its_nut_and_its_washers(fit: ModuleType) -> None:
    record = fit.assembly_record.parse(json.dumps(full()))
    assert fit.fastener_items(record.fasteners[0]) == [
        "ISO 4762 M2 x 12",
        "ISO 4032 M2",
        "ISO 7089 M2",
    ]


@pytest.mark.parametrize(
    "items",
    [
        [{"item": "plate", "quantity": 1}],
        [{"item": "plate", "quantity": {"value": 1}}],
        [{"item": "plate", "quantity": {"value": 1.5, "unit": "1"}}],
        [{"item": "plate", "quantity": count(0)}],
        [{"item": "plate", "quantity": count(1)}] * 2,
        [{"item": " ", "quantity": count(1)}],
        [{"item": "plate"}],
        "plate",
    ],
)
def test_a_parts_list_that_does_not_count_in_whole_pieces_is_refused(
    fit: ModuleType, items: Any
) -> None:
    good = {"format": fit.PARTS_LIST, "items": [{"item": "plate", "quantity": count(1)}]}
    assert fit.read_parts_list(json.dumps(good)) == {"plate": 1}
    with pytest.raises(fit.HelperRefusedError):
        fit.read_parts_list(json.dumps(good | {"items": items}))
