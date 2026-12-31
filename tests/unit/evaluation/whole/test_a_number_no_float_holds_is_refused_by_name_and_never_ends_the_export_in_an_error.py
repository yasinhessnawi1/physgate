"""A number no float holds is a refusal of the export by name, and never a Python error.

The graph and a law file may each hold an integer of any length, and Python raises where such an
integer meets a float, is made one or is printed as one. A sum, a reciprocal or a row of a test
vector may also leave a float's range though each number it is made of is a float. Wherever the
export works a number out as a float, it refuses such a one as ``number_overflows``, the name an
answer that writes one is refused by, says which number it is, and writes nothing.

Only what ended in an error is refused. A named structure's numbers are copied as the graph holds
them, however long, where the export computes nothing with them: those answers keep their bytes,
and the scorer judges them.
"""

from __future__ import annotations

import copy
import hashlib
import importlib
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from physgate.evaluation.whole.answer import OVERFLOWS
from physgate.evaluation.whole.export import ExportError, record_path

# The helpers of the recorded design's export rows: its graph, its repository, its law file.
helpers: Any = importlib.import_module(
    "test_a_recorded_design_s_law_is_exported_when_it_reproduces_its_own_vectors"
)
COEFFICIENTS: dict[str, Any] = helpers.COEFFICIENTS
SETTINGS: dict[str, Any] = helpers.SETTINGS
FEEDBACK: dict[str, Any] = helpers.FEEDBACK

#: An integer past any float, and a rate whose reciprocal is.
HUGE = 10**400
TINY = 1e-320

#: The kit's own structure, whose period is held in ms and its limit in counts.
KIT: dict[str, Any] = {
    "sensor_delay": (0.0048, "s"),
    "compute_delay": (0.002, "s"),
    "update_time": (10, "ms"),
    "motor_speed_limit": (300, "count"),
    "angle_rate_ratio": (140, "ms"),
    "angle_response": (11, "1"),
    "distance_response": (73, "1"),
    "speed_response": (3300, "1"),
    "response_divisor": (100, "1"),
    "gear_ratio_coefficient": (111, "1"),
    "gyro_divisor": (29, "count*s/deg"),
    "angle_decay_numerator": (999, "1"),
    "angle_decay_denominator": (1000, "1"),
}
#: The settings of the present form, for a graph with a named structure.
PRESENT: dict[str, Any] = {**SETTINGS, "output_data_rate": (208, "Hz")}


def _refused(record: Any, out: Path, status: str, said: str) -> None:
    assert (record.status, record.law_reason) == (status, OVERFLOWS), record.law_detail
    assert said in record.law_detail and len(record.law_detail) < 300
    assert record.sha256 is None
    assert not out.exists() and not record_path(out).exists()


def _law(edit: Callable[[dict[str, Any]], None]) -> bytes:
    document = copy.deepcopy(helpers._file())
    edit(document)
    raw: bytes = helpers._bytes(document)
    return raw


def _ended(export: Callable[[], Any]) -> Any:  # noqa: ANN401
    """What the export gave; a number's error out of it is a failed row, said as one."""
    try:
        return export()
    except (ArithmeticError, ValueError) as exc:
        msg = f"the export ended in a Python error: {exc!r}"
        raise AssertionError(msg) from exc


def _export(tmp_path: Path, law: bytes | None = None, **kwargs: Any) -> Any:  # noqa: ANN401
    """The export of the recorded design's graph and law file, a row changing one thing of it."""
    return _ended(lambda: helpers._export(tmp_path, law, **kwargs))


def _export_named(tmp_path: Path, controller: dict[str, Any], **kwargs: Any) -> tuple[Any, Path]:
    """The export of a graph with a named structure and no law file."""
    repo, (commit,) = helpers._repo(tmp_path, None)
    run = helpers._run(tmp_path, commit, coefficients=controller, **{"settings": PRESENT, **kwargs})
    out = helpers._out(tmp_path)
    return _ended(lambda: helpers.export_whole_run(run, out, repository=repo)), out


# -- a law file's numbers, and the graph's it names ------------------------------------------------


@pytest.mark.parametrize("value", [HUGE, -HUGE, 10**309], ids=["huge", "negative", "just past"])
@pytest.mark.parametrize("name", ["k_phi", "k_u", "leak"])
def test_a_coefficient_past_a_float_is_refused_and_named(
    tmp_path: Path, name: str, value: int
) -> None:
    unit = COEFFICIENTS[name][1]
    record, out, _, _ = _export(tmp_path, coefficients={**COEFFICIENTS, name: (value, unit)})
    _refused(record, out, "law_unverified", f"the coefficient {name!r}")


def test_a_command_limit_past_a_float_is_refused_and_named(tmp_path: Path) -> None:
    held = {**COEFFICIENTS, "duty_cycle": (HUGE, "1")}
    record, out, _, _ = _export(tmp_path, coefficients=held)
    _refused(record, out, "law_unverified", "the command limit")


def test_a_period_past_a_float_is_refused_and_named(tmp_path: Path) -> None:
    held = {**COEFFICIENTS, "my_period": (HUGE, "s")}
    law = _law(lambda d: d.update(period={"quantity": "my_period"}))
    record, out, _, _ = _export(tmp_path, law, coefficients=held)
    _refused(record, out, "law_unverified", "the period")


@pytest.mark.parametrize(
    "bounds", [(HUGE, 0.001), (1.5e308, 1.5e308)], ids=["an integer", "a sum of two floats"]
)
def test_a_sum_past_a_float_is_refused_and_named(
    tmp_path: Path, bounds: tuple[float, float]
) -> None:
    held = {
        **COEFFICIENTS,
        "computation_delay_bound": (bounds[0], "s"),
        "update_lateness_bound": (bounds[1], "s"),
    }
    record, out, _, _ = _export(tmp_path, coefficients=held)
    _refused(record, out, "law_unverified", "the compute delay")


@pytest.mark.parametrize(
    ("rate", "said"), [("output_data_rate", "the sensor delay"), ("update_rate", "the period")]
)
def test_a_rate_whose_reciprocal_no_float_holds_is_refused_and_named(
    tmp_path: Path, rate: str, said: str
) -> None:
    settings = {**SETTINGS, **({rate: (TINY, "Hz")} if rate in SETTINGS else {})}
    held = {**COEFFICIENTS, rate: (TINY, "Hz")}
    record, out, _, _ = _export(tmp_path, coefficients=held, settings=settings)
    _refused(record, out, "law_unverified", said)


def test_a_pwm_full_scale_past_a_float_is_refused_and_named(tmp_path: Path) -> None:
    settings = {**SETTINGS, "pwm_full_scale": (HUGE, "count")}
    record, out, _, _ = _export(tmp_path, settings=settings)
    _refused(record, out, "law_unverified", "the PWM full scale")


def test_a_term_s_number_past_a_float_in_the_law_file_is_refused_and_named(tmp_path: Path) -> None:
    def edit(document: dict[str, Any]) -> None:
        document["lines"][-1]["terms"][1]["number"] = HUGE

    record, out, _, _ = _export(tmp_path, _law(edit))
    _refused(record, out, "law_unverified", "the number of term 2 of line 'command'")


def test_a_term_out_of_scope_does_not_cover_a_number_past_a_float(tmp_path: Path) -> None:
    def edit(document: dict[str, Any]) -> None:
        document["lines"][-1]["terms"].append({"sign": 1, "number": HUGE, "of": "accelerometer"})

    record, out, _, _ = _export(tmp_path, _law(edit))
    _refused(record, out, "law_unverified", "the number of term 7 of line 'command'")


@pytest.mark.parametrize("ends_in", ["an infinite count", "not a number"])
def test_a_law_whose_floats_leave_a_float_s_range_on_a_row_is_refused(
    tmp_path: Path, ends_in: str
) -> None:
    held, settings = dict(COEFFICIENTS), dict(SETTINGS)
    if ends_in == "an infinite count":
        held |= {"duty_cycle": (1e300, "1"), "k_phi": (1e300, "1/rad")}
        settings["pwm_full_scale"] = (1e300, "count")
    else:
        held |= {n: (1e200, COEFFICIENTS[n][1]) for n in ("k_phi", "k_theta", "k_w", "k_rate")}

    def edit(document: dict[str, Any]) -> None:
        if ends_in == "not a number":
            for term in document["lines"][-1]["terms"]:
                term["number"] = 1e200

    record, out, _, _ = _export(tmp_path, _law(edit), coefficients=held, settings=settings)
    _refused(record, out, "law_unverified", "on a test vector")


@pytest.mark.parametrize("limit", [HUGE, -HUGE], ids=["huge", "negative"])
def test_a_number_the_interface_states_past_a_float_is_refused_for_a_law(
    tmp_path: Path, limit: int
) -> None:
    held = {**COEFFICIENTS, "my_limit": (0.9425, "1"), "duty_cycle": (limit, "1")}
    law = _law(lambda d: d.update(command_limit={"quantity": "my_limit"}))
    record, out, _, _ = _export(
        tmp_path,
        law,
        coefficients=held,
        interface={"firmware.timing": {"duty_cycle": (limit, "1")}},
    )
    _refused(record, out, "law_unverified", "the command limit, or what the run's interface")


@pytest.mark.parametrize("value", [HUGE, -HUGE], ids=["huge", "negative"])
def test_a_supplied_setting_past_a_float_is_refused_as_any_out_of_its_bound(
    tmp_path: Path, value: int
) -> None:
    settings = {k: v for k, v in SETTINGS.items() if k != "pwm_full_scale"}
    with pytest.raises(ExportError, match="'pwm_full_scale' is refused: .* is beyond 1e"):
        _export(tmp_path, settings=settings, supplied={"pwm_full_scale": (value, "count")})
    assert not helpers._out(tmp_path).exists()


# -- a named structure's timing, which the export compares -----------------------------------------


@pytest.mark.parametrize(
    ("name", "value", "said"),
    [
        ("period", HUGE, "the period"),
        ("period", -HUGE, "the period"),
        ("command_limit", HUGE, "the command limit"),
        ("sensor_delay", -HUGE, "the sensor delay"),
    ],
    ids=["period", "negative period", "limit", "negative delay"],
)
def test_a_named_structure_s_timing_past_a_float_is_refused_where_it_is_compared(
    tmp_path: Path, name: str, value: int, said: str
) -> None:
    held = {**FEEDBACK, "sensor_delay": (0.0049, "s")}
    held[name] = (value, FEEDBACK[name][1])
    stated = {"output_data_rate": (208, "Hz"), "update_rate": (100, "Hz"), "duty_cycle": (0.9, "1")}
    record, out = _export_named(tmp_path, held, interface={"firmware.timing": stated})
    _refused(record, out, "contract_lost", said)


@pytest.mark.parametrize(
    ("name", "said"), [("update_time", "the period"), ("motor_speed_limit", "the command limit")]
)
def test_the_kit_s_own_period_and_limit_past_a_float_are_refused(
    tmp_path: Path, name: str, said: str
) -> None:
    record, out = _export_named(tmp_path, {**KIT, name: (HUGE, KIT[name][1])})
    _refused(record, out, "contract_lost", said)


# -- what was exported keeps its bytes -------------------------------------------------------------


@pytest.mark.parametrize(
    ("controller", "digest"),
    [
        (
            {**FEEDBACK, "angle_gain": (HUGE, "1/rad")},
            "6b33d446ff8bf081f575a40c391637739d6db253ac79093ed170c67a20f37a91",
        ),
        (
            {**FEEDBACK, "period": (HUGE, "s")},
            "de5d161c30da1c51ac20e860992975aee86f258a59dd0c810982adaae5628be9",
        ),
        (
            {**KIT, "gyro_divisor": (HUGE, "count*s/deg")},
            "06d087e6d448a15ef19d3356a62390250389503a27435ae132fe260e18fd0032",
        ),
        ({**FEEDBACK}, "79db372447cd228b29281a9f68bc3c9567b97dded0e95a9a777deffed232a956"),
        ({**KIT}, "174f8e28ca954cc7ae715be37958c4cb4ce2a3e1078a13130ffb0a0f12bba65c"),
    ],
    ids=["a gain", "a period nothing states", "the kit's divisor", "plain", "the kit's"],
)
def test_a_number_the_export_only_copies_is_exported_as_it_was(
    tmp_path: Path, controller: dict[str, Any], digest: str
) -> None:
    """The digest of the answer and its record, as the export wrote them before the refusal."""
    record, out = _export_named(tmp_path, controller)
    assert record.status == "exported"
    written = json.loads(out.read_bytes())["controller"]
    assert all(written[n] == {"value": v, "unit": u} for n, (v, u) in controller.items())
    both = out.read_bytes() + record_path(out).read_bytes()
    assert hashlib.sha256(both).hexdigest() == digest


def test_the_recorded_law_is_exported_to_the_bytes_it_was(tmp_path: Path) -> None:
    record, out, _, _ = _export(tmp_path)
    assert (record.status, hashlib.sha256(out.read_bytes()).hexdigest()) == (
        "exported",
        "4009b0086623bda8b881bdaf26f9287bc17a9d298abdb860ce24dc9e73d51a70",
    )
