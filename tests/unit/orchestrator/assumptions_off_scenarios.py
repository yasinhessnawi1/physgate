"""Four runs over the loop's fakes whose records are kept, byte for byte, as they were written.

The records were written by the loop as it stood before a run could state an assumption. A run
under ``assumptions: off`` must write exactly the same bytes: every rule, finding and line of
such a run is what it was. The four cover every place the switch reaches: an attempt merged on
a pass; a review blocked for want of an input; a review that rejects and also names a missing
input, whose repair tells the next attempt not to supply it; and an attempt refused before the
gate for a proposal the store would not take.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

from loop_fakes import FakeChanges, FakeReviewer, Rig, plan, usage
from orch_helpers import CLEAN_HARNESS

from physgate.orchestrator.protocols import (
    CriterionDefect,
    CriterionVerdict,
    ItemVerdict,
    MessageUsage,
    ReviewResult,
    SpecDefect,
)

#: What each run leaves that the comparison reads.
RECORDS = ("events.jsonl", "ledger.jsonl", "queue.jsonl", "run.json")
#: Where each role session's instruction string is kept beside the records.
INSTRUCTIONS = "instructions.json"
#: Where the records written before the switch existed are kept.
GOLDEN = Path(__file__).resolve().parent / "assumptions_off_golden"

MISSING = SpecDefect(
    finding="the switch's contact rating is given nowhere: no datasheet exists for the part",
    blocking=True,
    item="ES-1",
)


def _review(
    verdict: str, *, defects: tuple[SpecDefect, ...], rejecting: bool, n: int
) -> ReviewResult:
    items = [
        ItemVerdict(
            item="ES-1",
            section="domain_standards",
            result="not evaluable",
            evidence="the issued specification names the part and no rating",
        )
    ]
    if rejecting:
        items.append(
            ItemVerdict(
                item="ES-2",
                section="domain_standards",
                result="unmet",
                evidence="modules/s1/wiring.md:4 leaves the pull-up unsized",
            )
        )
    return ReviewResult(
        verdict=verdict,  # type: ignore[arg-type]
        finding="the switch's rating cannot be judged"
        + ("; the pull-up is unsized" if rejecting else ""),
        reviewer_model="claude-opus-5-5",
        session_id=f"rev-{n}",
        usage=(MessageUsage(message_id=f"r{n}", usage=usage(7)),),
        failing_item="ES-2" if rejecting else None,
        items=tuple(items),
        criteria=(
            CriterionVerdict(
                criterion="1",
                result="not evaluable",
                evidence="no rating to compare the circuit's current with",
                defect=CriterionDefect(finding="no contact rating is given", blocking=True),
            ),
        ),
        spec_defects=defects,
    )


def _merged(rig_dir: Path) -> Rig:
    return Rig(rig_dir)


def _blocked(rig_dir: Path) -> Rig:
    review = _review("blocked", defects=(MISSING,), rejecting=False, n=1)
    return Rig(rig_dir, reviewer=FakeReviewer(results={1: review}))


def _rejected_with_a_missing_input(rig_dir: Path) -> Rig:
    review = _review("fail", defects=(MISSING,), rejecting=True, n=1)
    return Rig(rig_dir, reviewer=FakeReviewer(results={1: review}))


def _proposal_refused(rig_dir: Path) -> Rig:
    refused = ("proposal", "electrical.switch: a quantity carries an unknown field")
    return Rig(rig_dir, changes=FakeChanges(refuse={1: refused}))


SCENARIOS: dict[str, Callable[[Path], Rig]] = {
    "merged": _merged,
    "blocked": _blocked,
    "rejected_with_a_missing_input": _rejected_with_a_missing_input,
    "proposal_refused": _proposal_refused,
}


def run(name: str, run_dir: Path, **config: object) -> dict[str, bytes]:
    """Drive scenario ``name`` to its end in ``run_dir``; every record it left, by file name."""
    run_dir.mkdir(parents=True, exist_ok=True)
    rig = SCENARIOS[name](run_dir)
    rig.config_overrides = {"harness": CLEAN_HARNESS, **config}
    loop = rig.open()
    loop.start(plan("s1"))
    loop.run()
    loop.close()
    made = {record: (run_dir / record).read_bytes() for record in RECORDS}
    # What each role session was told beyond its role's prompt: the instruction string.
    told = [request.repair_instruction for request in rig.dispatcher.requests]
    made[INSTRUCTIONS] = (json.dumps(told, indent=1) + "\n").encode()
    return made


def write_golden(where: Path = GOLDEN) -> None:
    """Write every scenario's records under ``where``: done once, before the switch existed."""
    for name in SCENARIOS:
        made = run(name, where.parent / f".{name}-run")
        for record, data in made.items():
            target = where / name / record
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
