"""The walk breaks a rule on every weakening of the door and of the proof it asks for.

The seeded walk (:mod:`round_walk`) is the guard of the rule that no session follows one that
was not proven to show nothing. A guard that keeps passing with the thing it guards taken out
guards nothing, so the walk is tested here: for each weakening of the round's source
(:mod:`walk_weakenings`: the door's question deleted, either proof passed over, either half of
the proof dropped, the kill path's stop taken out, a root made again taken for the real one, a
ledger line that cannot be written passed over, and the rest), the walk is run against a
weakened copy, from seeds the suite itself walks, and must break a rule. A crash of the copy is
no catch: only a rule's own word counts.

A weakening the walk does not catch is a gap in the walk, closed by changing the walk (what it
draws, the seeds it keeps, the rules it asks), never by taking the weakening off the list.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from walk_weakenings import KEPT, WEAKENINGS, occurrences, walk_against, weakened

RANGE = os.environ.get("PHYSGATE_WALK_WEAKENED_SEEDS")
REPORT = os.environ.get("PHYSGATE_WALK_WEAKENED_REPORT")


@pytest.mark.parametrize("name", sorted(WEAKENINGS))
def test_each_weakening_is_a_change_of_the_source_as_it_stands(name: str) -> None:
    # A text that is gone, or there twice, weakens nothing or something else.
    assert occurrences(name) == [1] * len(WEAKENINGS[name])


def test_every_weakening_has_seeds_of_the_suite_s_own_walk_that_break_a_rule_on_it() -> None:
    assert sorted(KEPT) == sorted(WEAKENINGS)
    assert all(KEPT[name] for name in WEAKENINGS)


@pytest.mark.parametrize("name", sorted(WEAKENINGS))
def test_the_walk_breaks_a_rule_on_the_weakened_source(name: str, tmp_path: Path) -> None:
    if RANGE:
        first, last = (int(part) for part in RANGE.split("-"))
        seeds = tuple(range(first, last + 1))
    else:
        seeds = KEPT.get(name, ())
    assert seeds, "no seed of the suite's walk is kept for this weakening"
    found = walk_against(weakened(name, tmp_path), seeds, tmp_path)
    if REPORT:
        with open(REPORT, "a") as out:
            broke = " ".join(f"{seed}" for seed in sorted(found.broken))
            first_rule = found.broken[min(found.broken)] if found.broken else "-"
            out.write(
                f"{name} | broken {len(found.broken)} of {len(seeds)} | seeds {broke or '-'} | "
                f"errors {len(found.errors)} | first: {first_rule}\n"
            )
    assert found.broken, f"the walk kept every rule on it ({len(seeds)} seeds; {found.errors})"
    if not RANGE:
        # Each kept seed breaks a rule: none is kept for a crash, or for nothing.
        assert sorted(found.broken) == sorted(seeds), (found.kept, found.errors)
