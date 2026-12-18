"""A gap to assume is not recorded for an input the work already states as an assumption.

In a run that admits assumptions, a reviewer records a gap an assumption closes as a defect to
assume, and rejects. Where the work already states an assumption for that input, recording the
gap again rejected the work with no defect found. The rubric's assumptions section and the
contract text a reviewer receives now say, in the same voice: "Not for an input the work
already states as an assumption: judge that assumption instead." A run that admits none is
given neither, and its rubric and contract keep their bytes.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from physgate.reviewers.contract import contract_text
from physgate.reviewers.rubric import load_rubric, with_assumptions

SENTENCE = (
    "Not for an input the work already states as an assumption: judge that assumption instead."
)
REPO = Path(__file__).resolve().parents[3]
CRITERIA = ("1",)


def _flat(text: str) -> str:
    return " ".join(text.replace("\\\n", " ").split())


@pytest.mark.parametrize("role", ["control", "electrical", "mechanical"])
def test_the_rubric_a_reviewer_of_such_a_run_receives_says_it(role: str) -> None:
    rubric = load_rubric(REPO / "knowledge", role)
    assert SENTENCE in _flat(with_assumptions(rubric).text)
    assert SENTENCE not in _flat(rubric.text)


def test_the_contract_text_of_such_a_run_says_it_and_of_any_other_does_not() -> None:
    items = load_rubric(REPO / "knowledge", "control").items
    for stated in (("A1",), ()):
        text = contract_text(items, criteria=CRITERIA, not_evaluable="blocking", stated=stated)
        assert SENTENCE in _flat(text)
    plain = contract_text(items, criteria=CRITERIA, not_evaluable="blocking")
    assert SENTENCE not in _flat(plain)
