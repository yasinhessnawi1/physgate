"""A what-if of a run's exported design refuses, with its kind, what it cannot run exactly.

Each row is one refusal and fails without its guard. Where a row needs to reach a rule past
the digest, the answer is changed and the record names the new bytes' digest
(``whole_design_rig.doctored``): the row is then about that rule alone.

No input ends in an error of the program: every row asks for the refusal itself, and the last
rows send the command a list of odd inputs and hold each to one of its two endings.
"""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Callable
from functools import partial
from pathlib import Path
from typing import Any

import pytest
from whole_design_rig import ANSWER, ANSWER_NAME, RECORD, Ask, design, doctored, place, what_if

from physgate.evaluation.whole import plant as plant_module
from physgate.evaluation.whole.whatif import whole_design
from physgate.evaluation.whole.whatif.cli import main
from physgate.whatif.exceptions import (
    CHANGES_NOTHING,
    KINDS,
    NO_CODE_MODEL,
    NOT_A_CHANGE,
    NOT_A_PARAMETER,
    NOT_A_RECORD,
    NOT_THE_SEALED_BYTES,
    NOT_THE_UNIT,
    OUTSIDE_THE_DOMAIN,
    WhatIfRefusedError,
)


def _refusal(run: Callable[[], object]) -> WhatIfRefusedError:
    """The refusal ``run`` ends in; any other ending fails the row by an assertion."""
    try:
        run()
    except WhatIfRefusedError as exc:
        assert exc.kind in KINDS
        return exc
    except Exception as exc:  # noqa: BLE001 - an error of the program is what the row is against
        pytest.fail(f"not a refusal: {type(exc).__name__}: {exc}")
    pytest.fail("not refused")


def _record(**changed: Any) -> bytes:
    stated = json.loads(RECORD)
    stated.update(changed)
    return json.dumps(stated).encode()


# ── the export ───────────────────────────────────────────────────────────────────────────────


def test_an_answer_whose_bytes_are_not_the_ones_its_record_names_is_refused() -> None:
    changed = ANSWER.replace(b"-1.03529", b"-1.03528")
    assert changed != ANSWER
    refused = _refusal(lambda: design(changed))
    assert refused.kind == NOT_THE_SEALED_BYTES
    assert hashlib.sha256(changed).hexdigest() in str(refused)
    # One byte of space is another answer too: the digest is of the bytes, not of the values.
    assert _refusal(lambda: design(ANSWER + b"\n")).kind == NOT_THE_SEALED_BYTES


def test_a_record_of_another_answer_s_file_is_refused() -> None:
    refused = _refusal(lambda: design(answer_name="other.json"))
    assert refused.kind == NOT_THE_SEALED_BYTES
    assert "another name" in str(refused)


@pytest.mark.parametrize(
    "record",
    [
        b"not json",
        b"[]",
        b'{"status": "unfinished", "revision": 3}',
        json.dumps({"status": "law_unverified", "structure": None}).encode(),
        _record(answer_sha256="zz"),
        _record(answer_sha256=None),
        _record(answer="a/b.json"),
        _record(law_commit="not a commit"),
    ],
)
def test_a_record_that_is_not_the_record_of_an_export_that_ended_exported_is_refused(
    record: bytes,
) -> None:
    assert _refusal(lambda: design(record=record)).kind == NOT_A_RECORD


def test_an_export_of_a_named_structure_has_no_code_model_here() -> None:
    refused = _refusal(lambda: design(record=_record(structure="state_feedback")))
    assert refused.kind == NO_CODE_MODEL
    assert "state_feedback" in str(refused)


@pytest.mark.parametrize(
    "structure",
    [
        "s" * 200_000,
        "state‮_feedback\x1b[31m\n\x00" + "x" * 100,
        [["deep"] * 50_000],
        {"a": "b" * 100_000},
    ],
)
def test_a_named_structure_is_echoed_short_and_printable_whatever_the_record_holds(
    structure: Any,
) -> None:
    refused = _refusal(lambda: design(record=_record(structure=structure)))
    assert refused.kind == NO_CODE_MODEL
    told = str(refused)
    assert told.isprintable() and told.isascii()
    # At most 40 characters of it, then the same fixed words as for any named structure.
    named = told.removeprefix("the export's controller is ").partition(", a named structure")[0]
    assert len(named) <= 40, named
    short = str(_refusal(lambda: design(record=_record(structure="state_feedback"))))
    assert len(told) <= len(short) + 40


def _set(path: tuple[str, ...], value: Any) -> Callable[[dict[str, Any]], None]:
    def change(answer: dict[str, Any]) -> None:
        at = answer
        for key in path[:-1]:
            at = at[key]
        at[path[-1]] = value

    return change


def _term(line: int, term: int, **changed: Any) -> Callable[[dict[str, Any]], None]:
    def change(answer: dict[str, Any]) -> None:
        answer["controller"]["lines"][line]["terms"][term].update(changed)

    return change


@pytest.mark.parametrize(
    "change",
    [
        _set(("version",), 2),
        _set(("version",), 5),
        _set(("form",), "sampled_law_file"),
        _set(("controller", "structure"), "state_feedback"),
        _set(("controller", "period", "value"), 0.0005),
        _set(("controller", "period", "value"), 2.0),
        _set(("controller", "period", "unit"), "ms"),
        _set(("controller", "period", "value"), True),
        _set(("controller", "command_limit", "value"), 0),
        _set(("controller", "command_limit", "value"), 1.5),
        _set(("controller", "sensor_delay", "value"), 0.6),
        _set(("controller", "compute_delay", "value"), -0.001),
        _set(("controller", "coefficients", "k_theta", "value"), 2e6),
        _set(("controller", "coefficients", "k_theta", "unit"), "not a unit"),
        _set(("controller", "coefficients", "k_theta", "unit"), "rad"),
        _set(("controller", "coefficients", "period"), {"value": 0.01, "unit": "s"}),
        _set(
            (
                "controller",
                "command",
            ),
            "no_such_line",
        ),
        _set(("controller", "extra"), 1),
        _set(("parameters", "pwm_full_scale", "value"), 400.5),
        _set(("parameters", "pwm_full_scale", "value"), 70000),
        _set(("parameters", "pwm_full_scale", "unit"), "1"),
        _term(0, 0, of=None),
        _term(0, 0, of="tilt * tilt"),
        _term(0, 0, of="battery_voltage"),
        _term(0, 0, number=0),
        _term(0, 0, sign=True),
        _term(0, 0, power=2),
        _term(0, 0, coefficients=["no_such_coefficient"]),
    ],
)
def test_an_answer_the_export_does_not_write_for_a_sampled_law_is_refused(
    change: Callable[[dict[str, Any]], None],
) -> None:
    answer, record = doctored(change)
    assert _refusal(lambda: design(answer, record)).kind == NOT_A_RECORD


@pytest.mark.parametrize("version", [3, 4])
def test_an_answer_of_either_version_that_states_a_law_as_lines_is_read(version: int) -> None:
    answer, record = doctored(_set(("version",), version))
    read = design(answer, record)
    assert read.answer.version == version
    assert read.answer.controller == design().answer.controller


def test_an_answer_that_writes_a_key_twice_is_refused() -> None:
    twice = ANSWER.replace(b'"form":', b'"form": "whole_run", "form":', 1)
    assert twice != ANSWER
    record = _record(answer_sha256=hashlib.sha256(twice).hexdigest())
    refused = _refusal(lambda: design(twice, record))
    assert refused.kind == NOT_A_RECORD
    assert "twice" in str(refused)


def test_a_law_that_names_a_coefficient_as_a_plant_parameter_is_named_has_no_model() -> None:
    def rename(answer: dict[str, Any]) -> None:
        controller = answer["controller"]
        controller["coefficients"]["plant_gain"] = controller["coefficients"].pop("k_u")
        for line in controller["lines"]:
            for term in line["terms"]:
                term["coefficients"] = [
                    "plant_gain" if c == "k_u" else c for c in term.get("coefficients", [])
                ]

    answer, record = doctored(rename)
    assert _refusal(lambda: design(answer, record)).kind == NO_CODE_MODEL


def test_a_file_too_large_to_be_what_it_is_named_is_refused_unread() -> None:
    padded = ANSWER + b" " * whole_design.MAX_ANSWER_BYTES
    record = _record(answer_sha256=hashlib.sha256(padded).hexdigest())
    assert _refusal(lambda: design(padded, record)).kind == NOT_A_RECORD
    large = RECORD + b" " * whole_design.MAX_EXPORT_RECORD_BYTES
    assert _refusal(lambda: design(record=large)).kind == NOT_A_RECORD
    plant = whole_design.FROZEN_PLANT + b" " * whole_design.MAX_PLANT_BYTES
    assert _refusal(lambda: design(plant=plant)).kind == NOT_A_RECORD


def test_a_plant_file_the_plant_s_own_reader_refuses_is_refused() -> None:
    assert _refusal(lambda: design(plant=b"{}")).kind == NOT_A_RECORD
    stated = json.loads(whole_design.FROZEN_PLANT)
    stated["parameters"]["wheel_radius"]["unit"] = "mm"
    refused = _refusal(lambda: design(plant=json.dumps(stated).encode()))
    assert refused.kind == NOT_A_RECORD
    assert "wheel_radius" in str(refused)


# ── the changes ──────────────────────────────────────────────────────────────────────────────


def test_a_what_if_with_no_change_or_more_than_the_most_is_refused() -> None:
    assert _refusal(lambda: what_if()).kind == NOT_A_CHANGE
    names = [p.name for p in design().listed][: whole_design.MAX_CHANGES + 1]
    many = [Ask(name, 0.5) for name in names]
    assert len(many) == whole_design.MAX_CHANGES + 1
    refused = _refusal(lambda: what_if(*many))
    assert refused.kind == NOT_A_CHANGE
    assert str(whole_design.MAX_CHANGES) in str(refused)


def test_a_parameter_changed_twice_is_refused() -> None:
    refused = _refusal(lambda: what_if(Ask("k_theta", -1.2), Ask("k_theta", -1.3)))
    assert (refused.kind, refused.context) == (NOT_A_CHANGE, {"name": "k_theta"})


@pytest.mark.parametrize(
    "name",
    ["k_missing", "period", "command_limit", "sensor_delay", "plant_gearbox_friction",
     "wheel_radius", "plant_k_theta", "pwm_full_scale"],
)  # fmt: skip
def test_a_name_that_is_not_on_the_closed_list_is_refused(name: str) -> None:
    refused = _refusal(lambda: what_if(Ask(name, 0.5)))
    assert refused.kind == NOT_A_PARAMETER
    assert "k_theta" in str(refused)


def test_a_change_in_another_unit_than_the_parameter_s_own_is_refused_never_converted() -> None:
    for name, unit in (
        ("k_theta", "1/deg"),
        ("plant_wheel_radius", "mm"),
        ("leak", "dimensionless"),
    ):
        refused = _refusal(partial(what_if, Ask(name, 0.5, unit)))
        assert refused.kind == NOT_THE_UNIT
        assert "nothing is converted" in str(refused)
    # The parameter's own unit, written out, is the unit.
    assert what_if(Ask("k_theta", -1.2, "1/rad")).changed[0].new.unit == "1/rad"


@pytest.mark.parametrize("value", [math.nan, math.inf, -math.inf, True, "1.0", None, 10**400])
def test_a_value_that_is_not_a_finite_number_is_refused(value: Any) -> None:
    assert _refusal(lambda: what_if(Ask("k_theta", value))).kind == NOT_A_CHANGE


def test_a_change_to_the_value_already_held_changes_nothing_however_it_is_spelt() -> None:
    assert _refusal(lambda: what_if(Ask("k_theta", -1.03529))).kind == CHANGES_NOTHING
    assert _refusal(lambda: what_if(Ask("plant_cell_count", 6))).kind == CHANGES_NOTHING
    assert _refusal(lambda: what_if(Ask("plant_cell_count", 6.0))).kind == CHANGES_NOTHING


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("k_theta", 1.0000001e6),
        ("k_theta", -2e6),
        ("plant_wheel_radius", 0.0039),
        ("plant_wheel_radius", 0.41),
        ("plant_wheel_radius", -0.04),
        ("plant_wheel_radius", 0),
        ("plant_pack_voltage", 73.0),
    ],
)
def test_a_value_outside_the_parameter_s_stated_domain_is_refused(name: str, value: float) -> None:
    refused = _refusal(lambda: what_if(Ask(name, value)))
    assert refused.kind == OUTSIDE_THE_DOMAIN
    assert "domain" in str(refused)


def test_the_ends_of_a_domain_are_inside_it() -> None:
    assert what_if(Ask("k_phi", -1e6)).parameters["k_phi"].value == -1e6
    stated = plant_module.parse_plant(whole_design.FROZEN_PLANT).parameters["wheel_radius"].value
    assert what_if(Ask("plant_wheel_radius", stated * 10.0)).changed[0].new.value == stated * 10.0
    assert what_if(Ask("plant_wheel_radius", stated / 10.0)).changed[0].new.value == stated / 10.0


def test_a_coefficient_a_term_divides_by_is_never_set_to_zero() -> None:
    def divide(answer: dict[str, Any]) -> None:
        controller = answer["controller"]
        controller["coefficients"]["tau"] = {"value": 0.5, "unit": "s"}
        speed = next(line for line in controller["lines"] if line["name"] == "w_hat")
        speed["terms"].append({"sign": 1, "per": ["tau"], "of": "wheel_angle"})

    answer, record = doctored(divide)
    listed = {p.name: p for p in design(answer, record).listed}
    assert listed["tau"].never_zero and "never 0" in listed["tau"].domain
    assert not listed["k_theta"].never_zero
    refused = _refusal(lambda: what_if(Ask("tau", 0), answer=answer, record=record))
    assert refused.kind == OUTSIDE_THE_DOMAIN
    # Refused as outside its stated domain, before any step, not by a division met in the run.
    assert "never 0" in str(refused) and refused.context == {"name": "tau"}
    assert what_if(Ask("tau", 0.25), answer=answer, record=record).parameters["tau"].value == 0.25
    # A coefficient no term divides by may be 0.
    assert what_if(Ask("k_u", 0)).parameters["k_u"].value == 0


def test_plant_values_that_make_no_physical_plant_are_refused() -> None:
    # A no-load current equal to the stall current leaves the motor no torque constant.
    refused = _refusal(lambda: what_if(Ask("plant_motor_no_load_current", 1.5)))
    assert refused.kind == OUTSIDE_THE_DOMAIN
    assert "not a physical one" in str(refused)
    # More wheel than kit leaves the body no mass.
    assert _refusal(lambda: what_if(Ask("plant_wheel_mass", 0.19))).kind == OUTSIDE_THE_DOMAIN


def test_every_refusal_leaves_the_export_s_bytes_and_the_design_as_they_were() -> None:
    before = design()
    for asked in ([], [Ask("nope", 1)], [Ask("k_theta", 2e6)], [Ask("plant_wheel_mass", 0.19)]):
        _refusal(partial(whole_design.run_whole_design, before, asked))
    assert before == design()
    assert what_if(Ask("k_theta", -1.2)) == whole_design.run_whole_design(
        before, [Ask("k_theta", -1.2)]
    )


# ── the command ──────────────────────────────────────────────────────────────────────────────


def _command(capsys: pytest.CaptureFixture[str], *argv: str) -> tuple[int, dict[str, str] | None]:
    try:
        status = main(list(argv))
    except SystemExit as exc:  # the argument parser's own refusal of a missing argument
        pytest.fail(f"the command left by its parser: {exc.code}")
    except Exception as exc:  # noqa: BLE001 - an error of the program is what the row is against
        pytest.fail(f"not a refusal: {type(exc).__name__}: {exc}")
    err = capsys.readouterr().err.strip()
    return status, (json.loads(err) if err else None)


@pytest.mark.parametrize(
    ("settings", "kind"),
    [
        ((), NOT_A_CHANGE),
        (("k_theta",), NOT_A_CHANGE),
        (("k_theta=abc",), NOT_A_CHANGE),
        (("k_theta=1e999",), NOT_A_CHANGE),
        (("k_theta=-1.2", "k_theta=-1.3"), NOT_A_CHANGE),
        (("K_THETA=-1.2",), NOT_A_CHANGE),
        (("nope=1",), NOT_A_PARAMETER),
        (("k_theta=-1.2[1/deg]",), NOT_THE_UNIT),
        (("k_theta=-1.03529",), CHANGES_NOTHING),
        (("k_theta=3e6",), OUTSIDE_THE_DOMAIN),
        (("plant_motor_no_load_current=1.5",), OUTSIDE_THE_DOMAIN),
    ],
)
def test_the_command_refuses_each_with_its_kind_and_writes_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], settings: tuple[str, ...], kind: str
) -> None:
    answer = place(tmp_path / "export")
    out = tmp_path / "out"
    sets = [part for setting in settings for part in ("--set", setting)]
    status, said = _command(capsys, str(answer), *sets, "--out", str(out))
    assert status == 2
    assert said is not None and said["kind"] == kind and said["error"]
    assert not out.exists()


def test_the_command_refuses_an_export_it_cannot_read_as_one(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "out"
    cases: list[tuple[Path, str]] = []
    cases.append((tmp_path / "missing" / ANSWER_NAME, NOT_THE_SEALED_BYTES))
    alone = tmp_path / "alone"
    alone.mkdir()
    (alone / ANSWER_NAME).write_bytes(ANSWER)
    cases.append((alone / ANSWER_NAME, NOT_THE_SEALED_BYTES))
    changed = place(tmp_path / "changed", answer=ANSWER + b" ")
    cases.append((changed, NOT_THE_SEALED_BYTES))
    linked = tmp_path / "linked"
    linked.mkdir()
    real = place(tmp_path / "real")
    (linked / ANSWER_NAME).symlink_to(real)
    (linked / f"{ANSWER_NAME}.record.json").write_bytes(RECORD)
    cases.append((linked / ANSWER_NAME, NOT_THE_SEALED_BYTES))
    cases.append((tmp_path / "real", NOT_THE_SEALED_BYTES))
    unfinished = place(tmp_path / "unfinished", record=b'{"status": "unfinished"}')
    cases.append((unfinished, NOT_A_RECORD))
    for answer, kind in cases:
        status, said = _command(capsys, str(answer), "--set", "k_theta=-1.2", "--out", str(out))
        assert (status, said and said["kind"]) == (2, kind), answer
    plant = tmp_path / "plant.json"
    plant.write_text("{}")
    status, said = _command(
        capsys, str(real), "--plant", str(plant),
        "--set", "k_theta=-1.2", "--out", str(out),
    )  # fmt: skip
    assert (status, said and said["kind"]) == (2, NOT_A_RECORD)
    status, said = _command(
        capsys, str(real), "--plant", str(tmp_path / "no-plant.json"),
        "--set", "k_theta=-1.2", "--out", str(out),
    )  # fmt: skip
    assert (status, said and said["kind"]) == (2, NOT_THE_SEALED_BYTES)
    assert not out.exists()


def test_no_odd_input_ends_the_command_in_anything_but_written_or_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    answer = place(tmp_path / "export")
    out = tmp_path / "out"
    odd = [
        "", "=", "=1", "k_theta=", "k_theta==1", "k_theta=1,2", "k_theta=0x10", "k_theta=1_0",
        "k_theta=١", "k_theta=+.5e-3", "k_theta=-0", "k_theta=1e-400", "k_theta=" + "9" * 400,
        "k_theta=nan", "k_theta=-inf", "k_theta=1[]", "k_theta=1[", "k_theta=1[1/rad]",
        "plant_cell_count=7", "plant_cell_count=6.0000000000000001", "leak=1", "leak=0",
        "k_u=0", "plant_com_height=0.19", "plant_rotor_inertia=1e-7", "\x00=1", "k_theta=\x00",
    ]  # fmt: skip
    endings = set()
    for setting in odd:
        status, said = _command(capsys, str(answer), "--set", setting, "--out", str(out))
        assert status in (0, 2), setting
        assert (said is None) == (status == 0), setting
        endings.add(status)
    assert endings == {0, 2}
