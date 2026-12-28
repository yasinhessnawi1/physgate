"""Three run parameters, recorded, and absent from every run that does not name them.

- ``accounting_mismatch``: ``halt`` (an incident a person resolves) or ``record`` (the figures and
  the difference on the record, and the run goes on);
- ``review_input_bound``: the most a review's required reading may be, in estimated tokens;
- ``review_earlier_sessions``: ``markers``, an attempt's earlier sessions required only as the
  scan's marker excerpts.

A parameters file that names none of them reads as ``halt``, no bound and every session in full,
and a run at those values records exactly the bytes it recorded before the fields existed, so
every earlier digest still names its run. A recorded configuration written before them loads at
those values.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from orch_helpers import make_config
from pydantic import ValidationError

from physgate.orchestrator.run_config import limits_named, load_run_config, write_run_config

NAMES = ("accounting_mismatch", "review_input_bound", "review_earlier_sessions")


def test_a_run_at_the_earlier_values_records_none_of_them() -> None:
    recorded = json.loads(make_config().canonical_bytes())
    assert not set(NAMES) & set(recorded)


def test_a_run_that_names_them_records_them_and_loads_them_back(tmp_path: Path) -> None:
    config = make_config(
        accounting_mismatch="record", review_input_bound=600_000, review_earlier_sessions="markers"
    )
    recorded = json.loads(config.canonical_bytes())
    assert (
        recorded["accounting_mismatch"],
        recorded["review_input_bound"],
        recorded["review_earlier_sessions"],
    ) == ("record", 600_000, "markers")
    assert config.sha256() != make_config().sha256()
    write_run_config(tmp_path / "run.json", config)
    assert load_run_config(tmp_path / "run.json") == config


def test_a_configuration_recorded_before_them_loads_at_the_earlier_values(tmp_path: Path) -> None:
    before = make_config()
    (tmp_path / "run.json").write_bytes(before.canonical_bytes())
    loaded = load_run_config(tmp_path / "run.json")
    assert (
        loaded.accounting_mismatch,
        loaded.review_input_bound,
        loaded.review_earlier_sessions,
    ) == ("halt", None, None)
    assert loaded.sha256() == before.sha256()


def test_a_parameters_file_that_names_none_reads_as_the_earlier_values() -> None:
    unnamed = {"session_limit_end": None}
    assert limits_named({}) == dict.fromkeys(NAMES[1:]) | {"accounting_mismatch": "halt"} | unnamed
    named = {"accounting_mismatch": "record", "review_input_bound": 5}
    assert limits_named(named) | {} == {"review_earlier_sessions": None, **unnamed, **named}


@pytest.mark.parametrize(
    "bad",
    [
        {"accounting_mismatch": "ignore"},
        {"accounting_mismatch": None},
        {"review_input_bound": 0},
        {"review_input_bound": -1},
        {"review_earlier_sessions": "none"},
    ],
)
def test_a_value_no_rule_reads_is_refused(bad: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        make_config(**bad)
