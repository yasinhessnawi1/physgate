"""The app shows a decision as a rule's by the very name the harness's rules sign with.

The app holds that name in a copy of its own, since it is served as files and reads no Python. If
the two came apart, the page would show the rules' decisions under a person's badge again, and the
app's own tests would still pass.
"""

from __future__ import annotations

import re
from pathlib import Path

from physgate.orchestrator.autonomy import LEVEL5_BY

SOURCE = Path(__file__).resolve().parents[3] / "ui" / "src" / "words" / "actors.ts"


def test_the_app_s_name_for_a_rule_is_the_one_the_rules_sign_with() -> None:
    declared = re.findall(r'^export const RULE_SIGNS_AS = "(.*)";$', SOURCE.read_text(), re.M)
    assert declared == [LEVEL5_BY]
