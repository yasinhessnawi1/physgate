"""The brief with a range sensor reads as 35 criteria, its first nineteen the reference's own.

The second brief in ``briefs/`` is the reference robot with one part to make (a bracket that
holds an infrared distance sensor) and one small circuit to draw (the sensor's supply, bypass
capacitor and output). Two things about it matter to every run made on it, and both are read
by the repository's own parser, which the plan check, the decomposition's schema and the
reviewers' contract all count from:

- it numbers its criteria 1 to 35 under its acceptance-criteria heading, each with words, so a
  plan is held to all thirty-five and a reviewer answers each one;
- its criteria 1 to 19 are the reference brief's, byte for byte, but for criterion 5, so a run
  on it can be set beside a run on the reference on the other eighteen. A byte changed there
  would make that comparison false with nothing else to say so. Criterion 5 differs on purpose:
  a plan that estimated the motor command's limit at 0.9 did not meet criterion 18, while at
  0.975 (390 of the driver's 400 counts) every push of criterion 18 is recovered, so this brief
  fixes the limit at 390 counts where the reference leaves it to the plan. That one line is
  pinned below by its opening words.

The files are read inside each test, as the decomposition reads a brief (its bytes, decoded as
UTF-8), so a missing file is a failing row and not a collection error.
"""

from __future__ import annotations

from pathlib import Path

from physgate.orchestrator.decompose import prompt_a_run_sends
from physgate.reviewers.contract import criterion_words, issued_criteria

REPO = Path(__file__).resolve().parents[3]
REFERENCE = REPO / "briefs" / "balboa-32u4.md"
WITH_SENSOR = REPO / "briefs" / "balboa-32u4-with-a-range-sensor.md"
#: The criteria the two briefs share, as the parser names them.
SHARED = tuple(str(n) for n in range(1, 20))
#: The one of them this brief words differently: the motor command's limit, fixed at 390 counts.
CHANGED = "5"
CHANGED_LINE = (
    b"5. The motor command shall be limited in magnitude to 390 of the motor driver's"
    b" 400 PWM counts, a duty of 0.975 (dimensionless), "
)
#: Every criterion of the brief with the sensor.
ALL = tuple(str(n) for n in range(1, 36))
HEADING = b"## Acceptance criteria\n"
#: The six roles a run of a brief with a part to make and a circuit to draw plans for.
SIX_ROLES = ("control", "electrical", "firmware", "integration", "mechanical", "sizing")


def _text(path: Path) -> str:
    return path.read_bytes().decode("utf-8")


def test_the_reference_brief_numbers_exactly_its_nineteen_criteria() -> None:
    # Without this the comparison below could pass over a reference read short.
    assert issued_criteria(_text(REFERENCE)) == SHARED
    assert tuple(criterion_words(_text(REFERENCE))) == SHARED


def test_the_brief_with_a_sensor_numbers_criteria_one_to_thirty_five_each_with_words() -> None:
    brief = _text(WITH_SENSOR)
    assert issued_criteria(brief) == ALL
    words = criterion_words(brief)
    assert tuple(words) == ALL
    assert [ref for ref, said in words.items() if not said.strip()] == []


def test_its_first_nineteen_criteria_are_the_reference_s_in_the_parser_s_reading() -> None:
    reference = criterion_words(_text(REFERENCE))
    with_sensor = criterion_words(_text(WITH_SENSOR))
    kept = tuple(ref for ref in SHARED if ref != CHANGED)
    assert {ref: with_sensor[ref] for ref in kept} == {ref: reference[ref] for ref in kept}
    assert with_sensor[CHANGED] != reference[CHANGED]


def test_its_first_nineteen_criteria_are_the_reference_s_byte_for_byte() -> None:
    # The parser joins whitespace, so its reading alone would pass a changed space or line
    # break. The reference's criteria run from its heading to its end; the same bytes stand
    # under the second brief's heading, line for line, but for criterion 5's one line, which
    # opens with this brief's own words; the second brief's own criteria begin at 20.
    reference = REFERENCE.read_bytes()
    with_sensor = WITH_SENSOR.read_bytes()
    assert reference.count(HEADING) == 1 and with_sensor.count(HEADING) == 1
    shared = reference[reference.index(HEADING) :].splitlines(keepends=True)
    start = with_sensor.index(HEADING)
    mine = with_sensor[start:].splitlines(keepends=True)
    changed = [n for n, line in enumerate(shared) if line.startswith(CHANGED.encode() + b". ")]
    assert len(changed) == 1
    for n, line in enumerate(shared):
        if n == changed[0]:
            assert line != mine[n] and mine[n].startswith(CHANGED_LINE)
        else:
            assert mine[n] == line
    assert mine[len(shared)].startswith(b"20. ")


def test_the_launch_function_takes_it_whole_for_the_six_roles_over_the_real_library() -> None:
    # No model call: the prompt a run's first call would be sent is composed, and the brief is
    # neither refused (it holds no marker of the library section) nor cut.
    brief = _text(WITH_SENSOR)
    for parts in (False, True):
        sent = prompt_a_run_sends(brief, SIX_ROLES, parts=parts, library=REPO, token_ceiling=40_960)
        assert sent.count(brief) == 1
