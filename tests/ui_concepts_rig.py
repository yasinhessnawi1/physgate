"""Sets of concept alternatives for the operator UI's tests, made by the command's own code.

Each set is made as ``python -m physgate.concepts propose`` makes one: the run's own
decomposition call and plan validator, over the stand-in binary of the concept alternatives'
tests. No model is called and no credential is read. A set is made in a folder beside the demo
root and moved in, so the root holds set folders and nothing else the rig needed.

Run as a script with a folder, it builds the demo root the browser test's server reads.
"""

from __future__ import annotations

import copy
import json
import shutil
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from physgate.concepts.propose import propose
from physgate.concepts.record import RECORD_NAME
from physgate.orchestrator.canaries import CanaryCheck
from physgate.orchestrator.run_config import HarnessState

CONCEPT_TESTS = Path(__file__).resolve().parent / "unit" / "concepts"

#: A set made with the integration role: two plans and a refused answer.
INTEGRATED_SET = "balancer-integrated"
#: A set made without the integration role, so no coverage; its first call stated no cost.
PLAIN_SET = "balancer-plain"
#: A set whose second call's stream showed a held-out canary, which stopped it.
STOPPED_SET = "balancer-stopped"
#: A set recorded before the record said what its seed is: the same record less that field.
EARLIER_SET = "balancer-earlier"
#: A folder whose record's plan was changed after it was written.
DOCTORED_SET = "balancer-doctored"
#: A folder whose record is not a record at all.
UNREADABLE_SET = "balancer-unreadable"
#: A folder that holds no record: not a set, so never listed.
NOT_A_SET = "notes"
#: A folder holding a whole record under a name no request can carry: never listed.
UNNAMEABLE = "balancer.copy"

#: The checkout every set here records as the one it was made from: a clean one at a commit
#: that exists nowhere, so a set is the same whatever checkout the tests run from.
CHECKOUT = HarnessState(commit="1" * 40, clean=True, uncommitted_sha256=None)

#: A canary of a held-out tier that exists only here.
HELD_OUT = "0f1e2d3c4b5a69788796a5b4c3d2e1f0"


def concepts_rig() -> ModuleType:
    """The concept alternatives' own rig, put on the path once and imported."""
    if str(CONCEPT_TESTS) not in sys.path:
        sys.path.insert(0, str(CONCEPT_TESTS))
    import concepts_rig as rig  # noqa: PLC0415 - importable only once its folder is on the path

    return rig


def _refused_answer(rig: ModuleType) -> dict[str, Any]:
    """A plan the validator refuses: two modules given one directory."""
    wrong: dict[str, Any] = copy.deepcopy(rig.FIRST_INTEGRATED)
    wrong["modules"][1]["module_dir"] = wrong["modules"][0]["module_dir"]
    return wrong


def _second_integrated(rig: ModuleType) -> dict[str, Any]:
    """Another architecture a run with the integration role accepts: one module per role."""
    plan: dict[str, Any] = {
        "modules": [rig.module("balance", "control"), rig.module("loop", "firmware")],
        "interface_nodes": [
            rig.interface("iface.tilt", "firmware", "v", "w"),
            rig.interface("iface.torque", "control"),
        ],
    }
    answer: dict[str, Any] = rig.integrated(
        plan,
        {"iface.tilt": ["balance"], "iface.torque": ["loop"]},
        ("1", [("balance", "1")]),
        ("2", [("balance", "2"), ("loop", "1")]),
        ("3", [("loop", "3")]),
    )
    return answer


def make_set(
    work: Path,
    root: Path,
    name: str,
    *streams: str,
    integrated: bool = False,
    check: CanaryCheck | None = None,
) -> Path:
    """One set named ``name`` beneath ``root``, the binary answering with ``streams`` in order."""
    rig = concepts_rig()
    config = rig.config_of(
        rig.INTEGRATED_ROLES if integrated else rig.DOMAIN_ROLES, harness=CHECKOUT
    )
    with pytest.MonkeyPatch.context() as patch:
        rig.stand_in_binary(patch, *streams)
        request = rig.request_of(work, len(streams), config=config, check=check, name=name)
        propose(request, rig.the_run_s_call(config))
    root.mkdir(parents=True, exist_ok=True)
    shutil.move(str(request.folder), str(root / name))
    return root / name


def build_sets(base: Path) -> Path:
    """The demo root beneath ``base``: four sets, two folders refused, two that are no set."""
    rig = concepts_rig()
    work, root = base / "concepts-work", base / "concepts"
    make_set(
        work,
        root,
        INTEGRATED_SET,
        rig.stream(rig.FIRST_INTEGRATED),
        rig.stream(_second_integrated(rig), cost=0.5, tokens=(200, 610, 90, 0)),
        rig.stream(_refused_answer(rig), cost=0.125),
        integrated=True,
    )
    make_set(
        work,
        root,
        STOPPED_SET,
        rig.stream(rig.FIRST_INTEGRATED),
        rig.stream(_second_integrated(rig), said=f"read {HELD_OUT} there"),
        rig.stream(rig.FIRST_INTEGRATED),
        integrated=True,
        check=CanaryCheck(held_out=frozenset({HELD_OUT}), review_material=frozenset()),
    )
    plain = make_set(
        work, root, PLAIN_SET, rig.stream(rig.FIRST, cost=None), rig.stream(rig.SECOND)
    )
    earlier = json.loads((plain / RECORD_NAME).read_bytes())
    del earlier["seed_meaning"]
    earlier["set_id"] = EARLIER_SET
    (root / EARLIER_SET).mkdir()
    (root / EARLIER_SET / RECORD_NAME).write_text(json.dumps(earlier, indent=1) + "\n")
    doctored = root / DOCTORED_SET
    shutil.copytree(plain, doctored)
    record = json.loads((doctored / RECORD_NAME).read_bytes())
    record["alternatives"][0]["proposed"]["plan"]["modules"][0]["name"] = "swapped"
    (doctored / RECORD_NAME).write_text(json.dumps(record, indent=1) + "\n")
    (root / UNREADABLE_SET).mkdir()
    (root / UNREADABLE_SET / RECORD_NAME).write_text("not a record\n")
    (root / NOT_A_SET).mkdir()
    (root / NOT_A_SET / "readme.txt").write_text("no record here\n")
    (root / UNNAMEABLE).mkdir()
    shutil.copy(plain / RECORD_NAME, root / UNNAMEABLE / RECORD_NAME)
    shutil.rmtree(work)
    return root


if __name__ == "__main__":
    print(build_sets(Path(sys.argv[1])))
