"""The values check exits non-zero where a session is now given less than its task is scored on.

``physgate tiers values-check`` prints the same one JSON line of counts as before, and its exit
says whether any tier of the version holds a task a session is short of, as a session is given
it now: a name of the scorer's the issued text gives no value (``symbol_without_value.issued``),
a value the brief calls given that the issued text does not give (``given_without_value.issued``),
a task no session can be given (``not_issuable``), a task whose leak could not be checked
(``issued_leak_unchecked``), and a task whose issued text holds a number of its reference in an
input the scorer does not read, or in the brief (``issued_leaks_by_kind.unread_input_or_brief``).
A count of the brief alone is what a session was given before, and fails nothing; nor does a
leak of the harmless kinds alone (a plant's own number, a digit of a name, a unit or a power).
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import pytest
from test_the_values_check_counts_what_a_version_s_tasks_leave_a_session_without import (
    IN_WORDS,
    KINDS,
    ONE_COPY,
    SYMBOLS,
    _m,
    _reference,
    _second,
    _store,
)

from physgate.cli import main
from physgate.evaluation.tiers.issued_check import short_counts

#: Each count of a tier that leaves a session short, as the check's line spells its place.
SHORT = [
    ("symbol_without_value", "issued"),
    ("given_without_value", "issued"),
    ("not_issuable",),
    ("issued_leak_unchecked",),
    ("issued_leaks_by_kind", "unread_input_or_brief"),
]


def _clean() -> dict[str, Any]:
    """A version's line whose every tier is one copy of the kinds: brief-side counts, no other."""
    tiers = {tier: copy.deepcopy(ONE_COPY) for tier in ("visible", "validation", "held_out")}
    return {"role": "control", "version": "0" * 64, "tiers": tiers}


def _set(counts: dict[str, Any], path: tuple[str, ...], value: int) -> None:
    for key in path[:-1]:
        counts = counts[key]
    counts[path[-1]] = value


def test_a_version_whose_tiers_count_only_what_the_brief_alone_left_out_is_clean() -> None:
    said = _clean()
    assert said["tiers"]["visible"]["symbol_without_value"]["brief"] > 0
    assert said["tiers"]["visible"]["given_without_value"]["brief"] > 0
    assert short_counts(said) == []


@pytest.mark.parametrize("path", SHORT, ids=[".".join(p) for p in SHORT])
@pytest.mark.parametrize("tier", ["visible", "validation", "held_out"])
def test_each_count_of_what_a_session_is_short_of_is_named_in_any_tier(
    path: tuple[str, ...], tier: str
) -> None:
    said = _clean()
    _set(said["tiers"][tier], path, 1)
    assert short_counts(said) == [".".join((tier, *path))]


@pytest.mark.parametrize(
    "kind",
    [
        "scorer_named_values_only",
        "names_units_or_powers_only",
        "scorer_named_values_and_names_units_or_powers",
    ],
)
def test_a_leak_of_a_harmless_kind_alone_leaves_the_version_clean(kind: str) -> None:
    said = _clean()
    for counts in said["tiers"].values():
        counts["issued_leaks"] = 3
        counts["issued_leaks_by_kind"][kind] = 3
        counts["issued_leaks_all_reference_numbers"] = 3
        counts["issued_leaks_matched_of_total"] = [[2, 2]] * 3
    assert short_counts(said) == []


def _check(store: Path, version: str, capsys: pytest.CaptureFixture[str]) -> tuple[int, Any]:
    args = ["tiers", "values-check", "--store", str(store), "--role", "control"]
    code = main([*args, "--version", version])
    printed = capsys.readouterr().out.strip().splitlines()
    assert len(printed) == 1
    return code, json.loads(printed[0])


def _summed(said: dict[str, Any], *path: str) -> int:
    total = 0
    for counts in said["tiers"].values():
        value: Any = counts
        for key in path:
            value = value[key]
        total += value
    return int(total)


def test_a_version_a_session_is_given_whole_exits_0_with_its_counts(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    store, version = _store(tmp_path)
    code, said = _check(store, version, capsys)
    assert code == 0
    assert said["version"] == version and set(said["tiers"]) == {
        "visible",
        "validation",
        "held_out",
    }
    assert _summed(said, "symbol_without_value", "brief") == 18


#: A brief that names the reference step, which the issued text gives no value.
NO_VALUE = (
    "Case {n}. Hold the arm: G(s) = 1 / (s^2 + plant_den_1 s + plant_den_2), from reference_step."
)
#: A brief that calls a value known in a sentence that names no input and holds no number.
KNOWN = "Case {n}. Hold the arm: G(s) = 1 / (s^2 + plant_den_1 s + plant_den_2). Its rest is known."


@pytest.mark.parametrize(
    ("kinds", "path"),
    [
        pytest.param(
            [(NO_VALUE, _second(1, 2, 3), False)],
            ("symbol_without_value", "issued"),
            id="a name the issued text gives no value",
        ),
        pytest.param(
            [(KNOWN, _second(1, 2, 3), False)],
            ("given_without_value", "issued"),
            id="a value called given that the issued text does not give",
        ),
        pytest.param(
            [(KINDS[3][0], KINDS[3][1][:-1], True)],
            ("not_issuable",),
            id="a task no session can be given",
        ),
        pytest.param(
            [(SYMBOLS, [*_second(1, 2, 3), _m("suggested_gain", 37.25, "1")], False)],
            ("issued_leaks_by_kind", "unread_input_or_brief"),
            id="a reference number in an input the scorer does not read",
        ),
    ],
)
def test_a_version_with_a_task_a_session_is_short_of_exits_1_with_the_same_line(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    kinds: list[tuple[str, list[dict[str, Any]], bool]],
    path: tuple[str, ...],
) -> None:
    store, version = _store(tmp_path, kinds)
    code, said = _check(store, version, capsys)
    assert _summed(said, *path) == 24
    assert "refused_because" not in said
    assert code == 1


def test_a_version_whose_only_leaks_are_digits_of_names_and_powers_exits_0(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # A gain of 2 on a second-order plant: only the digit of plant_den_2, s**2 and s^2.
    kinds = [(IN_WORDS, _second(1.5, 0.75, 3.5), False)]
    store, version = _store(tmp_path, kinds, _reference(2.0, 0.8126))
    code, said = _check(store, version, capsys)
    assert _summed(said, "issued_leaks") == 24
    assert _summed(said, "issued_leaks_by_kind", "names_units_or_powers_only") == 24
    assert code == 0


def test_the_help_says_what_the_exit_means(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as ended:
        main(["tiers", "values-check", "--help"])
    assert ended.value.code == 0
    words = " ".join(capsys.readouterr().out.split())
    assert "exits 1" in words and "exits 0" in words
    for path in SHORT:
        assert ".".join(path) in words
