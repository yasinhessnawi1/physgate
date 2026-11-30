"""A what-if is always labelled, and is never read as a record of the run.

Its format marker is its own and its label is fixed word for word. The series parser, which
every reader of a run's records goes through, refuses a what-if file; the what-if parser refuses
a series record, a what-if whose label was changed or removed, and any spelling of a what-if
other than its canonical bytes.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, get_args

import pytest
import what_if_rig as rig

from physgate.series.exceptions import RecordRefusedError
from physgate.series.record import parse_record
from physgate.series.seal import FORMAT as SERIES_FORMAT
from physgate.whatif import cli
from physgate.whatif.record import (
    FORMAT,
    LABEL,
    MAX_WHAT_IF_BYTES,
    WhatIf,
    WhatIfFormatError,
    parse_what_if,
    render,
)
from physgate.whatif.runner import Requested, run_what_if


def _made(tmp_path: Path) -> WhatIf:
    path, digest = rig.sealed_lag(tmp_path)
    return run_what_if(path, digest, [Requested("step", 2.0)])


def _canonical(told: dict[str, Any]) -> bytes:
    return json.dumps(told, sort_keys=True, separators=(",", ":")).encode() + b"\n"


def test_the_label_says_what_a_what_if_is_and_is_not() -> None:
    assert LABEL.startswith("WHAT-IF")
    assert "Not a result of the design" in LABEL
    assert "not a record of the run" in LABEL
    assert get_args(WhatIf.model_fields["label"].annotation) == (LABEL,)
    assert get_args(WhatIf.model_fields["format"].annotation) == (FORMAT,)
    assert FORMAT != SERIES_FORMAT


def test_every_what_if_carries_the_label_and_the_command_says_it_first(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path, digest = rig.sealed_lag(tmp_path)
    out = tmp_path / "out"
    assert (
        cli.main(["run", str(path), "--sha256", digest, "--set", "step=2", "--out", str(out)]) == 0
    )
    (written,) = out.iterdir()
    told = json.loads(written.read_bytes())
    assert told["label"] == LABEL
    assert told["format"] == "whatif.v1"
    assert written.name.endswith(".whatif.json")
    said = capsys.readouterr().out.splitlines()
    assert said[0] == LABEL
    assert said[-1] == f"written: {written}"


def test_the_series_parser_refuses_a_what_if(tmp_path: Path) -> None:
    rendered = render(_made(tmp_path))
    with pytest.raises(RecordRefusedError):
        parse_record(rendered)
    # Even with every field a series record lacks taken away, the marker alone refuses it.
    told = json.loads(rendered)
    as_series = {
        "format": told["format"], "id": "lag_step", "title": "t", "axis": told["axis"],
        "x": told["x"], "traces": told["traces"], "inputs": told["inputs"],
        "producer": {"script": {"path": "sim.py", "sha256": "0" * 64}},
    }  # fmt: skip
    with pytest.raises(RecordRefusedError):
        parse_record(json.dumps(as_series).encode())
    assert parse_record(json.dumps(as_series | {"format": SERIES_FORMAT}).encode()).id == "lag_step"


def test_a_what_if_reads_back_as_what_was_written(tmp_path: Path) -> None:
    made = _made(tmp_path)
    assert parse_what_if(render(made)) == made
    assert render(made).endswith(b"}\n")
    assert _canonical(json.loads(render(made))) == render(made)


def test_the_what_if_parser_refuses_a_series_record(tmp_path: Path) -> None:
    path, _ = rig.sealed_lag(tmp_path)
    with pytest.raises(WhatIfFormatError):
        parse_what_if(path.read_bytes())
    with pytest.raises(WhatIfFormatError):
        parse_what_if(_canonical(json.loads(path.read_bytes())))


def _without_label(told: dict[str, Any]) -> None:
    del told["label"]


def _label(text: str) -> Any:  # noqa: ANN401 - a change to a record as JSON
    def change(told: dict[str, Any]) -> None:
        told["label"] = text

    return change


def _set(*keys: str | int, to: Any) -> Any:  # noqa: ANN401 - a change to a record as JSON
    def change(told: dict[str, Any]) -> None:
        node: Any = told
        for key in keys[:-1]:
            node = node[key]
        node[keys[-1]] = to

    return change


@pytest.mark.parametrize(
    "change",
    [
        _without_label,
        _label(""),
        _label("a result of the design"),
        _label(LABEL.lower()),
        _label(LABEL + " "),
        _set("format", to="series.v1"),
        _set("format", to="whatif.v2"),
        _set("source", "size", to=1234),
        _set("source", "size", "unit", to="kB"),
        _set("source", "sha256", to="0" * 63),
        _set("source", "name", to="/tmp/lag_step.json"),
        _set("changed", to=[]),
        _set("changed", 0, "new", to=2.0),
        _set("changed", 0, "new", "unit", to=""),
        _set("changed", 0, "new", to={"value": 1.0, "unit": "V"}),
        _set("inputs", "step", to={"value": 3.0, "unit": "V"}),
        _set("base_case", to=[]),
        _set("base_case", 0, "trace", to="another"),
        _set("base_case", 0, "tolerance", to=1e-6),
        _set("model", "settings", "substep_bound", to=0.02),
        _set("model", "name", to="transfer_function_step"),
        _set("model", "code_files", to=[]),
        _set("model", "code_files", to=["../models.py"]),
        _set("model", "code_sha256", to="models.py"),
        _set("traces", 0, "values", to=[0.0]),
        _set("traces", 0, "unit", to=""),
        _set("x", "values", to=[0.0, 0.25, 0.5, 1.0, 2.0, 2.0]),
        _set("written", to="2026-11-30"),
    ],
)
def test_the_what_if_parser_refuses_a_what_if_that_does_not_hold_together(
    tmp_path: Path,
    change: Any,  # noqa: ANN401
) -> None:
    told = json.loads(render(_made(tmp_path)))
    change(told)
    with pytest.raises(WhatIfFormatError):
        parse_what_if(_canonical(told))


def test_the_what_if_parser_admits_only_the_canonical_bytes(tmp_path: Path) -> None:
    rendered = render(_made(tmp_path))
    told = json.loads(rendered)
    spellings = [
        json.dumps(told, indent=1).encode() + b"\n",
        json.dumps(told, sort_keys=True).encode() + b"\n",
        rendered[:-1],
        rendered + b"\n",
        rendered[:-2] + b',"label":' + json.dumps(LABEL).encode() + b"}\n",
        rendered.replace(b'"value":2.0', b'"value":2', 1),
        b"\xef\xbb\xbf" + rendered,
    ]
    for spelling in spellings:
        assert spelling != rendered
        with pytest.raises(WhatIfFormatError):
            parse_what_if(spelling)
    with pytest.raises(WhatIfFormatError):
        parse_what_if(b" " * (MAX_WHAT_IF_BYTES + 1))
    assert parse_what_if(rendered).label == LABEL
