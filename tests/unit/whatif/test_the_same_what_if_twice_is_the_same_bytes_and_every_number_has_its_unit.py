"""The same what-if twice is the same bytes, and every number in it has its unit.

The record names its source by the file's name, its size and its sha256, each changed parameter
with the value it had and the value it was run with, and the model and solver by name and by the
digest of their source. It holds no time and no path of the machine, so nothing in it differs
between two runs; a second process with another hash seed writes the same bytes.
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
import what_if_rig as rig

import physgate.whatif
import physgate.whatif.runner as runner_module
from physgate.whatif import cli
from physgate.whatif.record import FORMAT, SUFFIX, parse_what_if
from physgate.whatif.runner import CODE_FILES, Requested, code_digest, run_what_if

PACKAGE = Path(physgate.whatif.__file__).parent

SETTINGS = ["--set", "denominator_s2=1.0", "--set", "step=2500[mN]"]


def _run(path: Path, digest: str, out: Path, settings: list[str] = SETTINGS) -> Path:
    assert cli.main(["run", str(path), "--sha256", digest, *settings, "--out", str(out)]) == 0
    (written,) = sorted(out.iterdir())
    return written


def test_two_runs_write_the_same_bytes_under_the_same_name(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path, digest = rig.recorded(tmp_path, rig.spring_script(), "spring_step")
    first = _run(path, digest, tmp_path / "one")
    second = _run(path, digest, tmp_path / "two")
    assert first.name == second.name
    assert first.read_bytes() == second.read_bytes()
    content = hashlib.sha256(first.read_bytes()).hexdigest()
    assert first.name == f"spring_step.{content[:16]}{SUFFIX}"
    # Into the same directory again: the one file, replaced by the same bytes.
    assert _run(path, digest, tmp_path / "one").read_bytes() == second.read_bytes()
    capsys.readouterr()


def test_the_order_the_changes_are_given_in_does_not_change_the_bytes(tmp_path: Path) -> None:
    path, digest = rig.recorded(tmp_path, rig.spring_script(), "spring_step")
    forward = _run(path, digest, tmp_path / "one")
    backward = _run(path, digest, tmp_path / "two", [*SETTINGS[2:], *SETTINGS[:2]])
    assert forward.name == backward.name
    assert forward.read_bytes() == backward.read_bytes()


def test_another_change_is_another_file(tmp_path: Path) -> None:
    path, digest = rig.recorded(tmp_path, rig.spring_script(), "spring_step")
    out = tmp_path / "out"
    _run(path, digest, out)
    assert (
        cli.main(["run", str(path), "--sha256", digest, "--set", "step=3", "--out", str(out)]) == 0
    )
    assert len(list(out.iterdir())) == 2


def test_a_second_process_with_another_hash_seed_writes_the_same_bytes(tmp_path: Path) -> None:
    path, digest = rig.recorded(tmp_path, rig.spring_script(), "spring_step")
    found = []
    for seed in ("1", "2"):
        out = tmp_path / f"out-{seed}"
        done = subprocess.run(  # noqa: S603 - the test interpreter, on this package's command
            [
                sys.executable,
                "-m",
                "physgate.whatif",
                "run",
                str(path),
                "--sha256",
                digest,
                *SETTINGS,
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
    assert found[0][1] == _run(path, digest, tmp_path / "here").read_bytes()


def _bare_numbers(node: Any, where: str = "") -> list[str]:  # noqa: ANN401 - JSON
    """Every number in ``node`` that is not the value of a value-and-unit pair or a column."""
    found: list[str] = []
    if isinstance(node, dict):
        with_unit = isinstance(node.get("unit"), str) and node["unit"] != ""
        for key, value in node.items():
            if with_unit and key == "value" and type(value) in (int, float):
                continue
            if with_unit and key == "values" and all(type(v) in (int, float) for v in value):
                continue
            found += _bare_numbers(value, f"{where}.{key}")
    elif isinstance(node, list):
        for index, value in enumerate(node):
            found += _bare_numbers(value, f"{where}[{index}]")
    elif isinstance(node, bool) or type(node) in (int, float):
        found.append(where)
    return found


def _strings(node: Any) -> list[str]:  # noqa: ANN401 - JSON
    if isinstance(node, dict):
        return [s for key, value in node.items() for s in (key, *_strings(value))]
    if isinstance(node, list):
        return [s for value in node for s in _strings(value)]
    return [node] if isinstance(node, str) else []


def test_every_number_is_a_value_with_its_unit_and_there_is_no_time_and_no_path(
    tmp_path: Path,
) -> None:
    path, digest = rig.recorded(tmp_path, rig.spring_script(), "spring_step")
    written = _run(path, digest, tmp_path / "out")
    told = json.loads(written.read_bytes())
    assert _bare_numbers(told) == []
    assert _bare_numbers({"size": 3}) == [".size"]  # the walk does find a bare number
    home = str(Path.home())
    for text in _strings(told):
        assert not text.startswith(("/", "~")), text
        assert home not in text
        assert str(tmp_path) not in text
        assert os.path.realpath(tmp_path) not in text
    assert sorted(told) == [
        "axis", "base_case", "changed", "format", "inputs", "label", "model", "source", "traces",
        "x",
    ]  # fmt: skip
    for key in _strings(told):
        assert key not in ("time_written", "created", "written", "date", "timestamp", "path")


def test_the_record_names_its_source_its_changes_and_the_code_that_ran(tmp_path: Path) -> None:
    path, digest = rig.recorded(tmp_path, rig.spring_script(), "spring_step")
    written = _run(path, digest, tmp_path / "out")
    made = parse_what_if(written.read_bytes())
    told = json.loads(written.read_bytes())
    assert made.format == FORMAT == "whatif.v1"
    assert told["source"] == {
        "name": "spring_step.json",
        "record": "spring_step",
        "title": "Fixture mass on a spring, force step, closed form; not a design's result",
        "size": {"value": len(path.read_bytes()), "unit": "byte"},
        "sha256": digest,
    }
    assert told["changed"] == [
        {
            "name": "denominator_s2",
            "old": {"value": 0.5, "unit": "kg"},
            "new": {"value": 1.0, "unit": "kg"},
        },
        {"name": "step", "old": {"value": 2.0, "unit": "N"}, "new": {"value": 2500, "unit": "mN"}},
    ]
    assert told["inputs"] == {
        "seed": {"value": 7, "unit": "dimensionless"},
        "step": {"value": 2500, "unit": "mN"},
        "numerator_s0": {"value": 1, "unit": "dimensionless"},
        "denominator_s0": {"value": 20.0, "unit": "N/m"},
        "denominator_s1": {"value": 0.8, "unit": "N*s/m"},
        "denominator_s2": {"value": 1.0, "unit": "kg"},
    }
    assert told["model"] == {
        "name": "transfer_function_step.v1",
        "solver": "rk4_fixed_substeps.v1",
        "code_files": ["models.py", "record.py", "runner.py"],
        "code_sha256": _digest_of(["models.py", "record.py", "runner.py"]),
        "settings": {"substep_bound": {"value": 0.02, "unit": "dimensionless"}},
    }
    assert told["axis"] == "time"
    assert (told["x"]["name"], told["x"]["unit"], len(told["x"]["values"])) == ("time", "s", 1001)
    # 2.5 N on a 1 kg mass: 1.25 times the closed form for that mass at 2 N.
    expected = [1.25 * rig.spring_displacement_mm(t, mass=1.0) for t in made.x.values]
    for found, wanted in zip(made.traces[0].values, expected, strict=True):
        assert found == pytest.approx(wanted, abs=1e-6)


def _digest_of(names: list[str]) -> str:
    """The digest the record states, made here from the files: name, length, bytes, in order."""
    digest = hashlib.sha256()
    for name in names:
        data = (PACKAGE / name).read_bytes()
        assert b"\r\n" not in data
        digest.update(f"{name}\0{len(data)}\0".encode())
        digest.update(data)
    return digest.hexdigest()


def test_the_code_digest_covers_every_file_that_can_change_a_result_and_names_them() -> None:
    assert CODE_FILES == ("models.py", "record.py", "runner.py")
    assert code_digest() == _digest_of(list(CODE_FILES))
    # Each file takes part, and so does the order: one file fewer is another digest.
    for name in CODE_FILES:
        assert code_digest() != _digest_of([n for n in CODE_FILES if n != name])
    assert code_digest() != _digest_of(list(reversed(CODE_FILES)))
    # Every file of the package is either hashed or one that cannot change what a what-if holds.
    others = sorted(p.name for p in PACKAGE.glob("*.py") if p.name not in CODE_FILES)
    # The what-if of a run's exported design is another model with a digest of its own, over
    # its own file and the two of the evaluation it computes with; its own rows hold that.
    assert others == [
        "__init__.py",
        "__main__.py",
        "cli.py",
        "exceptions.py",
        "place.py",
        "whole_design.py",
    ]


def test_a_checkout_with_other_line_endings_gives_the_same_code_digest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in CODE_FILES:
        data = (PACKAGE / name).read_bytes()
        (tmp_path / name).write_bytes(data.replace(b"\n", b"\r\n"))
    plain = code_digest()
    monkeypatch.setattr(runner_module, "__file__", str(tmp_path / "runner.py"))
    assert code_digest() == plain
    (tmp_path / "models.py").write_bytes((PACKAGE / "models.py").read_bytes() + b"# changed\n")
    assert code_digest() != plain


def test_changes_given_in_any_order_are_recorded_in_the_order_of_their_names(
    tmp_path: Path,
) -> None:
    path, digest = rig.recorded(tmp_path, rig.spring_script(), "spring_step")
    asked = [
        Requested("step", 3.0),
        Requested("denominator_s2", 1.0),
        Requested("denominator_s0", 25.0),
    ]
    try:
        made = run_what_if(path, digest, asked)
    except Exception as exc:  # noqa: BLE001 - any error here is the row's failure, by assertion
        raise AssertionError(f"changes given out of order made no what-if: {exc!r}") from None
    assert [change.name for change in made.changed] == ["denominator_s0", "denominator_s2", "step"]
    assert made == run_what_if(path, digest, list(reversed(asked)))
