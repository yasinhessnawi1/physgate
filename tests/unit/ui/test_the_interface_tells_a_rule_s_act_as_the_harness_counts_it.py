"""The interface reads a run in which fixed rules decide as the harness itself does.

The page names the modules a rule accepted although their review did not pass, and words each
rule's act. Both rest on names the harness writes: the one its rules sign with, and each rule's.
They are held here to the harness's own, and the log the page's tests read is held to the
harness's own counts, so neither side can move alone.
"""

from __future__ import annotations

import json
import re
import typing
from pathlib import Path

from pydantic import TypeAdapter

from physgate.orchestrator.autonomy import LEVEL5_BY, rule_counts, unapproved_modules
from physgate.orchestrator.events import Event, RuleName

UI = Path(__file__).resolve().parents[3] / "ui" / "src"


def test_the_name_the_rules_sign_with_is_the_harness_s() -> None:
    text = (UI / "api" / "events.ts").read_text()
    said = re.search(r'export const RULES_SIGN_AS = "([^"]+)";', text)
    assert said is not None
    assert said.group(1) == LEVEL5_BY


def test_every_rule_has_a_sentence_and_no_sentence_is_for_another() -> None:
    text = (UI / "words" / "rules.ts").read_text()
    table = re.search(r"const RULE_ACTS.*? = \{\n(.*?)\n\};", text, re.DOTALL)
    assert table is not None
    named = re.findall(r"^  ([a-z_]+): ", table.group(1), re.MULTILINE)
    assert sorted(named) == sorted(typing.get_args(RuleName))


def test_the_log_the_page_s_tests_read_counts_as_the_harness_counts_it() -> None:
    lines = json.loads((UI / "api" / "served" / "events-level5.json").read_text())
    # Cut to the kinds of line the page reads, so each line is read alone and not as one log.
    form: TypeAdapter[Event] = TypeAdapter(Event)
    events = [form.validate_json(json.dumps(line)) for line in lines]
    assert unapproved_modules(events) == ("s2-b812bb",)
    assert rule_counts(events) == {"ended_to_restart": 2, "merge_unapproved": 1}
