"""A what-if refuses what it cannot run again exactly, each with its kind, and writes nothing.

The source record not being the bytes its digest names; bytes that are no record; a record no
code model computes; a change that is not one, names no parameter, has a unit of another kind
or changes nothing; a parameter outside the model's stated domain.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Any

import pytest
import what_if_rig as rig

from physgate.whatif import cli
from physgate.whatif.exceptions import (
    CHANGES_NOTHING,
    KINDS,
    NO_CODE_MODEL,
    NOT_A_CHANGE,
    NOT_A_PARAMETER,
    NOT_A_PLACE_TO_WRITE,
    NOT_A_RECORD,
    NOT_THE_SEALED_BYTES,
    NOT_THE_UNIT,
    OUTSIDE_THE_DOMAIN,
    WhatIfRefusedError,
)
from physgate.whatif.models import MAX_ORDER
from physgate.whatif.runner import Requested, parse_setting, run_what_if

DOUBLED = Requested("step", 2.0)


def _refusal(path: Path, digest: str, *changes: Requested) -> WhatIfRefusedError:
    """The refusal a run ends in. Any other error, and a run that is made, fail the row."""
    try:
        made = run_what_if(path, digest, list(changes))
    except Exception as exc:  # noqa: BLE001 - whatever is raised is held to being a refusal
        assert isinstance(exc, WhatIfRefusedError), f"not a refusal: {exc!r}"
        assert exc.kind in KINDS
        return exc
    raise AssertionError(f"not refused: a what-if was made, changing {made.changed}")


def test_the_fixture_the_refusals_start_from_is_itself_run(tmp_path: Path) -> None:
    path, digest = rig.sealed_lag(tmp_path)
    made = run_what_if(path, digest, [DOUBLED])
    assert made.traces[0].values[-1] == pytest.approx(2.0 * (1.0 - 2.718281828459045**-8.0))


# --- the source record -----------------------------------------------------------------


def test_a_record_that_is_not_the_bytes_its_digest_names_is_refused(tmp_path: Path) -> None:
    path, _ = rig.sealed_lag(tmp_path)
    other = hashlib.sha256(b"another record").hexdigest()
    refused = _refusal(path, other, DOUBLED)
    assert refused.kind == NOT_THE_SEALED_BYTES
    assert "not what it was when its session ended" in str(refused)


def test_a_record_changed_by_one_byte_after_its_digest_was_taken_is_refused(
    tmp_path: Path,
) -> None:
    path, digest = rig.sealed_lag(tmp_path)
    data = path.read_bytes()
    path.write_bytes(data.replace(b'"value": 0.5', b'"value": 0.6', 1))
    assert len(path.read_bytes()) == len(data)
    assert _refusal(path, digest, DOUBLED).kind == NOT_THE_SEALED_BYTES


def test_a_record_reached_through_a_link_or_with_a_second_name_is_refused(tmp_path: Path) -> None:
    path, digest = rig.sealed_lag(tmp_path)
    link = path.with_name("linked.json")
    link.symlink_to(path)
    assert _refusal(link, digest, DOUBLED).kind == NOT_THE_SEALED_BYTES
    link.unlink()
    os.link(path, path.with_name("second.json"))
    assert _refusal(path, digest, DOUBLED).kind == NOT_THE_SEALED_BYTES


def test_a_record_that_is_gone_or_a_digest_that_is_not_one_is_refused(tmp_path: Path) -> None:
    path, digest = rig.sealed_lag(tmp_path)
    assert _refusal(path.with_name("gone.json"), digest, DOUBLED).kind == NOT_THE_SEALED_BYTES
    for not_a_digest in ("", digest[:63], digest.upper(), "sha256:" + digest):
        assert _refusal(path, not_a_digest, DOUBLED).kind == NOT_THE_SEALED_BYTES


def test_bytes_that_are_no_series_record_are_refused(tmp_path: Path) -> None:
    for data in (b"not a record", b"{}", json.dumps(rig.lag_record(format="series.v2")).encode()):
        path, digest = rig.seal(tmp_path, "lag_step.json", data)
        assert _refusal(path, digest, DOUBLED).kind == NOT_A_RECORD


# --- no code model ---------------------------------------------------------------------


def _inputs(**changed: Any) -> dict[str, Any]:  # noqa: ANN401 - a record's inputs as JSON
    inputs: dict[str, Any] = rig.lag_record()["inputs"]
    for name, value in changed.items():
        if value is None:
            del inputs[name]
        else:
            inputs[name] = value
    return inputs


ONE = {"value": 1, "unit": "dimensionless"}
FREQUENCY = {
    "axis": "frequency",
    "x": {"name": "angular_frequency", "unit": "rad/s", "values": [0.1, 1.0, 10.0]},
    "traces": [{"name": "loop_magnitude", "unit": "dimensionless", "values": [10.0, 1.0, 0.1]}],
}
TWO_TRACES = {
    "traces": [
        rig.lag_record()["traces"][0],
        {"name": "error", "unit": "V", "values": [1.0, 0.6, 0.4, 0.1, 0.02, 0.0]},
    ]
}
REAL_SHAPE = {
    "inputs": {
        "seed": {"value": 0, "unit": "dimensionless"},
        "delay": {"value": 0.0088, "unit": "s"},
        "sample_period": {"value": 0.01, "unit": "s"},
        "supply_voltage": {"value": 7.2, "unit": "V"},
    }
}
HIGH_ORDER = {
    f"denominator_s{k}": {"value": 1, "unit": "dimensionless" if k == 0 else f"s**{k}"}
    for k in range(MAX_ORDER + 2)
}


@pytest.mark.parametrize(
    ("overrides", "said"),
    [
        (FREQUENCY, "the axis is not time"),
        (TWO_TRACES, "the record has 2 traces"),
        (REAL_SHAPE, "the input 'delay' is not one the model reads"),
        ({"inputs": _inputs(gain=ONE)}, "the input 'gain' is not one the model reads"),
        ({"inputs": _inputs(step=None)}, "the inputs name no step"),
        ({"inputs": _inputs(numerator_s0=None)}, "the inputs name no numerator_s0"),
        ({"inputs": _inputs(denominator_s0=None)}, "the inputs leave out denominator_s0"),
        ({"inputs": _inputs(denominator_s3=ONE)}, "the inputs leave out denominator_s2"),
        ({"inputs": _inputs(denominator_s1=None)}, "the denominator's order is from 1 to 8"),
        ({"inputs": _inputs(**HIGH_ORDER)}, "the denominator's order is from 1 to 8, not 9"),
        (
            {"inputs": _inputs(numerator_s1=ONE, numerator_s2=ONE)},
            "the numerator's order is higher than the denominator's",
        ),
        ({"inputs": _inputs(numerator_s01=ONE)}, "the input 'numerator_s01' is not one"),
    ],
)
def test_a_record_no_code_model_computes_is_refused(
    tmp_path: Path, overrides: dict[str, Any], said: str
) -> None:
    path, digest = rig.sealed_lag(tmp_path, **overrides)
    changed = Requested(sorted(rig.lag_record(**overrides)["inputs"])[-1], 2.0)
    refused = _refusal(path, digest, changed)
    assert refused.kind == NO_CODE_MODEL
    assert "no code model computes this record" in str(refused)
    assert said in str(refused)


# --- the changes -----------------------------------------------------------------------


def test_a_what_if_with_no_change_or_one_made_twice_is_refused(tmp_path: Path) -> None:
    path, digest = rig.sealed_lag(tmp_path)
    assert _refusal(path, digest).kind == NOT_A_CHANGE
    assert _refusal(path, digest, DOUBLED, Requested("step", 3.0)).kind == NOT_A_CHANGE


@pytest.mark.parametrize(
    "text",
    ["step", "step=", "=2", "step=two", "step=nan", "step=inf", "step=1e999", "step=0x10",
     "step=2[V", "step=2[V][V]", "Step=2", "step=1_000", "step=--2"],
)  # fmt: skip
def test_a_change_that_is_not_a_name_and_a_finite_decimal_number_is_refused(text: str) -> None:
    with pytest.raises(WhatIfRefusedError) as refused:
        parse_setting(text)
    assert refused.value.kind == NOT_A_CHANGE


def test_a_change_is_read_as_its_name_its_number_and_its_unit() -> None:
    assert parse_setting("step=2") == Requested("step", 2, None)
    assert parse_setting("step=-2.5e-3") == Requested("step", -0.0025, None)
    assert parse_setting("denominator_s1= 250 [ ms ]") == Requested("denominator_s1", 250, "ms")
    assert isinstance(parse_setting("step=2").value, int)
    assert isinstance(parse_setting("step=2.0").value, float)


def test_a_change_of_what_the_record_does_not_state_or_the_model_does_not_read_is_refused(
    tmp_path: Path,
) -> None:
    path, digest = rig.sealed_lag(tmp_path)
    unstated = _refusal(path, digest, Requested("mass", 2.0))
    assert unstated.kind == NOT_A_PARAMETER
    assert "the record states no input 'mass'" in str(unstated)
    assert "denominator_s0, denominator_s1, numerator_s0, seed, step" in str(unstated)
    # A coefficient the record does not state would make another system of it.
    assert _refusal(path, digest, Requested("denominator_s2", 0.1)).kind == NOT_A_PARAMETER
    seed = _refusal(path, digest, Requested("seed", 8))
    assert seed.kind == NOT_A_PARAMETER
    assert "does not read 'seed'" in str(seed)


@pytest.mark.parametrize(
    "unit",
    ["m", "V", "kg", "florps", "dB", "1/s", "s**2", "10**10**10*s", "degC", "delta_degC"],
)
def test_a_new_value_in_a_unit_of_another_kind_is_refused(tmp_path: Path, unit: str) -> None:
    path, digest = rig.sealed_lag(tmp_path)
    refused = _refusal(path, digest, Requested("denominator_s1", 0.25, unit))
    assert refused.kind == NOT_THE_UNIT


IN_CELSIUS = {
    "traces": [{"name": "temperature", "unit": "degC", "values": [0.0, 0.4, 0.6, 0.9, 1.0, 1.0]}],
    "inputs": _inputs(step={"value": 1.0, "unit": "degC"}),
}


@pytest.mark.parametrize(
    ("overrides", "change"),
    [
        # A temperature with an offset has no product or ratio: the model cannot scale it.
        (IN_CELSIUS, Requested("step", 2.0)),
        (IN_CELSIUS, Requested("step", 2.0, "degC")),
        (IN_CELSIUS, Requested("step", 2.0, "delta_degC")),
        ({"inputs": _inputs(denominator_s0={"value": 1, "unit": "degC"})}, DOUBLED),
        ({"inputs": _inputs(denominator_s1={"value": 0.5, "unit": "m"})}, DOUBLED),
        ({"inputs": _inputs(numerator_s0={"value": 1, "unit": "1/s"})}, DOUBLED),
        ({"inputs": _inputs(step={"value": 1.0, "unit": "A"})}, Requested("step", 2.0)),
    ],
)
def test_a_record_whose_units_the_model_cannot_bring_together_is_refused_never_a_crash(
    tmp_path: Path, overrides: dict[str, Any], change: Requested
) -> None:
    path, digest = rig.sealed_lag(tmp_path, **overrides)
    assert _refusal(path, digest, change).kind == NOT_THE_UNIT


def test_a_time_axis_in_another_unit_of_time_is_brought_to_seconds(tmp_path: Path) -> None:
    in_ms = {"name": "time", "unit": "ms", "values": [1000.0 * t for t in rig.LAG_TIMES]}
    path, digest = rig.sealed_lag(tmp_path, x=in_ms)
    made = run_what_if(path, digest, [DOUBLED])
    plain, plain_digest = rig.sealed_lag(tmp_path / "plain")
    assert made.traces == run_what_if(plain, plain_digest, [DOUBLED]).traces
    assert made.x.unit == "ms"


@pytest.mark.parametrize(
    "same", [Requested("denominator_s1", 0.5), Requested("denominator_s1", 500, "ms"),
             Requested("step", 1), Requested("step", 1000.0, "mV")]
)  # fmt: skip
def test_a_change_that_leaves_the_parameter_as_recorded_is_refused(
    tmp_path: Path, same: Requested
) -> None:
    path, digest = rig.sealed_lag(tmp_path)
    assert _refusal(path, digest, same).kind == CHANGES_NOTHING


# --- the model's domain ----------------------------------------------------------------


@pytest.mark.parametrize(
    ("changes", "said"),
    [
        ([Requested("denominator_s1", 0)], "the leading coefficient, is at least 1e-12"),
        ([Requested("denominator_s1", 1e-13)], "the leading coefficient, is at least 1e-12"),
        ([Requested("step", 1e13)], "step is at most 1e+12"),
        ([Requested("numerator_s0", -1e13)], "numerator_s0 is at most 1e+12"),
        ([Requested("denominator_s0", 1e13)], "denominator_s0 is at most 1e+12"),
        ([Requested("denominator_s1", 1e-9)], "more than 2000000 solver steps"),
        ([Requested("denominator_s1", 95, "us")], "more than 2000000 solver steps"),
        (
            [Requested("denominator_s0", -1), Requested("denominator_s1", 0.005)],
            "the response leaves 1e+150",
        ),
    ],
)
def test_a_parameter_outside_the_model_s_stated_domain_is_refused(
    tmp_path: Path, changes: list[Requested], said: str
) -> None:
    path, digest = rig.sealed_lag(tmp_path)
    refused = _refusal(path, digest, *changes)
    assert refused.kind == OUTSIDE_THE_DOMAIN
    assert said in str(refused)


def test_an_unstable_system_whose_response_stays_finite_is_inside_the_domain(
    tmp_path: Path,
) -> None:
    path, digest = rig.sealed_lag(tmp_path)
    made = run_what_if(path, digest, [Requested("denominator_s0", -1)])
    # 0.5 y' - y = 1 from rest: y' = 2 y + 2, so y = exp(2 t) - 1, here at t = 4 s.
    assert made.traces[0].values[-1] == pytest.approx(2.718281828459045**8.0 - 1.0, rel=1e-7)


def test_the_edges_of_the_domain_are_inside_it(tmp_path: Path) -> None:
    path, digest = rig.sealed_lag(tmp_path)
    run_what_if(path, digest, [Requested("step", 1e12)])
    # 200 200 solver steps, of the 2 000 000 one run may take.
    run_what_if(path, digest, [Requested("denominator_s1", 1, "ms")])


def _axis(unit: str, *times: float) -> dict[str, Any]:
    return {
        "x": {"name": "time", "unit": unit, "values": list(times)},
        "traces": [{"name": "voltage", "unit": "V", "values": [0.0, *([1.0] * (len(times) - 1))]}],
    }


@pytest.mark.parametrize(
    ("axis", "said"),
    [
        (_axis("s", 0.0, 1e307), "every time on the axis is at most 1e+12 s"),
        (_axis("h", 0.0, 1e305), "every time on the axis is at most 1e+12 s"),
        (_axis("s", -1e308, 1e308), "every time on the axis is at most 1e+12 s"),
        (_axis("h", 1e305, 2e305), "every time on the axis is at most 1e+12 s"),
        (_axis("s", 0.0, 1.0000001e12), "every time on the axis is at most 1e+12 s"),
        (_axis("ks", 0.0, 1.0000001e9), "every time on the axis is at most 1e+12 s"),
        # Two times a double holds apart in yoctoseconds and not once in seconds.
        (_axis("ys", 1e-300, 2e-300), "the steps between two recorded times cannot be counted"),
        (_axis("s", 0.0, 1e12), "more than 2000000 solver steps"),
    ],
)
def test_a_time_axis_the_solver_cannot_count_its_steps_over_is_refused_never_a_crash(
    tmp_path: Path, axis: dict[str, Any], said: str
) -> None:
    path, digest = rig.sealed_lag(tmp_path, **axis)
    refused = _refusal(path, digest, DOUBLED)
    assert refused.kind == OUTSIDE_THE_DOMAIN
    assert said in str(refused)


def test_a_long_axis_with_a_slow_pole_is_run(tmp_path: Path) -> None:
    # A lag of 1e12 s over a thousand seconds: 50 001 solver steps.
    slow = _inputs(denominator_s1={"value": 1e12, "unit": "s"})
    axis = _axis("s", 0.0, 1e3)
    axis["traces"][0]["values"] = [0.0, 1e-9]
    path, digest = rig.sealed_lag(tmp_path, **axis, inputs=slow)
    made = run_what_if(path, digest, [DOUBLED])
    assert made.traces[0].values[-1] == pytest.approx(2e-9, rel=1e-6)


@pytest.mark.parametrize("name", ["lag\\step.json", "lag\tstep.json", "lag\nstep.json"])
def test_a_record_file_whose_name_a_what_if_cannot_carry_is_refused_never_a_crash(
    tmp_path: Path, name: str
) -> None:
    path, digest = rig.sealed_lag(tmp_path)
    odd = path.with_name(name)
    try:
        odd.write_bytes(path.read_bytes())
    except OSError:
        pytest.skip("this file system does not take the name")
    refused = _refusal(odd, digest, DOUBLED)
    assert refused.kind == NOT_THE_SEALED_BYTES
    assert "file name is not one a what-if can name it by" in str(refused)


def test_a_record_file_with_a_space_or_a_dash_in_its_name_is_run(tmp_path: Path) -> None:
    path, digest = rig.sealed_lag(tmp_path)
    for name in ("lag step.json", "-lag.json"):
        other = path.with_name(name)
        other.write_bytes(path.read_bytes())
        assert run_what_if(other, digest, [DOUBLED]).source.name == name


@pytest.mark.parametrize("path", ["", ".", "record\0.json", "\ud800.json", "/dev/null"])
def test_a_path_that_names_no_record_file_is_refused_never_a_crash(path: str) -> None:
    refused = _refusal(Path(path), "0" * 64, DOUBLED)
    assert refused.kind in (NOT_THE_SEALED_BYTES, NOT_A_RECORD)


# --- the command -----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("settings", "kind"),
    [
        ([], NOT_A_CHANGE),
        (["step=two"], NOT_A_CHANGE),
        (["mass=2"], NOT_A_PARAMETER),
        (["step=2[kg]"], NOT_THE_UNIT),
        (["step=1"], CHANGES_NOTHING),
        (["denominator_s1=0"], OUTSIDE_THE_DOMAIN),
    ],
)
def test_the_command_refuses_in_one_line_with_the_kind_and_writes_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], settings: list[str], kind: str
) -> None:
    path, digest = rig.sealed_lag(tmp_path)
    out = tmp_path / "out"
    arguments = ["run", str(path), "--sha256", digest, "--out", str(out)]
    for setting in settings:
        arguments += ["--set", setting]
    assert cli.main(arguments) == cli.EXIT_REFUSED
    said = capsys.readouterr()
    assert said.out == ""
    told = json.loads(said.err)
    assert sorted(told) == ["error", "kind"]
    assert told["kind"] == kind
    assert not out.exists() or list(out.iterdir()) == []


def test_the_command_refuses_a_record_that_is_not_its_digest_s_and_writes_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path, digest = rig.sealed_lag(tmp_path)
    out = tmp_path / "out"
    wrong = digest[:-1] + ("0" if digest[-1] != "0" else "1")
    code = cli.main(["run", str(path), "--sha256", wrong, "--set", "step=2", "--out", str(out)])
    assert code == cli.EXIT_REFUSED
    assert json.loads(capsys.readouterr().err)["kind"] == NOT_THE_SEALED_BYTES
    assert not out.exists() or list(out.iterdir()) == []


@pytest.mark.parametrize("out", ["\0", "out\0side", "\ud800"])
def test_the_command_refuses_an_out_that_no_directory_can_be_named_by(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], out: str
) -> None:
    path, digest = rig.sealed_lag(tmp_path)
    try:
        code = cli.main(["run", str(path), "--sha256", digest, "--set", "step=2", "--out", out])
    except Exception as exc:  # noqa: BLE001 - an error out of the command is the row's failure
        raise AssertionError(f"the command ended in an error, not a refusal: {exc!r}") from None
    assert code == cli.EXIT_REFUSED
    told = json.loads(capsys.readouterr().err)
    assert told["kind"] == NOT_A_PLACE_TO_WRITE
    assert "not a path a directory can have" in told["error"]


def test_the_help_says_what_is_checked_of_the_digest_and_nothing_more(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit) as stopped:
        cli.main(["run", "--help"])
    assert stopped.value.code == 0
    said = " ".join(capsys.readouterr().out.split())
    assert "What is checked: that the file's bytes have this digest." in said
    assert "the run's log is not read" in said
    assert "for the caller to know" in said
    for claimed in ("sealed it with; the file", "held to the digest the run's log"):
        assert claimed not in said
