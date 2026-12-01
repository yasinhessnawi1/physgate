"""A what-if of a run's design is labelled, the same bytes each time, and never in a run.

It carries the one label every what-if carries and says, in fixed words, what its base rests
on: computed here from the export's unchanged values, never a record of the run. Its format is
its own, so neither the series parser nor the first what-if's parser reads it, and its parser
reads neither of theirs. The same export and the same changes give the same bytes under the
same name, in this process and in another. The command writes one file, into ``--out`` only,
by the package's one place rule: never into a run, a run's worktree or the graph's store.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
import what_if_rig
from whole_design_rig import ANSWER, ANSWER_NAME, RECORD, RECORD_NAME, Ask, place, what_if

from physgate.evaluation.whole import plant as plant_module
from physgate.evaluation.whole.whatif import cli, whole_design
from physgate.series.exceptions import RecordRefusedError
from physgate.series.record import parse_record
from physgate.state.store import Store
from physgate.whatif.exceptions import NOT_A_PLACE_TO_WRITE
from physgate.whatif.record import LABEL, WhatIfFormatError, parse_what_if, render
from physgate.whatif.runner import parse_setting, run_what_if

EVALUATION_PLANTS = Path(str(plant_module.__file__)).parent


def _files(root: Path) -> dict[str, str]:
    return {
        str(path.relative_to(root)): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(root.rglob("*"))
        if path.is_file() and not path.is_symlink()
    }


def _write(answer: Path, out: Path, *settings: str, plant: Path | None = None) -> int:
    sets = [part for setting in settings for part in ("--set", setting)]
    named = [] if plant is None else ["--plant", str(plant)]
    return cli.main([str(answer), *named, *sets, "--out", str(out)])


# ── the label and what the base rests on ─────────────────────────────────────────────────────


def test_it_carries_the_label_every_what_if_carries_and_says_what_its_base_rests_on() -> None:
    made = what_if(Ask("k_theta", -1.2))
    assert made.label == LABEL == whole_design.LABEL
    assert made.format == "whatif_whole_design.v1"
    said = made.base.rests_on
    assert said == whole_design.RESTS_ON
    for words in (
        "computed here",
        "not a record of the run",
        "The export records no time run",
        "no recorded base case and none was reproduced",
        "names by digest",
    ):
        assert words in said


def test_the_command_says_the_label_first_and_what_the_base_rests_on(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert _write(place(tmp_path / "export"), tmp_path / "out", "k_theta=-1.2") == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[0] == LABEL
    assert f"base: {whole_design.RESTS_ON}" in lines
    assert "changed: k_theta from -1.03529 1/rad to -1.2 1/rad" in lines
    assert any(line.startswith("plant: sha256 ") and "frozen v0" in line for line in lines)


def test_it_names_the_answer_its_export_s_record_and_the_plant_each_by_digest() -> None:
    made = what_if(Ask("k_theta", -1.2))
    source = made.source
    assert (source.answer.name, source.answer.sha256) == (
        ANSWER_NAME,
        hashlib.sha256(ANSWER).hexdigest(),
    )
    assert source.answer.size.model_dump() == {"value": len(ANSWER), "unit": "byte"}
    assert (source.export_record.name, source.export_record.sha256) == (
        RECORD_NAME,
        hashlib.sha256(RECORD).hexdigest(),
    )
    stated = json.loads(RECORD)
    assert source.export_record.law_commit == stated["law_commit"]
    # The export says no person signed the module's values; the what-if carries that on.
    assert source.export_record.sign_offs_owed == tuple(stated["sign_offs_owed"]) == ("c1",)
    assert source.plant.sha256 == hashlib.sha256(whole_design.FROZEN_PLANT).hexdigest()
    assert (source.plant.status, source.plant.version) == ("frozen", "v0")
    assert made.model.name == whole_design.MODEL
    assert made.model.solver == whole_design.SOLVER
    assert made.model.code_sha256 == whole_design.code_digest()
    assert made.model.code_files == whole_design.CODE_FILES


def test_a_plant_that_is_not_a_frozen_one_is_refused_and_a_copy_of_the_frozen_one_is_taken(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "out"
    answer = place(tmp_path / "export")
    # A draft, and the frozen plant with one byte more: each parses as a plant, and neither is
    # a plant the evaluation judges on.
    longer = tmp_path / "longer.json"
    longer.write_bytes(whole_design.FROZEN_PLANT + b"\n")
    for plant in (EVALUATION_PLANTS / "plant_v0_draft.json", longer):
        assert _write(answer, out, "k_theta=-1.2", plant=plant) == 2
        told = json.loads(capsys.readouterr().err)
        assert told["kind"] == "not_a_record"
        assert "not a frozen plant" in told["error"]
        assert hashlib.sha256(plant.read_bytes()).hexdigest() in told["error"]
    assert not out.exists()
    copy = tmp_path / "copy.json"
    copy.write_bytes(whole_design.FROZEN_PLANT)
    assert _write(answer, out, "k_theta=-1.2", plant=copy) == 0
    assert "frozen v0" in capsys.readouterr().out
    (written,) = sorted(out.iterdir())
    plant_said = whole_design.parse_whole_design_what_if(written.read_bytes()).source.plant
    assert (plant_said.status, plant_said.version) == ("frozen", "v0")


# ── read back, and read by nothing else ──────────────────────────────────────────────────────


def test_it_reads_back_as_what_was_made_and_only_from_its_canonical_bytes() -> None:
    made = what_if(Ask("k_theta", -1.2))
    data = whole_design.render(made)
    assert whole_design.parse_whole_design_what_if(data) == made
    assert data.endswith(b"\n") and b'": ' not in data and b"\n" not in data[:-1]
    spaced = json.dumps(json.loads(data), indent=1).encode() + b"\n"
    for other in (
        spaced,
        data + b"\n",
        data[:-1],
        data.replace(b'"axis":"time"', b'"axis": "time"'),
    ):
        with pytest.raises(whole_design.WholeDesignFormatError):
            whole_design.parse_whole_design_what_if(other)


def _doctored(change: Any) -> bytes:
    stated = json.loads(whole_design.render(what_if(Ask("k_theta", -1.2))))
    change(stated)
    return json.dumps(stated, sort_keys=True, separators=(",", ":")).encode() + b"\n"


@pytest.mark.parametrize(
    "change",
    [
        lambda d: d.update(label="A result of the design."),
        lambda d: d.update(format="whatif.v1"),
        lambda d: d["base"].update(rests_on="A record of the run."),
        lambda d: d["base"].update(rests_on=d["base"]["rests_on"] + " It is the run's own."),
        lambda d: d.update(changed=[]),
        lambda d: d["changed"][0]["new"].update(value=-1.03529),
        lambda d: d["parameters"]["k_theta"].update(value=-1.3),
        lambda d: d["traces"][0].update(name="angle"),
        lambda d: d["traces"][0].update(unit="deg"),
        lambda d: d["base"]["traces"][0]["values"].pop(),
        lambda d: d["x"]["values"].reverse(),
        lambda d: d["numbers"]["updates_beyond_the_limit"].pop("unit"),
        lambda d: d["numbers"].update(steady_speed=1.2),
        lambda d: d["source"]["plant"].update(sha256="abc"),
        lambda d: d["source"]["plant"].update(version=None),
        lambda d: d["source"]["plant"].update(status="draft"),
        lambda d: d.update(verdict="pass"),
    ],
)
def test_a_what_if_with_its_label_its_base_s_words_or_its_shape_changed_is_refused(
    change: Any,
) -> None:
    with pytest.raises(whole_design.WholeDesignFormatError):
        whole_design.parse_whole_design_what_if(_doctored(change))


def test_neither_the_series_parser_nor_the_first_what_if_s_parser_reads_it() -> None:
    data = whole_design.render(what_if(Ask("k_theta", -1.2)))
    with pytest.raises(RecordRefusedError):
        parse_record(data)
    with pytest.raises(WhatIfFormatError):
        parse_what_if(data)


def test_its_parser_reads_neither_a_series_record_nor_the_first_what_if(tmp_path: Path) -> None:
    path, digest = what_if_rig.sealed_lag(tmp_path)
    with pytest.raises(whole_design.WholeDesignFormatError):
        whole_design.parse_whole_design_what_if(path.read_bytes())
    first = render(run_what_if(path, digest, [parse_setting("step=2")]))
    with pytest.raises(whole_design.WholeDesignFormatError):
        whole_design.parse_whole_design_what_if(first)
    with pytest.raises(whole_design.WholeDesignFormatError):
        whole_design.parse_whole_design_what_if(b" " * (whole_design.MAX_WHAT_IF_BYTES + 1))


# ── the same bytes ───────────────────────────────────────────────────────────────────────────


def test_the_same_what_if_twice_is_the_same_bytes_under_the_same_name(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    answer = place(tmp_path / "export")
    first, second = tmp_path / "one", tmp_path / "two"
    assert _write(answer, first, "k_theta=-1.2", "plant_wheel_radius=0.045") == 0
    assert _write(answer, second, "plant_wheel_radius=0.045", "k_theta=-1.2") == 0
    assert _write(answer, second, "k_theta=-1.2", "plant_wheel_radius=0.045") == 0
    capsys.readouterr()
    (one,) = sorted(first.iterdir())
    (two,) = sorted(second.iterdir())
    assert one.name == two.name
    assert one.read_bytes() == two.read_bytes()
    data = one.read_bytes()
    assert one.name == f"whole_design.{hashlib.sha256(data).hexdigest()[:16]}.whatif.json"
    in_process = what_if(Ask("plant_wheel_radius", 0.045), Ask("k_theta", -1.2))
    assert whole_design.render(in_process) == data
    # Another change is another file beside it.
    assert _write(answer, first, "k_theta=-1.3") == 0
    capsys.readouterr()
    assert len(sorted(first.iterdir())) == 2


def test_a_second_process_with_another_hash_seed_writes_the_same_bytes(tmp_path: Path) -> None:
    answer = place(tmp_path / "export")
    found = []
    for seed in ("1", "2"):
        out = tmp_path / f"out-{seed}"
        done = subprocess.run(  # noqa: S603 - the test interpreter, on this package's command
            [
                sys.executable,
                "-m",
                "physgate.evaluation.whole.whatif",
                str(answer),
                "--set",
                "k_theta=-1.2",
                "--set",
                "leak=0.99",
                "--out",
                str(out),
            ],  # fmt: skip
            env={**os.environ, "PYTHONHASHSEED": seed},
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )
        assert done.returncode == 0, done.stderr
        (written,) = sorted(out.iterdir())
        found.append((written.name, written.read_bytes()))
    assert found[0] == found[1]
    here = whole_design.render(what_if(Ask("k_theta", -1.2), Ask("leak", 0.99)))
    assert found[0][1] == here


def _bare_numbers(node: Any, path: str = "") -> list[str]:
    """Every number of the record that is neither a value beside its unit nor a column's sample."""
    if isinstance(node, bool) or node is None or isinstance(node, str):
        return []
    if isinstance(node, int | float):
        return [path]
    if isinstance(node, list):
        return [p for i, item in enumerate(node) for p in _bare_numbers(item, f"{path}[{i}]")]
    found: list[str] = []
    for key, item in node.items():
        united = isinstance(node.get("unit"), str) and node["unit"]
        if key == "value" and united and isinstance(item, int | float):
            continue
        if key == "values" and united and all(isinstance(v, int | float) for v in item):
            continue
        found += _bare_numbers(item, f"{path}.{key}")
    return found


def test_every_number_is_a_value_with_its_unit_and_there_is_no_time_and_no_path(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    answer = place(tmp_path / "export")
    assert _write(answer, tmp_path / "out", "k_theta=-1.2") == 0
    capsys.readouterr()
    (written,) = sorted((tmp_path / "out").iterdir())
    text = written.read_text(encoding="utf-8")
    stated = json.loads(text)
    assert _bare_numbers(stated) == []
    assert _bare_numbers({"a": {"value": 1}, "b": [2]}) == [".a.value", ".b[0]"]
    assert str(tmp_path) not in text and os.path.realpath(tmp_path) not in text
    assert "/" not in stated["source"]["answer"]["name"]
    assert not any(key in text for key in ('"written_at"', '"time_written"', '"date"'))


def test_a_checkout_with_other_line_endings_gives_the_same_code_digest(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    before = whole_design.code_digest()
    real = Path.read_bytes
    monkeypatch.setattr(Path, "read_bytes", lambda self: real(self).replace(b"\n", b"\r\n"))
    assert whole_design.code_digest() == before
    monkeypatch.setattr(Path, "read_bytes", lambda self: real(self) + b"#")
    assert whole_design.code_digest() != before


def test_the_code_digest_covers_this_module_and_the_two_of_the_evaluation_it_computes_with() -> (
    None
):
    assert whole_design.CODE_FILES == (
        "evaluation/whole/whatif/whole_design.py",
        "evaluation/whole/law.py",
        "evaluation/whole/plant.py",
    )
    root = Path(whole_design.__file__).parents[3]
    digest = hashlib.sha256()
    for name in whole_design.CODE_FILES:
        data = (root / name).read_bytes()
        digest.update(f"{name}\0{len(data)}\0".encode())
        digest.update(data)
    assert whole_design.code_digest() == digest.hexdigest() == whole_design.CODE_SHA256


# ── where it is written ──────────────────────────────────────────────────────────────────────


def test_one_file_is_written_into_out_and_the_export_is_only_read(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    answer = place(tmp_path / "export")
    before = _files(tmp_path)
    assert _write(answer, tmp_path / "made" / "here", "k_theta=-1.2") == 0
    capsys.readouterr()
    after = _files(tmp_path)
    (new,) = sorted(set(after) - set(before))
    assert new.startswith("made/here/whole_design.") and new.endswith(".whatif.json")
    assert {name: after[name] for name in before} == before


def _run_directory(root: Path) -> Path:
    run = root / "run-7"
    run.mkdir()
    (run / "events.jsonl").write_text("")
    return run


def _worktree(root: Path) -> Path:
    worktree = root / "worktree"
    (worktree / ".physgate").mkdir(parents=True)
    return worktree


def _store(root: Path) -> Path:
    return Store(root / "store").root


@pytest.mark.parametrize(
    ("made", "below", "said"),
    [
        (_run_directory, "", "is a run directory"),
        (_run_directory, "what-ifs", "lies in a run directory"),
        (_worktree, "modules/control", "lies in a worktree of a run"),
        (_store, "", "is a design-state store"),
        (_store, "nodes", "lies in a design-state store"),
    ],
)
def test_a_run_a_run_s_worktree_and_the_graph_are_never_written_into(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], made: Any, below: str, said: str
) -> None:
    answer = place(tmp_path / "export")
    root = made(tmp_path)
    out = root / below if below else root
    before = _files(tmp_path)
    assert _write(answer, out, "k_theta=-1.2") == 2
    told = json.loads(capsys.readouterr().err)
    assert told["kind"] == NOT_A_PLACE_TO_WRITE
    assert said in told["error"] and "never written there" in told["error"]
    assert _files(tmp_path) == before


def test_an_export_that_lies_in_a_run_is_read_there_and_its_what_if_written_elsewhere(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = _run_directory(tmp_path)
    answer = place(run / "kept")
    before = _files(run)
    assert _write(answer, tmp_path / "out", "k_theta=-1.2") == 0
    capsys.readouterr()
    assert _files(run) == before
    assert _write(answer, run / "kept", "k_theta=-1.2") == 2
    capsys.readouterr()
    assert _files(run) == before
