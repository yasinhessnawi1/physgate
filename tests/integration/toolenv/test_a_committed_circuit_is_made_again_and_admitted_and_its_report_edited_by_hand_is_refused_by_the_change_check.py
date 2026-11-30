"""A committed circuit is made again and admitted, and its report edited by hand is refused.

The circuit slice's scripted driver (``circuit_through_the_change_check``) on the two provisioned
roots, as a run stands after an electrical session committed: both roots measured as a run
measures them, a session wired to them runs the circuit helper on a schematic with two open
pins, and the real change check judges the attempt, regenerating its three text exports inside
the tool containment. The honest attempt is admitted with one set made again; a second attempt
whose report was replaced by hand with a sound schematic's clean one is refused by the exports
rule, naming the report and saying to regenerate. The two lines the driver says are printed to
the job's log. Neither root is changed.

``PHYSGATE_TOOL_ENVIRONMENT`` and ``PHYSGATE_KICAD_ROOT`` name the two provisioned roots
(``toolenv/provision.py --dest ... --kicad-dest ...``); without both, the row skips and says so.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
from circuit_through_the_change_check import REPORT, drive

from physgate.toolenv.manifest import scan

pytestmark = pytest.mark.integration

NAMED_ENVIRONMENT = os.environ.get("PHYSGATE_TOOL_ENVIRONMENT", "")
NAMED_ROOT = os.environ.get("PHYSGATE_KICAD_ROOT", "")


def test_the_honest_attempt_is_admitted_once_made_again_and_the_forged_report_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    if not (NAMED_ENVIRONMENT and NAMED_ROOT):
        pytest.skip("PHYSGATE_TOOL_ENVIRONMENT and PHYSGATE_KICAD_ROOT name no provisioned roots")
    environment, kicad = Path(NAMED_ENVIRONMENT), Path(NAMED_ROOT)
    before = scan([environment, kicad])
    out = Path(os.path.realpath(tmp_path))
    driven = drive(environment, kicad, out)
    with capsys.disabled():
        print("\n" + "\n".join(driven.said))
    honest, edited = driven.honest, driven.edited
    assert (honest.refused_by, honest.reason) == (None, None)
    assert honest.exports_regenerated == 1
    assert driven.said[0] == "admitted, 1 set regenerated"
    assert edited.refused_by == "exports", (edited.refused_by, edited.reason)
    assert edited.subject == REPORT
    assert edited.reason is not None and "regenerate" in edited.reason
    assert edited.exports_regenerated == 0
    # What the honest attempt committed is KiCad's report of the two open pins, not a clean one.
    report = json.loads(driven.report)
    assert report["kicad_version"].startswith("10.0.8"), report["kicad_version"]
    assert json.dumps(report).count("pin_not_connected") == 2
    assert (out / "said.txt").read_text("utf-8").splitlines() == list(driven.said)
    assert scan([environment, kicad]) == before
